import QtQuick
import QtQuick.Controls
import Quickshell
import qs.Ui
import qs.Commons
import qs.Commons as Commons
import "Model.js" as Model

// A choice in one of the panel's grids, with the keyboard cursor.
Button {
  id: pill
  property var plugin: null
  required property string section
  required property int optionIndex

  fontSize: Style.font.caption
  foreground: pill.plugin.bar.foreground
  fontFamily: pill.plugin.bar.fontFamily
  horizontalPadding: Style.spacing.xs
  verticalPadding: Style.spacing.controlPaddingY
  bordered: true
  hasCursor: pill.plugin.cursorActive && pill.plugin.focusSection === section && pill.plugin.selectedIndex === optionIndex
  onHovered: function(isHovered) {
    if (isHovered) pill.plugin.hoverCursor(pill.section, pill.optionIndex)
  }
}
