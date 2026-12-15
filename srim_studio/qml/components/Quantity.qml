import QtQuick
import Theme

// 値と単位。値は数字用の書体（等幅数字）、単位は値のすぐ横に弱い色で。
Item {
    id: root
    property string value: ""
    property string unit: ""
    property string role: "body"
    property bool strong: false
    property bool muted: false
    property color color: muted ? Theme.textMuted : Theme.text
    property int gap: unit.length > 0 && /^[A-Za-zµ°%\/]/.test(unit) ? 3 : 2

    implicitWidth: v.implicitWidth + (unit.length ? gap + u.implicitWidth : 0)
    implicitHeight: v.implicitHeight
    baselineOffset: v.baselineOffset

    UiText {
        id: v
        text: root.value
        role: root.role === "bodyStrong" ? "body" : root.role
        numeric: true
        color: root.color
        font.weight: root.strong || root.role === "bodyStrong" ? Theme.weightMedium : Theme.weightRegular
    }
    UiText {
        id: u
        visible: root.unit.length > 0
        x: v.implicitWidth + root.gap
        anchors.baseline: v.baseline
        text: root.unit
        role: root.role === "display" ? "body" : (root.role === "heading" ? "body" : (root.role === "title" ? "body" : "caption"))
        muted: true
    }
}
