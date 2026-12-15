import QtQuick
import Theme

// 表。数値の列は右揃え・等幅数字。セルは文字列か、値と単位 {v, u}、所要時間 {min}、指数 {m, e, u}。
// columns: [{ title, width, align: "left"|"right", numeric }]   width が 0 の列は残りの幅を使う
Column {
    id: root
    property var columns: []
    property var rows: []
    property var footer: null            // 合計の行（上に線）
    property int highlightRow: -1
    property int rowHeight: 36
    property bool headerFill: true
    signal rowClicked(int row)
    width: parent ? parent.width : 600

    readonly property int fixedWidth: {
        var s = 0;
        for (var i = 0; i < columns.length; i++) s += columns[i].width;
        return s;
    }
    function colWidth(i) { return columns[i].width > 0 ? columns[i].width : width - fixedWidth }
    function colX(i) { var x = 0; for (var k = 0; k < i; k++) x += colWidth(k); return x }

    component Cell: Item {
        id: cell
        property var value
        property int col: 0
        property bool strong: false
        readonly property var c: root.columns[col]
        readonly property bool alignRight: c.align === "right"
        x: root.colX(col)
        width: root.colWidth(col)
        height: root.rowHeight
        readonly property real padL: col === 0 ? 12 : 8
        readonly property real padR: col === root.columns.length - 1 ? 12 : 8
        Loader {
            id: ld
            anchors.verticalCenter: parent.verticalCenter
            x: cell.alignRight ? cell.width - cell.padR - width : cell.padL
            sourceComponent: typeof cell.value === "string" || typeof cell.value === "number" ? textC
                           : cell.value.min !== undefined ? durC : cell.value.e !== undefined ? sciC : qtyC
        }
        Component { id: textC; MixedText { text: String(cell.value); numeric: cell.c.numeric === true; medium: cell.strong } }
        Component { id: qtyC; Quantity { value: cell.value.v; unit: cell.value.u || ""; strong: cell.strong } }
        Component { id: durC; Duration { minutes: cell.value.min; strong: cell.strong } }
        Component { id: sciC; SciNumber { mantissa: cell.value.m; exponent: cell.value.e; unit: cell.value.u || "" } }
    }

    // 見出し
    Item {
        width: root.width
        height: 32
        Rectangle { anchors.fill: parent; radius: Theme.radiusS; color: Theme.surfaceRaised; visible: root.headerFill }
        Repeater {
            model: root.columns
            Row {
                required property int index
                required property var modelData
                x: modelData.align === "right" ? root.colX(index) + root.colWidth(index) - (index === root.columns.length - 1 ? 12 : 8) - width
                                               : root.colX(index) + (index === 0 ? 12 : 8)
                anchors.verticalCenter: parent.verticalCenter
                spacing: 6
                Rectangle {   // 図の線と同じ色の短い線（凡例の代わり）
                    visible: modelData.swatch !== undefined
                    width: 14; height: 2; radius: 1
                    anchors.verticalCenter: parent.verticalCenter
                    color: modelData.swatch === "accent" ? Theme.accent : Theme.chartSecondary
                }
                MixedText {
                    text: modelData.title
                    role: "caption"
                    muted: modelData.swatch === undefined
                    medium: modelData.swatch !== undefined
                }
            }
        }
    }
    Repeater {
        model: root.rows
        Item {
            id: rowItem
            required property int index
            required property var modelData
            width: root.width
            height: root.rowHeight
            Rectangle { anchors.fill: parent; radius: Theme.radiusS; color: Theme.selection; visible: rowItem.index === root.highlightRow }
            Rectangle { y: parent.height - 1; width: parent.width; height: 1; color: Theme.line; visible: rowItem.index < root.rows.length - 1 }
            MouseArea { anchors.fill: parent; onClicked: root.rowClicked(rowItem.index) }
            Repeater {
                model: rowItem.modelData
                Cell { required property int index; required property var modelData; col: index; value: modelData }
            }
        }
    }
    Item {
        visible: root.footer !== null
        width: root.width
        height: root.rowHeight + 1
        Rectangle { width: parent.width; height: 1; color: Theme.strongLine }
        Repeater {
            model: root.footer || []
            Cell { required property int index; required property var modelData; y: 1; col: index; value: modelData; strong: true }
        }
    }
}
