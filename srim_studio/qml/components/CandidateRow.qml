import QtQuick
import Theme
// 文献の候補 1 件（E_d・密度・結合エネルギー・イオン質量・SRIM 使用例の値の組で共通）。row は Backend の候補の行。
// prefix は objectName の頭（ed／param／mass／usage）。上の行：値・ラベル・おすすめ度のバッジ（パワプロの能力ランクの色、R37）・
// おすすめ・ⓘ。その下に札（実験値／計算値・方位・温度・相・引用数・SRIM 使用例）、ふつうの書式の出典。
// ⓘ を押すと、その場で札（値・方法と条件・論文の場所・注記・出典・DOI・おすすめ度と理由）が開く（別窓は出さない）。
Item {
    id: root
    property var row: ({})
    property string prefix: "ed"
    property bool infoOpen: false
    property string infoKind: ""            // チュートリアルに知らせる札の種類（例 "density"）。空なら prefix
    property string tip: ""                 // ホバー中の札の説明（例「OpenAlex, 2026-12-11 時点」）
    onInfoOpenChanged: if (infoOpen && typeof backend !== "undefined" && backend.tour)
                           backend.tour.report("info_card", { "kind": infoKind !== "" ? infoKind : prefix, "id": String(row.id) })
    signal applyRequested(string recordId)
    objectName: prefix + "Candidate." + row.id
    width: parent ? parent.width : 336
    implicitHeight: col.implicitHeight + Theme.space3 * 2
    readonly property string grade: row.grade || ""
    readonly property var info: row.info || ({})
    Rectangle {
        anchors.fill: parent
        anchors.leftMargin: -Theme.space2
        anchors.rightMargin: -Theme.space2
        radius: Theme.radiusS
        color: root.row.applied ? Theme.selection : "transparent"
    }
    Column {
        id: col
        x: 0; y: Theme.space3
        width: parent.width - applyBox.width - Theme.space2
        spacing: 4
        Row {
            id: headRow
            spacing: Theme.space2
            Quantity { id: valueQ; visible: !root.row.valueText; anchors.verticalCenter: parent.verticalCenter; value: String(root.row.value); unit: root.row.unit || ""; strong: true }
            // ラベルは残りの幅に収める（右の欄の幅はつまみで変わる。はみ出して「適用中」に重ならないように）
            MixedText {
                readonly property real room: col.width - (valueQ.visible ? valueQ.implicitWidth + headRow.spacing : 0)
                                             - (gradeBadge.visible ? gradeBadge.implicitWidth + headRow.spacing : 0)
                                             - (recTag.visible ? recTag.implicitWidth + headRow.spacing : 0)
                                             - (infoBtn.visible ? infoBtn.width + headRow.spacing : 0)
                visible: room >= 32                 // 狭いときはラベルを出さない（札の行の「相」などに同じ情報がある）
                objectName: "candidateLabel"
                anchors.verticalCenter: parent.verticalCenter; text: root.row.label || ""
                maxWidth: Math.max(32, room)
            }
            // おすすめ度。パワプロの能力ランクの色の太い文字（Theme.gradeX。縁取り・影・地の四角なし）。
            // 理由はホバー・フォーカスで（D・F は常に）。SRIM の既定値（lattice・surface）には付けない
            Item {
                id: gradeBadge
                objectName: root.prefix + "Grade." + root.row.id
                property string grade: root.grade
                readonly property color letterColor: gradeLetter.color
                property bool showReason: gradeHover.hovered || activeFocus || grade === "D" || grade === "F"
                visible: grade.length > 0
                anchors.verticalCenter: parent.verticalCenter
                implicitWidth: Math.max(22, gradeLetter.implicitWidth)
                implicitHeight: 24
                activeFocusOnTab: visible
                Accessible.role: Accessible.StaticText
                readonly property string accessibleText: root.row.gradeAccessible || ""
                Accessible.name: accessibleText
                HoverHandler { id: gradeHover }
                GradeLetter {
                    id: gradeLetter
                    anchors.centerIn: parent
                    grade: gradeBadge.grade
                }
                FocusRing { visible: gradeBadge.activeFocus; targetRadius: Theme.radiusXS }
            }
            Tag { id: recTag; visible: root.row.recommended === true; anchors.verticalCenter: parent.verticalCenter; text: i18n.t1("material.cand.recommended"); accent: true }
            // ⓘ：その場で詳しい札を開く
            Rectangle {
                id: infoBtn
                objectName: root.prefix + "Info." + root.row.id
                visible: root.info.rows !== undefined
                anchors.verticalCenter: parent.verticalCenter
                width: 24; height: 24
                radius: Theme.radiusXS
                color: root.infoOpen ? Theme.selection : (infoHover.hovered ? Theme.hover : "transparent")
                activeFocusOnTab: visible
                Accessible.role: Accessible.Button
                Accessible.name: root.infoOpen ? i18n.t1("material.cand.info_close") : i18n.t1("material.cand.info_open")
                Keys.onReturnPressed: root.infoOpen = !root.infoOpen
                Keys.onSpacePressed: root.infoOpen = !root.infoOpen
                HoverHandler { id: infoHover }
                Icon { anchors.centerIn: parent; name: "info"; color: root.infoOpen ? Theme.accent : Theme.textMuted }
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.infoOpen = !root.infoOpen }
                FocusRing { visible: infoBtn.activeFocus; targetRadius: infoBtn.radius }
            }
        }
        // 値の組（SRIM 使用例）は値を 1 行に書く
        MixedText {
            objectName: root.prefix + "ValueText." + root.row.id
            visible: !!root.row.valueText; text: root.row.valueText || ""; medium: true; underscores: true
            maxWidth: parent.width
        }
        UiText {
            objectName: root.prefix + "GradeReason." + root.row.id
            width: parent.width
            visible: gradeBadge.visible && gradeBadge.showReason && !root.infoOpen
            text: i18n.t("material.cand.grade_reason", {grade: gradeBadge.grade, reason: root.row.gradeReason || ""})
            role: "caption"
            color: gradeBadge.grade === "F" ? Theme.danger : Theme.textMuted
            wrapMode: Text.Wrap
        }
        // 札（小さなしるし）。数字を下付きにしない（「4H」「[110]」をそのまま）
        Flow {
            width: parent.width
            spacing: 4
            visible: tagRep.count > 0
            Repeater {
                id: tagRep
                model: root.row.tags || []
                Rectangle {
                    id: chip
                    required property var modelData
                    required property int index
                    objectName: root.prefix + "Tag." + root.row.id + "." + index
                    property string kind: modelData.kind
                    property string tip: modelData.tip || ""
                    implicitWidth: chipText.implicitWidth + 10
                    implicitHeight: 20
                    radius: Theme.radiusXS
                    color: kind === "srim" ? Theme.selection : "transparent"
                    border.width: kind === "srim" ? 0 : Theme.lineWidth
                    border.color: Theme.line
                    HoverHandler {
                        onHoveredChanged: root.tip = hovered && chip.tip !== "" ? chip.tip : (root.tip === chip.tip ? "" : root.tip)
                    }
                    MixedText {
                        id: chipText
                        objectName: "candidateTagText"
                        anchors.centerIn: parent
                        text: chip.modelData.text
                        formulas: false
                        role: "caption"
                        color: chip.kind === "srim" || chip.kind === "check" ? Theme.accent : Theme.textMuted
                        medium: chip.kind === "method" || chip.kind === "srim" || chip.kind === "check"
                    }
                }
            }
        }
        UiText {
            objectName: root.prefix + "TagTip." + root.row.id
            width: parent.width; visible: root.tip !== ""; text: root.tip
            role: "caption"; muted: true; wrapMode: Text.Wrap
        }
        UiText {
            objectName: root.prefix + "Citation." + root.row.id
            width: parent.width
            text: root.row.citationFull || root.row.citationLine || ""
            role: "caption"; muted: true; wrapMode: Text.Wrap
        }
        // ⓘ の札
        Rectangle {
            id: card
            objectName: root.prefix + "InfoCard." + root.row.id
            visible: root.infoOpen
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
                    model: root.infoOpen ? (root.info.rows || []) : []
                    Row {
                        id: infoRow
                        required property var modelData
                        width: cardCol.width
                        spacing: Theme.space2
                        UiText { objectName: "candidateInfoLabel"; width: 72; text: infoRow.modelData.label; role: "caption"; muted: true; wrapMode: Text.Wrap }
                        UiText { objectName: (root.info.memoLabels || []).indexOf(infoRow.modelData.label) >= 0 ? "candidateInfoMemo" : "candidateInfoText"; width: infoRow.width - 72 - Theme.space2; text: infoRow.modelData.text; role: "caption"; wrapMode: Text.Wrap }
                    }
                }
                Row {
                    width: cardCol.width
                    spacing: Theme.space2
                    UiText { width: 72; text: i18n.t1("material.cand.source"); role: "caption"; muted: true }
                    UiText {
                        objectName: root.prefix + "InfoCitation." + root.row.id
                        width: parent.width - 72 - Theme.space2; text: root.info.citation || ""; role: "caption"; wrapMode: Text.Wrap
                    }
                }
                Row {
                    visible: (root.info.doiUrl || root.info.url || "") !== ""
                    width: cardCol.width
                    spacing: Theme.space2
                    UiText { width: 72; text: root.info.doi ? "DOI" : "URL"; role: "caption"; muted: true }
                    UiText {
                        id: doiLink
                        objectName: root.prefix + "Doi." + root.row.id
                        readonly property string link: root.info.doiUrl || root.info.url || ""
                        width: parent.width - 72 - Theme.space2
                        text: root.info.doi || root.info.url || ""
                        role: "caption"; color: Theme.accent; font.underline: doiHover.hovered; wrapMode: Text.WrapAnywhere
                        activeFocusOnTab: true
                        Accessible.role: Accessible.Link
                        Accessible.name: i18n.t("material.cand.doi_open", {text: text})
                        Keys.onReturnPressed: backend.openLink(link)
                        HoverHandler { id: doiHover; cursorShape: Qt.PointingHandCursor }
                        TapHandler { onTapped: backend.openLink(doiLink.link) }
                    }
                }
                Row {
                    width: cardCol.width
                    spacing: Theme.space2
                    UiText { width: 72; text: i18n.t1("material.cand.grade"); role: "caption"; muted: true }
                    UiText {
                        objectName: "candidateGradeLine"
                        width: parent.width - 72 - Theme.space2
                        text: root.info.grade ? i18n.t("material.cand.grade_line", {grade: root.info.grade, name: root.info.gradeName || "", reason: root.info.gradeReason || ""})
                                              : (root.info.gradeNote || "—")
                        role: "caption"; wrapMode: Text.Wrap
                    }
                }
                // おすすめ度の基準（S〜F の意味と決め方。チュートリアルを見ての修正点 5）
                Column {
                    objectName: root.prefix + "GradeCriteria." + root.row.id
                    visible: root.infoOpen && (backend.gradeCriteria || []).length > 0
                    width: cardCol.width
                    spacing: 2
                    topPadding: Theme.space2
                    Rectangle { width: parent.width; height: Theme.lineWidth; color: Theme.line }
                    UiText { topPadding: Theme.space1; text: i18n.t1("material.cand.criteria"); role: "caption"; medium: true }
                    Repeater {
                        model: root.infoOpen ? backend.gradeCriteria : []
                        Row {
                            id: crit
                            required property var modelData
                            width: cardCol.width
                            spacing: Theme.space2
                            GradeLetter { width: 18; grade: crit.modelData.grade }
                            UiText {
                                objectName: "candidateCriteriaText"
                                width: crit.width - 18 - Theme.space2
                                text: i18n.t("material.cand.criteria_line", {name: crit.modelData.name, text: crit.modelData.text})
                                role: "caption"; wrapMode: Text.Wrap
                                medium: crit.modelData.grade === root.info.grade
                            }
                        }
                    }
                }
            }
        }
    }
    Item {
        id: applyBox
        anchors.right: parent.right
        y: Theme.space3
        width: root.row.applied ? appliedRow.implicitWidth : (root.row.referenceOnly === true ? 0 : applyBtn.implicitWidth)
        height: Theme.controlHeight
        Row {
            id: appliedRow
            visible: root.row.applied === true
            anchors.verticalCenter: parent.verticalCenter
            spacing: 4
            Icon { anchors.verticalCenter: parent.verticalCenter; name: "check"; color: Theme.accent }
            UiText { text: i18n.t1("material.cand.applied"); role: "caption"; medium: true; color: Theme.accent; anchors.verticalCenter: parent.verticalCenter }
        }
        AppButton {
            id: applyBtn
            objectName: root.prefix + "Apply." + root.row.id
            visible: root.row.applied !== true && root.row.referenceOnly !== true   // 参考の SRIM 使用例は適用しない
            compact: true
            text: root.row.applyText || i18n.t1("material.cand.apply")
            onClicked: root.applyRequested(root.row.id)
        }
    }
}
