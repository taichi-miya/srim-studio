import QtQuick
import Theme

// オン／オフ。オンは強調色、オフは線だけ。押す・Space で toggled(!checked) を出す（状態は使う側が更新する）。
// enabled: false は薄く表示（なぜ使えないかは使う側が横に書く）。
Item {
    id: root
    property bool checked: true
    signal toggled(bool checked)
    implicitWidth: 32
    implicitHeight: 18
    opacity: enabled ? 1 : 0.4
    activeFocusOnTab: true
    Keys.onSpacePressed: root.toggled(!root.checked)
    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: root.checked ? Theme.accent : Theme.track
    }
    Rectangle {
        width: 14
        height: 14
        radius: 7
        y: 2
        x: root.checked ? root.width - width - 2 : 2
        Behavior on x { NumberAnimation { duration: Theme.durMid; easing.type: Theme.easing } }
        color: root.checked ? Theme.accentText : (Theme.dark ? Theme.text : Theme.surface)
    }
    FocusRing { visible: root.activeFocus; targetRadius: root.height / 2 }
    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        onPressed: root.forceActiveFocus()
        onClicked: root.toggled(!root.checked)
    }
}
