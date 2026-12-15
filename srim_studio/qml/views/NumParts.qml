import QtQuick
import Theme
import components

// 仮数 m・指数 e の組（Backend の {m, e}）を、指数があれば「3.10 × 10⁻³」、なければふつうの数で出す。
Item {
    id: root
    property string m: ""
    property string e: ""
    property string unit: ""
    property string role: "body"
    property bool strong: false
    property bool muted: false
    property color color: muted ? Theme.textMuted : Theme.text
    readonly property string mantissa: m
    readonly property string exponent: e
    implicitWidth: ld.item ? ld.item.implicitWidth : 0
    implicitHeight: ld.item ? ld.item.implicitHeight : 0
    baselineOffset: ld.item ? ld.item.baselineOffset : 0

    Loader {
        id: ld
        sourceComponent: root.e !== "" ? sci : plain
    }
    Component { id: plain; Quantity { value: root.m; unit: root.unit; role: root.role; strong: root.strong; color: root.color } }
    Component { id: sci; SciNumber { mantissa: root.m; exponent: root.e; unit: root.unit; role: root.role === "caption" ? "caption" : "body"; color: root.color } }
}
