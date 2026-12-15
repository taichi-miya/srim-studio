import QtQuick
import Theme

// 浮いている面（コマンドパレットなど）の柔らかい影。シェーダーを使わず、薄い角丸の重ねで作る。
// 置き方：浮かせる面と同じ大きさ・位置に、面より先に置く。
Item {
    id: root
    property real radius: Theme.radiusM
    property int depth: 16
    property real strength: Theme.dark ? 0.5 : 0.10
    property int offsetY: 6
    Repeater {
        model: root.depth
        Rectangle {
            required property int index
            readonly property int grow: index + 1
            x: -grow
            y: -grow + root.offsetY
            width: root.width + grow * 2
            height: root.height + grow * 2
            radius: root.radius + grow
            color: "transparent"
            border.width: 1
            border.color: Theme.alpha(Theme.shadow, root.strength * Math.pow(1 - index / root.depth, 2) / 3)
        }
    }
}
