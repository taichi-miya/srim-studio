import QtQuick
import Theme
import components

// タイトルバーの右端（⚙ の左）の札（設計 TM00_CS02 §6.5）。いま進めている章のバッジの影と輪。認定のあとは 4 つの小さな形を 2 × 2 に。
// 「あとで」と答えたときは小さな点（未読の印）。押すとカード（バッジのケース）。
Item {
    id: root
    objectName: "tour.profile"
    readonly property var p: backend.tour.progress
    readonly property var chs: p.chapters || []
    readonly property bool certified: (p.certifiedAt || "") !== ""
    readonly property var cur: {
        var id = p.current || "";
        for (var i = 0; i < chs.length; i++) if (chs[i].id === id) return chs[i];
        for (var j = 0; j < chs.length; j++) if (chs[j].earnedAt === "") return chs[j];
        return chs.length ? chs[0] : ({});
    }
    readonly property string label: certified ? i18n.t("tour.certified_at", {date: p.certifiedAt})
                                    : i18n.t("tour.profile.badges", {n: p.badges || 0})
    signal clicked()
    width: 28; height: 28
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: label
    Keys.onReturnPressed: root.clicked()
    Keys.onSpacePressed: root.clicked()
    Rectangle { anchors.fill: parent; radius: Theme.radiusS; color: ph.hovered ? Theme.hover : "transparent" }
    GymBadge {
        visible: !root.certified
        anchors.centerIn: parent
        implicitWidth: 22
        kind: root.cur.badge || "crystal"
        progress: root.cur.ring || 0
        earned: (root.cur.earnedAt || "") !== ""
    }
    Grid {          // 認定のあと：4 つの小さな形
        visible: root.certified
        anchors.centerIn: parent
        columns: 2; spacing: 1
        Repeater {
            model: root.chs
            GymBadge { required property var modelData; implicitWidth: 11; ring: false; kind: modelData.badge; earned: true }
        }
    }
    Rectangle {
        objectName: "tour.profile.dot"
        visible: root.p.dot === true
        x: parent.width - 8; y: 3
        width: 7; height: 7; radius: 3.5
        color: Theme.accent
    }
    HoverHandler { id: ph }
    TapHandler { onTapped: root.clicked() }
    FocusRing { visible: root.activeFocus; targetRadius: Theme.radiusS }
    Rectangle {   // ホバーの一言
        visible: ph.hovered
        z: 10
        x: parent.width - width; y: parent.height + 6
        width: tip.implicitWidth + 16; height: 26
        radius: Theme.radiusS
        color: Theme.dark ? Theme.surfaceRaised : Theme.surface
        border.width: Theme.lineWidth; border.color: Theme.line
        UiText { id: tip; anchors.centerIn: parent; text: root.label; role: "caption" }
    }
}
