import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
// Dot-field backdrop in the look of the mickdonahue.io background: a fine,
// still grid of soft monochrome dots. Only the pointer moves it: nearby dots
// brighten and move aside while it moves, and settle back about 0.7 s after it
// stops or leaves. Nothing redraws while the pointer is still.
// (Kept under the name Aurora so the panels that use it need no change.)
// It only exists while `running` is true (bind it to the panel's open state).
ShaderEffect {
  id: field
  property bool running: true
  property real intensity: 1.3
  property real time: 0
  property real dpr: Screen.devicePixelRatio > 0 ? Screen.devicePixelRatio : 1
  property size size: Qt.size(width, height)
  property point mouse: Qt.point(-9999, -9999)
  property real mouseK: 0
  // A still, straight grid: no background waves or breathing. Set these to 1
  // for the site's rolling waves (time then has to advance).
  property real sway: 0
  property real waves: 0
  // Bloom: once the pointer rests over the panel, nearby dots light up in colour.
  property real heat: 0
  Behavior on heat { NumberAnimation { duration: field.heat < 0.5 ? 900 : 300; easing.type: Easing.OutCubic } }
    // While the Dot Matrice theme is active its wallpaper shares the chosen
  // dot colour here, so panels match the desktop; otherwise near-white.
  readonly property color defaultTint: Qt.hsla(0, 0, Math.max(0.85, Commons.Color.foreground.hslLightness), 1)
  readonly property string sharedTint: String(sharedColor.text()).trim()
  property color tint: /^#[0-9a-fA-F]{6}$/.test(sharedTint) ? sharedTint : defaultTint
  FileView {
    id: sharedColor
    path: Quickshell.env("XDG_RUNTIME_DIR") ? Quickshell.env("XDG_RUNTIME_DIR") + "/dot-matrice-color" : ""
    watchChanges: true
    printErrors: false
    onFileChanged: reload()
  }

  visible: running
  fragmentShader: Qt.resolvedUrl("shaders/aurora.frag.qsb")

  // Watch the pointer over the whole panel, not just this backdrop: the
  // handler sits on the panel content, so rows and buttons on top don't hide it.
  HoverHandler {
    id: hover
    parent: field.parent
    enabled: field.running
    onPointChanged: {
      if (!hovered) return
      var p = field.mapFromItem(field.parent, point.position.x, point.position.y)
      field.mouse = Qt.point(p.x, p.y)
      field.mouseK = 1
      field.heat = 0
      idle.restart()
    }
    onHoveredChanged: if (!hovered) { field.mouseK = 0; field.heat = 0 }
  }
  Timer { id: idle; interval: 700; onTriggered: { field.mouseK = 0; if (hover.hovered) field.heat = 1 } }
  Behavior on mouseK { NumberAnimation { duration: field.mouseK > 0.5 ? 450 : 160; easing.type: Easing.OutCubic } }
}
