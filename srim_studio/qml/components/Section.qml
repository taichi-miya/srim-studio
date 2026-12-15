import QtQuick
import Theme

// インスペクターの折りたためる節。「基本」は開いた状態、「詳細」は閉じた状態で始める。
Column {
    id: root
    property string title: ""
    property string note: ""                // 見出しの右（例「5 件」）
    property bool expanded: true            // 押すと自分で更新する。初期値は固定の値で渡し、変化は onToggled で受ける
    property bool divider: true
    property Component trailing: null       // 見出しの右端に置く操作（例「＋ 範囲を足す」、切り替え）
    default property alias content: body.data
    signal toggled(bool expanded)
    function _toggle() { expanded = !expanded; toggled(expanded) }
    // 開閉のアニメーションが終わったときの高さ（いまの高さは動いている途中の値）。外の Flickable が先に送り先を決める用
    readonly property real fullHeight: (divider ? Theme.lineWidth : 0) + header.height + (expanded ? body.implicitHeight : 0)
    width: parent ? parent.width : 368

    Rectangle {
        visible: root.divider
        width: parent.width
        height: Theme.lineWidth
        color: Theme.line
    }
    Item {
        id: header
        width: parent.width
        height: 44
        activeFocusOnTab: true
        Keys.onSpacePressed: root._toggle()
        Keys.onReturnPressed: root._toggle()
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onPressed: header.forceActiveFocus()
            onClicked: root._toggle()
        }
        FocusRing { visible: header.activeFocus; targetRadius: Theme.radiusS; anchors.margins: 0 }
        Icon {
            id: chev
            x: 12
            anchors.verticalCenter: parent.verticalCenter
            name: root.expanded ? "chevronDown" : "chevronRight"
            color: Theme.textMuted
        }
        MixedText {
            id: head
            anchors.left: chev.right
            anchors.leftMargin: 6
            anchors.verticalCenter: parent.verticalCenter
            text: root.title
            underscores: true
            role: "bodyStrong"
        }
        MixedText {
            visible: root.note.length > 0
            anchors.left: head.right
            anchors.leftMargin: 8
            anchors.baseline: head.baseline
            text: root.note
            underscores: true
            role: "caption"
            muted: true
        }
        Loader {   // 見出しの右端の操作は、見出しを押す領域より前に出す
            z: 1
            anchors.right: parent.right
            anchors.rightMargin: Theme.space4
            anchors.verticalCenter: parent.verticalCenter
            sourceComponent: root.trailing
        }
    }
    Item {   // 開閉は高さを動かす（durMid・Theme.easing）
        id: clipper
        width: parent.width
        height: root.expanded ? body.implicitHeight : 0
        visible: height > 0
        clip: true
        Behavior on height { NumberAnimation { duration: Theme.durMid; easing.type: Theme.easing } }
        Column {
            id: body
            width: parent.width
            leftPadding: Theme.space4
            rightPadding: Theme.space4
            bottomPadding: Theme.space4
            spacing: 0
        }
    }
}
