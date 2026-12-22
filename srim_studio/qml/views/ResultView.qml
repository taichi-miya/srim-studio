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
            text: root.error !== "" ? i18n.t1("analysis.empty.title_error")
                : root.none ? i18n.t1("analysis.empty.title_none")
                : i18n.t1("analysis.empty.title_pick")
        }
        UiText {
            objectName: "result.empty"
            width: parent.width; wrapMode: Text.Wrap
            color: root.error !== "" ? Theme.danger : Theme.textMuted
            text: root.error !== "" ? i18n.t("analysis.empty.text_error", { error: root.error })
                : root.none ? i18n.t1("analysis.empty.text_none")
                : i18n.t1("analysis.empty.text_pick")
        }
        Column {
            width: parent.width
            spacing: Theme.space1
            visible: !root.none && root.error === ""
            UiText { text: i18n.t1("analysis.empty.steps"); role: "caption"; medium: true }
            UiText {
                objectName: "result.emptySteps"
                width: parent.width; wrapMode: Text.Wrap
                role: "caption"; muted: true
                text: (backend.leftCollapsed ? "1. " + i18n.t1("analysis.empty.step_open_list") + "\n2. " : "1. ")
                      + i18n.t1("analysis.empty.step_pick") + "\n"
                      + (backend.leftCollapsed ? "3. " : "2. ") + i18n.t1("analysis.empty.step_phi")
            }
        }
        Flow {
            width: parent.width
            spacing: Theme.space2
            AppButton {
                objectName: "result.openLatest"
                visible: !root.none && root.latest.id !== ""
                kind: "primary"
                text: i18n.t1("analysis.empty.open_latest")
                onClicked: backend.openResult(root.latest.id, 0)
            }
            AppButton {
                objectName: "result.showList"
                visible: backend.leftCollapsed
                kind: "secondary"; icon: "sidebar"
                text: i18n.t1("analysis.empty.open_list")
                onClicked: backend.leftCollapsed = false
            }
            AppButton {
                objectName: "result.loadFolder"
                kind: root.none ? "primary" : "secondary"; icon: "folder"
                text: i18n.t1("analysis.empty.load_folder")
                onClicked: backend.runCommand("result.load")
            }
            AppButton {
                objectName: "result.toSetup"
                visible: root.none
                kind: "quiet"
                text: i18n.t1("analysis.empty.to_setup")
                onClicked: backend.mode = "setup"
            }
        }
        MixedText {
            objectName: "result.latestNote"
            visible: !root.none && root.latest.id !== ""
            maxWidth: parent.width
            role: "caption"; muted: true
            text: i18n.t("analysis.empty.latest", { title: root.latest.title, subtitle: root.latest.subtitle })
        }
    }
}
