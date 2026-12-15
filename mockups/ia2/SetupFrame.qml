import QtQuick
import Theme
import components

// 準備の中央の上の部分（4 つの段で同じ位置・同じ大きさ）。
// 上端＝段の案内（1 材料 → 2 ビーム → 3 計算 → 4 シーケンス）。その下の帯＝左に模式図（216 × 208、いつも見える）、右にいまの段の部品棚。
// 帯の下（contentY から）は各段の編集の場所。
Item {
    id: root
    property int step: 0
    property int stage: 1
    property real n: 4
    property string caption: ""
    property var details: ["", "", "", ""]
    property var done: [false, false, false, false]
    default property alias explorer: slot.data
    readonly property int pad: Theme.space5
    readonly property int bandY: 52
    readonly property int bandH: 208
    readonly property int contentY: bandY + bandH + Theme.space5

    FlowSteps {
        x: -8
        width: parent.width
        height: 44
        labels: ["材料", "ビーム", "計算", "シーケンス"]
        current: root.step
        done: root.done
        details: root.details
        detailFormulas: [true, false, false, false]
    }
    Rectangle { y: 44; width: parent.width; height: 1; color: Theme.line }

    // 模式図
    Rectangle {
        id: card
        x: root.pad; y: root.bandY + 8
        width: 216; height: root.bandH - 8
        radius: Theme.radiusS
        color: "transparent"
        border.width: 1
        border.color: Theme.line
        UiText { x: 12; y: 8; text: "いまのバッチ"; role: "caption"; muted: true }
        Scene {
            x: 12; y: 30
            width: parent.width - 24
            height: parent.height - 30 - 34
            compact: true
            animate: false
            stage: root.stage
            n: root.n
        }
        MixedText {
            x: 12; y: parent.height - 26
            text: root.caption
            role: "caption"
            maxWidth: parent.width - 24
        }
    }

    Item {
        id: slot
        x: card.x + card.width + Theme.space5
        y: root.bandY
        width: root.width - x - root.pad
        height: root.bandH
    }

    Rectangle { x: root.pad; y: root.bandY + root.bandH + 12; width: root.width - 2 * root.pad; height: 1; color: Theme.line }
}
