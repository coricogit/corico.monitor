import QtQuick
import QtQuick.Controls
import Quickshell
import qs.Ui
import qs.Commons
import qs.Commons as Commons
import "Model.js" as Model
import "kit"

// The selected monitor's scale.
Column {
  id: part
  required property var plugin
  readonly property var strings: part.plugin.translations
  width: parent.width
  spacing: Style.space(10)

  PanelSectionHeader {
    text: part.strings.t("scale")
    foreground: part.plugin.bar.foreground
    fontFamily: part.plugin.bar.fontFamily
  }

  Grid {
    id: scaleRow
    width: parent.width
    columns: Math.max(1, part.plugin.scaleValues.length)
    spacing: Style.spacing.xs
    readonly property real cellWidth: (width - spacing * (columns - 1)) / columns

    Repeater {
      model: part.plugin ? part.plugin.scaleValues : []

      OptionPill {
        plugin: part.plugin
        required property string modelData
        required property int index

        section: "scale"
        optionIndex: index
        width: scaleRow.cellWidth
        text: Commons.I18n.formatNumber(part.plugin.effectiveScale(modelData)) + "x"
        active: part.plugin.activeScaleIndex() === index
        onClicked: part.plugin.setScale(modelData)
      }
    }
  }
}
