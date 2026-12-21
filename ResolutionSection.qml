import QtQuick
import QtQuick.Controls
import Quickshell
import qs.Ui
import qs.Commons
import qs.Commons as Commons

// The selected monitor's resolution, with 15-second trial revert.
Column {
  id: part
  required property var plugin
  readonly property var strings: part.plugin.translations
  visible: part.plugin.resolutions.length > 1
  width: parent.width
  spacing: Style.space(10)

  PanelSectionHeader {
    text: part.strings.t("resolution")
    foreground: part.plugin.bar.foreground
    fontFamily: part.plugin.bar.fontFamily
  }

  Grid {
    id: resRow
    width: parent.width
    columns: 3
    spacing: Style.spacing.xs
    readonly property real cellWidth: (width - spacing * (columns - 1)) / columns

    Repeater {
      model: part.plugin ? part.plugin.resolutions : []

      OptionPill {
        plugin: part.plugin
        required property string modelData
        required property int index

        section: "resolution"
        optionIndex: index
        width: resRow.cellWidth
        text: modelData.replace("x", "×")
        active: part.plugin.isCurrentResolution(modelData)
        onClicked: part.plugin.setResolution(modelData)
      }
    }
  }
}
