import QtQuick
import Theme

// インスペクターの「ラベル：値」の 1 行。ラベルは左に弱い色、値は右側（子に置く）。
// 1 行の値は textY に置くとラベルと揃う。入力欄（高さ 28）は fieldY に置く。
Item {
    id: root
    property string label: ""
    property int labelWidth: 96
    property int minHeight: 36
    default property alias content: valueBox.data
    readonly property int textY: Math.round((minHeight - fm.height) / 2)
    readonly property int fieldY: Math.round((minHeight - Theme.fieldHeight) / 2)
    width: parent ? parent.width - (parent.leftPadding || 0) - (parent.rightPadding || 0) : 336
    implicitHeight: Math.max(minHeight, valueBox.childrenRect.y + valueBox.childrenRect.height + textY)

    FontMetrics { id: fm; font.family: Theme.fontSans; font.pixelSize: Theme.body }

    MixedText {
        id: lab
        y: root.textY
        text: root.label
        underscores: true
        muted: true
    }
    Item {
        id: valueBox
        x: root.labelWidth
        width: root.width - root.labelWidth
        height: root.height
    }
}
