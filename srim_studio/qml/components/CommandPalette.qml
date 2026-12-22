import QtQuick
import Theme

// Ctrl+K のコマンドパレット。下の画面は scrim で一段沈め、パレットだけを前に出す（図と地）。
// groups: [{ title, items: [{ text, keys: [], current: bool, danger: bool }] }]
Item {
    id: root
    property string query: ""             // 入力で自分でも更新する。初期値は固定の値で渡し、変化は onQueryChanged で受ける
    property string placeholder: i18n.t1("commands.palette.placeholder")
    property var groups: []
    property int paletteWidth: 640
    property int paletteTop: 112
    property int currentIndex: _flaggedIndex()   // 全グループを通した行の番号。見本では current: true の行
    signal triggered(string commandId)
    signal closed()
    onActiveFocusChanged: if (activeFocus && !input.activeFocus) input.forceActiveFocus()
    onGroupsChanged: currentIndex = _flaggedIndex()

    function _items() {
        var out = [];
        for (var g = 0; g < groups.length; g++) for (var i = 0; i < groups[g].items.length; i++) out.push(groups[g].items[i]);
        return out;
    }
    function _flaggedIndex() {
        var all = _items();
        for (var i = 0; i < all.length; i++) if (all[i].current === true) return i;
        return 0;
    }
    function offsetOf(group) {
        var n = 0;
        for (var g = 0; g < group; g++) n += groups[g].items.length;
        return n;
    }
    function _move(d) {
        var n = _items().length;
        if (n > 0) currentIndex = Math.max(0, Math.min(n - 1, currentIndex + d));
    }
    function _fire(i) {
        var all = _items();
        if (i >= 0 && i < all.length && all[i].id !== undefined) triggered(all[i].id);
    }
    // 一致した文字を太く（大文字小文字は区別しない）。query が空なら null
    function parts(text) {
        var q = query.trim();
        var at = q.length ? text.toLowerCase().indexOf(q.toLowerCase()) : -1;
        if (at < 0) return null;
        return [text.substring(0, at), text.substring(at, at + q.length), text.substring(at + q.length)];
    }

    Rectangle { anchors.fill: parent; color: Theme.scrim }

    Shadow {
        x: panel.x; y: panel.y; width: panel.width; height: panel.height
        radius: Theme.radiusM
        depth: 20
        offsetY: 8
        strength: Theme.dark ? 0.9 : 0.16
    }
    Rectangle {
        id: panel
        x: Math.round((root.width - root.paletteWidth) / 2)
        y: root.paletteTop
        width: root.paletteWidth
        height: col.implicitHeight
        radius: Theme.radiusM
        color: Theme.dark ? Theme.surfaceRaised : Theme.surface
        border.width: 1
        border.color: Theme.dark ? Theme.alpha(Theme.text, 0.10) : Theme.line

        Column {
            id: col
            width: parent.width

            Item {   // 入力欄
                width: parent.width
                height: 52
                Icon { id: glass; name: "search"; x: 18; anchors.verticalCenter: parent.verticalCenter; color: Theme.textMuted }
                UiText {
                    id: q
                    visible: input.text.length === 0 || !input.activeFocus && !root.activeFocus
                    anchors.left: glass.right
                    anchors.leftMargin: 10
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.query.length ? root.query : root.placeholder
                    role: "title"
                    font.weight: Theme.weightRegular
                    muted: root.query.length === 0
                }
                TextInput {
                    id: input
        activeFocusOnTab: true
                    opacity: activeFocus ? 1 : 0   // 見えなくても Tab では止まれるように
                    anchors.left: glass.right
                    anchors.leftMargin: 10
                    anchors.right: escKey.left
                    anchors.rightMargin: 10
                    anchors.verticalCenter: parent.verticalCenter
                    clip: true
                    text: root.query
                    color: Theme.text
                    selectionColor: Theme.selection
                    selectedTextColor: Theme.text
                    font.family: Theme.fontSans
                    font.pixelSize: Theme.title
                    font.weight: Theme.weightRegular
                    onTextEdited: root.query = text
                    onAccepted: root._fire(root.currentIndex)
                    Keys.onUpPressed: root._move(-1)
                    Keys.onDownPressed: root._move(1)
                    Keys.onEscapePressed: root.closed()
                }
                Rectangle {   // 見本用の静止したカーソル（本物の入力中は TextInput のカーソル）
                    visible: !input.activeFocus
                    x: root.query.length ? q.x + q.implicitWidth + 1 : q.x - 1
                    width: 1.5; height: 20; color: Theme.accent
                    anchors.verticalCenter: parent.verticalCenter
                }
                Keycap { id: escKey; key: "Esc"; anchors.right: parent.right; anchors.rightMargin: 16; anchors.verticalCenter: parent.verticalCenter }
            }
            Rectangle { width: parent.width; height: 1; color: Theme.line }

            Column {
                width: parent.width
                topPadding: 6
                bottomPadding: 6
                Repeater {
                    model: root.groups
                    Column {
                        id: grp
                        required property int index
                        required property var modelData
                        readonly property int groupIndex: index
                        width: parent.width
                        Item {
                            width: parent.width
                            height: 30
                            MixedText { x: 18; anchors.bottom: parent.bottom; anchors.bottomMargin: 6; text: grp.modelData.title; role: "caption"; muted: true; medium: true }
                        }
                        Repeater {
                            model: grp.modelData.items
                            Item {
                                id: it
                                required property int index
                                required property var modelData
                                readonly property int flat: root.offsetOf(grp.groupIndex) + index
                                readonly property bool isCurrent: flat === root.currentIndex
                                readonly property var hit: root.parts(it.modelData.text)   // 1 行に 1 回だけ求める
                                width: parent.width
                                height: 36
                                MouseArea {
                                    anchors.fill: parent
                                    onClicked: root._fire(it.flat)
                                }
                                Rectangle {
                                    x: 6; width: parent.width - 12; height: parent.height
                                    radius: Theme.radiusS
                                    color: it.isCurrent ? Theme.selection : "transparent"
                                }
                                Rectangle {
                                    visible: it.isCurrent
                                    x: 6; width: 2; height: 20; radius: 1
                                    anchors.verticalCenter: parent.verticalCenter
                                    color: Theme.accent
                                }
                                MixedText {
                                    visible: it.hit === null
                                    x: 18
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: it.modelData.text
                                    underscores: String(it.modelData.id).indexOf("|") < 0   // 名前を探して出た行（open|…）は文字どおり
                                    color: it.modelData.danger ? Theme.danger : Theme.text
                                }
                                Row {   // 一致した文字を太く
                                    visible: it.hit !== null
                                    x: 18
                                    anchors.verticalCenter: parent.verticalCenter
                                    Repeater {
                                        model: it.hit || []
                                        UiText {
                                            required property int index
                                            required property string modelData
                                            text: modelData
                                            font.weight: index === 1 ? Theme.weightStrong : Theme.weightRegular
                                            color: it.modelData.danger ? Theme.danger : Theme.text
                                        }
                                    }
                                }
                                UiText {
                                    visible: it.modelData.hint !== undefined
                                    anchors.right: keyRow.left
                                    anchors.rightMargin: 12
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: it.modelData.hint || ""
                                    role: "caption"
                                    muted: true
                                }
                                Row {
                                    id: keyRow
                                    anchors.right: parent.right
                                    anchors.rightMargin: 18
                                    anchors.verticalCenter: parent.verticalCenter
                                    spacing: 2
                                    Repeater {
                                        model: it.modelData.keys || []
                                        Keycap { required property string modelData; key: modelData }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            Rectangle { width: parent.width; height: 1; color: Theme.line }
            Item {
                width: parent.width
                height: 40
                Row {
                    x: 18
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 6
                    Keycap { key: "↑" }
                    Keycap { key: "↓" }
                    UiText { text: i18n.t1("commands.palette.select"); role: "caption"; muted: true; anchors.verticalCenter: parent.verticalCenter }
                    Item { width: 12; height: 1 }
                    Keycap { key: "Enter" }
                    UiText { text: i18n.t1("commands.palette.run"); role: "caption"; muted: true; anchors.verticalCenter: parent.verticalCenter }
                }
                UiText {
                    anchors.right: parent.right
                    anchors.rightMargin: 18
                    anchors.verticalCenter: parent.verticalCenter
                    text: i18n.t1("commands.palette.name_hint")
                    role: "caption"
                    muted: true
                }
            }
        }
    }
}
