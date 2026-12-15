import QtQuick
import Theme

// 一覧の区切り見出し（例：今日／昨日／今週／2026年9月）。下の行に近く、上の塊からは離す。
Item {
    id: root
    property string text: ""
    property string count: ""
    implicitHeight: 32
    implicitWidth: 240
    MixedText {
        id: label
        x: 12
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 6
        text: root.text
        role: "caption"
        medium: true
        muted: true
    }
    UiText {
        visible: root.count.length > 0
        anchors.right: parent.right
        anchors.rightMargin: 12
        anchors.baseline: label.baseline
        text: root.count
        role: "caption"
        numeric: true
        muted: true
    }
}
