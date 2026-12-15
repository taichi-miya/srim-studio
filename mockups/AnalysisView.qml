import QtQuick
import Theme
import components
import "ProfileData.js" as P

// 中央：結果 1 件の分析（3 MeV Si → SiO₂、Φ = 1.0 × 10¹⁶ ions/cm²）。
// 上に dpa、下に注入 Si の濃度を縦に積み、横軸（深さ）を共有。その下に深さの範囲の段、さらに「計算の流れ」。
Item {
    id: view
    readonly property int pad: Theme.space6
    readonly property real phi: 1.0e16
    readonly property real n: 7.968e22            // SiO₂ 2.65 g/cm³ の原子密度 [atoms/cm³]
    readonly property var dpa: P.vacSiO2.map(function (v) { return v * 1e8 * view.phi / view.n })
    readonly property var atp: P.ionSiO2.map(function (c) { return c * view.phi / view.n * 100 })
    readonly property int plotX: view.pad - 4
    readonly property int plotW: width - view.pad * 2 + 4
    // 範囲（深さの範囲オブジェクト）。selected はインスペクターでも選ばれている
    readonly property var regions: [
        { "name": "損傷層の全体", "from": 0.0, "to": 2.28 },
        { "name": "プラトー", "from": 0.10, "to": 0.60, "selected": true },
        { "name": "ピーク", "from": 1.80, "to": 2.10 },
        { "name": "任意", "from": 0.50, "to": 1.00 },
        { "name": "押し込みの塑性域", "from": 0.0, "to": 1.14 },
        { "name": "マイクロピラー", "from": 0.0, "to": 2.28 }
    ]

    // 見出し
    MixedText { id: title; x: view.pad; y: 24; text: "3 MeV Si → SiO2"; role: "heading" }
    Tag { anchors.left: title.right; anchors.leftMargin: 12; anchors.verticalCenter: title.verticalCenter; text: "9/28 の結果" }
    AppButton {
        anchors.right: parent.right
        anchors.rightMargin: view.pad
        anchors.verticalCenter: title.verticalCenter
        kind: "primary"
        text: "分析を書き出す"
    }

    // 要点の値（見出しの平均 dpa は「代表」の範囲＝プラトー）
    Row {
        x: view.pad; y: 72
        spacing: 20
        Column {
            spacing: 6
            MixedText { text: "照射量 Φ"; role: "caption"; muted: true }
            Item {
                width: phiV.implicitWidth; height: 26
                SciNumber { id: phiV; anchors.bottom: parent.bottom; anchors.bottomMargin: 3; mantissa: "1.0"; exponent: "16"; unit: "ions/cm²" }
            }
        }
        Column {
            spacing: 6
            UiText { text: "平均 dpa（プラトー）"; role: "caption"; muted: true }
            Row {
                spacing: 10
                Quantity { id: avg; value: "0.31"; unit: "dpa"; role: "title"; strong: true; color: Theme.accent }
                UiText { anchors.baseline: avg.baseline; text: "どう計算している？"; role: "caption"; medium: true; color: Theme.accent }
            }
        }
        Column {
            spacing: 6
            MixedText { text: "ピーク（1.98 µm）"; role: "caption"; muted: true }
            Quantity { value: "2.24"; unit: "dpa"; role: "title"; strong: true }
        }
        Column {
            spacing: 6
            UiText { text: "損傷層"; role: "caption"; muted: true }
            Quantity { value: "2.28"; unit: "µm"; role: "title"; strong: true }
        }
        Column {
            spacing: 6
            MixedText { text: "注入 Si のピーク（2.13 µm）"; role: "caption"; muted: true }
            Quantity { value: "0.35"; unit: "at.%"; role: "title"; strong: true }
        }
    }
    Rectangle { x: view.pad; y: 128; width: parent.width - view.pad * 2; height: 1; color: Theme.line }

    // dpa
    DepthPlot {
        x: view.plotX; y: 136
        width: view.plotW
        height: 168
        showXLabels: false
        yMax: 2.5
        yTicks: [0, 1.0, 2.0]
        yDecimals: 1
        yLabel: "dpa"
        series: [{ "x": P.depth, "y": view.dpa, "accent": true, "peakLabel": "2.24 dpa", "label": "", "labelX": 2.04, "labelY": 2.24 }]
        bands: [{ "from": 0.10, "to": 0.60, "selected": true }]
    }
    // 注入 Si
    DepthPlot {
        x: view.plotX; y: 304
        width: view.plotW
        height: 118
        topPad: 28
        yMax: 0.4
        yTicks: [0, 0.2, 0.4]
        yDecimals: 1
        yLabel: "Si [at.%]"
        series: [{ "x": P.depth, "y": view.atp, "accent": false, "peakLabel": "0.35 at.%", "label": "", "labelX": 2.19, "labelY": 0.345 }]
        bands: [{ "from": 0.10, "to": 0.60, "selected": true, "grips": false }]
    }

    // 深さの範囲の段（Figma のレイヤーのように。選んだもの＝プラトーが強調色）
    Item {
        id: lanes
        x: view.plotX; y: 424
        width: view.plotW
        height: view.regions.length * 17
        readonly property int gutter: 52
        readonly property int w: width - gutter - 12
        function px(d) { return gutter + Math.round(w * d / 3.0) }
        Repeater {
            model: view.regions
            Item {
                id: lane
                required property int index
                required property var modelData
                readonly property color ink: modelData.selected ? Theme.accent : Theme.textMuted
                y: index * 17
                width: lanes.width
                height: 17
                Rectangle { x: lanes.px(lane.modelData.from); y: 8; width: lanes.px(lane.modelData.to) - x; height: lane.modelData.selected ? 2 : 1; color: lane.ink }
                Rectangle { x: lanes.px(lane.modelData.from); y: 5; width: 1; height: 8; color: lane.ink }
                Rectangle { x: lanes.px(lane.modelData.to) - 1; y: 5; width: 1; height: 8; color: lane.ink }
                MixedText {
                    x: lanes.px(lane.modelData.to) + 8
                    anchors.verticalCenter: parent.verticalCenter
                    text: lane.modelData.name + "　" + lane.modelData.from.toFixed(2) + "–" + lane.modelData.to.toFixed(2)
                    role: "caption"
                    color: lane.ink
                    medium: lane.modelData.selected === true
                }
            }
        }
    }

    // 計算の流れ
    Rectangle { x: view.pad; y: 534; width: parent.width - view.pad * 2; height: 1; color: Theme.line }
    Item {
        x: view.pad; y: 535
        width: parent.width - view.pad * 2
        height: 44
        Icon { id: chev; x: 0; anchors.verticalCenter: parent.verticalCenter; name: "chevronDown" }
        UiText { id: fh; anchors.left: chev.right; anchors.leftMargin: 6; anchors.verticalCenter: parent.verticalCenter; text: "計算の流れ"; role: "bodyStrong" }
        UiText { anchors.left: fh.right; anchors.leftMargin: 10; anchors.baseline: fh.baseline; text: "プラトーの平均 dpa を、いまの値で計算した例"; role: "caption"; muted: true }
    }

    Item {
        id: flow
        x: view.pad; y: 584
        width: parent.width - view.pad * 2
        height: 240
        readonly property int nw: 128                 // 箱の幅
        readonly property int nh: 68
        readonly property int c1: 0
        readonly property int c2: 256
        readonly property int c3: 472
        readonly property int r1: 0
        readonly property int r2: 80
        readonly property int r3: 160
        readonly property int dx: jx + 20               // dpa の箱

        // 1 本目：ビーム → フルエンス
        FlowNode { x: flow.c1; y: flow.r1; width: flow.nw; height: flow.nh; kind: "input"; name: "ビーム電流"; symbol: "I"; value: "0.20"; unit: "µA" }
        FlowEdge { x: flow.c1 + flow.nw; y: flow.r1; width: flow.c2 - flow.c1 - flow.nw; height: flow.nh; op: "÷ q·e·A"; note: "q = 2"; note2: "A = 1.00 cm²"; highlighted: true }
        FlowNode { x: flow.c2; y: flow.r1; width: flow.nw; height: flow.nh; kind: "derived"; name: "粒子フラックス"; symbol: "φ"; mantissa: "6.24"; exponent: "11"; unit: "ions/(cm²·s)"; highlighted: true }
        FlowEdge { x: flow.c2 + flow.nw; y: flow.r1; width: flow.c3 - flow.c2 - flow.nw; height: flow.nh; op: "× t"; note: "4 時間 27 分" }
        FlowNode { x: flow.c3; y: flow.r1; width: flow.nw; height: flow.nh; kind: "input"; name: "照射量"; symbol: "Φ"; mantissa: "1.0"; exponent: "16"; unit: "ions/cm²" }

        // 2 本目：SRIM の空孔数 → 1 cm あたり
        FlowNode { x: flow.c1; y: flow.r2; width: flow.nw; height: flow.nh; kind: "derived"; name: "SRIM の空孔数"; symbol: ""; value: "0.0247"; unit: "vac/(Å·ion)" }
        FlowEdge { x: flow.c1 + flow.nw; y: flow.r2; width: flow.c3 - flow.c1 - flow.nw; height: flow.nh; opExp: "8"; opPost: " Å/cm"; note: "プラトー 0.10–0.60 µm の平均" }
        FlowNode { x: flow.c3; y: flow.r2; width: flow.nw; height: flow.nh; kind: "derived"; name: "1 cm あたり"; symbol: ""; mantissa: "2.47"; exponent: "6"; unit: "vac/(cm·ion)" }

        // 3 本目：密度と組成 → 原子密度
        FlowNode { x: flow.c1; y: flow.r3; width: flow.nw; height: flow.nh; kind: "input"; name: "密度"; symbol: "ρ"; value: "2.65"; unit: "g/cm³" }
        FlowEdge { x: flow.c1 + flow.nw; y: flow.r3; width: flow.c3 - flow.c1 - flow.nw; height: flow.nh; op: "× 3 N_A ÷ M"; note: "SiO2 1 個に原子 3 個"; note2: "M = 60.08 g/mol" }
        FlowNode { x: flow.c3; y: flow.r3; width: flow.nw; height: flow.nh; kind: "derived"; name: "原子密度"; symbol: "n"; mantissa: "7.97"; exponent: "22"; unit: "atoms/cm³" }

        // 3 本をまとめる（演算は線の上に置く）
        readonly property int jx: flow.c3 + flow.nw + 28
        Repeater {
            model: [[flow.r1, "×"], [flow.r2, "×"], [flow.r3, "÷"]]
            Item {
                required property var modelData
                Rectangle { x: flow.c3 + flow.nw; y: modelData[0] + 34; width: 28; height: 1; color: Theme.textMuted }
                Rectangle {
                    x: flow.c3 + flow.nw + 6; y: modelData[0] + 34 - 8
                    width: 16; height: 16; radius: 8
                    color: Theme.surface
                    border.width: 1; border.color: Theme.line
                    UiText { anchors.centerIn: parent; text: modelData[1]; role: "caption"; numeric: true }
                }
            }
        }
        Rectangle { x: flow.jx; y: flow.r1 + 34; width: 1; height: flow.r3 - flow.r1 + 1; color: Theme.textMuted }
        FlowEdge { x: flow.jx; y: flow.r2; width: flow.dx - flow.jx; height: flow.nh; op: "" }
        FlowNode { x: flow.dx; y: flow.r2; width: flow.width - flow.dx; height: flow.nh; kind: "result"; name: "dpa"; value: "0.31"; unit: "プラトー平均" }

        // 値を代入した式
        Row {
            y: flow.r3 + flow.nh + 14
            spacing: 6
            UiText { text: "dpa ="; role: "caption"; muted: true; anchors.verticalCenter: parent.verticalCenter }
            SciNumber { mantissa: "2.47"; exponent: "6"; role: "caption"; anchors.verticalCenter: parent.verticalCenter }
            UiText { text: "×"; role: "caption"; muted: true; anchors.verticalCenter: parent.verticalCenter }
            SciNumber { mantissa: "1.0"; exponent: "16"; role: "caption"; anchors.verticalCenter: parent.verticalCenter }
            UiText { text: "÷"; role: "caption"; muted: true; anchors.verticalCenter: parent.verticalCenter }
            SciNumber { mantissa: "7.97"; exponent: "22"; role: "caption"; anchors.verticalCenter: parent.verticalCenter }
            UiText { text: "="; role: "caption"; muted: true; anchors.verticalCenter: parent.verticalCenter }
            UiText { text: "0.31"; role: "caption"; numeric: true; medium: true; color: Theme.accent; anchors.verticalCenter: parent.verticalCenter }
        }
    }
}
