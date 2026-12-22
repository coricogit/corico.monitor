#!/usr/bin/env python3
"""Backend for the display panel: reads monitors, applies them live through
Hyprland, and persists them as one-line rules in ~/.config/hypr/monitors.lua.

Those rules use the format omarchy-hyprland-monitor-scaling edits in place, so
the stock scale shortcuts keep working alongside this panel.

Rules name a monitor by its description (make, model and serial) rather than
its connector: connector names like DP-1 can move between monitors across
boots or replugs, which would hand one monitor's rotation and mode to another.

A refresh-rate change can leave a monitor black, so it is applied as a trial:
it stays out of monitors.lua until kept, and a detached process restores the
previous settings when the deadline passes, even if the shell has died.
"""
import contextlib
import fcntl
import json
import math
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True

TRIAL_SECONDS = 15
NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")
MODE_RE = re.compile(r"^(\d+)x(\d+)@([\d.]+)Hz$")
RULE_RE = re.compile(r"^hl\.monitor\(\{(.*)\}\)\s*(--.*)?$")
# Descriptions go inside a Lua string, so refuse anything that could end it.
DESC_RE = re.compile(r'^[^"\\\x00-\x1f\x7f]{1,128}$')
SERIAL_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
FIELD_RE = re.compile(r'(\w+)\s*=\s*("[^"]*"|[^,\s}]+)')
GDK_RE = re.compile(r"^local omarchy_gdk_scale = .*$", re.M)


def monitors_lua():
    return Path(os.environ.get("DISPLAYCTL_MONITORS_LUA",
                               Path.home() / ".config/hypr/monitors.lua"))


def greeter_config():
    return Path(os.environ.get("DISPLAYCTL_GREETER_CONFIG", "/etc/sddm/corico-hyprland.lua"))


def greeter_reads_descriptions():
    try:
        return "corico-monitor-layout: 2" in greeter_config().read_text()
    except OSError:
        return False


def greeter_layout():
    return Path(os.environ.get("DISPLAYCTL_GREETER_LAYOUT",
                               "/var/lib/corico-monitor/greeter-monitors"))


def boot_layout():
    return Path(os.environ.get("DISPLAYCTL_BOOT_LAYOUT",
                               "/var/lib/corico-monitor/boot-monitors"))


def trial_path():
    rt = os.environ.get("XDG_RUNTIME_DIR")
    if rt:
        return Path(rt) / "corico-monitor-trial.json"
    return state_dir() / "trial.json"


def _atomic_write_text(path, text, mode=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix="." + path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        if mode is not None:
            os.chmod(temp, mode)
        os.replace(temp, path)
    except Exception:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise


def hyprctl(*args):
    return subprocess.run(["hyprctl", *args], capture_output=True, text=True,
                          timeout=10, check=True).stdout


def live_monitors():
    return json.loads(hyprctl("monitors", "all", "-j"))


def load_trial():
    """The pending refresh-rate trial, only from a regular file this user owns.

    Its folder is the user's own (XDG_RUNTIME_DIR, else ~/.local/state), but the
    file is still checked after opening: no symlink, nothing that could block,
    and nothing another account wrote, since keep or revert act on what it says.
    """
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC
    try:
        fd = os.open(trial_path(), flags)
    except OSError:
        return None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_size > 65536:
            return None
        with os.fdopen(fd, "r", encoding="utf-8") as handle:
            fd = None
            trial = json.loads(handle.read(65537))
    except (OSError, ValueError):
        return None
    finally:
        if fd is not None:
            os.close(fd)
    return trial if isinstance(trial, dict) else None


def snapshot(monitor):
    return {key: monitor[key] for key in
            ("name", "description", "width", "height", "refreshRate", "x", "y", "scale",
             "transform") if key in monitor}


def description_of(monitor):
    """The monitor's description if it's safe and specific enough to name it by."""
    desc = str(monitor.get("description") or "").strip()
    return desc if DESC_RE.match(desc) else ""


def unique_description(monitor, live):
    """The description to name a monitor by, or "" to fall back to its connector.

    Twin monitors without serials share a description, which can't tell them
    apart, so those stay named by connector.
    """
    desc = description_of(monitor)
    if desc and sum(description_of(m) == desc for m in live) > 1:
        return ""
    return desc


def validate(request, live):
    """Turn a panel request into a target, rejecting anything Hyprland doesn't offer."""
    name = str(request.get("name", ""))
    monitor = next((m for m in live if m["name"] == name), None)
    if not NAME_RE.match(name) or monitor is None:
        raise ValueError(f"unknown monitor: {name!r}")

    width, height = int(request["width"]), int(request["height"])
    rate = float(request["refreshRate"])
    current = (width == monitor["width"] and height == monitor["height"]
               and abs(rate - monitor["refreshRate"]) < 0.01)
    offered = any(
        (match := MODE_RE.match(mode))
        and int(match[1]) == width and int(match[2]) == height
        and abs(float(match[3]) - rate) < 0.01
        for mode in monitor.get("availableModes", []))
    if not current and not offered:
        raise ValueError(f"{name} does not offer {width}x{height}@{rate}")

    scale = float(request["scale"])
    transform = int(request["transform"])
    if not (math.isfinite(scale) and 0.25 <= scale <= 4) or not 0 <= transform <= 7:
        raise ValueError(f"bad scale or transform for {name}")

    return {"name": name, "description": unique_description(monitor, live),
            "width": width, "height": height, "refreshRate": rate,
            "x": int(request["x"]), "y": int(request["y"]),
            "scale": scale, "transform": transform}


def output_of(target):
    desc = description_of(target)
    return f"desc:{desc}" if desc else target["name"]


def rule_fields(target):
    fields = {
        "output": f'"{output_of(target)}"',
        "mode": f'"{target["width"]}x{target["height"]}@{target["refreshRate"]:.2f}"',
        "position": f'"{target["x"]}x{target["y"]}"',
        "scale": f'{target["scale"]:g}',
        "transform": str(target["transform"]),
    }
    if target.get("vrr") in VRR_MODES:
        fields["vrr"] = str(target["vrr"])
    return fields


# Variable refresh rate (FreeSync / G-Sync compatible), per monitor, as
# Hyprland numbers it: 0 off, 1 always, 2 fullscreen, 3 fullscreen games and
# video. It lives as a `vrr` field in the monitor's rule; a monitor without one
# follows the global misc.vrr, which Omarchy keeps at 0.
VRR_MODES = (0, 1, 2, 3)


def configured_vrr(text):
    """{output: mode} for every monitor rule in monitors.lua; None if it sets no vrr.

    The catch-all rule (output "") is kept under "": it is the one a monitor
    without a rule of its own gets.
    """
    found = {}
    for line in text.split("\n"):
        match = RULE_RE.match(line)
        if not match:
            continue
        fields = dict(FIELD_RE.findall(match[1]))
        if "output" not in fields:
            continue
        output, mode = fields["output"].strip('"'), fields.get("vrr", "")
        found[output] = int(mode) if mode.isdigit() and int(mode) in VRR_MODES else None
    return found


def rules_text():
    try:
        return Path(os.path.realpath(monitors_lua())).read_text()
    except OSError:
        return ""


def read_vrr_rules():
    return configured_vrr(rules_text())


# A field value safe to send to Hyprland on its own: a string, number or
# boolean, not a Lua variable that only exists inside monitors.lua.
LITERAL_RE = re.compile(r'^("[^"]*"|-?\d+(\.\d+)?|true|false)$')


def inherited_fields(text, target):
    """The fields a monitor's rule has now, beyond the ones the panel sets.

    A rule replaces the monitor's whole rule, so these ride along on every rule
    the panel writes or sends: its own rule (by description or connector), or,
    for a monitor without one, the catch-all rule (output ""), which is the one
    Hyprland gives it.
    """
    desc = description_of(target)
    outputs = {target["name"], f"desc:{desc}"} if desc else {target["name"]}
    own, catch_all = None, None
    for line in text.split("\n"):
        match = RULE_RE.match(line)
        if not match:
            continue
        fields = dict(FIELD_RE.findall(match[1]))
        output = fields.get("output", "").strip('"')
        if output in outputs:
            own = {**(own or {}), **fields}
        elif "output" in fields and output == "":
            catch_all = fields
    base = own if own is not None else (catch_all or {})
    return {k: v for k, v in base.items() if k != "output" and LITERAL_RE.match(v)}


def full_rule(target, text):
    """rule_fields(target), with what the monitor's rule has besides kept."""
    fields = rule_fields(target)
    for key, value in inherited_fields(text, target).items():
        fields.setdefault(key, value)
    return fields


def global_vrr():
    try:
        mode = int(json.loads(hyprctl("getoption", "misc:vrr", "-j")).get("int", 0))
    except (subprocess.SubprocessError, OSError, ValueError, AttributeError):
        return 0
    return mode if mode in VRR_MODES else 0


def vrr_for(target, rules, fallback=0):
    """The vrr mode Hyprland gives a monitor, from configured_vrr's rules.

    Its own rule (by description, then connector) wins whole; only a monitor
    without one gets the catch-all rule. A rule without vrr means `fallback`,
    the global misc.vrr.
    """
    desc = description_of(target)
    for output in (f"desc:{desc}" if desc else None, target["name"]):
        if output and output in rules:
            return fallback if rules[output] is None else rules[output]
    catch_all = rules.get("")
    return fallback if catch_all is None else catch_all


# The panel, scenes, game mode and hotplug each run as their own process and
# all read, change and write monitors.lua; one at a time, or a change made
# while another is half done reads the old file and writes it back.
_lock_depth = 0


@contextlib.contextmanager
def monitors_lock():
    global _lock_depth
    if _lock_depth:   # already held by this process
        _lock_depth += 1
        try:
            yield
        finally:
            _lock_depth -= 1
        return
    folder = state_dir()
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "monitors.lock", "a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        _lock_depth = 1
        try:
            yield
        finally:
            _lock_depth = 0


def render_rule(fields):
    return "hl.monitor({ " + ", ".join(f"{k} = {v}" for k, v in fields.items()) + " })"


def differs(target, live):
    monitor = next((m for m in live if m["name"] == target["name"]), None)
    return (monitor is None
            or monitor.get("disabled")
            or target["width"] != monitor["width"]
            or target["height"] != monitor["height"]
            or abs(target["refreshRate"] - monitor["refreshRate"]) >= 0.01
            or target["x"] != monitor["x"]
            or target["y"] != monitor["y"]
            or abs(target["scale"] - monitor["scale"]) >= 0.001
            or target["transform"] != monitor["transform"])


def apply_live(targets, live):
    # Only touch what changed: a rule for an unchanged monitor can still blink it.
    # A rule replaces the monitor's whole rule, so the rest of it (vrr,
    # bitdepth, ...) rides along.
    text = rules_text()
    saved = configured_vrr(text)
    fallback = global_vrr() if any("vrr" in t for t in targets) else 0
    changed = [t for t in targets if differs(t, live)
               or ("vrr" in t and t["vrr"] != vrr_for(t, saved, fallback))]
    rules = [render_rule(full_rule(t, text)) for t in changed]
    if not rules:
        return
    output = hyprctl("eval", "\n".join(rules)).strip()
    if output != "ok":
        raise RuntimeError(output or "hyprctl eval failed")


def update_rules(text, targets, gdk_scale=None):
    """Return monitors.lua with a rule per target, keeping any extra fields it had."""
    lines = text.split("\n")
    for target in targets:
        fields = rule_fields(target)
        # A rule by connector name is the one Hyprland applies to this monitor
        # right now, so it is folded into the rule by description.
        outputs = {target["name"]}
        if description_of(target):
            outputs.add("desc:" + description_of(target))
        pattern = re.compile(r'output\s*=\s*"(' + "|".join(map(re.escape, outputs)) + ')"')
        naming = [i for i, line in enumerate(lines)
                  if not line.lstrip().startswith("--") and pattern.search(line)]
        if naming:
            merged, comment = {}, ""
            for index in naming:
                match = RULE_RE.match(lines[index])
                if not match:
                    raise ValueError(f"monitors.lua: can't edit the rule for {target['name']}")
                merged.update(FIELD_RE.findall(match[1]))
                if match[2]:
                    comment = f"  {match[2]}"
            # Two rules for one monitor would leave which one wins up to
            # Hyprland, so keep a single rule where the last one was.
            lines[naming[-1]] = render_rule({**merged, **fields}) + comment
            for index in reversed(naming[:-1]):
                del lines[index]
            continue

        # A new rule takes over from the catch-all, so it keeps what that gave.
        rules = [i for i, line in enumerate(lines) if line.startswith("hl.monitor(")]
        at = rules[-1] + 1 if rules else len(lines)
        lines.insert(at, render_rule(full_rule(target, "\n".join(lines))))

    result = "\n".join(lines)
    if gdk_scale is not None:
        result = GDK_RE.sub(f"local omarchy_gdk_scale = {gdk_scale}", result)
    return result


# The rest of the session follows each monitor's orientation through a block
# this panel owns in monitors.lua: workspace rules that stack windows top to
# bottom on a vertical monitor, and the transform of a tablet or touchscreen
# bound to a rotated one. The block is rewritten whole on every save.
BLOCK_START = "-- corico.monitor: orientation (managed by the Display panel, don't edit)"
BLOCK_END = "-- end corico.monitor"
INPUT_KINDS = ("tablet", "touchdevice")


def is_vertical(transform):
    return transform % 2 == 1


def orientation_block(targets, inputs):
    """The managed lines for these monitors, or [] when nothing needs adapting.

    `inputs` maps "tablet"/"touchdevice" to the monitor each is bound to.
    """
    transforms = {t["name"]: t["transform"] for t in targets}
    lines = [
        f'hl.workspace_rule({{ workspace = "m[{t["name"]}]", '
        'layout_opts = { orientation = "top", direction = "down" } })'
        for t in targets if is_vertical(t["transform"])]
    for kind in INPUT_KINDS:
        transform = transforms.get(inputs.get(kind, ""), 0)
        if transform:
            lines.append(f"hl.config({{ input = {{ {kind} = {{ transform = {transform} }} }} }})")
    return [BLOCK_START, *lines, BLOCK_END] if lines else []


# Omarchy applies its own display panel's saved settings after monitors.lua and
# lets them win, so every reload (a drop here, an opacity change, anything)
# would put back its old positions and rotations. This panel keeps monitors.lua
# in charge by switching those settings off.
PANEL_SETTINGS = "omarchy_monitor_panel_settings = false"
PANEL_SETTINGS_RE = re.compile(r"^(--\s*)?omarchy_monitor_panel_settings\s*=.*$", re.M)


def take_over_panel_settings(text):
    """Return monitors.lua with Omarchy's panel settings switched off."""
    if re.search(r"^" + re.escape(PANEL_SETTINGS) + r"\s*$", text, re.M):
        return text
    if PANEL_SETTINGS_RE.search(text):
        return PANEL_SETTINGS_RE.sub(PANEL_SETTINGS, text, count=1)
    lines = text.split("\n")
    rules = [i for i, line in enumerate(lines) if line.startswith("hl.monitor(")]
    at = rules[0] if rules else len(lines)
    lines[at:at] = [PANEL_SETTINGS]
    return "\n".join(lines)


def update_orientation_block(text, block):
    """Return monitors.lua with the managed block replaced, added or removed."""
    lines = text.split("\n")
    start = lines.index(BLOCK_START) if BLOCK_START in lines else -1
    if start >= 0 and BLOCK_END in lines[start:]:
        del lines[start:lines.index(BLOCK_END, start) + 1]
        at = start
    else:
        rules = [i for i, line in enumerate(lines) if line.startswith("hl.monitor(")]
        at = rules[-1] + 1 if rules else len(lines)
    lines[at:at] = block
    return "\n".join(lines)


# Where monitors only partly meet (a small one beside a big one), Hyprland
# stops the cursor on the part of the edge with nothing beside it. With this
# on, monitors.lua loads edges.lua, which moves it across to the nearest point
# of the monitor beside that edge instead, as X11 desktops do. The block's
# presence is the setting, so it lives with the rest of the layout.
EDGES_START = "-- corico.monitor: edges (managed by the Display panel, don't edit)"
# Goes inside a Lua string, so refuse anything that could end it.
LUA_PATH_RE = re.compile(r'^/[^"\\\x00-\x1f\x7f]{1,1024}$')


def edges_script():
    return Path(__file__).resolve().parent / "edges.lua"


def edges_block():
    path = str(edges_script())
    if not LUA_PATH_RE.match(path):
        raise ValueError("the plugin's folder can't be named in monitors.lua")
    # pcall: a removed plugin leaves the line behind, harmlessly.
    return [EDGES_START, f'pcall(dofile, "{path}")', BLOCK_END]


def edges_on(text):
    return EDGES_START in text.split("\n")


def update_edges_block(text, on):
    """Return monitors.lua with the edges block added (at the end) or removed."""
    lines = text.split("\n")
    newline = [""] if text.endswith("\n") else []   # keep the file's last newline as it was
    if EDGES_START in lines:
        start = lines.index(EDGES_START)
        end = lines.index(BLOCK_END, start) if BLOCK_END in lines[start:] else start
        at_end = not any(lines[end + 1:])
        del lines[start:end + 1]
        if at_end:   # it was added at the end, after a blank line
            while lines and lines[-1] == "":
                lines.pop()
            lines += newline
        elif 0 < start < len(lines) and lines[start] == "" and lines[start - 1] == "":
            del lines[start]
    if on:
        while lines and lines[-1] == "":
            lines.pop()
        lines = [*lines, "", *edges_block(), *newline] if lines else [*edges_block(), ""]
    return "\n".join(lines)


def cmd_edges(value):
    """Let the cursor cross where monitors only partly meet ("on"), or not."""
    if value not in ("on", "off"):
        raise ValueError("edges takes on or off")
    with monitors_lock():
        path = Path(os.path.realpath(monitors_lua()))
        text = path.read_text()
        updated = update_edges_block(text, value == "on")
        if updated != text:
            # Hyprland reloads on the write, which starts or stops edges.lua.
            _atomic_write_text(path, updated, mode=path.stat().st_mode & 0o777)


def bound_inputs():
    """The monitor each input kind is bound to in Hyprland, when it names one."""
    inputs = {}
    for kind in INPUT_KINDS:
        try:
            value = json.loads(hyprctl("getoption", f"input:{kind}:output", "-j")).get("str", "")
        except (subprocess.SubprocessError, OSError, ValueError):
            continue
        if NAME_RE.match(value):
            inputs[kind] = value
    return inputs


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}


def vertical_backgrounds_dir():
    """Where VerticalBackground.qml looks for portrait wallpapers for the theme."""
    state = Path.home() / ".local/state/omarchy/current/theme.name"
    try:
        theme = state.read_text().strip()
    except OSError:
        theme = ""
    return Path.home() / ".config/omarchy/backgrounds" / theme / "vertical"


def vertical_images(folder):
    try:
        return sorted(p for p in folder.iterdir()
                      if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES)
    except OSError:
        return []


def gdk_scale_for(targets):
    # Same rule as omarchy-hyprland-monitor-scaling: GDK_SCALE is session-wide
    # and whole-numbered, so it follows the lowest monitor scale.
    return max(1, math.floor(min(t["scale"] for t in targets) + 0.5))


def set_disabled(text, monitor, live, off):
    """Return (monitors.lua, rule fields) with the monitor's rule turned off or on.

    Off adds `disabled = true` and keeps the rest of the rule, so turning the
    monitor back on brings its mode and position back. On removes it, and drops
    a rule that says nothing else.
    """
    desc = unique_description(monitor, live)
    output = f"desc:{desc}" if desc else monitor["name"]
    outputs = {monitor["name"], output}
    pattern = re.compile(r'output\s*=\s*"(' + "|".join(map(re.escape, outputs)) + ')"')
    lines = text.split("\n")
    naming = [i for i, line in enumerate(lines)
              if not line.lstrip().startswith("--") and pattern.search(line)]
    merged, comment = {}, ""
    for index in naming:
        match = RULE_RE.match(lines[index])
        if not match:
            raise ValueError(f"monitors.lua: can't edit the rule for {monitor['name']}")
        merged.update(FIELD_RE.findall(match[1]))
        if match[2]:
            comment = f"  {match[2]}"
    merged.pop("disabled", None)
    merged["output"] = f'"{output}"'
    if off:
        merged["disabled"] = "true"
    keep = off or len(merged) > 1
    if naming:
        at = naming[-1]
        for index in reversed(naming):
            del lines[index]
        at -= len(naming) - 1
    else:
        rules = [i for i, line in enumerate(lines) if line.startswith("hl.monitor(")]
        at = rules[-1] + 1 if rules else len(lines)
    if keep:
        lines.insert(at, render_rule(merged) + comment)
    return "\n".join(lines), merged


def is_real(monitor):
    return not str(monitor.get("name", "")).startswith(("FALLBACK", "HEADLESS"))


def turn_on_rule(fields):
    """A live rule that turns a monitor on, with what its saved rule says."""
    defaults = {"mode": '"preferred"', "position": '"auto"', "scale": '"auto"'}
    literal = {k: v for k, v in fields.items() if LITERAL_RE.match(v)}
    return render_rule({**defaults, **literal, "disabled": "false"})


def cmd_power(name, state):
    """Turn a monitor on or off, and keep it that way across reloads."""
    if state not in ("on", "off"):
        raise ValueError("power takes on or off")
    off = state == "off"
    with monitors_lock():
        live = live_monitors()
        monitor = next((m for m in live if m["name"] == name), None)
        if not NAME_RE.match(name) or monitor is None:
            raise ValueError(f"unknown monitor: {name!r}")
        if load_trial():
            raise RuntimeError("a refresh-rate change is waiting for confirmation")
        others = [m for m in live if m["name"] != name and not m.get("disabled")]
        if off and not any(map(is_real, others)):
            raise RuntimeError("can't turn off the only active monitor")
        # The other monitors' rules are written too: taking over from Omarchy's
        # saved settings would otherwise put them back to Hyprland's defaults.
        targets = [validate(snapshot(m), live) for m in others]
        changed = {}

        def edit(text):
            text, changed["rule"] = set_disabled(text, monitor, live, off)
            return text

        persist(targets, live, edit=edit)
        rule = render_rule(changed["rule"]) if off else turn_on_rule(changed["rule"])
        output = hyprctl("eval", rule).strip()
        if output != "ok":
            raise RuntimeError(output or "hyprctl eval failed")
        sync_greeter()
        sync_boot()


def cmd_rescue():
    """With no monitor left on (its cable pulled while the others are off),
    turn them on again, for this session only."""
    with monitors_lock():
        live = [m for m in live_monitors() if is_real(m)]
        if any(not m.get("disabled") for m in live):
            return
        for monitor in live:
            if NAME_RE.match(monitor["name"]):
                hyprctl("eval", turn_on_rule({"output": f'"{monitor["name"]}"'}))


def persist(targets, previous, inputs=None, only=None, edit=None):
    """Write the targets' rules and the orientation block to monitors.lua.

    `targets` is every monitor, for the orientation block and GDK_SCALE;
    `only` names the monitors whose rules to rewrite (default: all of them).
    """
    path = Path(os.path.realpath(monitors_lua()))
    before = {m["name"]: m["scale"] for m in previous}
    scale_changed = any(abs(before.get(t["name"], t["scale"]) - t["scale"]) >= 0.001
                        for t in targets)
    text = path.read_text()
    rewrite = [t for t in targets if only is None or t["name"] in only]
    updated = update_rules(text, rewrite, gdk_scale_for(targets) if scale_changed else None)
    block = orientation_block(targets, bound_inputs() if inputs is None else inputs)
    updated = take_over_panel_settings(update_orientation_block(updated, block))
    if edit:
        updated = edit(updated)
    if updated == text:
        return
    # Hyprland reloads on every write, so swap the whole file in at once.
    _atomic_write_text(path, updated, mode=path.stat().st_mode & 0o777)


def greeter_line(monitor, desc=""):
    """One line of the login screen layout: NAME WxH@RATE X Y SCALE TRANSFORM [DESC]."""
    return (f'{monitor["name"]} {int(monitor["width"])}x{int(monitor["height"])}'
            f'@{float(monitor["refreshRate"]):.2f} {int(monitor["x"])} {int(monitor["y"])}'
            f' {float(monitor["scale"]):g} {int(monitor["transform"]) & 7}'
            + (f" {desc}" if desc else ""))


def sync_greeter(targets=(), live=None):
    """Mirror the session layout to the login screen, if greeter/install.sh ran.

    The greeter's Hyprland (greeter/hyprland.lua) reads this file as data, so a
    rotated monitor is rotated on the login screen too.
    """
    path = greeter_layout()
    if not path.parent.is_dir() or not os.access(path.parent, os.W_OK):
        return
    if live is None:
        live = live_monitors()
    chosen = {t["name"]: t for t in targets}
    with_desc = greeter_reads_descriptions()
    lines = []
    for monitor in live:
        if monitor.get("disabled"):
            continue
        merged = {**snapshot(monitor), **chosen.get(monitor["name"], {})}
        if NAME_RE.match(merged["name"]):
            desc = unique_description(monitor, live) if with_desc else ""
            lines.append(greeter_line(merged, desc))
    _atomic_write_text(path, "\n".join(lines) + "\n", mode=0o644)


def cmd_sync_greeter():
    sync_greeter()


def unique_serial(monitor, live):
    """The serial to find a monitor by at boot, or "" to fall back to its
    connector: missing, odd or shared serials can't tell monitors apart."""
    serial = str(monitor.get("serial") or "").strip()
    if not SERIAL_RE.match(serial):
        return ""
    if sum(str(m.get("serial") or "").strip() == serial for m in live) > 1:
        return ""
    return serial


def boot_line(monitor, serial=""):
    """One line of the boot splash layout: CONNECTOR TRANSFORM SERIAL ("-" for none)."""
    return f'{monitor["name"]} {int(monitor["transform"]) & 7} {serial or "-"}'


def sync_boot(targets=(), live=None):
    """Mirror each monitor's rotation to the boot splash, if boot/install.sh ran.

    boot/install.sh creates the file; a root service copies it to the ESP,
    where the splash in the initramfs reads it (boot/splash-rotate).
    """
    path = boot_layout()
    if not path.is_file() or not os.access(path.parent, os.W_OK):
        return
    if live is None:
        live = live_monitors()
    chosen = {t["name"]: t for t in targets}
    lines = []
    for monitor in live:
        if monitor.get("disabled"):
            continue
        merged = {**snapshot(monitor), **chosen.get(monitor["name"], {})}
        if NAME_RE.match(merged["name"]):
            lines.append(boot_line(merged, unique_serial(monitor, live)))
    text = "\n".join(lines) + "\n"
    try:
        if path.read_text() == text:
            return  # unchanged: don't wake the root service
    except OSError:
        pass
    _atomic_write_text(path, text, mode=0o644)


def cmd_sync_boot():
    sync_boot()


def cmd_state():
    trial = load_trial()
    monitors = []
    live = live_monitors()
    saved, fallback = read_vrr_rules(), global_vrr()
    for monitor in live:
        named = {"name": monitor["name"], "description": unique_description(monitor, live)}
        monitors.append({
            **snapshot(monitor),
            "vrr": vrr_for(named, saved, fallback),
            "vrrActive": bool(monitor.get("vrr")),
            "model": monitor.get("model", ""),
            "focused": bool(monitor.get("focused")),
            "enabled": not monitor.get("disabled"),
            "availableModes": monitor.get("availableModes", []),
        })
    folder = vertical_backgrounds_dir()
    print(json.dumps({"monitors": monitors,
                      "trialDeadline": trial["deadline"] if trial else 0,
                      "trialRate": trial.get("rate", "") if trial else "",
                      "verticalBackgrounds": {
                          "folder": str(folder).replace(str(Path.home()), "~", 1),
                          "count": len(vertical_images(folder)),
                      }}))


def read_brightness(name):
    try:
        result = subprocess.run(["omarchy-brightness-display", "--monitor", name],
                                capture_output=True, text=True, timeout=8)
        return int(result.stdout.split()[0])
    except (subprocess.SubprocessError, OSError, ValueError, IndexError):
        return None


def cmd_brightness():
    names = [m["name"] for m in live_monitors() if not m.get("disabled")]
    with ThreadPoolExecutor(max_workers=max(1, len(names))) as pool:
        print(json.dumps(dict(zip(names, pool.map(read_brightness, names)))))


def cmd_apply(raw):
    with monitors_lock():
        _apply(json.loads(raw))


def _apply(payload):
    live = live_monitors()
    targets = [validate(request, live) for request in payload["monitors"]]
    if not targets:
        raise ValueError("no monitors to apply")

    if not payload.get("trial"):
        apply_live(targets, live)
        persist(targets, live)
        sync_greeter(targets, live)
        sync_boot(targets, live)
        return

    if load_trial():
        raise RuntimeError("a refresh-rate change is already waiting for confirmation")
    token = uuid.uuid4().hex
    previous = [{**snapshot(m), "description": unique_description(m, live)}
                for m in live if not m.get("disabled")]
    rate = str(payload.get("trialRate", ""))[:16]
    if not rate and targets:
        rate = f"{float(targets[0]['refreshRate']):g}"
    _atomic_write_text(trial_path(), json.dumps({
        "token": token,
        "deadline": time.time() + TRIAL_SECONDS,
        "rate": rate,
        "previous": previous,
        "targets": targets,
        "notice": str(payload.get("notice", ""))[:200],
    }), mode=0o600)
    subprocess.Popen([sys.executable, "-B", __file__, "rollback", token],
                     start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        apply_live(targets, live)
    except Exception:
        trial_path().unlink(missing_ok=True)
        raise


def cmd_vrr(name, mode):
    """Set one monitor's variable refresh rate, live and in monitors.lua."""
    if not str(mode).isdigit() or int(mode) not in VRR_MODES:
        raise ValueError(f"bad vrr mode: {mode!r}")
    if not NAME_RE.match(str(name)):
        raise ValueError(f"unknown monitor: {name!r}")
    with monitors_lock():
        live = live_monitors()
        if not any(m["name"] == name and not m.get("disabled") for m in live):
            raise ValueError(f"unknown monitor: {name!r}")
        if load_trial():
            raise RuntimeError("a refresh-rate change is waiting for confirmation")
        # persist() builds the orientation block from every monitor it's given,
        # so hand it all of them, but rewrite only this one's rule: the others
        # keep theirs as written ("preferred", "auto", ...).
        targets = [validate(snapshot(m), live) for m in live if not m.get("disabled")]
        targets = [{**t, "vrr": int(mode)} if t["name"] == name else t for t in targets]
        target = next(t for t in targets if t["name"] == name)
        # Saved first: if the file can't take it, nothing changes live either.
        persist(targets, live, only={name})
        # Then the rule as it now stands in the file, every field of it.
        output = hyprctl("eval", render_rule(full_rule(target, rules_text()))).strip()
        if output != "ok":
            raise RuntimeError(output or "hyprctl eval failed")


def cmd_keep():
    with monitors_lock():
        _keep()


def _keep():
    trial = load_trial()
    if trial:
        trial_path().unlink(missing_ok=True)
        persist(trial["targets"], trial["previous"])
        sync_greeter(trial["targets"])
        sync_boot(trial["targets"])


def restore(trial):
    with monitors_lock():
        trial_path().unlink(missing_ok=True)
        apply_live(trial["previous"], live_monitors())


def cmd_revert():
    trial = load_trial()
    if trial:
        restore(trial)


def cmd_rollback(token):
    trial = load_trial()
    if not trial or trial["token"] != token:
        return
    time.sleep(max(0, trial["deadline"] - time.time()))
    trial = load_trial()
    if trial and trial["token"] == token:
        restore(trial)
        if trial.get("notice"):
            subprocess.run(["omarchy-notification-send", trial["notice"]], check=False)


# ---------- Scenes ----------
#
# A scene is how the desk looks for one kind of work: every monitor's mode,
# position, scale and orientation, its brightness, and, when those plugins
# are installed, the keyboard lights and the mini screen's picture. Monitors
# are matched by description, so a scene survives connector names moving.

PLUGINS = Path.home() / ".config/omarchy/plugins"
KBCTL = PLUGINS / "corico.keyboard" / "kbctl.py"
MINI_TOOL = Path.home() / ".local/bin/minipantalla"


def mini_tool_path():
    if os.access(MINI_TOOL, os.X_OK):
        return str(MINI_TOOL)
    return shutil.which("minipantalla")
MINI_SETTINGS = Path.home() / ".config/AppotechLCD/settings.ini"
SCENE_NAME_RE = re.compile(r"^[^\x00-\x1f\x7f]{1,40}$")
MAX_SCENES = 20


def state_dir():
    return Path(os.environ.get("DISPLAYCTL_STATE_DIR", Path.home() / ".local/state/corico.monitor"))


def scenes_path():
    return state_dir() / "scenes.json"


def write_private(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    _atomic_write_text(path, json.dumps(data), mode=0o600)


def read_private(path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def load_scenes():
    scenes = read_private(scenes_path(), [])
    return [s for s in scenes if isinstance(s, dict) and isinstance(s.get("name"), str)
            and SCENE_NAME_RE.match(s["name"]) and isinstance(s.get("monitors"), list)] \
        if isinstance(scenes, list) else []


def mini_screen():
    """What the mini screen shows: {"path", "fit"}, or None without the tool."""
    if not mini_tool_path():
        return None
    import configparser
    cp = configparser.ConfigParser()
    cp.optionxform = str
    try:
        cp.read(MINI_SETTINGS, encoding="utf-8")
        s = dict(cp["settings"]) if cp.has_section("settings") else {}
    except (OSError, configparser.Error):
        return None
    path = s.get("ResPath", "")
    return {"path": path, "fit": s.get("Fit", "cover")} if path and os.path.isfile(path) else None


def keyboard_snapshot():
    if not KBCTL.is_file():
        return None
    try:
        out = subprocess.run([sys.executable, "-B", str(KBCTL), "snapshot"], capture_output=True,
                             text=True, timeout=15)
        data = json.loads(out.stdout) if out.returncode == 0 else None
        return data if isinstance(data, dict) else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def match_monitor(saved, live):
    """The live monitor a saved one stands for: same description, else same connector."""
    desc = saved.get("description") or ""
    if desc:
        same = [m for m in live if description_of(m) == desc]
        if len(same) == 1:
            return same[0]
    return next((m for m in live if m["name"] == saved.get("name")), None)


def capture_scene(name):
    """How the monitors, the keyboard and the mini screen are set up now."""
    live = [m for m in live_monitors() if not m.get("disabled")]
    names = [m["name"] for m in live]
    with ThreadPoolExecutor(max_workers=max(1, len(names))) as pool:
        levels = dict(zip(names, pool.map(read_brightness, names)))
    rules, fallback = read_vrr_rules(), global_vrr()
    monitors = []
    for m in live:
        desc = unique_description(m, live)
        monitors.append({**snapshot(m), "description": desc, "model": m.get("model", ""),
                         "brightness": levels.get(m["name"]),
                         "vrr": vrr_for({"name": m["name"], "description": desc}, rules, fallback)})
    return {
        "name": name,
        "saved": time.time(),
        "monitors": monitors,
        "keyboard": keyboard_snapshot(),
        "screen": mini_screen(),
    }


def cmd_scene_save(name):
    if not SCENE_NAME_RE.match(name):
        raise ValueError("bad scene name")
    scene = capture_scene(name)
    scenes = [s for s in load_scenes() if s["name"] != name]
    if len(scenes) >= MAX_SCENES:
        raise ValueError(f"too many scenes (max {MAX_SCENES})")
    write_private(scenes_path(), scenes + [scene])


def cmd_scene_delete(name):
    write_private(scenes_path(), [s for s in load_scenes() if s["name"] != name])
    game = load_game()
    if game["scene"] == name:   # game mode had it: nothing is picked now
        write_private(game_path(), {**game, "scene": ""})
    plug = load_hotplug()
    if any(r["scene"] == name for r in plug["rules"]):   # nor for any set of monitors
        write_private(hotplug_path(), {**plug, "rules": [r for r in plug["rules"] if r["scene"] != name]})


def cmd_scene_apply(name):
    scene = next((s for s in load_scenes() if s["name"] == name), None)
    if scene is None:
        raise ValueError(f"no scene named {name!r}")
    apply_scene(scene)


def apply_scene(scene):
    """Sets up what a scene saved; a monitor that isn't plugged in is skipped."""
    with monitors_lock():
        _apply_scene_monitors(scene)
    _apply_scene_extras(scene)


def _apply_scene_monitors(scene):
    live = live_monitors()
    requests = []
    for saved in scene["monitors"]:
        monitor = match_monitor(saved, live)
        if monitor is None or monitor.get("disabled"):
            continue   # not connected now: the rest of the scene still applies
        requests.append({**saved, "name": monitor["name"]})
    targets = []
    for request in requests:
        target = validate(request, live)
        if request.get("vrr") in VRR_MODES and not isinstance(request.get("vrr"), bool):
            target["vrr"] = request["vrr"]
        targets.append(target)
    if targets:
        apply_live(targets, live)
        persist(targets, live)
        sync_greeter(targets, live)
        sync_boot(targets, live)


def _apply_scene_extras(scene):
    """Brightness, keyboard lights and mini screen: nothing in monitors.lua."""
    live = live_monitors()
    levels = {}
    for saved in scene["monitors"]:
        monitor = match_monitor(saved, live)
        if monitor is not None and not monitor.get("disabled") and isinstance(saved.get("brightness"), int):
            levels[monitor["name"]] = saved["brightness"]
    for monitor_name, level in levels.items():
        set_brightness(monitor_name, level)
    if levels:
        schedule_hold()   # a scene's brightness is a choice: the schedule waits
    kb = scene.get("keyboard")
    if isinstance(kb, dict) and KBCTL.is_file():
        subprocess.run([sys.executable, "-B", str(KBCTL), "restore", json.dumps(kb)],
                       capture_output=True, timeout=30, check=False)
    screen = scene.get("screen")
    tool = mini_tool_path()
    if isinstance(screen, dict) and tool and os.path.isfile(str(screen.get("path"))):
        fit = screen.get("fit") if screen.get("fit") in ("cover", "contain", "stretch") else "cover"
        subprocess.run([tool, "poner", screen["path"], "--fit", fit],
                       capture_output=True, timeout=30, check=False)


# ---------- Brightness through the day ----------
#
# A curve between a day and a night level: it rises over `ramp` minutes from
# sunrise and falls over `ramp` minutes from sunset, on every monitor that
# takes DDC/CI. A brightness set by hand (in the panel or by a scene) holds
# until the next change of phase.

SCHEDULE_DEFAULTS = {"enabled": False, "day": 80, "night": 30, "sunrise": "07:00",
                     "sunset": "20:00", "ramp": 60}
TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
SCHEDULE_TICK = 60


def schedule_path():
    return state_dir() / "brightness-schedule.json"


def clean_schedule(raw):
    out = dict(SCHEDULE_DEFAULTS)
    if not isinstance(raw, dict):
        return out
    if isinstance(raw.get("enabled"), bool):
        out["enabled"] = raw["enabled"]
    for key in ("day", "night"):
        if isinstance(raw.get(key), int) and 1 <= raw[key] <= 100:
            out[key] = raw[key]
    for key in ("sunrise", "sunset"):
        if isinstance(raw.get(key), str) and TIME_RE.match(raw[key]):
            out[key] = raw[key]
    if isinstance(raw.get("ramp"), int) and 0 <= raw["ramp"] <= 240:
        out["ramp"] = raw["ramp"]
    if isinstance(raw.get("holdPhase"), str):
        out["holdPhase"] = raw["holdPhase"][:40]
    return out


def load_schedule():
    return clean_schedule(read_private(schedule_path(), {}))


def to_minutes(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def schedule_level(s, now_min):
    """(brightness, phase) at now_min minutes after midnight."""
    rise, fall, ramp = to_minutes(s["sunrise"]), to_minutes(s["sunset"]), s["ramp"]
    since_rise = (now_min - rise) % 1440
    since_fall = (now_min - fall) % 1440
    day_length = (fall - rise) % 1440
    if since_rise < day_length:   # between sunrise and sunset
        if ramp and since_rise < ramp:
            return round(s["night"] + (s["day"] - s["night"]) * since_rise / ramp), "rise"
        return s["day"], "day"
    if ramp and since_fall < ramp:
        return round(s["day"] - (s["day"] - s["night"]) * since_fall / ramp), "set"
    return s["night"], "night"


def phase_key(s, now):
    """The current phase with its date, so a hold ends at the next phase."""
    lt = time.localtime(now)
    _, phase = schedule_level(s, lt.tm_hour * 60 + lt.tm_min)
    day = time.strftime("%Y-%m-%d", time.localtime(now - (12 * 3600 if phase == "night" and lt.tm_hour < 12 else 0)))
    return f"{day}/{'ramp' if phase in ('rise', 'set') else phase}"


def schedule_hold():
    s = load_schedule()
    if s["enabled"]:
        s["holdPhase"] = phase_key(s, time.time())
        write_private(schedule_path(), s)


def set_brightness(name, level):
    subprocess.run(["omarchy-brightness-display", "--no-osd", "--monitor", name, f"{level}%"],
                   capture_output=True, timeout=15, check=False)


def cmd_schedule_set(key, value):
    s = load_schedule()
    if key not in SCHEDULE_DEFAULTS:
        raise ValueError(f"unknown setting {key!r}")
    old = SCHEDULE_DEFAULTS[key]
    new = (value == "on") if isinstance(old, bool) else int(value) if isinstance(old, int) else value
    if isinstance(old, bool) and value not in ("on", "off"):
        raise ValueError(f"{key} takes on or off")
    s[key] = new
    checked = clean_schedule(s)
    if checked[key] != new:
        raise ValueError(f"bad value for {key}: {value!r}")
    checked.pop("holdPhase", None)   # a new curve applies right away
    write_private(schedule_path(), checked)


def cmd_brightness_hold():
    schedule_hold()


def cmd_schedule():
    """The service: follows the curve while the shell runs."""
    parent = os.getppid()
    applied = {}
    while os.getppid() == parent:
        s = load_schedule()
        now = time.time()
        if not s["enabled"]:
            applied = {}
        elif s.get("holdPhase") != phase_key(s, now):
            lt = time.localtime(now)
            level, _ = schedule_level(s, lt.tm_hour * 60 + lt.tm_min)
            try:
                names = [m["name"] for m in live_monitors() if not m.get("disabled")]
            except (OSError, ValueError, subprocess.SubprocessError):
                names = []
            dimmed = load_dimmed()
            for name in names:
                if applied.get(name) == level:
                    continue
                if name in dimmed:   # dimmed for lack of focus: it comes back to the curve's level
                    dimmed[name] = level
                    save_dimmed(dimmed)
                    applied[name] = level
                    continue
                # Moved by hand since the curve last set it (the brightness
                # keys, say): that holds until the next phase, like the panel.
                if name in applied and read_brightness(name) not in (applied[name], None):
                    schedule_hold()
                    applied = {}
                    break
                set_brightness(name, level)
                applied[name] = level
        else:
            applied = {}   # held: when the hold ends, set every monitor again
        for _ in range(SCHEDULE_TICK):
            if os.getppid() != parent:
                return
            time.sleep(1)
            if load_schedule() != s:   # changed in the panel: act now
                break


# ---------- Game mode ----------
#
# While a game is open, a scene chosen in the panel applies; when the last game
# closes, the setup from before comes back. Omarchy tags game windows "game"
# (Steam and Proton games, and others it knows). A game has to stay open a few
# seconds before the scene applies, so a launcher's splash doesn't trigger it,
# and be gone a little longer before the setup comes back, so a game that
# restarts or swaps windows while loading doesn't make it flap.

GAME_DEFAULTS = {"enabled": False, "scene": ""}
GAME_ENTER_SECONDS = 3
GAME_LEAVE_SECONDS = 15
GAME_RECHECK_SECONDS = 30   # in case an event was missed
GAME_EVENTS = {"openwindow", "closewindow", "activewindow", "movewindow", "movewindowv2"}


def game_path():
    return state_dir() / "game-mode.json"


def game_before_path():
    """The setup from before the game, kept until the game ends."""
    return state_dir() / "game-before.json"


def clean_game(raw):
    out = dict(GAME_DEFAULTS)
    if isinstance(raw, dict):
        if isinstance(raw.get("enabled"), bool):
            out["enabled"] = raw["enabled"]
        if isinstance(raw.get("scene"), str) and (raw["scene"] == "" or SCENE_NAME_RE.match(raw["scene"])):
            out["scene"] = raw["scene"]
    return out


def load_game():
    return clean_game(read_private(game_path(), {}))


def game_windows(clients):
    """The classes of the game windows in `hyprctl clients -j`."""
    out = []
    for c in clients if isinstance(clients, list) else []:
        if not isinstance(c, dict) or c.get("hidden"):
            continue
        tags = c.get("tags") if isinstance(c.get("tags"), list) else []
        if any(isinstance(t, str) and t.rstrip("*") == "game" for t in tags):
            out.append(str(c.get("class") or "?")[:60])
    return out


def running_games():
    """Classes of the open game windows, or None if Hyprland can't be asked."""
    try:
        out = subprocess.run(["hyprctl", "clients", "-j"], capture_output=True, text=True, timeout=5)
        return game_windows(json.loads(out.stdout)) if out.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


class GameMode:
    """When to set the game scene up and when to bring the setup back."""

    def __init__(self, on):
        self.on = on          # the game scene is set up
        self.seen = None      # since when a game is open, while off
        self.gone = None      # since when no game is open, while on

    def step(self, present, now):
        """"enter", "leave" or None."""
        if present:
            self.gone = None
            if not self.on:
                self.seen = self.seen or now
                if now - self.seen >= GAME_ENTER_SECONDS:
                    self.on, self.seen = True, None
                    return "enter"
        else:
            self.seen = None
            if self.on:
                self.gone = self.gone or now
                if now - self.gone >= GAME_LEAVE_SECONDS:
                    self.on, self.gone = False, None
                    return "leave"
        return None

    def timeout(self, now):
        """How long to sleep before something is due by the clock alone."""
        due = [GAME_RECHECK_SECONDS]
        if self.seen is not None:
            due.append(self.seen + GAME_ENTER_SECONDS - now)
        if self.gone is not None:
            due.append(self.gone + GAME_LEAVE_SECONDS - now)
        return max(0.1, min(due))


def emit(obj):
    print(json.dumps(obj), flush=True)


def enter_game(settings, games):
    scene = next((s for s in load_scenes() if s["name"] == settings["scene"]), None)
    if scene is None:
        return   # no scene chosen, or it was deleted: nothing to set up
    if not game_before_path().exists():   # a restart mid-game keeps the first one
        write_private(game_before_path(), capture_scene("before game"))
    apply_scene(scene)
    emit({"kind": "game", "on": True, "scene": scene["name"], "game": games[0] if games else ""})


def leave_game():
    """Brings back the setup from before the game, if there is one."""
    before = read_private(game_before_path(), None)
    if not isinstance(before, dict):
        return False
    try:
        if isinstance(before.get("monitors"), list):
            apply_scene(before)
    finally:
        game_before_path().unlink(missing_ok=True)
    return True


def watch_hypr_events(wake, events=GAME_EVENTS):
    """Sets wake on each of Hyprland's events named in events, reconnecting as needed."""
    import socket
    while True:
        sig, runtime = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"), os.environ.get("XDG_RUNTIME_DIR")
        if sig and runtime:
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                    s.connect(os.path.join(runtime, "hypr", sig, ".socket2.sock"))
                    buf = b""
                    while True:
                        chunk = s.recv(65536)
                        if not chunk:
                            break
                        buf += chunk
                        *lines, buf = buf.split(b"\n")
                        if any(line.split(b">>", 1)[0].decode("ascii", "replace") in events for line in lines):
                            wake.set()
            except OSError:
                pass
        time.sleep(5)


def cmd_game():
    """The service: sets the game scene up while a game is open."""
    import threading
    parent = os.getppid()
    wake = threading.Event()
    threading.Thread(target=watch_hypr_events, args=(wake,), daemon=True).start()
    mode = GameMode(game_before_path().exists())
    while os.getppid() == parent:
        games = running_games()
        if games is not None:
            action = mode.step(bool(games), time.time())
            if action == "enter":
                enter_game(load_game(), games)
            elif action == "leave" and leave_game():
                emit({"kind": "game", "on": False})
        wake.wait(mode.timeout(time.time()))
        wake.clear()


def cmd_game_set(key, value):
    g = load_game()
    if key == "enabled":
        if value not in ("on", "off"):
            raise ValueError("enabled takes on or off")
        g["enabled"] = value == "on"
    elif key == "scene":
        if value and not any(s["name"] == value for s in load_scenes()):
            raise ValueError(f"no scene named {value!r}")
        g["scene"] = value
    else:
        raise ValueError(f"unknown setting {key!r}")
    write_private(game_path(), g)
    if not g["enabled"]:
        leave_game()   # turned off mid-game: the setup from before comes back


# ---------- A scene for each set of monitors ----------
#
# A scene can be tied to the monitors plugged in when it's picked. When
# monitors are plugged or unplugged and the set matches one tied to a scene,
# that scene applies. Monitors are named by description (connector when two
# share one), and a monitor a scene turned off still counts as plugged in.

HOTPLUG_DEFAULTS = {"enabled": False, "rules": []}
HOTPLUG_EVENTS = {"monitoradded", "monitoraddedv2", "monitorremoved", "monitorremovedv2"}
HOTPLUG_SETTLE_SECONDS = 2   # a dock brings several monitors at once
MAX_HOTPLUG_RULES = 20


def hotplug_path():
    return state_dir() / "hotplug.json"


def hotplug_last_path():
    return state_dir() / "hotplug-last.json"   # the set of monitors last acted on


def clean_hotplug(raw):
    out = {"enabled": False, "rules": []}
    if not isinstance(raw, dict):
        return out
    out["enabled"] = raw.get("enabled") is True
    seen = set()
    for r in raw.get("rules") if isinstance(raw.get("rules"), list) else []:
        if not isinstance(r, dict):
            continue
        monitors, scene = r.get("monitors"), r.get("scene")
        if (not isinstance(monitors, list) or not monitors or len(monitors) > 16
                or not all(isinstance(m, str) and DESC_RE.match(m) for m in monitors)
                or not isinstance(scene, str) or not SCENE_NAME_RE.match(scene)):
            continue
        key = tuple(sorted(monitors))
        if key in seen or len(out["rules"]) >= MAX_HOTPLUG_RULES:
            continue
        seen.add(key)
        out["rules"].append({"monitors": list(key), "scene": scene})
    return out


def load_hotplug():
    return clean_hotplug(read_private(hotplug_path(), {}))


def plugged_set(live):
    """The monitors plugged in, as a sorted list of names that last across reboots."""
    return sorted(unique_description(m, live) or m["name"] for m in live)


def scene_for(settings, plugged):
    """The name of the scene tied to this set of monitors, or ""."""
    return next((r["scene"] for r in settings["rules"] if r["monitors"] == plugged), "")


def on_plugged(plugged):
    """Applies the scene tied to a new set of monitors. Mid-game it becomes the
    setup that comes back after the game instead, and the game's stays."""
    last = read_private(hotplug_last_path(), None)
    write_private(hotplug_last_path(), plugged)
    if last is None or last == plugged:
        return   # the first look only remembers; nothing changed otherwise
    name = scene_for(load_hotplug(), plugged)
    scene = next((s for s in load_scenes() if s["name"] == name), None)
    if scene is None:
        return
    if game_before_path().exists():
        write_private(game_before_path(), {**scene, "name": "before game"})
    else:
        apply_scene(scene)
    emit({"kind": "hotplug", "scene": scene["name"]})


def cmd_hotplug():
    """The service: a scene for each set of monitors."""
    import threading
    parent = os.getppid()
    wake = threading.Event()
    threading.Thread(target=watch_hypr_events, args=(wake, HOTPLUG_EVENTS), daemon=True).start()
    while os.getppid() == parent:
        try:
            on_plugged(plugged_set(live_monitors()))
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            print(f"hotplug: {error}", file=sys.stderr, flush=True)
        wake.wait()
        # Let the rest of a dock's monitors arrive before looking.
        while True:
            wake.clear()
            if not wake.wait(HOTPLUG_SETTLE_SECONDS):
                break


def cmd_hotplug_set(key, value):
    h = load_hotplug()
    if key == "enabled":
        if value not in ("on", "off"):
            raise ValueError("enabled takes on or off")
        h["enabled"] = value == "on"
        if h["enabled"]:   # from now on: the monitors plugged in now are where it starts
            write_private(hotplug_last_path(), plugged_set(live_monitors()))
    elif key == "scene":   # tie a scene to the monitors plugged in now ("" unties them)
        if value and not any(s["name"] == value for s in load_scenes()):
            raise ValueError(f"no scene named {value!r}")
        plugged = plugged_set(live_monitors())
        rules = [r for r in h["rules"] if r["monitors"] != plugged]
        if value:
            if len(rules) >= MAX_HOTPLUG_RULES:
                raise ValueError(f"too many sets of monitors (max {MAX_HOTPLUG_RULES})")
            rules.append({"monitors": plugged, "scene": value})
        h["rules"] = rules
    else:
        raise ValueError(f"unknown setting {key!r}")
    write_private(hotplug_path(), h)


def hotplug_extras():
    h = load_hotplug()
    try:
        live = live_monitors()
    except (OSError, ValueError, subprocess.SubprocessError):
        live = []
    plugged = plugged_set(live) if live else []
    return {"enabled": h["enabled"], "scene": scene_for(h, plugged),
            "monitors": [str(m.get("model") or m.get("name") or "?")[:40] for m in live],
            "others": sum(r["monitors"] != plugged for r in h["rules"])}


def scene_matches(scene, live, vrr_rules, vrr_fallback):
    """True when `scene`'s saved monitors match the currently active monitors."""
    active_live = [m for m in live if not m.get("disabled")]
    if not active_live or not scene.get("monitors"):
        return False
    matched_names = set()
    for saved in scene["monitors"]:
        mon = match_monitor(saved, active_live)
        if mon is None:
            continue
        matched_names.add(mon["name"])
        if int(mon.get("width", 0)) != int(saved.get("width", 0)):
            return False
        if int(mon.get("height", 0)) != int(saved.get("height", 0)):
            return False
        if abs(float(mon.get("refreshRate", 0)) - float(saved.get("refreshRate", 0))) > 0.5:
            return False
        if abs(float(mon.get("scale", 1)) - float(saved.get("scale", 1))) > 0.02:
            return False
        if int(mon.get("transform", 0)) != int(saved.get("transform", 0)):
            return False
        if saved.get("vrr") in VRR_MODES and not isinstance(saved.get("vrr"), bool):
            desc = unique_description(mon, live)
            cur_vrr = vrr_for({"name": mon["name"], "description": desc}, vrr_rules, vrr_fallback)
            if cur_vrr != saved["vrr"]:
                return False
    return len(matched_names) == len(active_live)


def active_scene_name(scenes):
    if not scenes:
        return ""
    try:
        live = live_monitors()
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""
    vrr_rules, vrr_fallback = read_vrr_rules(), global_vrr()
    for s in scenes:
        if scene_matches(s, live, vrr_rules, vrr_fallback):
            return s["name"]
    return ""


def _hyprsunset_temp():
    try:
        out = hyprctl("hyprsunset", "temperature")
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"\d+", out or "")
    return int(m.group(0)) if m else None


def nightlight_status():
    available = bool(shutil.which("hyprsunset"))
    temp = _hyprsunset_temp() if available else None
    enabled = temp is not None and temp < 6000
    return {
        "available": available,
        "enabled": enabled,
        "temperature": temp if enabled else 4000,
    }


def cmd_nightlight(action, value=None):
    if action not in ("on", "off", "set"):
        raise ValueError("nightlight takes on, off, or set")
    if not shutil.which("hyprsunset"):
        raise RuntimeError("hyprsunset is not installed")

    if action == "off":
        try:
            hyprctl("hyprsunset", "temperature", "6500")
            hyprctl("hyprsunset", "identity")
        except (OSError, subprocess.SubprocessError):
            pass
    else:
        target = 4000 if value is None else int(value)
        target = max(2500, min(6000, target))
        running = subprocess.run(["pgrep", "-x", "hyprsunset"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
        starting = not running
        if starting:
            launcher = ["uwsm-app", "--", "hyprsunset"] if shutil.which("uwsm-app") else ["hyprsunset"]
            subprocess.Popen(launcher, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        for _ in range(10):
            try:
                hyprctl("hyprsunset", "temperature", str(target))
            except (OSError, subprocess.SubprocessError):
                pass
            if not starting and _hyprsunset_temp() == target:
                break
            time.sleep(0.2)
            if _hyprsunset_temp() == target:
                break

    if shutil.which("omarchy-shell"):
        subprocess.Popen(["omarchy-shell", "-q", "nightlight", "refresh"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def cmd_extras():
    scenes = load_scenes()
    print(json.dumps({"scenes": [
        {"name": s["name"], "keyboard": bool(s.get("keyboard")), "screen": bool(s.get("screen")),
         "monitors": [str(m.get("model") or m.get("name") or "?")[:40] for m in s["monitors"]],
         "vrr": [str(m.get("model") or m.get("name") or "?")[:40] for m in s["monitors"]
                 if m.get("vrr") in (1, 2, 3) and not isinstance(m.get("vrr"), bool)]}
        for s in scenes],
        "activeScene": active_scene_name(scenes),
        "nightlight": nightlight_status(),
        "schedule": load_schedule(),
        "game": {**load_game(), "active": game_before_path().exists()},
        "hotplug": hotplug_extras(),
        "dim": {**load_dim(), "dimmed": sorted(load_dimmed())},
        "edges": edges_on(rules_text()),
        "keyboard": KBCTL.is_file(), "screen": os.access(MINI_TOOL, os.X_OK)}))


# ---------- Dim the monitors you don't use ----------
#
# A monitor that hasn't had the focus for a while (no window focused on it,
# the cursor elsewhere) goes down to a low brightness over DDC/CI, and comes
# back to its own the moment it gets the focus again. The levels to come back
# to are kept in dimmed.json, so a restart of the shell (or turning it off)
# brings them back. It leaves game mode alone, and the brightness curve moves
# the level a dimmed monitor comes back to instead of lighting it up.

DIM_DEFAULTS = {"enabled": False, "minutes": 10, "level": 25}
DIM_EVENTS = {"focusedmon", "focusedmonv2", "activewindow", "activewindowv2", "workspace", "workspacev2",
              "monitoradded", "monitoraddedv2", "monitorremoved", "monitorremovedv2"}
DIM_RECHECK_SECONDS = 30


def dim_path():
    return state_dir() / "dim.json"


def dimmed_path():
    return state_dir() / "dimmed.json"


def clean_dim(raw):
    out = dict(DIM_DEFAULTS)
    if not isinstance(raw, dict):
        return out
    if isinstance(raw.get("enabled"), bool):
        out["enabled"] = raw["enabled"]
    if isinstance(raw.get("minutes"), int) and 1 <= raw["minutes"] <= 240:
        out["minutes"] = raw["minutes"]
    if isinstance(raw.get("level"), int) and 1 <= raw["level"] <= 90:
        out["level"] = raw["level"]
    return out


def load_dim():
    return clean_dim(read_private(dim_path(), {}))


def load_dimmed():
    """{monitor name: the brightness it comes back to}."""
    raw = read_private(dimmed_path(), {})
    if not isinstance(raw, dict):
        return {}
    return {k: v for k, v in list(raw.items())[:16]
            if isinstance(k, str) and NAME_RE.match(k) and isinstance(v, int) and 1 <= v <= 100}


def save_dimmed(dimmed):
    if dimmed:
        write_private(dimmed_path(), dimmed)
    else:
        dimmed_path().unlink(missing_ok=True)


def cmd_dim_set(key, value):
    d = load_dim()
    if key not in DIM_DEFAULTS:
        raise ValueError(f"unknown setting {key!r}")
    old = DIM_DEFAULTS[key]
    if isinstance(old, bool):
        if value not in ("on", "off"):
            raise ValueError(f"{key} takes on or off")
        new = value == "on"
    else:
        new = int(value)
    d[key] = new
    checked = clean_dim(d)
    if checked[key] != new:
        raise ValueError(f"bad value for {key}: {value!r}")
    write_private(dim_path(), checked)


class Dimmer:
    """Which monitors to dim and which to bring back, from when each last had
    the focus. Pure: the service reads and writes the brightness."""

    def __init__(self, now):
        self.seen = {}   # monitor name: when it last had the focus

    def step(self, names, focused, dimmed, settings, now, playing):
        """([names to dim], [names to bring back])."""
        for name in names:
            self.seen.setdefault(name, now)   # a monitor just found counts as seen now
        if focused:
            self.seen[focused] = now
        back = [n for n in dimmed if n == focused or n not in names or not settings["enabled"] or playing]
        if not settings["enabled"] or playing or len(names) < 2:
            return [], back
        idle = settings["minutes"] * 60
        dim = [n for n in names if n != focused and n not in dimmed and now - self.seen[n] >= idle]
        return dim, back

    def timeout(self, names, focused, dimmed, settings, now):
        due = [DIM_RECHECK_SECONDS]
        if settings["enabled"]:
            for n in names:
                if n != focused and n not in dimmed:
                    due.append(self.seen.get(n, now) + settings["minutes"] * 60 - now)
        return max(0.5, min(due))


def focused_and_names():
    """(the focused monitor's name, the names of the monitors that are on), or None."""
    try:
        live = [m for m in live_monitors() if not m.get("disabled")]
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    names = [str(m.get("name")) for m in live if NAME_RE.match(str(m.get("name") or ""))]
    focused = next((str(m.get("name")) for m in live if m.get("focused")), None)
    return focused, names


def bring_back(name, dimmed, level):
    """Back to the brightness it had, unless it was moved by hand while dimmed."""
    now_level = read_brightness(name)
    if now_level is None or abs(now_level - level) <= 1:
        set_brightness(name, dimmed[name])
    dimmed.pop(name, None)


def cmd_dim():
    """The service: dims the monitors that don't have the focus."""
    import signal
    import threading
    parent = os.getppid()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    wake = threading.Event()
    threading.Thread(target=watch_hypr_events, args=(wake, DIM_EVENTS), daemon=True).start()
    dimmer = Dimmer(time.time())
    dimmed = load_dimmed()
    settings = load_dim()
    try:
        while os.getppid() == parent:
            now = time.time()
            settings = load_dim()
            found = focused_and_names()
            if found is not None:
                focused, names = found
                to_dim, back = dimmer.step(names, focused, dimmed, settings, now, game_before_path().exists())
                for name in back:
                    if name in names:
                        bring_back(name, dimmed, settings["level"])
                    else:
                        dimmed.pop(name, None)   # unplugged: nothing to bring back
                for name in to_dim:
                    level = read_brightness(name)
                    if level is None or level <= settings["level"]:
                        dimmer.seen[name] = now   # no DDC/CI, or already that low: look again later
                        continue
                    dimmed[name] = level
                    save_dimmed(dimmed)
                    set_brightness(name, settings["level"])
                if back:
                    save_dimmed(dimmed)
                wait = dimmer.timeout(names, focused, dimmed, settings, time.time())
            else:
                wait = DIM_RECHECK_SECONDS
            wake.wait(wait)
            wake.clear()
    finally:   # turned off or the shell going away: every monitor back as it was
        for name in list(dimmed):
            bring_back(name, dimmed, settings["level"])
        save_dimmed(dimmed)


COMMANDS = {"state": cmd_state, "brightness": cmd_brightness, "apply": cmd_apply,
            "keep": cmd_keep, "revert": cmd_revert, "rollback": cmd_rollback,
            "sync-greeter": cmd_sync_greeter, "sync-boot": cmd_sync_boot,
            "vrr": cmd_vrr, "power": cmd_power, "rescue": cmd_rescue, "extras": cmd_extras, "scene-save": cmd_scene_save, "scene-apply": cmd_scene_apply,
            "scene-delete": cmd_scene_delete, "schedule": cmd_schedule, "schedule-set": cmd_schedule_set,
            "brightness-hold": cmd_brightness_hold, "game": cmd_game, "game-set": cmd_game_set,
            "hotplug": cmd_hotplug, "hotplug-set": cmd_hotplug_set,
            "dim": cmd_dim, "dim-set": cmd_dim_set, "edges": cmd_edges,
            "nightlight": cmd_nightlight}

if __name__ == "__main__":
    try:
        COMMANDS[sys.argv[1]](*sys.argv[2:])
    except Exception as error:  # Shown in the panel, so keep it one line.
        print(str(error).splitlines()[0] if str(error) else repr(error), file=sys.stderr)
        sys.exit(1)
