import QtQuick
import Theme

// 深さの図 1 枚。横軸は深さ（0〜xMax µm）で、目盛りは断面図と同じ「深さの目盛り」。
// 縦に積むときは、上の図は showXLabels: false にして横軸を共有する。
// series: [{ x: [...], y: [...], accent: bool, label: "SiO2", labelX: 2.2, peakX: 1.98, peakLabel: "1.98 µm", dash: [6, 3] }]
// bands:  [{ from: 0.1, to: 0.6, selected: bool }]   選んだ範囲は帯と両端のつまみ
Item {
    id: root
    property real xMax: 3.0
    property real yMax: 1.0
    property var yTicks: [0, 0.5, 1.0]
    property int yDecimals: 1
    property string yLabel: ""
    property string xLabel: "Depth [µm]"
    property bool showXLabels: true
    property var series: []
    property var bands: []
    property int leftPad: 52
    property int rightPad: 12
    property int topPad: 24
    readonly property int bottomPad: showXLabels ? 40 : 10
    readonly property int plotW: width - leftPad - rightPad
    readonly property int plotH: height - topPad - bottomPad
    readonly property int paintCount: curves.paintCount

    // 帯の端のつまみのドラッグ。動かしている間は bandDragged、離したとき bandReleased、Esc で bandDragCanceled
    // （描画は元の位置に戻る。bands 自体は書き換えない。値の更新は使う側がする）
    signal bandDragged(int index, real fromUm, real toUm)
    signal bandReleased(int index, real fromUm, real toUm)
    signal bandDragCanceled(int index)
    signal bandClicked(int index)
    property var _drag: null
    // 実際に描いている帯の範囲（ドラッグ中は動かしている位置、Esc 後は元の位置）
    readonly property var drawnBands: bands.map(function (b, i) {
        return (_drag !== null && _drag.index === i) ? { from: _drag.from, to: _drag.to } : { from: b.from, to: b.to };
    })      // { index, anchor, from, to }

    onSeriesChanged: curves.requestPaint()
    onBandsChanged: curves.requestPaint()
    onWidthChanged: curves.requestPaint()
    onHeightChanged: curves.requestPaint()
    Connections { target: Theme; function onDarkChanged() { curves.requestPaint() } }   // Canvas は色を焼き付けるので描き直す
    Keys.onEscapePressed: (e) => {
        if (root._drag === null) { e.accepted = false; return }
        var i = root._drag.index
        root._drag = null
        mouse.aborted = true
        root.bandDragCanceled(i)
    }

    function umAt(x) { return Math.max(0, Math.min(xMax, (x - leftPad) / plotW * xMax)) }

    function px(x) { return leftPad + Math.round(plotW * x / xMax) }
    function py(y) { return topPad + Math.round(plotH * (1 - y / yMax)) }

    // 縦軸の名前（上に横書き）
    UiText { x: 0; y: 0; text: root.yLabel; role: "caption"; muted: true }

    // 帯（選んだ範囲）
    Repeater {
        model: root.bands
        Item {
            id: band
            required property int index
            required property var modelData
            readonly property bool dragging: root._drag !== null && root._drag.index === index
            readonly property real bFrom: dragging ? root._drag.from : modelData.from
            readonly property real bTo: dragging ? root._drag.to : modelData.to
            x: root.px(bFrom)
            y: root.topPad
            width: root.px(bTo) - x
            height: root.plotH
            // design/reel：図の中はライムを使わない（データの邪魔をしない）
            Rectangle { anchors.fill: parent; color: modelData.selected ? Theme.alpha(Theme.text, 0.09) : Theme.alpha(Theme.text, 0.035) }
            Rectangle { visible: modelData.selected; x: -1; width: 2; height: parent.height; color: Theme.accent }
            Rectangle { visible: modelData.selected; x: parent.width - 1; width: 2; height: parent.height; color: Theme.accent }
            Repeater {   // 端のつまみ
                model: modelData.selected && modelData.grips !== false ? 2 : 0
                Rectangle {
                    required property int index
                    x: (index === 0 ? 0 : parent.width) - 4
                    y: Math.round(parent.height / 2) - 10
                    width: 8; height: 20; radius: 3
                    color: Theme.dark ? Theme.surfaceRaised : Theme.surface
                    border.width: 1.5
                    border.color: Theme.accent
                }
            }
        }
    }

    // 横の目盛り線
    Repeater {
        model: root.yTicks
        Item {
            required property var modelData
            Rectangle { x: root.leftPad; y: root.py(modelData); width: root.plotW; height: 1; color: modelData === 0 ? Theme.strongLine : Theme.line }
            UiText {
                x: root.leftPad - 8 - width
                y: root.py(modelData) - Math.round(height / 2)
                text: Number(modelData).toFixed(root.yDecimals)
                role: "caption"; numeric: true; muted: true
            }
        }
    }

    // 深さの目盛り（横軸）
    // 横軸の目盛り：薄い試料は 0.5 µm ごとに数字（細かい目盛り 0.1 µm）、厚いと数字が重ならないよう 1・2・5・10 µm ごと
    readonly property real labelStep: xMax <= 4.5 ? 0.5 : xMax <= 9 ? 1 : xMax <= 22 ? 2 : xMax <= 55 ? 5 : 10
    readonly property real minorStep: labelStep / 5
    Repeater {
        model: Math.round(root.xMax / root.minorStep) + 1
        Rectangle {
            required property int index
            readonly property bool major: index % 5 === 0
            x: root.px(index * root.minorStep)
            y: root.topPad + root.plotH
            width: 1
            height: major ? 6 : 3
            color: major ? Theme.textMuted : Theme.alpha(Theme.textMuted, 0.6)
        }
    }
    Repeater {
        model: root.showXLabels ? Math.floor(root.xMax / root.labelStep + 1e-6) + 1 : 0
        UiText {
            required property int index
            x: root.px(index * root.labelStep) - Math.round(width / 2)
            y: root.topPad + root.plotH + 8
            text: (index * root.labelStep).toFixed(root.labelStep < 1 ? 1 : 0)
            role: "caption"; numeric: true; muted: true
        }
    }
    UiText {
        visible: root.showXLabels
        anchors.right: parent.right
        anchors.rightMargin: root.rightPad
        y: root.topPad + root.plotH + 24
        text: root.xLabel
        role: "caption"; muted: true
    }

    // 線
    Canvas {
        id: curves
        property int paintCount: 0
        anchors.fill: parent
        onPaint: {
            paintCount++;
            var c = getContext("2d"); c.reset();
            c.lineJoin = "round"; c.lineCap = "round";
            for (var s = root.series.length - 1; s >= 0; s--) {
                var se = root.series[s];
                c.strokeStyle = se.accent ? Theme.accent : Theme.chartSecondary;
                c.lineWidth = se.accent ? 2 : 1.5;
                c.setLineDash(se.dash || []);      // 種類の線を色を増やさずに見分ける（ディグレーダーの種類ごと）
                c.beginPath();
                for (var i = 0; i < se.x.length; i++) {
                    var X = root.leftPad + root.plotW * se.x[i] / root.xMax;
                    var Y = root.topPad + root.plotH * (1 - se.y[i] / root.yMax);
                    if (i === 0) c.moveTo(root.leftPad, Y);
                    c.lineTo(X, Y);
                }
                c.stroke();
            }
        }
    }

    // ピークの印と、線のそばの名前（凡例の箱は使わない）
    Repeater {
        model: root.series
        Item {
            required property var modelData
            readonly property int pk: {
                var k = 0;
                for (var i = 1; i < modelData.y.length; i++) if (modelData.y[i] > modelData.y[k]) k = i;
                return k;
            }
            readonly property color ink: modelData.accent ? Theme.accent : Theme.text
            Rectangle {   // ピーク位置の細い縦線
                visible: modelData.peakLabel !== undefined
                x: root.px(modelData.x[parent.pk])
                y: root.py(modelData.y[parent.pk]) + 6
                width: 1
                height: root.topPad + root.plotH - y
                color: Theme.alpha(parent.ink, 0.35)
            }
            Rectangle {
                visible: modelData.peakLabel !== undefined
                width: 7; height: 7; radius: 3.5
                x: root.px(modelData.x[parent.pk]) - 3
                y: root.py(modelData.y[parent.pk]) - 3
                color: Theme.surface
                border.width: 1.5
                border.color: parent.ink
            }
            Row {
                id: lblRow
                visible: modelData.label !== undefined
                spacing: 6
                x: root.px(modelData.labelX !== undefined ? modelData.labelX : modelData.x[parent.pk]) + 8
                y: root.py(modelData.labelY !== undefined ? modelData.labelY : modelData.y[parent.pk]) - Math.round(height / 2)
                MixedText {   // 右端からはみ出す名前は右を省く
                    text: modelData.label || ""; role: "caption"; medium: true; color: parent.parent.ink
                    maxWidth: Math.max(30, root.width - root.rightPad - lblRow.x - 6 - (modelData.peakLabel ? 70 : 0))
                }
                UiText { text: modelData.peakLabel || ""; role: "caption"; numeric: true; color: parent.parent.ink; visible: modelData.peakLabel !== undefined }
            }
        }
    }

    // 帯とつまみの操作。つまみ（選んだ帯の両端 ±6 px）が先、次に帯の中（押して離すと bandClicked）
    MouseArea {
        id: mouse
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton
        property bool aborted: false
        property real grabDelta: 0          // 押した位置とつまみの中心のずれ（µm）
        property int clickBand: -1
        property real pressX: 0

        function hit(x, y) {
            if (y < root.topPad || y > root.topPad + root.plotH) return null;
            var best = null, bestD = 7;
            for (var i = 0; i < root.bands.length; i++) {
                var b = root.bands[i];
                if (b.selected && b.grips !== false) {   // 狭い帯では近いほうのつまみ
                    var df = Math.abs(x - root.px(b.from)), dt = Math.abs(x - root.px(b.to));
                    if (df <= 6 && df < bestD) { best = { index: i, edge: "from" }; bestD = df; }
                    if (dt <= 6 && dt < bestD) { best = { index: i, edge: "to" }; bestD = dt; }
                }
            }
            if (best !== null) return best;
            for (var k = 0; k < root.bands.length; k++) {
                if (x >= root.px(root.bands[k].from) && x <= root.px(root.bands[k].to)) return { index: k, edge: "" };
            }
            return null;
        }
        onPressed: (m) => {
            root.forceActiveFocus();
            aborted = false; clickBand = -1; pressX = m.x;
            var h = hit(m.x, m.y);
            if (h === null) { m.accepted = false; return; }
            if (h.edge === "") { clickBand = h.index; return; }
            var b = root.bands[h.index];
            var own = h.edge === "from" ? b.from : b.to;
            grabDelta = (m.x - root.leftPad) / root.plotW * root.xMax - own;
            root._drag = { index: h.index, edge: h.edge, anchor: h.edge === "from" ? b.to : b.from, from: b.from, to: b.to };
        }
        onPositionChanged: (m) => {
            if (root._drag === null || aborted) return;
            var u = (m.x - root.leftPad) / root.plotW * root.xMax - grabDelta;   // 丸める前の位置から、ずれを引いて収める
            u = Math.max(0, Math.min(root.xMax, u));
            var a = root._drag.anchor;
            var d = root._drag;
            root._drag = { index: d.index, edge: d.edge, anchor: a, from: Math.min(a, u), to: Math.max(a, u) };
            root.bandDragged(d.index, root._drag.from, root._drag.to);
        }
        onReleased: (m) => {
            if (root._drag !== null && !aborted) {
                var d = root._drag;
                root._drag = null;
                root.bandReleased(d.index, d.from, d.to);
            } else if (clickBand >= 0 && Math.abs(m.x - pressX) < 4) {
                root.bandClicked(clickBand);
            }
            clickBand = -1;
        }
        onCanceled: { root._drag = null; clickBand = -1 }
    }
}
