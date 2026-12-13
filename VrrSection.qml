import QtQuick
import QtQuick.Controls
import Quickshell
import qs.Ui
import qs.Commons
import qs.Commons as Commons

// The selected monitor's variable refresh rate (FreeSync / G-Sync compatible).
Column {
  id: part
  required property var plugin
  readonly property var strings: part.plugin.translations
  visible: part.plugin.selectedDisplay !== null
  width: parent.width
  spacing: Style.space(10)

  PanelSectionHeader {
    text: part.strings.t("vrr")
    foreground: part.plugin.bar.foreground
    fontFamily: part.plugin.bar.fontFamily
  }

  Grid {
    id: vrrRow
    width: parent.width
    columns: part.plugin.vrrModes.length
    spacing: Style.spacing.xs
    readonly property real cellWidth: (width - spacing * (columns - 1)) / columns

    Repeater {
      model: part.plugin ? part.plugin.vrrModes : []

      OptionPill {
        plugin: part.plugin
        required property var modelData
        required property int index

        section: "vrr"
        optionIndex: index
        width: vrrRow.cellWidth
        text: modelData.label
        tooltipText: modelData.tooltip
        active: part.plugin.selectedVrr === modelData.mode
        onClicked: part.plugin.setVrr(modelData.mode)
      }
    }
  }

  Text {
    textFormat: Text.PlainText
    text: part.plugin.selectedVrr === 0 ? part.strings.t("vrr.hint")
        : part.plugin.selectedDisplay && part.plugin.selectedDisplay.vrrActive ? part.strings.t("vrr.active")
        : part.strings.t("vrr.waiting")
    color: Qt.darker(part.plugin.bar.foreground, 1.4)
    font.family: part.plugin.bar.fontFamily
    font.pixelSize: Style.font.caption
    wrapMode: Text.Wrap
    width: parent.width
  }

  Text {
    visible: part.plugin.extraError !== ""
    textFormat: Text.PlainText
    text: part.plugin.extraError
    color: Commons.Color.urgent
    font.family: part.plugin.bar.fontFamily
    font.pixelSize: Style.font.caption
    wrapMode: Text.Wrap
    width: parent.width
  }
}
