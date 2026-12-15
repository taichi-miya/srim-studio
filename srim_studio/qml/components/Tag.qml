import QtQuick
import Theme

// 小さなしるし（例「化合物（酸化物）」「適用中」）。丸い錠剤形にはしない。
Rectangle {
    id: root
    property string text: ""
    property bool accent: false
    property bool formulas: true          // false なら名前の数字を下付きにしない（「F82H」）
    implicitWidth: label.implicitWidth + 12
    implicitHeight: 22
    radius: Theme.radiusXS
    color: accent ? Theme.selection : "transparent"
    border.width: accent ? 0 : Theme.lineWidth
    border.color: Theme.line
    MixedText {
        id: label
        anchors.centerIn: parent
        text: root.text
        formulas: root.formulas
        role: "caption"
        color: root.accent ? Theme.accent : Theme.textMuted
        medium: root.accent
    }
}
