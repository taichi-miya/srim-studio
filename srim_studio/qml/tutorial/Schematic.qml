import QtQuick
import Theme
import components

// 吹き出しの中の小さな模式図（設計 TM00_CS02 の 2-4・4-9）。動きは使わない。
//   degrader：上からのビーム → 厚さの違う箔を並べたホイール → 試料の中で止まる帯が深さ方向に広がる
//   indent  ：表面・損傷層（厚さ t、斜線）・上から押し込む三角の圧子（深さ h）・圧子の下の半球の塑性域（約 5h）。
//             h が小さい（塑性域が層の中）と、h が大きい（塑性域が未照射部に入る）の 2 枚を並べる
Item {
    id: root
    property string kind: "degrader"
    implicitHeight: kind === "indent" ? 150 : 150
    height: implicitHeight
    onKindChanged: cv.requestPaint()
    onWidthChanged: cv.requestPaint()
    Connections { target: Theme; function onDarkChanged() { cv.requestPaint() } function onPaletteIdChanged() { cv.requestPaint() } }
    Canvas {
        id: cv
        anchors.fill: parent
        antialiasing: true
        onPaint: {
            var c = getContext("2d");
            c.reset();
            var w = width, h = height;
            var ink = Theme.text, mute = Theme.textMuted, acc = Theme.accent, hatch = Theme.hatch;
            c.lineWidth = 1.2;
            if (root.kind === "degrader") {
                // ビーム（上から 5 本）
                var x0 = w * 0.12, x1 = w * 0.62, n = 5;
                c.strokeStyle = acc; c.fillStyle = acc;
                for (var i = 0; i < n; i++) {
                    var bx = x0 + (x1 - x0) * (i + 0.5) / n;
                    c.beginPath(); c.moveTo(bx, 4); c.lineTo(bx, 30); c.stroke();
                    c.beginPath(); c.moveTo(bx - 3, 25); c.lineTo(bx, 31); c.lineTo(bx + 3, 25); c.closePath(); c.fill();
                }
                // ホイールの箔（穴・薄い・中・厚い・遮蔽）
                var th = [0, 3, 5, 7, 12];
                c.strokeStyle = ink;
                for (var k = 0; k < n; k++) {
                    var fx = x0 + (x1 - x0) * k / n + 3, fw = (x1 - x0) / n - 6;
                    if (k === n - 1) { c.fillStyle = mute; c.fillRect(fx, 36, fw, th[k]); }
                    else if (th[k] > 0) { c.fillStyle = Theme.alpha(ink, 0.35); c.fillRect(fx, 36 + (12 - th[k]) / 2, fw, th[k]); }
                    else { c.setLineDash([2, 2]); c.strokeRect(fx, 36, fw, 12); c.setLineDash([]); }
                }
                // 試料（四角）と、止まる帯（箔が厚いほど浅い）
                var sy = 62, sh = h - sy - 8;
                c.strokeStyle = ink;
                c.strokeRect(x0, sy, x1 - x0, sh);
                var depth = [0.78, 0.6, 0.48, 0.36];
                c.fillStyle = acc;
                for (var j = 0; j < n - 1; j++) {
                    var cx = x0 + (x1 - x0) * (j + 0.5) / n, dy = sy + sh * depth[j];
                    c.fillRect(cx - (x1 - x0) / n * 0.35, dy - 3, (x1 - x0) / n * 0.7, 6);
                    c.strokeStyle = Theme.alpha(acc, 0.5);
                    c.beginPath(); c.moveTo(cx, sy); c.lineTo(cx, dy - 3); c.stroke();
                }
                c.fillStyle = mute;
                c.font = "11px '" + Theme.fontSans + "'";
                c.fillText(i18n.t1("tour.fig.beam"), x1 + 12, 20);
                c.fillText(i18n.t1("tour.fig.wheel"), x1 + 12, 42);
                c.fillText(i18n.t1("tour.fig.shield"), x1 + 12, 56);
                c.fillText(i18n.t1("tour.fig.depth1"), x1 + 12, sy + 34);
                c.fillText(i18n.t1("tour.fig.depth2"), x1 + 12, sy + 50);
            } else {
                // 2 枚：h が小さい・h が大きい
                for (var pnl = 0; pnl < 2; pnl++) {
                    var px0 = pnl === 0 ? 4 : w / 2 + 4, pw = w / 2 - 12, top = 26, t = 52, hh = pnl === 0 ? 7 : 15;
                    var cxp = px0 + pw / 2;
                    // 損傷層（斜線）
                    c.save();
                    c.beginPath(); c.rect(px0, top, pw, t); c.clip();
                    c.strokeStyle = hatch;
                    for (var q = -t; q < pw + t; q += 7) { c.beginPath(); c.moveTo(px0 + q, top); c.lineTo(px0 + q - t, top + t); c.stroke(); }
                    c.restore();
                    c.strokeStyle = ink;
                    c.beginPath(); c.moveTo(px0, top); c.lineTo(px0 + pw, top); c.stroke();
                    c.strokeStyle = mute;
                    c.setLineDash([3, 3]);
                    c.beginPath(); c.moveTo(px0, top + t); c.lineTo(px0 + pw, top + t); c.stroke();
                    c.setLineDash([]);
                    // 塑性域（半径 5h の半円）
                    var rz = hh * 4.4;
                    c.strokeStyle = pnl === 0 ? acc : Theme.danger;
                    c.lineWidth = 1.6;
                    c.beginPath(); c.arc(cxp, top + hh * 0.2, rz, 0, Math.PI, false); c.stroke();
                    c.lineWidth = 1.2;
                    // 圧子（三角）
                    c.fillStyle = ink;
                    c.beginPath(); c.moveTo(cxp - 12, top - 18); c.lineTo(cxp + 12, top - 18); c.lineTo(cxp, top + hh * 0.6); c.closePath(); c.fill();
                    c.fillStyle = mute;
                    c.font = "11px '" + Theme.fontSans + "'";
                    var cap = (pnl === 0 ? i18n.t1("tour.fig.h_small") : i18n.t1("tour.fig.h_large")).split("\n");      // 長い文は 2 行（下の行が底）
                    for (var ci = 0; ci < cap.length; ci++) c.fillText(cap[ci], px0, h - 6 - (cap.length - 1 - ci) * 13);
                    c.fillText(i18n.t1("tour.fig.layer"), px0 + 2, top + t - 5);
                    c.fillStyle = pnl === 0 ? acc : Theme.danger;
                    var zt = i18n.t1("tour.fig.zone");
                    c.fillText(zt, Math.min(px0 + pw - 86, px0 + pw - 2 - c.measureText(zt).width), top + t + 16);
                }
            }
        }
    }
}
