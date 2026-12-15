import QtQuick
import Theme

// 控えめな進み具合の帯（高さ 4）。
// indeterminate：進みがまだ分からない（見積もり中・実行の始めの数十秒）。青（signal）の短い帯が左から右へ流れ続ける（1.4 秒）。
// moving：進みは分かる。数が動かない間も止まって見えないよう、塗りの上を青い光が流れる（1.8 秒）。
// どちらも見えている間だけ動く（Theme の Motion の時計）。動きを減らす設定では流さず、青い帯の濃さがゆっくり脈打つ。
Item {
    id: root
    property real value: 0.0
    property bool indeterminate: false
    property bool moving: false
    readonly property bool animating: use.running        // いま動いている（テストが見る）
    implicitWidth: 80
    implicitHeight: 4
    readonly property real fillW: Math.round(width * Math.max(0, Math.min(1, value)))

    MotionUse { id: use; running: (root.indeterminate || root.moving) && root.visible && root.width > 0 }

    Rectangle {
        anchors.fill: parent
        radius: 2
        color: Theme.track
    }
    Rectangle {
        objectName: "progressFill"
        visible: !root.indeterminate
        width: root.fillW
        height: parent.height
        radius: 2
        color: Theme.accent
    }
    Item {       // 流れる帯（進みが分からない）
        anchors.fill: parent
        clip: true
        visible: root.indeterminate
        Rectangle {
            objectName: "progressSweep"
            readonly property real p: (use.t / 1.4) % 1
            width: Theme.reduceMotion ? root.width : Math.max(16, Math.round(root.width * 0.32))
            height: parent.height
            radius: 2
            x: Theme.reduceMotion ? 0 : -width + p * (root.width + width)
            color: Theme.signal
            opacity: Theme.reduceMotion ? 0.25 + 0.5 * use.pulse(1.6) : 1
        }
    }
    Item {       // 塗りの上を流れる光（進みは分かる）
        width: root.fillW
        height: parent.height
        clip: true
        visible: root.moving && !root.indeterminate && root.fillW > 4
        Rectangle {
            objectName: "progressSheen"
            readonly property real p: (use.t / 1.8) % 1
            width: Theme.reduceMotion ? parent.width : 28
            height: parent.height
            x: Theme.reduceMotion ? 0 : -width + p * (parent.width + width)
            opacity: Theme.reduceMotion ? 0.15 + 0.35 * use.pulse(1.6) : 1
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.0; color: Theme.alpha(Theme.signal, 0) }
                GradientStop { position: 0.5; color: Theme.alpha(Theme.signal, Theme.reduceMotion ? 1 : 0.85) }
                GradientStop { position: 1.0; color: Theme.alpha(Theme.signal, 0) }
            }
        }
    }
}
