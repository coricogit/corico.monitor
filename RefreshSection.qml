import QtQuick
import QtQuick.Controls
import Quickshell
import qs.Ui
import qs.Commons
import qs.Commons as Commons
import "Model.js" as Model
import "kit"

// The selected monitor's refresh rate.
Column {
  id: part
  required property var plugin
  readonly property var strings: part.plugin.translations
  visible: part.plugin.refreshRates.length > 1
  width: parent.width
  spacing: Style.space(10)

  PanelSectionHeader {
    text: part.strings.t("refresh")
    foreground: part.plugin.bar.foreground
    fontFamily: part.plugin.bar.fontFamily
  }

  Grid {
    id: refreshRow
    width: parent.width
    columns: 5
    spacing: Style.spacing.xs
    readonly property real cellWidth: (width - spacing * (columns - 1)) / columns

    Repeater {
      model: part.plugin ? part.plugin.refreshRates : []

      OptionPill {
        plugin: part.plugin
        required property string modelData
        required property int index

        section: "refresh"
        optionIndex: index
        width: refreshRow.cellWidth
        text: Commons.I18n.formatNumber(Number(modelData), modelData.indexOf(".") >= 0 ? 2 : 0)
        active: part.plugin.isCurrentRate(modelData)
        onClicked: part.plugin.setRefreshRate(modelData)
      }
    }
  }
}
