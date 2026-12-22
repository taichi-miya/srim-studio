import QtQuick
import QtQuick.Templates as T
import Theme

// スクロールできる所に付ける細いバー（feedback 40 行目：スクロールできることが一目でわかるように）。
// 使い方：Flickable・ListView・GridView の中に `T.ScrollBar.vertical: AppScrollBar {}`（横は .horizontal と
// orientation: Qt.Horizontal）。中身が収まらないときだけ出て、いつも見えている（隠れない）。ふだんは細く、
// ホバー・ドラッグで太くなる。つまみをドラッグ、溝を押すとそこへ送る。色は Theme だけ。
T.ScrollBar {
    id: root
    readonly property bool wide: hovered || pressed
    readonly property int thin: 4
    readonly property int thick: 8
    readonly property int edge: 2                     // カードの縁とのすき間
    readonly property bool needed: size < 1.0

    policy: T.ScrollBar.AsNeeded
    visible: needed && policy !== T.ScrollBar.AlwaysOff
    minimumSize: 0.08
    padding: edge
    topPadding: vertical ? Theme.space2 : edge        // 縦のバーは上下を少し空ける（カードの角丸にかからない）
    bottomPadding: vertical ? Theme.space2 : edge
    leftPadding: vertical ? edge : Theme.space2
    rightPadding: vertical ? edge : Theme.space2
    implicitWidth: vertical ? thick + 2 * edge : 100
    implicitHeight: vertical ? 100 : thick + 2 * edge
    hoverEnabled: true
    Accessible.role: Accessible.ScrollBar
    Accessible.name: vertical ? i18n.t1("shell.scroll.vertical") : i18n.t1("shell.scroll.horizontal")

    background: Rectangle {
        // 溝：ふだんは出さず、ホバー・ドラッグのときだけ淡く
        x: root.vertical ? root.width - width - root.edge : root.leftPadding
        y: root.vertical ? root.topPadding : root.height - height - root.edge
        width: root.vertical ? (root.wide ? root.thick : root.thin) : root.availableWidth
        height: root.vertical ? root.availableHeight : (root.wide ? root.thick : root.thin)
        radius: Math.min(width, height) / 2
        color: Theme.track
        opacity: root.wide ? 1 : 0
        Behavior on opacity { enabled: !Theme.reduceMotion; NumberAnimation { duration: Theme.durShort } }
    }
    contentItem: Item {
        implicitWidth: root.vertical ? root.thick : 40
        implicitHeight: root.vertical ? 40 : root.thick
        Rectangle {
            objectName: "scrollThumb"
            // つまみ：細いときもバーの右（下）端にそろえ、太くなるときは内側へ広がる
            x: root.vertical ? parent.width - width : 0
            y: root.vertical ? 0 : parent.height - height
            width: root.vertical ? (root.wide ? root.thick : root.thin) : parent.width
            height: root.vertical ? parent.height : (root.wide ? root.thick : root.thin)
            radius: Math.min(width, height) / 2
            color: root.pressed ? Theme.alpha(Theme.text, 0.75) : root.hovered ? Theme.alpha(Theme.text, 0.62) : Theme.strongLine   // ふだんも面に対して 3:1 前後
            Behavior on width { enabled: !Theme.reduceMotion && root.vertical; NumberAnimation { duration: Theme.durShort } }
            Behavior on height { enabled: !Theme.reduceMotion && !root.vertical; NumberAnimation { duration: Theme.durShort } }
        }
    }
}
