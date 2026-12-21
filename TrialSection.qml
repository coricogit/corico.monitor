import QtQuick
import QtQuick.Controls
import Quickshell
import qs.Ui
import qs.Commons
import qs.Commons as Commons
import "Model.js" as Model

// The refresh-rate confirmation: keep the new rate, or go back when the time runs out.
Rectangle {
  id: part
  required property var plugin
  readonly property var strings: part.plugin.translations
  visible: part.plugin.trialActive
  width: parent.width
  height: trialInner.implicitHeight + Style.space(20)
  radius: Style.cornerRadius
  color: Style.selectedFillFor(part.plugin.bar.foreground, Commons.Color.accent)

  Column {
    id: trialInner
    anchors.left: parent.left
    anchors.right: parent.right
    anchors.verticalCenter: parent.verticalCenter
    anchors.margins: Style.space(10)
    spacing: Style.space(8)

    Text {
      textFormat: Text.PlainText
      text: String(part.plugin.trialRate || "").indexOf("×") >= 0
        ? part.strings.t("trial.promptMode").arg(part.plugin.trialRate)
        : part.strings.t("trial.prompt").arg(part.plugin.trialRate)
      color: part.plugin.bar.foreground
      font.family: part.plugin.bar.fontFamily
      font.pixelSize: Style.font.body
      font.bold: true
      width: parent.width
      elide: Text.ElideRight
    }

    Text {
      textFormat: Text.PlainText
      text: part.strings.t("trial.countdown").arg(Commons.I18n.formatNumber(part.plugin.trialSeconds))
      color: part.plugin.bar.foreground
      font.family: part.plugin.bar.fontFamily
      font.pixelSize: Style.font.caption
      width: parent.width
      elide: Text.ElideRight
    }

    Row {
      spacing: Style.spacing.xs

      Button {
        text: part.strings.t("trial.keep")
        fontSize: Style.font.caption
        foreground: part.plugin.bar.foreground
        fontFamily: part.plugin.bar.fontFamily
        bordered: true
        onClicked: part.plugin.resolveTrial("keep")
      }

      Button {
        text: part.strings.t("trial.revert")
        fontSize: Style.font.caption
        foreground: part.plugin.bar.foreground
        fontFamily: part.plugin.bar.fontFamily
        bordered: true
        onClicked: part.plugin.resolveTrial("revert")
      }
    }
  }
}
