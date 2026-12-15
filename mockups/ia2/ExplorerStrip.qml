import QtQuick
import Theme
import components

// 中央の上：いまの段の部品棚（エクスプローラーのように）。見出しの行に 検索・表示の切り替え（並べる／詳細）・新しく作る。
// icons＝絵つきの札を 3 列 × 2 段、details＝表（列見出し＋行）。選んだもの＝強調色の薄い地。
// 押すとこのシーケンスの「いまのバッチ」に入る（ダブルクリック＝インスペクターで編集）。
Item {
    id: root
    property string title: "材料"
    property int count: 0
    property string viewMode: "icons"
    property var items: []                 // [{ "name", "detail", "kind", "layers", "stop", "lanes", "nf", "cols": [] }]
    property int selected: 0
    property var columns: []               // details の列 [{ "t", "w", "num" }]
    property string newLabel: "新しい材料"
    property string more: ""

    // 見出し
    Item {
        id: head
        width: parent.width
        height: 32
        Row {
            anchors.verticalCenter: parent.verticalCenter
            spacing: 8
            UiText { text: root.title; role: "bodyStrong" }
            UiText { text: root.count + " 件"; role: "caption"; muted: true; anchors.baseline: parent.children[0].baseline }
        }
        Row {
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            spacing: 8
            SearchField { width: 150; height: 28; placeholder: root.title.length > 4 ? "検索" : root.title + "を検索" }
            Rectangle {   // 表示の切り替え（並べる／詳細）
                width: 60; height: 28; radius: Theme.radiusS; color: Theme.segmentTrack
                Repeater {
                    model: ["grid", "list"]
                    Rectangle {
                        required property int index
                        required property string modelData
                        readonly property bool on: (index === 0) === (root.viewMode === "icons")
                        x: 2 + index * 28; y: 2; width: 28; height: 24
                        radius: Theme.radiusS - 2
                        color: on ? (Theme.dark ? Theme.surfaceRaised : Theme.surface) : "transparent"
                        border.width: on ? 1 : 0
                        border.color: Theme.dark ? Theme.line : Theme.alpha(Theme.text, 0.08)
                        Glyph { anchors.centerIn: parent; name: modelData; color: parent.on ? Theme.text : Theme.textMuted }
                    }
                }
            }
            AppButton { kind: "quiet"; compact: true; icon: "plus"; text: root.newLabel; height: 28 }
        }
    }

    // 並べる
    Grid {
        visible: root.viewMode === "icons"
        y: head.height + 8
        width: parent.width
        columns: 3
        columnSpacing: 6
        rowSpacing: 6
        Repeater {
            model: root.items.slice(0, 6)
            Rectangle {
                id: tile
                required property var modelData
                required property int index
                readonly property bool on: index === root.selected
                width: (root.width - 12) / 3
                height: 64
                radius: Theme.radiusS
                color: on ? Theme.selection : "transparent"
                border.width: 0
                border.color: Theme.line
                Thumb {
                    x: 8; anchors.verticalCenter: parent.verticalCenter
                    kind: tile.modelData.kind
                    layers: tile.modelData.layers || []
                    stop: tile.modelData.stop || 0.6
                    lanes: tile.modelData.lanes || 4
                }
                MixedText { x: 56; y: 12; text: tile.modelData.name || ""; medium: true; maxWidth: tile.width - 64; formulas: tile.modelData.nf !== true }
                MixedText { x: 56; y: 36; text: tile.modelData.detail || ""; role: "caption"; muted: true; maxWidth: tile.width - 64; formulas: false }
            }
        }
    }
    UiText {
        visible: root.viewMode === "icons" && root.more !== ""
        anchors.right: parent.right
        y: head.height + 8 + 2 * 64 + 6 + 6
        text: root.more; role: "caption"; muted: true
    }

    // 詳細
    Column {
        visible: root.viewMode === "details"
        y: head.height + 8
        width: parent.width
        Rectangle {
            width: parent.width; height: 28; radius: Theme.radiusS; color: Theme.surfaceRaised
            Row {
                x: 8; anchors.verticalCenter: parent.verticalCenter
                Item { width: 28; height: 1 }
                Repeater {
                    model: root.columns
                    Item {
                        required property var modelData
                        width: modelData.w; height: 18
                        UiText { text: modelData.t; role: "caption"; muted: true; anchors.right: modelData.num ? parent.right : undefined; anchors.rightMargin: 12 }
                    }
                }
            }
        }
        Repeater {
            model: root.items
            Rectangle {
                id: row
                required property var modelData
                required property int index
                readonly property bool on: index === root.selected
                width: root.width; height: 32
                radius: Theme.radiusS
                color: on ? Theme.selection : "transparent"
                Rectangle { visible: !row.on; y: parent.height - 1; width: parent.width; height: 1; color: Theme.line }
                Row {
                    x: 8; anchors.verticalCenter: parent.verticalCenter
                    Item {
                        width: 20; height: 20
                        Thumb { scale: 0.5; transformOrigin: Item.TopLeft; kind: row.modelData.kind; layers: row.modelData.layers || []; stop: row.modelData.stop || 0.6; lanes: row.modelData.lanes || 4 }
                    }
                    Item { width: 8; height: 1 }
                    Repeater {
                        model: row.modelData.cols
                        Item {
                            required property var modelData
                            required property int index
                            width: root.columns[index].w; height: 20
                            MixedText {
                                anchors.right: root.columns[parent.index].num ? parent.right : undefined
                                anchors.rightMargin: 12
                                anchors.verticalCenter: parent.verticalCenter
                                text: parent.modelData
                                role: parent.index === 0 ? "body" : "caption"
                                medium: parent.index === 0
                                muted: parent.index > 0
                                formulas: parent.index === 0
                            }
                        }
                    }
                }
            }
        }
    }
}
