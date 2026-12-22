import QtQuick
import Theme
import components

// 左ペインを閉じた細い帯（Ctrl+B）。種類の 4 つを同じ順で残し、開き直したときの位置を変えない。
Rectangle {
    id: root
    objectName: "rail"
    color: Theme.bg
    signal paletteRequested()
    signal kindChosen()
    readonly property var kinds: ["material", "beam", "calc", "result"]

    AppButton {
        objectName: "railOpen"
        x: 14; y: 10; width: 28; kind: "quiet"; compact: true; icon: "sidebar"
        onClicked: backend.leftCollapsed = false
    }
    AppButton {
        objectName: "railPalette"
        x: 14; y: 46; width: 28; kind: "quiet"; compact: true; icon: "search"
        onClicked: root.paletteRequested()
    }
    Rectangle { x: 12; y: 86; width: parent.width - 24; height: Theme.lineWidth; color: Theme.line }
    Column {
        y: 96
        width: parent.width
        spacing: Theme.space1
        Repeater {
            model: [["layers", i18n.t1("shell.kind.material")], ["beam", i18n.t1("shell.kind.beam")], ["clock", i18n.t1("shell.kind.calc_short")], ["chart", i18n.t1("shell.kind.result")]]
            Item {
                id: cell
                required property int index
                required property var modelData
                readonly property bool current: root.kinds[index] === backend.currentKind
                objectName: "rail." + root.kinds[index]
                width: root.width
                height: 52
                Rectangle {
                    x: 6; width: parent.width - 12; height: parent.height
                    radius: Theme.radiusS
                    color: cell.current ? Theme.selection : (hh.hovered ? Theme.hover : "transparent")
                }
                Icon { anchors.horizontalCenter: parent.horizontalCenter; y: 9; name: cell.modelData[0]; color: cell.current ? Theme.accent : Theme.textMuted }
                MixedText {
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: 29
                    text: cell.modelData[1]
                    role: "caption"
                    medium: cell.current
                    color: cell.current ? Theme.accent : Theme.textMuted
                }
                HoverHandler { id: hh }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: { backend.currentKind = root.kinds[cell.index]; root.kindChosen() }
                }
            }
        }
    }
}
