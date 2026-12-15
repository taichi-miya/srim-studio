import QtQuick
import QtQuick.Window
import Theme

// 浮く面（周期表・単位の一覧など）。窓のいちばん上の層に重ねて出すので、回せる面（clip）で切れない。
// 置き場所は anchorItem の下。下に入らなければ上に出し、窓の端からはみ出さないように寄せる。
// 外を押す・Esc・Tab で閉じ、フォーカスを returnFocus（既定は anchorItem）に戻す。中身は子として書く。
Item {
    id: root
    property Item anchorItem: null
    property Item returnFocus: anchorItem
    property bool open: false
    property int pad: Theme.space3
    property int gap: 6
    default property alias content: holder.data
    readonly property alias box: box
    signal closed()
    width: 0
    height: 0

    function show() { place(); open = true }
    function close() {
        if (!open) return;
        open = false;
        if (returnFocus) returnFocus.forceActiveFocus();
        closed();
    }
    function place() {
        var L = host;
        if (!L || !anchorItem) return;
        var p = anchorItem.mapToItem(L, 0, 0);
        var w = box.width, h = box.height, m = Theme.space2;
        var x = Math.max(m, Math.min(p.x, L.width - w - m));
        var below = p.y + anchorItem.height + gap;
        var y = below + h <= L.height - m ? below : Math.max(m, p.y - gap - h);
        box.x = x;
        box.y = y;
    }

    readonly property Item host: root.Window.window ? root.Window.window.contentItem : null
    // Tab などでフォーカスが面の外へ出たら閉じる（開いたまま取り残さない。フォーカスは移った先のまま）
    Connections {
        target: root.Window.window
        ignoreUnknownSignals: true
        function onActiveFocusItemChanged() {
            if (!root.open) return;
            for (var p = root.Window.window.activeFocusItem; p; p = p.parent) if (p === box) return;
            root.open = false;
            root.closed();
        }
    }

    Item {
        id: overlay
        parent: root.host ? root.host : root
        anchors.fill: parent
        visible: root.open
        z: 95
        // 外を押したら閉じる（下の部品には届けない）。ホイールも吸う（開いたまま下が動かない）
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.AllButtons
            onPressed: (m) => { m.accepted = true; root.close() }
            onWheel: (w) => { w.accepted = true }
        }
        Shadow { x: box.x; y: box.y; width: box.width; height: box.height; radius: box.radius }
        Rectangle {
            id: box
            objectName: root.objectName.length ? root.objectName + ".box" : ""
            width: holder.childrenRect.width + 2 * root.pad
            height: holder.childrenRect.height + 2 * root.pad
            radius: Theme.radiusM
            color: Theme.dark ? Theme.surfaceRaised : Theme.surface
            border.width: Theme.lineWidth
            border.color: Theme.line
            onWidthChanged: if (root.open) root.place()
            onHeightChanged: if (root.open) root.place()
            MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; onWheel: (w) => { w.accepted = true } }
            Item {
                id: holder
                x: root.pad
                y: root.pad
                width: childrenRect.width
                height: childrenRect.height
            }
            // Esc は窓の Shortcut（インスペクターを閉じるなど）より先にここで受ける
            Keys.onShortcutOverride: (e) => { if (e.key === Qt.Key_Escape) e.accepted = true }
            Keys.onEscapePressed: root.close()
        }
    }
}
