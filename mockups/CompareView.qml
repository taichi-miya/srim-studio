import QtQuick
import Theme
import components
import "ProfileData.js" as P

// 中央：結果 2 件の重ね描き（損傷）と、比べる表。インスペクターで見ている SiO₂ が強調色。
Item {
    id: view
    readonly property int pad: Theme.space6

    MixedText { id: title; x: view.pad; y: 24; text: "2 件を比べる"; role: "heading" }
    Row {
        anchors.right: parent.right
        anchors.rightMargin: view.pad
        anchors.verticalCenter: title.verticalCenter
        spacing: 8
        Segmented { width: 200; model: ["損傷", "注入イオン"]; currentIndex: 0 }
        AppButton { kind: "secondary"; text: "図と表を書き出す" }
    }
    MixedText { x: view.pad; y: 66; text: "3 MeV Si　K-P quick　30,000 個　2026-09-28"; muted: true }

    DepthPlot {
        x: view.pad - 4; y: 104
        width: parent.width - view.pad * 2 + 4
        height: 372
        xMax: 3.0
        yMax: 0.35
        yTicks: [0, 0.1, 0.2, 0.3]
        yDecimals: 1
        yLabel: "Vacancies [1/(Å·ion)]"
        series: [
            { "x": P.depth, "y": P.vacSiO2, "accent": true, "label": "SiO2", "peakLabel": "1.98 µm", "labelX": 2.06, "labelY": 0.19 },
            { "x": P.depth, "y": P.vacAl2O3, "accent": false, "label": "Al2O3", "peakLabel": "1.35 µm", "labelX": 1.42, "labelY": 0.325 }
        ]
    }

    UiText { x: view.pad; y: 504; text: "数値で比べる"; role: "bodyStrong" }
    DataTable {
        x: view.pad; y: 536
        width: parent.width - view.pad * 2
        columns: [
            { "title": "", "width": 0 },
            { "title": "SiO2", "width": 168, "align": "right", "swatch": "accent" },
            { "title": "Al2O3", "width": 168, "align": "right", "swatch": "text" }
        ]
        rows: [
            ["総空孔数 / イオン", "1,620", "1,933"],
            ["損傷ピークの深さ", { "v": "1.98", "u": "µm" }, { "v": "1.35", "u": "µm" }],
            ["平均飛程", { "v": "2.04", "u": "µm" }, { "v": "1.38", "u": "µm" }],
            ["飛程のばらつき（σ）", { "v": "0.193", "u": "µm" }, { "v": "0.127", "u": "µm" }],
            ["注入 Si のピーク [(atoms/cm³)/(atoms/cm²)]", { "m": "2.75", "e": "4" }, { "m": "4.22", "e": "4" }]
        ]
    }
}
