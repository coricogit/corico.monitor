import QtQuick
import Quickshell
import Quickshell.Io

// The plugin's service: the portrait wallpaper for vertical monitors, and the
// brightness curve through the day (displayctl.py schedule), which does
// nothing until it is turned on in the panel.
Scope {
  id: root

  property var shell: null
  property var manifest: null

  VerticalBackground {}

  Process {
    id: schedule
    running: true
    command: ["/usr/bin/python3", "-B", String(Qt.resolvedUrl("displayctl.py")).replace(/^file:\/\//, ""), "schedule"]
    stderr: SplitParser { onRead: function(line) { console.warn("corico.monitor schedule:", line.slice(0, 200)) } }
    onExited: restart.start()
  }

  Timer {
    id: restart
    interval: 30000
    onTriggered: schedule.running = true
  }
}
