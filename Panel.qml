import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

Panel {
  id: root
  moduleName: "io.github.labrat-0.omaroku"
  ipcTarget: "io.github.labrat-0.omaroku"
  manageIpc: false

  // The host strips __sourceDir from third-party manifests, so find the
  // helper relative to this file instead.
  readonly property string helper: String(Qt.resolvedUrl("bin/omaroku")).replace(/^file:\/\//, "")
  // Polled for status: one small Python process, no shell in between.
  readonly property string stateTool: String(Qt.resolvedUrl("bin/state.py")).replace(/^file:\/\//, "")
  readonly property string ratTool: String(Qt.resolvedUrl("bin/rattube.py")).replace(/^file:\/\//, "")
  property string ratPackageVersion: ""
  property var ratTvVersions: ({})
  property bool ratChecking: false
  property string ratCheckedAt: ""
  Translations { id: ratStrings; directory: Qt.resolvedUrl("i18n") }

  readonly property int refreshIntervalSec: Math.max(2, Number(setting("refreshIntervalSec", 5)))

  property bool installed: true
  property bool alive: false
  property string castState: "idle"
  property string castMessage: ""
  property string castName: ""
  property string castTarget: ""
  property bool extended: false
  property bool firewallOk: true
  property var sinks: []
  property bool discovering: false
  property string castMode: "mirror"   // mirror | extend | session
  property string castOutput: ""
  property string actionStatus: ""
  property string encoder: ""
  property string remote: ""
  property string sound: "tv"
  property int sync: 0
  property string tv: ""
  property bool screenOff: false
  property string camera: "off"
  property string corner: "br"
  property bool hasCamera: false

  readonly property var soundLabels: ({ tv: "TV only", laptop: "Laptop only", both: "TV and laptop" })
  readonly property var soundNext: ({ tv: "laptop", laptop: "both", both: "tv" })
  readonly property var cornerLabels: ({ br: "bottom right", bl: "bottom left" })
  readonly property var encoderLabels: ({ vaapi: "GPU (VA-API)", nvenc: "GPU (NVENC)", x264: "CPU (x264)" })

  readonly property bool casting: alive && castState === "streaming"
  readonly property bool connecting: alive && castState === "connecting"
  readonly property bool session: alive && castOutput === "session"
  readonly property var modeNext: ({ mirror: "extend", extend: "session", session: "mirror" })
  readonly property var modeInfo: ({
    mirror:  { glyph: "󰍹", title: "Mode: mirror", subtitle: "TV shows this screen", verb: "Mirror to " },
    extend:  { glyph: "󰍺", title: "Mode: extend", subtitle: "TV becomes a second display to the right", verb: "Extend to " },
    session: { glyph: "󰎈", title: "Mode: RATLABS session",
               subtitle: "Your sound on the TV; the screen stays private", verb: "Session on " }
  })

  property int cursorIndex: 0
  property int buttonIndex: -1   // -1: the row itself; >= 0: one of its inline buttons
  property bool cursorActive: false

  readonly property color brand: "#a24dff"
  readonly property color foreground: bar ? bar.foreground : Commons.Color.foreground
  readonly property color dim: Qt.darker(foreground, 1.55)
  readonly property string fontFamily: bar ? bar.fontFamily : Style.font.family
  readonly property color hoverFill: bar ? Style.hoverFillFor(bar.foreground, Commons.Color.accent) : "transparent"
  readonly property color selectedFill: bar ? Style.selectedFillFor(bar.foreground, Commons.Color.accent) : "transparent"
  readonly property color barIconColor: casting
    ? Commons.Color.accent
    : (connecting ? barForeground : Qt.darker(barForeground, 1.55))

  readonly property string statusText: {
    if (!installed) return "Needs wf-recorder, ffmpeg and avahi"
    if (casting) return (session ? "RATLABS session on " : (extended ? "Extending to " : "Mirroring to ")) + castName
    if (connecting) return castMessage !== "" ? castMessage + "…" : "Connecting…"
    if (castState === "error" && castMessage !== "") return castMessage
    return "Not casting"
  }

  // Each entry drives one row in the panel and one stop on the keyboard cursor.
  readonly property var actions: {
    var out = []
    out.push({ section: "RAT-TUBE", key: "rat-check", glyph: "󰑐",
               title: ratStrings.t(root.ratChecking ? "rat.checking" : "rat.check"),
               subtitle: root.ratPackageVersion !== "" ? ratStrings.t("rat.package").arg(root.ratPackageVersion) : ratStrings.t("rat.noPackage") })
    for (var target of ["graceland", "kickmistie"]) {
      var name = target === "graceland" ? "Graceland" : "KickMistie"
      var address = target === "graceland" ? "10.10.10.97" : "10.10.10.98"
      var record = root.ratTvVersions[target]
      var status = ratStrings.t("rat.notChecked")
      if (record) {
        if (record.version) status = ratStrings.t("rat.seen").arg(record.version).arg(root.ratCheckedAt)
        else status = ratStrings.t("rat.error." + record.error)
      }
      out.push({ section: "RAT-TUBE", key: "rat-update-" + target, glyph: "󰇚",
                 title: ratStrings.t("rat.update").arg(name),
                 subtitle: ratStrings.t("rat.target").arg(status).arg(address) })
    }
    out.push({ section: "RAT-TUBE", key: "rat-update-both", glyph: "󰇚",
               title: ratStrings.t("rat.both"), subtitle: ratStrings.t("rat.privatePrompt") })
    if (alive) {
      out.push({ section: "CAST", key: "stop", glyph: "󰅖", danger: true,
                 title: connecting ? "Cancel" : "Disconnect",
                 subtitle: connecting ? "Stop trying to reach " + castName
                                      : (session ? "End the session on " + castName
                                                 : (extended ? "Stop casting and remove the extra display" : "Stop casting to " + castName)) + "  (s)" })
      if (remote !== "")
        out.push({ section: "LIVE", key: "", glyph: "󰕾", title: "TV volume", subtitle: "Roku remote  (- / +)",
                   buttons: [{ key: "voldown", glyph: "󰝞", tip: "Down" },
                             { key: "mute", glyph: "󰝟", tip: "Mute" },
                             { key: "volup", glyph: "󰝝", tip: "Up" }] })
      var syncBtns = [{ key: "syncearlier", glyph: "󰒮", tip: "Sound earlier" },
                      { key: "synctest", glyph: "󱑆", tip: "Flash + beep test" },
                      { key: "synclater", glyph: "󰒭", tip: "Sound later" }]
      if (sync !== 0) syncBtns.push({ key: "syncreset", glyph: "󰑙", tip: "Reset" })
      // A session shows a still card: there is no picture for the sound to sync with.
      if (!session) out.push({ section: "LIVE", key: "", glyph: "󱑆",
                 title: "Sync " + (sync === 0 ? "0 ms" : (sync > 0 ? "+" + sync + " ms" : sync + " ms")),
                 subtitle: "For " + (tv !== "" ? tv : "this TV") + ": test, then nudge  ([ / ])",
                 buttons: syncBtns })
    } else {
      if (castState === "error" && castTarget !== "")
        out.push({ section: "CAST", key: "retry", glyph: "󰀦", warn: true,
                   title: "Couldn't connect to " + castName,
                   subtitle: (castMessage.indexOf("never connected") !== -1
                              ? "Accept the prompt on the TV, or set Screen mirroring to Prompt"
                              : castMessage) + ". Press to try again" })
      var mi = modeInfo[castMode] || modeInfo.mirror
      // Click the row to step through the modes, or pick one with its button.
      out.push({ section: "CAST", key: "mode", glyph: mi.glyph, title: mi.title, subtitle: mi.subtitle + "  (m / e / v)",
                 buttons: [{ key: "mode-mirror", glyph: modeInfo.mirror.glyph, tip: "Mirror", on: castMode === "mirror" },
                           { key: "mode-extend", glyph: modeInfo.extend.glyph, tip: "Extend", on: castMode === "extend" },
                           { key: "mode-session", glyph: modeInfo.session.glyph, tip: "RATLABS session", on: castMode === "session" }] })
      for (var i = 0; i < sinks.length; i++)
        out.push({ section: "CAST", key: "cast", sink: sinks[i], glyph: castMode === "session" ? "󰎈" : "󰄘",
                   title: sinks[i].name, subtitle: mi.verb + sinks[i].ip })
      out.push({ section: "CAST", key: "refresh", glyph: "󰑐",
                 title: discovering ? "Looking for TVs…" : (sinks.length ? "Look again" : "No TVs found, look again"),
                 subtitle: "TVs on your Wi-Fi that allow screen mirroring" })
    }
    if (alive && !session)
      out.push({ section: "OPTIONS", key: "screen", glyph: screenOff ? "󰶐" : "󰍹",
                 title: screenOff ? "Laptop screen: off" : "Laptop screen: on",
                 subtitle: screenOff ? "TV only. Brightness keys also bring it back (l)"
                                     : "Turn it dark and use the TV only (l)" })
    out.push({ section: "OPTIONS", key: "sound", glyph: sound === "laptop" ? "󰓃" : "󰕾",
               title: "Sound: " + (soundLabels[sound] || sound),
               subtitle: sound === "tv" ? "Volume keys set the TV level" : (sound === "both" ? "The laptop plays ahead of the TV" : "The TV stays silent") })
    if (hasCamera) {
      out.push({ section: "OPTIONS", key: "camera", glyph: camera === "on" ? "󰄀" : "󰗟",
                 title: camera === "on" ? "Hide camera" : "Show camera",
                 subtitle: camera === "on" ? "On, " + (cornerLabels[corner] || corner)
                                           : "Webcam in a corner, for casts and recordings",
                 buttons: camera === "on" ? [{ key: "corner", glyph: corner === "br" ? "󰁍" : "󰁔",
                                               tip: "Move " + (corner === "br" ? "left" : "right") }] : [] })
    }
    if (!firewallOk)
      out.push({ section: "OPTIONS", key: "firewall", glyph: "󰒃", title: "Open firewall for casting",
                 subtitle: "One-time: lets the TV connect back (asks for password)" })
    return out
  }

  readonly property var visibleActions: actions

  // Status at a glance, under the hero.
  readonly property var chips: {
    var out = []
    if (encoder !== "") out.push({ text: encoderLabels[encoder] || encoder, hot: false })
    if (session) out.push({ text: "RATLABS SESSIONS", hot: true })
    out.push({ text: "1080p · 30 fps", hot: casting })
    out.push({ text: "sound: " + (soundLabels[sound] || sound), hot: false })
    if (sync !== 0) out.push({ text: "sync " + (sync > 0 ? "+" : "") + sync + " ms", hot: false })
    if (camera === "on") out.push({ text: "camera on", hot: true })
    if (screenOff) out.push({ text: "TV only", hot: true })
    if (extended) out.push({ text: "workspace 9", hot: casting })
    return out
  }

  function runHelper(args) {
    Quickshell.execDetached(["env", "OMAROKU_MODE=" + extendModeSetting, helper].concat(args))
    statusDelay.restart()
  }

  readonly property string extendModeSetting: String(setting("extendMode", "1920x1080@60"))

  function refresh() {
    if (!statusProc.running) statusProc.running = true
  }

  function discover() {
    if (discoverProc.running) return
    discovering = true
    discoverProc.running = true
  }

  function castTo(sink) {
    actionStatus = ""
    castState = "connecting"
    castMessage = "Connecting to " + sink.name
    alive = true
    runHelper([castMode, sink.id, sink.name])
  }

  function activate(key, action) {
    if (key === "rat-check") { checkRatTube(true); return }
    if (key === "rat-update-graceland" || key === "rat-update-kickmistie" || key === "rat-update-both") {
      var target = key.slice("rat-update-".length)
      Quickshell.execDetached(["python3", root.ratTool, "update", target])
      root.close()
      return
    }
    if (key === "cast" && action) castTo(action.sink)
    else if (key === "retry") castTo({ id: "miracast:" + castTarget, name: castName })
    else if (key === "mode") castMode = modeNext[castMode] || "mirror"
    else if (key.indexOf("mode-") === 0) castMode = key.slice(5)
    else if (key === "refresh") discover()
    else if (key === "stop") { actionStatus = ""; runHelper(["stop"]) }
    else if (key === "screen") { screenOff = !screenOff; runHelper(["screen", screenOff ? "off" : "on"]) }
    else if (key === "sound") { sound = soundNext[sound] || "tv"; runHelper(["sound", sound]) }
    else if (key === "camera") { camera = camera === "on" ? "off" : "on"; runHelper(["camera", camera]) }
    else if (key === "corner") { corner = corner === "br" ? "bl" : "br"; runHelper(["corner", corner]) }
    else if (key === "synctest") { runHelper(["synctest"]); close() }
    else if (key === "syncearlier") { sync -= 50; runHelper(["sync", "-50"]) }
    else if (key === "synclater") { sync += 50; runHelper(["sync", "+50"]) }
    else if (key === "syncreset") { sync = 0; runHelper(["sync", "0"]) }
    else if (key === "volup") runHelper(["remote", "VolumeUp"])
    else if (key === "voldown") runHelper(["remote", "VolumeDown"])
    else if (key === "mute") runHelper(["remote", "VolumeMute"])
    else if (key === "firewall") { actionStatus = "Waiting for the password prompt…"; runHelper(["firewall"]) }
  }

  function ensureCursor() {
    if (cursorIndex >= visibleActions.length) cursorIndex = Math.max(0, visibleActions.length - 1)
    if (cursorIndex < 0) cursorIndex = 0
  }

  function rowButtons(i) {
    var a = visibleActions[i]
    return a && a.buttons ? a.buttons : []
  }

  function moveCursor(dx, dy) {
    cursorActive = true
    if (dx !== 0) {
      var n = rowButtons(cursorIndex).length
      if (n === 0) return
      var lo = visibleActions[cursorIndex].key !== "" ? -1 : 0
      buttonIndex = Math.max(lo, Math.min(n - 1, buttonIndex + (dx > 0 ? 1 : -1)))
      return
    }
    if (dy === 0) return
    cursorIndex = Math.max(0, Math.min(visibleActions.length - 1, cursorIndex + (dy > 0 ? 1 : -1)))
    var a = visibleActions[cursorIndex]
    buttonIndex = a && a.key === "" && rowButtons(cursorIndex).length ? 0 : -1
    Qt.callLater(ensureCursorVisible)
  }

  function ensureCursorVisible() {
    var item = actionRepeater.itemAt(cursorIndex)
    if (!item) return
    var point = item.mapToItem(column, 0, 0)
    var nextY = flick.contentY
    if (point.y < nextY) nextY = point.y
    else if (point.y + item.height > nextY + flick.height) nextY = point.y + item.height - flick.height
    flick.contentY = Math.max(0, Math.min(Math.max(0, flick.contentHeight - flick.height), nextY))
  }

  function activateCursor() {
    ensureCursor()
    var action = visibleActions[cursorIndex]
    if (!action) return
    var b = rowButtons(cursorIndex)
    if (buttonIndex >= 0 && buttonIndex < b.length) activate(b[buttonIndex].key, action)
    else if (action.key !== "") activate(action.key, action)
  }

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  onOpenedChanged: if (opened) {
    cursorActive = false
    cursorIndex = 0
    buttonIndex = -1
    actionStatus = ""
    refresh()
    checkRatTube(false) // Local package only. TV queries require the explicit Check action.
    if (!alive) discover()
    Qt.callLater(function() { keyCatcher.forceActiveFocus() })
  }
  onVisibleActionsChanged: ensureCursor()

  IpcHandler {
    target: root.ipcTarget
    function open(): void { root.open() }
    function close(): void { root.close() }
    function toggle(): void { root.toggle() }
    function discover(): string { root.discover(); return "ok" }
    function camera(): string { root.activate("camera"); return root.camera }
    function screen(): string { if (root.alive) root.activate("screen"); return root.screenOff ? "off" : "on" }
    function stop(): string { root.activate("stop"); return "ok" }
    function status(): string { return root.statusText }
  }

  Process {
    id: statusProc
    command: [root.stateTool, "status"]
    stdout: StdioCollector { id: statusOut; waitForEnd: true }
    onExited: function(exitCode) {
      try {
        var s = JSON.parse(String(statusOut.text || "").trim())
        var c = s.cast || {}
        root.installed = s.installed === true
        root.alive = s.alive === true
        root.extended = s.extended === true
        root.firewallOk = s.firewall === true
        root.castState = String(c.state || "idle")
        root.castMessage = String(c.message || "")
        root.castName = String(c.name || c.target || "")
        root.castTarget = String(c.target || "")
        root.castOutput = String(c.output || "")
        root.encoder = String(s.encoder || "")
        root.remote = String(s.remote || "")
        root.sound = String(s.sound || "tv")
        root.sync = Number(s.sync || 0)
        root.tv = String(s.tv || "")
        root.screenOff = s.screenOff === true
        root.camera = String(s.camera || "off") === "on" ? "on" : "off"
        root.corner = String(s.corner || "br")
        root.hasCamera = s.hasCamera === true
      } catch (e) {}
    }
  }

  Process {
    id: discoverProc
    command: [root.helper, "discover"]
    stdout: StdioCollector { id: discoverOut; waitForEnd: true }
    onExited: function(exitCode) {
      root.discovering = false
      try { root.sinks = JSON.parse(String(discoverOut.text || "[]").trim()) } catch (e) {}
    }
  }

  function checkRatTube(network) {
    if (ratCheckProc.running) return
    root.ratChecking = network
    ratCheckProc.command = ["python3", root.ratTool, "versions"].concat(network ? ["--check"] : [])
    ratCheckProc.running = true
  }

  Process {
    id: ratCheckProc
    stdout: StdioCollector { id: ratCheckOut; waitForEnd: true }
    onExited: function(exitCode) {
      root.ratChecking = false
      try {
        var raw = String(ratCheckOut.text || "")
        if (raw.length > 65536) return
        var result = JSON.parse(raw)
        root.ratPackageVersion = /^\d{1,6}\.\d{1,6}\.\d{1,6}$/.test(String(result.packageVersion || "")) ? result.packageVersion : ""
        if (Array.isArray(result.devices) && result.devices.length > 0 && result.devices.length <= 2) {
          var checked = ({})
          for (var device of result.devices) {
            if (device.target !== "graceland" && device.target !== "kickmistie") continue
            var version = /^\d{1,6}\.\d{1,6}\.\d{1,6}$/.test(String(device.version || "")) ? device.version : ""
            var error = ["wrong_device", "not_installed", "invalid_version", "unreachable"].indexOf(device.error) >= 0 ? device.error : "unreachable"
            checked[device.target] = {version: version, error: error}
          }
          root.ratTvVersions = checked
          root.ratCheckedAt = /^\d{2}:\d{2}$/.test(String(result.checkedAt || "")) ? result.checkedAt : ""
        }
      } catch (e) { root.actionStatus = ratStrings.t("rat.checkFailed") }
    }
  }

  // Give hyprctl and the app a moment before re-reading state.
  Timer {
    id: statusDelay
    interval: 1200
    repeat: false
    onTriggered: root.refresh()
  }

  Timer {
    interval: (root.alive || root.opened) ? root.refreshIntervalSec * 1000 : 30000
    running: true
    repeat: true
    triggeredOnStart: true
    onTriggered: root.refresh()
  }

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    iconComponent: Component {
      Item {
        OmaRokuIcon {
          anchors.centerIn: parent
          iconSize: Style.space(13)
          color: root.barIconColor
          accent: root.brand
          live: root.casting
        }
      }
    }
    slotSize: Style.bar.statusSlot
    tooltipText: root.statusText
    onPressed: function(buttonCode) {
      if (buttonCode === Qt.RightButton) {
        if (root.alive || root.extended) root.activate("stop")
        else if (root.sinks.length > 0) root.castTo(root.sinks[0])
        else root.toggle()
      } else if (buttonCode === Qt.MiddleButton) {
        root.refresh()
      } else {
        root.toggle()
      }
    }
  }

  KeyboardPanel {
    id: panel
    anchorItem: button
    owner: root
    bar: root.bar
    open: root.opened
    Aurora { anchors.fill: parent; z: -1; running: root.opened }
    focusTarget: keyCatcher
    contentWidth: panel.fittedContentWidth(Style.space(420))
    contentHeight: panel.fittedContentHeight(column.implicitHeight)

    PanelKeyCatcher {
      id: keyCatcher
      anchors.fill: parent
      onMoveRequested: function(dx, dy) {
        if (!root.cursorActive) { root.cursorActive = true; return }
        root.moveCursor(dx, dy)
      }
      onActivateRequested: if (root.cursorActive) root.activateCursor()
      onCloseRequested: root.close()
      onTabRequested: function(direction) { root.switchPanel(direction) }
      onTextKey: function(t) {
        if (t === "m" || t === "M") root.castMode = "mirror"
        else if (t === "e" || t === "E") root.castMode = "extend"
        else if (t === "v" || t === "V") root.castMode = "session"
        else if (t === "s" || t === "S") root.activate("stop")
        else if (t === "r" || t === "R") root.refresh()
        else if (t === "+" || t === "=") root.activate("volup")
        else if (t === "-") root.activate("voldown")
        else if (t === "[") root.activate("syncearlier")
        else if (t === "]") root.activate("synclater")
        else if (t === "a" || t === "A") root.activate("sound")
        else if (t === "l" || t === "L") { if (root.alive) root.activate("screen") }
        else if (t === "c" || t === "C") root.activate("camera")
      }

      Flickable {
        id: flick
        anchors.fill: parent
        contentWidth: width
        contentHeight: column.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        interactive: contentHeight > height

      Column {
        id: column
        width: flick.width
        spacing: Style.space(12)

        PanelHero {
          width: parent.width
          title: "OmaRoku"
          meta: root.statusText
          detail: root.casting ? "LIVE" : (root.encoder !== "" ? (root.encoderLabels[root.encoder] || root.encoder) : "")
          foreground: root.foreground
          fontFamily: root.fontFamily
          iconOpacity: root.alive ? 1.0 : 0.5
          iconComponent: Component {
            OmaRokuIcon {
              iconSize: Style.font.display
              color: root.alive ? root.foreground : root.dim
              accent: root.brand
              glow: true
              live: root.casting
            }
          }
        }

        SignalFlow {
          width: parent.width
          foreground: root.foreground
          accent: root.brand
          fontFamily: root.fontFamily
          state_: root.casting ? "live" : (root.connecting ? "connecting" : "idle")
          visible: root.opened
        }

        Flow {
          width: parent.width
          spacing: Style.space(6)
          Repeater {
            model: root.chips
            Rectangle {
              required property var modelData
              height: chipText.implicitHeight + Style.space(6)
              width: chipText.implicitWidth + Style.space(14)
              radius: height / 2
              color: Qt.rgba(root.brand.r, root.brand.g, root.brand.b, modelData.hot ? 0.22 : 0.08)
              border.width: 1
              border.color: Qt.rgba(root.brand.r, root.brand.g, root.brand.b, modelData.hot ? 0.9 : 0.4)
              Text {
                textFormat: Text.PlainText
                id: chipText
                anchors.centerIn: parent
                text: modelData.text
                color: modelData.hot ? "#f2e6ff" : root.foreground
                font.family: root.fontFamily
                font.pixelSize: Style.font.caption
              }
            }
          }
        }

        Text {

          textFormat: Text.PlainText
          visible: root.actionStatus !== ""
          width: parent.width
          text: root.actionStatus
          color: root.dim
          font.family: root.fontFamily
          font.pixelSize: Style.font.bodySmall
          wrapMode: Text.WordWrap
        }

        PanelSeparator { foreground: root.foreground }

        Column {
          width: parent.width
          spacing: Style.space(10)

          Column {
            id: actionColumn
            width: parent.width
            spacing: Style.space(6)

            Repeater {
              id: actionRepeater
              model: root.visibleActions
              Column {
                required property var modelData
                required property int index
                width: actionColumn.width
                spacing: Style.space(6)

                PanelSectionHeader {
                  visible: index === 0 || root.visibleActions[index - 1].section !== modelData.section
                  topPadding: index === 0 ? 0 : Style.space(6)
                  text: modelData.section || ""
                  color: root.brand
                  foreground: root.foreground
                  fontFamily: root.fontFamily
                }

                ActionRow {
                  width: parent.width
                  action: modelData
                  rowIndex: index
                }
              }
            }
          }
        }
      }
      }
    }
  }

  component ActionRow: CursorSurface {
    id: actionRow
    property var action: null
    property int rowIndex: 0

    readonly property bool blocked: !root.installed && action && action.key === "cast"
    readonly property color tone: action && action.danger ? "#ff4d6d" : (action && action.warn ? "#ffb020" : "transparent")
    readonly property bool toned: action && (action.danger === true || action.warn === true)

    Rectangle {
      anchors.fill: parent
      visible: actionRow.toned
      radius: Style.space(8)
      color: Qt.rgba(actionRow.tone.r, actionRow.tone.g, actionRow.tone.b, actionRow.hasCursor ? 0.22 : 0.12)
      border.width: 1
      border.color: Qt.rgba(actionRow.tone.r, actionRow.tone.g, actionRow.tone.b, actionRow.hasCursor ? 1.0 : 0.7)
    }

    hasCursor: root.cursorActive && root.cursorIndex === rowIndex
    foreground: root.foreground
    fill: root.hoverFill
    currentFill: root.selectedFill
    opacity: blocked ? 0.45 : 1.0

    implicitHeight: rowInner.implicitHeight + Style.spacing.rowPaddingX

    MouseArea {
      anchors.fill: parent
      hoverEnabled: true
      cursorShape: actionRow.blocked ? Qt.ArrowCursor : Qt.PointingHandCursor
      onContainsMouseChanged: if (containsMouse) {
        root.cursorActive = true
        root.cursorIndex = actionRow.rowIndex
        root.buttonIndex = actionRow.action && actionRow.action.key === "" ? 0 : -1
      }
      onClicked: if (!actionRow.blocked && actionRow.action && actionRow.action.key !== "")
        root.activate(actionRow.action.key, actionRow.action)
    }

    RowLayout {
      id: rowInner
      anchors.left: parent.left
      anchors.right: parent.right
      anchors.verticalCenter: parent.verticalCenter
      anchors.leftMargin: Style.space(10)
      anchors.rightMargin: Style.space(10)
      spacing: Style.space(10)

      Text {

        textFormat: Text.PlainText
        text: actionRow.action ? String(actionRow.action.glyph || "") : ""
        color: actionRow.toned ? actionRow.tone : root.foreground
        font.family: root.fontFamily
        font.pixelSize: Style.font.icon
        Layout.alignment: Qt.AlignVCenter
      }

      ColumnLayout {
        Layout.fillWidth: true
        spacing: Style.space(1)

        Text {

          textFormat: Text.PlainText
          Layout.fillWidth: true
          text: actionRow.action ? String(actionRow.action.title || "") : ""
          color: actionRow.toned ? actionRow.tone : root.foreground
          font.bold: actionRow.toned
          font.family: root.fontFamily
          font.pixelSize: Style.font.body
          elide: Text.ElideRight
        }

        Text {

          textFormat: Text.PlainText
          Layout.fillWidth: true
          visible: text !== ""
          text: actionRow.blocked ? "Install wf-recorder first" : (actionRow.action ? String(actionRow.action.subtitle || "") : "")
          color: root.dim
          font.family: root.fontFamily
          font.pixelSize: Style.font.caption
          elide: Text.ElideRight
        }
      }

      Repeater {
        model: actionRow.action && actionRow.action.buttons ? actionRow.action.buttons : []
        Rectangle {
          id: inlineButton
          required property var modelData
          required property int index
          readonly property bool current: actionRow.hasCursor && root.buttonIndex === index
          readonly property bool on: inlineButton.modelData.on === true   // a selected choice, e.g. the mode
          Layout.alignment: Qt.AlignVCenter
          implicitWidth: Style.space(30)
          implicitHeight: Style.space(30)
          radius: Style.space(6)
          color: current || on || buttonMouse.containsMouse ? root.selectedFill : "transparent"
          border.width: 1
          border.color: current || on ? Commons.Color.accent : Qt.darker(root.foreground, 2.2)

          Text {

            textFormat: Text.PlainText
            anchors.centerIn: parent
            text: String(inlineButton.modelData.glyph || "")
            color: inlineButton.current || inlineButton.on ? Commons.Color.accent : root.foreground
            font.family: root.fontFamily
            font.pixelSize: Style.font.icon
          }

          MouseArea {
            id: buttonMouse
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onContainsMouseChanged: if (containsMouse) {
              root.cursorActive = true
              root.cursorIndex = actionRow.rowIndex
              root.buttonIndex = inlineButton.index
            }
            onClicked: root.activate(inlineButton.modelData.key, actionRow.action)
          }
        }
      }
    }
  }
}
