import QtQuick
import Theme
import components
import "PlotUtil.js" as PlotUtil

// 分析：ディグレーダーの合成（combined）を開いたとき、種類ごとの結果を同時に重ねて見せる（backend.degraders.breakdown）。
// 図は横向き（深さが横、論文と同じ）。dpa と注入濃度（at.%）の 2 段。線は「寄与（重み × 種類。足すと合成）」と
// 「そのスロットだけ（重みなし）」を切り替える。合成だけ強調色、種類は文字色の線（点線の種類で区別）。下に種類ごとの表。
Column {
    id: root
    objectName: "analysis.degrader"
    property string resultId: ""
    property var bd: ({})
    property bool own: false
    readonly property bool ok: bd.x !== undefined
    readonly property real xMax: ok && bd.x.length > 0 ? bd.x[bd.x.length - 1] + (bd.x.length > 1 ? (bd.x[1] - bd.x[0]) / 2 : 0) : 1
    spacing: Theme.space3
    visible: ok

    function reload() { bd = resultId !== "" ? backend.degraders.breakdown(resultId) : ({}) }
    onResultIdChanged: reload()
    Component.onCompleted: reload()
    Connections { target: backend.analysis; function onChanged() { Qt.callLater(root.reload) } }

    readonly property var dashes: [[], [6, 3], [2, 3], [8, 3, 2, 3], [1, 2], [10, 4]]
    function seriesOf(what) {
        if (!ok) return [];
        var ss = bd[what].series, out = [], sc = scaleOf(what);
        for (var i = 0; i < ss.length; i++) {
            var s = ss[i], ys = (root.own ? s.yOwn : s.y).map(function (v) { return v / sc });
            var pk = 0;
            for (var k = 1; k < ys.length; k++) if (ys[k] > ys[pk]) pk = k;
            out.push({ "x": bd.x, "y": ys, "accent": s.accent, "label": s.label, "dash": s.accent ? [] : root.dashes[Math.min(i, root.dashes.length - 1)],
                       "labelX": bd.x[pk], "labelY": ys[pk] });
        }
        // 種類の名前が重ならないよう、近いピークの名前は上へずらす（深さの近い順）
        var top = topOf(what) / sc, idx = [];
        for (var j = 1; j < out.length; j++) idx.push(j);
        idx.sort(function (p, q) { return out[p].labelX - out[q].labelX });
        var prevX = -1e9, lift = 0;
        for (var m = 0; m < idx.length; m++) {
            var o = out[idx[m]];
            lift = (o.labelX - prevX < root.xMax * 0.12) ? lift + 1 : 0;
            o.labelY = Math.min(top * 0.97, o.labelY + lift * top * 0.11);
            prevX = o.labelX;
        }
        return out;
    }
    function topOf(what) { return ok ? (root.own ? bd[what].yMaxOwn : bd[what].yMax) : 1 }
    function ticksOf(what) { return ok ? (root.own ? bd[what].yTicksOwn : bd[what].yTicks) : [0, 1] }
    function expoOf(what) { var t = topOf(what); return t > 0 ? Math.floor(Math.log(t) / Math.LN10 + 1e-9) : 0 }
    function scaleOf(what) { var e = expoOf(what); return Math.abs(e) >= 3 ? Math.pow(10, e) : 1 }

    Rectangle { width: parent.width; height: Theme.lineWidth; color: Theme.line }
    Item {
        width: parent.width
        height: 36
        Row {
            anchors.verticalCenter: parent.verticalCenter
            spacing: Theme.space3
            UiText { anchors.verticalCenter: parent.verticalCenter; text: "ディグレーダーの種類ごと"; role: "title" }
            MixedText {
                anchors.verticalCenter: parent.verticalCenter
                text: root.ok ? root.bd.name + "　ビームが当たる時間 " + root.bd.dutyText : ""
                role: "caption"; muted: true
            }
        }
    }
    Row {
        spacing: Theme.space3
        Segmented {
            objectName: "analysis.degrader.basis"
            width: 320
            small: true
            model: ["寄与（重み付き・足すと合成）", "そのスロットだけ"]
            currentIndex: root.own ? 1 : 0
            onActivated: (i) => { root.own = i === 1; if (backend.tour) backend.tour.report("breakdown_basis", i) }
        }
        UiText { anchors.verticalCenter: parent.verticalCenter; text: "種類ごとの結果を開く"; role: "caption"; muted: true }
        Repeater {
            model: root.ok ? root.bd.types : []
            AppButton {
                required property var modelData
                objectName: "analysis.degrader.open." + modelData.key
                anchors.verticalCenter: parent.verticalCenter
                visible: modelData.resultId !== ""
                kind: "quiet"; compact: true
                text: modelData.label
                onClicked: backend.openResult(modelData.resultId, 0)
            }
        }
    }
    UiText {
        width: parent.width
        wrapMode: Text.Wrap
        role: "caption"; muted: true
        text: (root.own ? "そのスロットだけ：同じ Φ がそのスロットだけを通ったときの値（重みを掛けない）。"
                        : "寄与：重み × 種類ごとの値。種類の線を足すと合成（強調色）になります。")
              + (root.ok && !root.bd.hasPhi ? "　照射量 Φ が未入力のため、Φ = 1 ions/cm² あたりの値です。" : "")
    }
    Repeater {
        model: [{ "what": "dpa", "label": "dpa" }, { "what": "at", "label": "注入濃度 [at.%]" }]
        Item {
            id: box
            required property var modelData
            required property int index
            width: root.width
            height: index === 0 ? 220 : 250
            DepthPlot {
                objectName: "analysis.degrader." + box.modelData.what
                anchors.fill: parent
                xMax: root.xMax
                yMax: root.topOf(box.modelData.what) / root.scaleOf(box.modelData.what)
                yTicks: root.ticksOf(box.modelData.what).map(function (t) { return t / root.scaleOf(box.modelData.what) })
                yDecimals: PlotUtil.decimals(yTicks)
                showXLabels: box.index === 1
                series: root.seriesOf(box.modelData.what)
            }
            Row {
                spacing: 6
                UiText { text: box.modelData.label; role: "caption"; muted: true }
                SciNumber {
                    visible: root.scaleOf(box.modelData.what) !== 1
                    mantissa: ""
                    exponent: (root.expoOf(box.modelData.what) < 0 ? "−" : "") + Math.abs(root.expoOf(box.modelData.what))
                    role: "caption"
                    color: Theme.textMuted
                }
            }
        }
    }
    DataTable {
        objectName: "analysis.degrader.table"
        width: parent.width
        rowHeight: 34
        columns: [{ "title": "種類", "width": 0 }, { "title": "重み", "width": 60, "align": "right" },
                  { "title": "透過", "width": 72, "align": "right" }, { "title": "損失（積層）", "width": 100, "align": "right" },
                  { "title": "抜けたあとの平均 [MeV]", "width": 160, "align": "right" }, { "title": "ばらつき [MeV]", "width": 104, "align": "right" },
                  { "title": "試料で止まった", "width": 112, "align": "right" }]
        rows: root.ok ? root.bd.types.map(function (t) {
            return [t.label, t.weightText, t.transmitted, t.loss, t.meanEnergy, t.energySd, t.inSample];
        }) : []
    }
    UiText {
        width: parent.width
        wrapMode: Text.Wrap
        role: "caption"; muted: true
        text: "透過・平均・ばらつきは箔だけの小さなジョブ（TRANSMIT）から。損失（箔で止まった＋跳ね返った）と試料で止まったは、箔＋試料のジョブの勘定で入射 1 個あたり。Φ はホイールの開いた所を通って積層に入ったイオン。"
    }
    Repeater {
        model: root.ok ? root.bd.shields : []
        InlineNotice {
            required property var modelData
            text: modelData.label + "：" + modelData.text
            tone: modelData.stops === false ? "danger" : "info"
        }
    }
    Repeater {
        model: root.ok ? root.bd.warnings : []
        InlineNotice { required property var modelData; text: modelData; tone: "danger" }
    }
}
