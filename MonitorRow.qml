import QtQuick
import QtQuick.Controls
import Quickshell
import qs.Ui
import qs.Commons
import qs.Commons as Commons
import "Model.js" as Model

// One monitor in the Displays list.
CursorSurface {
  id: monitorRow
  property var plugin: null
  readonly property var strings: monitorRow.plugin.translations
  required property var display
  required property int rowIndex

  readonly property bool isFocused: display && display.focused
  readonly property bool canToggle: display && (!display.enabled || monitorRow.plugin.enabledDisplayCount > 1)

  hasCursor: monitorRow.plugin.cursorActive && monitorRow.plugin.focusSection === "monitors" && monitorRow.plugin.selectedIndex === rowIndex
  onHasCursorChanged: if (hasCursor) monitorRow.plugin.ensureCursorVisible(monitorRow)
  current: isFocused
  foreground: monitorRow.plugin.bar.foreground
  fill: Style.hoverFillFor(monitorRow.plugin.bar.foreground, Commons.Color.accent)
  currentFill: Style.selectedFillFor(monitorRow.plugin.bar.foreground, Commons.Color.accent)
  implicitHeight: monitorInner.implicitHeight + Style.spacing.xl
  opacity: canToggle ? 1.0 : 0.45

  Row {
    id: monitorInner
    anchors.left: parent.left
    anchors.right: parent.right
    anchors.verticalCenter: parent.verticalCenter
    anchors.leftMargin: Style.space(6)
    anchors.rightMargin: Style.space(6)
    spacing: Style.space(8)

    Text {
      textFormat: Text.PlainText
      text: "󰍹"
      color: monitorRow.plugin.bar.foreground
      font.family: monitorRow.plugin.bar.fontFamily
      font.pixelSize: Style.font.title
      width: Style.space(22)
      horizontalAlignment: Text.AlignHCenter
      anchors.verticalCenter: parent.verticalCenter
    }

    Text {
      textFormat: Text.PlainText
      text: monitorRow.display.focused
        ? monitorRow.strings.t("displays.focused").arg(monitorRow.display.name)
        : monitorRow.display.name
      color: monitorRow.plugin.bar.foreground
      font.family: monitorRow.plugin.bar.fontFamily
      font.pixelSize: Style.font.body
      elide: Text.ElideRight
      width: parent.width - Style.space(22) - Style.space(14) - Style.space(16)
      anchors.verticalCenter: parent.verticalCenter
    }

    Text {
      textFormat: Text.PlainText
      text: monitorRow.display.enabled ? "󰄬" : ""
      color: monitorRow.plugin.bar.foreground
      font.family: monitorRow.plugin.bar.fontFamily
      font.pixelSize: Style.font.subtitle
      width: Style.space(14)
      horizontalAlignment: Text.AlignRight
      anchors.verticalCenter: parent.verticalCenter
    }
  }

  MouseArea {
    anchors.fill: parent
    hoverEnabled: true
    cursorShape: monitorRow.canToggle ? Qt.PointingHandCursor : Qt.ArrowCursor
    onContainsMouseChanged: if (containsMouse) monitorRow.plugin.hoverCursor("monitors", monitorRow.rowIndex)
    onClicked: if (monitorRow.canToggle) monitorRow.plugin.toggleDisplay(monitorRow.display.name, monitorRow.display.enabled)
  }
}
