import QtQuick
import QtQuick.Controls
import Quickshell
import qs.Ui
import qs.Commons
import qs.Commons as Commons
import "Model.js" as Model

// Brightness, and the curve through the day.
Column {
  id: part
  required property var plugin
  readonly property var brightnessDebounce: part.plugin.brightnessTimer
  readonly property var strings: part.plugin.translations
  property int _focusedFields: 0
  readonly property bool typing: scheduleGrid.visible && _focusedFields > 0
  width: parent.width
  spacing: Style.space(6)

  Item {
    width: parent.width
    implicitHeight: Math.max(brightnessHeader.implicitHeight, brightnessValue.implicitHeight)

    PanelSectionHeader {
      id: brightnessHeader
      text: part.strings.t("brightness")
      foreground: part.plugin.bar.foreground
      fontFamily: part.plugin.bar.fontFamily
      anchors.left: parent.left
      anchors.verticalCenter: parent.verticalCenter
    }

    Text {
      id: brightnessValue
      visible: part.plugin.brightnessAvailable
      textFormat: Text.PlainText
      text: Commons.I18n.formatNumber(Math.round(brightnessSlider.dragging ? brightnessSlider.liveValue : part.plugin.brightnessPercent)) + "%"
      color: Qt.darker(part.plugin.bar.foreground, 1.4)
      font.family: part.plugin.bar.fontFamily
      font.pixelSize: Style.font.caption
      font.bold: true
      anchors.right: parent.right
      anchors.rightMargin: Style.space(6)
      anchors.verticalCenter: parent.verticalCenter
    }
  }

  Text {
    visible: !part.plugin.brightnessAvailable
    textFormat: Text.PlainText
    text: part.strings.t("brightness.unavailable")
    color: Qt.darker(part.plugin.bar.foreground, 1.4)
    font.family: part.plugin.bar.fontFamily
    font.pixelSize: Style.font.caption
    width: parent.width
    elide: Text.ElideRight
  }

  CursorSurface {
    id: brightnessRow
    visible: part.plugin.brightnessAvailable
    width: parent.width
    height: brightnessSlider.implicitHeight + Style.spacing.controlGap
    hasCursor: part.plugin.cursorActive && part.plugin.focusSection === "brightness" && part.plugin.selectedIndex === -1
    onHasCursorChanged: if (hasCursor) part.plugin.ensureCursorVisible(brightnessRow)
    foreground: part.plugin.bar.foreground
    outline: true

    PanelSlider {
      id: brightnessSlider
      bar: part.plugin.bar
      anchors.fill: parent
      anchors.leftMargin: Style.space(6)
      anchors.rightMargin: Style.space(6)
      minimum: 1
      maximum: 100
      step: 1
      value: part.plugin.brightnessPercent
      integer: true
      onMoved: function(v) { part.plugin.previewBrightness(v) }
      onReleased: function(v) {
        part.brightnessDebounce.stop()
        if (part.plugin.selectedDisplay) part.plugin.setBrightness(part.plugin.selectedDisplay.name, v)
      }
    }

    HoverHandler {
      onHoveredChanged: if (hovered) part.plugin.hoverCursor("brightness", -1)
    }
  }

  // The curve through the day, for every monitor that takes DDC/CI.
  Toggle {
    visible: !!part.plugin.schedule
    width: parent.width
    label: part.strings.t("schedule")
    description: !part.plugin.schedule ? ""
      : part.strings.t("schedule.desc").arg(Commons.I18n.formatNumber(part.plugin.schedule.day)).arg(part.plugin.schedule.sunrise)
        .arg(Commons.I18n.formatNumber(part.plugin.schedule.night)).arg(part.plugin.schedule.sunset)
    checked: !!part.plugin.schedule && part.plugin.schedule.enabled
    foreground: part.plugin.bar.foreground
    fontFamily: part.plugin.bar.fontFamily
    onClicked: part.plugin.runExtra(["schedule-set", "enabled", checked ? "off" : "on"])
  }

  Grid {
    id: scheduleGrid
    visible: !!part.plugin.schedule && part.plugin.schedule.enabled
    onVisibleChanged: if (!visible) part._focusedFields = 0
    width: parent.width
    columns: 4
    columnSpacing: Style.spacing.xs
    rowSpacing: Style.space(2)
    readonly property real cellWidth: (width - columnSpacing * 3) / 4

    Repeater {
      model: [{ key: "day", label: "schedule.day", time: false }, { key: "sunrise", label: "schedule.sunrise", time: true },
              { key: "night", label: "schedule.night", time: false }, { key: "sunset", label: "schedule.sunset", time: true }]
      Column {
        required property var modelData
        width: scheduleGrid.cellWidth
        spacing: Style.space(2)
        Text {
          textFormat: Text.PlainText
          text: part.strings.t(modelData.label)
          color: Qt.darker(part.plugin.bar.foreground, 1.4)
          font.family: part.plugin.bar.fontFamily
          font.pixelSize: Style.font.caption
        }
        TextField {
          width: parent.width
          text: part.plugin.schedule ? String(part.plugin.schedule[modelData.key]) : ""
          foreground: part.plugin.bar.foreground
          font.family: part.plugin.bar.fontFamily
          font.pixelSize: Style.font.body
          maximumLength: 5
          function submit() {
            var v = text.trim().replace(/%$/, "")
            var ok = modelData.time ? /^([01][0-9]|2[0-3]):[0-5][0-9]$/.test(v) : /^[0-9]{1,3}$/.test(v) && +v >= 1 && +v <= 100
            if (ok && part.plugin.schedule && String(part.plugin.schedule[modelData.key]) !== v) part.plugin.runExtra(["schedule-set", modelData.key, v])
            focus = false
          }
          Keys.onReturnPressed: function(event) { submit(); event.accepted = true }
          Keys.onEnterPressed: function(event) { submit(); event.accepted = true }
          Keys.onEscapePressed: function(event) { focus = false; event.accepted = true }
          onActiveFocusChanged: {
            part._focusedFields = Math.max(0, part._focusedFields + (activeFocus ? 1 : -1))
            if (!activeFocus) submit()
          }
        }
      }
    }
  }

  // Dim the monitors you don't use.
  Toggle {
    visible: !!part.plugin.dim
    width: parent.width
    label: part.strings.t("dim")
    description: !part.plugin.dim ? ""
      : part.strings.t("dim.desc").arg(Commons.I18n.formatNumber(part.plugin.dim.minutes)).arg(Commons.I18n.formatNumber(part.plugin.dim.level))
    checked: !!part.plugin.dim && part.plugin.dim.enabled
    foreground: part.plugin.bar.foreground
    fontFamily: part.plugin.bar.fontFamily
    onClicked: part.plugin.runExtra(["dim-set", "enabled", checked ? "off" : "on"])
  }

  Repeater {
    model: [{ key: "minutes", label: "dim.after", values: [2, 5, 10, 20, 30], unit: "dim.min" },
            { key: "level", label: "dim.to", values: [10, 25, 40], unit: "dim.pct" }]
    Column {
      required property var modelData
      visible: !!part.plugin.dim && part.plugin.dim.enabled
      width: parent.width
      spacing: Style.space(2)
      Text {
        textFormat: Text.PlainText
        text: part.strings.t(modelData.label)
        color: Qt.darker(part.plugin.bar.foreground, 1.4)
        font.family: part.plugin.bar.fontFamily
        font.pixelSize: Style.font.caption
      }
      Row {
        id: dimRow
        width: parent.width
        spacing: Style.spacing.xs
        readonly property var field: modelData
        Repeater {
          model: dimRow.field.values
          Button {
            required property int modelData
            width: (dimRow.width - dimRow.spacing * (dimRow.field.values.length - 1)) / dimRow.field.values.length
            text: part.strings.t(dimRow.field.unit).arg(Commons.I18n.formatNumber(modelData))
            fontSize: Style.font.caption
            foreground: part.plugin.bar.foreground
            fontFamily: part.plugin.bar.fontFamily
            verticalPadding: Style.spacing.controlPaddingY
            bordered: true
            active: !!part.plugin.dim && part.plugin.dim[dimRow.field.key] === modelData
            onClicked: part.plugin.runExtra(["dim-set", dimRow.field.key, String(modelData)])
          }
        }
      }
    }
  }
}
