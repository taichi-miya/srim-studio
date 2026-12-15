import QtQuick
import Theme

// 部品棚の小さな絵（40 × 40）。材料＝層の断面（密度の灰色・重い層は斜線）、ビーム＝真上からの矢と止まる深さ、
// 計算＝列の数、バッチ＝材料にビームが当たり列に分かれた形。
Item {
    id: root
    property string kind: "material"
    property var layers: []            // [{ thickness, density }]
    property real stop: 0.6            // ビーム：止まる深さ（0〜1）
    property int lanes: 4              // 計算・バッチ：列の数
    width: 40
    height: 40

    onLayersChanged: cv.requestPaint()
    onLanesChanged: cv.requestPaint()
    onKindChanged: cv.requestPaint()
    onStopChanged: cv.requestPaint()

    Canvas {
        id: cv
        anchors.fill: parent
        property color ink: Theme.text
        property color muted: Theme.textMuted
        property color acc: Theme.accent
        property color gap: Theme.surface
        onInkChanged: requestPaint()
        onAccChanged: requestPaint()
        onPaint: {
            var c = getContext("2d");
            c.reset();
            function A(a) { return Theme.alpha(ink, a) }
            var x = 6, y = 8, w = 28, h = 28;
            if (root.kind === "beam") {
                c.strokeStyle = Theme.alpha(muted, 0.7); c.lineWidth = 1;
                c.beginPath(); c.moveTo(4, 14.5); c.lineTo(36, 14.5); c.stroke();
                c.strokeStyle = acc; c.fillStyle = acc; c.lineWidth = 1.5;
                c.beginPath(); c.moveTo(20, 2); c.lineTo(20, 10); c.stroke();
                c.beginPath(); c.moveTo(20, 14); c.lineTo(17, 9); c.lineTo(23, 9); c.closePath(); c.fill();
                var sy = 15 + 22 * root.stop;
                c.setLineDash([2, 2]); c.lineWidth = 1;
                c.beginPath(); c.moveTo(20, 16); c.lineTo(20, sy); c.stroke(); c.setLineDash([]);
                c.beginPath(); c.moveTo(11, sy); c.lineTo(29, sy); c.stroke();
                return;
            }
            if (root.kind === "calc") {
                c.fillStyle = A(0.10);
                var n = root.lanes, g = 2, lw = (w - g * (n - 1)) / n;
                for (var i = 0; i < n; i++) c.fillRect(x + i * (lw + g), 12, lw, 24);
                c.strokeStyle = acc; c.lineWidth = 1.25;
                c.beginPath();
                for (var j = 0; j < n; j++) { var cx = x + j * (lw + g) + lw / 2; c.moveTo(cx, 3); c.lineTo(cx, 10); }
                c.stroke();
                return;
            }
            // material / batch
            var ls = root.layers.length ? root.layers : [{ thickness: 1, density: 2.65 }];
            var tot = 0; for (var k = 0; k < ls.length; k++) tot += (ls[k].thickness !== undefined ? ls[k].thickness : ls[k].thick);
            var yy = root.kind === "batch" ? 12 : 6, hh = root.kind === "batch" ? 26 : 30;
            for (var m = 0; m < ls.length; m++) {
                var lh = hh * (ls[m].thickness !== undefined ? ls[m].thickness : ls[m].thick) / tot;
                c.fillStyle = A(Math.min(0.19, 0.03 + 0.032 * ls[m].density) + 0.01);
                c.fillRect(x, yy, w, lh);
                if (ls[m].density > 5) {
                    c.save(); c.beginPath(); c.rect(x, yy, w, lh); c.clip();
                    c.strokeStyle = A(0.32); c.lineWidth = 1; c.beginPath();
                    for (var s = x - lh; s < x + w; s += 4) { c.moveTo(s, yy + lh); c.lineTo(s + lh, yy); }
                    c.stroke(); c.restore();
                }
                yy += lh;
            }
            c.strokeStyle = Theme.alpha(muted, 0.75); c.lineWidth = 1;
            c.strokeRect(x + 0.5, (root.kind === "batch" ? 12 : 6) + 0.5, w - 1, hh - 1);
            if (root.kind === "batch") {
                var n2 = root.lanes, lw2 = w / n2;
                c.strokeStyle = gap; c.lineWidth = 1.5; c.beginPath();
                for (var q = 1; q < n2; q++) { c.moveTo(x + q * lw2, 12); c.lineTo(x + q * lw2, 38); }
                c.stroke();
                c.strokeStyle = acc; c.lineWidth = 1.25; c.beginPath();
                for (var p = 0; p < n2; p++) { var bx = x + (p + 0.5) * lw2; c.moveTo(bx, 2); c.lineTo(bx, 10); }
                c.stroke();
            }
        }
    }
}
