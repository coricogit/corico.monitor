import QtQuick
import Quickshell
import Quickshell.Io

// The plugin's service: the portrait wallpaper for vertical monitors, and the
// brightness curve through the day (displayctl.py schedule). The curve's
// process runs only while it is turned on in the panel, so with the curve off
// nothing stays in the background for it.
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
  // After a crash, a pause before it runs again.
  property bool backingOff: false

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
}
