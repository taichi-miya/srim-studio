import QtQuick
import QtQuick.Window
import Theme
import components

// 初回起動の言語選択。2 言語を同時に出すので i18n は通さず、文は Python から渡す。
Window {
    id: win
    objectName: "languagePicker"
    title: "SRIM Studio"
    width: 360
    height: 330
    minimumWidth: width
    maximumWidth: width
    minimumHeight: height
    maximumHeight: height
    visible: true
    color: Theme.bg

    property string promptJa: ""
    property string promptEn: ""
    property string laterJa: ""
    property string laterEn: ""
    property var languages: []          // [{code, name}]
    property string selected: ""
    signal chosen(string code)

    Item {
        anchors.fill: parent
        focus: true
        Keys.onReturnPressed: win.chosen(win.selected)
        Keys.onEnterPressed: win.chosen(win.selected)

        Column {
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: Theme.space5 }
            spacing: Theme.space2

            Text {
                width: parent.width
                text: win.promptJa
                font { family: Theme.fontSans; pixelSize: Theme.title; weight: Theme.weightStrong }
                color: Theme.text
                wrapMode: Text.WordWrap
            }
            Text {
                width: parent.width
                text: win.promptEn
                font { family: Theme.fontSans; pixelSize: Theme.title; weight: Theme.weightStrong }
                color: Theme.text
                wrapMode: Text.WordWrap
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
                    height: Theme.controlHeight + Theme.space2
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
                        font { family: Theme.fontSans; pixelSize: Theme.body; weight: opt.on ? Theme.weightStrong : Theme.weightRegular }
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
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: Theme.space5 }
            spacing: Theme.space3
            Text {
                width: parent.width
                text: win.laterJa + "\n" + win.laterEn
                font { family: Theme.fontSans; pixelSize: Theme.caption; weight: Theme.weightRegular }
                color: Theme.textMuted
                wrapMode: Text.WordWrap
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
