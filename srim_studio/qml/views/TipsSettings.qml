import QtQuick
import QtQuick.Templates as T
import Theme
import components

// 設定 → Tips：計算を待つ間に流す「照射の Tips」。NotebookLM の出力（「## 見出し」→ 本文 →「出典: …」）か JSON を貼り付け、
// 読めたカードを下で確かめてから取り込む。出典の無いカードは取り込まない。同じ見出しがあれば、上書きするかを 1 枚ずつ選ぶ。
// 保存先はこの PC のアプリのデータフォルダだけ（backend.tipStore。core/tips.py・docs/design/tips.md）。
Column {
    id: root
    objectName: "settings.tips"
    readonly property var store: backend.tipStore
    property bool open: false
    property var pv: ({ "cards": [], "rejected": [], "ignored": "", "conflicts": 0 })
    property var overwrite: ({})              // 見出し → true（上書きする）
    property string result: ""
    property bool armedClear: false
    readonly property int importable: pv.cards.filter(function (c) { return !c.conflict || root.overwrite[c.title] === true }).length
    spacing: Theme.space3

    function reparse() { pv = store.preview(input.text); overwrite = ({}); if (input.text !== "") result = "" }
    Timer { id: debounce; interval: 300; onTriggered: root.reparse() }

    MixedText { text: i18n.t1("settings.tips.title"); role: "bodyStrong" }
    UiText {
        objectName: "settings.tips.count"
        width: parent.width; wrapMode: Text.Wrap
        text: i18n.t("settings.tips.count", {total: root.store.bundledCount + root.store.userCount, user: root.store.userCount})
        role: "caption"; muted: true
    }
    Row {
        spacing: Theme.space2
        AppButton {
            objectName: "settings.tips.paste"
            kind: "secondary"
            text: root.open ? i18n.t1("settings.tips.paste_close") : i18n.t1("settings.tips.paste")
            onClicked: { root.open = !root.open; if (root.open) input.forceActiveFocus() }
        }
        AppButton {
            objectName: "settings.tips.clear"
            visible: root.store.userCount > 0
            kind: "danger"; compact: true; height: 34
            text: root.armedClear ? i18n.tn("settings.tips.clear_armed", root.store.userCount, {}) : i18n.t1("settings.tips.clear")
            onClicked: {
                if (root.armedClear) { root.armedClear = false; root.store.clearUser() }
                else { root.armedClear = true; disarm.restart() }
            }
        }
    }
    Timer { id: disarm; interval: 4000; onTriggered: root.armedClear = false }

    // 貼り付けの欄
    Column {
        visible: root.open
        width: parent.width
        spacing: Theme.space2
        UiText {
            width: parent.width; wrapMode: Text.Wrap
            text: i18n.t1("settings.tips.format")
            role: "caption"; muted: true
        }
        Rectangle {
            id: box
            width: parent.width
            height: 200
            radius: Theme.radiusS
            color: Theme.dark ? Theme.surfaceRaised : Theme.surface
            border.width: Theme.lineWidth
            border.color: input.activeFocus ? Theme.focus : Theme.fieldBorder
            Flickable {
                id: flick
                anchors.fill: parent
                anchors.margins: Theme.space2
                contentWidth: width
                contentHeight: input.contentHeight
                clip: true
                T.ScrollBar.vertical: AppScrollBar {}
                boundsBehavior: Flickable.StopAtBounds
                function ensureVisible(r) {
                    if (contentY >= r.y) contentY = r.y;
                    else if (contentY + height <= r.y + r.height) contentY = r.y + r.height - height;
                }
                TextEdit {
                    id: input
                    objectName: "settings.tips.input"
                    width: flick.width
                    wrapMode: TextEdit.Wrap
                    selectByMouse: true
                    color: Theme.text
                    selectionColor: Theme.selection
                    selectedTextColor: Theme.text
                    font.family: Theme.fontSans
                    font.pixelSize: Theme.body
                    textFormat: TextEdit.PlainText
                    onTextChanged: debounce.restart()
                    onCursorRectangleChanged: flick.ensureVisible(cursorRectangle)
                }
                UiText {
                    visible: input.text === ""
                    text: i18n.t1("settings.tips.placeholder")
                    role: "body"; muted: true
                }
            }
        }

        // 読めたカード（確かめる）
        UiText {
            objectName: "settings.tips.summary"
            visible: input.text.trim() !== ""
            width: parent.width; wrapMode: Text.Wrap
            text: i18n.tn("settings.tips.summary_read", root.pv.cards.length, {})
                  + (root.pv.rejected.length ? i18n.tn("settings.tips.summary_rejected", root.pv.rejected.length, {}) : "")
                  + (root.pv.conflicts ? i18n.tn("settings.tips.summary_conflicts", root.pv.conflicts, {}) : "")
                  + (root.pv.ignored ? i18n.t1("settings.tips.summary_ignored") : "")
            role: "caption"; medium: true
        }
        Repeater {
            model: root.pv.cards
            Rectangle {
                required property var modelData
                required property int index
                objectName: "settings.tips.card." + index
                width: root.width
                height: cardCol.height + 2 * Theme.space3
                radius: Theme.radiusS
                color: "transparent"
                border.width: Theme.lineWidth
                border.color: Theme.line
                Column {
                    id: cardCol
                    x: Theme.space3; y: Theme.space3
                    width: parent.width - 2 * Theme.space3
                    spacing: 4
                    UiText { width: parent.width; wrapMode: Text.Wrap; text: modelData.title; role: "bodyStrong" }
                    UiText { width: parent.width; wrapMode: Text.Wrap; text: modelData.body }
                    UiText { width: parent.width; wrapMode: Text.Wrap; text: modelData.citation; role: "caption"; muted: true }
                    Repeater {
                        model: modelData.warnings
                        UiText { required property var modelData; width: cardCol.width; wrapMode: Text.Wrap; text: i18n.t("settings.tips.warning", {text: modelData}); role: "caption"; color: Theme.danger }
                    }
                    Row {
                        visible: modelData.conflict === true
                        spacing: Theme.space2
                        Toggle {
                            objectName: "settings.tips.overwrite." + index
                            checked: root.overwrite[modelData.title] === true
                            onToggled: (v) => { var o = Object.assign({}, root.overwrite); o[modelData.title] = v; root.overwrite = o }
                        }
                        UiText { anchors.verticalCenter: parent.verticalCenter; text: i18n.t1("settings.tips.overwrite"); role: "caption" }
                    }
                }
            }
        }
        Repeater {
            model: root.pv.rejected
            UiText {
                required property var modelData
                required property int index
                objectName: "settings.tips.rejected." + index
                width: root.width; wrapMode: Text.Wrap
                text: i18n.t("settings.tips.rejected", {title: modelData.title || "", reason: modelData.reason})
                role: "caption"; color: Theme.danger
            }
        }
        Row {
            spacing: Theme.space3
            AppButton {
                objectName: "settings.tips.import"
                kind: "primary"
                enabled: root.importable > 0
                text: i18n.tn("settings.tips.import", root.importable, {})
                onClicked: {
                    var titles = Object.keys(root.overwrite).filter(function (k) { return root.overwrite[k] === true });
                    var r = root.store.commit(input.text, titles);
                    root.result = r.error !== "" ? r.error : i18n.t("settings.tips.result", {added: r.added, replaced: r.replaced, skipped: r.skipped});
                    if (r.error === "") { input.text = ""; root.open = false }
                }
            }
            UiText { objectName: "settings.tips.result"; anchors.verticalCenter: parent.verticalCenter; text: root.result; role: "caption"; muted: true }
        }
    }
    UiText { visible: !root.open && root.result !== ""; text: root.result; role: "caption"; muted: true }
}
