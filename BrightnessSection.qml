import QtQuick
import QtQuick.Controls
import Quickshell
import qs.Ui
import qs.Commons
import qs.Commons as Commons
import "Model.js" as Model

// Brightness, and the curve through the day. `show` picks the part: "main"
// is the header and the slider, "setup" the curve through the day and the
// dimming, which the panel folds under Advanced.
Column {
  id: part
  required property var plugin
  property string show: "main"
  readonly property bool mainPart: show === "main"
  readonly property bool setupPart: show === "setup"
  readonly property var brightnessDebounce: part.plugin.brightnessTimer
  readonly property var strings: part.plugin.translations
  property int _focusedFields: 0
  readonly property bool typing: scheduleGrid.visible && _focusedFields > 0
  width: parent.width
  spacing: Style.space(6)

  Item {
    visible: part.mainPart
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

    Button {
      id: linkBtn
      visible: part.plugin.brightnessAvailable && part.plugin.ddcMonitorCount > 1
      anchors.right: brightnessValue.left
      anchors.rightMargin: Style.space(8)
      anchors.verticalCenter: parent.verticalCenter
      text: part.plugin.linkBrightness ? ("󰌷 " + part.strings.t("brightness.linked")) : ("󰌸 " + part.strings.t("brightness.single"))
      fontSize: Style.font.caption
      foreground: part.plugin.bar.foreground
      accent: Commons.Color.accent
      fontFamily: part.plugin.bar.fontFamily
      bordered: true
      selected: part.plugin.linkBrightness
      horizontalPadding: Style.space(7)
      verticalPadding: Style.space(2)
      onClicked: part.plugin.linkBrightness = !part.plugin.linkBrightness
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
    visible: part.mainPart && !part.plugin.brightnessAvailable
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
    visible: part.mainPart && part.plugin.brightnessAvailable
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
        part.plugin.applyBrightnessSelection(v)
      }
    }

    HoverHandler {
      onHoveredChanged: if (hovered) part.plugin.hoverCursor("brightness", -1)
    }
  }

  // Quick Night Light (hyprsunset) toggle + colour temperature slider.
  Column {
    visible: part.mainPart && !!part.plugin.nightlight && part.plugin.nightlight.available === true
    width: parent.width
    spacing: Style.space(6)
    topPadding: Style.space(6)

    Item {
      width: parent.width
      implicitHeight: Math.max(nlHeader.implicitHeight, nlToggle.implicitHeight)

      PanelSectionHeader {
        id: nlHeader
        text: part.strings.t("nightlight")
        foreground: part.plugin.bar.foreground
        fontFamily: part.plugin.bar.fontFamily
        anchors.left: parent.left
        anchors.verticalCenter: parent.verticalCenter
      }

      Button {
        id: nlToggle
        anchors.right: nlTempLabel.left
        anchors.rightMargin: Style.space(8)
        anchors.verticalCenter: parent.verticalCenter
        text: part.plugin.nightlightEnabled
          ? ("󰖔 " + part.strings.t("nightlight.on"))
          : ("󰖔 " + part.strings.t("nightlight.off"))
        fontSize: Style.font.caption
        foreground: part.plugin.bar.foreground
        accent: Commons.Color.warning
        fontFamily: part.plugin.bar.fontFamily
        bordered: true
        selected: part.plugin.nightlightEnabled
        horizontalPadding: Style.space(7)
        verticalPadding: Style.space(2)
        onClicked: part.plugin.toggleNightlight()
      }

      Text {
        id: nlTempLabel
        textFormat: Text.PlainText
        text: part.plugin.nightlightEnabled
          ? Commons.I18n.formatNumber(Math.round(nlSlider.dragging ? nlSlider.liveValue : part.plugin.nightlightTemp)) + " K"
          : part.strings.t("nightlight.off")
        color: part.plugin.nightlightEnabled ? Commons.Color.warning : Qt.darker(part.plugin.bar.foreground, 1.4)
        font.family: part.plugin.bar.fontFamily
        font.pixelSize: Style.font.caption
        font.bold: true
        anchors.right: parent.right
        anchors.rightMargin: Style.space(6)
        anchors.verticalCenter: parent.verticalCenter
      }
    }

    CursorSurface {
      id: nlRow
      visible: part.plugin.nightlightEnabled
      width: parent.width
      height: nlSlider.implicitHeight + Style.spacing.controlGap
      hasCursor: part.plugin.cursorActive && part.plugin.focusSection === "nightlight" && part.plugin.selectedIndex === -1
      onHasCursorChanged: if (hasCursor) part.plugin.ensureCursorVisible(nlRow)
      foreground: part.plugin.bar.foreground
      outline: true

      PanelSlider {
        id: nlSlider
        bar: part.plugin.bar
        anchors.fill: parent
        anchors.leftMargin: Style.space(6)
        anchors.rightMargin: Style.space(6)
        minimum: 2500
        maximum: 6000
        step: 100
        value: part.plugin.nightlightTemp
        integer: true
        onMoved: function(v) { part.plugin.previewNightlight(v) }
        onReleased: function(v) { part.plugin.applyNightlight(v) }
      }

      HoverHandler {
        onHoveredChanged: if (hovered) part.plugin.hoverCursor("nightlight", -1)
      }
    }
  }

  // The curve through the day, for every monitor that takes DDC/CI.
  Toggle {
    visible: part.setupPart && !!part.plugin.schedule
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

  // Live 24-hour Solar Brightness Curve preview
  Canvas {
    id: solarCurve
    visible: part.setupPart && !!part.plugin.schedule && part.plugin.schedule.enabled
    width: parent.width
    height: Style.space(42)
    renderStrategy: Canvas.Cooperative
    property var sched: part.plugin.schedule
    property color accent: Commons.Color.accent
    property color warn: Commons.Color.warning
    property color fg: part.plugin.bar.foreground
    onSchedChanged: if (visible) requestPaint()
    onVisibleChanged: if (visible) requestPaint()
    onWidthChanged: if (visible) requestPaint()
    onPaint: {
      var ctx = getContext("2d")
      ctx.clearRect(0, 0, width, height)
      if (!sched || width <= 8 || height <= 8) return
      function parseHr(s, fb) {
        var m = String(s || "").match(/^(\d{1,2}):(\d{2})$/)
        return m ? (+m[1] + +m[2] / 60) : fb
      }
      var sr = parseHr(sched.sunrise, 7), ss = parseHr(sched.sunset, 20)
      var dayV = Math.max(1, Math.min(100, Number(sched.day) || 80)) / 100
      var nightV = Math.max(1, Math.min(100, Number(sched.night) || 30)) / 100
      function valAt(h) {
        if (h >= sr + 1 && h <= ss - 1) return dayV
        if (h > ss - 1 && h < ss + 1) return dayV - (dayV - nightV) * ((h - (ss - 1)) / 2)
        if (h > sr - 1 && h < sr + 1) return nightV + (dayV - nightV) * ((h - (sr - 1)) / 2)
        return nightV
      }
      ctx.strokeStyle = Qt.rgba(fg.r, fg.g, fg.b, 0.14)
      ctx.lineWidth = 1
      ctx.beginPath(); ctx.moveTo(0, height - 4); ctx.lineTo(width, height - 4); ctx.stroke()

      var grad = ctx.createLinearGradient(0, 4, 0, height - 4)
      grad.addColorStop(0, Qt.rgba(warn.r, warn.g, warn.b, 0.28))
      grad.addColorStop(1, Qt.rgba(warn.r, warn.g, warn.b, 0.0))
      ctx.beginPath()
      ctx.moveTo(0, height - 4)
      for (var x = 0; x <= width; x += 2) {
        var y = (height - 6) - valAt((x / width) * 24) * (height - 12)
        ctx.lineTo(x, y)
      }
      ctx.lineTo(width, height - 4)
      ctx.closePath()
      ctx.fillStyle = grad
      ctx.fill()

      ctx.beginPath()
      for (var x2 = 0; x2 <= width; x2 += 2) {
        var y2 = (height - 6) - valAt((x2 / width) * 24) * (height - 12)
        if (x2 === 0) ctx.moveTo(x2, y2)
        else ctx.lineTo(x2, y2)
      }
      ctx.strokeStyle = warn
      ctx.lineWidth = 1.8
      ctx.stroke()

      var now = new Date()
      var hr = now.getHours() + now.getMinutes() / 60
      var nx = (hr / 24) * width
      var ny = (height - 6) - valAt(hr) * (height - 12)
      ctx.fillStyle = accent
      ctx.beginPath(); ctx.arc(nx, ny, 3.5, 0, Math.PI * 2); ctx.fill()
    }
  }

  Grid {
    id: scheduleGrid
    visible: part.setupPart && !!part.plugin.schedule && part.plugin.schedule.enabled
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
    visible: part.setupPart && !!part.plugin.dim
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
      visible: part.setupPart && !!part.plugin.dim && part.plugin.dim.enabled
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
