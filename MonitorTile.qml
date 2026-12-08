import QtQuick
import QtQuick.Controls
import Quickshell
import qs.Ui
import qs.Commons
import qs.Commons as Commons
import "Model.js" as Model

// One monitor in the arrangement. Positions are logical pixels, as Hyprland has them, and `area.fit` converts them to the canvas.
Rectangle {
  id: tile
  property var plugin: null
  required property var display
  required property Item area

  readonly property var rect: display ? Model.logicalRect(display) : ({ x: 0, y: 0, w: 0, h: 0 })
  readonly property bool isSelected: display && tile.plugin.selectedDisplay
    && display.name === tile.plugin.selectedDisplay.name
  property real dragX: 0
  property real dragY: 0
  property bool held: false

  x: area.originX + rect.x * area.fit + dragX
  y: area.originY + rect.y * area.fit + dragY
  z: held ? 2 : (isSelected ? 1 : 0)
  width: rect.w * area.fit
  height: rect.h * area.fit
  radius: Style.cornerRadius > 0 ? Math.min(Style.cornerRadius, Style.space(3)) : 0
  color: isSelected
    ? Style.selectedFillFor(tile.plugin.bar.foreground, Commons.Color.accent)
    : Style.hoverFillFor(tile.plugin.bar.foreground, Commons.Color.accent)
  border.width: isSelected ? 2 : 1
  border.color: isSelected ? Commons.Color.accent : Qt.darker(tile.plugin.bar.foreground, 1.8)

  Behavior on x {
    enabled: !tile.held
    NumberAnimation { duration: Style.duration(160); easing.type: Easing.OutCubic }
  }
  Behavior on y {
    enabled: !tile.held
    NumberAnimation { duration: Style.duration(160); easing.type: Easing.OutCubic }
  }

  Column {
    anchors.centerIn: parent
    width: parent.width - Style.space(8)
    spacing: Style.space(1)

    Text {
      textFormat: Text.PlainText
      text: tile.display ? (tile.plugin.activeDisplays.length > 1 ? tile.plugin.numberOf(tile.display.name) + " · " : "") + tile.display.model : ""
      color: tile.plugin.bar.foreground
      font.family: tile.plugin.bar.fontFamily
      font.pixelSize: Style.font.caption
      font.bold: true
      horizontalAlignment: Text.AlignHCenter
      wrapMode: Text.Wrap
      maximumLineCount: 2
      elide: Text.ElideRight
      width: parent.width
    }

    Text {
      textFormat: Text.PlainText
      text: tile.display ? tile.display.name : ""
      color: Qt.darker(tile.plugin.bar.foreground, 1.4)
      font.family: tile.plugin.bar.fontFamily
      font.pixelSize: Style.font.caption
      horizontalAlignment: Text.AlignHCenter
      elide: Text.ElideRight
      width: parent.width
    }
  }

  MouseArea {
    anchors.fill: parent
    preventStealing: true
    enabled: tile.display !== null
    cursorShape: tile.held ? Qt.ClosedHandCursor : Qt.OpenHandCursor

    property point grab: Qt.point(0, 0)

    // The rect as it would land, in logical pixels.
    function dropRect() {
      return {
        x: tile.rect.x + Math.round(tile.dragX / tile.area.fit),
        y: tile.rect.y + Math.round(tile.dragY / tile.area.fit),
        w: tile.rect.w,
        h: tile.rect.h
      }
    }

    function others() {
      return tile.plugin.activeDisplays
        .filter(function(d) { return d.name !== tile.display.name })
        .map(Model.logicalRect)
    }

    function release() {
      tile.held = false
      tile.dragX = 0
      tile.dragY = 0
      tile.area.snapPreview = null
      tile.plugin.dragging = false
    }

    onPressed: function(mouse) {
      tile.plugin.selectedName = tile.display.name
      grab = mapToItem(tile.area, mouse.x, mouse.y)
    }

    onPositionChanged: function(mouse) {
      if (!pressed) return
      var point = mapToItem(tile.area, mouse.x, mouse.y)
      var dx = point.x - grab.x
      var dy = point.y - grab.y
      if (!tile.held && Math.hypot(dx, dy) < 4) return

      tile.held = true
      tile.plugin.dragging = true
      var homeX = tile.area.originX + tile.rect.x * tile.area.fit
      var homeY = tile.area.originY + tile.rect.y * tile.area.fit
      tile.dragX = Math.max(-homeX, Math.min(tile.area.width - tile.width - homeX, dx))
      tile.dragY = Math.max(-homeY, Math.min(tile.area.height - tile.height - homeY, dy))

      var drop = dropRect()
      var spot = Model.snapPosition(drop, others())
      tile.area.snapPreview = { x: spot.x, y: spot.y, w: drop.w, h: drop.h }
    }

    onReleased: {
      if (!tile.held) return
      var drop = dropRect()
      var name = tile.display.name
      release()
      tile.plugin.moveDisplay(name, drop.x, drop.y)
    }

    onCanceled: release()
  }
}
