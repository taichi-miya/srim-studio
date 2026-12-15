import QtQuick
import Theme
import components

// 情報設計 v2 の静的な見本（固定データ）。screen で状態を切り替える。
// 骨格：上端のタブ（40）／左＝実行の履歴（272）／中央／右＝インスペクター（368、材料・ビーム・分析だけ。計算・シーケンス・設定は閉じる）／ステータスバー（32）
Rectangle {
    id: root
    property string screen: "material"     // material | beam | calc4 | calc16 | sequence | analysis | settings | motion
    width: 1440
    height: 900
    color: Theme.bg

    readonly property bool analysis: screen === "analysis"
    readonly property bool settings: screen === "settings"
    readonly property bool hasInspector: screen === "material" || screen === "beam" || screen === "analysis"
    readonly property int topH: 40
    readonly property int mainH: height - Theme.statusBarHeight - topH
    readonly property int paneW: Theme.collectionWidth
    readonly property int centerX: paneW + 1
    readonly property int centerW: width - paneW - 1 - (hasInspector ? Theme.inspectorWidth + 1 : 0)

    readonly property var setupTabs: [
        { "title": "エネルギー系列", "icon": "queue", "dirty": true },
        { "title": "被覆 SiO2 の厚さ比較", "icon": "queue" }
    ]
    readonly property var analysisTabs: [
        { "title": "3 MeV Si → SiO2", "icon": "chart" },
        { "title": "4 材料を比べる", "icon": "chart", "preview": true }
    ]

    TopTabs {
        width: root.width
        mode: root.analysis ? 1 : 0
        tabs: root.analysis ? root.analysisTabs : root.settings ? root.setupTabs.concat([{ "title": "設定", "icon": "gear" }]) : root.setupTabs
        current: root.settings ? 2 : 0
    }

    HistoryPane {
        y: root.topH
        width: root.paneW
        height: root.mainH
        analysis: root.analysis
    }
    Rectangle { x: root.paneW; y: root.topH; width: 1; height: root.mainH; color: Theme.line }

    Rectangle {
        x: root.centerX; y: root.topH
        width: root.centerW
        height: root.mainH
        color: Theme.surface
        clip: true
        Loader {
            anchors.fill: parent
            source: ({ "material": "SetupMaterial.qml", "beam": "SetupBeam.qml", "calc4": "SetupCalc.qml", "calc16": "SetupCalc.qml",
                       "sequence": "SetupSequence.qml", "analysis": "AnalysisMode.qml", "settings": "SettingsTab.qml" })[root.screen] || ""
            onLoaded: if (root.screen.indexOf("calc") === 0) item.threads = root.screen === "calc16" ? 16 : 4
        }
    }

    Rectangle { visible: root.hasInspector; x: root.centerX + root.centerW; y: root.topH; width: 1; height: root.mainH; color: Theme.line }
    Item {
        visible: root.hasInspector
        x: root.width - Theme.inspectorWidth; y: root.topH
        width: Theme.inspectorWidth
        height: root.mainH
        clip: true
        Loader {
            anchors.fill: parent
            source: !root.hasInspector ? "" : root.analysis ? "../AnalysisInspector.qml"
                  : root.screen === "beam" ? "InspBeam.qml" : "InspMaterial.qml"
        }
    }

    StatusBar {
        y: root.height - Theme.statusBarHeight
        width: root.width
        StatusItem { label: "並列数"; value: root.screen === "calc16" ? "16 / 16" : "4 / 16" }
        StatusItem {
            label: "実行中"
            MixedText { text: "Al2O3 の厚さ系列 2 / 6"; role: "caption"; medium: true }
            ProgressBar { width: 64; value: 0.38; anchors.verticalCenter: parent.verticalCenter }
        }
        StatusItem { label: "残り"; Duration { minutes: 46; role: "caption"; strong: true } }
        StatusItem { label: "終了予定"; value: "15:52"; accent: true }
        AppButton { kind: "danger"; compact: true; height: 24; text: "中止"; anchors.verticalCenter: parent.verticalCenter }
    }

    Loader {
        anchors.fill: parent
        active: root.screen === "motion"
        source: "MotionSheet.qml"
    }
}
