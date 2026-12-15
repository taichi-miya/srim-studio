import QtQuick
import Theme

// ボタン。文言は「押すと何が起きるか」を言う（例「3 件を実行」）。
// kind: primary（画面に 1 つだけ）／secondary／quiet／danger（主ボタンから離して置く）
Rectangle {
    id: root
    property string text: ""
    property string kind: "secondary"
    property string icon: ""
    property var keys: []               // 例 ["Ctrl", "D"]。ボタンの右端に小さく出す
    property bool hovered: false        // 見本で状態を見せるため（本物のホバーは hot）
    property bool showFocus: false
    readonly property bool hot: hovered || hh.hovered
    property bool compact: false
    signal clicked()
    opacity: enabled ? 1 : 0.4
    activeFocusOnTab: true
    Keys.onReturnPressed: if (enabled) root.clicked()
    Keys.onEnterPressed: if (enabled) root.clicked()
    Keys.onSpacePressed: if (enabled) root.clicked()
    HoverHandler { id: hh; enabled: root.enabled }

    readonly property color _fg: kind === "primary" ? Theme.accentText
                               : kind === "danger" ? Theme.danger : Theme.text

    implicitHeight: compact ? 28 : Theme.controlHeight
    implicitWidth: content.implicitWidth + (compact ? 24 : 36)
    radius: height / 2                 // 丸い形（design/reel）
    color: kind === "primary" ? Theme.accent
         : kind === "secondary" ? (Theme.dark ? Theme.surfaceRaised : Theme.surface)
         : (hot ? Theme.hover : "transparent")
    border.width: kind === "secondary" || kind === "danger" ? Theme.lineWidth : 0
    border.color: Theme.dark ? Theme.line : Theme.alpha(Theme.text, 0.10)

    Rectangle {   // ホバー：わずかに沈める（主ボタンも同じ考え方）
        anchors.fill: parent
        radius: parent.radius
        visible: root.hot && root.kind !== "quiet"
        color: root.kind === "primary" ? Theme.alpha(Theme.accentText, 0.08) : Theme.hover
    }

    Row {
        id: content
        anchors.centerIn: parent
        spacing: 8
        Icon {
            visible: root.icon.length > 0
            name: root.icon
            color: root._fg
            anchors.verticalCenter: parent.verticalCenter
        }
        MixedText {
            visible: root.text.length > 0
            text: root.text
            medium: true
            color: root._fg
            anchors.verticalCenter: parent.verticalCenter
        }
        Row {
            visible: root.keys.length > 0
            spacing: 2
            anchors.verticalCenter: parent.verticalCenter
            Repeater {
                model: root.keys
                Keycap { required property string modelData; key: modelData; onAccent: root.kind === "primary" }
            }
        }
    }

    FocusRing { visible: root.showFocus || root.activeFocus; targetRadius: root.radius }

    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        onPressed: root.forceActiveFocus()
        onClicked: root.clicked()
    }
}
