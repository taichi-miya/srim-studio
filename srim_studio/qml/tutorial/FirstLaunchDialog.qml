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
            backend.notifyText("いまの計算が終わったら、右上の札からチュートリアルを始められます", "info");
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
        Accessible.name: "SRIM Studio へようこそ"
        Keys.onEscapePressed: root.answer("later")
        Rectangle { anchors.fill: parent; radius: Theme.radiusL; color: Theme.dark ? Theme.surfaceRaised : Theme.surface; border.width: Theme.lineWidth; border.color: Theme.line }
        Column {
            id: col
            x: Theme.space5; y: Theme.space5
            width: parent.width - 2 * Theme.space5
            spacing: Theme.space3
            UiText { text: "SRIM Studio へようこそ"; role: "title" }
            UiText {
                width: parent.width; wrapMode: Text.Wrap
                text: "はじめての人向けに、実際の画面を操作しながら、SiC に Si を打つ計算を 1 本通すチュートリアルがあります（4 章・約 " + Math.round(root.tour.progress.totalMinutes || 53) + " 分、章ごとに中断できます）。"
            }
            UiText {
                width: parent.width; wrapMode: Text.Wrap
                text: "材料の設定 ＞ ビームの設定 ＞ 計算 ＞ 結果の分析 の順に進み、章ごとにバッジがもらえます。4 つそろうと認定です。"
            }
            UiText { width: parent.width; wrapMode: Text.Wrap; text: "受けなくても、計算と分析はすべて使えます。" }
            UiText {
                objectName: "firstLaunch.noSrim"
                visible: !root.tour.srimAvailable
                width: parent.width; wrapMode: Text.Wrap
                text: "SRIM がまだ無いので、第 3 章（計算）は SRIM を取り込んでから受けられます。ほかの章は同梱の例題で進められます。"
                role: "caption"; muted: true
            }
            Row {
                spacing: Theme.space2
                AppButton {
                    id: acceptBtn
                    objectName: "firstLaunch.accept"
                    kind: "primary"
                    text: root.busy ? "終わったら始める" : "受ける"
                    onClicked: root.answer("accepted")
                }
                AppButton { id: laterBtn; objectName: "firstLaunch.later"; kind: "secondary"; text: "あとで"; onClicked: root.answer("later") }
                AppButton { objectName: "firstLaunch.decline"; kind: "quiet"; text: "受けない"; onClicked: root.answer("declined") }
            }
            UiText {
                width: parent.width; wrapMode: Text.Wrap
                text: "あとからでも、右上の札・設定・Ctrl+K「チュートリアル」から始められます。"
                role: "caption"; muted: true
            }
        }
    }
}
