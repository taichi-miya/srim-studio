import QtQuick
import Theme

// 画面上の指数は "2.75 × 10⁴" の形（設計書 §7.2.0-7）。指数は同じ書体のまま小さく上げる。mantissa が空なら "× 10⁸" の形。
Item {
    id: root
    property string mantissa: "1.00"
    property string exponent: "0"       // "−3" のように U+2212 を使う
    property string unit: ""
    property string role: "body"
    property color color: Theme.text

    readonly property int size: role === "caption" ? Theme.caption : Theme.body
    readonly property int supSize: Math.round(size * 0.72)

    FontMetrics { id: fm; font.family: Theme.fontNum; font.pixelSize: root.size }

    implicitWidth: m.implicitWidth + e.implicitWidth + 1 + (unit.length ? 4 + u.implicitWidth : 0)
    implicitHeight: m.implicitHeight
    baselineOffset: m.baselineOffset

    UiText { id: m; text: root.mantissa.length ? root.mantissa + " × 10" : "× 10"; role: root.role; numeric: true; color: root.color }
    UiText {
        id: e
        x: m.implicitWidth + 1
        y: m.baselineOffset - Math.round(root.size * 0.42) - baselineOffset
        text: root.exponent
        numeric: true
        color: root.color
        font.pixelSize: root.supSize
    }
    UiText {
        id: u
        visible: root.unit.length > 0
        x: e.x + e.implicitWidth + 4
        anchors.baseline: m.baseline
        text: root.unit
        role: "caption"
        muted: true
    }
}
