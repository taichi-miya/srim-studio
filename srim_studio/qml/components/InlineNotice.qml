import QtQuick
import Theme

// 操作した場所に出す一言（変化盲を防ぐ）。tone: info／success／danger。動きは出るときの短いフェードだけ。
Row {
    id: root
    property string text: ""
    property string tone: "info"
    property string action: ""          // 例「元に戻す」
    spacing: 6
    Icon {
        anchors.verticalCenter: parent.verticalCenter
        name: root.tone === "success" ? "check" : "info"
        color: root.tone === "success" ? Theme.success : root.tone === "danger" ? Theme.danger : Theme.textMuted
    }
    MixedText {
        anchors.verticalCenter: parent.verticalCenter
        text: root.text
        role: "caption"
        color: root.tone === "danger" ? Theme.danger : Theme.textMuted
    }
    UiText {
        visible: root.action.length > 0
        anchors.verticalCenter: parent.verticalCenter
        text: root.action
        role: "caption"
        medium: true
        color: Theme.accent
    }
}
