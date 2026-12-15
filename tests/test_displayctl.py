import importlib.util
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True   # a .pyc in the plugin folder reloads the shell

spec = importlib.util.spec_from_file_location(
    "displayctl", Path(__file__).parent.parent / "displayctl.py")
d = importlib.util.module_from_spec(spec)
spec.loader.exec_module(d)

STOCK = '''-- Configure a specific monitor.
-- hl.monitor({ output = "DP-1", mode = "2560x1440@144", position = "0x0", scale = 1 })
local omarchy_monitor_scale = "auto"
hl.monitor({ output = "", mode = "preferred", position = "auto", scale = omarchy_monitor_scale })

local omarchy_gdk_scale = 2
hl.env("GDK_SCALE", tostring(omarchy_gdk_scale))'''
TARGET = {"name": "DP-1", "width": 1920, "height": 1080, "refreshRate": 165.0,
          "x": 0, "y": 0, "scale": 1.25, "transform": 1}
LIVE = [{"name": "DP-1", "width": 1920, "height": 1080, "refreshRate": 60.0, "x": 0, "y": 0,
         "scale": 1, "transform": 0, "availableModes": ["1920x1080@165.00Hz", "1920x1080@60.00Hz"]}]
RULE = 'hl.monitor({ output = "DP-1", mode = "1920x1080@165.00", position = "0x0", scale = 1.25, transform = 1 })'


class Rules(unittest.TestCase):
    def test_adds_after_catch_all_and_skips_comments(self):
        lines = d.update_rules(STOCK, [TARGET]).split("\n")
        self.assertEqual(lines[4], RULE)
        self.assertTrue(lines[1].startswith("-- hl.monitor"))
        self.assertTrue(lines[3].startswith('hl.monitor({ output = ""'))

    def test_second_save_updates_in_place(self):
        once = d.update_rules(STOCK, [TARGET])
        twice = d.update_rules(once, [{**TARGET, "x": 1080}])
        self.assertEqual(twice.count('output = "DP-1", mode'), 2)  # comment + rule
        self.assertIn('position = "1080x0"', twice)

    def test_keeps_extra_fields_and_comment(self):
        text = 'hl.monitor({ output = "DP-1", mode = "preferred", vrr = 1 }) -- gaming'
        result = d.update_rules(text, [TARGET])
        self.assertIn("vrr = 1", result)
        self.assertTrue(result.endswith("-- gaming"))

    def test_refuses_multiline_rule(self):
        with self.assertRaises(ValueError):
            d.update_rules('hl.monitor({\n  output = "DP-1",\n})', [TARGET])

    def test_gdk_scale(self):
        self.assertIn("omarchy_gdk_scale = 1\n", d.update_rules(STOCK, [TARGET], 1))
        self.assertEqual(d.gdk_scale_for([TARGET, {**TARGET, "scale": 2}]), 1)


LANDSCAPE = {**TARGET, "name": "DP-3", "x": 1080, "transform": 0}
WORKSPACE_RULE = ('hl.workspace_rule({ workspace = "m[DP-1]", '
                  'layout_opts = { orientation = "top", direction = "down" } })')


class Orientation(unittest.TestCase):
    def test_vertical_monitor_gets_a_workspace_rule(self):
        block = d.orientation_block([TARGET, LANDSCAPE], {})
        self.assertEqual(block, [d.BLOCK_START, WORKSPACE_RULE, d.BLOCK_END])

    def test_nothing_to_adapt_means_no_block(self):
        self.assertEqual(d.orientation_block([LANDSCAPE], {}), [])
        flipped = {**LANDSCAPE, "transform": 2}
        self.assertEqual(d.orientation_block([flipped], {}), [])

    def test_bound_inputs_follow_their_monitor(self):
        flipped = {**LANDSCAPE, "transform": 2}
        block = d.orientation_block([TARGET, flipped], {"tablet": "DP-1", "touchdevice": "DP-3"})
        self.assertIn("hl.config({ input = { tablet = { transform = 1 } } })", block)
        self.assertIn("hl.config({ input = { touchdevice = { transform = 2 } } })", block)

    def test_input_on_upright_or_missing_monitor_is_left_alone(self):
        block = d.orientation_block([TARGET, LANDSCAPE], {"tablet": "DP-3", "touchdevice": "HDMI-A-1"})
        self.assertEqual(block, [d.BLOCK_START, WORKSPACE_RULE, d.BLOCK_END])

    def test_block_goes_after_the_monitor_rules(self):
        text = d.update_rules(STOCK, [TARGET])
        lines = d.update_orientation_block(text, d.orientation_block([TARGET], {})).split("\n")
        at = lines.index(d.BLOCK_START)
        self.assertEqual(lines[at - 1], RULE)
        self.assertEqual(lines[at + 1], WORKSPACE_RULE)

    def test_block_is_replaced_in_place_and_removed(self):
        text = d.update_rules(STOCK, [TARGET])
        once = d.update_orientation_block(text, d.orientation_block([TARGET], {}))
        twice = d.update_orientation_block(once, d.orientation_block([TARGET], {}))
        self.assertEqual(once, twice)
        self.assertEqual(d.update_orientation_block(once, []), text)

    def test_new_monitor_rule_lands_before_the_block(self):
        text = d.update_orientation_block(d.update_rules(STOCK, [TARGET]),
                                          d.orientation_block([TARGET], {}))
        lines = d.update_rules(text, [LANDSCAPE]).split("\n")
        self.assertLess(next(i for i, l in enumerate(lines) if 'output = "DP-3"' in l),
                        lines.index(d.BLOCK_START))

    def test_persist_writes_the_block(self):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "monitors.lua"
            path.write_text(STOCK)
            os.environ["DISPLAYCTL_MONITORS_LUA"] = str(path)
            try:
                d.persist([TARGET], [TARGET], inputs={})
                self.assertIn(WORKSPACE_RULE, path.read_text())
                d.persist([{**TARGET, "transform": 0}], [TARGET], inputs={})
                self.assertNotIn(d.BLOCK_START, path.read_text())
                self.assertIn("omarchy_gdk_scale = 2", path.read_text())
            finally:
                del os.environ["DISPLAYCTL_MONITORS_LUA"]


class Edges(unittest.TestCase):
    def test_on_adds_the_block_at_the_end_and_off_takes_it_back(self):
        text = d.update_rules(STOCK, [TARGET]) + "\n"
        on = d.update_edges_block(text, True)
        self.assertTrue(d.edges_on(on))
        self.assertIn(f'pcall(dofile, "{d.edges_script()}")', on)
        self.assertTrue(on.endswith(d.BLOCK_END + "\n"))
        self.assertEqual(d.update_edges_block(on, True), on)
        self.assertEqual(d.update_edges_block(on, False), text)
        self.assertFalse(d.edges_on(text))

    def test_a_file_without_a_last_newline_comes_back_the_same(self):
        text = d.update_rules(STOCK, [TARGET])
        self.assertFalse(text.endswith("\n"))
        on = d.update_edges_block(text, True)
        self.assertTrue(on.endswith(d.BLOCK_END))
        self.assertEqual(d.update_edges_block(on, False), text)

    def test_orientation_block_leaves_it_alone(self):
        text = d.update_edges_block(d.update_rules(STOCK, [TARGET]), True)
        both = d.update_orientation_block(text, d.orientation_block([TARGET], {}))
        self.assertTrue(d.edges_on(both))
        self.assertIn(WORKSPACE_RULE, both)
        cleared = d.update_orientation_block(both, [])
        self.assertEqual(cleared, text)
        off = d.update_edges_block(both, False)
        self.assertIn(WORKSPACE_RULE, off)
        self.assertFalse(d.edges_on(off))
        self.assertEqual(off.count(d.BLOCK_END), 1)

    def test_new_monitor_rule_lands_before_it(self):
        text = d.update_edges_block(d.update_rules(STOCK, [TARGET]), True)
        lines = d.update_rules(text, [LANDSCAPE]).split("\n")
        self.assertLess(next(i for i, l in enumerate(lines) if 'output = "DP-3"' in l),
                        lines.index(d.EDGES_START))

    def test_refuses_a_folder_that_would_break_the_lua_string(self):
        self.assertFalse(d.LUA_PATH_RE.match('/home/a"b/edges.lua'))
        self.assertFalse(d.LUA_PATH_RE.match("/home/a\nb/edges.lua"))
        self.assertTrue(d.LUA_PATH_RE.match("/home/me/.config/omarchy/plugins/corico.monitor/edges.lua"))

    def test_command_writes_monitors_lua(self):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "monitors.lua"
            path.write_text(STOCK + "\n")
            os.environ["DISPLAYCTL_MONITORS_LUA"] = str(path)
            os.environ["DISPLAYCTL_STATE_DIR"] = folder
            try:
                d.cmd_edges("on")
                self.assertTrue(d.edges_on(path.read_text()))
                d.cmd_edges("off")
                self.assertEqual(path.read_text(), STOCK + "\n")
                with self.assertRaises(ValueError):
                    d.cmd_edges("maybe")
            finally:
                del os.environ["DISPLAYCTL_MONITORS_LUA"]
                del os.environ["DISPLAYCTL_STATE_DIR"]


class PanelSettings(unittest.TestCase):
    def test_adds_the_switch_before_the_first_rule(self):
        lines = d.take_over_panel_settings(STOCK).split("\n")
        self.assertEqual(lines[3], d.PANEL_SETTINGS)
        self.assertTrue(lines[4].startswith("hl.monitor("))

    def test_uncomments_the_stock_line(self):
        text = "-- omarchy_monitor_panel_settings = false\n" + STOCK
        lines = d.take_over_panel_settings(text).split("\n")
        self.assertEqual(lines[0], d.PANEL_SETTINGS)
        self.assertEqual(sum(d.PANEL_SETTINGS in l for l in lines), 1)

    def test_turns_a_true_into_false_and_leaves_false_alone(self):
        flipped = d.take_over_panel_settings("omarchy_monitor_panel_settings = true\n" + STOCK)
        self.assertTrue(flipped.startswith(d.PANEL_SETTINGS + "\n"))
        self.assertEqual(d.take_over_panel_settings(flipped), flipped)

    def test_persist_switches_it_off(self):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "monitors.lua"
            path.write_text(STOCK)
            os.environ["DISPLAYCTL_MONITORS_LUA"] = str(path)
            try:
                d.persist([TARGET], [TARGET], inputs={})
                self.assertIn(d.PANEL_SETTINGS, path.read_text())
            finally:
                del os.environ["DISPLAYCTL_MONITORS_LUA"]


BENQ = "BNQ BenQ EX240N ETT3R00580SL0"
HP = "Hewlett Packard HP Z24i CNK4490MRG"
NAMED = {**TARGET, "description": BENQ}
DESC_RULE = ('hl.monitor({ output = "desc:' + BENQ + '", mode = "1920x1080@165.00", '
             'position = "0x0", scale = 1.25, transform = 1 })')


class RulesByDescription(unittest.TestCase):
    def test_writes_rule_by_description(self):
        self.assertEqual(d.update_rules(STOCK, [NAMED]).split("\n")[4], DESC_RULE)

    def test_updates_existing_description_rule(self):
        once = d.update_rules(STOCK, [NAMED])
        twice = d.update_rules(once, [{**NAMED, "name": "DP-3", "x": 1080}])
        self.assertEqual(twice.count('output = "desc:'), 1)
        self.assertIn('position = "1080x0"', twice)
        self.assertNotIn('output = "DP-3"', twice)

    def test_folds_connector_rule_into_description_rule(self):
        text = STOCK + '\nhl.monitor({ output = "DP-1", mode = "preferred", vrr = 1 })  -- desk'
        result = d.update_rules(text, [NAMED])
        rules = [l for l in result.split("\n") if l.startswith("hl.monitor({ output = \"desc:")]
        self.assertEqual(len(rules), 1)
        self.assertIn("vrr = 1", rules[0])
        self.assertTrue(rules[0].endswith("-- desk"))
        self.assertNotIn('output = "DP-1", mode = "preferred"', result)

    def test_swapped_connectors_keep_each_monitor_its_rule(self):
        # The BenQ was DP-3 last boot and is DP-1 now; the HP moved to DP-3.
        text = STOCK + "\n" + "\n".join([
            'hl.monitor({ output = "desc:' + BENQ + '", mode = "1920x1080@165.00", position = "0x0", scale = 1, transform = 0 })',
            'hl.monitor({ output = "desc:' + HP + '", mode = "1920x1200@59.95", position = "1920x0", scale = 1, transform = 0 })'])
        hp = {**TARGET, "name": "DP-3", "description": HP, "width": 1920, "height": 1200,
              "refreshRate": 59.95, "x": 1920, "scale": 1, "transform": 1}
        result = d.update_rules(text, [hp])
        self.assertIn('output = "desc:' + BENQ + '", mode = "1920x1080@165.00", position = "0x0", '
                      'scale = 1, transform = 0', result)
        self.assertIn('output = "desc:' + HP + '", mode = "1920x1200@59.95", position = "1920x0", '
                      'scale = 1, transform = 1', result)
        self.assertFalse(any(l.startswith('hl.monitor({ output = "DP-') for l in result.split("\n")))

    def test_falls_back_to_connector_without_description(self):
        self.assertIn('output = "DP-1"', d.update_rules(STOCK, [TARGET]))
        bad = {**TARGET, "description": 'X" }) os.execute("x") --'}
        self.assertIn('output = "DP-1"', d.update_rules(STOCK, [bad]))

    def test_validate_picks_up_description(self):
        live = [{**LIVE[0], "description": BENQ}]
        self.assertEqual(d.validate(TARGET, live)["description"], BENQ)

    def test_twins_without_serial_stay_on_connectors(self):
        twin = {**LIVE[0], "description": "ACME Panel"}
        live = [twin, {**twin, "name": "DP-2"}]
        self.assertEqual(d.validate(TARGET, live)["description"], "")


class Validate(unittest.TestCase):
    def test_accepts_offered_mode(self):
        self.assertEqual(d.validate(TARGET, LIVE)["refreshRate"], 165.0)

    def test_rejects_unknown_rate(self):
        with self.assertRaises(ValueError):
            d.validate({**TARGET, "refreshRate": 240}, LIVE)

    def test_rejects_lua_injection_in_name(self):
        with self.assertRaises(ValueError):
            d.validate({**TARGET, "name": 'DP-1" }) os.execute("x") --'}, LIVE)

    def test_rejects_bad_scale(self):
        for scale in (0, 9, float("nan")):
            with self.assertRaises(ValueError):
                d.validate({**TARGET, "scale": scale}, LIVE)


class Greeter(unittest.TestCase):
    LIVE = [
        {"name": "DP-1", "width": 1920, "height": 1080, "refreshRate": 165.003,
         "x": 0, "y": 120, "scale": 1.0, "transform": 0},
        {"name": "DP-3", "width": 1920, "height": 1200, "refreshRate": 59.95,
         "x": 1920, "y": 0, "scale": 1.0, "transform": 0},
        {"name": "HDMI-A-1", "width": 1, "height": 1, "refreshRate": 60,
         "x": 0, "y": 0, "scale": 1.0, "transform": 0, "disabled": True},
    ]

    def sync(self, targets=()):
        import os, tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "greeter-monitors"
            os.environ["DISPLAYCTL_GREETER_LAYOUT"] = str(path)
            try:
                d.sync_greeter(targets, self.LIVE)
                return path.read_text()
            finally:
                del os.environ["DISPLAYCTL_GREETER_LAYOUT"]

    def test_writes_live_layout_and_skips_disabled(self):
        self.assertEqual(self.sync(),
                         "DP-1 1920x1080@165.00 0 120 1 0\n"
                         "DP-3 1920x1200@59.95 1920 0 1 0\n")

    def test_rotation_from_targets_wins(self):
        rotated = {**self.LIVE[1], "transform": 1, "x": 1920, "y": 0}
        self.assertIn("DP-3 1920x1200@59.95 1920 0 1 1\n", self.sync([rotated]))

    def test_drops_names_that_could_break_the_line(self):
        live = [{**self.LIVE[0], "name": "DP-1 0x0@60 0 0 1 0\nX"}]
        self.LIVE, saved = live, self.LIVE
        try:
            self.assertEqual(self.sync(), "\n")
        finally:
            self.LIVE = saved

    def test_adds_descriptions_when_the_greeter_reads_them(self):
        import os, tempfile
        live = [{**self.LIVE[0], "description": "BNQ BenQ EX240N ETT3R00580SL0"},
                {**self.LIVE[1], "description": 'bad"desc'}]
        with tempfile.NamedTemporaryFile("w", suffix=".lua") as config:
            os.environ["DISPLAYCTL_GREETER_CONFIG"] = config.name
            self.LIVE, saved = live, self.LIVE
            try:
                self.assertIn("DP-1 1920x1080@165.00 0 120 1 0\n", self.sync())  # old copy
                config.write("-- corico-monitor-layout: 2\n")
                config.flush()
                self.assertEqual(self.sync(),
                                 "DP-1 1920x1080@165.00 0 120 1 0 BNQ BenQ EX240N ETT3R00580SL0\n"
                                 "DP-3 1920x1200@59.95 1920 0 1 0\n")
            finally:
                self.LIVE = saved
                del os.environ["DISPLAYCTL_GREETER_CONFIG"]

    def test_greeter_lua_carries_the_marker(self):
        lua = (Path(__file__).parent.parent / "greeter/hyprland.lua").read_text()
        self.assertIn("corico-monitor-layout: 2", lua)

    def test_skips_when_not_installed(self):
        import os
        os.environ["DISPLAYCTL_GREETER_LAYOUT"] = "/nonexistent-dir/greeter-monitors"
        try:
            d.sync_greeter([], self.LIVE)  # no error, nothing written
        finally:
            del os.environ["DISPLAYCTL_GREETER_LAYOUT"]


class Boot(unittest.TestCase):
    LIVE = [
        {"name": "DP-1", "width": 1920, "height": 1080, "refreshRate": 165.0, "x": 0, "y": 0,
         "scale": 1.0, "transform": 0, "serial": "ETT3R00580SL0"},
        {"name": "DP-3", "width": 1920, "height": 1200, "refreshRate": 59.95, "x": 1920, "y": 0,
         "scale": 1.0, "transform": 1, "serial": "CNK4490MRG"},
        {"name": "HDMI-A-1", "width": 1, "height": 1, "refreshRate": 60, "x": 0, "y": 0,
         "scale": 1.0, "transform": 3, "serial": "X", "disabled": True},
    ]

    def sync(self, targets=(), live=None, existing=""):
        import os, tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "boot-monitors"
            if existing is not None:
                path.write_text(existing)
            os.environ["DISPLAYCTL_BOOT_LAYOUT"] = str(path)
            try:
                d.sync_boot(targets, live or self.LIVE)
                return path.read_text() if path.exists() else None
            finally:
                del os.environ["DISPLAYCTL_BOOT_LAYOUT"]

    def test_writes_rotation_and_serial_and_skips_disabled(self):
        self.assertEqual(self.sync(), "DP-1 0 ETT3R00580SL0\nDP-3 1 CNK4490MRG\n")

    def test_rotation_from_targets_wins(self):
        self.assertIn("DP-1 2 ETT3R00580SL0\n", self.sync([{**self.LIVE[0], "transform": 2}]))

    def test_twins_and_odd_serials_fall_back_to_the_connector(self):
        live = [{**self.LIVE[0], "serial": "SAME"}, {**self.LIVE[1], "serial": "SAME"}]
        self.assertEqual(self.sync(live=live), "DP-1 0 -\nDP-3 1 -\n")
        live = [{**self.LIVE[0], "serial": "bad serial\n"}, {**self.LIVE[1], "serial": ""}]
        self.assertEqual(self.sync(live=live), "DP-1 0 -\nDP-3 1 -\n")

    def test_skips_when_not_installed(self):
        self.assertIsNone(self.sync(existing=None))


if __name__ == "__main__":
    unittest.main()


class Vrr(unittest.TestCase):
    BENQ = ('hl.monitor({ output = "desc:BNQ BenQ EX240N X1", mode = "1920x1080@165.00", '
            'position = "0x0", scale = 1, transform = 2, vrr = 3 })')

    def test_reads_vrr_from_rules_and_skips_comments_and_junk(self):
        text = "\n".join([self.BENQ,
                          '-- hl.monitor({ output = "DP-9", mode = "preferred", vrr = 1 })',
                          'hl.monitor({ output = "DP-3", mode = "preferred", vrr = 7 })',
                          'hl.monitor({ output = "DP-2", mode = "preferred" })'])
        # Rules without a valid vrr are known, as None; comments are not rules.
        self.assertEqual(d.configured_vrr(text),
                         {"desc:BNQ BenQ EX240N X1": 3, "DP-3": None, "DP-2": None})

    def test_catch_all_reaches_only_monitors_without_a_rule(self):
        rules = d.configured_vrr("\n".join([
            'hl.monitor({ output = "", mode = "preferred", position = "auto", scale = 1, vrr = 1 })',
            'hl.monitor({ output = "DP-3", mode = "preferred" })']))
        self.assertEqual(rules[""], 1)
        self.assertEqual(d.vrr_for({"name": "DP-1", "description": ""}, rules, 0), 1)
        # DP-3's own rule wins whole: no vrr there means the global setting.
        self.assertEqual(d.vrr_for({"name": "DP-3", "description": ""}, rules, 0), 0)

    def test_lookup_prefers_description_then_connector(self):
        rules = {"desc:BNQ BenQ EX240N X1": 3, "DP-3": 1}
        self.assertEqual(d.vrr_for({"name": "DP-1", "description": "BNQ BenQ EX240N X1"}, rules), 3)
        self.assertEqual(d.vrr_for({"name": "DP-3", "description": ""}, rules), 1)
        self.assertEqual(d.vrr_for({"name": "DP-5", "description": ""}, rules, 0), 0)

    def test_rule_writes_vrr_only_when_set(self):
        self.assertNotIn("vrr", d.rule_fields(TARGET))
        self.assertEqual(d.rule_fields({**TARGET, "vrr": 3})["vrr"], "3")
        self.assertNotIn("vrr", d.rule_fields({**TARGET, "vrr": 9}))

    def test_saving_other_changes_keeps_vrr(self):
        text = RULE.replace(" })", ", vrr = 3 })")
        out = d.update_rules(text, [{**TARGET, "transform": 0}])
        self.assertIn("vrr = 3", out)
        self.assertIn("transform = 0", out)

    def test_setting_vrr_replaces_the_old_value(self):
        text = RULE.replace(" })", ", vrr = 3 })")
        out = d.update_rules(text, [{**TARGET, "vrr": 0}])
        self.assertIn("vrr = 0", out)
        self.assertNotIn("vrr = 3", out)

    def test_live_rule_carries_the_saved_vrr(self):
        sent = []
        orig = (d.hyprctl, d.rules_text)
        d.hyprctl = lambda *a: sent.append(a) or "ok"
        d.rules_text = lambda: 'hl.monitor({ output = "DP-1", mode = "preferred", vrr = 3 })'
        try:
            d.apply_live([TARGET], LIVE)
        finally:
            d.hyprctl, d.rules_text = orig
        self.assertIn("vrr = 3", sent[0][1])

    def test_saves_before_going_live(self):
        calls = []
        orig = {k: getattr(d, k) for k in ("live_monitors", "load_trial", "persist", "hyprctl", "rules_text")}
        d.rules_text = lambda: ""
        d.live_monitors = lambda: [dict(m, description="") for m in LIVE]
        d.load_trial = lambda: None
        d.persist = lambda *a, **k: calls.append("persist")
        d.hyprctl = lambda *a: calls.append("eval") or "ok"
        try:
            d.cmd_vrr("DP-1", "3")
            d.persist = lambda *a, **k: (_ for _ in ()).throw(ValueError("can't edit"))
            calls.clear()
            with self.assertRaises(ValueError):
                d.cmd_vrr("DP-1", "1")
            self.assertEqual(calls, [])   # the file refused it: nothing went live
        finally:
            for k, v in orig.items():
                setattr(d, k, v)

    def test_changes_wait_for_each_other(self):
        import tempfile, threading, os
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["DISPLAYCTL_STATE_DIR"] = tmp
            try:
                # Another process holding the lock: a second open file, as flock
                # sees two processes.
                import fcntl
                other = open(Path(tmp) / "monitors.lock", "a")
                fcntl.flock(other, fcntl.LOCK_EX)
                entered = threading.Event()

                def change():
                    with d.monitors_lock():
                        entered.set()

                worker = threading.Thread(target=change)
                worker.start()
                self.assertFalse(entered.wait(0.3))   # waits while the other holds it
                fcntl.flock(other, fcntl.LOCK_UN)
                other.close()
                self.assertTrue(entered.wait(2))
                worker.join()
                with d.monitors_lock():
                    with d.monitors_lock():   # nested in one process doesn't deadlock
                        pass
            finally:
                del os.environ["DISPLAYCTL_STATE_DIR"]

    def run_vrr(self, text, live, name, mode):
        """cmd_vrr against a scratch monitors.lua; returns (file after, rules sent live)."""
        import os
        import tempfile
        sent = []
        orig = {k: getattr(d, k) for k in ("live_monitors", "load_trial", "hyprctl", "bound_inputs")}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "monitors.lua"
            path.write_text(text)
            os.environ["DISPLAYCTL_MONITORS_LUA"] = str(path)
            os.environ["DISPLAYCTL_STATE_DIR"] = folder
            d.live_monitors = lambda: [dict(m) for m in live]
            d.load_trial = lambda: None
            d.hyprctl = lambda *a: sent.append(a[1]) or "ok"
            d.bound_inputs = lambda: {}
            try:
                d.cmd_vrr(name, mode)
                return path.read_text(), sent
            finally:
                for k, v in orig.items():
                    setattr(d, k, v)
                del os.environ["DISPLAYCTL_MONITORS_LUA"], os.environ["DISPLAYCTL_STATE_DIR"]

    TWO = [{"name": "DP-1", "description": "", "width": 1920, "height": 1080, "refreshRate": 165.0,
            "x": 0, "y": 0, "scale": 1, "transform": 0, "availableModes": ["1920x1080@165.00Hz"]},
           {"name": "DP-2", "description": "", "width": 2560, "height": 1440, "refreshRate": 59.95,
            "x": 1920, "y": 0, "scale": 1, "transform": 0, "availableModes": ["2560x1440@59.95Hz"]}]

    def test_vrr_leaves_the_other_monitors_rules_alone(self):
        other = 'hl.monitor({ output = "DP-2", mode = "preferred", position = "auto", scale = "auto" })'
        text = "\n".join([RULE.replace("transform = 1", "transform = 0"), other])
        after, _ = self.run_vrr(text, self.TWO, "DP-1", "3")
        self.assertIn(other, after)
        dp1 = [line for line in after.split("\n") if '"DP-1"' in line]
        self.assertEqual(len(dp1), 1)
        self.assertIn("vrr = 3", dp1[0])

    def test_vrr_adds_no_rule_for_monitors_without_one(self):
        after, _ = self.run_vrr(RULE.replace("transform = 1", "transform = 0"), self.TWO, "DP-1", "1")
        self.assertNotIn('"DP-2"', after)

    def test_vrr_keeps_the_rest_of_the_rule_live(self):
        text = RULE.replace("transform = 1", "transform = 0, bitdepth = 10")
        after, sent = self.run_vrr(text, self.TWO[:1], "DP-1", "1")
        self.assertIn("bitdepth = 10", after)
        self.assertIn("bitdepth = 10", sent[0])
        self.assertIn("vrr = 1", sent[0])

    def test_new_rule_keeps_what_the_catch_all_gave(self):
        catch_all = 'hl.monitor({ output = "", mode = "preferred", position = "auto", scale = omarchy_monitor_scale, vrr = 1 })'
        out = d.update_rules(catch_all, [TARGET])
        new = out.split("\n")[1]
        self.assertIn("vrr = 1", new)
        self.assertNotIn("omarchy_monitor_scale", new)   # a Lua variable isn't copied
        self.assertIn("scale = 1.25", new)

    def test_live_rule_keeps_the_catch_all_vrr(self):
        sent = []
        orig = (d.hyprctl, d.rules_text)
        d.hyprctl = lambda *a: sent.append(a) or "ok"
        d.rules_text = lambda: 'hl.monitor({ output = "", mode = "preferred", vrr = 1 })'
        try:
            d.apply_live([TARGET], LIVE)
        finally:
            d.hyprctl, d.rules_text = orig
        self.assertIn("vrr = 1", sent[0][1])

    def test_rejects_bad_mode_and_name(self):
        with self.assertRaises(ValueError):
            d.cmd_vrr("DP-1", "5")
        with self.assertRaises(ValueError):
            d.cmd_vrr("DP-1", "1; rm")
