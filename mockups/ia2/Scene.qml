import QtQuick
import Theme
import components

// 準備の模式図。1 つの部品で、左上の小さな模式図（compact）と計算の画面の大きな分割図を兼ねる。
// stage 1＝材料（層、深さは下向き）／2＝ビームが真上から来る（0°）＋止まる深さ／3＝並列数 n の列に分かれる。
// n は実数。並列数を変えると n が 220 ms（OutCubic）で補間され、区切りが横へ滑り、新しい区切りは右端から薄く現れる。
// 層の面は text の透明度で「密度が高いほど濃い」。5 g/cm³ を超える層だけ斜線の模様を重ねる。強調色はビームと止まる深さだけ。
Item {
    id: root
    property int stage: 3
    property real n: 4
    property bool animate: true
    property bool compact: true
    property var layers: [ { "name": "8YSZ", "thick": 0.6, "density": 5.97 }, { "name": "SiO2", "thick": 2.4, "density": 2.65 } ]
    property real rp: 1.70
    property real drp: 0.17
    property string beamLabel: "3 MeV Si"
    property bool showLaneLabels: false
    property int totalIons: 30000
    property int rounds: 2

    Behavior on n { enabled: root.animate; NumberAnimation { duration: Theme.durMid; easing.type: Theme.easing } }

    readonly property real total: { var t = 0; for (var i = 0; i < layers.length; i++) t += layers[i].thick; return t }
    readonly property int rulerW: compact ? 0 : 48
    readonly property int sideRoom: compact ? 4 : 140
    readonly property int topRoom: stage >= 2 ? (compact ? 34 : 64) : (compact ? 10 : 24)
    readonly property int bottomRoom: compact ? 4 : (showLaneLabels ? 84 : 24)
    readonly property real dxr: 0.22
    readonly property real dyr: compact ? 0.12 : 0.08
    readonly property real bw: (width - rulerW - sideRoom) / (1 + dxr)
    readonly property real ddx: bw * dxr
    readonly property real ddy: bw * dyr
    readonly property real bx: rulerW
    readonly property real by: topRoom + ddy
    readonly property real bh: Math.max(40, height - by - bottomRoom)
    readonly property real gapW: compact ? 1.5 : 4
    readonly property int nInt: Math.ceil(n - 0.001)

    function depthY(um) { return by + bh * um / total }
    function laneCenter(i) { return bx + bw * (i + 0.5) / n }
    function laneAlpha(i) { return Math.max(0, Math.min(1, n - i)) }
    function thousands(v) { return String(v).replace(/\B(?=(\d{3})+(?!\d))/g, ",") }

    onNChanged: cv.requestPaint()
    onStageChanged: cv.requestPaint()
    onWidthChanged: cv.requestPaint()
    onHeightChanged: cv.requestPaint()

    Canvas {
        id: cv
        anchors.fill: parent
        property color ink: Theme.text
        property color muted: Theme.textMuted
        property color acc: Theme.accent
        property color gap: Theme.surface
        onInkChanged: requestPaint()
        onAccChanged: requestPaint()
        onGapChanged: requestPaint()
        onPaint: {
            var c = getContext("2d");
            c.reset();
            var bx = root.bx, by = root.by, bw = root.bw, bh = root.bh, dx = root.ddx, dy = root.ddy;
            function fillA(a) { return Qt.rgba(ink.r, ink.g, ink.b, a) }
            function layerA(rho) { return Math.min(0.19, 0.03 + 0.032 * rho) }

            // 層：前の面と右の面
            var y0 = by;
            for (var i = 0; i < root.layers.length; i++) {
                var L = root.layers[i];
                var h = bh * L.thick / root.total;
                c.fillStyle = fillA(layerA(L.density));
                c.fillRect(bx, y0, bw, h);
                c.fillStyle = fillA(layerA(L.density) + 0.05);
                c.beginPath(); c.moveTo(bx + bw, y0); c.lineTo(bx + bw + dx, y0 - dy); c.lineTo(bx + bw + dx, y0 - dy + h); c.lineTo(bx + bw, y0 + h); c.closePath(); c.fill();
                if (L.density > 5) {   // 重い層だけ斜線
                    c.save();
                    c.beginPath(); c.rect(bx, y0, bw, h);
                    c.moveTo(bx + bw, y0); c.lineTo(bx + bw + dx, y0 - dy); c.lineTo(bx + bw + dx, y0 - dy + h); c.lineTo(bx + bw, y0 + h); c.closePath();
                    c.clip();
                    c.strokeStyle = fillA(root.compact ? 0.30 : 0.26);
                    c.lineWidth = 1;
                    var step = root.compact ? 4 : 7;
                    c.beginPath();
                    for (var k = bx - h - dy; k < bx + bw + dx + h; k += step) { c.moveTo(k, y0 + h); c.lineTo(k + h + dy, y0 - dy); }
                    c.stroke();
                    c.restore();
                }
                y0 += h;
            }
            // 上の面
            c.fillStyle = fillA(0.035);
            c.beginPath(); c.moveTo(bx, by); c.lineTo(bx + dx, by - dy); c.lineTo(bx + bw + dx, by - dy); c.lineTo(bx + bw, by); c.closePath(); c.fill();

            // 止まる深さ（帯と線）：前の面と右の面
            if (root.stage >= 2) {
                var yr = root.depthY(root.rp), yb = bh * root.drp / root.total;
                c.fillStyle = Qt.rgba(acc.r, acc.g, acc.b, Theme.dark ? 0.16 : 0.10);
                c.fillRect(bx, yr - yb, bw, 2 * yb);
                c.beginPath(); c.moveTo(bx + bw, yr - yb); c.lineTo(bx + bw + dx, yr - yb - dy); c.lineTo(bx + bw + dx, yr + yb - dy); c.lineTo(bx + bw, yr + yb); c.closePath(); c.fill();
                c.strokeStyle = acc; c.lineWidth = root.compact ? 1 : 1.5;
                c.beginPath(); c.moveTo(bx, yr); c.lineTo(bx + bw, yr); c.lineTo(bx + bw + dx, yr - dy); c.stroke();
            }

            // 列の区切り（並列数 n）：前の面と上の面に地の色の細い隙間
            var nn = root.stage >= 3 ? root.n : 1;
            if (root.stage >= 3) {
                for (var j = 1; j < Math.ceil(nn - 0.001); j++) {
                    var a = Math.max(0, Math.min(1, nn - j));
                    var x = bx + bw * j / nn;
                    c.strokeStyle = Qt.rgba(gap.r, gap.g, gap.b, a);
                    c.lineWidth = root.gapW;
                    c.beginPath(); c.moveTo(x + dx, by - dy - 0.5); c.lineTo(x, by); c.lineTo(x, by + bh + 0.5); c.stroke();
                }
            }

            // 輪郭
            c.strokeStyle = Qt.rgba(muted.r, muted.g, muted.b, 0.75);
            c.lineWidth = 1;
            c.beginPath();
            c.rect(bx, by, bw, bh);
            c.moveTo(bx, by); c.lineTo(bx + dx, by - dy); c.lineTo(bx + bw + dx, by - dy); c.lineTo(bx + bw + dx, by - dy + bh); c.lineTo(bx + bw, by + bh);
            c.moveTo(bx + bw, by); c.lineTo(bx + bw + dx, by - dy);
            c.stroke();
            // 層の境目
            var yy = by;
            c.strokeStyle = Qt.rgba(muted.r, muted.g, muted.b, 0.6);
            c.beginPath();
            for (var q = 0; q < root.layers.length - 1; q++) {
                yy += bh * root.layers[q].thick / root.total;
                c.moveTo(bx, yy); c.lineTo(bx + bw, yy); c.lineTo(bx + bw + dx, yy - dy);
            }
            c.stroke();

            // ビーム：真上から（0°）。列ごとに 1 本（分ける前は 5 本の束）。上の面の奥行きの中ほどに当たり、点線で止まる深さまで
            if (root.stage >= 2) {
                var lanes = [];
                if (root.stage < 3) {
                    for (var m = 0; m < 5; m++) lanes.push({ x: bx + bw * (0.3 + 0.1 * m), a: 1 });
                } else {
                    for (var p = 0; p < Math.ceil(nn - 0.001); p++) lanes.push({ x: bx + bw * (p + 0.5) / nn, a: Math.max(0, Math.min(1, nn - p)) });
                }
                var top = root.compact ? 8 : 30;
                var hit = by;
                var endY = root.depthY(root.rp);
                var head = root.compact ? 4 : 7;
                for (var r = 0; r < lanes.length; r++) {
                    var lx = lanes[r].x;
                    c.strokeStyle = Qt.rgba(acc.r, acc.g, acc.b, lanes[r].a);
                    c.fillStyle = Qt.rgba(acc.r, acc.g, acc.b, lanes[r].a);
                    c.lineWidth = root.compact ? 1.25 : 1.75;
                    c.beginPath(); c.moveTo(lx, top); c.lineTo(lx, hit - head); c.stroke();
                    c.beginPath(); c.moveTo(lx, hit); c.lineTo(lx - head * 0.55, hit - head * 1.3); c.lineTo(lx + head * 0.55, hit - head * 1.3); c.closePath(); c.fill();
                    c.strokeStyle = Qt.rgba(acc.r, acc.g, acc.b, 0.45 * lanes[r].a);
                    c.lineWidth = 1;
                    c.setLineDash([3, 3]);
                    c.beginPath(); c.moveTo(lx, hit + 2); c.lineTo(lx, endY); c.stroke();
                    c.setLineDash([]);
                }
            }

            // 深さの目盛り（大きいときだけ）
            if (!root.compact) {
                c.strokeStyle = muted; c.lineWidth = 1;
                c.beginPath();
                c.moveTo(bx - 10, by); c.lineTo(bx - 10, by + bh);
                for (var t = 0; t <= root.total + 0.001; t += 0.5) {
                    var ty = root.depthY(t);
                    var major = Math.abs(t - Math.round(t)) < 0.01;
                    c.moveTo(bx - 10, ty); c.lineTo(bx - (major ? 16 : 13), ty);
                }
                c.stroke();
            }
        }
    }

    // 文字（Canvas の中には書かない）
    Repeater {   // 深さの数字
        model: root.compact ? 0 : Math.floor(root.total) + 1
        UiText {
            required property int index
            text: String(index)
            role: "caption"; muted: true; numeric: true
            x: root.bx - 20 - width
            y: root.depthY(index) - height / 2
        }
    }
    UiText { visible: !root.compact; text: "µm"; role: "caption"; muted: true; x: root.bx - 20 - width; y: root.by + root.bh + 6 }

    MixedText {   // ビームの名前（大きいときだけ）
        visible: root.stage >= 2 && !root.compact
        text: root.beamLabel + "　入射角 0°（真上から）"
        role: "bodyStrong"
        x: root.bx; y: 0
        color: Theme.accent
    }
    // 層の名前（大きいときだけ。右の面の外に引き出す）
    Repeater {
        model: root.compact ? [] : root.layers
        Column {
            required property var modelData
            required property int index
            readonly property real mid: { var t = 0; for (var i = 0; i < index; i++) t += root.layers[i].thick; return t }
            x: root.bx + root.bw + root.ddx + 14
            y: root.depthY(mid) - root.ddy + 6
            spacing: 0
            MixedText { text: modelData.name; role: "body"; medium: true; formulas: modelData.name !== "8YSZ" }
            MixedText { text: modelData.thick + " µm　" + modelData.density + " g/cm³"; role: "caption"; muted: true }
        }
    }
    Column {   // 止まる深さ
        visible: !root.compact && root.stage >= 2
        x: root.bx + root.bw + root.ddx + 14
        y: root.depthY(root.rp) - root.ddy + 8
        MixedText { text: "止まる深さ"; role: "caption"; color: Theme.accent }
        MixedText { text: "R_p " + root.rp.toFixed(2) + " ± " + root.drp.toFixed(2) + " µm"; role: "body"; medium: true; color: Theme.accent; underscores: true }
    }

    // 合算の括弧：全部の列が 1 つの結果にまとまる
    Item {
        visible: root.showLaneLabels && root.stage >= 3
        x: root.bx; y: root.by + root.bh + 40
        width: root.bw; height: 40
        Rectangle { width: 1; height: 6; color: Theme.textMuted }
        Rectangle { x: parent.width - 1; width: 1; height: 6; color: Theme.textMuted }
        Rectangle { y: 6; width: parent.width; height: 1; color: Theme.textMuted }
        Rectangle { x: parent.width / 2; y: 6; width: 1; height: 6; color: Theme.textMuted }
        MixedText {
            anchors.horizontalCenter: parent.horizontalCenter; y: 16
            text: Math.round(root.n) * root.rounds + " チャンクを 1 つの結果に合算（1 列 " + root.thousands(Math.round(root.totalIons / Math.max(1, Math.round(root.n)))) + " 個 × " + Math.round(root.n) + " 列 ＝ " + root.thousands(root.totalIons) + " 個）"
            role: "caption"
        }
    }

    // 列の下：1 列のイオン数と巡の数（巡は深さに見えないよう、縦に積まず「× 2 巡」と小さな刻みで書く）
    Repeater {
        model: (root.showLaneLabels && root.stage >= 3) ? root.nInt : 0
        Item {
            required property int index
            x: root.bx + root.bw * index / root.n
            y: root.by + root.bh + 8
            width: root.bw / root.n
            height: 48
            opacity: root.laneAlpha(index)
            Row {   // 巡の刻み
                anchors.horizontalCenter: parent.horizontalCenter
                spacing: 2
                Repeater {
                    model: root.rounds
                    Rectangle { width: Math.min(10, Math.max(3, (root.bw / root.n - 12) / root.rounds - 2)); height: 3; radius: 1; color: Theme.textMuted }
                }
            }
            UiText {
                anchors.horizontalCenter: parent.horizontalCenter
                y: 10
                visible: root.bw / root.n > 44
                text: root.thousands(Math.round(root.totalIons / Math.max(1, Math.round(root.n))))
                role: "caption"; numeric: true; muted: true
            }
        }
    }
}
