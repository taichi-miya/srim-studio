import QtQuick
import Theme
import components

// 修了証（PNG、1600 × 1132、A4 横の比）。設計 TM00_CS02 §6.5：4 つのバッジ（各 120 px、名前ともらった日）を並べる。
// 印刷向けに明るいテーマの配色に固定し、強調色だけはいまの配色（その明るい方）を使う。名前・所属は設定で入れたときだけ（空なら下線だけ）。
Rectangle {
    id: root
    objectName: "tour.certificate"
    readonly property var p: backend.tour.progress
    readonly property var lp: Theme.lightPalette()
    readonly property var chs: p.chapters || []
    function sansSpan(t) { return "<span style=\"font-family:'" + Theme.fontSans + "'\">" + t + "</span>" }
    readonly property int s: 2          // 画面の文字の大きさ（Theme）の 2 倍で描く（1600 px の紙）
    width: 1600
    height: 1132
    color: lp.surface

    Rectangle {
        x: 48; y: 48; width: parent.width - 96; height: parent.height - 96
        color: "transparent"
        radius: 28
        border.width: 2
        border.color: root.lp.line
    }
    Column {
        x: 120; y: 112
        width: parent.width - 240
        spacing: 26
        Text {
            text: i18n.t1("tour.cert.title")
            font.family: Theme.fontSans; font.pixelSize: Theme.heading * root.s; font.weight: Theme.weightStrong
            color: root.lp.accent
        }
        Text {
            text: i18n.t1("tour.cert.body")
            width: parent.width; wrapMode: Text.Wrap
            font.family: Theme.fontSans; font.pixelSize: Theme.caption * root.s
            lineHeight: Theme.lineHeading; lineHeightMode: Text.FixedHeight
            color: root.lp.textMuted
        }
        Column {
            spacing: 8
            Text { text: i18n.t1("tour.cert.name"); font.family: Theme.fontSans; font.pixelSize: Theme.title; color: root.lp.textMuted }
            Text {
                objectName: "certificate.name"
                visible: (root.p.name || "") !== ""
                text: root.p.name || ""
                font.family: Theme.fontSans; font.pixelSize: Theme.display; font.weight: Theme.weightMedium
                color: root.lp.text
            }
            Rectangle { visible: (root.p.name || "") === ""; objectName: "certificate.nameLine"; width: 560; height: 48; color: "transparent"
                Rectangle { y: parent.height - 2; width: parent.width; height: 2; color: root.lp.textMuted } }
            Text {
                visible: (root.p.affiliation || "") !== ""
                text: root.p.affiliation || ""
                font.family: Theme.fontSans; font.pixelSize: Theme.heading
                color: root.lp.text
            }
        }
        Row {
            objectName: "certificate.badges"
            spacing: 64
            topPadding: 16
            Repeater {
                model: root.chs
                Column {
                    required property var modelData
                    spacing: 10
                    GymBadge {
                        objectName: "certificate.badge." + modelData.id
                        anchors.horizontalCenter: parent.horizontalCenter
                        implicitWidth: 120
                        kind: modelData.badge
                        progress: 1
                        earned: modelData.earnedAt !== ""
                        ink: root.lp.accent
                        inkText: root.lp.accentText
                        muted: root.lp.textMuted
                        groove: Theme.alpha(root.lp.text, 0.1)
                        fallbackText: root.lp.text
                    }
                    Text { anchors.horizontalCenter: parent.horizontalCenter; text: modelData.badgeName; font.family: Theme.fontSans; font.pixelSize: Theme.caption * root.s; color: root.lp.text }
                    Text { anchors.horizontalCenter: parent.horizontalCenter; text: i18n.t("tour.chapter_title", {id: modelData.id, title: modelData.title}); font.family: Theme.fontSans; font.pixelSize: Theme.title; color: root.lp.textMuted }
                    Text { anchors.horizontalCenter: parent.horizontalCenter; text: modelData.earnedAt || "—"; font.family: Theme.fontNum; font.pixelSize: Theme.title; color: root.lp.textMuted }
                }
            }
        }
        Row {
            spacing: 24
            // 数字は数字用の書体、語は本文の書体（日本語・英語の語を数字用の書体で描かない）
            Text {
                id: certDate
                textFormat: Text.RichText
                text: root.sansSpan(i18n.t1("tour.cert.date")) + " " + (root.p.certifiedAt || "—")
                font.family: Theme.fontNum; font.pixelSize: Theme.caption * root.s; color: root.lp.text
            }
            Text {
                anchors.baseline: certDate.baseline
                textFormat: Text.RichText
                text: "SRIM Studio " + (root.p.appVersion || "") + root.sansSpan("&nbsp;&nbsp;&nbsp;&nbsp;" + i18n.t1("tour.cert.content")) + " " + (root.p.contentVersion || "")
                font.family: Theme.fontNum; font.pixelSize: Theme.title; color: root.lp.textMuted
            }
        }
    }
    Text {
        x: 120; y: root.height - 112
        text: i18n.t1("tour.cert.disclaimer")
        font.family: Theme.fontSans; font.pixelSize: Theme.title
        color: root.lp.textMuted
    }
}
