import QtQuick
import Theme

// 見積もりの段の印（backend.run.estimateSteps：[{ key, label, state（done／now／todo／skip）}]）と、進みの分からない帯。
// いまの段は計算中の印（BusyMark）が回り、済みは灰の点、これからは白抜きの点。段がまだ分からない間は見出しの横で印が回る。
// その下に、進みの分からない帯（青い短い帯が流れ続ける。見積もりは何 % 進んだかを出せないので、いつもこの帯）。
// 3 計算の待ちの帯から切り出した部品（計算の画面の作り替えで、ダイアログなどへそのまま移せる）。
Column {
    id: root
    property var steps: []
    property string title: i18n.t1("calc.task3.title")
    property bool active: true                 // 見積もり中（印と帯が動く）
    property int barWidth: 480
    property bool showBar: true                // 進みの分からない帯（見積もりの窓は経過から出す帯を別に置くので外す）
    readonly property bool anyNow: steps.some(function (s) { return s.state === "now" })
    spacing: Theme.space2

    Row {
        spacing: Theme.space2
        BusyMark {
            objectName: "estimateSteps.busy"
            size: 14
            active: root.active && !root.anyNow
            visible: active
            anchors.verticalCenter: parent.verticalCenter
        }
        UiText { text: root.title; role: "bodyStrong"; anchors.verticalCenter: parent.verticalCenter; rightPadding: Theme.space2 }
        Repeater {
            model: root.steps
            Row {
                required property var modelData
                required property int index
                objectName: "estimateStep." + modelData.key
                spacing: 6
                Rectangle {
                    visible: index > 0
                    width: 18; height: 1; color: Theme.line
                    anchors.verticalCenter: parent.verticalCenter
                }
                Item {
                    width: 14; height: 14
                    anchors.verticalCenter: parent.verticalCenter
                    BusyMark {
                        objectName: "estimateStep." + modelData.key + ".busy"
                        anchors.centerIn: parent
                        size: 14
                        active: root.active && modelData.state === "now"
                        visible: active
                    }
                    Rectangle {
                        visible: !(root.active && modelData.state === "now")
                        anchors.centerIn: parent
                        width: 10; height: 10; radius: 5
                        color: modelData.state === "now" ? Theme.signal : modelData.state === "done" ? Theme.textMuted : "transparent"
                        border.width: modelData.state === "todo" || modelData.state === "skip" ? 1 : 0
                        border.color: Theme.textMuted
                    }
                }
                UiText {
                    anchors.verticalCenter: parent.verticalCenter
                    text: modelData.state === "skip" ? i18n.t("calc.steps.skip", { label: modelData.label })
                          : modelData.state === "done" ? i18n.t("calc.steps.done", { label: modelData.label }) : modelData.label
                    role: "caption"
                    medium: modelData.state === "now"
                    muted: modelData.state !== "now"
                    color: modelData.state === "now" ? Theme.signal : Theme.textMuted
                }
            }
        }
    }
    ProgressBar {
        objectName: "estimateBar"
        width: root.barWidth
        indeterminate: true
        visible: root.active && root.showBar
    }
}
