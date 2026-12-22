import QtQuick
import Theme

// ペインの幅を変えるつまみ（ペインの内側の縁に置く）。
// ドラッグで幅を変え（動かしているあいだは moved、離したら committed）、ダブルクリックで既定の幅に戻す（reset）。
// フォーカスがあるときは ←／→（Ctrl+Alt を付けても同じ）で 16 px、Shift で 64 px ずつ。Enter・Home で既定の幅。
// sign：右へ動かすと幅が増えるなら 1（左のペイン）、減るなら -1（右のペイン）。座標は窓の座標で取る（つまみ自身が動くため）。
Item {
    id: root
    property int value: 0
    property int minValue: 0
    property int maxValue: 100000
    property int sign: 1
    property string label: ""
    readonly property bool active: area.pressed || area.containsMouse || activeFocus
    signal moved(int w)
    signal committed(int w)
    signal reset()
    width: 8
    activeFocusOnTab: visible
    Accessible.role: Accessible.Separator
    Accessible.name: i18n.t("shell.splitter.name", {"label": label})

    function clamp(w) { return Math.max(minValue, Math.min(maxValue, Math.round(w))) }

    Rectangle {
        objectName: root.objectName + ".line"
        anchors.horizontalCenter: parent.horizontalCenter
        width: area.pressed ? 3 : 2
        height: parent.height
        radius: 1
        color: Theme.signalLine
        opacity: root.active ? 1 : 0
        Behavior on opacity { enabled: !Theme.reduceMotion; NumberAnimation { duration: Theme.durShort } }
    }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.SplitHCursor
        preventStealing: true
        property real startX: 0
        property int startW: 0
        property bool dragged: false
        function sceneX(m) { return area.mapToItem(null, m.x, m.y).x }
        onPressed: (m) => { startX = sceneX(m); startW = root.value; dragged = false }
        onPositionChanged: (m) => {
            if (!pressed) return;
            var dx = sceneX(m) - startX;
            if (Math.abs(dx) >= 1) dragged = true;
            if (dragged) root.moved(root.clamp(startW + root.sign * dx));
        }
        onReleased: (m) => { if (dragged) root.committed(root.clamp(startW + root.sign * (sceneX(m) - startX))); dragged = false }
        onCanceled: { if (dragged) root.committed(root.value); dragged = false }
        onDoubleClicked: { dragged = false; root.reset() }
    }
    Keys.onPressed: (e) => {
        if (e.key === Qt.Key_Left || e.key === Qt.Key_Right) {
            var d = (e.key === Qt.Key_Right ? 1 : -1) * root.sign * ((e.modifiers & Qt.ShiftModifier) ? 64 : 16);
            root.committed(root.clamp(root.value + d));
            e.accepted = true;
        } else if (e.key === Qt.Key_Home || e.key === Qt.Key_Return || e.key === Qt.Key_Enter) {
            root.reset();
            e.accepted = true;
        }
    }
}
