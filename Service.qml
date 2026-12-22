import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Hyprland
import qs.Commons as Commons

// The plugin's service: the portrait wallpaper for vertical monitors, the
// brightness curve through the day (displayctl.py schedule), game mode
// (displayctl.py game), a scene for each set of monitors (displayctl.py
// hotplug) and dimming the monitors without the focus (displayctl.py dim). Each of those processes runs only while it is turned on in the
// panel, so with them off nothing stays in the background.
Scope {
  id: root

  property var shell: null
  property var manifest: null

  readonly property string stateDir: Quickshell.env("DISPLAYCTL_STATE_DIR")
                                     || (Quickshell.env("HOME") + "/.local/state/corico.monitor")
  readonly property bool scheduleOn: {
    if (!scheduleFile.exists) return false
    try { return JSON.parse(scheduleFile.text).enabled === true } catch (e) { return false }
  }
  readonly property bool gameOn: {
    if (!gameFile.exists) return false
    try { return JSON.parse(gameFile.text).enabled === true } catch (e) { return false }
  }
  readonly property bool hotplugOn: {
    if (!hotplugFile.exists) return false
    try { return JSON.parse(hotplugFile.text).enabled === true } catch (e) { return false }
  }
  readonly property bool dimOn: {
    if (!dimFile.exists) return false
    try { return JSON.parse(dimFile.text).enabled === true } catch (e) { return false }
  }
  property bool dimBackingOff: false

  // After a crash, a pause before it runs again.
  property bool backingOff: false
  property bool gameBackingOff: false
  property bool hotplugBackingOff: false

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  VerticalBackground {}

  // A monitor turned off stays off, so pulling the cable of the only one left
  // on would leave nothing to see: then the others come back.
  Connections {
    target: Hyprland
    function onRawEvent(event) {
      if (event.name === "monitorremoved") rescueTimer.restart()
    }
  }

  Timer {
    id: rescueTimer
    interval: 1500
    running: true   // also at startup
    onTriggered: rescue.running = true
  }

  Process {
    id: rescue
    command: ["/usr/bin/python3", "-B", String(Qt.resolvedUrl("displayctl.py")).replace(/^file:\/\//, ""), "rescue"]
    stderr: SplitParser { onRead: function(line) { console.warn("corico.monitor rescue:", line.slice(0, 200)) } }
  }

  // Written atomically by displayctl.py when the panel changes the curve.
  LiveFile {
    id: scheduleFile
    path: root.stateDir + "/brightness-schedule.json"
    retryInterval: 10000
  }

  Process {
    id: schedule
    running: root.scheduleOn && !root.backingOff
    command: ["/usr/bin/python3", "-B", String(Qt.resolvedUrl("displayctl.py")).replace(/^file:\/\//, ""), "schedule"]
    stderr: SplitParser { onRead: function(line) { console.warn("corico.monitor schedule:", line.slice(0, 200)) } }
    onExited: if (root.scheduleOn) { root.backingOff = true; restart.start() }
  }

  Timer {
    id: restart
    interval: 30000
    onTriggered: root.backingOff = false
  }

  LiveFile {
    id: gameFile
    path: root.stateDir + "/game-mode.json"
    retryInterval: 10000
  }

  Process {
    id: game
    running: root.gameOn && !root.gameBackingOff
    command: ["/usr/bin/python3", "-B", String(Qt.resolvedUrl("displayctl.py")).replace(/^file:\/\//, ""), "game"]
    stdout: SplitParser { onRead: function(line) { root.announce(line) } }
    stderr: SplitParser { onRead: function(line) { console.warn("corico.monitor game:", line.slice(0, 200)) } }
    onExited: if (root.gameOn) { root.gameBackingOff = true; gameRestart.start() }
  }

  Timer {
    id: gameRestart
    interval: 30000
    onTriggered: root.gameBackingOff = false
  }

  LiveFile {
    id: hotplugFile
    path: root.stateDir + "/hotplug.json"
    retryInterval: 10000
  }

  Process {
    id: hotplug
    running: root.hotplugOn && !root.hotplugBackingOff
    command: ["/usr/bin/python3", "-B", String(Qt.resolvedUrl("displayctl.py")).replace(/^file:\/\//, ""), "hotplug"]
    stdout: SplitParser { onRead: function(line) { root.announce(line) } }
    stderr: SplitParser { onRead: function(line) { console.warn("corico.monitor hotplug:", line.slice(0, 200)) } }
    onExited: if (root.hotplugOn) { root.hotplugBackingOff = true; hotplugRestart.start() }
  }

  Timer {
    id: hotplugRestart
    interval: 30000
    onTriggered: root.hotplugBackingOff = false
  }

  LiveFile {
    id: dimFile
    path: root.stateDir + "/dim.json"
    retryInterval: 10000
  }

  // Turning it off ends the process, which brings every monitor back first.
  Process {
    id: dim
    running: root.dimOn && !root.dimBackingOff
    command: ["/usr/bin/python3", "-B", String(Qt.resolvedUrl("displayctl.py")).replace(/^file:\/\//, ""), "dim"]
    stderr: SplitParser { onRead: function(line) { console.warn("corico.monitor dim:", line.slice(0, 200)) } }
    onExited: if (root.dimOn) { root.dimBackingOff = true; dimRestart.start() }
  }

  Timer {
    id: dimRestart
    interval: 30000
    onTriggered: root.dimBackingOff = false
  }

  // Game mode came on or went off, or monitors brought their scene: a moment
  // on screen, in the user's language.
  function announce(line) {
    var n
    try { n = JSON.parse(line) } catch (e) { return }
    if (!n) return
    var scene = String(n.scene || "").slice(0, 24)
    if (n.kind === "game")
      Quickshell.execDetached(["omarchy-osd", "-i", "󰊗", "-m", n.on ? strings.t("game.osdOn").arg(scene) : strings.t("game.osdOff")])
    else if (n.kind === "hotplug")
      Quickshell.execDetached(["omarchy-osd", "-i", "󰍹", "-m", strings.t("hotplug.osd").arg(scene)])
  }
}
