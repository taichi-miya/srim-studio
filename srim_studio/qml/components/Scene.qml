import QtQuick
import Theme

// 準備の模式図。左上の小さな模式図（compact）と、3 計算の大きな分割の図を 1 つの部品で兼ねる。
// stage 0＝材料なし（点線の空の箱）／1＝材料（層、深さは下向き）／2＝ビームが真上から（入射角 angle）＋止まる深さ／3＝並列数 n の列に分かれる。
// ビームは矢ではなく「飛跡の束」（細い線の束）。束の線の本数は全体で一定で、列に分けると 1 列の本数が減り、列ごとの束が細くなる
// （同じイオンを分けている、と目で読める。チュートリアルを見ての修正点 52）。発光・ぼかしは使わない。
// n は実数。並列数を変えると n が 220 ms（OutCubic）で補間され、列の区切りと束が横へ滑る（動きを減らす設定では補間しない）。
// 数（束の横のイオン数・合算の文）は補間せず、値が決まった瞬間に切り替える。
// slotTypes があれば（ディグレーダー付きのバッチ、大きいときだけ）、列は「種類ごとのジョブ」：列ごとに前に置く箔（材料と厚さ）か穴か遮蔽を描き、
// 束の線の本数はその種類のスロットの割合に比例させる（修正点 53）。
// running のあいだは、列ごとの進み（laneDone：0〜1）だけ、止まる深さのあたりにイオンの点が積もっていく（待ちを作業そのものの絵で見せる）。
// あわせて BeamFlow を重ね、青いイオンの点が束を下って試料へ入り続ける（数が変わらなくても止まって見えない。大きい絵だけ）。
// 層の面は text の透明度で「密度が高いほど濃い灰色」。5 g/cm³ を超える層だけ斜線を重ねる。強調色はビームと止まる深さだけ。
Item {
    id: root
    property int stage: 3
    property real n: 4
    property bool animate: true
    property bool compact: true
    property var layers: []                 // [{ "formula", "thickness"（µm）, "density" }]
    property real rp: -1                    // 止まる深さ（µm）。分からなければ -1
    property real drp: 0
    property real angle: 0                  // 入射角（度）。0 ＝真上から
    property string beamLabel: ""
    property bool showLaneLabels: false
    property int totalIons: 0
    property int rounds: 1                  // 1 列あたりの回数（巡）。深さに見えないよう、列の下の刻みで示す
    property int chunks: 0                  // チャンクの数（0 なら n × rounds）
    property int perChunk: 0                // 1 チャンクのイオン数（0 なら出さない）
    property var laneIons: []               // 列ごとのイオン数（スケジューラの計画）。空なら totalIons ÷ n
    property var laneDone: []               // 列ごとの進み（0〜1）。running のときだけ点が積もる
    property bool running: false
    property bool undecided: false          // 並列数がまだ決まっていない（おまかせで、実行の前の見積もりで決まる）。分けない束で描き、合算の文で言う
    property var wheel: []                  // ディグレーダーのスロットの種類の並び（open／foil／shield）。空ならホイールなし
    // ディグレーダーの種類ごとの列：[{ "label", "kind"（open／foil／shield）, "thicknessUm", "density", "share"（0〜1）, "ions", "details"（文字列の配列）}]
    property var slotTypes: []
    readonly property bool byType: !compact && stage >= 3 && slotTypes.length > 0
    readonly property bool hasWheel: stage >= 2 && wheel.length > 0 && !byType

    Behavior on n {
        enabled: root.animate && !Theme.reduceMotion
        NumberAnimation { duration: Theme.durMid; easing.type: Theme.easing }
    }

    readonly property var shown: layers.length ? layers : [{ "formula": "", "thickness": 1, "density": 0 }]
    readonly property real total: { var t = 0; for (var i = 0; i < shown.length; i++) t += Math.max(0, shown[i].thickness); return t > 0 ? t : 1 }
    readonly property int rulerW: compact ? 0 : 48
    readonly property int sideRoom: compact ? 4 : 150
    readonly property int topRoom: stage >= 2 ? (compact ? (hasWheel ? 50 : 34) : (hasWheel || byType ? 128 : 96)) : (compact ? 10 : 24)
    readonly property int bottomRoom: compact ? 4 : (showLaneLabels ? (byType ? 116 : 76) : 24)
    readonly property real dxr: 0.22
    readonly property real dyr: compact ? 0.12 : 0.08
    readonly property real bw: Math.max(40, (width - rulerW - sideRoom) / (1 + dxr))
    readonly property real ddx: bw * dxr
    readonly property real ddy: bw * dyr
    readonly property real bx: rulerW
    readonly property real by: topRoom + ddy
    readonly property real bh: Math.max(40, height - by - bottomRoom)
    readonly property real gapW: compact ? 1.5 : 4
    readonly property real nn: byType ? slotTypes.length : (stage >= 3 ? Math.max(1, n) : 1)
    readonly property int nInt: Math.ceil(nn - 0.001)
    readonly property real tanA: Math.tan(Math.max(-60, Math.min(60, angle)) * Math.PI / 180)
    readonly property bool rpKnown: rp >= 0 && rp <= total * 1.5
    // ビームの縦の段：上端（源）→ 分かれ始め（ys0）→ 分かれ終わり（ys1）→ 試料の表面（by）。箔は ys1 と表面の間
    readonly property real beamTop: compact ? 6 : 30
    readonly property real ys0: beamTop + (by - beamTop) * (byType ? 0.22 : 0.30)
    readonly property real ys1: beamTop + (by - beamTop) * (byType ? 0.48 : 0.64)
    readonly property real laneW: bw / nn
    readonly property real trunkW: compact ? bw * 0.26 : Math.min(bw * 0.3, 96)
    function bandW(i) { return Math.min(root.trunkW, root.laneW * (root.compact ? 0.62 : 0.5)) }
    function laneX(i) { return bx + bw * (i + 0.5) / nn }
    // 束の線の本数（全体で一定。列より少なくはしない）
    readonly property int strands: Math.max(compact ? 9 : 24, nInt)

    function depthY(um) { return by + bh * Math.min(um, total) / total }
    function laneAlpha(i) { return byType ? 1 : Math.max(0, Math.min(1, nn - i)) }
    function thousands(v) { return String(v).replace(/\B(?=(\d{3})+(?!\d))/g, ",") }
    function ionsOf(i) {
        if (byType) return slotTypes[i] && slotTypes[i].ions !== undefined ? slotTypes[i].ions : 0;
        if (laneIons.length > i) return laneIons[i];
        var k = Math.max(1, Math.round(n));
        return Math.floor(totalIons / k) + (i < totalIons % k ? 1 : 0);
    }
    function fmt(v) { return Number(v).toPrecision(3).replace(/\.?0+$/, "") }
    // 線 j が入る列（全体で一定の本数を、列に順に配る。ディグレーダーはスロットの割合で配る）
    function laneOf(j) {
        if (!byType) return Math.min(nInt - 1, Math.floor((j + 0.5) * nn / strands));
        var acc = 0, tot = 0;
        for (var i = 0; i < slotTypes.length; i++) tot += Math.max(0, slotTypes[i].share || 0);
        if (tot <= 0) return Math.min(nInt - 1, Math.floor((j + 0.5) * nn / strands));
        for (var k = 0; k < slotTypes.length; k++) {
            acc += Math.max(0, slotTypes[k].share || 0) / tot;
            if ((j + 0.5) / strands <= acc + 1e-9) return k;
        }
        return slotTypes.length - 1;
    }
    // 決まった乱れ（毎回同じ絵にする）
    function jitter(a, b) { var s = Math.sin(a * 12.9898 + b * 78.233) * 43758.5453; return s - Math.floor(s) }

    onNChanged: cv.requestPaint()
    onStageChanged: cv.requestPaint()
    onWidthChanged: cv.requestPaint()
    onHeightChanged: cv.requestPaint()
    onLayersChanged: cv.requestPaint()
    onRpChanged: cv.requestPaint()
    onDrpChanged: cv.requestPaint()
    onAngleChanged: cv.requestPaint()
    onWheelChanged: cv.requestPaint()
    onSlotTypesChanged: cv.requestPaint()
    onLaneDoneChanged: cv.requestPaint()
    onRunningChanged: cv.requestPaint()
    onCompactChanged: cv.requestPaint()

    Canvas {
        id: cv
        objectName: "sceneCanvas"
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
            function fillA(a) { return Theme.alpha(ink, a) }
            function layerA(rho) { return Math.min(0.19, 0.03 + 0.032 * rho) }
            function box() {
                c.beginPath();
                c.rect(bx, by, bw, bh);
                c.moveTo(bx, by); c.lineTo(bx + dx, by - dy); c.lineTo(bx + bw + dx, by - dy); c.lineTo(bx + bw + dx, by - dy + bh); c.lineTo(bx + bw, by + bh);
                c.moveTo(bx + bw, by); c.lineTo(bx + bw + dx, by - dy);
            }
            function hatch(x0, y0, w, h, step, a) {
                c.save();
                c.beginPath(); c.rect(x0, y0, w, h); c.clip();
                c.strokeStyle = fillA(a); c.lineWidth = 1;
                c.beginPath();
                for (var k = x0 - h; k < x0 + w + h; k += step) { c.moveTo(k, y0 + h); c.lineTo(k + h, y0); }
                c.stroke();
                c.restore();
            }
            if (root.stage <= 0) {     // 材料を選ぶ前：点線の空の箱
                c.strokeStyle = Theme.alpha(muted, 0.7);
                c.lineWidth = 1;
                c.setLineDash([4, 3]);
                box();
                c.stroke();
                return;
            }

            // 層：前の面と右の面
            var y0 = by;
            for (var i = 0; i < root.shown.length; i++) {
                var L = root.shown[i];
                var h = bh * Math.max(0, L.thickness) / root.total;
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

            // 止まる深さ（帯と線）
            if (root.stage >= 2 && root.rpKnown) {
                var yr = root.depthY(root.rp), yb = Math.max(1, bh * root.drp / root.total);
                c.fillStyle = Theme.alpha(acc, Theme.dark ? 0.16 : 0.10);
                c.fillRect(bx, yr - yb, bw, 2 * yb);
                c.beginPath(); c.moveTo(bx + bw, yr - yb); c.lineTo(bx + bw + dx, yr - yb - dy); c.lineTo(bx + bw + dx, yr + yb - dy); c.lineTo(bx + bw, yr + yb); c.closePath(); c.fill();
                c.strokeStyle = acc; c.lineWidth = root.compact ? 1 : 1.5;
                c.beginPath(); c.moveTo(bx, yr); c.lineTo(bx + bw, yr); c.lineTo(bx + bw + dx, yr - dy); c.stroke();
            }

            // 列の区切り（並列数 n、ディグレーダーは種類の数）：前の面と上の面に地の色の細い隙間。区切り i は x ＝ 幅 × i ÷ n
            if (root.stage >= 3) {
                for (var j = 1; j < root.nInt; j++) {
                    var a = root.laneAlpha(j);
                    var x = bx + bw * j / root.nn;
                    c.strokeStyle = Theme.alpha(gap, a);
                    c.lineWidth = root.gapW;
                    c.beginPath(); c.moveTo(x + dx, by - dy - 0.5); c.lineTo(x, by); c.lineTo(x, by + bh + 0.5); c.stroke();
                }
            }

            // 輪郭と層の境目
            c.strokeStyle = Theme.alpha(muted, 0.75);
            c.lineWidth = 1;
            box();
            c.stroke();
            var yy = by;
            c.strokeStyle = Theme.alpha(muted, 0.6);
            c.beginPath();
            for (var q = 0; q < root.shown.length - 1; q++) {
                yy += bh * Math.max(0, root.shown[q].thickness) / root.total;
                c.moveTo(bx, yy); c.lineTo(bx + bw, yy); c.lineTo(bx + bw + dx, yy - dy);
            }
            c.stroke();

            // ディグレーダー（列に分けないとき）：ビームと試料の間の円盤（斜めから見た楕円）。スロットを種類の塗りで（穴＝白抜き・箔＝灰・遮蔽＝濃い灰）
            if (root.hasWheel) {
                var wn = root.wheel.length, wcx = bx + bw * 0.5, wrx = bw * (root.compact ? 0.40 : 0.30), wry = wrx * 0.2;
                var wcy = (root.compact ? 8 : 30) + (by - dy - (root.compact ? 8 : 30)) * 0.42;
                for (var w = 0; w < wn; w++) {
                    var k0 = -Math.PI / 2 + (w - 0.5) * 2 * Math.PI / wn, k1 = k0 + 2 * Math.PI / wn;
                    var kind = root.wheel[w];
                    c.save(); c.translate(wcx, wcy); c.scale(1, wry / wrx);
                    c.beginPath(); c.arc(0, 0, wrx, k0, k1, false); c.arc(0, 0, wrx * 0.5, k1, k0, true); c.closePath();
                    c.restore();
                    c.fillStyle = kind === "shield" ? fillA(0.38) : kind === "foil" ? fillA(0.16) : kind === "open" ? Theme.alpha(gap, 1) : fillA(0.04);
                    c.fill();
                    c.strokeStyle = Theme.alpha(muted, 0.7); c.lineWidth = 0.75; c.stroke();
                }
            }

            if (root.stage < 2) return;
            // ビーム：飛跡の束（入射角で傾く。横と深さは同じ縮尺）。源から 1 本の束 → ys0〜ys1 で列へ分かれる → 列ごとの細い束が表面へ
            var t = root.tanA, top = root.beamTop, hit = by;
            var split = root.stage >= 3;
            var cx = bx + bw * 0.5;
            var S = root.strands;
            var endY = root.rpKnown ? root.depthY(root.rp) : by + bh * 0.25;
            var spreadY = root.rpKnown ? Math.max(2, bh * root.drp / root.total) : 0;
            function sx(x0, y) { return x0 - t * (hit - y) }
            // 列ごとの線の数と、列の中での順番
            var laneOfS = [], count = [], rank = [];
            for (var s = 0; s < S; s++) {
                var li = split ? root.laneOf(s) : 0;
                laneOfS.push(li);
                count[li] = (count[li] || 0) + 1;
            }
            var seen = [];
            for (var s2 = 0; s2 < S; s2++) { var l2 = laneOfS[s2]; seen[l2] = (seen[l2] || 0); rank.push(seen[l2]); seen[l2]++ }
            // 箔（ディグレーダーの列）：ys1 と表面の間の板
            var slabTop = root.ys1 + (hit - root.ys1) * 0.30, slabH = Math.max(6, (hit - root.ys1) * 0.22);
            if (root.byType) {
                for (var u = 0; u < root.slotTypes.length; u++) {
                    var st = root.slotTypes[u], lx0 = bx + bw * u / root.nn + 6, lw = bw / root.nn - 12;
                    if (st.kind === "open") {
                        c.strokeStyle = Theme.alpha(muted, 0.7); c.lineWidth = 1; c.setLineDash([3, 3]);
                        c.strokeRect(lx0, slabTop, lw, slabH); c.setLineDash([]);
                    } else {
                        c.fillStyle = fillA(st.kind === "shield" ? 0.30 : layerA(st.density || 2.7) + 0.06);
                        c.fillRect(lx0, slabTop, lw, slabH);
                        if (st.kind === "shield" || (st.density || 0) > 5) hatch(lx0, slabTop, lw, slabH, 5, 0.34);
                        c.strokeStyle = Theme.alpha(muted, 0.8); c.lineWidth = 1; c.strokeRect(lx0, slabTop, lw, slabH);
                    }
                }
            }
            c.lineWidth = root.compact ? 1 : 1.25;
            for (var j2 = 0; j2 < S; j2++) {
                var ln = laneOfS[j2], cnt = count[ln] || 1;
                var la = split ? root.laneAlpha(ln) : 1;
                if (la <= 0) continue;
                var xt = cx + ((j2 + 0.5) / S - 0.5) * root.trunkW;
                var lc = split ? root.laneX(ln) : cx;
                var bwid = split ? root.bandW(ln) : root.trunkW;
                var xl = cnt > 1 ? lc + ((rank[j2] + 0.5) / cnt - 0.5) * bwid : lc;
                var kindT = root.byType ? root.slotTypes[ln].kind : "";
                c.strokeStyle = Theme.alpha(acc, 0.62 * la);
                c.beginPath();
                c.moveTo(sx(xt, top), top);
                if (split) {
                    var ym = (root.ys0 + root.ys1) / 2;
                    c.lineTo(sx(xt, root.ys0), root.ys0);
                    c.bezierCurveTo(sx(xt, ym), ym, sx(xl, ym), ym, sx(xl, root.ys1), root.ys1);
                }
                if (kindT === "shield") {        // 遮蔽：板で止まる（試料に届かない）
                    c.lineTo(sx(xl, slabTop), slabTop);
                    c.stroke();
                    continue;
                }
                if (root.byType && kindT === "foil") {     // 箔を抜けたあとは薄く（減速した）
                    c.lineTo(sx(xl, slabTop), slabTop);
                    c.stroke();
                    c.strokeStyle = Theme.alpha(acc, 0.34 * la);
                    c.beginPath();
                    c.moveTo(sx(xl, slabTop + slabH), slabTop + slabH);
                }
                c.lineTo(xl, hit);
                c.stroke();
                // 試料の中：止まる深さまで（分からなければ浅いところで点線）。止まる位置は少し散らす
                var dz = (root.jitter(j2, ln) - 0.5) * 2 * spreadY;
                var ex = xl + t * (endY - hit) + (root.jitter(ln, j2 + 7) - 0.5) * bwid * 0.8;
                c.strokeStyle = Theme.alpha(acc, (root.rpKnown ? 0.30 : 0.22) * la);
                c.lineWidth = 1;
                if (!root.rpKnown) c.setLineDash([3, 3]);
                c.beginPath(); c.moveTo(xl, hit + 1); c.lineTo(ex, endY + dz); c.stroke();
                c.setLineDash([]);
                c.lineWidth = root.compact ? 1 : 1.25;
            }

            // 実行中：列ごとに、終わったイオンの分だけ止まる深さのあたりに点が積もる（列の進み laneDone）
            if (root.stage >= 3 && !root.compact && root.laneDone.length > 0) {
                c.fillStyle = Theme.alpha(acc, 0.75);
                var maxDots = Math.max(6, Math.min(40, Math.floor(root.laneW / 5) * 3));
                for (var p = 0; p < root.nInt && p < root.laneDone.length; p++) {
                    if (root.byType && root.slotTypes[p] && root.slotTypes[p].kind === "shield") continue;
                    var nd = Math.round(Math.max(0, Math.min(1, root.laneDone[p])) * maxDots);
                    var pc = root.laneX(p), pw = Math.min(root.laneW * 0.7, 80);
                    for (var dI = 0; dI < nd; dI++) {
                        var px = pc + t * (endY - hit) + (root.jitter(p + 3, dI) - 0.5) * pw;
                        var py = endY + (root.jitter(dI, p + 11) - 0.5) * 2 * Math.max(3, spreadY);
                        c.beginPath(); c.arc(px, py, 1.6, 0, 2 * Math.PI); c.fill();
                    }
                }
            }

            // 深さの目盛り（大きいときだけ）
            if (!root.compact) {
                c.strokeStyle = muted; c.lineWidth = 1;
                c.beginPath();
                c.moveTo(bx - 10, by); c.lineTo(bx - 10, by + bh);
                var stepUm = root.tickStep;
                for (var tk = 0; tk <= root.total + 1e-9; tk += stepUm / 2) {
                    var ty = root.depthY(tk);
                    var major = Math.abs(tk / stepUm - Math.round(tk / stepUm)) < 0.01;
                    c.moveTo(bx - 10, ty); c.lineTo(bx - (major ? 16 : 13), ty);
                }
                c.stroke();
            }
        }
    }

    BeamFlow {       // 実行中の流れ（Canvas は描き直さず、軽い点だけを動かす）
        objectName: "sceneFlow"
        anchors.fill: parent
        scene: root
        running: root.running && root.stage >= 3 && !root.compact
    }

    MixedText {
        objectName: "sceneWheelLabel"
        visible: root.hasWheel && !root.compact
        x: root.byType ? root.bx + root.bw + root.ddx + 14 : root.bx + root.bw * 0.80 + 10
        y: root.byType ? root.ys1 + (root.by - root.ys1) * 0.30 : 30 + (root.by - root.ddy - 30) * 0.42 - height / 2
        text: root.byType ? i18n.t1("calc.scene.wheel_type") : i18n.tn("calc.scene.wheel_slots", root.wheel.length, {})
        role: "caption"; muted: true
        maxWidth: root.byType ? root.sideRoom - 20 : 0
    }

    // 層の名前の位置：層の上端の高さから。薄い層で重なるときは、前の名前の下へずらす（1 つ 40 px）
    readonly property var labelY: {
        var out = [], acc = 0, prev = -1e9;
        for (var i = 0; i < layers.length; i++) {
            var y = depthY(acc) - ddy + 6;
            y = Math.max(y, prev + 40);
            out.push(y);
            prev = y;
            acc += layers[i].thickness;
        }
        return out;
    }
    readonly property real tickStep: { var raw = total / 4, p = Math.pow(10, Math.floor(Math.log(raw) / Math.LN10)), m = raw / p; return (m >= 5 ? 5 : m >= 2 ? 2 : 1) * p }

    // 文字（Canvas の中には書かない）
    Repeater {   // 深さの数字
        model: root.compact ? 0 : Math.floor(root.total / root.tickStep + 1e-6) + 1
        UiText {
            required property int index
            text: root.fmt(index * root.tickStep)
            role: "caption"; muted: true; numeric: true
            x: root.bx - 20 - width
            y: root.depthY(index * root.tickStep) - height / 2
        }
    }
    UiText { visible: !root.compact; text: "µm"; role: "caption"; muted: true; x: root.bx - 20 - width; y: root.by + root.bh + 6 }

    MixedText {   // ビームの名前（大きいときだけ）
        visible: root.stage >= 2 && !root.compact && root.beamLabel !== ""
        text: i18n.t(Math.abs(root.angle) < 0.01 ? "calc.scene.beam_angle_normal" : "calc.scene.beam_angle", { label: root.beamLabel, angle: String(root.fmt(root.angle)) })
        role: "bodyStrong"
        x: root.bx; y: 0
        color: Theme.accent
    }
    // 束の横：全部のイオン数（分かれる前の束の右）
    MixedText {
        objectName: "sceneIons"
        visible: root.stage >= 2 && !root.compact && root.totalIons > 0
        x: root.bx + root.bw * 0.5 + root.trunkW / 2 - root.tanA * (root.by - (root.beamTop + root.ys0) / 2) + 10
        y: (root.beamTop + root.ys0) / 2 - height / 2
        text: i18n.tn(root.byType ? "calc.scene.ions_by_type" : "calc.scene.ions", root.totalIons, { total: root.thousands(root.totalIons) })
        role: "body"; medium: true
    }
    // 分かれた束の横：1 列のイオン数（列が十分広いとき）。狭いときは束の右にまとめて 1 行
    readonly property bool laneRoom: laneW >= 76
    Repeater {
        model: (root.showLaneLabels && root.stage >= 3 && root.laneRoom && !root.byType && root.nn > 1.001) ? root.nInt : 0
        MixedText {
            required property int index
            objectName: "sceneLaneIons." + index
            opacity: root.laneAlpha(index)
            x: root.laneX(index) + root.bandW(index) / 2 + 4 - root.tanA * (root.by - (root.ys1 + root.by) / 2)
            y: (root.ys1 + root.by) / 2 - height / 2 - 4
            text: root.thousands(root.ionsOf(index))
            role: "caption"; medium: true
            maxWidth: root.laneW / 2 + 6
        }
    }
    MixedText {
        objectName: "sceneLaneIonsAll"
        visible: root.showLaneLabels && root.stage >= 3 && !root.laneRoom && !root.byType && root.nInt > 1
        // 束の右（全部のイオン数の下）：列が狭くて束の横に書けないとき
        x: root.bx + root.bw * 0.5 + root.trunkW / 2 - root.tanA * (root.by - (root.beamTop + root.ys0) / 2) + 10
        y: (root.beamTop + root.ys0) / 2 + 12
        text: i18n.tn("calc.scene.lane_ions", Math.max(1, Math.round(root.n)), { ions: root.thousands(root.ionsOf(0)) })
        role: "caption"; medium: true
        maxWidth: root.width - x
    }
    // ディグレーダーの列：列の下に、前に置く物（箔の材料と厚さ・穴・遮蔽）とスロット・重み（束と重ならないよう試料の下）
    Repeater {
        model: root.byType ? root.slotTypes : []
        Column {
            required property var modelData
            required property int index
            objectName: "sceneSlot." + index
            x: root.bx + root.bw * index / root.nn + 4
            y: root.by + root.bh + 8
            width: root.bw / root.nn - 8
            spacing: 0
            MixedText { text: modelData.label; role: "caption"; medium: true; maxWidth: parent.width }
            Repeater {
                model: modelData.details || []
                MixedText { required property var modelData; text: modelData; role: "caption"; muted: true; maxWidth: parent ? parent.width : 0 }
            }
        }
    }
    Column {   // 止まる深さ
        visible: !root.compact && root.stage >= 2 && root.rpKnown
        x: root.bx + root.bw + root.ddx + 14
        y: root.depthY(Math.max(0, root.rp)) - root.ddy + 8
        MixedText { text: i18n.t1("calc.scene.stop_depth"); role: "caption"; color: Theme.accent }
        MixedText { text: "R_p " + root.rp.toFixed(2) + " ± " + root.drp.toFixed(2) + " µm"; role: "body"; medium: true; color: Theme.accent; underscores: true }
    }
    // 層の名前（大きいときだけ。右の面の外に引き出す）
    Repeater {
        model: root.compact ? [] : root.layers
        Column {
            required property var modelData
            required property int index
            x: root.bx + root.bw + root.ddx + 14
            y: root.labelY[index] !== undefined ? root.labelY[index] : 0
            spacing: 0
            MixedText { text: modelData.name || modelData.formula; role: "body"; medium: true; maxWidth: root.sideRoom - 20 }
            MixedText { text: root.fmt(modelData.thickness) + " µm　" + root.fmt(modelData.density) + " g/cm³"; role: "caption"; muted: true }
        }
    }

    // 合算の括弧：全部の列が 1 つの結果にまとまる
    Item {
        visible: root.showLaneLabels && root.stage >= 3
        x: root.bx; y: root.by + root.bh + (root.byType ? 72 : 40)
        width: root.bw; height: 40
        Rectangle { width: 1; height: 6; color: Theme.textMuted }
        Rectangle { x: parent.width - 1; width: 1; height: 6; color: Theme.textMuted }
        Rectangle { y: 6; width: parent.width; height: 1; color: Theme.textMuted }
        Rectangle { x: parent.width / 2; y: 6; width: 1; height: 6; color: Theme.textMuted }
        MixedText {
            objectName: "sceneSum"
            anchors.horizontalCenter: parent.horizontalCenter; y: 16
            readonly property int k: Math.max(1, Math.round(root.n))
            readonly property int nChunks: root.chunks > 0 ? root.chunks : k * root.rounds
            text: root.undecided ? i18n.tn("calc.scene.sum_undecided", root.totalIons, { total: root.thousands(root.totalIons) })
                  : root.byType ? i18n.t1("calc.scene.sum_by_type")
                  : root.perChunk > 0 && nChunks > 1 ? i18n.tn("calc.scene.sum_chunks_per", nChunks, { per: root.thousands(root.perChunk), total: root.thousands(root.totalIons) })
                  : i18n.tn("calc.scene.sum_chunks", nChunks, { total: root.thousands(root.totalIons) })
            role: "caption"
            maxWidth: root.width - root.bx
        }
    }

    // 列の下：回数の刻み（縦に積まない）
    Repeater {
        model: (root.showLaneLabels && root.stage >= 3 && !root.byType) ? root.nInt : 0
        Item {
            required property int index
            x: root.bx + root.bw * index / root.nn
            y: root.by + root.bh + 8
            width: root.bw / root.nn
            height: 24
            opacity: root.laneAlpha(index)
            Row {
                anchors.horizontalCenter: parent.horizontalCenter
                spacing: 2
                Repeater {
                    model: Math.min(root.rounds, 12)
                    Rectangle { width: Math.min(10, Math.max(3, (root.bw / root.nn - 12) / root.rounds - 2)); height: 3; radius: 1; color: Theme.textMuted }
                }
            }
        }
    }
}
