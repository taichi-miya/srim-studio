import QtQuick
import Theme
import components

// 初回起動で 1 回だけ聞くダイアログ（docs/design/tutorial.md §4）。受ける／あとで／受けない。Esc は「あとで」と同じ。
// 受けなくても、計算と分析はすべて使える。入り口は右上の札・設定・Ctrl+K「チュートリアル」に残る。
Item {
    id: root
    objectName: "firstLaunch"
    readonly property var tour: backend.tour
    readonly property bool busy: tour.busy
    property bool held: false           // ほかの案内（SRIM の取り込み）を先に出しているあいだは待つ
    visible: tour.firstLaunchPending && !held
    z: 95
    onVisibleChanged: if (visible) Qt.callLater(function () { acceptBtn.visible ? acceptBtn.forceActiveFocus() : laterBtn.forceActiveFocus() })
    Component.onCompleted: if (visible) Qt.callLater(function () { acceptBtn.visible ? acceptBtn.forceActiveFocus() : laterBtn.forceActiveFocus() })

    function answer(a) {
        if (a === "accepted" && root.busy) {
            backend.tour.answerFirstLaunch("later");
            backend.notifyText(i18n.t1("tour.first.busy_notice"), "info");
            return;
        }
        backend.tour.answerFirstLaunch(a);
    }

    Shortcut { sequence: "Escape"; enabled: root.visible; onActivated: root.answer("later") }
    Rectangle { anchors.fill: parent; color: Theme.scrim }
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; onWheel: (w) => w.accepted = true }
    Shadow { x: card.x; y: card.y; width: card.width; height: card.height; radius: Theme.radiusL; depth: 16; offsetY: 6; strength: Theme.dark ? 0.6 : 0.14 }
    FocusScope {
        id: card
        objectName: "firstLaunch.card"
        width: 520
        height: col.implicitHeight + 2 * Theme.space5
        anchors.centerIn: parent
        Accessible.role: Accessible.Dialog
        Accessible.name: i18n.t1("tour.first.welcome")
        Keys.onEscapePressed: root.answer("later")
        Rectangle { anchors.fill: parent; radius: Theme.radiusL; color: Theme.dark ? Theme.surfaceRaised : Theme.surface; border.width: Theme.lineWidth; border.color: Theme.line }
        Column {
            id: col
            x: Theme.space5; y: Theme.space5
            width: parent.width - 2 * Theme.space5
            spacing: Theme.space3
            UiText { text: i18n.t1("tour.first.welcome"); role: "title" }
            UiText {
                width: parent.width; wrapMode: Text.Wrap
                text: i18n.t("tour.first.intro", {minutes: String(Math.round(root.tour.progress.totalMinutes || 53))})
            }
            UiText {
                width: parent.width; wrapMode: Text.Wrap
                text: i18n.t1("tour.first.flow")
            }
            UiText { width: parent.width; wrapMode: Text.Wrap; text: i18n.t1("tour.first.optional") }
            UiText {
                objectName: "firstLaunch.noSrim"
                visible: !root.tour.srimAvailable
                width: parent.width; wrapMode: Text.Wrap
                text: i18n.t1("tour.first.no_srim")
                role: "caption"; muted: true
            }
            Row {
                spacing: Theme.space2
                AppButton {
                    id: acceptBtn
                    objectName: "firstLaunch.accept"
                    kind: "primary"
                    text: root.busy ? i18n.t1("tour.first.accept_busy") : i18n.t1("tour.first.accepted")
                    onClicked: root.answer("accepted")
                }
                AppButton { id: laterBtn; objectName: "firstLaunch.later"; kind: "secondary"; text: i18n.t1("tour.later"); onClicked: root.answer("later") }
                AppButton { objectName: "firstLaunch.decline"; kind: "quiet"; text: i18n.t1("tour.first.declined"); onClicked: root.answer("declined") }
            }
            UiText {
                width: parent.width; wrapMode: Text.Wrap
                text: i18n.t1("tour.first.later_hint")
                role: "caption"; muted: true
            }
        }
    }
}
