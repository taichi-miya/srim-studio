import QtQuick
import Theme
import components

// インスペクターの見出し：名前（18 px）と、パンくずか種類の一言。
Item {
    id: root
    property string title: ""
    property string subtitle: ""
    property string trailing: ""
    width: parent ? parent.width : 368
    height: 72
    MixedText { id: t; x: 16; y: 16; text: root.title; role: "title" }
    MixedText { visible: root.trailing.length > 0; anchors.left: t.right; anchors.leftMargin: 8; anchors.baseline: t.baseline; text: root.trailing; muted: true }
    MixedText { x: 16; y: 46; text: root.subtitle; role: "caption"; muted: true }
}
