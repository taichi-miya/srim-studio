import QtQuick
import QtQuick.Templates as T
import Theme
import components

// 計算のインスペクター。基本（材料・ビーム・イオン数・モード・分割）、見積もり、出力ファイル、詳細。
// 実行中・実行済みは欄を表示だけにして理由を出す。複数選択は、共通の値は編集でき、違う値は「混在」。
Item {
    id: root
    readonly property int cw: width - 2 * Theme.space4      // 節の中身の幅（右の欄の幅はつまみで変わる）
    objectName: "calcInspector"
    readonly property var info: backend.inspector
    readonly property bool ok: info !== null && info !== undefined && info.kind === "calc" && info.rows !== undefined && info.rows.length > 0
    readonly property var rows: ok ? info.rows : []
    readonly property bool single: rows.length === 1
    readonly property bool editable: ok && info.editable
    readonly property var ids: ok ? info.ids : []
    property var est: ({ "perCalc": [], "totalMinutes": -1, "finishAtText": "—", "missing": [], "trialText": "", "secPerIon": [] })
    property string ionsHint: ""
    readonly property bool kpOrFull: rows.every(function (r) { return r.calc === 1 || r.calc === 2 })
    readonly property var currentCalc: !ok || isMixed(info.calc) ? null : (single ? info.calc : info.calc.value)
    // TRIM の見出しの「1=No;2=Full;3=Sputt;4-5=Ions;6-7=Neutrons」。4〜7 は TRIM.DAT が要るので、いまは選べない
    readonly property var modeOptions: [
        { "codes": [1], "label": i18n.t1("calc.insp.mode.kp.label"), "reason": "",
          "desc": i18n.t1("calc.insp.mode.kp.desc") },
        { "codes": [2], "label": i18n.t1("calc.insp.mode.fc.label"), "reason": "",
          "desc": i18n.t1("calc.insp.mode.fc.desc") },
        { "codes": [3], "label": i18n.t1("calc.insp.mode.sp.label"), "reason": "",
          "desc": i18n.t1("calc.insp.mode.sp.desc") },
        { "codes": [4, 5], "label": i18n.t1("calc.insp.mode.dat.label"), "reason": i18n.t1("calc.insp.mode.dat.reason"),
          "desc": i18n.t1("calc.insp.mode.dat.desc") },
        { "codes": [6, 7], "label": i18n.t1("calc.insp.mode.rec.label"), "reason": i18n.t1("calc.insp.mode.rec.reason"),
          "desc": i18n.t1("calc.insp.mode.rec.desc") }
    ]

    function isMixed(x) { return x !== null && typeof x === "object" && x.mixed === true }
    function val(x) { return isMixed(x) ? null : (x !== null && typeof x === "object" && x.value !== undefined ? x.value : x) }
    function diskAt(i) {
        if (!ok) return 0;
        var d = single ? info.disk : (info.disk.mixed ? null : info.disk.value);
        return d ? d[i] : 0;
    }
    function diskOnCount() {
        var n = 0;
        for (var i = 0; i < 6; i++) if (diskAt(i) > 0) n++;
        return n;
    }
    function reloadEst() {
        var inf = backend.inspector;
        if (inf && inf.kind === "calc" && inf.rows && inf.rows.length > 0) {
            var rs = inf.rows.filter(function (r) { return r.state === "draft" || r.state === "failed" || r.state === "cancelled" });
            est = backend.run.estimateFor((rs.length > 0 ? rs : inf.rows).map(function (r) { return r.id }), backend.workers);
        }
    }
    function secText() {
        var s = est.secPerIon;
        if (!s || s.length === 0) return "—";
        var f = function (x) { return x.toFixed(x < 0.1 ? 3 : 2) };
        return i18n.t("calc.insp.sec_per_ion", { value: s[0] === s[1] ? f(s[0]) : i18n.t("calc.insp.range", { a: f(s[0]), b: f(s[1]) }) });
    }
    function setDisk(i, on) {
        var d = [];
        for (var k = 0; k < 6; k++) d.push(k === i ? (on ? 1 : 0) : (diskAt(k) > 0 ? diskAt(k) : 0));
        backend.edit("calc", ids, "disk", d);
    }
    Component.onCompleted: reloadEst()
    Connections {
        target: backend
        function onInspectorChanged() { root.reloadEst(); root.ionsHint = "" }
        function onWorkersChanged() { root.reloadEst() }
        function onObjectCreated(kind, id) { if (kind === "calc") Qt.callLater(function () { ionsField.forceActiveFocus() }) }
    }

    MixedText {
        id: head
        x: Theme.space4; y: Theme.space4
        width: parent.width - 2 * Theme.space4
        text: !root.ok ? "" : root.single ? root.rows[0].title : i18n.tn("calc.insp.title_n", root.rows.length, {})
        role: "title"
        maxWidth: width
    }
    Column {
        id: sub
        x: Theme.space4
        y: head.y + head.height + 4
        width: parent.width - 2 * Theme.space4
        spacing: 2
        UiText {
            visible: root.single
            text: root.single ? root.rows[0].stateLabel : ""
            muted: true
        }
        UiText {   // 複製した計算：元にした計算。押すとそこへ移る（結果から作った計算は移れないので文字だけ）
            id: origin
            objectName: "calc.origin"
            readonly property bool linked: root.ok && root.info.origin.id !== ""
            visible: root.single && root.ok && root.info.origin.label !== ""
            text: root.ok ? i18n.t("calc.insp.origin", { label: root.info.origin.label }) : ""
            color: linked ? Theme.accent : Theme.textMuted
            MouseArea {
                anchors.fill: parent
                enabled: origin.linked
                cursorShape: Qt.PointingHandCursor
                onClicked: backend.select("calc", root.info.origin.id, "single")
            }
        }
        UiText {
            objectName: "calc.lockReason"
            visible: root.ok && !root.editable
            width: parent.width
            wrapMode: Text.Wrap
            text: root.ok ? info.lockReason : ""
            color: Theme.textMuted
        }
    }

    Flickable {
        anchors.fill: parent
        anchors.topMargin: sub.y + sub.height + Theme.space3
        contentWidth: width
        contentHeight: col.height
        clip: true
        T.ScrollBar.vertical: AppScrollBar {}
        boundsBehavior: Flickable.StopAtBounds
        Column {
            id: col
            width: parent.width
            visible: root.ok
            Section {
                title: i18n.t1("calc.insp.basic")
                PropRow {
                    label: i18n.t1("calc.insp.material")
                    MixedText {
                        y: parent.parent.textY
                        width: parent.width
                        text: !root.ok ? "" : root.isMixed(root.info.material) ? i18n.t1("calc.mixed") : root.val(root.info.material)
                        muted: root.ok && root.isMixed(root.info.material)
                        maxWidth: width
                    }
                }
                PropRow {
                    label: i18n.t1("calc.insp.beam")
                    MixedText {
                        y: parent.parent.textY
                        width: parent.width
                        text: !root.ok ? "" : root.isMixed(root.info.beam) ? i18n.t1("calc.mixed") : root.val(root.info.beam)
                        muted: root.ok && root.isMixed(root.info.beam)
                        maxWidth: width
                        formulas: false
                    }
                }
                PropRow {
                    id: ionsRow
                    label: i18n.t1("calc.insp.ions")
                    minHeight: 36
                    NumberField {
                        id: ionsField
                        objectName: "calc.ions"
                        y: ionsRow.fieldY
                        width: 136
                        readOnly: !root.editable
                        mixed: root.ok && root.isMixed(root.info.n_ions)
                        value: root.ok && !root.isMixed(root.info.n_ions) ? String(root.val(root.info.n_ions)) : ""
                        step: 1000
                        hint: root.ionsHint; hintDanger: true
                        onEdited: (t) => root.ionsHint = backend.edit("calc", root.ids, "n_ions", t)
                    }
                }
                UiText {
                    x: 96
                    visible: root.ok && !root.single && root.editable && root.ionsHint === ""
                    text: root.ok ? i18n.tn("calc.insp.apply_all", root.rows.length, {}) : ""
                    role: "caption"; muted: true
                }
                Item { width: 1; height: 4 }
                // 計算モード（TRIM.IN の 4 行目の番号。番号はそのまま、画面では名前と一言で選ぶ）
                Column {
                    id: modeCol
                    objectName: "calc.modeList"
                    width: parent.width - parent.leftPadding - parent.rightPadding
                    spacing: 2
                    MixedText { text: i18n.t1("calc.insp.mode"); muted: true }
                    Repeater {
                        model: root.modeOptions
                        Rectangle {
                            id: mo
                            required property var modelData
                            readonly property bool on: root.currentCalc !== null && modelData.codes.indexOf(root.currentCalc) >= 0
                            readonly property bool usable: modelData.reason === "" && root.editable
                            objectName: "calc.mode." + modelData.codes[0]
                            width: modeCol.width
                            height: mcol.implicitHeight + 2 * Theme.space2
                            radius: Theme.radiusS
                            color: mo.on ? Theme.selection : (mh.hovered && mo.usable ? Theme.hover : "transparent")
                            border.width: mo.on ? 2 : 0
                            border.color: Theme.accent
                            opacity: mo.modelData.reason === "" ? 1 : 0.6
                            HoverHandler { id: mh }
                            MouseArea {
                                anchors.fill: parent
                                enabled: mo.usable
                                cursorShape: Qt.PointingHandCursor
                                onClicked: { backend.edit("calc", root.ids, "calc", mo.modelData.codes[0]); if (backend.tour) backend.tour.report("calc_mode", mo.modelData.codes[0]) }
                            }
                            Column {
                                id: mcol
                                x: Theme.space2; y: Theme.space2
                                width: parent.width - 2 * Theme.space2
                                spacing: 2
                                MixedText { text: mo.modelData.label; medium: mo.on; color: mo.on ? Theme.accent : Theme.text; formulas: false; maxWidth: parent.width }
                                UiText { width: parent.width; wrapMode: Text.Wrap; text: mo.modelData.desc; role: "caption"; muted: true }
                                // Full cascade を選んだときだけ：dpa の目的なら K-P（出典つき。指導教員のコメント 2026-12-15）
                                UiText {
                                    objectName: "calc.mode." + mo.modelData.codes[0] + ".caution"
                                    visible: mo.on && mo.modelData.codes[0] === 2
                                    width: parent.width; wrapMode: Text.Wrap
                                    text: i18n.t("calc.caution", { text: backend.fcModeCaution })
                                    role: "caption"
                                }
                                UiText {
                                    objectName: "calc.mode." + mo.modelData.codes[0] + ".reason"
                                    visible: mo.modelData.reason !== ""
                                    width: parent.width; wrapMode: Text.Wrap
                                    text: mo.on ? i18n.t("calc.insp.mode_number", { reason: mo.modelData.reason, code: String(root.currentCalc) }) : mo.modelData.reason
                                    role: "caption"; color: Theme.danger
                                }
                            }
                        }
                    }
                    MixedText {
                        objectName: "calc.modeReadme"
                        text: i18n.t1("calc.insp.readme")
                        role: "caption"
                        color: Theme.accent
                        formulas: false
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: Qt.openUrlExternally(Qt.resolvedUrl("../../../README.md")) }
                    }
                    Item { width: 1; height: Theme.space2 }
                }
                PropRow {
                    id: splitRow
                    label: i18n.t1("calc.insp.split")
                    minHeight: root.kpOrFull ? 36 : 58
                    Column {
                        y: Math.round((36 - 18) / 2)
                        width: parent.width
                        spacing: 6
                        Row {
                            spacing: 10
                            Toggle {
                                objectName: "calc.split"
                                enabled: root.editable && root.kpOrFull
                                checked: root.ok && root.kpOrFull && !root.isMixed(root.info.split) && root.val(root.info.split) === true
                                onToggled: (c) => backend.edit("calc", root.ids, "split", c)
                            }
                            MixedText {
                                anchors.verticalCenter: parent.verticalCenter
                                text: root.ok && root.isMixed(root.info.split) ? i18n.t1("calc.mixed") : (root.ok && root.val(root.info.split) === true ? i18n.t1("calc.insp.split_on") : i18n.t1("calc.insp.split_off"))
                                formulas: false
                                muted: true
                            }
                        }
                        UiText {
                            objectName: "calc.splitReason"
                            visible: !root.kpOrFull
                            width: parent.width
                            wrapMode: Text.Wrap
                            text: i18n.t1("calc.split_reason")
                            role: "caption"; muted: true
                        }
                    }
                }
            }

            Section {
                title: i18n.t1("calc.insp.estimate")
                PropRow {
                    id: r1
                    label: i18n.t1("calc.insp.estimate")
                    MixedText { y: r1.textY; width: parent.width; text: root.est.trialText !== "" ? root.est.trialText : "—"; formulas: false; maxWidth: width }
                }
                PropRow {
                    id: r2
                    label: i18n.t1("calc.insp.per_ion")
                    MixedText { y: r2.textY; width: parent.width; text: root.secText(); formulas: false; maxWidth: width }
                }
                PropRow {
                    id: r3
                    label: i18n.t1("calc.insp.duration")
                    Row {
                        y: r3.textY
                        spacing: 8
                        Duration { visible: root.est.totalMinutes >= 0; minutes: Math.max(0, root.est.totalMinutes); strong: true }
                        MixedText { visible: root.est.totalMinutes < 0; text: "—"; muted: true }
                        MixedText {
                            visible: backend.run.concurrency > 0
                            text: i18n.t("calc.insp.conc", { n: String(backend.run.concurrency) })
                            muted: true
                            formulas: false
                        }
                    }
                }
            }

            Section {
                id: diskSection
                objectName: "calc.diskSection"
                title: i18n.t1("calc.insp.disk")
                note: i18n.t("calc.insp.disk_count", { n: String(root.diskOnCount()) })
                expanded: false
                Repeater {
                    model: [i18n.t1("calc.insp.disk.0"), i18n.t1("calc.insp.disk.1"), i18n.t1("calc.insp.disk.2"), i18n.t1("calc.insp.disk.3"),
                            i18n.t1("calc.insp.disk.4"), i18n.t1("calc.insp.disk.5")]
                    PropRow {
                        id: dr
                        required property int index
                        required property string modelData
                        label: ""
                        minHeight: 32
                        Row {
                            y: Math.round((dr.minHeight - 18) / 2)
                            x: -88
                            spacing: 10
                            Toggle {
                                objectName: "calc.disk." + dr.index
                                enabled: root.editable
                                checked: root.ok && root.diskAt(dr.index) > 0
                                onToggled: (c) => root.setDisk(dr.index, c)
                            }
                            MixedText { anchors.verticalCenter: parent.verticalCenter; text: dr.modelData; formulas: false }
                        }
                    }
                }
                UiText {
                    objectName: "calc.disk.warning"
                    visible: root.diskAt(4) > 0 || root.diskAt(5) > 0
                    width: root.cw
                    wrapMode: Text.Wrap
                    text: i18n.t1("calc.insp.disk_warning")
                    role: "caption"
                    color: Theme.danger
                }
            }

            Section {
                objectName: "calc.detailSection"
                title: i18n.t1("calc.insp.detail")
                note: i18n.t1("calc.insp.detail_note")
                expanded: false
                PropRow {
                    id: d1
                    label: i18n.t1("calc.insp.seed")
                    MixedText { y: d1.textY; width: parent.width; text: i18n.t1("calc.insp.seed_auto"); formulas: false; maxWidth: width; muted: true }
                }
                PropRow {
                    id: d2
                    label: i18n.t1("calc.insp.out_dir")
                    MixedText {
                        y: d2.textY
                        width: parent.width
                        text: backend.settings.out_dir.value
                        formulas: false
                        maxWidth: width
                    }
                }
                UiText {
                    x: 96
                    text: i18n.t1("calc.insp.out_dir_note")
                    role: "caption"; muted: true
                }
            }
        }
    }
}
