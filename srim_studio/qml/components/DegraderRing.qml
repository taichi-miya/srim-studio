import QtQuick
import Theme
import "DegraderTone.js" as Tone

// ディグレーダーのスロットのリング（実際の並び）。スロット 1 を 12 時に置き、時計回りに 360°/N ずつ。
// ring: detail(id).ring（[{slot: 1 始まり, entry, kind, name}]）、entries: detail(id).entries。
// 押す・引きずると、通ったスロットに paintEntry の種類を置く（離したとき slotsPainted(1 始まりの番号の並び)）。
// paintEntry = -1 は未割り当てに戻す、-2 は置かない（見るだけ）。
Item {
    id: root
    property var ring: []
    property var entries: []
    property int paintEntry: -2
    property bool interactive: true
    property int highlightEntry: -1             // 表で選んだ種類のスロットを強調色の枠で示す
    signal slotsPainted(var slots)

    readonly property int count: ring.length
    readonly property real cx: width / 2
    readonly property real cy: height / 2
    readonly property real rOut: Math.max(20, Math.min(width, height) / 2 - 22)
    readonly property real rIn: rOut * 0.56
    readonly property real step: count > 0 ? 2 * Math.PI / count : 0
    property var painting: []                    // ドラッグ中に通ったスロット（0 始まり）
    property int cursor: 0                       // キーボードで指しているスロット（0 始まり）
    activeFocusOnTab: true
    // キーボード：← ↑ で反時計回り、→ ↓ で時計回りに 1 つ動き、Enter・Space でいまの種類を置く
    function moveCursor(d) { if (count > 0) { cursor = (cursor + d + count) % count; cv.requestPaint() } }
    function assignAtCursor() { if (interactive && paintEntry >= -1 && count > 0) slotsPainted([cursor + 1]) }
    Keys.onLeftPressed: moveCursor(-1)
    Keys.onUpPressed: moveCursor(-1)
    Keys.onRightPressed: moveCursor(1)
    Keys.onDownPressed: moveCursor(1)
    Keys.onReturnPressed: assignAtCursor()
    Keys.onEnterPressed: assignAtCursor()
    Keys.onSpacePressed: assignAtCursor()
    onActiveFocusChanged: cv.requestPaint()
    property int hoverSlot: -1

    // スロット k（0 始まり）の中心の角度（Canvas の角度：0 ＝ 3 時、時計回りに増える）
    function centerAngle(k) { return -Math.PI / 2 + k * step }
    // 位置 (x, y) のスロット（0 始まり）。リングの外なら -1
    function slotAt(x, y) {
        if (count === 0) return -1;
        var dx = x - cx, dy = y - cy, r = Math.sqrt(dx * dx + dy * dy);
        if (r < rIn - 2 || r > rOut + 2) return -1;
        var a = Math.atan2(dy, dx) + Math.PI / 2 + step / 2;     // 12 時から時計回り、スロット 1 の左端が 0
        a = ((a % (2 * Math.PI)) + 2 * Math.PI) % (2 * Math.PI);
        return Math.min(count - 1, Math.floor(a / step));
    }
    function entryAt(k) {
        if (painting.indexOf(k) >= 0 && paintEntry >= -1) return paintEntry;
        var e = ring[k] ? ring[k].entry : null;
        return e === null || e === undefined ? -1 : e;
    }
    function nameOf(k) {
        var i = entryAt(k);
        return i >= 0 && i < entries.length ? entries[i].name : i18n.t1("degrader.ring.unassigned");
    }

    onRingChanged: cv.requestPaint()
    onEntriesChanged: cv.requestPaint()
    onPaintingChanged: cv.requestPaint()
    onHoverSlotChanged: cv.requestPaint()
    onHighlightEntryChanged: cv.requestPaint()
    onWidthChanged: cv.requestPaint()
    onHeightChanged: cv.requestPaint()
    Connections { target: Theme; function onDarkChanged() { cv.requestPaint() } function onSignalLineChanged() { cv.requestPaint() } }

    Canvas {
        id: cv
        objectName: "degraderRingCanvas"
        anchors.fill: parent
        onPaint: {
            var c = getContext("2d");
            c.reset();
            if (root.count === 0) return;
            var ink = Theme.text, muted = Theme.textMuted, acc = Theme.signalLine;   // 選んだ種類＝いま（design/reel の青）
            for (var k = 0; k < root.count; k++) {
                var a0 = root.centerAngle(k) - root.step / 2, a1 = a0 + root.step;
                var t = Tone.tone(root.entries, root.entryAt(k));
                c.beginPath();
                c.arc(root.cx, root.cy, root.rOut, a0, a1, false);
                c.arc(root.cx, root.cy, root.rIn, a1, a0, true);
                c.closePath();
                if (t.a > 0) { c.fillStyle = Theme.alpha(ink, t.a); c.fill() }
                if (t.hatch) {
                    c.save(); c.clip();
                    c.strokeStyle = Theme.alpha(ink, 0.45); c.lineWidth = 1;
                    c.beginPath();
                    for (var h = -root.rOut * 2; h < root.rOut * 2; h += 5) {
                        c.moveTo(root.cx + h - root.rOut, root.cy - root.rOut); c.lineTo(root.cx + h + root.rOut, root.cy + root.rOut);
                    }
                    c.stroke(); c.restore();
                    c.beginPath(); c.arc(root.cx, root.cy, root.rOut, a0, a1, false); c.arc(root.cx, root.cy, root.rIn, a1, a0, true); c.closePath();
                }
                if (k === root.hoverSlot) { c.fillStyle = Theme.hover; c.fill() }
                c.lineWidth = 1;
                if (t.unassigned) { c.setLineDash([3, 3]); c.strokeStyle = muted } else { c.setLineDash([]); c.strokeStyle = Theme.alpha(muted, 0.8) }
                c.stroke();
                c.setLineDash([]);
            }
            // 表で選んだ種類：強調色の枠（色は 1 色だけ）
            if (root.highlightEntry >= 0) {
                c.strokeStyle = acc; c.lineWidth = 2;
                for (var q = 0; q < root.count; q++) {
                    if (root.entryAt(q) !== root.highlightEntry) continue;
                    var b0 = root.centerAngle(q) - root.step / 2 + 0.01, b1 = b0 + root.step - 0.02;
                    c.beginPath(); c.arc(root.cx, root.cy, root.rOut - 1.5, b0, b1, false); c.arc(root.cx, root.cy, root.rIn + 1.5, b1, b0, true); c.closePath(); c.stroke();
                }
            }
            // キーボードで指しているスロット：フォーカスの色の枠（2 px）
            if (root.activeFocus) {
                var f0 = root.centerAngle(root.cursor) - root.step / 2, f1 = f0 + root.step;
                c.strokeStyle = Theme.focus; c.lineWidth = 2;
                c.beginPath(); c.arc(root.cx, root.cy, root.rOut + 2, f0, f1, false); c.arc(root.cx, root.cy, root.rIn - 2, f1, f0, true); c.closePath(); c.stroke();
            }
            // 12 時の目印（スロット 1 の中心）
            c.strokeStyle = muted; c.lineWidth = 1;
            c.beginPath(); c.moveTo(root.cx, root.cy - root.rOut - 4); c.lineTo(root.cx, root.cy - root.rOut - 10); c.stroke();
        }
    }

    // 扇形の中の短い名前（スロットが 36 以下のとき）と、外側の番号（多いときは 5 つおき）
    Repeater {
        model: root.count <= 36 ? root.count : 0
        MixedText {
            required property int index
            readonly property real ang: root.centerAngle(index)
            readonly property real rr: (root.rIn + root.rOut) / 2
            readonly property var e: root.entries[root.entryAt(index)]
            x: root.cx + rr * Math.cos(ang) - width / 2
            y: root.cy + rr * Math.sin(ang) - height / 2
            text: Tone.shortName(e, i18n.t1("degrader.short.open"), i18n.t1("degrader.short.shield"))
            role: "caption"
            medium: true
            numeric: e !== undefined && e.kind === "foil" && e.thicknessUm > 0
            color: Theme.text
        }
    }
    Repeater {
        model: root.count
        UiText {
            required property int index
            readonly property real ang: root.centerAngle(index)
            readonly property real rr: root.rOut + 12
            visible: root.count <= 24 || index === 0 || (index + 1) % 5 === 0
            x: root.cx + rr * Math.cos(ang) - width / 2
            y: root.cy + rr * Math.sin(ang) - height / 2
            text: String(index + 1)
            role: "caption"; numeric: true; muted: true
        }
    }

    // 真ん中：スロットの数と、いま指しているスロット
    Column {
        anchors.centerIn: parent
        spacing: 0
        UiText {
            anchors.horizontalCenter: parent.horizontalCenter
            readonly property int shownSlot: root.hoverSlot >= 0 ? root.hoverSlot : (root.activeFocus ? root.cursor : -1)
            text: shownSlot >= 0 ? i18n.t("degrader.ring.slot", { n: shownSlot + 1 }) : i18n.tn("degrader.ring.count", root.count, {})
            role: shownSlot >= 0 ? "caption" : "bodyStrong"
            numeric: false
        }
        MixedText {
            objectName: "degraderRingHover"
            anchors.horizontalCenter: parent.horizontalCenter
            readonly property int shownSlot: root.hoverSlot >= 0 ? root.hoverSlot : (root.activeFocus ? root.cursor : -1)
            text: shownSlot >= 0 ? root.nameOf(shownSlot) : i18n.t1("degrader.ring.clockwise")
            role: "caption"; muted: shownSlot < 0
            maxWidth: root.rIn * 1.7
        }
    }

    MouseArea {
        anchors.fill: parent
        enabled: root.count > 0
        hoverEnabled: true
        cursorShape: root.interactive && root.paintEntry >= -1 && root.hoverSlot >= 0 ? Qt.PointingHandCursor : Qt.ArrowCursor
        function add(x, y) {
            var k = root.slotAt(x, y);
            if (k >= 0 && root.painting.indexOf(k) < 0) root.painting = root.painting.concat([k]);
        }
        onPositionChanged: (m) => { root.hoverSlot = root.slotAt(m.x, m.y); if (pressed && root.interactive && root.paintEntry >= -1) add(m.x, m.y) }
        onExited: root.hoverSlot = -1
        onPressed: (m) => {
            root.forceActiveFocus();
            var k = root.slotAt(m.x, m.y);
            if (k >= 0) root.cursor = k;
            root.painting = [];
            if (root.interactive && root.paintEntry >= -1) add(m.x, m.y);
        }
        onReleased: {
            var ks = root.painting;
            root.painting = [];
            if (ks.length > 0) root.slotsPainted(ks.map(function (k) { return k + 1 }));
        }
        onCanceled: root.painting = []
    }
}
