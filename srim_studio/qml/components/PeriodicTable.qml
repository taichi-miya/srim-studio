import QtQuick
import Theme

// 周期表（SRIM の元素選びと同じ形：本体 7 行 ＋ 下にランタノイド・アクチノイド）。押すと toggled(元素記号) を出す
// （材料の画面では選ぶ／外すの切り替え、ビームの画面では 1 つ選ぶ）。
// elements: [{ symbol, z, row, col, available, name }]（Backend.periodicTable()）。selected: 選んでいる元素記号の配列。
// available が false の元素（SRIM の原子データに無い）は押せない。
// キーボード：← → ↑ ↓ で枠（cursor）を動かし（押せない元素と空きは飛ばす）、Enter・Space で押したのと同じ。
Item {
    id: root
    property var elements: []
    property var selected: []
    property string cursor: ""               // キーボードの枠のある元素
    property string hoveredSymbol: ""
    readonly property string hot: hoveredSymbol !== "" ? hoveredSymbol : cursor     // 名前を見せる元素
    signal toggled(string symbol)
    readonly property int gap: 2
    readonly property int cell: Math.max(18, Math.floor((width - 17 * gap) / 18))
    readonly property int fGap: Theme.space2              // 本体とランタノイドの間
    function rowY(r) { return (r - 1) * (cell + gap) + (r >= 8 ? fGap : 0) }
    implicitWidth: 18 * 26 + 17 * gap
    implicitHeight: rowY(9) + cell
    activeFocusOnTab: true

    function elementOf(sym) {
        for (var i = 0; i < elements.length; i++) if (elements[i].symbol === sym) return elements[i];
        return null;
    }
    function startCursor() {
        if (elementOf(cursor) !== null) return;
        var s = selected.length > 0 ? selected[0] : "";
        var e = elementOf(s);
        if (e === null || !e.available) for (var i = 0; i < elements.length && (e === null || !e.available); i++) e = elements[i];
        cursor = e ? e.symbol : "";
    }
    // dr・dc の向きで、いちばん近い押せる元素へ（左右は同じ行、上下は近い行の近い列）
    function step(dr, dc) {
        startCursor();
        var cur = elementOf(cursor);
        if (cur === null) return;
        var best = null, bestScore = 1e9;
        for (var i = 0; i < elements.length; i++) {
            var e = elements[i];
            if (!e.available || e.symbol === cur.symbol) continue;
            var d, score;
            if (dc !== 0) {
                if (e.row !== cur.row) continue;
                d = (e.col - cur.col) * dc;
                if (d <= 0) continue;
                score = d;
            } else {
                d = (e.row - cur.row) * dr;
                if (d <= 0) continue;
                score = d * 100 + Math.abs(e.col - cur.col);
            }
            if (score < bestScore) { bestScore = score; best = e }
        }
        if (best !== null) cursor = best.symbol;
    }
    onActiveFocusChanged: if (activeFocus) startCursor()
    Keys.onPressed: (e) => {
        if (e.key === Qt.Key_Left) { step(0, -1); e.accepted = true }
        else if (e.key === Qt.Key_Right) { step(0, 1); e.accepted = true }
        else if (e.key === Qt.Key_Up) { step(-1, 0); e.accepted = true }
        else if (e.key === Qt.Key_Down) { step(1, 0); e.accepted = true }
        else if (e.key === Qt.Key_Return || e.key === Qt.Key_Enter || e.key === Qt.Key_Space) {
            startCursor();
            var c = elementOf(cursor);
            if (c !== null && c.available) root.toggled(c.symbol);
            e.accepted = true;
        }
    }

    Repeater {
        model: root.elements
        Rectangle {
            id: el
            required property var modelData
            readonly property bool on: root.selected.indexOf(modelData.symbol) >= 0
            objectName: "pt." + modelData.symbol
            x: (modelData.col - 1) * (root.cell + root.gap)
            y: root.rowY(modelData.row)
            width: root.cell
            height: root.cell
            z: root.cursor === modelData.symbol ? 1 : 0      // 枠が隣の升に隠れない
            radius: Theme.radiusXS
            opacity: modelData.available ? 1 : 0.35
            color: on ? Theme.accent : (ph.hovered && modelData.available ? Theme.hover : (Theme.dark ? Theme.surfaceRaised : Theme.surface))
            border.width: Theme.lineWidth
            border.color: on ? Theme.accent : Theme.line
            HoverHandler {
                id: ph
                enabled: el.modelData.available
                onHoveredChanged: {
                    if (hovered) root.hoveredSymbol = el.modelData.symbol;
                    else if (root.hoveredSymbol === el.modelData.symbol) root.hoveredSymbol = "";
                }
            }
            UiText {
                anchors.centerIn: parent
                text: el.modelData.symbol
                role: "caption"
                medium: el.on
                color: el.on ? Theme.accentText : Theme.text
            }
            FocusRing { visible: root.activeFocus && root.cursor === el.modelData.symbol; targetRadius: el.radius }
            MouseArea {
                anchors.fill: parent
                enabled: el.modelData.available
                cursorShape: Qt.PointingHandCursor
                onClicked: { root.cursor = el.modelData.symbol; root.toggled(el.modelData.symbol) }
            }
        }
    }
}
