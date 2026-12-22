import QtQuick
import Theme
import components

// 章ごとのバッジ（設計 TM00_CS02 §6）。ジムバッジのように章ごとに形と図柄が違い、まわりの輪がその章の進みに合わせて満ちる。
// 形と図柄はこのアプリの図の文法から作る（ポケモンの絵・形・配色はまねない）：
//   crystal（第 1 章 材料）  正六角形・SiC の結晶を上から見た図（外側の 6 点と中央の点を線で結ぶ）
//   ion（第 2 章 ビーム）     しずく形（下がとがる）・中央の大きな丸（イオン）と上の速度の線 3 本、下の箔の短い線 3 本
//   split（第 3 章 計算）     角丸の正方形・上から入る太い線が 4 本に分かれ、下の 4 つの短冊（チャンク）に入る
//   graph（第 4 章 分析）     盾形・左から上がって山になり右で落ちる深さの曲線と、上辺から下向きの小さな三角（圧子）
// 色：4 つとも強調色。まだは弱い色の点線の輪郭と 35 % の図柄、もらったら強調色で塗り、図柄は accentText（足りない配色では text）。
// 輪：溝（track）の上に強調色の弧（12 時から時計回り）。代わりにやった段の分は点線の弧。グラデーション・光・影は使わない。
// 授与の動き（play）：輪の最後の弧 0〜220 ms → 外形の塗りが 0.92 → 1.0 の大きさで 220〜400 ms。動きを減らす設定ではすぐに。
Item {
    id: root
    property string kind: "crystal"
    property real progress: 0            // 輪（0〜1）
    property real delegatedPart: 0       // 代わりにやった段の分（点線の弧）
    property bool earned: false
    property bool ring: true
    property color ink: Theme.accent
    property color inkText: Theme.accentText
    property color muted: Theme.textMuted
    property color groove: Theme.track
    property color fallbackText: Theme.text
    property string label: ""
    // 動き（授与のときだけ使う）
    property real ringShown: progress
    property real fillIn: earned ? 1 : 0
    implicitWidth: 96
    implicitHeight: implicitWidth
    Accessible.role: Accessible.Graphic
    Accessible.name: label !== "" ? (earned ? i18n.t("tour.badge_earned", {label: label}) : i18n.t("tour.badge_progress", {label: label, percent: String(Math.round(progress * 100))})) : i18n.t1("tour.badge")

    onProgressChanged: if (!anim.running) ringShown = progress
    onEarnedChanged: if (!anim.running) fillIn = earned ? 1 : 0
    onRingShownChanged: canvas.requestPaint()
    onFillInChanged: canvas.requestPaint()
    onKindChanged: canvas.requestPaint()
    onInkChanged: canvas.requestPaint()
    onMutedChanged: canvas.requestPaint()
    onGrooveChanged: canvas.requestPaint()
    onDelegatedPartChanged: canvas.requestPaint()
    onWidthChanged: canvas.requestPaint()

    function play(fromProgress) {
        if (Theme.reduceMotion) { anim.stop(); ringShown = progress; fillIn = earned ? 1 : 0; return }
        ringShown = fromProgress !== undefined ? fromProgress : Math.max(0, progress - 0.15);
        fillIn = 0;
        anim.restart();
    }
    SequentialAnimation {
        id: anim
        NumberAnimation { target: root; property: "ringShown"; to: root.progress; duration: 220; easing.type: Easing.OutCubic }
        NumberAnimation { target: root; property: "fillIn"; to: root.earned ? 1 : 0; duration: 180; easing.type: Easing.OutBack; easing.overshoot: 1.2 }
    }

    function lum(c) {
        function ch(v) { return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4) }
        return 0.2126 * ch(c.r) + 0.7152 * ch(c.g) + 0.0722 * ch(c.b);
    }
    function contrast(a, b) { var x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05) }
    readonly property color motifOn: contrast(inkText, ink) >= 3 ? inkText : fallbackText

    Canvas {
        id: canvas
        anchors.fill: parent
        antialiasing: true
        onPaint: {
            var c = getContext("2d");
            c.reset();
            var w = width, cx = w / 2, cy = w / 2;
            var lw = Math.max(2, w * (w < 40 ? 0.1 : 0.05));
            var r = w / 2 - lw / 2 - 0.5;
            var inner = root.ring ? r - lw * 1.4 : w / 2;
            // 輪
            if (root.ring) {
                c.lineWidth = lw;
                c.lineCap = "butt";
                c.strokeStyle = root.groove;
                c.beginPath(); c.arc(cx, cy, r, 0, 2 * Math.PI); c.stroke();
                var a0 = -Math.PI / 2, p = Math.max(0, Math.min(1, root.ringShown));
                if (p > 0) {
                    c.strokeStyle = root.ink;
                    c.lineCap = p < 1 ? "round" : "butt";
                    c.beginPath(); c.arc(cx, cy, r, a0, a0 + 2 * Math.PI * p, false); c.stroke();
                }
                var d = Math.max(0, Math.min(1 - p, root.delegatedPart));
                if (d > 0) {
                    c.strokeStyle = root.ink;
                    c.lineCap = "butt";
                    c.setLineDash([1.5, 2]);
                    c.lineWidth = lw * 0.5;
                    c.beginPath(); c.arc(cx, cy, r, a0 + 2 * Math.PI * p, a0 + 2 * Math.PI * (p + d), false); c.stroke();
                    c.setLineDash([]);
                }
            }
            // 外形（輪の内側の 72 %）
            var s = inner * 2 * 0.72 * (root.fillIn > 0 ? (0.92 + 0.08 * Math.min(1, root.fillIn)) : 1);
            var on = root.fillIn > 0.01;
            function shape(k) {
                var h = s / 2;
                c.beginPath();
                if (root.kind === "crystal") {
                    for (var i = 0; i < 6; i++) {
                        var a = -Math.PI / 2 + i * Math.PI / 3;
                        var x = cx + h * k * Math.cos(a), y = cy + h * k * Math.sin(a);
                        if (i === 0) c.moveTo(x, y); else c.lineTo(x, y);
                    }
                    c.closePath();
                } else if (root.kind === "ion") {
                    var rr = h * 0.72 * k, ccy = cy - h * 0.18;
                    var tip = cy + h * k;
                    var ang = Math.asin(Math.min(0.99, rr / (tip - ccy)));
                    c.moveTo(cx, tip);
                    c.lineTo(cx - rr * Math.cos(ang), ccy + rr * Math.sin(ang));
                    c.arc(cx, ccy, rr, Math.PI - ang, 2 * Math.PI + ang, false);
                    c.closePath();
                } else if (root.kind === "split") {
                    var q = h * 0.9 * k, rad = q * 0.28;
                    c.moveTo(cx - q + rad, cy - q);
                    c.lineTo(cx + q - rad, cy - q); c.quadraticCurveTo(cx + q, cy - q, cx + q, cy - q + rad);
                    c.lineTo(cx + q, cy + q - rad); c.quadraticCurveTo(cx + q, cy + q, cx + q - rad, cy + q);
                    c.lineTo(cx - q + rad, cy + q); c.quadraticCurveTo(cx - q, cy + q, cx - q, cy + q - rad);
                    c.lineTo(cx - q, cy - q + rad); c.quadraticCurveTo(cx - q, cy - q, cx - q + rad, cy - q);
                    c.closePath();
                } else {
                    var x0 = cx - h * 0.85 * k, x1 = cx + h * 0.85 * k, y0 = cy - h * 0.9 * k, y1 = cy + h * k, rc = h * 0.18 * k;
                    c.moveTo(x0 + rc, y0);
                    c.lineTo(x1 - rc, y0); c.quadraticCurveTo(x1, y0, x1, y0 + rc);
                    c.lineTo(x1, y0 + (y1 - y0) * 0.5);
                    c.quadraticCurveTo(x1, y1 - (y1 - y0) * 0.12, cx, y1);
                    c.quadraticCurveTo(x0, y1 - (y1 - y0) * 0.12, x0, y0 + (y1 - y0) * 0.5);
                    c.lineTo(x0, y0 + rc); c.quadraticCurveTo(x0, y0, x0 + rc, y0);
                    c.closePath();
                }
            }
            var stroke = Math.max(1.2, w * 0.02);
            if (on) {
                c.globalAlpha = Math.min(1, root.fillIn);
                c.fillStyle = root.ink;
                shape(1); c.fill();
                c.strokeStyle = Theme.alpha(root.motifOn, 0.5);     // 内側の細い縁（2 色で金属のバッジらしく）
                c.lineWidth = Math.max(1, stroke * 0.6);
                shape(0.86); c.stroke();
                c.globalAlpha = 1;
            } else {
                c.strokeStyle = root.muted;
                c.lineWidth = 1.5;
                c.setLineDash([2.5, 2.5]);
                shape(1); c.stroke();
                c.setLineDash([]);
            }
            // 図柄
            var col = on ? root.motifOn : Theme.alpha(root.muted, 0.35);
            c.strokeStyle = col;
            c.fillStyle = col;
            c.lineWidth = stroke;
            c.lineCap = "round";
            c.lineJoin = "round";
            var m = s / 2;
            if (root.kind === "crystal") {
                var pr = m * 0.5, dot = Math.max(1.6, m * 0.09);
                for (var i2 = 0; i2 < 6; i2++) {
                    var a2 = -Math.PI / 2 + i2 * Math.PI / 3;
                    var px = cx + pr * Math.cos(a2), py = cy + pr * Math.sin(a2);
                    c.beginPath(); c.moveTo(cx, cy); c.lineTo(px, py); c.stroke();
                    c.beginPath(); c.arc(px, py, dot, 0, 2 * Math.PI); c.fill();
                }
                c.beginPath(); c.arc(cx, cy, dot * 0.75, 0, 2 * Math.PI); c.stroke();
            } else if (root.kind === "ion") {
                var icy = cy - m * 0.12, ir = m * 0.2;
                c.beginPath(); c.arc(cx, icy, ir, 0, 2 * Math.PI); c.fill();
                for (var j = -1; j <= 1; j++) {
                    c.beginPath(); c.moveTo(cx + j * ir * 0.7, icy - ir * 1.35); c.lineTo(cx + j * ir * 0.7, icy - ir * 2.1); c.stroke();
                }
                for (var k2 = 0; k2 < 3; k2++) {
                    var fy = cy + m * (0.32 + k2 * 0.12), fw = m * (0.26 - k2 * 0.06);
                    c.beginPath(); c.moveTo(cx - fw, fy); c.lineTo(cx + fw, fy); c.stroke();
                }
            } else if (root.kind === "split") {
                var ty = cy - m * 0.62, sy = cy - m * 0.12, by = cy + m * 0.22;
                c.lineWidth = stroke * 1.6;
                c.beginPath(); c.moveTo(cx, ty); c.lineTo(cx, sy); c.stroke();
                c.lineWidth = stroke;
                for (var n = 0; n < 4; n++) {
                    var bx = cx + (n - 1.5) * m * 0.36;
                    c.beginPath(); c.moveTo(cx, sy); c.lineTo(bx, by); c.stroke();
                    c.fillRect(bx - m * 0.1, by + m * 0.04, m * 0.2, m * 0.34);
                }
            } else {
                var gx0 = cx - m * 0.58, gx1 = cx + m * 0.58, gb = cy + m * 0.32, gt = cy - m * 0.22;
                c.beginPath();
                c.moveTo(gx0, gb - m * 0.12);
                c.bezierCurveTo(cx - m * 0.1, gb - m * 0.18, cx + m * 0.05, gt, cx + m * 0.2, gt);
                c.bezierCurveTo(cx + m * 0.34, gt, cx + m * 0.36, gb, gx1, gb);
                c.stroke();
                var iy = cy - m * 0.62;
                c.beginPath(); c.moveTo(cx - m * 0.12, iy); c.lineTo(cx + m * 0.12, iy); c.lineTo(cx, iy + m * 0.2); c.closePath(); c.fill();
            }
        }
    }
    Connections { target: Theme; function onDarkChanged() { canvas.requestPaint() } function onPaletteIdChanged() { canvas.requestPaint() } }
}
