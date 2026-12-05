import QtQuick
import QtQuick.Shapes
import qs.Commons
import qs.Commons as Commons
// The OmaRoku mark: a TV with a streaming stick plugged into its side and
// cast waves rising from the corner of the screen.
//
// Drawn with shapes so it stays crisp from the bar (about 14 px) up to the
// panel hero. The stick and waves keep the brand purple whatever the theme,
// which is what makes the icon easy to spot; the TV body takes `color`.
// With `glow` the purple parts get a neon halo and a bright core (three
// stacked strokes), and with `live` the waves pulse outward.
Item {
  id: root

  property real iconSize: Style.font.icon
  property color color: Commons.Color.foreground
  property color accent: "#a24dff"
  property bool live: false
  property bool glow: false

  width: Math.round(iconSize * 1.25)
  height: iconSize
  implicitWidth: width
  implicitHeight: height

  readonly property real stroke: Math.max(1.3, iconSize / 9)
  // Screen box, leaving room on the right for the stick.
  readonly property real sx: stroke / 2
  readonly property real sy: stroke / 2
  readonly property real sw: width * 0.80 - stroke
  readonly property real sh: height * 0.74
  readonly property real sr: Math.max(1, height * 0.10)
  // Cast waves grow from the lower-left inside corner of the screen.
  readonly property real wx: sx + stroke * 1.6 + height * 0.05
  readonly property real wy: sy + sh - stroke * 1.6 - height * 0.03
  readonly property real r1: height * 0.20
  readonly property real r2: height * 0.38

  // Pulse phase for the waves; only runs while casting.
  property real phase: 0
  NumberAnimation on phase {
    running: root.live && root.visible
    from: 0; to: 1; duration: 1400; loops: Animation.Infinite
  }
  function waveOpacity(i) {
    if (!root.live) return 0.95
    var d = (root.phase * 3 - i + 3) % 3
    return 0.35 + 0.65 * Math.max(0, 1 - d)
  }

  Shape {
    anchors.fill: parent
    antialiasing: true
    layer.enabled: true
    layer.samples: 4

    // TV body
    ShapePath {
      strokeColor: root.color
      strokeWidth: root.stroke
      fillColor: "transparent"
      joinStyle: ShapePath.RoundJoin
      startX: root.sx + root.sr; startY: root.sy
      PathLine { x: root.sx + root.sw - root.sr; y: root.sy }
      PathArc { x: root.sx + root.sw; y: root.sy + root.sr; radiusX: root.sr; radiusY: root.sr }
      PathLine { x: root.sx + root.sw; y: root.sy + root.sh - root.sr }
      PathArc { x: root.sx + root.sw - root.sr; y: root.sy + root.sh; radiusX: root.sr; radiusY: root.sr }
      PathLine { x: root.sx + root.sr; y: root.sy + root.sh }
      PathArc { x: root.sx; y: root.sy + root.sh - root.sr; radiusX: root.sr; radiusY: root.sr }
      PathLine { x: root.sx; y: root.sy + root.sr }
      PathArc { x: root.sx + root.sr; y: root.sy; radiusX: root.sr; radiusY: root.sr }
    }

    // Stand
    ShapePath {
      strokeColor: root.color
      strokeWidth: root.stroke
      fillColor: "transparent"
      capStyle: ShapePath.RoundCap
      startX: root.sx + root.sw * 0.28; startY: root.height - root.stroke / 2
      PathLine { x: root.sx + root.sw * 0.72; y: root.height - root.stroke / 2 }
      PathMove { x: root.sx + root.sw * 0.5; y: root.sy + root.sh }
      PathLine { x: root.sx + root.sw * 0.5; y: root.height - root.stroke / 2 }
    }
  }

  // Neon layers for the purple parts: halo, hue, core.
  Repeater {
    model: root.glow ? [
      { w: 3.4, a: 0.16, core: false },
      { w: 1.0, a: 1.0, core: false },
      { w: 0.38, a: 0.9, core: true }
    ] : [{ w: 1.0, a: 1.0, core: false }]

    Shape {
      id: purple
      required property var modelData
      anchors.fill: parent
      antialiasing: true
      // No offscreen layer: it would clip the halo to the icon's box.
      preferredRendererType: Shape.CurveRenderer
      readonly property real sw: root.stroke * modelData.w
      readonly property color ink: modelData.core
        ? Qt.rgba(0.95, 0.90, 1.0, modelData.a)
        : Qt.rgba(root.accent.r, root.accent.g, root.accent.b, modelData.a)

      // Streaming stick: short cable from the screen edge, then the stick.
      ShapePath {
        strokeColor: purple.ink
        strokeWidth: purple.sw
        fillColor: "transparent"
        capStyle: ShapePath.RoundCap
        startX: root.sx + root.sw; startY: root.sy + root.sh * 0.34
        PathLine { x: root.width * 0.87; y: root.sy + root.sh * 0.34 }
      }
      ShapePath {
        strokeColor: purple.ink
        strokeWidth: purple.sw
        fillColor: root.glow ? "transparent" : purple.ink
        joinStyle: ShapePath.RoundJoin
        startX: root.width * 0.87; startY: root.sy + root.sh * 0.14
        PathLine { x: root.width - purple.sw / 2; y: root.sy + root.sh * 0.14 }
        PathLine { x: root.width - purple.sw / 2; y: root.sy + root.sh * 0.66 }
        PathLine { x: root.width * 0.87; y: root.sy + root.sh * 0.66 }
        PathLine { x: root.width * 0.87; y: root.sy + root.sh * 0.14 }
      }

      // Cast waves: a dot and two arcs.
      ShapePath {
        strokeColor: "transparent"
        fillColor: Qt.rgba(purple.ink.r, purple.ink.g, purple.ink.b, purple.ink.a * root.waveOpacity(0))
        startX: root.wx; startY: root.wy - root.stroke * 0.9
        PathArc { x: root.wx; y: root.wy + root.stroke * 0.9; radiusX: root.stroke * 0.9; radiusY: root.stroke * 0.9 }
        PathArc { x: root.wx; y: root.wy - root.stroke * 0.9; radiusX: root.stroke * 0.9; radiusY: root.stroke * 0.9 }
      }
      ShapePath {
        strokeColor: Qt.rgba(purple.ink.r, purple.ink.g, purple.ink.b, purple.ink.a * root.waveOpacity(1))
        strokeWidth: purple.sw
        fillColor: "transparent"
        capStyle: ShapePath.RoundCap
        startX: root.wx; startY: root.wy - root.r1
        PathArc { x: root.wx + root.r1; y: root.wy; radiusX: root.r1; radiusY: root.r1 }
      }
      ShapePath {
        strokeColor: Qt.rgba(purple.ink.r, purple.ink.g, purple.ink.b, purple.ink.a * root.waveOpacity(2))
        strokeWidth: purple.sw
        fillColor: "transparent"
        capStyle: ShapePath.RoundCap
        startX: root.wx; startY: root.wy - root.r2
        PathArc { x: root.wx + root.r2; y: root.wy; radiusX: root.r2; radiusY: root.r2 }
      }
    }
  }
}
