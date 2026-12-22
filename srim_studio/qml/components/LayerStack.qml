import QtQuick
import Theme

// 材料の断面図（横から見た図）。上からイオンが表面に入り、層が深さの順に帯で並ぶ。
// - 帯の高さは厚さに比例。ただし薄い層も読めるよう最低 minBand の高さを取り、深さの目盛りは層ごとの縮尺で正しく打つ。
// - 帯には化学式（下付き）・厚さ・密度を書く。選んだ層は強調色の枠。空の層は点線の枠と「材料をドラッグ／押して選ぶ」。
// - 左の「深さの目盛り」は 1・2・5 刻みで自動（0.1 µm の層でも 100 µm の層でも読める）。
// layers: [{ formula, thickness [µm], density [g/cm³]（無くてもよい）, empty（組成が無い層）}]
Item {
    id: root
    property var layers: [{ "formula": "SiO2", "thickness": 3.0, "density": 2.65 }]
    property int selectedLayer: -1
    property real total: 0                      // 使わない（層の厚さの合計から決める）。古い呼び出し元のために残す
    property string beamLabel: i18n.t1("material.stack.beam_default")
    property real beamAngle: 0                  // 入射角 [°]。矢を傾けて描く
    property bool showLabels: true              // false：帯の名前・境目の深さ・下の注記を出さない（小さく描くとき）
    property bool acceptDrops: true
    property int minBand: 30
    property int rulerWidth: 64
    signal layerClicked(int index)
    signal emptyLayerClicked(int index)
    signal materialDropped(int index, string materialId)

    property int topPad: 56
    property int bottomPad: 40
    readonly property int plotH: Math.max(40, height - topPad - bottomPad)
    readonly property int stackX: rulerWidth + 12
    readonly property int stackWidth: Math.max(80, width - stackX - 4)
    readonly property real depthTotal: {
        var s = 0;
        for (var i = 0; i < layers.length; i++) s += Math.max(0, Number(layers[i].thickness) || 0);
        return s > 0 ? s : 1;
    }
    // 帯の上端の y（層の数 + 1 個）。最低の高さを守りつつ、残りを厚さに比例して配る
    readonly property var bounds: {
        var n = layers.length, t = [], fixed = [], i;
        for (i = 0; i < n; i++) { t.push(Math.max(0, Number(layers[i].thickness) || 0)); fixed.push(false) }
        var minH = Math.min(minBand, plotH / Math.max(1, n));
        var k = 0;
        for (var pass = 0; pass <= n; pass++) {
            var rest = plotH, sum = 0;
            for (i = 0; i < n; i++) { if (fixed[i]) rest -= minH; else sum += t[i] }
            k = sum > 0 ? rest / sum : 0;
            var changed = false;
            for (i = 0; i < n; i++) if (!fixed[i] && t[i] * k < minH) { fixed[i] = true; changed = true }
            if (!changed) break;
        }
        var out = [topPad], y = topPad;
        for (i = 0; i < n; i++) { y += fixed[i] ? minH : t[i] * k; out.push(Math.round(y)) }
        return out;
    }
    readonly property var starts: {
        var out = [0], s = 0;
        for (var i = 0; i < layers.length; i++) { s += Math.max(0, Number(layers[i].thickness) || 0); out.push(s) }
        return out;
    }
    function yFor(d) {
        var n = layers.length;
        if (n === 0) return topPad;
        for (var i = 0; i < n; i++) {
            var a = starts[i], b = starts[i + 1];
            if (d <= b || i === n - 1) {
                var f = b > a ? Math.max(0, Math.min(1, (d - a) / (b - a))) : 0;
                return Math.round(bounds[i] + f * (bounds[i + 1] - bounds[i]));
            }
        }
        return bounds[n];
    }
    function niceStep(x) {
        var p = Math.pow(10, Math.floor(Math.log(x) / Math.LN10)), m = x / p;
        return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10) * p;
    }
    readonly property real majorStep: niceStep(depthTotal / 6)
    readonly property int decimals: Math.max(0, -Math.floor(Math.log(majorStep) / Math.LN10 + 1e-9))
    // 目盛りの数字：間が 16 px 未満になるものは省く（層ごとの縮尺で詰まる所があるため）
    readonly property var majorTicks: {
        var out = [], lastY = -1000, n = Math.floor(depthTotal / majorStep + 1e-6);
        for (var i = 0; i <= n; i++) {
            var d = i * majorStep, y = yFor(d);
            out.push({ "d": d, "y": y, "label": y - lastY >= 16 });
            if (y - lastY >= 16) lastY = y;
        }
        return out;
    }
    function fmt(x, sig) { return String(Number(Number(x).toPrecision(sig || 3))) }

    // ---- イオンの矢印（表面に上から入る）と表面の線 ----
    // 入射角 beamAngle [°]（表面の法線から）だけ傾けて描く。矢の先は表面の同じ点のまま、根元が左へずれる
    Canvas {
        id: arrow
        objectName: "stack.beamArrow"
        readonly property real angle: root.beamAngle
        property real shift: Math.min(root.stackX + Theme.space5 - 2, height * Math.tan(Math.max(0, Math.min(80, root.beamAngle)) * Math.PI / 180))
        Behavior on shift { NumberAnimation { duration: Theme.durMid; easing.type: Theme.easing } }   // 角度を変えたら、矢がその分だけ傾く
        x: root.stackX + Theme.space5 - shift
        y: Theme.space1
        width: 16 + shift
        height: root.topPad - Theme.space1 - 2
        property color ink: Theme.accent
        onInkChanged: requestPaint()
        onHeightChanged: requestPaint()
        onShiftChanged: requestPaint()
        onPaint: {
            var c = getContext("2d"); c.reset();
            c.strokeStyle = ink; c.fillStyle = ink; c.lineWidth = 2;
            var tx = width - 8, ty = height, sx = 8, sy = 0;     // 先（表面）と根元
            var a = Math.atan2(ty - sy, tx - sx), L = Math.sqrt((tx - sx) * (tx - sx) + (ty - sy) * (ty - sy));
            c.save(); c.translate(sx, sy); c.rotate(a);
            c.beginPath(); c.moveTo(0, 0); c.lineTo(L - 7, 0); c.stroke();
            c.beginPath(); c.moveTo(L - 9, -6); c.lineTo(L - 9, 6); c.lineTo(L, 0); c.closePath(); c.fill();
            c.restore();
        }
    }
    MixedText {
        objectName: "stack.beamLabel"
        anchors.left: arrow.right
        anchors.leftMargin: Theme.space2
        y: Theme.space1
        text: root.beamLabel
        medium: true
        color: Theme.accent
        formulas: false
        maxWidth: root.stackWidth - Theme.space7
    }
    UiText {
        visible: root.showLabels
        anchors.left: arrow.right
        anchors.leftMargin: Theme.space2
        y: Theme.space1 + 20
        text: i18n.t1("material.stack.enter")
        role: "caption"
        muted: true
    }

    // ---- 深さの目盛り ----
    UiText {
        visible: root.rulerWidth > 0
        x: 0
        y: root.topPad - height - Theme.space2
        width: root.rulerWidth
        horizontalAlignment: Text.AlignRight
        text: i18n.t1("material.stack.depth")
        role: "caption"
        muted: true
    }
    Rectangle { visible: root.rulerWidth > 0; x: root.rulerWidth; y: root.topPad; width: Theme.lineWidth; height: root.bounds[root.bounds.length - 1] - root.topPad + 1; color: Theme.strongLine }
    Repeater {
        model: root.majorTicks
        Item {
            visible: root.rulerWidth > 0
            required property var modelData
            Rectangle { x: root.rulerWidth - 6; y: modelData.y; width: 6; height: Theme.lineWidth; color: Theme.textMuted }
            Rectangle {      // 帯の上に薄く伸ばす目盛りの線（深さを帯の中で読めるように）
                x: root.stackX; y: modelData.y
                width: root.stackWidth; height: Theme.lineWidth
                color: Theme.alpha(Theme.textMuted, 0.18)
                visible: modelData.d > 0
            }
            UiText {
                visible: modelData.label
                x: root.rulerWidth - 10 - width
                y: modelData.y - Math.round(height / 2)
                text: modelData.d.toFixed(root.decimals)
                role: "caption"
                numeric: true
                muted: true
            }
        }
    }

    // ---- 層の帯 ----
    Repeater {
        model: root.layers
        Item {
            id: band
            required property int index
            required property var modelData
            readonly property bool empty: modelData.empty === true || !modelData.formula
            readonly property bool sel: index === root.selectedLayer
            objectName: "stack.layer." + index
            x: root.stackX
            y: root.bounds[index] || 0                 // 層の数が変わる途中は bounds が追いついていないことがある
            width: root.stackWidth
            height: Math.max(1, (root.bounds[index + 1] || 0) - (root.bounds[index] || 0))

            // 層の塗り（絵のすべてで共通）：密度が高いほど濃い灰色、5 g/cm³ を超える層だけ斜線
            readonly property real rho: band.modelData.density !== undefined && band.modelData.density !== null ? band.modelData.density : 0
            Rectangle {
                anchors.fill: parent
                color: band.empty ? "transparent" : Theme.alpha(Theme.text, Math.min(0.19, 0.03 + 0.032 * band.rho))
            }
            Canvas {
                visible: !band.empty && band.rho > 5
                anchors.fill: parent
                anchors.margins: 1
                property color hatchInk: Theme.hatch
                property bool flip: band.index % 2 === 1        // 隣の層と斜線の向きを変える（製図と同じ）
                onHatchInkChanged: requestPaint()
                onHeightChanged: requestPaint()
                onWidthChanged: requestPaint()
                onPaint: {
                    var c = getContext("2d"); c.reset();
                    c.strokeStyle = hatchInk; c.lineWidth = 1;
                    c.beginPath();
                    for (var k = -height; k < width + height; k += 8) {
                        if (flip) { c.moveTo(k, 0); c.lineTo(k + height, height) }
                        else { c.moveTo(k, height); c.lineTo(k + height, 0) }
                    }
                    c.stroke();
                }
            }
            // 選んだ層は黒の枠で示す（design/reel：断面図にライムを塗らない）
            Rectangle { anchors.fill: parent; color: drop.containsDrag ? Theme.selection : (band.sel ? Theme.alpha(Theme.text, 0.07) : (bh.hovered ? Theme.hover : "transparent")) }
            // 空の層：点線の枠
            Repeater {
                model: band.empty ? Math.floor(band.width / 8) : 0
                Rectangle { required property int index; x: index * 8; y: 0; width: 4; height: Theme.lineWidth; color: Theme.textMuted }
            }
            Repeater {
                model: band.empty ? Math.floor(band.width / 8) : 0
                Rectangle { required property int index; x: index * 8; y: band.height - 1; width: 4; height: Theme.lineWidth; color: Theme.textMuted }
            }
            Rectangle {
                anchors.fill: parent
                color: "transparent"
                border.width: band.sel || drop.containsDrag ? 2 : Theme.lineWidth
                border.color: band.sel || drop.containsDrag ? Theme.accent : (band.empty ? "transparent" : Theme.strongLine)
                z: 2
            }
            HoverHandler { id: bh }
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: band.empty ? root.emptyLayerClicked(band.index) : root.layerClicked(band.index)
            }
            DropArea {
                id: drop
                anchors.fill: parent
                enabled: root.acceptDrops
                keys: ["material"]
                onDropped: (ev) => { if (ev.source && ev.source.materialId) { ev.accept(); root.materialDropped(band.index, ev.source.materialId) } }
            }

            // 名前・厚さ・密度（帯の中、左寄せ。斜線の上でも読めるよう下敷きを敷く）
            Rectangle {
                id: plaque
                visible: root.showLabels
                z: 3
                x: Theme.space2
                anchors.verticalCenter: parent.verticalCenter
                width: lab.implicitWidth + 2 * Theme.space2
                height: Math.min(band.height - 4, lab.implicitHeight + 6)
                radius: Theme.radiusXS
                color: band.empty ? "transparent" : Theme.surface
                border.width: band.empty ? 0 : Theme.lineWidth
                border.color: Theme.line
                clip: true
                Row {
                    id: lab
                    x: Theme.space2
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: Theme.space3
                    MixedText {
                        objectName: "stack.layer." + band.index + ".name"
                        anchors.verticalCenter: parent.verticalCenter
                        text: band.empty ? i18n.t("material.stack.empty_layer", {layer: band.index + 1}) : band.modelData.formula
                        role: "bodyStrong"
                        formulas: !band.empty
                        color: band.empty ? Theme.textMuted : Theme.text
                    }
                    Quantity {
                        anchors.verticalCenter: parent.verticalCenter
                        value: root.fmt(band.modelData.thickness)
                        unit: "µm"
                    }
                    Quantity {
                        visible: !band.empty && band.modelData.density !== undefined && band.modelData.density !== null
                        anchors.verticalCenter: parent.verticalCenter
                        value: visible ? root.fmt(band.modelData.density, 4) : ""
                        unit: "g/cm³"
                        muted: true
                    }
                    UiText {
                        visible: band.empty
                        anchors.verticalCenter: parent.verticalCenter
                        text: i18n.t1("material.stack.drop_hint")
                        role: "caption"
                        muted: true
                    }
                }
            }
        }
    }
    // 層の境目の深さ（右端に小さく）
    Repeater {
        visible: root.showLabels
        model: root.layers.length > 1 ? root.layers.length - 1 : 0
        Quantity {
            required property int index
            x: root.stackX + root.stackWidth - implicitWidth - Theme.space2
            y: (root.bounds[index + 1] || 0) - implicitHeight - 1
            z: 5
            value: root.fmt(root.starts[index + 1], 4)
            unit: "µm"
            role: "caption"
            muted: true
        }
    }

    // ---- 計算の外 ----
    readonly property int bottomY: bounds[bounds.length - 1]
    Row {
        visible: root.showLabels
        x: root.stackX
        y: root.bottomY + 6
        spacing: 4
        Repeater {
            model: Math.floor(root.stackWidth / 8)
            Rectangle { width: 4; height: Theme.lineWidth; color: Theme.textMuted }
        }
    }
    MixedText {
        visible: root.showLabels
        x: root.stackX
        y: root.bottomY + 12
        text: i18n.t("material.stack.outside", {total: root.fmt(root.depthTotal, 4)})
        role: "caption"
        muted: true
    }
}
