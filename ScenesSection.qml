import QtQuick
import QtQuick.Controls
import Quickshell
import qs.Ui
import qs.Commons
import qs.Commons as Commons
import "Model.js" as Model

// Scenes: saved monitor setups, and Identify. `show` picks the part: "main"
// is the scenes and saving one, "setup" the scene for a set of monitors and
// game mode, which the panel folds under Advanced.
Column {
  id: part
  required property var plugin
  property string show: "main"
  // A scene for the monitors plugged in now, applied when they're plugged in again.
  readonly property var hotplug: part.plugin.extras.hotplug || null
  // Game mode: a scene while a game is open, and the setup from before after.
  readonly property var game: part.plugin.extras.game || null
  readonly property var strings: part.plugin.translations
  readonly property bool typing: sceneName.activeFocus
  property string pendingDelete: ""
  Timer {
    id: deleteReset
    interval: 4000
    onTriggered: part.pendingDelete = ""
  }
  function submitName() { sceneName.submit() }
  width: parent.width
  spacing: Style.space(8)

  Column {
    visible: part.show === "main"
    width: parent.width
    spacing: Style.space(8)

    Item {
      width: parent.width
      implicitHeight: scenesHeader.implicitHeight
      PanelSectionHeader {
        id: scenesHeader
        text: part.strings.t("scenes")
        foreground: part.plugin.bar.foreground
        fontFamily: part.plugin.bar.fontFamily
        anchors.left: parent.left
      }
      Button {
        visible: part.plugin.activeDisplays.length > 1
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        text: part.strings.t("identify")
        iconText: "󰍹"
        fontSize: Style.font.caption
        foreground: part.plugin.bar.foreground
        fontFamily: part.plugin.bar.fontFamily
        bordered: true
        onClicked: part.plugin.identify()
      }
    }

    Grid {
      id: sceneGrid
      visible: part.plugin.extras.scenes.length > 0
      width: parent.width
      columns: 2
      spacing: Style.spacing.xs
      readonly property real cellWidth: (width - spacing) / 2

      Repeater {
        model: part.plugin ? part.plugin.extras.scenes : []
        Item {
          required property var modelData
          required property int index
          readonly property bool armed: part.pendingDelete === modelData.name
          width: sceneGrid.cellWidth
          height: scenePill.implicitHeight

          OptionPill {
            id: scenePill
            plugin: part.plugin
            section: "scenes"
            optionIndex: parent.index
            anchors.left: parent.left
            anchors.right: updateBtn.visible ? updateBtn.left : parent.right
            anchors.rightMargin: updateBtn.visible ? Style.space(4) : 0
            text: parent.armed
              ? ("⚠ " + part.strings.t("scenes.confirmDelete"))
              : ("󰕰  " + modelData.name)
            active: !parent.armed && part.plugin.activeScene === modelData.name
            tooltipText: parent.armed
              ? part.strings.t("scenes.confirmDeleteTip").arg(modelData.name)
              : part.strings.t("scene.tooltip").arg(modelData.monitors.join(", "))
                + (modelData.keyboard ? "\n" + part.strings.t("scene.keyboard") : "")
                + (modelData.screen ? "\n" + part.strings.t("scene.screen") : "")
                + (modelData.vrr && modelData.vrr.length ? "\n" + part.strings.t("scene.vrr").arg(modelData.vrr.join(", ")) : "")
            onClicked: {
              part.pendingDelete = ""
              deleteReset.stop()
              part.plugin.runExtra(["scene-apply", modelData.name])
            }
            onRightClicked: {
              if (parent.armed) {
                part.pendingDelete = ""
                deleteReset.stop()
                part.plugin.runExtra(["scene-delete", modelData.name])
              } else {
                part.pendingDelete = modelData.name
                deleteReset.restart()
              }
            }
          }

          Button {
            id: updateBtn
            visible: !parent.armed
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            height: scenePill.height
            text: "󰑐"
            tooltipText: part.strings.t("scenes.update").arg(modelData.name)
            fontSize: Style.font.caption
            foreground: part.plugin.bar.foreground
            fontFamily: part.plugin.bar.fontFamily
            horizontalPadding: Style.space(6)
            verticalPadding: Style.spacing.controlPaddingY
            bordered: true
            onClicked: {
              part.pendingDelete = ""
              deleteReset.stop()
              part.plugin.runExtra(["scene-save", modelData.name])
            }
          }
        }
      }
    }

    Text {
      textFormat: Text.PlainText
      text: part.plugin.extras.scenes.length > 0 ? part.strings.t("scenes.hint") + " " + part.strings.t("scenes.shortcut") : part.strings.t("scenes.empty")
        + (part.plugin.extras.keyboard || part.plugin.extras.screen ? " " + part.strings.t("scenes.more") : "")
      color: Qt.darker(part.plugin.bar.foreground, 1.4)
      font.family: part.plugin.bar.fontFamily
      font.pixelSize: Style.font.caption
      wrapMode: Text.WordWrap
      width: parent.width
    }

    Row {
      width: parent.width
      spacing: Style.spacing.xs
      TextField {
        id: sceneName
        width: parent.width - sceneSave.width - parent.spacing
        placeholderText: part.strings.t("scenes.placeholder")
        foreground: part.plugin.bar.foreground
        font.family: part.plugin.bar.fontFamily
        font.pixelSize: Style.font.body
        maximumLength: 40
        function submit() {
          if (text.trim().length) { part.plugin.runExtra(["scene-save", text.trim()]); text = ""; focus = false }
        }
        Keys.onReturnPressed: function(event) { submit(); event.accepted = true }
        Keys.onEnterPressed: function(event) { submit(); event.accepted = true }
        Keys.onEscapePressed: function(event) { text = ""; focus = false; event.accepted = true }
      }
      OptionPill {
        plugin: part.plugin
        id: sceneSave
        section: "scenesave"
        optionIndex: 0
        text: "󰆓  " + part.strings.t("scenes.save")
        onClicked: sceneName.submit()
      }
    }
  }

  Column {
    visible: part.show === "setup"
    width: parent.width
    spacing: Style.space(8)


    Toggle {
      visible: !!part.hotplug
      width: parent.width
      label: part.strings.t("hotplug")
      description: part.strings.t("hotplug.desc")
      checked: !!part.hotplug && part.hotplug.enabled
      foreground: part.plugin.bar.foreground
      fontFamily: part.plugin.bar.fontFamily
      onClicked: part.plugin.runExtra(["hotplug-set", "enabled", checked ? "off" : "on"])
    }

    Column {
      visible: !!part.hotplug && part.hotplug.enabled
      width: parent.width
      spacing: Style.space(6)

      Text {
        textFormat: Text.PlainText
        text: !part.hotplug ? ""
          : part.plugin.extras.scenes.length === 0 ? part.strings.t("hotplug.none")
          : part.strings.t("hotplug.pick").arg(part.hotplug.monitors.join(" + "))
        color: Qt.darker(part.plugin.bar.foreground, 1.4)
        font.family: part.plugin.bar.fontFamily
        font.pixelSize: Style.font.caption
        wrapMode: Text.WordWrap
        width: parent.width
      }

      Grid {
        id: hotplugGrid
        width: parent.width
        columns: 2
        spacing: Style.spacing.xs
        readonly property real cellWidth: (width - spacing) / 2

        Repeater {
          model: part.plugin ? part.plugin.extras.scenes : []
          OptionPill {
            plugin: part.plugin
            required property var modelData
            required property int index
            section: "hotplugscene"
            optionIndex: index
            width: hotplugGrid.cellWidth
            text: "󰍹  " + modelData.name
            active: !!part.hotplug && part.hotplug.scene === modelData.name
            onClicked: part.plugin.runExtra(["hotplug-set", "scene", active ? "" : modelData.name])
          }
        }
      }

      Text {
        visible: !!part.hotplug && part.hotplug.others > 0
        textFormat: Text.PlainText
        text: part.hotplug ? part.strings.tn("hotplug.others", part.hotplug.others).arg(Commons.I18n.formatNumber(part.hotplug.others)) : ""
        color: Qt.darker(part.plugin.bar.foreground, 1.4)
        font.family: part.plugin.bar.fontFamily
        font.pixelSize: Style.font.caption
        wrapMode: Text.WordWrap
        width: parent.width
      }
    }


    Toggle {
      visible: !!part.game
      width: parent.width
      label: part.strings.t("game")
      description: part.strings.t("game.desc")
      checked: !!part.game && part.game.enabled
      foreground: part.plugin.bar.foreground
      fontFamily: part.plugin.bar.fontFamily
      onClicked: part.plugin.runExtra(["game-set", "enabled", checked ? "off" : "on"])
    }

    Column {
      visible: !!part.game && part.game.enabled
      width: parent.width
      spacing: Style.space(6)

      Text {
        textFormat: Text.PlainText
        text: part.plugin.extras.scenes.length > 0 ? part.strings.t("game.pick") : part.strings.t("game.none")
        color: Qt.darker(part.plugin.bar.foreground, 1.4)
        font.family: part.plugin.bar.fontFamily
        font.pixelSize: Style.font.caption
        wrapMode: Text.WordWrap
        width: parent.width
      }

      Grid {
        id: gameGrid
        width: parent.width
        columns: 2
        spacing: Style.spacing.xs
        readonly property real cellWidth: (width - spacing) / 2

        Repeater {
          model: part.plugin ? part.plugin.extras.scenes : []
          OptionPill {
            plugin: part.plugin
            required property var modelData
            required property int index
            section: "gamescene"
            optionIndex: index
            width: gameGrid.cellWidth
            text: "󰊗  " + modelData.name
            active: !!part.game && part.game.scene === modelData.name
            onClicked: part.plugin.runExtra(["game-set", "scene", active ? "" : modelData.name])
          }
        }
      }

      Text {
        visible: !!part.game && part.game.active
        textFormat: Text.PlainText
        text: part.game ? part.strings.t("game.active").arg(part.game.scene) : ""
        color: part.plugin.bar.foreground
        font.family: part.plugin.bar.fontFamily
        font.pixelSize: Style.font.caption
        wrapMode: Text.WordWrap
        width: parent.width
      }
    }
  }

  Text {
    visible: part.show === "main" && part.plugin.extraError !== ""
    textFormat: Text.PlainText
    text: part.plugin.extraError
    color: Commons.Color.urgent
    font.family: part.plugin.bar.fontFamily
    font.pixelSize: Style.font.caption
    wrapMode: Text.WordWrap
    width: parent.width
  }
}
