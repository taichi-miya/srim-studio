import QtQuick
import Theme

// 切り替え（例：材料／ビーム／計算／結果、K-P quick／Full cascade）。選んでいるものは一段持ち上がる。
Rectangle {
    id: root
    property var model: []
    property int currentIndex: 0
    property bool small: false
    signal activated(int index)
    activeFocusOnTab: true
    function _go(i) { if (i >= 0 && i < model.length && i !== currentIndex) activated(i) }
    Keys.onLeftPressed: _go(currentIndex - 1)
    Keys.onRightPressed: _go(currentIndex + 1)
    implicitHeight: small ? 28 : Theme.controlHeight
    implicitWidth: 240
    radius: height / 2                 // 丸い溝（design/reel）
    color: Theme.segmentTrack
    FocusRing { visible: root.activeFocus; targetRadius: root.radius }

    Row {
        anchors.fill: parent
        anchors.margins: 2
        Repeater {
            model: root.model
            Item {
                required property int index
                required property string modelData
                width: (root.width - 4) / root.model.length
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onPressed: root.forceActiveFocus(); onClicked: root.activated(index) }
                height: parent.height
                Rectangle {
                    anchors.fill: parent
                    radius: Theme.nested(root.radius, 2)   // 入れ子の角丸（溝の角丸−すき間 2）
                    visible: index === root.currentIndex
                    color: Theme.dark ? Theme.surfaceRaised : Theme.surface
                    border.width: Theme.lineWidth
                    border.color: Theme.dark ? Theme.line : Theme.alpha(Theme.text, 0.08)
                    Shadow { anchors.fill: parent; z: -1; radius: parent.radius; depth: 4; offsetY: 1; strength: Theme.dark ? 0.4 : 0.12 }
                }
                UiText {
                    anchors.centerIn: parent
                    text: modelData
                    role: root.small ? "caption" : "body"
                    medium: index === root.currentIndex
                    muted: index !== root.currentIndex
                }
            }
        }
    }
}
