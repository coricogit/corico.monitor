import QtQuick
import QtQuick.Controls
import Quickshell
import qs.Ui
import qs.Commons
import qs.Commons as Commons
import "Model.js" as Model

// Text size, for every monitor or one.
Column {
  id: part
  required property var plugin
  readonly property var strings: part.plugin.translations
  width: parent.width
  spacing: Style.space(6)

  Item {
    width: parent.width
    implicitHeight: Math.max(textSizeHeader.implicitHeight, textSizePx.implicitHeight)

    PanelSectionHeader {
      id: textSizeHeader
      text: part.strings.t("textSize")
      foreground: part.plugin.bar.foreground
      fontFamily: part.plugin.bar.fontFamily
      anchors.left: parent.left
      anchors.verticalCenter: parent.verticalCenter
    }

    Text {
      id: textSizePx
      textFormat: Text.PlainText
      text: part.strings.t("textSize.everywhere") + " · " + Commons.I18n.formatNumber(textSizeSlider.dragging
             ? part.plugin.textSizeStops[Math.round(textSizeSlider.liveValue)]
             : part.plugin.displayedTextPx()) + "px"
      color: Qt.darker(part.plugin.bar.foreground, 1.4)
      font.family: part.plugin.bar.fontFamily
      font.pixelSize: Style.font.caption
      font.bold: true
      anchors.right: parent.right
      anchors.rightMargin: Style.space(6)
      anchors.verticalCenter: parent.verticalCenter
    }
  }

  CursorSurface {
    id: textSizeRow
    width: parent.width
    height: textSizeSlider.implicitHeight + Style.spacing.controlGap
    hasCursor: part.plugin.cursorActive && part.plugin.focusSection === "textsize" && part.plugin.selectedIndex === -1
    onHasCursorChanged: if (hasCursor) part.plugin.ensureCursorVisible(textSizeRow)
    foreground: part.plugin.bar.foreground
    outline: true

    PanelSlider {
      id: textSizeSlider
      bar: part.plugin.bar
      anchors.fill: parent
      anchors.leftMargin: Style.space(6)
      anchors.rightMargin: Style.space(6)
      minimum: 0
      maximum: part.plugin.textSizeStops.length - 1
      step: 1
      integer: true
      tickCount: part.plugin.textSizeStops.length
      value: part.plugin.currentTextIndex()
      onReleased: function(v) { part.plugin.setTextSize(part.plugin.textSizeStops[Math.round(v)]) }
    }

    HoverHandler {
      onHoveredChanged: if (hovered) part.plugin.hoverCursor("textsize", -1)
    }
  }
}
