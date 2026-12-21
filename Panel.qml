import QtQuick
import QtQuick.Controls
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import qs.Ui
import qs.Commons
import qs.Commons as Commons
import "Model.js" as Model

Panel {
  id: root
  moduleName: "omarchy.monitor"
  ipcTarget: "omarchy.monitor"
  manageIpc: false

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }
  // For the section and component files, which can't see this file's ids.
  readonly property var translations: strings
  readonly property var brightnessTimer: brightnessDebounce

  readonly property string backend: String(Qt.resolvedUrl("displayctl.py")).replace(/^file:\/\//, "")

  property var displays: []
  property string displaysJson: ""
  property string selectedName: ""
  property string applyError: ""
  property bool dragging: false

  // Brightness by monitor name. null means the monitor doesn't answer DDC.
  property var brightness: ({})
  property bool linkBrightness: false
  property string activeTab: "daily"    // "daily" | "config"
  // What runs by itself (brightness through the day, dimming, a scene per set
  // of monitors, game mode) is set once: folded under Advanced on Daily.
  property bool advancedOpen: false

  function advancedSummary() {
    var on = []
    if (schedule && schedule.enabled) on.push(strings.t("adv.schedule"))
    if (dim && dim.enabled) on.push(strings.t("adv.dim"))
    if (extras.hotplug && extras.hotplug.enabled) on.push(strings.t("adv.hotplug"))
    if (extras.game && extras.game.enabled) on.push(strings.t("adv.game"))
    return on.length ? on.join(" · ") : strings.t("adv.none")
  }
  readonly property int ddcMonitorCount: {
    var c = 0
    for (var k in brightness) if (typeof brightness[k] === "number") c++
    return c
  }
  property string pendingBrightnessMonitor: ""
  property int pendingBrightnessPercent: 0
  property var pendingBrightness: ({})

  // A refresh-rate change waiting to be kept. The deadline lives in the
  // backend, which reverts on its own, so reopening the panel finds it again.
  property real trialDeadline: 0
  property int trialSeconds: 0
  property string trialRate: ""
  readonly property bool trialActive: trialDeadline > 0

  property string queuedApply: ""

  // Carry sub-notch touchpad deltas between wheel events.
  property real wheelAccumulator: 0

  readonly property var activeDisplays: Model.enabledDisplays(displays)
  readonly property int enabledDisplayCount: activeDisplays.length
  readonly property var focusedDisplay: {
    for (var i = 0; i < activeDisplays.length; i++)
      if (activeDisplays[i].focused) return activeDisplays[i]
    return activeDisplays.length ? activeDisplays[0] : null
  }
  readonly property var selectedDisplay: {
    for (var i = 0; i < activeDisplays.length; i++)
      if (activeDisplays[i].name === selectedName) return activeDisplays[i]
    return focusedDisplay
  }

  // Scenes, nightlight and the brightness curve (displayctl.py extras).
  property var extras: ({ scenes: [], activeScene: "", nightlight: null, schedule: null, keyboard: false, screen: false })
  readonly property string activeScene: String(extras.activeScene || "")
  readonly property var nightlight: extras.nightlight || null
  readonly property bool nightlightEnabled: !!(nightlight && nightlight.enabled)
  readonly property int nightlightTemp: nightlight && typeof nightlight.temperature === "number" ? nightlight.temperature : 4000
  readonly property var schedule: extras.schedule
  readonly property bool barStatusActive: !!(extras && ((extras.game && extras.game.active)
    || (extras.nightlight && extras.nightlight.enabled)
    || (extras.schedule && extras.schedule.enabled)))
  readonly property string barTooltipText: {
    var lines = []
    if (activeScene) lines.push(strings.t("bar.tooltipScene").arg(activeScene))
    else lines.push(strings.t("title"))
    for (var i = 0; i < activeDisplays.length; i++) {
      var d = activeDisplays[i]
      var parts = [d.width + "×" + d.height + "@" + Math.round(d.refreshRate) + "Hz"]
      if (Number(d.vrr) > 0) parts.push("VRR")
      if (typeof brightness[d.name] === "number") parts.push(Commons.I18n.formatNumber(brightness[d.name]) + "%")
      lines.push(d.name + ": " + parts.join(" · "))
    }
    var flags = []
    if (extras.game && extras.game.active) flags.push(strings.t("adv.game"))
    if (nightlightEnabled) flags.push(strings.t("nightlight") + " " + Commons.I18n.formatNumber(nightlightTemp) + "K")
    if (flags.length) lines.push(flags.join(" · "))
    if (extras.scenes && extras.scenes.length > 0)
      lines.push(strings.t("bar.tooltipHintScenes"))
    else
      lines.push(strings.t("bar.tooltipHint"))
    return Model.plain(lines.join("\n"))
  }
  // Dim the monitors without the focus (displayctl.py dim): {enabled, minutes, level, dimmed}.
  readonly property var dim: extras.dim || null
  // Where monitors only partly meet: the cursor stops there, or crosses to the
  // nearest point of the monitor beside the edge (displayctl.py edges).
  readonly property bool edgesCross: extras.edges === true
  readonly property var edgeModes: [
    { cross: false, label: strings.t("edges.stop"), tooltip: strings.t("edges.stop.tooltip") },
    { cross: true, label: strings.t("edges.cross"), tooltip: strings.t("edges.cross.tooltip") }
  ]
  property string extraError: ""
  property var queuedExtra: null

  // Monitors numbered left to right, then top to bottom, as on the overlay.
  readonly property var numbered: activeDisplays.slice().sort(function(a, b) { return a.x - b.x || a.y - b.y })
  function numberOf(name) {
    for (var i = 0; i < numbered.length; i++) if (numbered[i].name === name) return i + 1
    return 0
  }
  property bool identifying: false

  function identify() {
    if (root.activeDisplays.length < 2) return
    root.identifying = true
    identifyTimer.restart()
  }

  function runExtra(args) {
    root.extraError = ""
    if (extraProc.running) { root.queuedExtra = args; return }
    extraProc.command = ["/usr/bin/python3", "-B", root.backend].concat(args)
    extraProc.running = true
  }

  readonly property var selectedBrightness: selectedDisplay ? brightness[selectedDisplay.name] : null
  readonly property bool brightnessAvailable: typeof selectedBrightness === "number"
  readonly property int brightnessPercent: brightnessAvailable ? selectedBrightness : 0

  readonly property var orientations: [
    { transform: 0, label: strings.t("orientation.horizontal") },
    { transform: 1, label: strings.t("orientation.verticalRight") },
    { transform: 2, label: strings.t("orientation.flipped") },
    { transform: 3, label: strings.t("orientation.verticalLeft") }
  ]
  readonly property var resolutions: Model.resolutions(selectedDisplay)
  readonly property var refreshRates: Model.refreshRates(selectedDisplay)

  // Variable refresh rate, as Hyprland numbers it (displayctl.py vrr).
  readonly property var vrrModes: [
    { mode: 0, label: strings.t("vrr.off"), tooltip: strings.t("vrr.off.tooltip") },
    { mode: 3, label: strings.t("vrr.games"), tooltip: strings.t("vrr.games.tooltip") },
    { mode: 1, label: strings.t("vrr.always"), tooltip: strings.t("vrr.always.tooltip") }
  ]
  readonly property int selectedVrr: selectedDisplay ? Number(selectedDisplay.vrr) || 0 : 0

  // Portrait wallpapers for VerticalBackground.qml, as the backend found them.
  property string verticalBackgroundsFolder: ""
  property int verticalBackgroundCount: 0
  readonly property bool selectedVertical: selectedDisplay !== null && selectedDisplay.transform % 2 === 1
  readonly property var scalePresets: ["1", "1.25", "1.6", "2", "3", "4"]
  readonly property var scaleValues: selectedDisplay
    ? Model.availableScales(scalePresets, selectedDisplay.width, selectedDisplay.height)
    : scalePresets

  // Text size slider — curated macOS-style notches (px). The panel snaps to
  // these stops; the CLI (omarchy-display-text-size) accepts any integer in range.
  readonly property var textSizeStops: [9, 10, 11, 12, 14, 16, 20]
  // While a change is in flight, the chosen stop index overrides the live
  // base-size so the knob doesn't snap back during the file round-trip. -1 =
  // no pending change; follow Style.font.baseSize.
  property int textSizePreviewIndex: -1

  // A text-size change reflows the whole panel (both font and spacing scale),
  // which slides rows under a stationary pointer and fires synthetic hover.
  // While true, hover is not allowed to hijack the keyboard focus section.
  property bool reflowingText: false
  function markReflowing() {
    root.reflowingText = true
    reflowSettle.restart()
  }

  // Cursor model shared by keyboard and mouse. Every section but "monitors" is
  // one row: h/l picks a monitor in "arrange", walks the pills in the pill
  // rows, and moves the slider in the slider rows, where selectedIndex is the
  // -1 sentinel. j/k walks the rows.
  property string focusSection: "orientation"
  property int selectedIndex: 0
  property bool cursorActive: false

  readonly property var visibleSections: {
    var list = []
    if (activeTab === "daily") {
      var scenes = extras && Array.isArray(extras.scenes) ? extras.scenes : []
      if (scenes.length > 0) list.push("scenes")
      list.push("scenesave")
      if (brightnessAvailable) list.push("brightness")
      if (nightlightEnabled) list.push("nightlight")
      if (activeDisplays.length > 1) list.push("arrange", "edges")
      list.push("advanced")
      if (!advancedOpen) return list
      if (extras && extras.hotplug && extras.hotplug.enabled && scenes.length > 0) list.push("hotplugscene")
      if (extras && extras.game && extras.game.enabled && scenes.length > 0) list.push("gamescene")
      return list
    }
    list.push("orientation")
    if (resolutions.length > 1) list.push("resolution")
    if (refreshRates.length > 1) list.push("refresh")
    if (selectedDisplay) list.push("vrr")
    list.push("textsize", "scale")
    if (displays.length > 1) list.push("monitors")
    return list
  }

  function sectionCount(section) {
    if (section === "orientation") return orientations.length
    if (section === "resolution") return resolutions.length
    if (section === "refresh") return refreshRates.length
    if (section === "vrr") return vrrModes.length
    if (section === "edges") return edgeModes.length
    if (section === "scale") return scaleValues.length
    if (section === "scenes" || section === "hotplugscene" || section === "gamescene")
      return extras && Array.isArray(extras.scenes) ? extras.scenes.length : 0
    if (section === "scenesave" || section === "advanced") return 1
    if (section === "monitors") return displays.length
    return 0
  }

  function sectionHasPills(section) {
    return section === "orientation" || section === "resolution" || section === "refresh" || section === "vrr" || section === "scale" || section === "edges"
      || section === "scenes" || section === "scenesave" || section === "advanced" || section === "hotplugscene" || section === "gamescene"
  }

  function sectionFirstIndex(section) {
    return sectionHasPills(section) || section === "monitors" ? 0 : -1
  }

  function moveCursor(delta) {
    var sections = visibleSections
    var sIdx = sections.indexOf(focusSection)
    if (sIdx < 0) {
      focusSection = sections[0]
      selectedIndex = sectionFirstIndex(focusSection)
      return
    }
    var inList = focusSection === "monitors"
    var max = sectionCount(focusSection) - 1

    if (delta > 0) {
      if (inList && selectedIndex < max) { selectedIndex = selectedIndex + 1; return }
      if (sIdx < sections.length - 1) {
        focusSection = sections[sIdx + 1]
        selectedIndex = sectionFirstIndex(focusSection)
      }
    } else {
      if (inList && selectedIndex > 0) { selectedIndex = selectedIndex - 1; return }
      if (sIdx > 0) {
        var prev = sections[sIdx - 1]
        focusSection = prev
        selectedIndex = prev === "monitors" ? sectionCount(prev) - 1 : sectionFirstIndex(prev)
      }
    }
  }

  function moveCursorH(delta) {
    if (focusSection === "arrange") {
      var names = activeDisplays.map(function(d) { return d.name })
      var at = selectedDisplay ? names.indexOf(selectedDisplay.name) : 0
      selectedName = names[(at + delta + names.length) % names.length]
    } else if (focusSection === "brightness") {
      if (selectedDisplay) applyBrightnessSelection(brightnessPercent + delta * 5)
    } else if (focusSection === "nightlight") {
      if (nightlightEnabled) applyNightlight(nightlightTemp + delta * 200)
    } else if (focusSection === "textsize") {
      adjustTextSize(delta)
    } else if (sectionHasPills(focusSection)) {
      selectedIndex = Math.max(0, Math.min(sectionCount(focusSection) - 1, selectedIndex + delta))
    }
  }

  function activateCursor() {
    var scenes = extras && Array.isArray(extras.scenes) ? extras.scenes : []
    if (focusSection === "orientation") {
      if (orientations[selectedIndex]) setOrientation(orientations[selectedIndex].transform)
    } else if (focusSection === "resolution") {
      if (resolutions[selectedIndex]) setResolution(resolutions[selectedIndex])
    } else if (focusSection === "refresh") {
      if (refreshRates[selectedIndex]) setRefreshRate(refreshRates[selectedIndex])
    } else if (focusSection === "vrr") {
      if (vrrModes[selectedIndex]) setVrr(vrrModes[selectedIndex].mode)
    } else if (focusSection === "scale") {
      if (scaleValues[selectedIndex]) setScale(scaleValues[selectedIndex])
    } else if (focusSection === "edges") {
      if (edgeModes[selectedIndex]) setEdges(edgeModes[selectedIndex].cross)
    } else if (focusSection === "scenes") {
      if (scenes[selectedIndex]) runExtra(["scene-apply", scenes[selectedIndex].name])
    } else if (focusSection === "advanced") {
      advancedOpen = !advancedOpen
    } else if (focusSection === "scenesave") {
      if (panel.loadedContent && panel.loadedContent.scenesSection) panel.loadedContent.scenesSection.submitName()
    } else if (focusSection === "hotplugscene") {
      if (scenes[selectedIndex]) {
        var hp = extras && extras.hotplug ? extras.hotplug : null
        var hName = scenes[selectedIndex].name
        runExtra(["hotplug-set", "scene", hp && hp.scene === hName ? "" : hName])
      }
    } else if (focusSection === "gamescene") {
      if (scenes[selectedIndex]) {
        var gm = extras && extras.game ? extras.game : null
        var gName = scenes[selectedIndex].name
        runExtra(["game-set", "scene", gm && gm.scene === gName ? "" : gName])
      }
    } else if (focusSection === "monitors") {
      var d = displays[selectedIndex]
      if (d) toggleDisplay(d.name, d.enabled)
    }
  }

  function clampCursor() {
    var sections = visibleSections
    if (!sections || !sections.length) return
    if (sections.indexOf(focusSection) < 0) {
      focusSection = sections[0]
      selectedIndex = sectionFirstIndex(focusSection)
      return
    }
    if (sectionFirstIndex(focusSection) === -1) selectedIndex = -1
    else selectedIndex = Math.max(0, Math.min(sectionCount(focusSection) - 1, selectedIndex))
  }

  function hoverCursor(section, index) {
    if (root.reflowingText) return
    root.cursorActive = true
    root.focusSection = section
    root.selectedIndex = index
  }

  // Keep the keyboard-focused row inside the viewport when the panel grows
  // taller than its allotted height.
  function ensureCursorVisible(item) {
    var scrollArea = panel.loadedContent ? panel.loadedContent.scrollArea : null
    if (!item || !scrollArea) return
    var flick = scrollArea.contentItem
    if (!flick || flick.contentY === undefined) return
    var pt = item.mapToItem(flick.contentItem || flick, 0, 0)
    var top = pt.y
    var bottom = top + (item.height || 0)
    var viewTop = flick.contentY
    var viewBottom = viewTop + flick.height
    var margin = 6
    if (top < viewTop + margin) flick.contentY = Math.max(0, top - margin)
    else if (bottom > viewBottom - margin)
      flick.contentY = bottom + margin - flick.height
  }

  function brightnessIpc(percent) {
    if (focusedDisplay) root.setBrightness(focusedDisplay.name, Number(percent))
    return "got " + root.pendingBrightnessPercent
  }

  function stateIpc() {
    return JSON.stringify({
      brightness: focusedDisplay ? brightness[focusedDisplay.name] : null,
      focusedMonitor: focusedDisplay ? focusedDisplay.name : "",
      displays: root.displays
    })
  }

  ShellIpc {
    target: "omarchy.monitor"

    function brightness(percent: string): string { return root.brightnessIpc(percent) }
    function state(): string { return root.stateIpc() }
    function open() { root.open() }
    function close() { root.close() }
    function toggle() { root.toggle() }
    function show() { root.open() }
    function hide() { root.close() }
    // omarchy-shell omarchy.monitor scene "Games", for a keybinding.
    function scene(name: string): string { return root.sceneIpc(name) }
  }

  function sceneIpc(name) {
    name = String(name || "").trim()
    if (!name || name.length > 40) return "bad scene name"
    if (sceneProc.running) return "busy"
    sceneProc.sceneName = name
    sceneProc.command = ["/usr/bin/python3", "-B", root.backend, "scene-apply", name]
    sceneProc.running = true
    return "ok"
  }

  // A scene from a keybinding: say so on screen, or why it failed.
  Process {
    id: sceneProc
    property string sceneName: ""
    property string err: ""
    stderr: StdioCollector {
      waitForEnd: true
      onStreamFinished: sceneProc.err = String(text || "").trim().split("\n").pop().slice(0, 160)
    }
    onExited: function(code) {
      if (code === 0) {
        if (root.bar && root.bar.shell)
          root.bar.shell.summon("omarchy.osd", JSON.stringify({ icon: "display", message: strings.t("scene.applied").arg(sceneProc.sceneName) }))
      } else {
        Quickshell.execDetached(["omarchy-notification-send", "--app-name", "Display", "-g", "󰍹", "-u", "normal",
                                 strings.t("scene.failed").arg(sceneProc.sceneName), Model.plain(sceneProc.err)])
      }
      if (root.opened) {
        if (!extrasProc.running) extrasProc.running = true
        root.refresh()
        if (!brightnessProc.running) brightnessProc.running = true
      }
    }
  }

  function refresh() {
    if (!stateProc.running) stateProc.running = true
  }

  function readState(text) {
    var state
    try {
      state = JSON.parse(text)
    } catch (e) {
      return
    }
    root.trialDeadline = Number(state.trialDeadline) || 0
    if (state.trialRate) root.trialRate = String(state.trialRate)
    root.updateTrialSeconds()
    var vertical = state.verticalBackgrounds || {}
    root.verticalBackgroundsFolder = String(vertical.folder || "").slice(0, 300)
    root.verticalBackgroundCount = Number(vertical.count) || 0

    // A drag holds the tiles, and an unchanged list needs no rebuild.
    var json = JSON.stringify(state.monitors)
    if (root.dragging || json === root.displaysJson) return
    root.displaysJson = json
    root.displays = Model.parseDisplays(json).displays
  }

  function updateTrialSeconds() {
    root.trialSeconds = Math.max(0, Math.ceil(root.trialDeadline - Date.now() / 1000))
  }

  // ---- Monitors ----
  function runApply(payload) {
    if (applyProc.running) {
      root.queuedApply = payload
      return
    }
    root.queuedApply = ""
    root.applyError = ""
    applyProc.command = ["/usr/bin/python3", "-B", root.backend, "apply", payload]
    applyProc.running = true
  }

  // `list` is what Model.placeMonitor returned. It shows at once and the next
  // state read corrects anything Hyprland didn't take.
  function applyLayout(list, trial) {
    var byName = {}
    list.forEach(function(d) { byName[d.name] = d })
    root.displays = root.displays.map(function(d) { return byName[d.name] || d })

    runApply(JSON.stringify({
      trial: !!trial,
      trialRate: trial ? String(root.trialRate || "") : "",
      notice: strings.t("trial.reverted"),
      monitors: list
    }))
  }

  function changeSelected(changes, trial) {
    if (!selectedDisplay) return
    applyLayout(Model.placeMonitor(displays, selectedDisplay.name, changes), trial)
  }

  function setOrientation(transform) {
    if (selectedDisplay && selectedDisplay.transform !== transform)
      changeSelected({ transform: transform })
  }

  function setRefreshRate(rate) {
    if (!selectedDisplay || isCurrentRate(rate)) return
    root.trialRate = rate
    changeSelected({ refreshRate: Number(rate) }, true)
  }

  function isCurrentRate(rate) {
    return selectedDisplay && Math.abs(Number(rate) - selectedDisplay.refreshRate) < 0.01
  }

  function isCurrentResolution(res) {
    return selectedDisplay && (selectedDisplay.width + "x" + selectedDisplay.height) === String(res)
  }

  function setResolution(res) {
    if (!selectedDisplay || isCurrentResolution(res)) return
    var m = /^(\d+)x(\d+)$/.exec(String(res))
    if (!m) return
    var w = Number(m[1]), h = Number(m[2])
    var bestRate = Model.bestRateFor(selectedDisplay, w, h)
    root.trialRate = w + "×" + h + "@" + Math.round(bestRate) + "Hz"
    changeSelected({ width: w, height: h, refreshRate: bestRate }, true)
  }

  function cycleScene() {
    var list = extras && Array.isArray(extras.scenes) ? extras.scenes : []
    if (!list.length) { root.toggle(); return }
    var idx = -1
    for (var i = 0; i < list.length; i++) if (list[i].name === activeScene) { idx = i; break }
    var next = list[(idx + 1) % list.length]
    if (next) sceneIpc(next.name)
  }

  property int pendingNightlightTemp: 4000
  function toggleNightlight() {
    if (!nightlight || !nightlight.available) return
    var enable = !nightlightEnabled
    var nextNl = Object.assign({}, nightlight, { enabled: enable })
    root.extras = Object.assign({}, root.extras, { nightlight: nextNl })
    nightlightDebounce.stop()
    if (enable) runNightlight(["nightlight", "on", String(nightlightTemp)])
    else runNightlight(["nightlight", "off"])
  }

  function previewNightlight(temp) {
    var clamped = Math.max(2500, Math.min(6000, Math.round(Number(temp) / 100) * 100))
    pendingNightlightTemp = clamped
    var nextNl = Object.assign({}, nightlight || { available: true }, { enabled: true, temperature: clamped })
    root.extras = Object.assign({}, root.extras, { nightlight: nextNl })
    nightlightDebounce.restart()
  }

  function applyNightlight(temp) {
    nightlightDebounce.stop()
    var clamped = Math.max(2500, Math.min(6000, Math.round(Number(temp) / 100) * 100))
    pendingNightlightTemp = clamped
    var nextNl = Object.assign({}, nightlight || { available: true }, { enabled: true, temperature: clamped })
    root.extras = Object.assign({}, root.extras, { nightlight: nextNl })
    runNightlight(["nightlight", "set", String(clamped)])
  }

  property var queuedNightlight: null
  function runNightlight(args) {
    if (nightlightProc.running) { queuedNightlight = args; return }
    nightlightProc.command = ["/usr/bin/python3", "-B", root.backend].concat(args)
    nightlightProc.running = true
  }

  function setVrr(mode) {
    if (!selectedDisplay || selectedVrr === mode) return
    var name = selectedDisplay.name
    // Show it at once; the next state read corrects it if Hyprland refused.
    root.displays = root.displays.map(function(d) {
      return d.name === name ? Object.assign({}, d, { vrr: mode }) : d
    })
    root.displaysJson = ""
    runExtra(["vrr", name, String(mode)])
  }

  function setEdges(cross) {
    if (edgesCross === cross) return
    // Show it at once; the extras read after it corrects it if it failed.
    root.extras = Object.assign({}, root.extras, { edges: cross })
    runExtra(["edges", cross ? "on" : "off"])
  }

  function setScale(scale) {
    if (!selectedDisplay) return
    var clean = Number(Model.cleanScale(scale, selectedDisplay.width, selectedDisplay.height))
    if (clean > 0 && Math.abs(clean - selectedDisplay.scale) >= 0.001)
      changeSelected({ scale: clean })
  }

  function moveDisplay(name, x, y) {
    var list = Model.placeMonitor(displays, name, { x: x, y: y })
    if (!Model.sameLayout(list, activeDisplays)) applyLayout(list)
  }

  function resolveTrial(action) {
    root.trialDeadline = 0
    trialProc.command = ["/usr/bin/python3", "-B", root.backend, action]
    trialProc.running = true
  }

  function toggleDisplay(name, enabled) {
    if (!name) return
    if (enabled && root.enabledDisplayCount <= 1) return

    // hyprctl keyword is rejected under the Lua config ("non-legacy parsers"),
    // so drive the monitor through the hl.monitor eval API instead.
    var output = '"' + name.replace(/[\\"]/g, "\\$&") + '"'
    actionProc.command = ["hyprctl", "eval", 'hl.monitor({ output = ' + output + ', disabled = ' + enabled + ' })']
    if (!actionProc.running) actionProc.running = true
  }

  function activeScaleIndex() {
    if (!selectedDisplay) return -1
    return Model.matchingScaleIndex(scaleValues, Model.normalizeScale(selectedDisplay.scale),
                                    selectedDisplay.width, selectedDisplay.height)
  }

  function effectiveScale(scale) {
    if (!selectedDisplay) return Model.normalizeScale(scale)
    return Model.cleanScale(scale, selectedDisplay.width, selectedDisplay.height)
  }

  // ---- Brightness ----
  function flushBrightnessQueue() {
    if (setBrightnessProc.running) return
    var names = Object.keys(root.pendingBrightness)
    if (!names.length) return
    var name = names[0]
    var percent = root.pendingBrightness[name]
    var rest = Object.assign({}, root.pendingBrightness)
    delete rest[name]
    root.pendingBrightness = rest
    root.pendingBrightnessMonitor = name
    root.pendingBrightnessPercent = percent
    setBrightnessProc.command = ["omarchy-brightness-display", "--no-osd", "--monitor", name, percent + "%"]
    setBrightnessProc.running = true
  }

  function queueBrightness(name, value, notifyHold) {
    var percent = Model.clampBrightness(value)
    storeBrightness(name, percent)
    root.pendingBrightnessMonitor = name
    root.pendingBrightnessPercent = percent
    var next = Object.assign({}, root.pendingBrightness)
    next[name] = percent
    root.pendingBrightness = next
    flushBrightnessQueue()
    if (notifyHold && root.schedule && root.schedule.enabled)
      Quickshell.execDetached(["/usr/bin/python3", "-B", root.backend, "brightness-hold"])
  }

  function setBrightness(name, value) {
    queueBrightness(name, value, true)
  }

  function applyBrightnessSelection(value) {
    if (!selectedDisplay) return
    var targetVal = Model.clampBrightness(value)
    if (!linkBrightness || ddcMonitorCount < 2) {
      queueBrightness(selectedDisplay.name, targetVal, true)
      return
    }
    var baseVal = typeof brightness[selectedDisplay.name] === "number" ? brightness[selectedDisplay.name] : targetVal
    var delta = targetVal - baseVal
    var snapshot = Object.assign({}, brightness)
    for (var k in snapshot) {
      if (typeof snapshot[k] !== "number") continue
      var nv = k === selectedDisplay.name ? targetVal : Model.clampBrightness(snapshot[k] + delta)
      queueBrightness(k, nv, false)
    }
    if (root.schedule && root.schedule.enabled)
      Quickshell.execDetached(["/usr/bin/python3", "-B", root.backend, "brightness-hold"])
  }

  function storeBrightness(name, percent) {
    var next = Object.assign({}, root.brightness)
    next[name] = percent
    root.brightness = next
  }

  property int previewBrightnessTarget: -1
  function previewBrightness(value) {
    if (!selectedDisplay) return
    var targetVal = Model.clampBrightness(value)
    previewBrightnessTarget = targetVal
    if (!linkBrightness || ddcMonitorCount < 2) {
      storeBrightness(selectedDisplay.name, targetVal)
    } else {
      var baseVal = typeof brightness[selectedDisplay.name] === "number" ? brightness[selectedDisplay.name] : targetVal
      var delta = targetVal - baseVal
      var next = Object.assign({}, brightness)
      for (var k in next) {
        if (typeof next[k] !== "number") continue
        next[k] = k === selectedDisplay.name ? targetVal : Model.clampBrightness(next[k] + delta)
      }
      root.brightness = next
    }
    brightnessDebounce.restart()
  }

  function showBrightnessOsd(percent) {
    if (!bar || !bar.shell) return
    bar.shell.summon("omarchy.osd", JSON.stringify({
      icon: "brightness",
      value: percent
    }))
  }

  // ---- Text size (shell base font + GTK text-scaling, via one CLI) ----
  function nearestTextStop(px) {
    var best = 0
    var bestDist = 1e9
    for (var i = 0; i < textSizeStops.length; i++) {
      var d = Math.abs(textSizeStops[i] - px)
      if (d < bestDist) { bestDist = d; best = i }
    }
    return best
  }

  // Effective stop index: the pending choice while a change is in flight,
  // otherwise whatever Style's live base-size rounds to.
  function currentTextIndex() {
    return textSizePreviewIndex >= 0 ? textSizePreviewIndex : nearestTextStop(Style.font.baseSize)
  }

  // px shown in the header: the pending stop if any, else the true base-size
  // (which may be an off-notch value set from the CLI).
  function displayedTextPx() {
    return textSizePreviewIndex >= 0 ? textSizeStops[textSizePreviewIndex] : Style.font.baseSize
  }

  function setTextSize(px) {
    textScaleProc.command = ["omarchy-display-text-size", String(px)]
    if (!textScaleProc.running) textScaleProc.running = true
  }

  function adjustTextSize(deltaSteps) {
    var idx = Math.max(0, Math.min(textSizeStops.length - 1, currentTextIndex() + deltaSteps))
    markReflowing()
    textSizePreviewIndex = idx
    setTextSize(textSizeStops[idx])
  }

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  Component.onCompleted: {
    refresh()
    if (!extrasProc.running) extrasProc.running = true
    if (!brightnessProc.running) brightnessProc.running = true
  }

  // KeyboardPanel primes focus at open-time, so SUPER-bound IPC summons land
  // with j/k ready to navigate. Keep a default landing point, but don't paint
  // the cursor until hover or the first navigation key.
  onOpenedChanged: {
    if (opened) {
      refresh()
      if (!extrasProc.running) extrasProc.running = true
      root.identify()
      if (!brightnessProc.running) brightnessProc.running = true
      root.selectedName = root.focusedDisplay ? root.focusedDisplay.name : ""
      focusSection = visibleSections[0]
      selectedIndex = sectionFirstIndex(focusSection)
      cursorActive = false
      root.applyError = ""
    }
  }

  onDisplaysChanged: clampCursor()
  onScaleValuesChanged: clampCursor()
  onResolutionsChanged: clampCursor()
  onRefreshRatesChanged: clampCursor()
  onVisibleSectionsChanged: clampCursor()

  // Only poll while the panel is open. Brightness is read at open-time alone:
  // DDC is slow, and only this panel and the brightness keys change it.
  Timer {
    interval: 5000
    running: root.opened
    repeat: true
    onTriggered: root.refresh()
  }

  Timer {
    interval: 500
    running: root.trialActive
    repeat: true
    onTriggered: {
      root.updateTrialSeconds()
      // The backend has reverted by now, so pick up what it restored.
      if (root.trialSeconds === 0) root.refresh()
    }
  }

  Process {
    id: stateProc
    command: ["/usr/bin/python3", "-B", root.backend, "state"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: root.readState(text)
    }
  }

  Process {
    id: brightnessProc
    command: ["/usr/bin/python3", "-B", root.backend, "brightness"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        try {
          root.brightness = JSON.parse(text)
        } catch (e) {
          root.brightness = ({})
        }
      }
    }
  }

  Process {
    id: applyProc
    stdout: StdioCollector { waitForEnd: true }
    stderr: StdioCollector {
      waitForEnd: true
      onStreamFinished: root.applyError = String(text || "").trim().slice(0, 200)
    }
    onRunningChanged: {
      if (running) return
      if (root.queuedApply !== "") root.runApply(root.queuedApply)
      else {
        root.displaysJson = ""
        root.refresh()
      }
    }
  }

  Process {
    id: trialProc
    stdout: StdioCollector { waitForEnd: true }
    onRunningChanged: if (!running) {
      root.displaysJson = ""
      root.refresh()
    }
  }

  Timer {
    id: brightnessDebounce
    interval: 180
    repeat: false
    onTriggered: {
      if (!root.selectedDisplay) return
      if (root.linkBrightness && root.ddcMonitorCount >= 2) {
        var snapshot = Object.assign({}, root.brightness)
        for (var k in snapshot) {
          if (typeof snapshot[k] === "number") root.queueBrightness(k, snapshot[k], false)
        }
        if (root.schedule && root.schedule.enabled)
          Quickshell.execDetached(["/usr/bin/python3", "-B", root.backend, "brightness-hold"])
      } else {
        root.queueBrightness(root.selectedDisplay.name, root.brightnessPercent, true)
      }
    }
  }

  Process {
    id: extrasProc
    command: ["/usr/bin/python3", "-B", root.backend, "extras"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        try {
          var e = JSON.parse(text)
          if (e && Array.isArray(e.scenes)) root.extras = e
        } catch (err) {}
      }
    }
  }

  Process {
    id: extraProc
    stdout: StdioCollector { waitForEnd: true }
    stderr: StdioCollector {
      waitForEnd: true
      onStreamFinished: root.extraError = String(text || "").trim().split("\n").pop().slice(0, 160)
    }
    onRunningChanged: {
      if (running) return
      if (root.queuedExtra) {
        var next = root.queuedExtra
        root.queuedExtra = null
        root.runExtra(next)
        return
      }
      if (!extrasProc.running) extrasProc.running = true
      root.refresh()
      if (!brightnessProc.running) brightnessProc.running = true
    }
  }

  Timer {
    id: identifyTimer
    interval: 2000
    onTriggered: root.identifying = false
  }

  // ¿Cuál es cuál?: a big number on every monitor for a moment.
  Variants {
    model: root.identifying ? Quickshell.screens : []

    PanelWindow {
      id: badge
      required property var modelData
      readonly property int number: root.numberOf(modelData.name)
      readonly property var display: {
        for (var i = 0; i < root.activeDisplays.length; i++)
          if (root.activeDisplays[i].name === modelData.name) return root.activeDisplays[i]
        return null
      }

      screen: modelData
      visible: number > 0
      anchors { top: true; bottom: true; left: true; right: true }
      color: "transparent"
      exclusionMode: ExclusionMode.Ignore
      WlrLayershell.namespace: "corico-monitor-identify"
      WlrLayershell.layer: WlrLayer.Overlay
      WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
      mask: Region {}

      Rectangle {
        anchors.centerIn: parent
        width: Math.min(parent.width, parent.height) * 0.32
        height: width
        radius: Style.cornerRadius > 0 ? Style.space(16) : 0
        color: Commons.Color.background
        border.width: 3
        border.color: Commons.Color.accent
        opacity: root.identifying ? 1 : 0
        scale: root.identifying ? 1 : 0.96
        Behavior on opacity { NumberAnimation { duration: Style.duration(180); easing.type: Easing.OutCubic } }
        Behavior on scale { NumberAnimation { duration: Style.duration(180); easing.type: Easing.OutCubic } }

        Column {
          anchors.centerIn: parent
          spacing: Style.space(6)
          Text {
            anchors.horizontalCenter: parent.horizontalCenter
            textFormat: Text.PlainText
            text: Commons.I18n.formatNumber(badge.number)
            color: Commons.Color.foreground
            font.family: Style.font.family
            font.pixelSize: Math.round(badge.height * 0.16)
            font.bold: true
          }
          Text {
            anchors.horizontalCenter: parent.horizontalCenter
            textFormat: Text.PlainText
            text: badge.display ? String(badge.display.model || "").slice(0, 40) : ""
            color: Commons.Color.foreground
            font.family: Style.font.family
            font.pixelSize: Style.font.title
          }
          Text {
            anchors.horizontalCenter: parent.horizontalCenter
            textFormat: Text.PlainText
            text: badge.modelData.name
            color: Qt.darker(Commons.Color.foreground, 1.4)
            font.family: Style.font.family
            font.pixelSize: Style.font.body
          }
        }
      }
    }
  }

  Process {
    id: setBrightnessProc
    stdout: StdioCollector { waitForEnd: true }
    // Do NOT re-read brightness after a set completes. The local value we just
    // wrote is authoritative; re-reading races the hardware and can return
    // nothing, which would make the slider bounce.
    onRunningChanged: {
      if (running) return
      root.flushBrightnessQueue()
    }
  }

  Process {
    id: actionProc
    stdout: StdioCollector { waitForEnd: true }
    onRunningChanged: if (!running) root.refresh()
  }

  // Applies text size via the CLI, which rewrites the shell override file;
  // Style picks the new base-size up through its own file watch, so there's
  // nothing to refresh here.
  Process {
    id: textScaleProc
    stdout: StdioCollector { waitForEnd: true }
  }

  Process {
    id: nightlightProc
    stdout: StdioCollector { waitForEnd: true }
    onRunningChanged: {
      if (running) return
      if (root.queuedNightlight) {
        var next = root.queuedNightlight
        root.queuedNightlight = null
        root.runNightlight(next)
      }
    }
  }

  Timer {
    id: nightlightDebounce
    interval: 180
    repeat: false
    onTriggered: root.runNightlight(["nightlight", "set", String(root.pendingNightlightTemp)])
  }

  // Clears the hover-suppression flag once the reflow triggered by a text-size
  // change has settled.
  Timer {
    id: reflowSettle
    interval: 300
    repeat: false
    onTriggered: root.reflowingText = false
  }

  // Once Style's base-size catches up to the pending choice, drop the preview
  // so the slider tracks the live value again. The change itself reflows the
  // panel, so suppress hover for a beat while it lands.
  Connections {
    target: Style
    function onFontBaseSizeChanged() {
      root.markReflowing()
      if (root.textSizePreviewIndex >= 0
          && root.nearestTextStop(Style.font.baseSize) === root.textSizePreviewIndex)
        root.textSizePreviewIndex = -1
    }
  }

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: Quickshell.screens.length > 1 ? "󰍺" : "󰍹"
    tooltipText: root.barTooltipText
    onPressed: function(b) {
      if (b === Qt.RightButton) root.cycleScene()
      else root.toggle()
    }
    onWheelMoved: function(delta) {
      var focused = root.focusedDisplay
      if (!focused) return
      if (typeof root.brightness[focused.name] !== "number") {
        if (!brightnessProc.running) brightnessProc.running = true
        return
      }
      var wheel = Util.wheelSteps(root.wheelAccumulator, delta)
      root.wheelAccumulator = wheel.remainder
      if (wheel.steps === 0) return
      var stepDelta = wheel.steps * 5
      if (root.linkBrightness && root.ddcMonitorCount >= 2) {
        var snap = Object.assign({}, root.brightness)
        for (var k in snap) {
          if (typeof snap[k] !== "number") continue
          root.queueBrightness(k, snap[k] + stepDelta, false)
        }
        if (root.schedule && root.schedule.enabled)
          Quickshell.execDetached(["/usr/bin/python3", "-B", root.backend, "brightness-hold"])
        root.showBrightnessOsd(root.brightness[focused.name])
      } else {
        root.setBrightness(focused.name, root.brightness[focused.name] + stepDelta)
        root.showBrightnessOsd(root.brightness[focused.name])
      }
    }

    Rectangle {
      visible: root.barStatusActive
      width: 5
      height: 5
      radius: 3
      anchors.top: parent.top
      anchors.right: parent.right
      anchors.topMargin: Style.space(4)
      anchors.rightMargin: Style.space(4)
      color: (root.extras.game && root.extras.game.active) ? Commons.Color.accent
        : root.nightlightEnabled ? Commons.Color.warning : Commons.Color.accent
    }
  }

  KeyboardPanel {
    id: panel
    anchorItem: button
    owner: root
    bar: root.bar
    open: root.opened
    focusTarget: panel.loadedContent
    contentWidth: panel.fittedContentWidth(Style.space(440))
    contentHeight: panel.fittedContentHeight(panel.loadedContentHeight, Style.space(980))

    content: PanelKeyCatcher {
      id: keyCatcher
      property alias scrollArea: scrollArea
      property alias scenesSection: scenesSection
      blocked: brightnessSection.typing || scenesSection.typing
      implicitHeight: panelColumn.implicitHeight
      anchors.fill: parent
      onMoveRequested: function(dx, dy) {
        if (!root.cursorActive) { root.cursorActive = true; return }
        if (root.trialActive) return
        if (dy !== 0) root.moveCursor(dy)
        else if (dx !== 0) root.moveCursorH(dx)
      }
      onActivateRequested: if (root.cursorActive && !root.trialActive) root.activateCursor()
      onCloseRequested: root.close()
      onTabRequested: function(direction) { root.switchPanel(direction) }
      onTextKey: function(t, modifiers) {
        if (modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)) return
        if (t === "1") root.activeTab = "daily"
        else if (t === "2") root.activeTab = "config"
        else if (t === "i" || t === "I") root.identify()
      }

      ScrollView {
        id: scrollArea
        anchors.fill: parent
        clip: true
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        ScrollBar.vertical.policy: panelColumn.implicitHeight > height ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff
        Binding {
          target: scrollArea.contentItem
          property: "interactive"
          value: panelColumn.implicitHeight > scrollArea.height
        }

        Column {
          id: panelColumn
          width: scrollArea.availableWidth
          spacing: Style.space(14)

          // ---------- Hero: display icon · title/selected monitor ----------
          Item {
            width: parent.width
            implicitHeight: Math.max(heroIcon.implicitHeight, heroLabels.implicitHeight)

            Text {
              id: heroIcon
              textFormat: Text.PlainText
              text: root.displays.length > 1 ? "󰍺" : "󰍹"
              color: root.bar.foreground
              font.family: root.bar.fontFamily
              font.pixelSize: Style.font.display
              anchors.left: parent.left
              anchors.verticalCenter: parent.verticalCenter
            }

            Column {
              id: heroLabels
              anchors.left: heroIcon.right
              anchors.leftMargin: Style.space(14)
              anchors.right: parent.right
              anchors.verticalCenter: parent.verticalCenter
              spacing: Style.space(2)

              Text {
                text: strings.t("title")
                textFormat: Text.PlainText
                color: root.bar.foreground
                font.family: root.bar.fontFamily
                font.pixelSize: Style.font.title
                font.bold: true
                elide: Text.ElideRight
                width: parent.width
              }

              Text {
                textFormat: Text.PlainText
                text: root.selectedDisplay
                  ? (root.selectedDisplay.name + " · " + root.selectedDisplay.model).toUpperCase()
                  : ""
                color: Qt.darker(root.bar.foreground, 1.4)
                font.family: root.bar.fontFamily
                font.pixelSize: Style.font.caption
                font.bold: true
                font.letterSpacing: 1.2
                elide: Text.ElideRight
                width: parent.width
              }
            }
          }

          // ---------- Refresh-rate confirmation ----------
          TrialSection {
            plugin: root
          }

          Text {
            visible: root.applyError !== ""
            textFormat: Text.PlainText
            text: root.applyError
            color: Commons.Color.accent
            font.family: root.bar.fontFamily
            font.pixelSize: Style.font.caption
            wrapMode: Text.Wrap
            width: parent.width
          }

          Column {
            width: parent.width
            spacing: Style.space(12)
            enabled: !root.trialActive
            opacity: root.trialActive ? 0.45 : 1

            // ---------- Quick Monitor Selector Chips (always visible on Daily & Config) ----------
            Grid {
              id: monSelectorRow
              visible: root.activeDisplays.length > 1
              width: parent.width
              columns: Math.min(3, root.numbered.length)
              spacing: Style.spacing.xs
              readonly property real cellWidth: (width - spacing * (columns - 1)) / columns

              Repeater {
                model: root.numbered
                Button {
                  required property var modelData
                  required property int index
                  width: monSelectorRow.cellWidth
                  text: Commons.I18n.formatNumber(index + 1) + " · " + modelData.name + " " + Math.round(modelData.refreshRate) + "Hz"
                    + (Number(modelData.vrr) > 0 ? " · VRR" : "")
                  fontSize: Style.font.caption
                  foreground: root.bar.foreground
                  accent: Commons.Color.accent
                  fontFamily: root.bar.fontFamily
                  bordered: true
                  selected: root.selectedDisplay && root.selectedDisplay.name === modelData.name
                  horizontalPadding: Style.space(6)
                  verticalPadding: Style.space(4)
                  onClicked: root.selectedName = modelData.name
                }
              }
            }

            // ---------- 2-Tab Switcher: Daily vs Config ----------
            Row {
              id: monTabBar
              width: parent.width
              spacing: Style.spacing.xs
              readonly property real tw: Math.floor((width - spacing) / 2)

              Button {
                width: monTabBar.tw
                text: "◈ " + strings.t("tab.daily")
                fontSize: Style.font.caption
                foreground: root.bar.foreground
                accent: Commons.Color.accent
                fontFamily: root.bar.fontFamily
                bordered: true
                selected: root.activeTab === "daily"
                verticalPadding: Style.space(5)
                onClicked: root.activeTab = "daily"
              }
              Button {
                width: monTabBar.tw
                text: "󰒓 " + strings.t("tab.config")
                fontSize: Style.font.caption
                foreground: root.bar.foreground
                accent: Commons.Color.accent
                fontFamily: root.bar.fontFamily
                bordered: true
                selected: root.activeTab === "config"
                verticalPadding: Style.space(5)
                onClicked: root.activeTab = "config"
              }
            }

            // ==================== TAB 1: DAILY (Scenes + Brightness + Arrangement, Advanced folded) ====================
            Column {
              visible: root.activeTab === "daily"
              width: parent.width
              spacing: Style.space(12)

              ScenesSection {
                id: scenesSection
                plugin: root
                show: "main"
              }

              PanelSeparator { foreground: root.bar.foreground }

              BrightnessSection {
                plugin: root
                show: "main"
              }

              PanelSeparator {
                visible: root.activeDisplays.length > 1
                foreground: root.bar.foreground
              }

              ArrangeSection { plugin: root }

              PanelSeparator { foreground: root.bar.foreground }

              OptionPill {
                plugin: root
                section: "advanced"
                optionIndex: 0
                width: parent.width
                bordered: false
                leftAlign: true
                text: (root.advancedOpen ? "󰅀  " : "󰅂  ") + strings.t("advanced")
                  + (root.advancedOpen ? "" : "   " + root.advancedSummary())
                onClicked: root.advancedOpen = !root.advancedOpen
              }

              Column {
                visible: root.advancedOpen
                width: parent.width
                spacing: Style.space(12)

                BrightnessSection {
                  id: brightnessSection
                  plugin: root
                  show: "setup"
                }

                ScenesSection {
                  plugin: root
                  show: "setup"
                }
              }
            }

            // ==================== TAB 2: CONFIG (Orientation + Hz + Scale + Text Size + Monitors) ====================
            Column {
              visible: root.activeTab === "config"
              width: parent.width
              spacing: Style.space(12)

              OrientationSection { plugin: root }

              PanelSeparator {
                visible: root.resolutions.length > 1
                foreground: root.bar.foreground
              }

              ResolutionSection { plugin: root }

              PanelSeparator {
                visible: root.refreshRates.length > 1
                foreground: root.bar.foreground
              }

              RefreshSection { plugin: root }

              PanelSeparator {
                visible: root.selectedDisplay !== null
                foreground: root.bar.foreground
              }

              VrrSection { plugin: root }

              PanelSeparator { foreground: root.bar.foreground }

              ScaleSection { plugin: root }

              PanelSeparator { foreground: root.bar.foreground }

              TextSizeSection { plugin: root }

              PanelSeparator {
                visible: root.displays.length > 1
                foreground: root.bar.foreground
              }

              DisplaysSection { plugin: root }
            }

            Item {
              width: parent.width
              height: Style.space(4)
            }
          }
        }
      }
    }
  }
}
