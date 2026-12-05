import QtQuick
import qs.Commons
import qs.Commons as Commons
// Laptop to TV link drawn as a dot-matrix particle flow: a row of tiny
// uniform dots whose brightness carries packets moving toward the TV.
// Idle it is a dim static line, connecting it crawls, live it streams.
Item {
  id: root

  property color foreground: Commons.Color.foreground
  property color accent: "#a24dff"
  property string fontFamily: Style.font.family
  property string state_: "idle"      // idle | connecting | live
  property int dots: 34
  property real dotSize: Math.max(2, Style.space(3))

  implicitHeight: Math.max(Style.font.icon, Style.space(22))

  property real phase: 0
  NumberAnimation on phase {
    running: root.state_ !== "idle" && root.visible
    from: 0; to: 1
    duration: root.state_ === "live" ? 900 : 2600
    loops: Animation.Infinite
  }

  // Three packets spaced along the line; each dot is lit by the nearest one,
  // with a short tail behind it.
  function level(i) {
    if (state_ === "idle") return 0.14
    var x = i / (dots - 1)
    var best = 0
    for (var k = 0; k < 3; k++) {
      var head = (phase + k / 3) % 1
      var d = head - x
      if (d < 0) d += 1
      var v = d < 0.02 ? 1 : Math.max(0, 1 - d / 0.22)
      best = Math.max(best, v)
    }
    return 0.10 + 0.90 * best
  }

  Text {
    id: laptop
    textFormat: Text.PlainText
    anchors.left: parent.left
    anchors.verticalCenter: parent.verticalCenter
    text: "󰌢"
    color: root.state_ === "live" ? root.foreground : Qt.darker(root.foreground, 1.5)
    font.family: root.fontFamily
    font.pixelSize: Style.font.icon
  }

  Row {
    id: line
    anchors.left: laptop.right
    anchors.right: tv.left
    anchors.leftMargin: Style.space(8)
    anchors.rightMargin: Style.space(8)
    anchors.verticalCenter: parent.verticalCenter
    spacing: (width - root.dots * root.dotSize) / Math.max(1, root.dots - 1)

    Repeater {
      model: root.dots
      Rectangle {
        required property int index
        width: root.dotSize
        height: root.dotSize
        radius: root.dotSize / 2
        color: root.state_ === "idle" ? root.foreground : root.accent
        opacity: root.level(index)
      }
    }
  }

  OmaRokuIcon {
    id: tv
    anchors.right: parent.right
    anchors.verticalCenter: parent.verticalCenter
    iconSize: Style.font.icon
    color: root.state_ === "live" ? root.foreground : Qt.darker(root.foreground, 1.5)
    accent: root.accent
  }
}
