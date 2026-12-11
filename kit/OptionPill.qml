// Copied from corico-kit (415fb7bcda): edit qml/OptionPill.qml there and run ./sync,
// not this copy.
import QtQuick
import qs.Ui
import qs.Commons
import qs.Commons as Commons

// A choice in one of the panel's grids, with the keyboard cursor.
// `plugin` is the panel. It draws the cursor when the panel has
// `cursorActive`, `focusSection` and `selectedIndex`, and hovering moves the
// cursor through the panel's `hoverCursor(section, index)` if it has one.
// Set `followsHover: false` on a pill the pointer must not move the cursor to
// (a text field's button, say).
Button {
  id: pill
  property var plugin: null
  property string section: ""
  property int optionIndex: -1
  property bool followsHover: true

  readonly property var _bar: pill.plugin && pill.plugin.bar ? pill.plugin.bar : null

  fontSize: Style.font.caption
  foreground: pill.plugin && pill.plugin.fg !== undefined ? pill.plugin.fg
            : pill._bar ? pill._bar.foreground : Commons.Color.foreground
  fontFamily: pill.plugin && pill.plugin.fontFamily !== undefined ? pill.plugin.fontFamily
            : pill._bar ? pill._bar.fontFamily : Style.font.family
  horizontalPadding: Style.spacing.xs
  verticalPadding: Style.spacing.controlPaddingY
  bordered: true
  hasCursor: !!pill.plugin && !!pill.plugin.cursorActive
             && pill.plugin.focusSection === pill.section
             && pill.plugin.selectedIndex === pill.optionIndex
  onHovered: function(isHovered) {
    if (isHovered && pill.followsHover && pill.plugin && typeof pill.plugin.hoverCursor === "function")
      pill.plugin.hoverCursor(pill.section, pill.optionIndex)
  }
}
