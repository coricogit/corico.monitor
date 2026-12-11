// Copied from corico-kit (d112e5be59): edit qml/LiveFile.qml there and run ./sync,
// not this copy.
import QtQuick
import Quickshell.Io

// A small local file's text, re-read whenever it changes, including when it is
// replaced atomically (written to a temp file and renamed over it). Modeled on
// Omarchy's own WatchedFile, kept here so the plugin does not lean on shell
// internals that can change between releases.
//
// One FileView watches and a second one reads: FileView's reload() joins a
// background read already running, which could keep a replaced file's old
// contents, so every read is synchronous.
//
// The watch needs the file's folder to exist. Until the file shows up it is
// looked for again every `retryInterval` ms; once it exists, nothing polls.
QtObject {
  id: root

  property string path: ""
  property int retryInterval: 5000
  readonly property string text: reader.text()
  readonly property bool exists: text !== ""

  signal updated()

  // Watch first, then read, so a change landing between the two is not lost.
  function reread() {
    watcher.reload()
    reader.reload()
    root.updated()
  }

  onPathChanged: Qt.callLater(root.reread)
  Component.onCompleted: Qt.callLater(root.reread)

  readonly property FileView reader: FileView {
    path: root.path
    printErrors: false
    preload: false
    blockAllReads: true
  }

  readonly property FileView watcher: FileView {
    path: root.path
    watchChanges: true
    printErrors: false
    preload: false
    onFileChanged: root.reread()
  }

  readonly property Timer retry: Timer {
    interval: root.retryInterval
    running: root.path !== "" && !root.exists
    repeat: true
    onTriggered: root.reread()
  }
}
