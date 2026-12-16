import QtQuick
import QtQuick.Controls
import Quickshell
import qs.Ui
import qs.Commons
import qs.Commons as Commons
import "Model.js" as Model

// The arrangement: monitors to select and drag.
Column {
  id: part
  required property var plugin
  readonly property var strings: part.plugin.translations
  visible: part.plugin.activeDisplays.length > 1
  width: parent.width
  spacing: Style.space(8)

  PanelSectionHeader {
    text: part.strings.t("arrangement")
    foreground: part.plugin.bar.foreground
    fontFamily: part.plugin.bar.fontFamily
  }

  CursorSurface {
    id: arrangeRow
    width: parent.width
    height: canvas.height
    hasCursor: part.plugin.cursorActive && part.plugin.focusSection === "arrange"
    onHasCursorChanged: if (hasCursor) part.plugin.ensureCursorVisible(arrangeRow)
    foreground: part.plugin.bar.foreground
    outline: true

    Item {
      id: canvas
      LayoutMirroring.enabled: false
      LayoutMirroring.childrenInherit: true
      width: parent.width
      height: Style.space(220)
      clip: true

      readonly property var rects: part.plugin.activeDisplays.map(Model.logicalRect)
      readonly property var bounds: Model.boundsOf(rects)

      // Room for every monitor in a row or a stack, plus a margin
      // to drag one past the others. It depends on sizes alone, so
      // tiles don't resize when they are rearranged.
      readonly property real fit: {
        var sumW = 0, sumH = 0, largest = 0
        rects.forEach(function(r) {
          sumW += r.w
          sumH += r.h
          largest = Math.max(largest, r.w, r.h)
        })
        if (!largest) return 0.1
        return Math.min(width / (sumW + largest * 0.6), height / (sumH + largest * 0.6))
      }
      readonly property real originX: (width - bounds.w * fit) / 2 - bounds.x * fit
      readonly property real originY: (height - bounds.h * fit) / 2 - bounds.y * fit

      property var snapPreview: null

      HoverHandler {
        onHoveredChanged: if (hovered) part.plugin.hoverCursor("arrange", -1)
      }

      Rectangle {
        visible: canvas.snapPreview !== null
        x: visible ? canvas.originX + canvas.snapPreview.x * canvas.fit : 0
        y: visible ? canvas.originY + canvas.snapPreview.y * canvas.fit : 0
        width: visible ? canvas.snapPreview.w * canvas.fit : 0
        height: visible ? canvas.snapPreview.h * canvas.fit : 0
        radius: Style.cornerRadius > 0 ? Math.min(Style.cornerRadius, Style.space(3)) : 0
        color: "transparent"
        border.width: 1
        border.color: Commons.Color.accent
      }

      // The model is a count, not the list, so tiles survive a
      // layout change and glide to their new place.
      Repeater {
        model: part.plugin ? part.plugin.activeDisplays.length : []

        MonitorTile {
          plugin: part.plugin
          required property int index
          display: part.plugin.activeDisplays[index] || null
          area: canvas
        }
      }
    }
  }

  Text {
    textFormat: Text.PlainText
    text: part.strings.t("arrangement.hint")
    color: Qt.darker(part.plugin.bar.foreground, 1.4)
    font.family: part.plugin.bar.fontFamily
    font.pixelSize: Style.font.caption
    wrapMode: Text.Wrap
    width: parent.width
  }

  // Where a smaller monitor leaves part of an edge with nothing beside it.
  Text {
    textFormat: Text.PlainText
    text: part.strings.t("edges")
    color: part.plugin.bar.foreground
    font.family: part.plugin.bar.fontFamily
    font.pixelSize: Style.font.caption
    wrapMode: Text.Wrap
    width: parent.width
  }

  Grid {
    id: edgesRow
    width: parent.width
    columns: part.plugin.edgeModes.length
    spacing: Style.spacing.xs
    readonly property real cellWidth: (width - spacing * (columns - 1)) / columns

    Repeater {
      model: part.plugin ? part.plugin.edgeModes : []

      OptionPill {
        plugin: part.plugin
        required property var modelData
        required property int index

        section: "edges"
        optionIndex: index
        width: edgesRow.cellWidth
        text: modelData.label
        tooltipText: modelData.tooltip
        active: part.plugin.edgesCross === modelData.cross
        onClicked: part.plugin.setEdges(modelData.cross)
      }
    }
  }
}
