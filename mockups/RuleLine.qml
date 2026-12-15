import QtQuick
import Theme
import components

// きまりの値を 1 行で：「損傷層の 1/ [10] まで　仮の既定値」。数値は押して直せる欄、根拠が入るまでは「仮の既定値」。
Row {
    id: root
    property string pre: ""
    property string value: ""
    property string post: ""
    property bool provisional: true
    spacing: 4
    height: 22
    MixedText { anchors.verticalCenter: parent.verticalCenter; text: root.pre; role: "caption"; muted: true; visible: root.pre.length > 0 }
    Rectangle {
        anchors.verticalCenter: parent.verticalCenter
        width: Math.max(28, v.implicitWidth + 12)
        height: 22
        radius: Theme.radiusXS
        color: Theme.dark ? Theme.surfaceRaised : Theme.surface
        border.width: 1
        border.color: Theme.line
        UiText { id: v; anchors.centerIn: parent; text: root.value; role: "caption"; numeric: true; medium: true }
    }
    MixedText { anchors.verticalCenter: parent.verticalCenter; text: root.post; role: "caption"; muted: true; visible: root.post.length > 0 }
    Item { width: 4; height: 1 }
    Tag { anchors.verticalCenter: parent.verticalCenter; visible: root.provisional; text: "仮の既定値" }
}
