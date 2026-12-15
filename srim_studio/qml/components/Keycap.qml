import QtQuick
import Theme

// キーボードのキー 1 つ（例 Ctrl, K）。ショートカットの表示に使う。
Rectangle {
    id: root
    property string key: "K"
    property bool onAccent: false       // 主ボタン（強調色の面）の上に置くとき
    implicitWidth: Math.max(20, label.implicitWidth + 10)
    implicitHeight: 20
    radius: Theme.radiusXS
    color: onAccent ? "transparent" : (Theme.dark ? Theme.surfaceRaised : Theme.surface)
    border.width: Theme.lineWidth
    border.color: onAccent ? Theme.alpha(Theme.accentText, 0.45) : Theme.line

    UiText {
        id: label
        anchors.centerIn: parent
        text: root.key
        role: "caption"
        numeric: true
        color: root.onAccent ? Theme.alpha(Theme.accentText, 0.85) : Theme.textMuted
    }
}
