import QtQuick
import Theme
import components

// チュートリアルの状態と入り口（右上の札のカード・設定の「チュートリアルと認定」）。設計 TM00_CS02 §6.5。
// バッジのケース（章ごとのジムバッジ 4 つと輪、名前ともらった日）と、章ごとの「始める／続きから／もう一度」。
// full（設定）では、記録を消す・初回の答えを戻す・修了証に入れる名前と所属も出す。記録はこの PC の中だけ（tutorial.json）。
Column {
    id: root
    property bool full: false
    readonly property var p: backend.tour.progress
    readonly property var chs: p.chapters || []
    readonly property bool active: backend.tour.active
    readonly property bool certified: (p.certifiedAt || "") !== ""
    signal done()
    spacing: Theme.space3
    width: 400

    function stateText(c) {
        if (c.locked) return "SRIM を取り込むと受けられます";
        if (c.earnedAt !== "") return c.earnedAt + " にもらった" + (c.state === "in_progress" ? "（やり直し中）" : "");
        if (c.delegated > 0) return "代わりにやった段が " + c.delegated + " つ";
        if (c.state === "in_progress") return c.label || "途中";
        if (c.state === "done") return "確認問題が残っています";
        return "約 " + Math.round(c.minutes) + " 分";
    }

    UiText {
        width: root.width; wrapMode: Text.Wrap
        text: root.certified ? "SRIM Studio 認定（" + root.p.certifiedAt + "）" : "章ごとにバッジがもらえます。4 つそろうと SRIM Studio 認定です"
        role: "bodyStrong"
        color: root.certified ? Theme.accent : Theme.text
    }
    // バッジのケース
    Row {
        objectName: root.full ? "settings.tutorial.case" : "tour.card.case"
        spacing: Theme.space2
        Repeater {
            model: root.chs
            Column {
                id: slot
                required property var modelData
                width: (root.width - 3 * Theme.space2) / 4
                spacing: 2
                GymBadge {
                    objectName: (root.full ? "settings.tutorial.badge." : "tour.card.badge.") + slot.modelData.id
                    anchors.horizontalCenter: parent.horizontalCenter
                    implicitWidth: Math.min(84, slot.width)
                    kind: slot.modelData.badge
                    progress: slot.modelData.ring
                    delegatedPart: slot.modelData.ringDelegated
                    earned: slot.modelData.earnedAt !== ""
                    label: slot.modelData.badgeName
                }
                UiText { anchors.horizontalCenter: parent.horizontalCenter; text: slot.modelData.badgeName; role: "caption"; medium: slot.modelData.earnedAt !== "" }
                UiText { anchors.horizontalCenter: parent.horizontalCenter; text: slot.modelData.earnedAt !== "" ? slot.modelData.earnedAt : slot.modelData.ringDone + " / " + slot.modelData.ringTotal
                         role: "caption"; muted: true; numeric: true }
            }
        }
    }
    UiText {
        width: root.width; wrapMode: Text.Wrap
        text: "全 4 章・約 " + (root.p.totalMinutes || 53) + " 分。章ごとに中断でき、次は続きから。練習用の作業で行うので、自分の材料・ビーム・結果は変わりません。"
        role: "caption"; muted: true
    }
    Repeater {
        model: root.chs
        Item {
            id: row
            required property var modelData
            width: root.width
            height: 46
            Rectangle { width: parent.width; height: Theme.lineWidth; color: Theme.line }
            Column {
                x: 0; anchors.verticalCenter: parent.verticalCenter
                width: parent.width - btns.width - Theme.space2
                UiText { text: "第 " + row.modelData.id + " 章　" + row.modelData.title; medium: true; role: "caption" }
                UiText { objectName: "tutorial.chapter." + row.modelData.id + ".state"; text: root.stateText(row.modelData); role: "caption"; muted: true }
            }
            Row {
                id: btns
                anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                spacing: 4
                AppButton {
                    objectName: "tutorial.chapter." + row.modelData.id + ".start"
                    visible: !row.modelData.locked
                    compact: true; kind: "secondary"
                    text: row.modelData.state === "in_progress" ? "続きから" : (row.modelData.state === "done" ? "もう一度" : "始める")
                    onClicked: { root.done(); backend.tour.start(row.modelData.id) }
                }
                AppButton {
                    objectName: "tutorial.chapter." + row.modelData.id + ".redo"
                    visible: row.modelData.delegated > 0
                    compact: true; kind: "quiet"
                    text: "自分でやり直す"
                    onClicked: { root.done(); backend.tour.redoDelegated(row.modelData.id) }
                }
                AppButton {
                    objectName: "tutorial.chapter." + row.modelData.id + ".reset"
                    visible: root.full && row.modelData.state !== "not_started"
                    compact: true; kind: "quiet"
                    text: "記録を消す"
                    onClicked: backend.tour.resetChapter(row.modelData.id)
                }
                AppButton {
                    objectName: "tutorial.chapter." + row.modelData.id + ".import"
                    visible: row.modelData.locked && root.full
                    compact: true; kind: "quiet"
                    text: "SRIM を取り込む"
                    onClicked: backend.settingsRequested()
                }
            }
        }
    }
    Flow {
        width: root.width
        spacing: Theme.space2
        AppButton {
            objectName: root.full ? "settings.tutorial.resume" : "tour.card.resume"
            visible: !root.active && (!root.certified || (root.p.resumeLabel || "") !== "")
            kind: "primary"; compact: true
            text: root.p.resumeLabel ? "続きから" : "始める"
            onClicked: { root.done(); backend.tour.resume() }
        }
        AppButton {
            objectName: root.full ? "settings.tutorial.suspend" : "tour.card.suspend"
            visible: root.active
            kind: "secondary"; compact: true
            text: "練習を終える"
            onClicked: { root.done(); backend.tour.suspend() }
        }
        AppButton {
            objectName: root.full ? "settings.tutorial.certificate" : "tour.card.certificate"
            visible: root.certified
            kind: "secondary"; compact: true
            text: "修了証を PNG で書き出す"
            onClicked: backend.tour.exportCertificate("")
        }
        AppButton {
            objectName: root.full ? "settings.tutorial.again" : "tour.card.again"
            visible: root.certified && !root.active
            kind: "quiet"; compact: true
            text: "チュートリアルをもう一度"
            onClicked: { root.done(); backend.tour.resetAll(); backend.tour.start("1") }
        }
    }
    Column {
        visible: root.full
        width: root.width
        spacing: Theme.space2
        UiText { text: "修了証に入れる名前（任意）"; role: "caption"; muted: true }
        TextField {
            objectName: "settings.tutorial.name"
            width: root.width
            value: root.p.name || ""
            placeholder: "空なら下線だけ"
            onEdited: (t) => backend.tour.setCertificate(t, root.p.affiliation || "")
        }
        UiText { text: "所属（任意）"; role: "caption"; muted: true }
        TextField {
            objectName: "settings.tutorial.affiliation"
            width: root.width
            value: root.p.affiliation || ""
            onEdited: (t) => backend.tour.setCertificate(root.p.name || "", t)
        }
        UiText {
            width: root.width; wrapMode: Text.Wrap
            text: "名前と所属は修了証の PNG にだけ入り、この PC の中（tutorial.json）にだけ保存します。"
            role: "caption"; muted: true
        }
        UiText {
            visible: (root.p.history || []).length > 0
            width: root.width; wrapMode: Text.Wrap
            text: "前の版の認定：" + (root.p.history || []).map(function (h) { return h.issued_at + "（" + h.kind + "）" }).join("、")
            role: "caption"; muted: true
        }
        Row {
            spacing: Theme.space2
            UiText {
                anchors.verticalCenter: parent.verticalCenter
                text: "初回の答え：" + ({ "accepted": "受ける", "later": "あとで", "declined": "受けない" }[root.p.firstAnswer] || "まだ")
                role: "caption"; muted: true
            }
            AppButton {
                objectName: "settings.tutorial.clearFirst"
                visible: (root.p.firstAnswer || "") !== ""
                compact: true; kind: "quiet"
                text: "初回の答えを戻す"
                onClicked: backend.tour.clearFirstLaunch()
            }
        }
    }
}
