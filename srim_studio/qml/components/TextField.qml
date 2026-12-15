import QtQuick
import Theme
// 文字の欄（化学式・名前・メモ）。Enter・フォーカスが外れたとき、変わっていれば edited を出す。Esc で元に戻す。
// 値は使う側が更新する。hint は欄の直下に出す一言（エラーなら hintDanger）。
Rectangle {
    id: root
    property string value: ""
    property string placeholder: ""
    property string hint: ""
    property bool hintDanger: false
    property bool readOnly: false
    property bool selectOnFocus: true
    property string fontRole: "sans"          // sans | num
    signal edited(string text)
    signal accepted()
    signal blurred()
    signal engaged()                          // 押した・フォーカスが入った
    readonly property alias input: input
    property string _base: ""
    implicitWidth: 200
    implicitHeight: Theme.fieldHeight
    radius: Theme.radiusS
    color: Theme.dark ? Theme.surfaceRaised : Theme.surface
    border.width: Theme.lineWidth
    border.color: Theme.fieldBorder
    onValueChanged: if (!input.activeFocus) input.text = value
    onActiveFocusChanged: if (activeFocus && !input.activeFocus) input.forceActiveFocus()
    function _commit() {
        if (input.text !== _base) { var t = input.text; _base = t; edited(t) }
    }
    TextInput {
        id: input
        activeFocusOnTab: true
        anchors.fill: parent
        anchors.leftMargin: 8
        anchors.rightMargin: 8
        verticalAlignment: TextInput.AlignVCenter
        readOnly: root.readOnly
        clip: true
        selectByMouse: true
        text: root.value
        color: Theme.text
        selectionColor: Theme.selection
        selectedTextColor: Theme.text
        font.family: root.fontRole === "num" ? Theme.fontNum : Theme.fontSans
        font.pixelSize: Theme.body
        font.weight: Theme.weightRegular
        onActiveFocusChanged: {
            if (activeFocus) { root._base = text; if (root.selectOnFocus) selectAll(); root.engaged() }
            else { root._commit(); root.blurred() }
        }
        onAccepted: { root._commit(); root.accepted() }
        Keys.onEscapePressed: { text = root._base; focus = false; root.focus = false }
    }
    UiText {
        visible: input.text.length === 0 && root.placeholder.length > 0
        anchors.left: parent.left
        anchors.leftMargin: 8
        anchors.verticalCenter: parent.verticalCenter
        text: root.placeholder
        muted: true
    }
    FocusRing { visible: input.activeFocus; targetRadius: root.radius }
    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.IBeamCursor
        onPressed: (m) => { if (input.activeFocus) { m.accepted = false; root.engaged() } else input.forceActiveFocus() }
    }
    UiText {
        objectName: root.objectName.length ? root.objectName + ".hint" : ""
        visible: root.hint.length > 0
        anchors.top: parent.bottom
        anchors.topMargin: 4
        anchors.left: parent.left
        width: Math.max(root.width, 320)
        wrapMode: Text.Wrap
        text: root.hint
        role: "caption"
        color: root.hintDanger ? Theme.danger : Theme.textMuted
    }
}
