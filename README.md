# Display panel for Omarchy

An Omarchy shell bar panel, based on the stock `omarchy.monitor`, for setting up
each monitor:

- Drag-and-drop monitor arrangement, with the cursor crossing over where a
  smaller monitor leaves part of an edge with nothing beside it (see below)
- Orientation (horizontal, upside down, or vertical either way round), which
  the rest of the session follows (see below)
- Refresh rate, from the modes the monitor offers, with a 15-second automatic
  revert unless confirmed
- FreeSync (variable refresh rate) per monitor: off, games (only fullscreen
  games and video) or always. Saved as `vrr` in the monitor's rule; a monitor
  without one follows Omarchy's default, which is off
- Brightness per monitor over DDC/CI
- Scale per monitor
- Text size for the whole desktop
- Settings that stay with each monitor, even when its connector name changes
- Login screen turned the same way as your monitors, with an optional one-time
  install
- Boot screen (the Omarchy logo and the disk unlock prompt) turned the same
  way too, also with an optional one-time install

Settings persist as one-line rules in `~/.config/hypr/monitors.lua`, one per
monitor. Rules name each monitor by its description (make, model and serial),
such as `desc:BNQ BenQ EX240N ETT3R00580SL0`, not by its connector: connector
names like `DP-1` can move to another monitor after a reboot or a replug. An
older rule by connector name is folded into the description rule the next time
you change that monitor. Twin monitors that report no serial stay named by
connector, since their descriptions can't tell them apart.

## Orientation follows the system

Turning a monitor also adapts what's on it:

- **Windows.** On a vertical monitor new windows stack top to bottom. Dwindle
  does this on its own, from the shape of the space; for the master and
  scrolling layouts the panel adds a workspace rule for that monitor
  (`orientation = top`, `direction = down`). Windows already open keep their
  split.
- **Wallpaper.** Omarchy crops one landscape wallpaper onto every screen. For a
  vertical monitor, put portrait images in
  `~/.config/omarchy/backgrounds/<theme>/vertical/`: the panel's service shows
  the one named like the current background (`1-orb.jpg` for `1-orb.webp`), or
  else the first one. Clicks still reach the desktop. Video wallpapers are left
  alone. It follows theme and background changes as they happen with
  `inotifywait` (from `inotify-tools`, which Omarchy installs); without it, it
  looks again every 30 seconds.
- **Tablet and touchscreen.** When `input.tablet.output` or
  `input.touchdevice.output` names a monitor, they get that monitor's
  transform. Bind one in `~/.config/hypr/input.lua`, for example
  `hl.config({ input = { tablet = { output = "DP-1" } } })`.

The workspace rules and input transforms live in a block in `monitors.lua`
between `-- corico.monitor: orientation` and `-- end corico.monitor`. The panel
rewrites it on every change and removes it when nothing needs adapting, so
don't edit it by hand.

The boot screen and the login screen follow too, each with a one-time install
(see [Boot screen](#boot-screen) and [Login screen](#login-screen)). The text
console isn't turned: it can only be turned for every monitor at once.

## Cursor where monitors only partly meet

Hyprland keeps the cursor on the closest point of a monitor, so where a smaller
monitor sits beside a bigger one, the part of the big one's edge with nothing
beside it stops the cursor: from the big monitor's top right corner it can't
get to a laptop placed lower down. Under Arrangement, **Crosses over** makes it
go the way it does on Ubuntu and other X11 desktops: pushed into that part of
the edge, the cursor jumps to the nearest point of the monitor beside it. It
works on all four sides. A cursor resting on the edge stays put, and nothing
changes while a window is fullscreen, so a game holding the cursor in its
window keeps it.

The choice is a block in `monitors.lua` between
`-- corico.monitor: edges` and `-- end corico.monitor` that loads `edges.lua`
from the plugin. It runs inside Hyprland, on a timer that reads the cursor
position, with no process of its own. **Stops at the edge**, the default,
removes the block.

## Scenes, numbers and brightness through the day

- **Scenes**: type a name and press Save to keep how your monitors are set up
  now (mode, position, scale, orientation, FreeSync and brightness), and click it later
  to bring it all back; right-click deletes it. With
  [corico.keyboard](https://github.com/coricogit/corico.keyboard) or
  [minipantalla](https://github.com/coricogit/minipantalla) installed, the
  keyboard lights and the mini screen's picture go in too. Monitors are
  matched by description, so a scene still applies if connectors move, and a
  monitor that isn't plugged in is skipped. Scenes live in
  `~/.local/state/corico.monitor/scenes.json`.

  To apply one from a keybinding, call the panel over IPC; it shows the scene
  on screen, or a notification if it couldn't apply it. In
  `~/.config/hypr/bindings.lua`:

  ```lua
  o.bind("SUPER + ALT + 1", "Scene: Work", "omarchy-shell omarchy.monitor scene Work")
  o.bind("SUPER + ALT + 2", "Scene: Games", "omarchy-shell omarchy.monitor scene Games")
  ```
- **A scene for each set of monitors**: turn it on under Scenes and pick a
  scene for the monitors plugged in now. Unplug one (or dock a laptop), pick
  another scene for that set, and from then on plugging or unplugging applies
  the scene tied to whatever is plugged in, with an OSD. Monitors are known by
  their description, so it doesn't matter which port they go in, and one a
  scene turned off still counts as plugged in. A set changed while the shell
  wasn't running (at boot, say) applies when it starts. Mid-game, the new
  set's scene waits and comes back when the game closes. The service
  (`displayctl.py hotplug`) runs only while this is on and sleeps until
  Hyprland reports a monitor coming or going.
- **Game mode**: turn it on under Scenes and pick a scene for playing. When a
  game opens (any window Omarchy tags `game`: Steam and Proton games, Epic or
  Heroic through Proton, Minecraft, RetroArch...), the panel saves how things
  are set up and applies that scene; when the last game closes, the setup from
  before comes back. A game has to stay open 3 seconds, so a launcher's splash
  doesn't count, and be gone 15 seconds, so a game that restarts while loading
  doesn't make it flap. Changes you make while playing are undone when the
  setup comes back. Turning game mode off mid-game brings it back right away.
  The service (`displayctl.py game`) runs only while game mode is on and
  listens to Hyprland's window events instead of polling.
- **Which is which?**: opening the panel puts a big number, the model and the
  connector on every monitor for two seconds (the **Identify** button does it
  again). The tiles in the arrangement carry the same numbers.
- **Dim the monitor you don't use**: a monitor that hasn't had the focus for a
  while (2 to 30 minutes, you pick) goes down to a low brightness over DDC/CI,
  and comes back to its own as soon as a window or the cursor goes to it.
  Never while a game is open, never with one monitor, and the brightness curve
  moves the level it comes back to instead of lighting it up. The levels to
  come back to live in `dimmed.json`, so turning it off or restarting the
  shell brings every monitor back. The service (`displayctl.py dim`) runs only
  while it is on and listens to Hyprland's focus events instead of polling.
- **Brightness through the day**: a day and a night level, with an hour's
  gentle change from each start time, on every monitor that takes DDC/CI.
  The plugin's service applies it; a brightness you set by hand (in the
  panel, with the brightness keys or anywhere else), or a scene, holds until
  the next change of phase.

## Screenshots

<img src="screenshots/panel.png" alt="The display panel, Daily and Setup tabs" width="720">

## Requirements

- Omarchy 4.5 or later, on Hyprland with its Lua config
- Python 3, used by `displayctl.py`
- For brightness on external monitors, DDC/CI turned on in the monitor's menu.
  Omarchy's `omarchy-brightness-display` does the work, so there's nothing extra
  to install.

## Install

```bash
omarchy plugin add https://github.com/coricogit/corico.monitor --enable
omarchy plugin disable omarchy.monitor
omarchy restart shell
```

This panel replaces the stock `omarchy.monitor` panel, so keep the stock one
disabled while this one is on. The panel opens from its bar icon or with
`SUPER+CTRL+D`.

The panel only changes `~/.config/hypr/monitors.lua` when you change a setting
in it. Refresh rate changes revert after 15 seconds unless you confirm them.

## Login screen

The lock screen follows the panel on its own, since it runs inside your
Hyprland session. The login screen (SDDM) starts its own Hyprland and ignores
`monitors.lua`, so a rotated monitor shows the login screen sideways. To make it
follow the panel too (rotation, position, refresh rate and scale):

```bash
~/.config/omarchy/plugins/corico.monitor/greeter/install.sh
```

It asks for your password once. It adds `/etc/sddm/corico-hyprland.lua`, which
loads Omarchy's greeter config and then your layout, and points SDDM at it in
`/etc/sddm.conf.d/20-corico-monitor.conf`. From then on, every change you keep
in the panel is also written to `/var/lib/corico-monitor/greeter-monitors`, and
`corico-monitor-greeter.path` has a root service copy it to
`/var/lib/corico-monitor-system/greeter-monitors`, the only copy the login
screen reads. The copy is made without following a symlink or waiting on a
FIFO, from a regular file only, at most 4 KiB and 16 lines, and keeps only lines
of plain data (`NAME WxH@RATE X Y SCALE TRANSFORM [DESCRIPTION]`); the login
screen checks each line again. If you installed it before 1.7.0, run
`install.sh` again to switch to the copy.
With a description it names the monitor by it, like the session rules do. If
you installed it before 1.2.0, run `install.sh` again to get that; until then
the panel keeps writing the older format, which still works. Undo it with
`greeter/install.sh --uninstall`.

## Boot screen

Omarchy draws the boot screen (the logo and the disk unlock prompt) with sway
inside the initramfs, before your session exists, so a rotated monitor shows it
sideways. Turning it through the kernel (`video=...panel_orientation`,
`fbcon=rotate`) would turn Hyprland or every console as well. To make only the
boot screen follow the panel's rotation:

```bash
~/.config/omarchy/plugins/corico.monitor/boot/install.sh
```

It asks for your password once and rebuilds the boot images once. It adds:

- `/etc/initcpio/install/corico-monitor-splash`, a mkinitcpio hook that runs
  after Omarchy's `omarchy-splash` (added to `HOOKS` by
  `/etc/mkinitcpio.conf.d/zz-corico-monitor.conf`). It changes only the image's
  copy of the splash's `sway.conf`, so the splash starts through
  `splash-rotate`, which turns each monitor with `swaymsg output ... transform`
  before the first frame. Omarchy's files in `/usr/share/omarchy` aren't
  touched. If a future Omarchy changes its splash, the hook leaves it as it is
  and says so when the images are built.
- `corico-monitor-boot.path`, which watches
  `/var/lib/corico-monitor/boot-monitors`. The panel writes each monitor's
  rotation there (`CONNECTOR TRANSFORM SERIAL` per line) on every change you
  keep, and the root service reads it without following a symlink or waiting
  on a FIFO, from a regular file only, and copies the valid lines to the ESP as
  `loader/credentials/corico-monitor.cred`. systemd-stub hands that file to the
  initramfs at boot, the same way Omarchy passes its splash colors, so later
  changes need no password and no rebuild.

At boot each monitor is found by its serial, wherever it's plugged in; twin
monitors without a serial are found by connector. Anything in the file that
doesn't match is ignored, and the splash always starts, turned or not. What it last
rebuilt with is kept in `/var/lib/corico-monitor-system`, which only root
writes. If you installed it before 1.7.0, run `install.sh` again. Undo it
with `boot/install.sh --uninstall`, which rebuilds the boot images again.

## Remove

```bash
omarchy plugin remove corico.monitor
omarchy plugin enable omarchy.monitor
omarchy restart shell
```

Your monitor rules stay in `~/.config/hypr/monitors.lua`.

## Tests

```bash
node --test tests/
python3 -B -m unittest discover -s tests
```

## License

MIT, the same license as Omarchy, which this panel is based on. See [LICENSE](LICENSE).
