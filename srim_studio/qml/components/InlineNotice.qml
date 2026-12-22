import QtQuick
import Theme

// 操作した場所に出す一言（変化盲を防ぐ）。tone: info／success／danger。動きは出るときの短いフェードだけ。
Row {
    id: root
    property string text: ""
    property string tone: "info"
    property string actionLabel: ""     // ボタンの表示（例「元に戻す」）。コードは backend.notice.action
    property real wrapWidth: 0          // 0 以外なら、ボタンも入れてこの幅で文を折り返す（長い文）
    readonly property bool wrap: wrapWidth > 0
    function onAction(x, y) {           // この点がボタンの上か（まわり 8 px まで）
        var p = action.mapFromItem(root, x, y);
        return action.visible && p.x >= -8 && p.y >= -8 && p.x <= action.width + 8 && p.y <= action.height + 8;
    }
    spacing: wrap ? Theme.space3 : 6
    Icon {
        id: mark
        anchors.verticalCenter: parent.verticalCenter
        name: root.tone === "success" ? "check" : "info"
        color: root.tone === "success" ? Theme.success : root.tone === "danger" ? Theme.danger : Theme.textMuted
    }
    MixedText {
        visible: !root.wrap
        anchors.verticalCenter: parent.verticalCenter
        text: root.text
        role: "caption"
        color: root.tone === "danger" ? Theme.danger : Theme.textMuted
    }
    UiText {
        visible: root.wrap
        anchors.verticalCenter: parent.verticalCenter
        width: Math.min(implicitWidth, root.wrapWidth - mark.width - (action.visible ? action.width + root.spacing : 0) - root.spacing)
        text: root.wrap ? root.text : ""
        role: "caption"
        font.family: Theme.fontSans     // ほかの言語の名前が入っても、文はいまの言語の書体（無い字だけ同梱のほかの書体）
        wrapMode: Text.WordWrap
        color: root.tone === "danger" ? Theme.danger : Theme.textMuted
    }
    UiText {
        id: action
        visible: root.actionLabel.length > 0
        anchors.verticalCenter: parent.verticalCenter
        text: root.actionLabel
        role: "caption"
        medium: true
        color: Theme.accent
    }
}
