import QtQuick
import QtQuick.Templates as T
import Theme
import components
import "../components/DegraderTone.js" as Tone

// ディグレーダーの編集（2 ビームの「ディグレーダー」の節。名前の横のトグルで開く）。docs/design/degrader.md §5。
// 上から：名前と操作 → 定義のしかた（スロット／割合）→ エラーと注意 → 編集できる表 → 種類を足す・確かめる → リング（スロットのとき）と割合の帯。
// 表の行は「種類」1 つ。スロットのときはリングを押す・引きずると、選んだ種類をそのスロットに置く。
Item {
    id: root
    objectName: "degraderEditor"
    property string did: ""
    property string beamId: ""
    readonly property var dg: backend.degraders
    property var d: ({})
    property int sel: 0                          // 表で選んだ種類（リングに置く種類・帯の強調）
    property string lastError: ""
    property string lastErrorKind: ""   // "info"（並べ直しの知らせ）／"error"
    property bool convOpen: false
    property int convN: 18
    property var conv: ({ "error": "", "report": [], "warnings": [] })
    property string pickFor: ""                  // 材料を選んでいる行（"" なら閉じている）
    property string pickQuery: ""
    readonly property bool ok: d !== undefined && d.id !== undefined
    readonly property bool slots: ok && d.mode === "slots"
    readonly property var entries: ok ? d.entries : []
    readonly property var check: dg.checks[beamId]
    implicitHeight: col.height

    function reload() {
        d = did !== "" ? dg.detail(did) : ({});
        if (ok && sel >= entries.length) sel = Math.max(0, entries.length - 1);
        if (convOpen) conv = dg.previewSlots(did, convN);
    }
    onDidChanged: { sel = 0; convOpen = false; pickFor = ""; lastError = ""; lastErrorKind = ""; reload() }
    Component.onCompleted: reload()
    Connections { target: root.dg; function onChanged() { Qt.callLater(root.reload) } }
    function apply(msg) { lastError = msg || ""; lastErrorKind = msg ? "error" : ""; return msg }
    function fmt(v) { return v === null || v === undefined ? "" : String(Number(Number(v).toPrecision(6))) }

    // 確かめた結果（SR Module）の 1 行。≤ などは書体に無いので、数値の欄から組み立てる
    function checkText(e) {
        if (e.kind === "open") return { "t": i18n.t1("degrader.ed.check.open"), "tone": "" };
        var c = root.check, i;
        // 遮蔽はビームを止める物として扱う。材料と厚さがあれば「確かめる」で飛程＋3σ と比べた結果を出す
        if (e.kind === "shield") {
            if (c && c.state === "done") {
                for (i = 0; i < c.shields.length; i++) {
                    var s = c.shields[i];
                    if (s.label !== e.name || s.range_um === null || s.range_um === undefined || s.stops === null || s.stops === undefined) continue;
                    var need = s.range_um + 3 * (s.straggle_um || 0);
                    return s.stops ? { "t": i18n.t("degrader.ed.check.shield_ok", { need: need.toPrecision(3) }), "tone": "ok" }
                                   : { "t": i18n.t("degrader.ed.check.shield_ng", { need: need.toPrecision(3) }), "tone": "danger" };
                }
            }
            return { "t": i18n.t1("degrader.ed.check.shield"), "tone": "" };
        }
        if (c && c.state === "done") {
            for (i = 0; i < c.foils.length; i++) {
                var f = c.foils[i];
                if (f.label !== e.name) continue;
                if (f.energy_out_keV === null || f.energy_out_keV === undefined) return { "t": i18n.t1("degrader.ed.check.cannot"), "tone": "danger" };
                return f.energy_out_keV <= 0 ? { "t": i18n.t1("degrader.ed.check.nearly"), "tone": "danger" }
                                             : { "t": i18n.t("degrader.ed.check.exits", { energy: (f.energy_out_keV / 1000).toPrecision(3) }), "tone": "" };
            }
        }
        return { "t": i18n.t1("degrader.ed.check.unchecked"), "tone": "" };
    }
    function setCount(i, v) {
        var n = parseInt(v, 10);
        if (isNaN(n) || n < 0) return apply(i18n.t1("degrader.ed.err.count_int"));
        var cs = entries.map(function (e) { return e.slots || 0 });
        cs[i] = n;
        var m = apply(dg.setCounts(did, cs));
        if (m === "") { lastError = i18n.t1("degrader.ed.info.reordered"); lastErrorKind = "info" }
        return m;
    }

    Column {
        id: col
        width: parent.width
        spacing: Theme.space3

        // ---- 名前と操作 ----
        Item {
            width: parent.width
            height: Theme.controlHeight
            Row {
                spacing: Theme.space3
                anchors.verticalCenter: parent.verticalCenter
                TextField {
                    objectName: "degrader.name"
                    width: 260
                    anchors.verticalCenter: parent.verticalCenter
                    value: root.ok ? root.d.name : ""
                    onEdited: (t) => root.apply(root.dg.setField(root.did, "name", t))
                }
                MixedText {
                    anchors.verticalCenter: parent.verticalCenter
                    visible: root.ok && root.d.presetId !== ""
                    text: i18n.t1("degrader.ed.preset_note")
                    role: "caption"; muted: true
                    maxWidth: Math.max(80, col.width - 260 - Theme.space3 - headButtons.width - Theme.space3)
                }
            }
            Row {
                id: headButtons
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                spacing: Theme.space2
                AppButton {
                    objectName: "degrader.detach"
                    visible: root.beamId !== ""
                    kind: "quiet"; compact: true; icon: "close"; text: i18n.t1("degrader.ed.detach")
                    onClicked: root.apply(root.dg.attach(root.beamId, ""))
                }
                AppButton {
                    objectName: "degrader.duplicate"
                    kind: "quiet"; compact: true; icon: "copy"; text: i18n.t1("degrader.ed.duplicate")
                    onClicked: { var id = root.dg.duplicate(root.did); if (id !== "" && root.beamId !== "") root.dg.attach(root.beamId, id) }
                }
            }
        }

        // ---- 定義のしかた ----
        Row {
            spacing: Theme.space4
            Column {
                spacing: 4
                UiText { text: i18n.t1("degrader.ed.define_by"); role: "caption"; muted: true }
                Segmented {
                    objectName: "degrader.mode"
                    width: 220
                    model: [i18n.t1("degrader.ed.mode_slots"), i18n.t1("degrader.ed.mode_fractions")]
                    currentIndex: root.slots ? 0 : 1
                    onActivated: (i) => {
                        if (i === 1 && root.slots) { root.convOpen = false; root.apply(root.dg.setMode(root.did, "fractions")) }
                        else if (i === 0 && !root.slots) {
                            root.convN = root.d.nSlots > 0 ? root.d.nSlots : 18;
                            root.convOpen = true;
                            root.conv = root.dg.previewSlots(root.did, root.convN);
                        }
                    }
                }
            }
            Column {
                visible: root.slots
                spacing: 4
                UiText { text: i18n.t1("degrader.ed.total_slots"); role: "caption"; muted: true }
                NumberField {
                    objectName: "degrader.nSlots"
                    width: 96
                    value: root.ok ? String(root.d.nSlots) : ""
                    step: 1
                    onEdited: (t) => root.apply(root.dg.setSlotCount(root.did, parseInt(t, 10)))
                }
            }
            UiText {
                anchors.bottom: parent.bottom
                anchors.bottomMargin: 6
                width: 360
                wrapMode: Text.Wrap
                role: "caption"; muted: true
                text: root.slots ? i18n.t1("degrader.ed.note_slots") : i18n.t1("degrader.ed.note_fractions")
            }
        }

        // ---- 割合 → スロット（頼まれたときだけ。丸めを見てから） ----
        Rectangle {
            objectName: "degrader.convert"
            visible: root.convOpen && !root.slots
            width: parent.width
            height: visible ? convCol.height + 2 * Theme.space3 : 0
            radius: Theme.radiusS
            color: Theme.surfaceRaised
            border.width: Theme.lineWidth
            border.color: Theme.line
            Column {
                id: convCol
                x: Theme.space3; y: Theme.space3
                width: parent.width - 2 * Theme.space3
                spacing: Theme.space2
                Row {
                    spacing: Theme.space3
                    UiText { anchors.verticalCenter: parent.verticalCenter; text: i18n.t1("degrader.ed.total_slots"); role: "bodyStrong" }
                    NumberField {
                        objectName: "degrader.convN"
                        width: 96
                        value: String(root.convN)
                        step: 1
                        onEdited: (t) => { var n = parseInt(t, 10); if (!isNaN(n)) { root.convN = n; root.conv = root.dg.previewSlots(root.did, n) } }
                    }
                    UiText { anchors.verticalCenter: parent.verticalCenter; text: i18n.t1("degrader.ed.conv_hint"); role: "caption"; muted: true }
                }
                MixedText { visible: root.conv.error !== ""; text: root.conv.error; role: "caption"; color: Theme.danger }
                DataTable {
                    objectName: "degrader.convTable"
                    visible: root.conv.report.length > 0
                    width: parent.width
                    rowHeight: 30
                    columns: [{ "title": i18n.t1("degrader.ed.conv.col.type"), "width": 0 }, { "title": i18n.t1("degrader.ed.conv.col.fraction"), "width": 96, "align": "right" },
                              { "title": i18n.t1("degrader.ed.conv.col.slots"), "width": 80, "align": "right" }, { "title": i18n.t1("degrader.ed.conv.col.after"), "width": 120, "align": "right" },
                              { "title": i18n.t1("degrader.ed.conv.col.deviation"), "width": 120, "align": "right" }]
                    rows: root.conv.report.map(function (r) {
                        return [r.label, r.percent.toFixed(2), String(r.slots), r.percentAfter.toFixed(2),
                                (r.errorPct >= 0 ? "+" : "−") + Math.abs(r.errorPct).toFixed(2)];
                    })
                }
                Repeater {
                    model: root.conv.warnings
                    InlineNotice { required property var modelData; text: modelData; tone: "danger" }
                }
                Row {
                    spacing: Theme.space2
                    AppButton {
                        objectName: "degrader.convApply"
                        kind: "primary"; compact: true
                        text: i18n.t1("degrader.ed.conv.apply")
                        enabled: root.conv.error === "" && root.conv.report.length > 0
                        onClicked: { var r = root.dg.convertToSlots(root.did, root.convN); root.apply(r.error); if (r.error === "") root.convOpen = false }
                    }
                    AppButton { kind: "quiet"; compact: true; text: i18n.t1("degrader.ed.conv.cancel"); onClicked: root.convOpen = false }
                }
            }
        }

        // ---- エラー（計算できない）と注意 ----
        Column {
            objectName: "degrader.notices"
            width: parent.width
            spacing: 2
            Repeater {
                model: root.ok ? root.d.errors : []
                InlineNotice { required property var modelData; objectName: "degrader.error"; text: modelData; tone: "danger" }
            }
            Repeater {
                model: root.ok ? root.d.warnings : []
                InlineNotice { required property var modelData; text: modelData; tone: "info" }
            }
        }

        // ---- 編集できる表 ----
        Column {
            id: table
            objectName: "degrader.table"
            width: parent.width
            spacing: 0
                        readonly property real checkW: width - 18 - 132 - 112 - 80 - 72 - 56 - 30 - 7 * Theme.space2 - 2 * Theme.space2
            Rectangle {
                width: parent.width; height: 30
                radius: Theme.radiusS
                color: Theme.surfaceRaised
                Row {
                    x: Theme.space2
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: Theme.space2
                    Item { width: 18; height: 1 }
                    UiText { width: 132; text: i18n.t1("degrader.ed.col.kind"); role: "caption"; muted: true }
                    UiText { width: 112; text: i18n.t1("degrader.ed.col.material"); role: "caption"; muted: true }
                    UiText { width: 80; text: i18n.t1("degrader.ed.col.thickness"); role: "caption"; muted: true }
                    UiText { width: 72; text: root.slots ? i18n.t1("degrader.ed.col.slots") : i18n.t1("degrader.ed.col.fraction"); role: "caption"; muted: true }
                    UiText { width: 56; text: i18n.t1("degrader.ed.col.weight"); role: "caption"; muted: true; horizontalAlignment: Text.AlignRight }
                    UiText { width: table.checkW; text: i18n.t1("degrader.ed.col.check"); role: "caption"; muted: true }
                }
            }
            Repeater {
                model: root.entries.length
                Item {
                    id: row
                    required property int index
                    readonly property var e: root.entries[index] || ({})
                    readonly property var tn: Tone.tone(root.entries, index)
                    readonly property var ck: root.checkText(e)
                    objectName: "degrader.row." + index
                    width: table.width
                    height: 44
                    Rectangle {
                        anchors.fill: parent
                        color: root.sel === row.index ? Theme.selection : (rh.hovered ? Theme.hover : "transparent")
                    }
                    Rectangle { y: parent.height - 1; width: parent.width; height: 1; color: Theme.line }
                    HoverHandler { id: rh }
                    TapHandler { onTapped: root.sel = row.index }
                    Row {
                        x: Theme.space2
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: Theme.space2
                        // 見本（リングと帯と同じ塗り）
                        Rectangle {
                            anchors.verticalCenter: parent.verticalCenter
                            width: 18; height: 18
                            radius: Theme.radiusXS
                            color: row.tn.a > 0 ? Theme.alpha(Theme.text, row.tn.a) : "transparent"
                            border.width: Theme.lineWidth
                            border.color: Theme.alpha(Theme.textMuted, 0.8)
                            Canvas {
                                anchors.fill: parent
                                visible: row.tn.hatch
                                property color ink: Theme.text
                                onInkChanged: requestPaint()
                                onPaint: { var c = getContext("2d"); c.reset(); c.strokeStyle = Theme.alpha(ink, 0.5); c.beginPath(); for (var h = -18; h < 18; h += 5) { c.moveTo(h, 18); c.lineTo(h + 18, 0) } c.stroke() }
                            }
                        }
                        Segmented {
                            objectName: "degrader.kind." + row.index
                            anchors.verticalCenter: parent.verticalCenter
                            width: 132
                            small: true
                            model: [i18n.t1("degrader.ed.kind.open"), i18n.t1("degrader.ed.kind.foil"), i18n.t1("degrader.ed.kind.shield")]
                            currentIndex: ["open", "foil", "shield"].indexOf(row.e.kind)
                            onActivated: (i) => { root.sel = row.index; root.apply(root.dg.setEntry(root.did, row.index, "kind", ["open", "foil", "shield"][i])) }
                        }
                        Item {
                            width: 112; height: 28
                            anchors.verticalCenter: parent.verticalCenter
                            MixedText { visible: row.e.kind === "open"; anchors.verticalCenter: parent.verticalCenter; text: "—"; muted: true }
                            Rectangle {
                                objectName: "degrader.material." + row.index
                                visible: row.e.kind !== "open"
                                anchors.fill: parent
                                radius: Theme.radiusS
                                color: mh.hovered ? Theme.hover : (Theme.dark ? Theme.surfaceRaised : Theme.surface)
                                border.width: Theme.lineWidth
                                border.color: root.pickFor === String(row.index) ? Theme.signalLine : Theme.line
                                HoverHandler { id: mh }
                                MixedText {
                                    x: 8; anchors.verticalCenter: parent.verticalCenter
                                    readonly property string nm: row.e.materialName || row.e.formula || ""
                                    text: nm !== "" ? nm : i18n.t1("degrader.ed.choose_material")
                                    color: nm !== "" ? Theme.text : (row.e.kind === "foil" ? Theme.danger : Theme.textMuted)
                                    maxWidth: parent.width - 26
                                }
                                Icon { anchors.right: parent.right; anchors.rightMargin: 6; anchors.verticalCenter: parent.verticalCenter; name: "chevronDown"; color: Theme.textMuted }
                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: { root.sel = row.index; root.pickQuery = ""; root.pickFor = root.pickFor === String(row.index) ? "" : String(row.index) }
                                }
                            }
                        }
                        Item {
                            width: 80; height: 28
                            anchors.verticalCenter: parent.verticalCenter
                            MixedText { visible: row.e.kind === "open"; anchors.verticalCenter: parent.verticalCenter; text: "—"; muted: true }
                            NumberField {
                                objectName: "degrader.thickness." + row.index
                                visible: row.e.kind !== "open"
                                anchors.fill: parent
                                value: root.fmt(row.e.thicknessUm)
                                unit: "µm"
                                step: 0.1
                                onEngaged: root.sel = row.index
                                onEdited: (t) => root.apply(root.dg.setEntry(root.did, row.index, "thickness_um", t.trim() === "" ? "" : t.replace(",", ".")))
                            }
                        }
                        NumberField {
                            objectName: "degrader.amount." + row.index
                            anchors.verticalCenter: parent.verticalCenter
                            width: 72
                            value: root.slots ? String(row.e.slots || 0) : (row.e.percent !== null && row.e.percent !== undefined ? String(Number(Number(row.e.percent).toFixed(2))) : "")
                            unit: root.slots ? "" : "%"
                            step: 1
                            onEngaged: root.sel = row.index
                            onEdited: (t) => {
                                if (root.slots) root.setCount(row.index, t);
                                else root.apply(root.dg.setEntry(root.did, row.index, "percent", t.replace(",", ".")));
                            }
                        }
                        Item {
                            width: 56; height: 28
                            anchors.verticalCenter: parent.verticalCenter
                            MixedText {
                                objectName: "degrader.weight." + row.index
                                anchors.right: parent.right
                                anchors.verticalCenter: parent.verticalCenter
                                text: row.e.kind === "shield" ? "—" : (row.e.weightText || "—")
                                numeric: true
                            }
                        }
                        Item {
                            width: table.checkW; height: 28
                            anchors.verticalCenter: parent.verticalCenter
                            MixedText {
                                objectName: "degrader.check." + row.index
                                anchors.verticalCenter: parent.verticalCenter
                                text: row.ck.t
                                underscores: true
                                role: "caption"
                                color: row.ck.tone === "danger" ? Theme.danger : row.ck.tone === "ok" ? Theme.success : Theme.textMuted
                                maxWidth: table.checkW
                            }
                        }
                    }
                    AppButton {
                        objectName: "degrader.remove." + row.index
                        anchors.right: parent.right
                        anchors.rightMargin: Theme.space1
                        anchors.verticalCenter: parent.verticalCenter
                        width: 28
                        kind: "quiet"; compact: true; icon: "close"
                        enabled: root.entries.length > 1
                        onClicked: { root.forceActiveFocus(); root.pickFor = ""; root.apply(root.dg.removeEntry(root.did, row.index)) }
                    }
                }
            }
        }

        // ---- 足す・確かめる ----
        Item {
            width: parent.width
            height: Theme.controlHeight
            Row {
                spacing: Theme.space2
                anchors.verticalCenter: parent.verticalCenter
                AppButton { objectName: "degrader.addOpen"; kind: "quiet"; compact: true; icon: "plus"; text: i18n.t1("degrader.ed.kind.open"); onClicked: { root.apply(root.dg.addEntry(root.did, "open")); root.sel = root.entries.length } }
                AppButton { objectName: "degrader.addFoil"; kind: "quiet"; compact: true; icon: "plus"; text: i18n.t1("degrader.ed.kind.foil"); onClicked: { root.apply(root.dg.addEntry(root.did, "foil")); root.sel = root.entries.length } }
                AppButton { objectName: "degrader.addShield"; kind: "quiet"; compact: true; icon: "plus"; text: i18n.t1("degrader.ed.kind.shield"); onClicked: { root.apply(root.dg.addEntry(root.did, "shield")); root.sel = root.entries.length } }
                MixedText {
                    objectName: "degrader.lastError"
                    anchors.verticalCenter: parent.verticalCenter
                    visible: root.lastError !== ""
                    text: root.lastError
                    role: "caption"
                    color: root.lastErrorKind === "info" ? Theme.textMuted : Theme.danger
                }
            }
            Row {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                spacing: Theme.space2
                MixedText {
                    anchors.verticalCenter: parent.verticalCenter
                    objectName: "degrader.checkState"
                    text: !root.check ? i18n.t1("degrader.ed.check_state.idle")
                          : root.check.state === "running" ? i18n.t1("degrader.ed.check_state.running")
                          : root.check.state === "failed" ? i18n.t("degrader.ed.check_state.failed", { error: root.check.error }) : i18n.t1("degrader.ed.check_state.done")
                    role: "caption"
                    color: root.check && root.check.state === "failed" ? Theme.danger : Theme.textMuted
                    maxWidth: 380
                }
                AppButton {
                    objectName: "degrader.check"
                    kind: "secondary"; compact: true
                    text: i18n.t1("degrader.ed.check_btn")
                    enabled: root.beamId !== "" && !(root.check && root.check.state === "running") && root.ok && root.d.errors.length === 0
                    onClicked: root.apply(root.dg.checkBeam(root.beamId))
                }
            }
        }

        // ---- リング（実際の並び）と割合の帯 ----
        Row {
            visible: root.slots
            spacing: Theme.space5
            DegraderRing {
                id: ring
                objectName: "degrader.ring"
                width: 300; height: 300
                ring: root.ok ? root.d.ring : []
                entries: root.entries
                paintEntry: root.paint
                highlightEntry: root.sel
                onSlotsPainted: (s) => root.apply(root.dg.assignSlots(root.did, s, root.paint))
            }
            Column {
                width: Math.max(200, col.width - 300 - Theme.space5)
                spacing: Theme.space2
                anchors.verticalCenter: parent.verticalCenter
                UiText { text: i18n.t1("degrader.ed.place_type"); role: "bodyStrong" }
                UiText {
                    width: parent.width; wrapMode: Text.Wrap; role: "caption"; muted: true
                    text: i18n.t1("degrader.ed.place_hint")
                }
                Flow {
                    width: parent.width
                    spacing: Theme.space2
                    Repeater {
                        model: root.entries.length + 1
                        Rectangle {
                            id: chip
                            required property int index
                            readonly property int entry: index < root.entries.length ? index : -1
                            readonly property bool on: root.paint === entry
                            objectName: "degrader.paint." + entry
                            width: chipRow.implicitWidth + 2 * Theme.space3
                            height: 30
                            radius: Theme.radiusS
                            color: on ? Theme.selection : (chh.hovered ? Theme.hover : "transparent")
                            border.width: on ? 2 : Theme.lineWidth
                            border.color: on ? Theme.signalLine : Theme.line
                            HoverHandler { id: chh }
                            TapHandler { onTapped: { if (chip.entry >= 0) root.sel = chip.entry; root.paintUnassign = chip.entry < 0 } }
                            Row {
                                id: chipRow
                                x: Theme.space3
                                anchors.verticalCenter: parent.verticalCenter
                                spacing: 6
                                Rectangle {
                                    readonly property var t: Tone.tone(root.entries, chip.entry)
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: 12; height: 12; radius: 2
                                    color: t.a > 0 ? Theme.alpha(Theme.text, t.a) : "transparent"
                                    border.width: 1
                                    border.color: Theme.textMuted
                                }
                                MixedText {
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: chip.entry >= 0 ? root.entries[chip.entry].name : i18n.t1("degrader.ed.unassign")
                                    role: "caption"; medium: chip.on
                                }
                            }
                        }
                    }
                }
                MixedText {
                    objectName: "degrader.slotCounts"
                    text: {
                        var un = 0, r = root.ok ? root.d.ring : [];
                        for (var i = 0; i < r.length; i++) if (r[i].entry === null || r[i].entry === undefined) un++;
                        return un > 0 ? i18n.tn("degrader.ed.unassigned_count", un, {}) : i18n.t1("degrader.ed.all_assigned");
                    }
                    role: "caption"
                    color: root.ok && root.d.errors.length > 0 ? Theme.danger : Theme.textMuted
                }
            }
        }
        FractionBar {
            objectName: "degrader.bar"
            width: parent.width
            entries: root.entries
            dutyText: root.ok ? root.d.dutyText : ""
            duty: root.ok && root.d.duty !== null && root.d.duty !== undefined ? root.d.duty : -1
            highlightEntry: root.sel
        }
    }
    property bool paintUnassign: false
    readonly property int paint: paintUnassign ? -1 : sel
    onSelChanged: paintUnassign = false

    // ---- 材料を選ぶ（ライブラリ・マイ材料・この作業の材料、または化学式） ----
    Rectangle {
        id: picker
        objectName: "degrader.picker"
        visible: root.pickFor !== ""
        z: 20
        readonly property int rowIdx: root.pickFor === "" ? -1 : parseInt(root.pickFor, 10)
        x: 18 + 132 + 2 * Theme.space2 + Theme.space2
        y: table.y + 30 + 44 * (rowIdx + 1) + 2
        width: 360
        height: 320
        radius: Theme.radiusM
        color: Theme.dark ? Theme.surfaceRaised : Theme.surface
        border.width: Theme.lineWidth
        border.color: Theme.line
        property var choices: []
        onVisibleChanged: if (visible) { choices = root.dg.materialChoices(""); formulaField.value = "" }
        Column {
            x: Theme.space3; y: Theme.space3
            width: parent.width - 2 * Theme.space3
            spacing: Theme.space2
            Row {
                spacing: Theme.space2
                TextField {
                    id: formulaField
                    objectName: "degrader.formula"
                    width: 200
                    placeholder: i18n.t1("degrader.ed.formula_ph")
                    onEdited: (t) => { if (root.apply(root.dg.setEntry(root.did, picker.rowIdx, "formula", t)) === "") root.pickFor = "" }
                }
                AppButton { kind: "quiet"; compact: true; text: i18n.t1("degrader.ed.close"); onClicked: root.pickFor = "" }
            }
            SearchField {
                id: pickSearch
                objectName: "degrader.pickSearch"
                width: parent.width
                placeholder: i18n.t1("degrader.ed.search_ph")
                text: root.pickQuery
                onTextEdited: (t) => { root.pickQuery = t; picker.choices = root.dg.materialChoices(t) }
            }
            ListView {
                objectName: "degrader.pickList"
                width: parent.width
                height: 320 - 3 * Theme.space3 - 2 * Theme.controlHeight - Theme.space2
                clip: true
                T.ScrollBar.vertical: AppScrollBar {}
                cacheBuffer: 0
                boundsBehavior: Flickable.StopAtBounds
                model: picker.choices
                delegate: Rectangle {
                    id: ch
                    required property var modelData
                    objectName: "degrader.choice." + modelData.ref
                    width: ListView.view.width
                    height: 30
                    radius: Theme.radiusXS
                    color: chh2.hovered ? Theme.hover : "transparent"
                    HoverHandler { id: chh2 }
                    MixedText { x: 6; anchors.verticalCenter: parent.verticalCenter; text: ch.modelData.name; formulas: ch.modelData.isFormula; maxWidth: parent.width - 170 }
                    MixedText { anchors.right: parent.right; anchors.rightMargin: 6; anchors.verticalCenter: parent.verticalCenter; text: i18n.t("degrader.ed.choice_group", { group: ch.modelData.group, density: ch.modelData.densityText }); role: "caption"; muted: true }
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: { if (root.apply(root.dg.setEntryMaterialRef(root.did, picker.rowIdx, ch.modelData.ref)) === "") root.pickFor = "" }
                    }
                }
            }
        }
    }
}
