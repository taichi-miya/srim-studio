import QtQuick
import Theme

// 「やること」の 1 段（3 計算・4 シーケンス。docs/design/ia_v2.md §12.5 R41）。左に番号の丸と次の段へつながる縦の線、
// 右に題・短い状態・1 行の目的、その下に中身。囲み（カード）は作らない（design_system.md §10 の「囲みを増やさない」）。
// phase：now（いまやること。青い丸に白い数字・題を濃く）／done（済み。チェック）／todo（これから。白抜き・中身を薄く）／
// busy（計算中。丸の中で印が回る）／warn（確かめてほしい。危険色の縁）／wait（ほかの段で決まる。点線の縁）。
// flash()：段が「いま」になったとき・ほかから案内されたときに、淡い青の面を一度だけ出して消す（視線を運ぶ。繰り返さない）。
Item {
    id: root
    property int number: 1
    property string title: ""
    property string purpose: ""
    property string phase: "todo"
    property string statusText: ""
    property bool last: false
    default property alias content: bodyCol.data
    readonly property int textX: 44
    readonly property alias body: bodyCol
    readonly property bool flashing: glowAnim.running || glowStill.running     // テストが見る
    width: parent ? parent.width : 480
    implicitHeight: head.height + (bodyCol.children.length > 0 ? Theme.space3 + bodyCol.height : 0) + (last ? 0 : Theme.space6)
    height: implicitHeight

    function flash() {
        if (Theme.reduceMotion) { glow.opacity = 1; glowStill.restart(); return }
        glowAnim.restart();
    }

    // 一度だけの強調（220 ms で出て、少し置いて 600 ms で消える）。動きを減らす設定では、出して 1.2 秒後に消すだけ
    Rectangle {
        id: glow
        objectName: "taskStep.glow"
        x: -Theme.space3; y: -Theme.space2
        width: parent.width + 2 * Theme.space3
        height: parent.height - (root.last ? 0 : Theme.space6) + 2 * Theme.space2
        radius: Theme.radiusM
        color: Theme.selection
        opacity: 0
    }
    SequentialAnimation {
        id: glowAnim
        NumberAnimation { target: glow; property: "opacity"; to: 1; duration: Theme.durMid; easing.type: Theme.easing }
        PauseAnimation { duration: 700 }
        NumberAnimation { target: glow; property: "opacity"; to: 0; duration: 600; easing.type: Theme.easing }
    }
    Timer { id: glowStill; interval: 1200; onTriggered: glow.opacity = 0 }

    // 次の段へつながる縦の線（済みの段の下は濃く）
    Rectangle {
        visible: !root.last
        x: 13; y: 34
        width: 2; height: Math.max(0, root.height - 38)
        radius: 1
        color: root.phase === "done" ? Theme.alpha(Theme.text, 0.32) : Theme.line
    }

    // 番号の丸
    Item {
        id: badge
        objectName: "taskStep.badge"
        width: 28; height: 28
        Rectangle {
            anchors.fill: parent
            radius: width / 2
            color: root.phase === "now" ? Theme.signal : root.phase === "done" ? Theme.alpha(Theme.text, 0.08) : "transparent"
            border.width: root.phase === "now" || root.phase === "done" ? 0 : (root.phase === "warn" ? 2 : Theme.lineWidth)
            border.color: root.phase === "warn" ? Theme.danger : root.phase === "busy" ? Theme.signalLine : Theme.alpha(Theme.text, 0.35)
        }
        Rectangle {        // ほかの段で決まる：点線の代わりに内側の細い輪
            visible: root.phase === "wait"
            anchors.centerIn: parent
            width: 20; height: 20; radius: 10
            color: "transparent"
            border.width: Theme.lineWidth
            border.color: Theme.alpha(Theme.text, 0.2)
        }
        UiText {
            visible: root.phase !== "done" && root.phase !== "busy"
            anchors.centerIn: parent
            text: String(root.number)
            numeric: true
            medium: root.phase === "now"
            color: root.phase === "now" ? Theme.signalText : root.phase === "warn" ? Theme.danger : Theme.textMuted
        }
        Icon {
            visible: root.phase === "done"
            anchors.centerIn: parent
            name: "check"
            color: Theme.text
        }
        BusyMark {
            objectName: "taskStep.busy"
            anchors.centerIn: parent
            size: 18
            active: root.phase === "busy"
            visible: active
        }
    }

    Column {
        id: head
        x: root.textX
        width: root.width - root.textX
        spacing: 2
        Row {
            spacing: Theme.space3
            height: Math.max(28, titleText.implicitHeight)
            MixedText {
                id: titleText
                anchors.verticalCenter: parent.verticalCenter
                text: root.title
                role: "title"
                color: root.phase === "todo" || root.phase === "wait" ? Theme.textMuted : Theme.text
            }
            MixedText {
                objectName: "taskStep.status"
                visible: root.statusText !== ""
                anchors.verticalCenter: parent.verticalCenter
                text: root.statusText
                role: "caption"
                medium: root.phase === "now" || root.phase === "warn"
                color: root.phase === "now" || root.phase === "busy" ? Theme.signalLine
                     : root.phase === "warn" ? Theme.danger : Theme.textMuted
                maxWidth: Math.max(60, head.width - titleText.width - Theme.space3)
            }
        }
        UiText {
            visible: root.purpose !== ""
            width: parent.width
            wrapMode: Text.Wrap
            text: root.purpose
            role: "caption"
            muted: true
        }
    }

    Column {
        id: bodyCol
        x: root.textX
        y: head.height + Theme.space3
        width: root.width - root.textX
        spacing: Theme.space3
        opacity: root.phase === "todo" ? 0.62 : 1
    }
}
