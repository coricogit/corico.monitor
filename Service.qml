import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons as Commons

// The plugin's service: the portrait wallpaper for vertical monitors, the
// brightness curve through the day (displayctl.py schedule) and game mode
// (displayctl.py game). Each of those two processes runs only while it is
// turned on in the panel, so with them off nothing stays in the background.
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
  // After a crash, a pause before it runs again.
  property bool backingOff: false
  property bool gameBackingOff: false

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  VerticalBackground {}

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

  // Game mode came on or went off: a moment on screen, in the user's language.
  function announce(line) {
    var n
    try { n = JSON.parse(line) } catch (e) { return }
    if (!n || n.kind !== "game") return
    var text = n.on ? strings.t("game.osdOn").arg(String(n.scene || "").slice(0, 24)) : strings.t("game.osdOff")
    Quickshell.execDetached(["omarchy-osd", "-i", "󰊗", "-m", text])
  }
}
