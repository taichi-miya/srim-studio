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
        if (c.locked) return i18n.t1("tour.state.locked");
        if (c.earnedAt !== "") return i18n.t(c.state === "in_progress" ? "tour.state.earned_redo" : "tour.state.earned", {date: c.earnedAt});
        if (c.delegated > 0) return i18n.tn("tour.state.delegated", c.delegated, {});
        if (c.state === "in_progress") return c.label || i18n.t1("tour.state.in_progress");
        if (c.state === "done") return i18n.t1("tour.state.quiz_left");
        return i18n.t("tour.about_minutes", {minutes: String(Math.round(c.minutes))});
    }

    UiText {
        width: root.width; wrapMode: Text.Wrap
        text: root.certified ? i18n.t("tour.certified_at", {date: root.p.certifiedAt}) : i18n.t1("tour.collect")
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
        text: i18n.t("tour.panel.summary", {minutes: root.p.totalMinutes || 53})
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
                UiText { text: i18n.t("tour.chapter_title", {id: row.modelData.id, title: row.modelData.title}); medium: true; role: "caption" }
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
                    text: row.modelData.state === "in_progress" ? i18n.t1("tour.resume") : (row.modelData.state === "done" ? i18n.t1("tour.repeat") : i18n.t1("tour.start"))
                    onClicked: { root.done(); backend.tour.start(row.modelData.id) }
                }
                AppButton {
                    objectName: "tutorial.chapter." + row.modelData.id + ".redo"
                    visible: row.modelData.delegated > 0
                    compact: true; kind: "quiet"
                    text: i18n.t1("tour.redo")
                    onClicked: { root.done(); backend.tour.redoDelegated(row.modelData.id) }
                }
                AppButton {
                    objectName: "tutorial.chapter." + row.modelData.id + ".reset"
                    visible: root.full && row.modelData.state !== "not_started"
                    compact: true; kind: "quiet"
                    text: i18n.t1("tour.reset_chapter")
                    onClicked: backend.tour.resetChapter(row.modelData.id)
                }
                AppButton {
                    objectName: "tutorial.chapter." + row.modelData.id + ".import"
                    visible: row.modelData.locked && root.full
                    compact: true; kind: "quiet"
                    text: i18n.t1("tour.import_srim")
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
            text: root.p.resumeLabel ? i18n.t1("tour.resume") : i18n.t1("tour.start")
            onClicked: { root.done(); backend.tour.resume() }
        }
        AppButton {
            objectName: root.full ? "settings.tutorial.suspend" : "tour.card.suspend"
            visible: root.active
            kind: "secondary"; compact: true
            text: i18n.t1("tour.leave_practice")
            onClicked: { root.done(); backend.tour.suspend() }
        }
        AppButton {
            objectName: root.full ? "settings.tutorial.certificate" : "tour.card.certificate"
            visible: root.certified
            kind: "secondary"; compact: true
            text: i18n.t1("tour.export_png")
            onClicked: backend.tour.exportCertificate("")
        }
        AppButton {
            objectName: root.full ? "settings.tutorial.again" : "tour.card.again"
            visible: root.certified && !root.active
            kind: "quiet"; compact: true
            text: i18n.t1("tour.again")
            onClicked: { root.done(); backend.tour.resetAll(); backend.tour.start("1") }
        }
    }
    Column {
        visible: root.full
        width: root.width
        spacing: Theme.space2
        UiText { text: i18n.t1("tour.name_label"); role: "caption"; muted: true }
        TextField {
            objectName: "settings.tutorial.name"
            width: root.width
            value: root.p.name || ""
            placeholder: i18n.t1("tour.name_placeholder")
            onEdited: (t) => backend.tour.setCertificate(t, root.p.affiliation || "")
        }
        UiText { text: i18n.t1("tour.affiliation_label"); role: "caption"; muted: true }
        TextField {
            objectName: "settings.tutorial.affiliation"
            width: root.width
            value: root.p.affiliation || ""
            onEdited: (t) => backend.tour.setCertificate(root.p.name || "", t)
        }
        UiText {
            width: root.width; wrapMode: Text.Wrap
            text: i18n.t1("tour.privacy")
            role: "caption"; muted: true
        }
        UiText {
            visible: (root.p.history || []).length > 0
            width: root.width; wrapMode: Text.Wrap
            text: i18n.t("tour.history", {list: (root.p.history || []).map(function (h) { return i18n.t("tour.history.item", {date: h.issued_at, kind: h.kind}) }).join(i18n.t1("tour.history.sep"))})
            role: "caption"; muted: true
        }
        Row {
            spacing: Theme.space2
            UiText {
                anchors.verticalCenter: parent.verticalCenter
                text: i18n.t("tour.first_answer", {answer: ({ "accepted": i18n.t1("tour.first.accepted"), "later": i18n.t1("tour.later"), "declined": i18n.t1("tour.first.declined") }[root.p.firstAnswer] || i18n.t1("tour.first.none"))})
                role: "caption"; muted: true
            }
            AppButton {
                objectName: "settings.tutorial.clearFirst"
                visible: (root.p.firstAnswer || "") !== ""
                compact: true; kind: "quiet"
                text: i18n.t1("tour.first.reset")
                onClicked: backend.tour.clearFirstLaunch()
            }
        }
    }
}
