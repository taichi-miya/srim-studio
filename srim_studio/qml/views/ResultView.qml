import QtQuick
import Theme
import components

// 結果の中央。結果を 2 件以上選べば比較（CompareView）、1 件なら分析（AnalysisView）。切り替えだけをする。
// どれも選んでいないときは空の画面：結果がまだ無いのか、選べば開くのかを分けて、次にすることをボタンで出す（指摘 1-9）。
Item {
    id: root
    objectName: "resultView"
    readonly property bool compare: backend.compare.valid
    readonly property bool single: !compare && backend.analysis.valid
    readonly property int overlayClear: inner.item && inner.item.overlayClear !== undefined ? inner.item.overlayClear : 0
    readonly property string error: backend.analysis.error !== "" ? backend.analysis.error : backend.compare.error
    readonly property bool none: backend.resultCount === 0
    readonly property var latest: backend.latestResult

    Loader {
        id: inner
        anchors.fill: parent
        source: root.compare ? Qt.resolvedUrl("CompareView.qml") : root.single ? Qt.resolvedUrl("AnalysisView.qml") : ""
    }

    Column {
        id: empty
        objectName: "result.emptyState"
        visible: !root.compare && !root.single
        x: Theme.space6; y: Theme.space6
        width: Math.min(560, parent.width - 2 * Theme.space6)
        spacing: Theme.space3
        Icon { name: "chart"; color: Theme.textMuted }
        UiText {
            objectName: "result.emptyTitle"
            width: parent.width; wrapMode: Text.Wrap
            role: "title"
            text: root.error !== "" ? "この結果を開けませんでした"
                : root.none ? "まだ結果がありません"
                : "分析する結果を選んでください"
        }
        UiText {
            objectName: "result.empty"
            width: parent.width; wrapMode: Text.Wrap
            color: root.error !== "" ? Theme.danger : Theme.textMuted
            text: root.error !== "" ? root.error + "。左の一覧で別の結果を押すか、フォルダの中身（merged・VACANCY.txt・RANGE.txt）を確かめてください。"
                : root.none ? "準備で計算を実行すると、結果がここで分析できます（dpa・注入濃度・照射の計画）。"
                              + "SRIM で出した既存のフォルダ（VACANCY.txt と RANGE.txt があるもの）も読み込めます。"
                : "左の「実行の履歴」でバッチを、または「取り込んだ結果」を押すと、その結果がここに開きます。"
                  + "Ctrl を押しながら押すと、比べる結果に足せます。"
        }
        Column {
            width: parent.width
            spacing: Theme.space1
            visible: !root.none && root.error === ""
            UiText { text: "手順"; role: "caption"; medium: true }
            UiText {
                objectName: "result.emptySteps"
                width: parent.width; wrapMode: Text.Wrap
                role: "caption"; muted: true
                text: (backend.leftCollapsed ? "1. 左の細い帯の ▸（Ctrl+B）で一覧を開く\n2. " : "1. ")
                      + "一覧の結果を 1 件押す（実行の行を押して開くと、中のバッチが出ます）\n"
                      + (backend.leftCollapsed ? "3. " : "2. ") + "右の欄で照射量 Φ を入れると、dpa の図が出ます"
            }
        }
        Flow {
            width: parent.width
            spacing: Theme.space2
            AppButton {
                objectName: "result.openLatest"
                visible: !root.none && root.latest.id !== ""
                kind: "primary"
                text: "最新の結果を開く"
                onClicked: backend.openResult(root.latest.id, 0)
            }
            AppButton {
                objectName: "result.showList"
                visible: backend.leftCollapsed
                kind: "secondary"; icon: "sidebar"
                text: "一覧を開く"
                onClicked: backend.leftCollapsed = false
            }
            AppButton {
                objectName: "result.loadFolder"
                kind: root.none ? "primary" : "secondary"; icon: "folder"
                text: "フォルダから結果を読み込む"
                onClicked: backend.runCommand("result.load")
            }
            AppButton {
                objectName: "result.toSetup"
                visible: root.none
                kind: "quiet"
                text: "準備に戻って計算する"
                onClicked: backend.mode = "setup"
            }
        }
        MixedText {
            objectName: "result.latestNote"
            visible: !root.none && root.latest.id !== ""
            maxWidth: parent.width
            role: "caption"; muted: true
            text: "最新：" + root.latest.title + "（" + root.latest.subtitle + "）"
        }
    }
}
