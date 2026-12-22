import QtQuick
import Theme
import components

// 試し撃ち 1 件：判定の 1 行、イオンの飛跡（細い線）と止まった点、層の境界と標的の底、止まった深さのヒストグラム。
// 判定は助言にとどめ、実行は止めない。ok でなければ警告の色と「標的を厚くする」へのリンク。
// 横軸は標的の厚さの 1.08 倍まで。底の線より右の帯（8 %）が「突き抜け」の置き場で、突き抜けたイオンを赤い × で描く
// （チュートリアルを見ての修正点 24：どこで突き抜けたかを 1 個ずつの図で一目に）。ヒストグラムにも同じ帯に赤い棒。
Item {
    id: root
    objectName: "previewPanel." + index
    property int index: 0
    property string calcId: ""
    property string title: ""
    property var pv: ({})
    readonly property bool hasData: pv !== null && pv !== undefined && pv.paths !== undefined
    readonly property real target: hasData && pv.targetUm > 0 ? pv.targetUm : 1
    readonly property real span: target * 1.08          // 横軸の右端（底の線の右に突き抜けの帯）
    readonly property int outCount: hasData ? (pv.transmitted || 0) : 0
    readonly property bool counted: !hasData || pv.counted !== false
    readonly property string outLabel: i18n.t(counted ? "beam.preview.transmitted" : "beam.preview.not_stopped", {n: outCount})
    function fateOf(p) { return p.fate !== undefined ? p.fate : (p.depth[p.depth.length - 1] <= target ? "stopped" : "transmitted") }
    readonly property real latMax: {
        var m = 0.1;
        if (!hasData) return m;
        for (var i = 0; i < pv.paths.length; i++) {
            var l = pv.paths[i].lateral, d = pv.paths[i].depth;
            for (var k = 0; k < l.length; k++) if (d[k] <= target) m = Math.max(m, Math.abs(l[k]));
        }
        return m * 1.1;
    }
    readonly property int padL: 56
    readonly property int padR: 12
    readonly property int bins: 15
    readonly property var counts: {
        var c = [];
        for (var b = 0; b < bins; b++) c.push(0);
        if (!hasData) return c;
        for (var i = 0; i < pv.stopDepths.length; i++) {
            if (pv.stopDepths[i] > target) continue;     // 標的の底より深いものは判定の文で伝える
            c[Math.min(bins - 1, Math.max(0, Math.floor(pv.stopDepths[i] / target * bins)))]++;
        }
        return c;
    }
    readonly property int countMax: Math.max(1, Math.max.apply(null, counts), outCount)
    function niceStep(range) {
        var raw = range / 4, p = Math.pow(10, Math.floor(Math.log(raw) / Math.LN10)), f = raw / p;
        return (f < 1.5 ? 1 : f < 3.5 ? 2 : f < 7.5 ? 5 : 10) * p;
    }
    readonly property real tickStep: niceStep(target)
    readonly property var ticks: {
        var a = [];
        for (var v = 0; v <= target + 1e-9; v += tickStep) a.push(v);
        return a;
    }
    function fmtTick(v) { return String(Number(v.toPrecision(3))) }
    function xPx(v, w) { return padL + (w - padL - padR) * v / span }

    implicitHeight: col.height
    onPvChanged: { traj.requestPaint(); hist.requestPaint() }
    onWidthChanged: { traj.requestPaint(); hist.requestPaint() }
    Connections {
        target: Theme
        function onDarkChanged() { traj.requestPaint(); hist.requestPaint() }
    }

    Column {
        id: col
        width: parent.width
        spacing: Theme.space2

        Row {
            spacing: Theme.space3
            MixedText { text: root.title; role: "bodyStrong" }
            UiText {
                visible: root.hasData
                anchors.verticalCenter: parent.verticalCenter
                text: root.hasData ? i18n.t("beam.preview.tracks", {ions: root.pv.nIons, paths: root.pv.paths.length}) : ""
                role: "caption"; muted: true
            }
        }
        // 判定（助言。実行は止めない）。計算の画面の左の列（R41）は狭いので、判定の文は折り返し、「標的を厚くする」は次の行へ回る
        Flow {
            width: parent.width
            spacing: Theme.space3
            UiText {
                objectName: "calc.preview.verdict." + root.index
                width: Math.min(implicitWidth, col.width)
                wrapMode: Text.Wrap
                visible: root.hasData
                text: root.hasData ? root.pv.verdict : ""
                color: root.hasData && !root.pv.ok ? Theme.danger : Theme.text
            }
            UiText {
                objectName: "calc.preview.fix." + root.index
                visible: root.hasData && !root.pv.ok
                text: i18n.t1("beam.preview.thicken")
                color: Theme.accent
                medium: true
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: { backend.focusLastLayerThickness(root.calcId); if (backend.tour) backend.tour.report("thicken", root.calcId) }
                }
            }
            UiText {
                objectName: "calc.preview.error." + root.index
                visible: !root.hasData
                text: i18n.t("beam.preview.failed", {error: root.pv && root.pv.error ? root.pv.error : ""})
                muted: true
            }
        }

        Item {   // 飛跡の図
            visible: root.hasData
            width: parent.width
            height: 176
            UiText { x: 0; y: 0; text: i18n.t1("beam.preview.lateral"); role: "caption"; muted: true }
            Canvas {
                id: traj
                objectName: "calc.preview.canvas." + root.index
                anchors.fill: parent
                anchors.topMargin: 20
                onPaint: {
                    var ctx = getContext("2d");
                    ctx.reset();
                    if (!root.hasData) return;
                    var w = width, h = height, top = 4, bot = h - 4, mid = (top + bot) / 2;
                    function X(v) { return root.xPx(v, w) }
                    function Y(l) { return mid - (bot - top) / 2 * l / root.latMax }
                    var right = X(root.target);
                    ctx.save();
                    ctx.beginPath();
                    ctx.rect(root.padL, top, right - root.padL, bot - top);
                    ctx.clip();
                    ctx.lineWidth = 1;
                    ctx.strokeStyle = Theme.alpha(Theme.text, 0.35);   // 飛跡は細く
                    for (var i = 0; i < root.pv.paths.length; i++) {
                        var p = root.pv.paths[i];
                        ctx.beginPath();
                        for (var k = 0; k < p.depth.length; k++) {
                            if (k === 0) ctx.moveTo(X(p.depth[k]), Y(p.lateral[k]));
                            else ctx.lineTo(X(p.depth[k]), Y(p.lateral[k]));
                        }
                        ctx.stroke();
                    }
                    ctx.fillStyle = Theme.text;   // 止まった点（標的の中のもの）
                    for (var j = 0; j < root.pv.paths.length; j++) {
                        var q = root.pv.paths[j], n = q.depth.length - 1;
                        if (n >= 0 && root.fateOf(q) === "stopped" && q.depth[n] <= root.target) {
                            ctx.beginPath();
                            ctx.arc(X(q.depth[n]), Y(q.lateral[n]), 2, 0, 2 * Math.PI);
                            ctx.fill();
                        }
                    }
                    ctx.restore();
                    ctx.strokeStyle = Theme.alpha(Theme.text, 0.5);   // 層の境界
                    ctx.setLineDash([3, 3]);
                    for (var e = 0; e < root.pv.layerEdges.length; e++) {
                        ctx.beginPath(); ctx.moveTo(X(root.pv.layerEdges[e]), top); ctx.lineTo(X(root.pv.layerEdges[e]), bot); ctx.stroke();
                    }
                    ctx.setLineDash([]);
                    ctx.strokeStyle = Theme.alpha(Theme.text, 0.5);   // 表面（0）の線と標的の底
                    ctx.beginPath(); ctx.moveTo(root.padL, mid); ctx.lineTo(right, mid); ctx.stroke();
                    ctx.strokeStyle = root.pv.ok ? Theme.text : Theme.danger;
                    ctx.lineWidth = 2;
                    ctx.beginPath(); ctx.moveTo(right, top); ctx.lineTo(right, bot); ctx.stroke();
                    // 突き抜けたイオン：底の線の右の帯の中央に赤い ×（縦は最後の衝突点の横のずれ）。色だけに頼らず形も × にする
                    var bx = X(root.target * 1.04);
                    ctx.strokeStyle = Theme.danger;
                    ctx.lineWidth = 2;
                    for (var t = 0; t < root.pv.paths.length; t++) {
                        var o = root.pv.paths[t];
                        if (root.fateOf(o) !== "transmitted") continue;
                        var yy = Math.max(top + 4, Math.min(bot - 4, Y(o.lateral[o.lateral.length - 1])));
                        ctx.beginPath(); ctx.moveTo(bx - 3.5, yy - 3.5); ctx.lineTo(bx + 3.5, yy + 3.5);
                        ctx.moveTo(bx + 3.5, yy - 3.5); ctx.lineTo(bx - 3.5, yy + 3.5); ctx.stroke();
                    }
                }
            }
            UiText {     // 突き抜けの帯の数（色だけに頼らず文字でも）
                objectName: "calc.preview.out." + root.index
                visible: root.hasData && root.outCount > 0
                x: Math.min(parent.width - width, root.xPx(root.target * 1.04, parent.width) - width / 2)
                y: 0
                text: root.outLabel
                role: "caption"; medium: true; color: Theme.danger
            }
            Repeater {   // 縦軸の目盛り
                model: [1, 0, -1]
                UiText {
                    required property int modelData
                    x: root.padL - width - 6
                    y: 20 + 4 + (176 - 20 - 8) / 2 * (1 - modelData) - height / 2
                    text: root.fmtTick(root.latMax * modelData)
                    role: "caption"; numeric: true; muted: true
                }
            }
        }

        Item { width: 1; height: Theme.space2; visible: root.hasData }
        Item {   // 止まった深さのヒストグラム
            visible: root.hasData
            width: parent.width
            height: 100
            UiText { x: 0; y: 0; text: i18n.t1("beam.preview.stopped"); role: "caption"; muted: true }
            Canvas {
                id: hist
                objectName: "calc.preview.hist." + root.index
                anchors.fill: parent
                anchors.topMargin: 20
                onPaint: {
                    var ctx = getContext("2d");
                    ctx.reset();
                    if (!root.hasData) return;
                    var w = width, h = height, bot = h - 2;
                    var span = root.xPx(root.target, w) - root.padL, bw = span / root.bins;
                    ctx.fillStyle = Theme.alpha(Theme.text, 0.55);
                    for (var b = 0; b < root.bins; b++) {
                        var bh = (bot - 2) * root.counts[b] / root.countMax;
                        if (bh > 0) ctx.fillRect(root.padL + b * bw + 1, bot - bh, bw - 2, bh);
                    }
                    if (root.outCount > 0) {     // 突き抜けの帯に赤い棒（高さ＝突き抜けの数、縦軸は同じ）
                        var ox = root.xPx(root.target * 1.04, w), oh = (bot - 2) * Math.min(1, root.outCount / root.countMax);
                        ctx.fillStyle = Theme.danger;
                        ctx.fillRect(ox - bw / 2 + 1, bot - oh, bw - 2, oh);
                    }
                    ctx.strokeStyle = Theme.alpha(Theme.text, 0.5);
                    ctx.lineWidth = 1;
                    ctx.beginPath(); ctx.moveTo(root.padL, bot + 0.5); ctx.lineTo(root.padL + span, bot + 0.5); ctx.stroke();
                }
            }
            UiText {
                x: root.padL - width - 6; y: 20 + 98 - 2 - height
                text: "0"; role: "caption"; numeric: true; muted: true
            }
            UiText {
                x: root.padL - width - 6; y: 20
                text: String(root.countMax); role: "caption"; numeric: true; muted: true
            }
        }
        Item {   // 横軸の目盛りと名前
            visible: root.hasData
            width: parent.width
            height: 24
            Repeater {
                model: root.ticks
                UiText {
                    required property real modelData
                    x: root.xPx(modelData, parent.width) - width / 2
                    text: root.fmtTick(modelData)
                    role: "caption"; numeric: true; muted: true
                }
            }
        }
        UiText {
            visible: root.hasData
            x: root.padL
            text: i18n.t("beam.preview.depth", {bottom: root.fmtTick(root.target)})
            role: "caption"; muted: true
        }
    }
}
