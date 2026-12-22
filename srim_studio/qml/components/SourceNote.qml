import QtQuick
import Theme

// いま入っている値の出典の 1 行。ふつうは「出典：〇〇」（無ければ「出典なし」）。name はこの 1 行の文字の objectName（札・ⓘ・説明は name＋Tag／Info／Card）。
// defaultInfo（Backend の ⓘ の札の中身）があれば、その値は SRIM の既定値：札「SRIM の既定値」と ⓘ を出す（出典の文字列が
// あればその下に、無ければ「出典なし」の代わりに）。既定値は誤りや注意ではないので、弱い色のまま（本人決定 2026-12-12）。
Column {
    id: root
    property string name: ""
    objectName: name + "Note"
    property string source: ""
    property var defaultInfo: ({})
    property bool infoOpen: false
    readonly property bool isDefault: defaultInfo !== null && defaultInfo !== undefined && defaultInfo.rows !== undefined
    spacing: 4
    onIsDefaultChanged: if (!isDefault) infoOpen = false

    UiText {
        objectName: root.name
        visible: !(root.isDefault && root.source === "")
        width: parent.width; wrapMode: Text.Wrap; role: "caption"
        muted: root.source === ""
        text: i18n.t("material.source.line", {source: root.source !== "" ? root.source : i18n.t1("material.no_source")})
    }
    Row {
        visible: root.isDefault
        spacing: Theme.space2
        UiText { visible: root.source === ""; anchors.verticalCenter: parent.verticalCenter; text: i18n.t1("material.source.label"); role: "caption"; muted: true }
        Tag { objectName: root.name + "Tag"; anchors.verticalCenter: parent.verticalCenter; text: i18n.t1("material.source.srim_default"); formulas: false }
        Rectangle {
            id: infoBtn
            objectName: root.name + "Info"
            anchors.verticalCenter: parent.verticalCenter
            width: 24; height: 24
            radius: Theme.radiusXS
            color: root.infoOpen ? Theme.selection : (ih.hovered ? Theme.hover : "transparent")
            activeFocusOnTab: root.isDefault
            Accessible.role: Accessible.Button
            Accessible.name: root.infoOpen ? i18n.t1("material.source.info_close") : i18n.t1("material.source.info_open")
            Keys.onReturnPressed: root.infoOpen = !root.infoOpen
            Keys.onSpacePressed: root.infoOpen = !root.infoOpen
            HoverHandler { id: ih }
            Icon { anchors.centerIn: parent; name: "info"; color: root.infoOpen ? Theme.text : Theme.textMuted }
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.infoOpen = !root.infoOpen }
            FocusRing { visible: infoBtn.activeFocus; targetRadius: infoBtn.radius }
        }
    }
    Rectangle {
        objectName: root.name + "Card"
        visible: root.isDefault && root.infoOpen
        width: parent.width
        height: visible ? cardCol.implicitHeight + 2 * Theme.space3 : 0
        radius: Theme.radiusS
        color: Theme.surfaceRaised
        Column {
            id: cardCol
            x: Theme.space3; y: Theme.space3
            width: parent.width - 2 * Theme.space3
            spacing: 4
            Repeater {
                model: root.isDefault && root.infoOpen ? root.defaultInfo.rows : []
                Row {
                    id: r
                    required property var modelData
                    width: cardCol.width
                    spacing: Theme.space2
                    UiText { objectName: "candidateInfoLabel"; width: 72; text: r.modelData.label; role: "caption"; muted: true; wrapMode: Text.Wrap }
                    UiText { objectName: "candidateInfoText"; width: r.width - 72 - Theme.space2; text: r.modelData.text; role: "caption"; wrapMode: Text.Wrap }
                }
            }
            Row {
                width: cardCol.width
                spacing: Theme.space2
                UiText { width: 72; text: i18n.t1("material.cand.grade"); role: "caption"; muted: true }
                UiText { objectName: "candidateGradeLine"; width: parent.width - 72 - Theme.space2; text: root.isDefault ? (root.defaultInfo.gradeNote || "") : ""; role: "caption"; wrapMode: Text.Wrap }
            }
            Row {
                width: cardCol.width
                spacing: Theme.space2
                UiText { width: 72; text: i18n.t1("material.cand.source"); role: "caption"; muted: true }
                UiText { width: parent.width - 72 - Theme.space2; text: root.isDefault ? (root.defaultInfo.citation || "") : ""; role: "caption"; wrapMode: Text.Wrap }
            }
            Row {
                visible: root.isDefault && (root.defaultInfo.doiUrl || "") !== ""
                width: cardCol.width
                spacing: Theme.space2
                UiText { width: 72; text: "DOI"; role: "caption"; muted: true }
                UiText {
                    id: doi
                    width: parent.width - 72 - Theme.space2
                    text: root.isDefault ? (root.defaultInfo.doi || "") : ""
                    role: "caption"; color: Theme.signalLine; font.underline: dh.hovered; wrapMode: Text.WrapAnywhere
                    activeFocusOnTab: visible
                    Accessible.role: Accessible.Link
                    Accessible.name: i18n.t("material.cand.doi_open", {text: text})
                    Keys.onReturnPressed: backend.openLink(root.defaultInfo.doiUrl)
                    HoverHandler { id: dh; cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: backend.openLink(root.defaultInfo.doiUrl) }
                }
            }
        }
    }
}
