import QtQuick
import QtQuick.Templates as T
import Theme
import components

// 上端のタブの帯（高さ 40）。左＝アプリ名とモードの切り替え（準備／分析、Ctrl+1／Ctrl+2）。
// その右＝開いている文書のタブ（準備ではシーケンス、分析では結果）。設定はタブとして開き、いつも右端。
// 右端＝コマンド（Ctrl+K）と設定（Ctrl+,）。いまのタブは中央と同じ地（surface）で、上端に 2 px の強調色。
// タブの面は上の 2 つの角だけ丸い（Theme.radiusS。下は角のまま下の線・中央とつながる）。丸い矩形 1 枚を下へはみ出させて切る
// （ホバーの淡い色を重ね塗りしない）。上端の強調色も角に沿って細くなる。区切りの線は面のないタブの間だけ、短く。
// 実行中のタブは、左の印の代わりに計算中の印（BusyMark）が回る（いまのタブでも見える）。
Rectangle {
    id: root
    objectName: "topTabs"
    property int mode: 0                  // 0 準備 ／ 1 分析
    property var tabs: []                 // [{ "id", "title", "icon", "running", "muted" }]
    property string currentId: ""
    property int splitX: Theme.collectionWidth
    property bool canAdd: true
    property Component profile: null      // 右端（⚙ の左）の札（チュートリアル。Main.qml が渡す）
    signal modeChosen(int index)
    signal tabClicked(string id)
    signal tabClosed(string id)
    signal addClicked()
    signal paletteRequested()
    signal settingsRequested()
    height: 40
    color: Theme.bg
    readonly property int tabTop: 6       // タブの面の上端（上に地を残して、丸い角が見えるように）

    Rectangle { y: parent.height - 1; width: parent.width; height: 1; color: Theme.line }

    Glyph { x: 16; anchors.verticalCenter: parent.verticalCenter; name: "block"; color: Theme.text }
    UiText {    // 左のペインを細くしてモードの切り替えと重なるときは、アプリ名を出さない（印だけ）
        x: 40; anchors.verticalCenter: parent.verticalCenter; text: "SRIM Studio"; role: "bodyStrong"
        visible: x + implicitWidth + Theme.space2 <= root.splitX - 112 - 12
    }
    Segmented {
        objectName: "modeSwitch"
        x: root.splitX - width - 12
        anchors.verticalCenter: parent.verticalCenter
        width: 112
        small: true
        model: [i18n.t1("shell.mode.setup"), i18n.t1("shell.mode.analysis")]
        currentIndex: root.mode
        onActivated: (i) => root.modeChosen(i)
    }
    Rectangle { x: root.splitX; width: 1; height: parent.height; color: Theme.line }

    Flickable {
        x: root.splitX + 1
        width: right.x - x - 8
        height: parent.height
        contentWidth: tabRow.width
        clip: true
        T.ScrollBar.horizontal: AppScrollBar {}
        boundsBehavior: Flickable.StopAtBounds
        Row {
            id: tabRow
            height: root.height
            Repeater {
                model: root.tabs
                Item {
                    id: tab
                    required property var modelData
                    required property int index
                    readonly property bool on: modelData.id === root.currentId
                    readonly property bool nextOn: index + 1 < root.tabs.length && root.tabs[index + 1].id === root.currentId
                    objectName: "tab." + modelData.id
                    width: Math.min(260, lbl.implicitWidth + 72)
                    height: root.height
                    Item {          // 面：上の 2 つの角だけ丸い（丸い矩形を下へはみ出させて切る）
                        id: face
                        y: root.tabTop
                        width: parent.width
                        height: parent.height - y - (tab.on ? 0 : 1)
                        clip: true
                        Rectangle {
                            objectName: "tabShape"
                            visible: tab.on || th.hovered
                            width: parent.width
                            height: parent.height + radius
                            radius: Theme.radiusS
                            color: tab.on ? Theme.surface : Theme.hover
                        }
                        Item {      // いまのタブの上端の強調色（角に沿って細くなる 2 px）
                            visible: tab.on
                            width: parent.width
                            height: Theme.radiusS + 2
                            clip: true
                            Rectangle {
                                width: parent.width; height: 2 * Theme.radiusS + 4
                                radius: Theme.radiusS
                                color: Theme.accent
                            }
                            Rectangle {
                                y: 2
                                width: parent.width; height: 2 * Theme.radiusS + 4
                                radius: Theme.radiusS
                                color: Theme.surface
                            }
                        }
                    }
                    Rectangle {     // 区切り（面のないタブの間だけ）
                        visible: !tab.on && !tab.nextOn && !th.hovered
                        x: parent.width - 1; y: face.y + 8
                        width: 1; height: face.height - 16
                        color: Theme.line
                    }
                    Glyph {
                        visible: !tabBusy.visible
                        x: 14; anchors.verticalCenter: face.verticalCenter
                        name: tab.modelData.icon || "queue"
                        color: tab.on ? Theme.text : Theme.textMuted
                    }
                    BusyMark {      // 実行中＝計算中の印（ステータスバー・履歴と同じ形）
                        id: tabBusy
                        objectName: "tabBusy." + tab.modelData.id
                        active: tab.modelData.running === true
                        visible: active
                        size: 12
                        x: 16; anchors.verticalCenter: face.verticalCenter
                    }
                    MixedText {
                        id: lbl
                        x: 38; anchors.verticalCenter: face.verticalCenter
                        text: tab.modelData.title
                        role: "body"
                        medium: tab.on
                        muted: !tab.on || tab.modelData.muted === true
                        maxWidth: 260 - 72
                    }
                    HoverHandler { id: th }
                    TapHandler { onTapped: root.tabClicked(tab.modelData.id) }
                    // いまのタブとホバーしたタブは閉じる ×
                    Item {
                        objectName: "tabClose." + tab.modelData.id
                        visible: tab.on || th.hovered
                        x: parent.width - 30; anchors.verticalCenter: face.verticalCenter
                        width: 22; height: 22
                        Rectangle { anchors.fill: parent; radius: Theme.radiusXS; color: ch.hovered ? Theme.hover : "transparent" }
                        Icon { anchors.centerIn: parent; width: 14; height: 14; name: "close" }
                        HoverHandler { id: ch }
                        TapHandler { onTapped: root.tabClosed(tab.modelData.id) }
                    }
                }
            }
            Item {
                objectName: "tabAdd"
                visible: root.canAdd
                width: 36; height: root.height
                Rectangle { anchors.fill: parent; anchors.margins: 6; radius: Theme.radiusXS; color: ah.hovered ? Theme.hover : "transparent" }
                Icon { anchors.centerIn: parent; name: "plus" }
                HoverHandler { id: ah }
                TapHandler { onTapped: root.addClicked() }
            }
        }
    }

    Row {
        id: right
        anchors.right: parent.right
        anchors.rightMargin: 8
        anchors.verticalCenter: parent.verticalCenter
        spacing: 4
        Item {
            objectName: "paletteButton"
            width: pr.implicitWidth + 16; height: 28
            Rectangle { anchors.fill: parent; radius: Theme.radiusS; color: ph.hovered ? Theme.hover : "transparent" }
            Row {
                id: pr
                x: 8; anchors.verticalCenter: parent.verticalCenter
                spacing: 6
                Icon { name: "search"; anchors.verticalCenter: parent.verticalCenter }
                UiText { text: i18n.t1("shell.commands"); role: "caption"; muted: true; anchors.verticalCenter: parent.verticalCenter }
                Keycap { key: "Ctrl"; anchors.verticalCenter: parent.verticalCenter }
                Keycap { key: "K"; anchors.verticalCenter: parent.verticalCenter }
            }
            HoverHandler { id: ph }
            TapHandler { onTapped: root.paletteRequested() }
        }
        Loader {
            anchors.verticalCenter: parent.verticalCenter
            active: root.profile !== null
            sourceComponent: root.profile
        }
        Item {
            objectName: "settingsButton"
            width: 28; height: 28
            Rectangle { anchors.fill: parent; radius: Theme.radiusS; color: sh.hovered ? Theme.hover : "transparent" }
            Glyph { anchors.centerIn: parent; name: "gear" }
            HoverHandler { id: sh }
            TapHandler { onTapped: root.settingsRequested() }
        }
    }
}
