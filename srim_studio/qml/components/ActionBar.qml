import QtQuick
import Theme

// 準備の段の画面の下端に固定する操作の帯。主ボタンはいつも右端の同じ場所にあり、中身を回しても隠れない。
// design/reel：左端に「次に決めること」の一文（note を太く、noteDetail を薄く）。この画面は報告ではなく、次を決める場所。
// 中にボタンを並べる（右寄せ）。leading に置いたものは一文の右（状態の一言など）。
Rectangle {
    id: root
    objectName: "actionBar"
    default property alias buttons: row.data
    property alias leading: lead.data
    property string note: ""
    property string noteDetail: ""
    property bool busy: false          // 計算中（印を BusyMark にする）
    implicitHeight: 64
    height: implicitHeight
    color: "transparent"
    Rectangle { x: Theme.space6; width: parent.width - 2 * Theme.space6; height: Theme.lineWidth; color: Theme.line }
    Row {
        id: noteRow
        x: Theme.space6
        anchors.verticalCenter: parent.verticalCenter
        spacing: Theme.space3
        visible: root.note !== ""
        BusyMark {             // 見積もり・実行のあいだは、いま決めることの印の代わりに計算中の印
            objectName: "actionBar.busy"
            active: root.busy
            visible: active
            anchors.verticalCenter: parent.verticalCenter
        }
        Rectangle {            // いま決めることの印（ライム）
            visible: !root.busy
            width: 10; height: 10; radius: 5
            anchors.verticalCenter: parent.verticalCenter
            color: Theme.signal
            border.width: Theme.dark ? 0 : 1
            border.color: Theme.alpha(Theme.text, 0.25)
        }
        Column {
            anchors.verticalCenter: parent.verticalCenter
            spacing: 1
            MixedText {
                objectName: "actionBar.note"
                text: root.note
                medium: true
                maxWidth: Math.max(80, root.width - row.width - 2 * Theme.space6 - Theme.space7)
            }
            MixedText {
                visible: root.noteDetail !== ""
                text: root.noteDetail
                role: "caption"; muted: true
                maxWidth: Math.max(80, root.width - row.width - 2 * Theme.space6 - Theme.space7)
            }
        }
        Row {
            id: lead
            anchors.verticalCenter: parent.verticalCenter
            spacing: Theme.space2
        }
    }
    Row {
        id: row
        anchors.right: parent.right
        anchors.rightMargin: Theme.space6
        anchors.verticalCenter: parent.verticalCenter
        spacing: Theme.space2
    }
}
