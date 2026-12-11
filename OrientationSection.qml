import QtQuick
import QtQuick.Controls
import Quickshell
import qs.Ui
import qs.Commons
import qs.Commons as Commons
import "Model.js" as Model
import "kit"

// The selected monitor's orientation.
Column {
  id: part
  required property var plugin
  readonly property var strings: part.plugin.translations
  width: parent.width
  spacing: Style.space(10)

  PanelSectionHeader {
    text: part.strings.t("orientation")
    foreground: part.plugin.bar.foreground
    fontFamily: part.plugin.bar.fontFamily
  }

  Grid {
    id: orientationRow
    width: parent.width
    columns: part.plugin.orientations.length
    spacing: Style.spacing.xs
    readonly property real cellWidth: (width - spacing * (columns - 1)) / columns

    Repeater {
      model: part.plugin ? part.plugin.orientations : []

      OptionPill {
        plugin: part.plugin
        required property var modelData
        required property int index

        section: "orientation"
        optionIndex: index
        width: orientationRow.cellWidth
        text: modelData.label
        active: part.plugin.selectedDisplay !== null && part.plugin.selectedDisplay.transform === modelData.transform
        onClicked: part.plugin.setOrientation(modelData.transform)
      }
    }
  }

  Text {
    visible: part.plugin.selectedVertical && part.plugin.verticalBackgroundCount === 0
             && part.plugin.verticalBackgroundsFolder !== ""
    textFormat: Text.PlainText
    text: part.strings.t("orientation.verticalBackgroundHint").arg(part.plugin.verticalBackgroundsFolder)
    color: Qt.darker(part.plugin.bar.foreground, 1.4)
    font.family: part.plugin.bar.fontFamily
    font.pixelSize: Style.font.caption
    wrapMode: Text.WrapAnywhere
    width: parent.width
  }
}
