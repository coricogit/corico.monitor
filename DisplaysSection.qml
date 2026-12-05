import QtQuick
import QtQuick.Controls
import Quickshell
import qs.Ui
import qs.Commons
import qs.Commons as Commons
import "Model.js" as Model

// Every monitor, to turn on or off.
Column {
  id: part
  required property var plugin
  readonly property var strings: part.plugin.translations
  width: parent.width
  spacing: Style.space(10)
  visible: part.plugin.displays.length > 1

  PanelSectionHeader {
    text: part.strings.t("displays")
    foreground: part.plugin.bar.foreground
    fontFamily: part.plugin.bar.fontFamily
  }

  Repeater {
    model: part.plugin ? part.plugin.displays : []

    MonitorRow {
      plugin: part.plugin
      required property var modelData
      required property int index

      width: part.width
      display: modelData
      rowIndex: index
    }
  }
}
