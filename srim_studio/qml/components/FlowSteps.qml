import QtQuick
import Theme

// 作業の順番の案内（材料 → ビーム → 計算 → 結果）。中央の上端に 1 本。押すとその段へ戻れる（案内であって、順番を強制しない）。
// done は「その段で何かを選んでいる」（✓）。current は今の段（強調色）。details は段の横に弱い色で書く一言（例「SiO2」）。
Item {
    id: root
    property var labels: [i18n.t1("shell.kind.material"), i18n.t1("shell.kind.beam"), i18n.t1("shell.kind.calc"), i18n.t1("shell.kind.result")]
    property var done: [false, false, false, false]
    property var details: ["", "", "", ""]
    property var detailFormulas: [true, false, true, true]   // 段の横の一言を化学式として下付きにするか
    property int current: 0
    signal stepClicked(int index)
    implicitHeight: 40
    implicitWidth: 600

    Row {
        id: row
        x: Theme.space6
        anchors.verticalCenter: parent.verticalCenter
        spacing: Theme.space1
        Repeater {
            model: root.labels.length
            Row {
                id: step
                required property int index
                readonly property bool isCurrent: index === root.current
                readonly property bool isDone: root.done[index] === true
                spacing: Theme.space1
                Item {
                    objectName: "flowStep." + step.index
                    width: inner.implicitWidth + 2 * Theme.space2
                    height: 28
                    activeFocusOnTab: true
                    Keys.onReturnPressed: root.stepClicked(step.index)
                    Keys.onSpacePressed: root.stepClicked(step.index)
                    Rectangle {
                        anchors.fill: parent
                        radius: height / 2
                        color: step.isCurrent ? Theme.signal : (sh.hovered ? Theme.hover : "transparent")   // いまの段＝ライムの丸い札
                    }
                    HoverHandler { id: sh }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.stepClicked(step.index) }
                    FocusRing { visible: parent.activeFocus; targetRadius: Theme.radiusS }
                    Row {
                        id: inner
                        anchors.centerIn: parent
                        spacing: Theme.space1
                        UiText {
                            anchors.verticalCenter: parent.verticalCenter
                            text: String(step.index + 1)
                            role: "caption"
                            numeric: true
                            color: step.isCurrent ? Theme.signalText : Theme.textMuted
                        }
                        MixedText {
                            anchors.verticalCenter: parent.verticalCenter
                            text: root.labels[step.index]
                            medium: step.isCurrent
                            color: step.isCurrent ? Theme.signalText : Theme.text
                        }
                        Icon {
                            objectName: "flowStep." + step.index + ".done"
                            visible: step.isDone && !step.isCurrent
                            anchors.verticalCenter: parent.verticalCenter
                            name: "check"
                            color: Theme.success
                        }
                        MixedText {
                            visible: text.length > 0
                            anchors.verticalCenter: parent.verticalCenter
                            text: root.details[step.index] || ""
                            formulas: root.detailFormulas[step.index] !== false
                            role: "caption"
                            muted: !step.isCurrent
                            color: step.isCurrent ? Theme.signalText : Theme.textMuted   // 青の上は signalText（明るい＝白・暗い＝紺）
                            maxWidth: 160
                        }
                    }
                }
                Icon {
                    visible: step.index < root.labels.length - 1
                    anchors.verticalCenter: parent.verticalCenter
                    name: "chevronRight"
                    color: Theme.textMuted
                }
            }
        }
    }
}
