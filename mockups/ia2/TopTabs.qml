import QtQuick
import Theme
import components

// 上端のタブの帯（高さ 40）。左＝アプリ名とモードの切り替え（準備／分析、Ctrl+1／Ctrl+2）。
// その右＝開いている文書のタブ（準備ではシーケンス、分析では結果）。設定はタブとして開き、いつも右端。
// 右端＝コマンド（Ctrl+K）と設定（Ctrl+,）。いまのタブは中央と同じ地（surface）で、下の線が切れてつながる。
Rectangle {
    id: root
    property int mode: 0                  // 0 準備 ／ 1 分析
    property var tabs: []                 // [{ "title", "icon", "dirty", "formulas", "preview" }]
    property int current: 0
    property int splitX: 272              // 左ペインの幅にそろえる
    height: 40
    color: Theme.bg

    Rectangle { y: parent.height - 1; width: parent.width; height: 1; color: Theme.line }

    // アプリ名とモード
    Glyph { x: 16; anchors.verticalCenter: parent.verticalCenter; name: "block"; color: Theme.text }
    UiText { x: 40; anchors.verticalCenter: parent.verticalCenter; text: "SRIM Studio"; role: "bodyStrong" }
    Segmented {
        x: root.splitX - width - 12
        anchors.verticalCenter: parent.verticalCenter
        width: 112
        small: true
        model: ["準備", "分析"]
        currentIndex: root.mode
    }
    Rectangle { x: root.splitX; width: 1; height: parent.height; color: Theme.line }

    // 文書のタブ
    Row {
        x: root.splitX + 1
        height: parent.height
        Repeater {
            model: root.tabs
            Item {
                id: tab
                required property var modelData
                required property int index
                readonly property bool on: index === root.current
                readonly property bool pinnedRight: modelData.icon === "gear"
                width: lbl.width + 72
                height: root.height
                Rectangle {
                    anchors.fill: parent
                    anchors.bottomMargin: tab.on ? 0 : 1
                    color: tab.on ? Theme.surface : "transparent"
                }
                Rectangle { visible: tab.on; width: parent.width; height: 2; color: Theme.accent }
                Rectangle { x: parent.width - 1; width: 1; height: parent.height - 1; color: Theme.line }
                Glyph {
                    x: 14; anchors.verticalCenter: parent.verticalCenter
                    name: tab.modelData.icon
                    color: tab.on ? Theme.text : Theme.textMuted
                }
                MixedText {
                    id: lbl
                    x: 38; anchors.verticalCenter: parent.verticalCenter
                    text: tab.modelData.title
                    role: "body"
                    medium: tab.on
                    muted: !tab.on || tab.modelData.preview === true
                    formulas: tab.modelData.formulas !== false
                }
                // 変更あり＝点、なければ閉じる ×（いまのタブだけ）
                Rectangle {
                    visible: tab.modelData.dirty === true
                    x: parent.width - 22; anchors.verticalCenter: parent.verticalCenter
                    width: 7; height: 7; radius: 3.5
                    color: tab.on ? Theme.text : Theme.textMuted
                }
                Icon {
                    visible: tab.on && tab.modelData.dirty !== true
                    x: parent.width - 26; anchors.verticalCenter: parent.verticalCenter
                    width: 14; height: 14
                    name: "close"
                }
            }
        }
        Item {
            width: 36; height: root.height
            Icon { anchors.centerIn: parent; name: "plus" }
        }
    }

    // 右端
    Row {
        anchors.right: parent.right
        anchors.rightMargin: 12
        anchors.verticalCenter: parent.verticalCenter
        spacing: 8
        Row {
            spacing: 6
            anchors.verticalCenter: parent.verticalCenter
            Icon { name: "search"; anchors.verticalCenter: parent.verticalCenter }
            UiText { text: "コマンド"; role: "caption"; muted: true; anchors.verticalCenter: parent.verticalCenter }
            Keycap { key: "Ctrl"; anchors.verticalCenter: parent.verticalCenter }
            Keycap { key: "K"; anchors.verticalCenter: parent.verticalCenter }
        }
        Item { width: 8; height: 1 }
        Glyph { name: "gear"; anchors.verticalCenter: parent.verticalCenter }
    }
}
