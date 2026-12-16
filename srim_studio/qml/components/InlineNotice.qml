import QtQuick
import Theme

// 操作した場所に出す一言（変化盲を防ぐ）。tone: info／success／danger。動きは出るときの短いフェードだけ。
Row {
    id: root
    property string text: ""
    property string tone: "info"
    property string actionLabel: ""     // ボタンの表示（例「元に戻す」）。コードは backend.notice.action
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
        visible: root.actionLabel.length > 0
        anchors.verticalCenter: parent.verticalCenter
        text: root.actionLabel
        role: "caption"
        medium: true
        color: Theme.accent
    }
}
