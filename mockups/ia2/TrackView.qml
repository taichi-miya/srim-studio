import QtQuick
import Theme
import components

// 試し撃ちの飛跡（縦向き：ビームは真上から、深さは下へ）。右に止まった数の棒（横向き）。
// 層は模式図と同じ塗り（密度の灰色、5 g/cm³ 超は斜線）。強調色は飛跡・止まった点・R_p だけ。
// 飛跡は種つきの乱数で作った見本。アプリでは試し撃ち 200 個の出力から 40 本を間引いて渡す。
Item {
    id: root
    property var layers: [ { "name": "8YSZ", "thick": 0.6, "density": 5.97 }, { "name": "SiO2", "thick": 2.4, "density": 2.65 } ]
    property real rp: 1.70
    property real drp: 0.17
    readonly property real total: { var t = 0; for (var i = 0; i < layers.length; i++) t += layers[i].thick; return t }
    readonly property int rulerW: 44
    readonly property int histW: 96
    readonly property int topY: 36
    readonly property real plotW: width - rulerW - histW - 16
    readonly property real plotH: height - topY - 28
    function dy(um) { return topY + plotH * um / total }

    Canvas {
        id: cv
        anchors.fill: parent
        property color ink: Theme.text
        property color muted: Theme.textMuted
        property color acc: Theme.accent
        onInkChanged: requestPaint()
        onAccChanged: requestPaint()
        onPaint: {
            var c = getContext("2d");
            c.reset();
            var x0 = root.rulerW, w = root.plotW, y0 = root.topY, h = root.plotH;
            function A(a) { return Qt.rgba(ink.r, ink.g, ink.b, a) }
            // 層
            var yy = y0;
            for (var i = 0; i < root.layers.length; i++) {
                var L = root.layers[i], lh = h * L.thick / root.total;
                c.fillStyle = A(Math.min(0.19, 0.03 + 0.032 * L.density) * 0.8);
                c.fillRect(x0, yy, w, lh);
                if (L.density > 5) {
                    c.save(); c.beginPath(); c.rect(x0, yy, w, lh); c.clip();
                    c.strokeStyle = A(0.20); c.lineWidth = 1; c.beginPath();
                    for (var s = x0 - lh; s < x0 + w; s += 8) { c.moveTo(s, yy + lh); c.lineTo(s + lh, yy); }
                    c.stroke(); c.restore();
                }
                if (i > 0) { c.strokeStyle = Qt.rgba(muted.r, muted.g, muted.b, 0.6); c.beginPath(); c.moveTo(x0, yy); c.lineTo(x0 + w, yy); c.stroke(); }
                yy += lh;
            }
            c.strokeStyle = Qt.rgba(muted.r, muted.g, muted.b, 0.75); c.lineWidth = 1;
            c.strokeRect(x0 + 0.5, y0 + 0.5, w - 1, h - 1);

            // R_p の帯
            var yr = root.dy(root.rp), yb = h * root.drp / root.total;
            c.fillStyle = Qt.rgba(acc.r, acc.g, acc.b, Theme.dark ? 0.14 : 0.08);
            c.fillRect(x0, yr - yb, w + 16 + root.histW, 2 * yb);

            // 飛跡
            var seed = 7;
            function rnd() { seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646 }
            function gauss() { var u = rnd() || 1e-9, v = rnd(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v) }
            var cx = x0 + w / 2, ends = [];
            var umPx = h / root.total;
            for (var k = 0; k < 40; k++) {
                var stop = root.rp + root.drp * gauss();
                var x = cx, y = y0, ang = 0, z = 0;
                c.strokeStyle = Qt.rgba(acc.r, acc.g, acc.b, 0.32); c.lineWidth = 1;
                c.beginPath(); c.moveTo(x, y);
                while (z < stop) {
                    var stepUm = 0.04;
                    var spread = 0.012 + 0.32 * Math.pow(z / stop, 4);
                    ang += gauss() * spread;
                    ang = Math.max(-1.2, Math.min(1.2, ang));
                    x += Math.sin(ang) * stepUm * umPx; z += Math.cos(ang) * stepUm; y = y0 + z * umPx;
                    c.lineTo(x, y);
                }
                c.stroke();
                ends.push({ x: x, y: y, z: z });
            }
            c.fillStyle = acc;
            for (var e = 0; e < ends.length; e++) { c.beginPath(); c.arc(ends[e].x, ends[e].y, 2, 0, Math.PI * 2); c.fill(); }

            // 入射：真上から
            c.strokeStyle = acc; c.fillStyle = acc; c.lineWidth = 2;
            c.beginPath(); c.moveTo(cx, 2); c.lineTo(cx, y0 - 9); c.stroke();
            c.beginPath(); c.moveTo(cx, y0 - 1); c.lineTo(cx - 5, y0 - 11); c.lineTo(cx + 5, y0 - 11); c.closePath(); c.fill();

            // R_p の線
            c.setLineDash([4, 3]); c.lineWidth = 1;
            c.beginPath(); c.moveTo(x0, yr); c.lineTo(x0 + w + 16 + root.histW, yr); c.stroke(); c.setLineDash([]);

            // 止まった数（横向きの棒）
            var hx = x0 + w + 16, nb = 30, bins = [];
            for (var b = 0; b < nb; b++) bins.push(0);
            seed = 99;
            for (var m = 0; m < 200; m++) {
                var d = root.rp + root.drp * gauss();
                var bi = Math.floor(d / root.total * nb);
                if (bi >= 0 && bi < nb) bins[bi]++;
            }
            var mx = 0; for (var q = 0; q < nb; q++) mx = Math.max(mx, bins[q]);
            var bh = h / nb;
            c.fillStyle = Qt.rgba(acc.r, acc.g, acc.b, 0.6);
            for (var r = 0; r < nb; r++) if (bins[r] > 0) c.fillRect(hx, y0 + r * bh + 0.5, (root.histW - 8) * bins[r] / mx, bh - 1);
            c.strokeStyle = muted; c.beginPath(); c.moveTo(hx, y0); c.lineTo(hx, y0 + h); c.stroke();

            // 深さの目盛り
            c.beginPath();
            for (var t = 0; t <= root.total + 0.001; t += 0.5) {
                var ty = root.dy(t), major = Math.abs(t - Math.round(t)) < 0.01;
                c.moveTo(x0 - 4, ty); c.lineTo(x0 - (major ? 10 : 7), ty);
            }
            c.stroke();
        }
    }
    Repeater {
        model: Math.floor(root.total) + 1
        UiText { required property int index; text: String(index); role: "caption"; muted: true; numeric: true; x: root.rulerW - 14 - width; y: root.dy(index) - height / 2 }
    }
    UiText { text: "深さ [µm]"; role: "caption"; muted: true; x: 0; y: root.topY + root.plotH + 8 }
    UiText { text: "止まった数"; role: "caption"; muted: true; x: root.rulerW + root.plotW + 16; y: root.topY + root.plotH + 8 }
    MixedText { text: "3 MeV Si　入射角 0°"; role: "caption"; medium: true; color: Theme.accent; x: root.rulerW + root.plotW / 2 + 12; y: 4 }
    Column {
        x: root.rulerW + 10; y: root.dy(0.78)
        MixedText { text: "止まる深さ"; role: "caption"; color: Theme.accent }
        MixedText { text: "R_p 1.70 ± 0.17 µm"; role: "caption"; medium: true; color: Theme.accent; underscores: true }
    }
    Repeater {
        model: root.layers
        MixedText {
            required property var modelData
            required property int index
            readonly property real mid: { var t = 0; for (var i = 0; i < index; i++) t += root.layers[i].thick; return t }
            text: modelData.name + "　" + modelData.thick + " µm"
            role: "caption"; muted: true
            x: root.rulerW + 8
            y: root.dy(mid) + 6
        }
    }
}
