import QtQuick
import Theme

// 下端のステータスバー。左に SRIM の検出状態、右に「コア」「実行中」「終了予定」（どの画面でも同じ位置）。
Rectangle {
    id: root
    property string srimText: i18n.t1("shell.status.srim_detected")
    property bool srimOk: true
    default property alias items: rightRow.data
    property alias lead: leadRow.data        // SRIM の状態の右（いま何をしているかの一言など）
    readonly property real srimWidth: srimRow.width + 16
    readonly property real leadRoom: Math.max(0, rightRow.x - leadRow.x - 24)
    height: Theme.statusBarHeight
    color: Theme.bg

    Rectangle { width: parent.width; height: 1; color: Theme.line }
    Row {
        id: srimRow
        x: 16
        anchors.verticalCenter: parent.verticalCenter
        spacing: 6
        Rectangle {
            width: 6; height: 6; radius: 3
            anchors.verticalCenter: parent.verticalCenter
            color: root.srimOk ? Theme.success : Theme.danger
        }
        UiText { text: root.srimText; role: "caption"; muted: true; anchors.verticalCenter: parent.verticalCenter }
    }
    Row {
        id: leadRow
        x: srimRow.x + srimRow.width + 20
        anchors.verticalCenter: parent.verticalCenter
        spacing: 6
    }
    Row {
        id: rightRow
        anchors.right: parent.right
        anchors.rightMargin: 16
        anchors.verticalCenter: parent.verticalCenter
        spacing: 24
    }
}
