import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

// A portrait wallpaper for every vertical monitor. Omarchy's background crops
// one landscape image onto each screen, which leaves a narrow slice on a
// rotated monitor; when the theme has portrait images in
// ~/.config/omarchy/backgrounds/<theme>/vertical/, this draws one there
// instead: the image named like the current background if there is one, or
// else the first one. Clicks go through to Omarchy's background underneath.
Scope {
  id: root

  property var shell: null
  property var manifest: null

  readonly property string home: Quickshell.env("HOME") || ""
  property string imagePath: ""

  function resolve() { if (!resolveProc.running) resolveProc.running = true }

  // Omarchy doesn't tell plugins when the background or theme changes, so one
  // inotifywait watches for it: the current background link and theme name in
  // ~/.local/state/omarchy/current/, and portrait images added or removed
  // under ~/.config/omarchy/backgrounds/. Each burst of events resolves the
  // image once.
  Process {
    id: watchProc
    running: true
    command: [
      "bash", "-c",
      'command -v inotifywait >/dev/null || exit 127; ' +
      'dirs=("$1/.local/state/omarchy/current"); ' +
      '[[ -d "$1/.config/omarchy/backgrounds" ]] && dirs+=("$1/.config/omarchy/backgrounds"); ' +
      'exec inotifywait -m -q -r -e create,moved_to,moved_from,delete,close_write --format x "${dirs[@]}"',
      "watch", root.home
    ]
    stdout: SplitParser { onRead: settle.restart() }
  }

  Timer {
    id: settle
    interval: 300
    onTriggered: root.resolve()
  }

  // Look once at startup, and if the watcher can't run (inotify-tools missing)
  // or stops, every 30 seconds instead, trying to start it again each time.
  Component.onCompleted: resolve()
  Timer {
    interval: 30000
    running: !watchProc.running
    repeat: true
    onTriggered: {
      root.resolve()
      watchProc.running = true
    }
  }

  Process {
    id: resolveProc
    command: [
      "bash", "-c",
      'theme=$(cat "$1/.local/state/omarchy/current/theme.name" 2>/dev/null) || exit 0; ' +
      'dir="$1/.config/omarchy/backgrounds/$theme/vertical"; [[ -n $theme && -d $dir ]] || exit 0; ' +
      'current=$(basename "$(readlink -f "$1/.local/state/omarchy/current/background")"); current=${current%.*}; ' +
      'mapfile -t images < <(find "$dir" -maxdepth 1 -type f \\( -iname "*.jpg" -o -iname "*.jpeg" ' +
      '-o -iname "*.png" -o -iname "*.webp" \\) | sort); ' +
      'for image in "${images[@]}"; do name=$(basename "$image"); ' +
      '[[ ${name%.*} == "$current" ]] && { echo "$image"; exit 0; }; done; ' +
      '[[ ${#images[@]} -gt 0 ]] && echo "${images[0]}"',
      "resolve", root.home
    ]
    stdout: StdioCollector {
      onStreamFinished: {
        var path = String(text || "").trim()
        if (path.length > 4096 || path.indexOf("\n") >= 0) path = ""
        if (path !== root.imagePath) root.imagePath = path
      }
    }
  }

  Variants {
    model: root.imagePath !== "" ? Quickshell.screens : []

    PanelWindow {
      id: window
      required property var modelData

      screen: modelData
      // A rotated monitor reports its size already turned.
      visible: modelData.height > modelData.width
      anchors { top: true; bottom: true; left: true; right: true }
      color: "transparent"

      exclusionMode: ExclusionMode.Ignore
      WlrLayershell.namespace: "corico-vertical-background"
      WlrLayershell.layer: WlrLayer.Background
      WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
      // Take no input, so clicks reach Omarchy's background below.
      mask: Region {}

      Image {
        anchors.fill: parent
        source: root.imagePath !== "" ? "file://" + encodeURI(root.imagePath).replace(/#/g, "%23").replace(/\?/g, "%3F") : ""
        fillMode: Image.PreserveAspectCrop
        sourceSize.width: Math.ceil(window.width * window.modelData.devicePixelRatio)
        sourceSize.height: Math.ceil(window.height * window.modelData.devicePixelRatio)
        asynchronous: true
        cache: false
        smooth: true
      }
    }
  }
}
