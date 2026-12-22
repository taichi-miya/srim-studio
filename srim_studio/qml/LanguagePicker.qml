import QtQuick
import QtQuick.Window
import Theme
import components

// 初回起動の言語選択。選べる言語を全部同時に出すので i18n は通さず、文は Python から渡す。
Window {
    id: win
    objectName: "languagePicker"
    title: "SRIM Studio"
    width: 360
    readonly property int fitHeight: Math.max(330, Math.ceil(head.implicitHeight + foot.implicitHeight + 2 * Theme.space5 + 22))   // 言語が増えた分だけ高くする（選択肢と下の一言の間は 22）
    minimumWidth: width
    maximumWidth: width
    height: fitHeight
    minimumHeight: fitHeight
    maximumHeight: fitHeight
    visible: false
    Component.onCompleted: {            // 並べ終えて高さが決まってから出す（出した後に大きさが変わらない）
        head.forceLayout(); laters.forceLayout(); foot.forceLayout();
        visible = true;
    }
    color: Theme.bg

    property var texts: []              // [{code, prompt, later}]：問いと下の一言。その言語の書体で描く
    property var languages: []          // [{code, name}]
    property string selected: ""
    readonly property int optionHeight: Theme.controlHeight + Theme.space2
    signal chosen(string code)

    Item {
        anchors.fill: parent
        focus: true
        Keys.onReturnPressed: win.chosen(win.selected)
        Keys.onEnterPressed: win.chosen(win.selected)

        Column {
            id: head
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: Theme.space5 }
            spacing: Theme.space2

            Repeater {
                model: win.texts
                delegate: Text {
                    required property var modelData
                    width: parent.width
                    text: modelData.prompt
                    font { family: Theme.fontSansFor(modelData.code); pixelSize: Theme.title; weight: Theme.weightStrong }
                    color: Theme.text
                    wrapMode: Text.WordWrap
                }
            }
            Item { width: 1; height: Theme.space2 }

            Repeater {
                model: win.languages
                delegate: Rectangle {
                    id: opt
                    required property var modelData
                    readonly property bool on: win.selected === modelData.code
                    objectName: "languagePicker.option." + modelData.code
                    width: parent.width
                    height: win.optionHeight
                    radius: Theme.radiusS
                    color: on ? Theme.surface : "transparent"
                    border.width: on ? 2 : Theme.lineWidth
                    border.color: on ? Theme.accent : Theme.fieldBorder
                    activeFocusOnTab: true
                    Accessible.role: Accessible.RadioButton
                    Accessible.name: modelData.name
                    Accessible.checked: on
                    Keys.onSpacePressed: win.selected = modelData.code
                    FocusRing { visible: opt.activeFocus; targetRadius: opt.radius }
                    Text {
                        anchors { left: parent.left; leftMargin: Theme.space4; verticalCenter: parent.verticalCenter }
                        text: opt.modelData.name
                        font { family: Theme.fontSansFor(opt.modelData.code); pixelSize: Theme.body; weight: opt.on ? Theme.weightStrong : Theme.weightRegular }
                        color: Theme.text
                    }
                    MouseArea {
                        anchors.fill: parent
                        onClicked: win.selected = opt.modelData.code
                    }
                }
            }
        }

        Column {
            id: foot
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: Theme.space5 }
            spacing: Theme.space3
            Column {
                id: laters
                width: parent.width
                Repeater {
                    model: win.texts
                    delegate: Text {
                        required property var modelData
                        width: parent.width
                        text: modelData.later
                        font { family: Theme.fontSansFor(modelData.code); pixelSize: Theme.caption; weight: Theme.weightRegular }
                        color: Theme.textMuted
                        wrapMode: Text.WordWrap
                    }
                }
            }
            AppButton {
                objectName: "languagePicker.ok"
                kind: "primary"
                text: "OK"
                anchors.right: parent.right
                onClicked: win.chosen(win.selected)
            }
        }
    }
}
