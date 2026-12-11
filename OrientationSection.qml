import QtQuick
import QtQuick.Controls
import Quickshell
import qs.Ui
import qs.Commons
import qs.Commons as Commons
import "Model.js" as Model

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

      // A little monitor drawn as it will stand, with a thick bar on the
      // edge that shows the top of the picture, and its angle under it.
      OptionPill {
        id: orientationPill
        plugin: part.plugin
        required property var modelData
        required property int index
        readonly property bool portrait: modelData.transform % 2 === 1
        readonly property real unit: Style.space(1)

        section: "orientation"
        optionIndex: index
        width: orientationRow.cellWidth
        height: Style.space(66)
        text: ""
        tooltipText: modelData.label
        active: part.plugin.selectedDisplay !== null && part.plugin.selectedDisplay.transform === modelData.transform
        onClicked: part.plugin.setOrientation(modelData.transform)

        Column {
          anchors.centerIn: parent
          spacing: Style.space(5)

          Item {
            width: Style.space(34)
            height: Style.space(34)
            anchors.horizontalCenter: parent.horizontalCenter

            Rectangle {
              id: screenShape
              anchors.centerIn: parent
              width: orientationPill.portrait ? Style.space(19) : Style.space(32)
              height: orientationPill.portrait ? Style.space(32) : Style.space(19)
              color: "transparent"
              border.width: Math.max(1, Math.round(Style.space(2)))
              border.color: part.plugin.bar.foreground
              opacity: orientationPill.active ? 1 : 0.75
            }

            // The top of the picture: up, right, down or left as it turns.
            Rectangle {
              readonly property int t: orientationPill.modelData.transform
              readonly property real thick: Math.max(3, Math.round(Style.space(5)))
              color: orientationPill.active ? Commons.Color.accent : part.plugin.bar.foreground
              x: t === 1 ? screenShape.x + screenShape.width - thick : screenShape.x
              y: t === 2 ? screenShape.y + screenShape.height - thick : screenShape.y
              width: t % 2 === 1 ? thick : screenShape.width
              height: t % 2 === 1 ? screenShape.height : thick
            }
          }

          Text {
            anchors.horizontalCenter: parent.horizontalCenter
            textFormat: Text.PlainText
            text: Commons.I18n.formatNumber(orientationPill.modelData.transform * 90) + "°"
            color: part.plugin.bar.foreground
            font.family: part.plugin.bar.fontFamily
            font.pixelSize: Style.font.caption
            font.bold: orientationPill.active
          }
        }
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
