import QtQuick
import QtQuick.Templates as T
import Theme
import components
import "../tutorial"

// 設定（上のタブ）。節：SRIM の場所／作業フォルダ／出力先／速さ（描画の停止）／実行と分割／見た目／E_d の既定。
// パスの欄は確定（Enter・フォーカスが外れる）すると Backend が検査し、その直下に結果を出す。
Item {
    id: root
    objectName: "settingsView"
    signal closeRequested()

    // 文字の欄（NumberField と同じ見た目）＋「選ぶ…」と、その直下の検査結果
    component PathBlock: Column {
        id: block
        property string key: ""
        property string title: ""
        property string note: ""
        property string pickTitle: ""
        property string emptyHint: ""
        readonly property string value: backend.settings[key].value
        property var committed: null                    // 確定のたびの検査結果（未確定は null）
        readonly property var shown: committed !== null ? committed : (value === "" ? null : backend.settings[key].problems)
        readonly property string status: shown === null ? emptyHint : (shown.length === 0 ? i18n.t1("settings.path.ok") : shown.join("\n"))
        function commit(text) {
            committed = backend.setSetting(key, text);
            if (committed.length === 0) input.text = backend.settings[key].value;
        }
        onValueChanged: if (!input.activeFocus) input.text = value
        spacing: Theme.space2
        width: parent.width

        MixedText { text: block.title; role: "bodyStrong" }
        UiText { visible: block.note.length > 0; text: block.note; role: "caption"; muted: true }
        Row {
            spacing: Theme.space2
            Rectangle {
                id: field
                objectName: "settings." + block.key
                property alias text: input.text
                width: 480
                height: Theme.controlHeight
                radius: Theme.radiusS
                color: Theme.dark ? Theme.surfaceRaised : Theme.surface
                border.width: Theme.lineWidth
                border.color: Theme.line
                onActiveFocusChanged: if (activeFocus && !input.activeFocus) input.forceActiveFocus()
                TextInput {
                    id: input
                    activeFocusOnTab: true
                    anchors.fill: parent
                    anchors.leftMargin: Theme.space3
                    anchors.rightMargin: Theme.space3
                    verticalAlignment: TextInput.AlignVCenter
                    clip: true
                    selectByMouse: true
                    text: block.value
                    color: Theme.text
                    selectionColor: Theme.selection
                    selectedTextColor: Theme.text
                    font.family: Theme.fontSans
                    font.pixelSize: Theme.body
                    font.weight: Theme.weightRegular
                    property string base: ""
                    onActiveFocusChanged: {
                        if (activeFocus) base = text
                        else if (text !== base) block.commit(text.trim())
                    }
                    onAccepted: { base = text; block.commit(text.trim()) }
                    Keys.onEscapePressed: { text = block.value; base = text; focus = false }
                }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.IBeamCursor
                    onPressed: (m) => { input.forceActiveFocus(); m.accepted = false }
                }
                FocusRing { visible: input.activeFocus; targetRadius: field.radius }
            }
            AppButton {
                objectName: "settings." + block.key + ".pick"
                text: i18n.t1("settings.path.pick")
                onClicked: {
                    var p = backend.pickFolder(block.pickTitle, block.value);
                    if (p !== "") { input.text = p; input.base = p; block.commit(p) }
                }
            }
        }
        UiText {
            objectName: "settings." + block.key + ".problem"
            visible: block.status.length > 0
            width: 640
            wrapMode: Text.Wrap
            text: block.status
            role: "caption"
            color: block.shown !== null && block.shown.length === 0 ? Theme.success
                 : block.shown !== null ? Theme.danger : Theme.textMuted
        }
    }

    function scrollToField(name) {
        var it = null;
        (function walk(n) { if (it) return; if (n.objectName === name) { it = n; return }
            for (var i = 0; i < n.children.length; i++) walk(n.children[i]) })(content);
        if (it) flick.contentY = Math.max(0, Math.min(flick.contentHeight - flick.height, it.mapToItem(content, 0, 0).y));
    }
    Connections {
        target: backend
        function onSettingsScrollRequested(name) { root.scrollToField(name) }
    }

    Flickable {
        id: flick
        anchors.fill: parent
        contentWidth: width
        contentHeight: content.implicitHeight + Theme.space6 * 2
        clip: true
        T.ScrollBar.vertical: AppScrollBar {}
        boundsBehavior: Flickable.StopAtBounds

        Column {
            id: content
            x: Theme.space6; y: Theme.space6
            width: parent.width - 2 * Theme.space6
            spacing: Theme.space5

            Item {
                width: parent.width
                height: Theme.lineHeading
                MixedText { text: i18n.t1("settings.title"); role: "heading" }
                AppButton {
                    objectName: "settingsClose"
                    anchors.right: parent.right
                    text: i18n.t1("settings.close")
                    onClicked: root.closeRequested()
                }
            }

            Column {   // 言語（固定の 2 言語表記。変更は再起動で切り替わる）
                visible: i18n.choiceOpen   // 英語の訳がそろうまで隠す
                spacing: Theme.space2
                MixedText { text: "言語 / Language"; role: "bodyStrong" }   // i18n: keep 2 言語の固定表記
                Segmented {
                    objectName: "settings.language"
                    readonly property var codes: i18n.languageNames.map((l) => l.code)
                    // 1 つの幅は全部同じなので、いちばん長い名前に合わせる
                    width: Math.max(300, 4 + model.length * Math.ceil(Math.max(...model.map((n) => nameMetrics.advanceWidth(n))) + 2 * Theme.space3))
                    model: i18n.languageNames.map((l) => l.name)
                    FontMetrics { id: nameMetrics; font { family: Theme.fontSans; pixelSize: Theme.body; weight: Theme.weightMedium } }
                    currentIndex: Math.max(0, codes.indexOf(backend.settings.language.value))
                    onActivated: (i) => { restartMessage.text = ""; if (i !== currentIndex) backend.setSetting("language", codes[i]) }
                }
                Row {
                    visible: backend.languagePending
                    spacing: Theme.space3
                    UiText { anchors.verticalCenter: parent.verticalCenter; text: "再起動すると切り替わります / Restart to apply"; role: "caption"; muted: true }   // i18n: keep 2 言語の固定表記
                    AppButton {
                        objectName: "settings.language.restart"
                        text: "再起動 / Restart"   // i18n: keep 2 言語の固定表記
                        onClicked: restartMessage.text = backend.restartApp()
                    }
                }
                UiText {
                    id: restartMessage
                    objectName: "settings.language.message"
                    visible: text.length > 0
                    width: 640
                    wrapMode: Text.Wrap
                    role: "caption"
                    color: Theme.danger
                }
            }

            PathBlock {
                key: "srim_dir"; title: i18n.t1("settings.srim_dir.title")
                note: i18n.t1("settings.srim_dir.note")
                pickTitle: i18n.t1("settings.srim_dir.pick_title")
                emptyHint: i18n.t1("settings.srim_dir.empty")
            }

            // SRIM を取り込む（R31）：見つけた候補・フォルダ／zip を選ぶ・進み具合と結果をこの場に出す
            Column {
                id: importBlock
                objectName: "settings.srimImport"
                readonly property var st: backend.srimImport
                readonly property bool busy: st.state === "running"
                spacing: Theme.space2
                width: parent.width
                Component.onCompleted: backend.refreshSrimCandidates()

                MixedText { text: i18n.t1("settings.import.title"); role: "bodyStrong"; formulas: false }
                UiText {
                    width: 640
                    wrapMode: Text.Wrap
                    text: i18n.t("settings.import.intro", {target: importBlock.st.target})
                    role: "caption"
                    muted: true
                }
                Repeater {
                    model: importBlock.st.candidates
                    Row {
                        required property var modelData
                        required property int index
                        spacing: Theme.space2
                        AppButton {
                            objectName: "settings.srimImport.candidate." + index
                            anchors.verticalCenter: parent.verticalCenter
                            compact: true
                            enabled: !importBlock.busy
                            text: i18n.t1("settings.import.candidate")
                            onClicked: backend.importSrim(modelData.path)
                        }
                        UiText {
                            anchors.verticalCenter: parent.verticalCenter
                            width: 560
                            elide: Text.ElideMiddle
                            text: i18n.t(modelData.kind === "zip" ? "settings.import.candidate_zip" : "settings.import.candidate_folder", {path: modelData.path})
                            role: "caption"
                        }
                    }
                }
                UiText {
                    objectName: "settings.srimImport.none"
                    visible: importBlock.st.candidates.length === 0
                    text: i18n.t1("settings.import.none")
                    role: "caption"
                    muted: true
                }
                Row {
                    spacing: Theme.space2
                    AppButton {
                        objectName: "settings.srimImport.pickFolder"
                        enabled: !importBlock.busy
                        text: i18n.t1("settings.import.pick_folder")
                        onClicked: {
                            var p = backend.pickFolder(i18n.t1("settings.import.pick_folder_title"), "");
                            if (p !== "") backend.importSrim(p)
                        }
                    }
                    AppButton {
                        objectName: "settings.srimImport.pickZip"
                        enabled: !importBlock.busy
                        text: i18n.t1("settings.import.pick_zip")
                        onClicked: {
                            var p = backend.pickFile(i18n.t1("settings.import.pick_zip_title"),
                                                     i18n.t1("settings.import.zip_filter"));
                            if (p !== "") backend.importSrim(p)
                        }
                    }
                }
                ProgressBar {
                    objectName: "settings.srimImport.progress"
                    visible: importBlock.busy
                    width: 480
                    value: importBlock.st.total > 0 ? importBlock.st.done / importBlock.st.total : 0
                }
                UiText {
                    objectName: "settings.srimImport.status"
                    visible: text.length > 0
                    width: 640
                    wrapMode: Text.Wrap
                    text: importBlock.st.text + (importBlock.busy && importBlock.st.total > 0
                          ? i18n.tn("settings.import.progress", importBlock.st.total, {done: importBlock.st.done}) : "")
                    role: "caption"
                    color: importBlock.st.state === "failed" ? Theme.danger
                         : importBlock.st.state === "done" ? Theme.success : Theme.textMuted
                }
            }

            PathBlock {
                key: "work_dir"; title: i18n.t1("settings.work_dir.title")
                note: i18n.t1("settings.work_dir.note")
                pickTitle: i18n.t1("settings.work_dir.choose")
                emptyHint: i18n.t1("settings.work_dir.choose")
            }
            PathBlock {
                key: "out_dir"; title: i18n.t1("settings.out_dir.title")
                note: i18n.t1("settings.out_dir.note")
                pickTitle: i18n.t1("settings.out_dir.pick_title")
                emptyHint: i18n.t1("settings.out_dir.empty")
            }

            Column {
                spacing: Theme.space2
                MixedText { text: i18n.t1("settings.speed.title"); role: "bodyStrong" }
                Row {
                    spacing: Theme.space2
                    Toggle {
                        id: noDrawToggle
                        objectName: "settings.no_draw"
                        anchors.verticalCenter: parent.verticalCenter
                        checked: backend.settings.no_draw.value === true
                        onToggled: (c) => backend.setSetting("no_draw", c)
                    }
                    MixedText {
                        anchors.verticalCenter: parent.verticalCenter
                        text: i18n.t1("settings.no_draw.label")
                        formulas: false
                    }
                }
                UiText {
                    objectName: "settings.no_draw.status"
                    visible: text.length > 0
                    width: 640
                    wrapMode: Text.Wrap
                    text: backend.noDraw.text
                    role: "caption"
                    color: backend.noDraw.state === "failed" ? Theme.danger
                         : backend.noDraw.state === "ok" ? Theme.success : Theme.textMuted
                }
                UiText {
                    width: 640
                    wrapMode: Text.Wrap
                    text: i18n.t1("settings.no_draw.note")
                    role: "caption"
                    muted: true
                }
            }

            Column {
                objectName: "settings.runSection"
                spacing: Theme.space2
                MixedText { text: i18n.t1("settings.run.title"); role: "bodyStrong" }
                UiText { text: i18n.t1("settings.run.workers_note"); role: "caption"; muted: true }
                Row {
                    spacing: 12
                    CoreSlider {
                        id: defCores
                        objectName: "settings.workers"
                        showBox: false
                        width: 300
                        value: backend.workers
                        physical: backend.physicalCores
                        logical: Math.max(backend.logicalCores, backend.physicalCores)
                        onMoved: (v) => backend.workers = v
                    }
                    NumberField {
                        objectName: "settings.workersField"
                        y: -2; width: 56
                        value: String(backend.workers)
                        step: 1
                        onEdited: (t) => { var v = parseInt(t); if (!isNaN(v)) backend.workers = Math.max(1, Math.min(defCores.logical, v)) }
                    }
                }
                UiText { text: i18n.t1("settings.motion.note"); role: "caption"; muted: true }
                Segmented {
                    objectName: "settings.motion"
                    readonly property var values: ["full", "reduce"]
                    width: 300
                    model: [i18n.t1("settings.motion.full"), i18n.t1("settings.motion.reduce")]
                    currentIndex: Math.max(0, values.indexOf(backend.settings.motion.value))
                    onActivated: (i) => backend.setSetting("motion", values[i])
                }
            }

            Column {
                spacing: Theme.space2
                MixedText { text: i18n.t1("settings.theme.title"); role: "bodyStrong" }
                Segmented {
                    id: themeSwitch
                    objectName: "settings.theme"
                    readonly property var values: ["system", "light", "dark"]
                    width: 440
                    model: [i18n.t1("settings.theme.system"), i18n.t1("settings.theme.light"), i18n.t1("settings.theme.dark")]
                    currentIndex: values.indexOf(backend.themeMode)
                    onActivated: (i) => backend.setSetting("theme", values[i])
                }
            }

            Column {   // 配色（遊び要素）。どの配色でも、文字と部品の読みやすさは scripts/gen_palettes.py で確かめてある
                spacing: Theme.space2
                MixedText { text: i18n.t1("settings.palette.title"); role: "bodyStrong" }
                UiText {
                    text: i18n.t1("settings.palette.note")
                    role: "caption"; muted: true
                }
                Flow {
                    objectName: "settings.palettes"
                    width: 780
                    spacing: Theme.space2
                    Repeater {
                        model: backend.palettes
                        Rectangle {
                            id: chip
                            required property var modelData
                            readonly property bool on: modelData.id === backend.palette
                            objectName: "settings.palette." + modelData.id
                            width: chipRow.implicitWidth + 2 * Theme.space3
                            height: 36
                            radius: height / 2
                            color: on ? Theme.selection : (chh.hovered ? Theme.hover : Theme.surface)
                            border.width: on ? 2 : 1
                            border.color: on ? Theme.signalLine : Theme.line
                            Row {
                                id: chipRow
                                anchors.centerIn: parent
                                spacing: Theme.space2
                                Row {   // 元の 3 色（重ねた丸）
                                    anchors.verticalCenter: parent.verticalCenter
                                    spacing: -5
                                    Repeater {
                                        model: chip.modelData.colors
                                        Rectangle {
                                            required property string modelData
                                            width: 16; height: 16; radius: 8
                                            color: modelData
                                            border.width: 1
                                            border.color: Theme.alpha(Theme.text, 0.25)
                                        }
                                    }
                                }
                                UiText { anchors.verticalCenter: parent.verticalCenter; text: chip.modelData.name; role: "caption"; medium: chip.on }
                            }
                            HoverHandler { id: chh }
                            TapHandler { onTapped: backend.setPalette(chip.modelData.id) }
                        }
                    }
                }
            }

            Column {
                spacing: Theme.space2
                MixedText { text: i18n.t1("settings.ed.title"); underscores: true; role: "bodyStrong" }
                Segmented {
                    id: policySwitch
                    objectName: "settings.ed_policy"
                    readonly property var values: ["element_only", "auto"]
                    width: 360
                    model: [i18n.t1("settings.ed.element"), i18n.t1("settings.ed.material")]
                    currentIndex: values.indexOf(backend.settings.ed_policy.value)
                    onActivated: (i) => backend.setSetting("ed_policy", values[i])
                }
                UiText {
                    width: 640
                    wrapMode: Text.Wrap
                    text: policySwitch.currentIndex === 0
                          ? i18n.t1("settings.ed.element_note")
                          : i18n.t1("settings.ed.material_note")
                    role: "caption"
                    muted: true
                }
            }

            // ビームの出力密度の目安（任意）。既定は空＝比べない（研究室ではほとんど考えない。本人 2026-12-12）。値 P＝E·φ はいつも出す
            Column {
                id: powerBlock
                spacing: Theme.space2
                property string hint: ""
                MixedText { text: i18n.t1("settings.power.title"); role: "bodyStrong" }
                NumberField {
                    objectName: "settings.power_warn"
                    width: 200
                    value: backend.settings.power_warn.value
                    unit: "W/cm²"
                    hint: powerBlock.hint
                    hintDanger: true
                    onEdited: (t) => { var p = backend.setSetting("power_warn", t); powerBlock.hint = p.length ? p[0] : "" }
                }
                Item { width: 1; height: powerBlock.hint !== "" ? 18 : 0 }
                UiText {
                    width: 640; wrapMode: Text.Wrap
                    text: i18n.t1("settings.power.note")
                    role: "caption"; muted: true
                }
            }

            // Tips（計算を待つ間のカード）：NotebookLM の出力を貼り付けて取り込む（views/TipsSettings.qml）
            TipsSettings { width: 640 }

            // チュートリアルと認定（docs/design/tutorial.md §7.2）
            Column {
                objectName: "settings.tutorialSection"
                spacing: Theme.space3
                MixedText { text: i18n.t1("settings.tutorial.title"); role: "bodyStrong" }
                TutorialPanel { full: true; width: 560 }
            }

            // SRIM Studio について
            Column {
                objectName: "settings.about"
                spacing: Theme.space2
                MixedText { text: i18n.t1("settings.about.title"); role: "bodyStrong" }
                UiText { objectName: "settings.about.version"; text: "SRIM Studio " + (backend.tour.progress.appVersion || ""); muted: true }
                Row {
                    spacing: Theme.space2
                    visible: (backend.tour.progress.certifiedAt || "") !== ""
                    Repeater {
                        model: backend.tour.progress.chapters || []
                        GymBadge { required property var modelData; implicitWidth: 18; ring: false; kind: modelData.badge; earned: true; anchors.verticalCenter: parent.verticalCenter }
                    }
                    UiText { objectName: "settings.about.badge"; anchors.verticalCenter: parent.verticalCenter; text: i18n.t("settings.about.certified", {date: backend.tour.progress.certifiedAt || ""}) }
                }
            }
        }
    }
}
