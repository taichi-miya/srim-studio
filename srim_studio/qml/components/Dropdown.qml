import QtQuick
import Theme

// 一覧から 1 つ選ぶ欄（プルダウン）。欄の見た目で、押す・Enter・Space・Alt+↓ で一覧を開く。
// 一覧は ↑ ↓ で動かし Enter で決める、Esc・外を押すと閉じる。閉じている欄でも ↑ ↓ で前後に替えられる。
// model は文字の配列。選んだら activated(index) を出す（currentIndex は使う側が更新する）。
// 一覧の行の objectName は「<この欄の objectName>.opt.<文字>」。
Rectangle {
    id: root
    property var model: []
    property int currentIndex: 0
    property bool numeric: false              // 文字を数字の書体で（単位など）
    property alias popupOpen: pop.open
    property int hot: 0                       // 一覧で強調している行
    signal activated(int index)
    implicitWidth: 96
    implicitHeight: Theme.fieldHeight
    radius: Theme.radiusS
    color: hh.hovered ? Theme.hover : (Theme.dark ? Theme.surfaceRaised : Theme.surface)
    border.width: Theme.lineWidth
    border.color: Theme.fieldBorder
    opacity: enabled ? 1 : 0.4
    activeFocusOnTab: true

    function openList() { hot = Math.max(0, currentIndex); pop.show(); list.forceActiveFocus() }
    function choose(i) {
        if (i < 0 || i >= model.length) return;
        pop.close();
        if (i !== currentIndex) activated(i);
    }
    // ↑ ↓（Alt つきも）は窓の Shortcut（Alt+↑↓＝バッチの並べ替え）より先にこの欄で受ける
    Keys.onShortcutOverride: (e) => { if (e.key === Qt.Key_Down || e.key === Qt.Key_Up) e.accepted = true }
    Keys.onPressed: (e) => {
        if (e.key === Qt.Key_Return || e.key === Qt.Key_Enter || e.key === Qt.Key_Space
                || (e.key === Qt.Key_Down && (e.modifiers & Qt.AltModifier))) { openList(); e.accepted = true }
        else if (e.key === Qt.Key_Down && currentIndex < model.length - 1) { activated(currentIndex + 1); e.accepted = true }
        else if (e.key === Qt.Key_Up && currentIndex > 0) { activated(currentIndex - 1); e.accepted = true }
    }
    HoverHandler { id: hh; enabled: root.enabled }

    UiText {
        x: 8
        anchors.verticalCenter: parent.verticalCenter
        width: parent.width - 30
        elide: Text.ElideRight
        text: root.currentIndex >= 0 && root.currentIndex < root.model.length ? root.model[root.currentIndex] : ""
        numeric: root.numeric
    }
    Icon {
        anchors.right: parent.right
        anchors.rightMargin: 6
        anchors.verticalCenter: parent.verticalCenter
        name: "chevronDown"
        color: Theme.textMuted
    }
    FocusRing { visible: root.activeFocus; targetRadius: root.radius }
    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        onPressed: root.forceActiveFocus()
        onClicked: root.openList()
    }

    Popover {
        id: pop
        objectName: root.objectName.length ? root.objectName + ".popup" : ""
        anchorItem: root
        pad: Theme.space1
        Column {
            id: list
            width: Math.max(root.width, 96)
            focus: true
            Keys.onPressed: (e) => {
                if (e.key === Qt.Key_Down) { root.hot = Math.min(root.model.length - 1, root.hot + 1); e.accepted = true }
                else if (e.key === Qt.Key_Up) { root.hot = Math.max(0, root.hot - 1); e.accepted = true }
                else if (e.key === Qt.Key_Return || e.key === Qt.Key_Enter || e.key === Qt.Key_Space) { root.choose(root.hot); e.accepted = true }
                else if (e.key === Qt.Key_Tab) { pop.close(); e.accepted = true }
            }
            Repeater {
                model: root.model
                Rectangle {
                    id: opt
                    required property int index
                    required property var modelData
                    objectName: root.objectName.length ? root.objectName + ".opt." + modelData : ""
                    width: list.width
                    height: 28
                    radius: Theme.radiusXS
                    color: opt.index === root.hot ? Theme.selection : "transparent"
                    Icon {
                        x: 6
                        anchors.verticalCenter: parent.verticalCenter
                        visible: opt.index === root.currentIndex
                        name: "check"
                        color: Theme.text
                    }
                    UiText {
                        x: 28
                        anchors.verticalCenter: parent.verticalCenter
                        text: opt.modelData
                        numeric: root.numeric
                        medium: opt.index === root.currentIndex
                    }
                    HoverHandler { onHoveredChanged: if (hovered) root.hot = opt.index }
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.choose(opt.index)
                    }
                }
            }
        }
    }
}
