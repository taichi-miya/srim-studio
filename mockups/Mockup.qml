import QtQuick
import Theme
import components

// 静的な見本（固定データ）。screen で状態を切り替える。
// material＝材料を選んだ／estimate＝計算を見積もった／compare＝結果を 2 件比べた／analysis＝結果の分析／palette＝Ctrl+K を開いた
Rectangle {
    id: root
    property string screen: "material"
    property bool rail: false                  // 左ペインを閉じた状態（Ctrl+B）
    width: 1440
    height: 900
    color: Theme.bg

    readonly property string kind: screen === "estimate" ? "calc"
                                 : (screen === "compare" || screen === "analysis") ? "result" : "material"
    readonly property int mainH: height - Theme.statusBarHeight
    readonly property int paneW: rail ? Theme.railWidth : Theme.collectionWidth
    readonly property int centerX: paneW + 1
    readonly property int centerW: width - paneW - Theme.inspectorWidth - 2

    CollectionPane {
        x: 0; y: 0
        width: root.paneW
        height: root.mainH
        kind: root.kind
        screen: root.screen
        collapsed: root.rail
    }
    Rectangle { x: root.paneW; y: 0; width: 1; height: root.mainH; color: Theme.line }

    Rectangle {
        x: root.centerX; y: 0
        width: root.centerW
        height: root.mainH
        color: Theme.surface
        clip: true
        Loader {
            anchors.fill: parent
            source: root.screen === "estimate" ? "EstimateView.qml"
                  : root.screen === "compare" ? "CompareView.qml"
                  : root.screen === "analysis" ? "AnalysisView.qml" : "MaterialView.qml"
        }
    }
    Rectangle { x: root.centerX + root.centerW; y: 0; width: 1; height: root.mainH; color: Theme.line }

    Item {
        x: root.width - Theme.inspectorWidth; y: 0
        width: Theme.inspectorWidth
        height: root.mainH
        clip: true
        Loader {
            anchors.fill: parent
            source: root.screen === "estimate" ? "EstimateInspector.qml"
                  : root.screen === "compare" ? "CompareInspector.qml"
                  : root.screen === "analysis" ? "AnalysisInspector.qml" : "MaterialInspector.qml"
        }
    }

    // ステータスバー：「コア」「実行中」「終了予定」はどの状態でも同じ場所。間に、その時だけの項目
    StatusBar {
        y: root.mainH
        width: root.width
        StatusItem { label: "コア"; value: "16 / 32" }
        StatusItem {
            label: "実行中"
            MixedText { text: root.kind === "result" ? "1 件　待ち 2 件" : "0 件"; role: "caption"; medium: true }
            ProgressBar { visible: root.kind === "result"; width: 64; value: 0.62; anchors.verticalCenter: parent.verticalCenter }
        }
        StatusItem {
            label: "未見積もり"
            visible: root.kind === "material"
            MixedText { text: "3 件"; role: "caption"; medium: true }
        }
        StatusItem {
            label: "見積もり"
            visible: root.screen === "estimate"
            MixedText { text: "3 件"; role: "caption" }
            Duration { minutes: 83; role: "caption"; strong: true }
        }
        StatusItem {
            label: "残り"
            visible: root.kind === "result"
            Duration { minutes: 58; role: "caption"; strong: true }
        }
        StatusItem {
            label: "終了予定"
            value: root.kind === "material" ? "—" : "15:42"
            accent: root.kind !== "material"
        }
        AppButton {   // 中止は主ボタンから離し、危険色で（実行中だけ）
            visible: root.kind === "result"
            kind: "danger"
            compact: true
            height: 24
            text: "中止"
            anchors.verticalCenter: parent.verticalCenter
        }
    }

    CommandPalette {
        visible: root.screen === "palette"
        anchors.fill: parent
        groups: [
            { "title": "SiO2 に", "items": [
                { "text": "SiO2 を複製", "keys": ["Ctrl", "D"], "current": true },
                { "text": "この材料で計算を作る" },
                { "text": "O の E_d を文献から選ぶ" } ] },
            { "title": "計算", "items": [
                { "text": "選んだ 3 件を見積もる", "keys": ["Ctrl", "E"] },
                { "text": "16 コアで実行", "keys": ["Ctrl", "R"], "hint": "見積もりのあと" } ] },
            { "title": "最近", "items": [
                { "text": "3 MeV Si → YSZ（9/28）を複製して新しく作る" },
                { "text": "2 件を比べる（SiO2 と Al2O3）" },
                { "text": "YAG を開く" } ] },
            { "title": "表示", "items": [
                { "text": "テーマを切り替える", "hint": Theme.dark ? "いまは暗い" : "いまは明るい" },
                { "text": "左のペインを閉じる", "keys": ["Ctrl", "B"] } ] }
        ]
    }
}
