import QtQuick
import Theme

// 一覧の検索欄。
Rectangle {
    id: root
    property string placeholder: i18n.t1("shell.search.placeholder")
    property string text: ""
    property var keys: []
    property bool showFocus: false
    signal textEdited(string text)        // 入力のたびに出す。text は使う側が更新する
    onActiveFocusChanged: if (activeFocus && !input.activeFocus) input.forceActiveFocus()
    onTextChanged: if (input.text !== text) input.text = text
    implicitHeight: Theme.controlHeight
    radius: Theme.radiusS
    color: Theme.dark ? Theme.surfaceRaised : Theme.surface
    border.width: Theme.lineWidth
    border.color: Theme.fieldBorder

    Icon {
        id: glass
        name: "search"
        x: 10
        anchors.verticalCenter: parent.verticalCenter
    }
    UiText {
        id: ph
        visible: input.text.length === 0
        anchors.left: glass.right
        anchors.leftMargin: 8
        anchors.right: keysRow.visible ? keysRow.left : parent.right
        anchors.rightMargin: 8
        anchors.verticalCenter: parent.verticalCenter
        elide: Text.ElideRight
        text: root.placeholder
        muted: true
    }
    TextInput {
        id: input
        activeFocusOnTab: true
        anchors.left: glass.right
        anchors.leftMargin: 8
        anchors.right: keysRow.visible ? keysRow.left : parent.right
        anchors.rightMargin: 8
        anchors.verticalCenter: parent.verticalCenter
        clip: true
        text: root.text
        color: Theme.text
        selectionColor: Theme.selection
        selectedTextColor: Theme.text
        font.family: Theme.fontSans
        font.pixelSize: Theme.body
        font.weight: Theme.weightRegular
        onTextEdited: root.textEdited(text)
        Keys.onEscapePressed: { if (text.length) { text = ""; root.text = ""; root.textEdited("") } }
    }
    Row {
        id: keysRow
        visible: root.keys.length > 0 && input.text.length === 0
        anchors.right: parent.right
        anchors.rightMargin: 6
        anchors.verticalCenter: parent.verticalCenter
        spacing: 2
        Repeater {
            model: root.keys
            Keycap { required property string modelData; key: modelData }
        }
    }
    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.IBeamCursor
        onPressed: (m) => { input.forceActiveFocus(); m.accepted = false }
    }
    FocusRing { visible: root.showFocus || input.activeFocus; targetRadius: root.radius }
}
