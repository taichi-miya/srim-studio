import QtQuick
import QtQuick.Templates as T
import QtQuick.Window
import Theme
import components

// ビームの画面（中央）。上から：名前（1 行入力を兼ねる）とディグレーダーのトグル → このビームの値（すぐ下）→ イオン数
// → 使うビーム → ディグレーダー（トグルを入れたときだけ。入れるとそこへ回す）。複製と主ボタンは下端の帯。
// 撃つ材料は 1 材料で選ぶ（下端の帯に「ビーム → 材料」）。断面の絵は置かない（本人 2026-12-15：値が名前の直下に来ればいい）。
Item {
    id: root
    objectName: "beamView"
    readonly property var info: backend.inspector
    readonly property bool ok: info !== null && info !== undefined && info.ids !== undefined && info.ids.length > 0 && info.kind === "beam"
    readonly property bool single: ok && info.ids.length === 1
    readonly property string bid: single ? info.ids[0] : ""
    readonly property var units: ["eV", "keV", "MeV", "GeV"]
    readonly property var unitKeV: ({ "eV": 0.001, "keV": 1, "MeV": 1000, "GeV": 1000000 })
    property string unit: "MeV"
    property string ionHint: ""
    property string energyHint: ""
    property string angleHint: ""
    property string massHint: ""
    property string chargeHint: ""
    property string ionsHint: ""

    function isMixed(x) { return x !== null && typeof x === "object" && x.mixed === true }
    function val(x) { return x !== null && typeof x === "object" ? x.value : x }      // 複数選択の共通の値は {value, mixed}
    function fmt(x) { return String(Number(Number(x).toPrecision(8))) }
    function thousands(n) { return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",") }
    function energyShown() {
        if (!ok || isMixed(info.energyKeV)) return "";
        return fmt(val(info.energyKeV) / unitKeV[unit]);
    }
    // 単位の既定は MeV。1 MeV 未満は keV（1 keV 未満は eV）、1 GeV 以上は GeV で開く。切り替えても同じエネルギーを換算して見せる
    function pickUnit() {
        if (!ok || isMixed(info.energyKeV)) { unit = "MeV"; return }
        var k = val(info.energyKeV);
        unit = k >= 1e6 ? "GeV" : k >= 1000 ? "MeV" : k >= 1 ? "keV" : "eV";
    }
    // 欄の数 × 単位 → keV（保存は keV）。1.1 × 1000 = 1100.0000000000002 のような端数は 12 桁で丸める
    function toKeV(v) { return Number((v * unitKeV[unit]).toPrecision(12)) }
    function clearHints() { ionHint = ""; energyHint = ""; angleHint = ""; massHint = ""; chargeHint = "" }
    // 名前の欄（1 行入力。「Si 3 MeV」「Fe 6.4 MeV 3+」）：打つたびに読み直してプレビュー。ビームの値が変わったら（今のまま・同じの判定も）読み直す
    readonly property var quick: {
        var dep = root.info;
        return root.single ? backend.parseBeamLine(root.bid, quickField.input.text) : ({ "state": "empty", "text": "" });
    }
    function applyQuick() {
        if (quickField.input.text.trim() === "") return;
        if (backend.applyBeamLine(root.bid, quickField.input.text) === "") {     // 読めないときはプレビューの一言がそのまま理由
            quickField.input.text = "";
            clearHints();
            pickUnit();
        }
    }
    function startEdit() { if (ok) { if (single) quickField.forceActiveFocus(); else ionField.forceActiveFocus() } }
    function chooseIon(sym) {
        ionHint = backend.edit("beam", info.ids, "ion", sym);
        ptPop.close();
    }
    readonly property var fl: backend.flow
    // ディグレーダー：付いていれば編集を開く。付いていないビームでも「使う」を入れた直後は選ぶ欄を出す
    readonly property string degId: single && typeof info.degraderId === "string" ? info.degraderId : ""
    property bool degWanted: false
    readonly property bool degOn: degId !== "" || degWanted
    readonly property var degSummary: {
        var it = backend.degraders.items;
        for (var i = 0; i < it.length; i++) if (it[i].id === degId) return it[i];
        return ({});
    }
    onDegIdChanged: if (degId === "") degWanted = false     // 外したら選ぶ欄も閉じる
    function attachNew(id) { if (id !== "") backend.degraders.attach(bid, id) }
    function engage(field) { if (single) backend.setFocusField(["beam", bid], field) }
    // トグルを入れた・「下で編集」：並びが決まってから、ディグレーダーの節の頭が見える所まで回す
    function jumpToDegrader() { jumpTimer.restart() }
    Timer {
        id: jumpTimer
        interval: 0
        onTriggered: {
            if (!degSection.visible) return;
            content.forceLayout();
            var y = content.y + degSection.y - Theme.space2;
            var target = Math.max(0, Math.min(y, flick.contentHeight - flick.height));
            if (Theme.reduceMotion) flick.contentY = target;
            else { scrollAnim.to = target; scrollAnim.restart() }
        }
    }
    NumberAnimation { id: scrollAnim; target: flick; property: "contentY"; duration: Theme.durMid; easing.type: Theme.easing }
    onBidChanged: { clearHints(); pickUnit(); degWanted = false; quickField.input.text = ""; ptPop.close() }   // 1 行入力も、別のビームへ持ち越さない
    Component.onCompleted: pickUnit()
    Connections {
        target: backend
        function onObjectCreated(kind, id) { if (kind === "beam") Qt.callLater(root.startEdit) }
    }
    Connections {
        target: root.Window.window
        ignoreUnknownSignals: true
        function onRenameRequested() { root.startEdit() }
    }

    // ---- 名前（＝1 行入力）とディグレーダーのトグル：回しても上に残す ----
    // ビームに自由な名前は無く、名前はイオンとエネルギー（例「3 MeV Si」）。名前の欄に打つと、その値がまとめて入る。
    // 上に残すので、ディグレーダーの節まで回してもトグルと名前の欄がいつも見える（チュートリアルの目印も動かない）
    Column {
        id: pinned
        objectName: "beam.pinned"
        x: Theme.space6; y: Theme.space6
        width: parent.width - 2 * Theme.space6
        spacing: Theme.space3
        Item {
            id: head
            objectName: "beam.head"
            width: parent.width
            height: 40
            MixedText {
                id: headText
                anchors.verticalCenter: parent.verticalCenter
                text: root.single ? root.info.energyText + " " + root.info.ion : (root.ok ? i18n.tn("beam.count", root.info.ids.length, {}) : i18n.t1("beam.pick"))
                role: "heading"
                formulas: false
            }
            TextField {
                id: quickField
                objectName: "beam.quick"
                visible: root.single
                x: headText.width + Theme.space5
                width: Math.max(220, Math.min(420, head.width - x - degRow.width - Theme.space5))
                anchors.verticalCenter: parent.verticalCenter
                placeholder: i18n.t1("beam.quick.placeholder")
                onAccepted: root.applyQuick()
            }
            Row {
                id: degRow
                visible: root.single
                x: quickField.x + quickField.width + Theme.space5
                anchors.verticalCenter: parent.verticalCenter
                spacing: Theme.space2
                Toggle {
                    id: degToggle
                    objectName: "beam.useDegrader"
                    anchors.verticalCenter: parent.verticalCenter
                    checked: root.degOn
                    onToggled: (v) => {
                        if (backend.tour) backend.tour.report("degrader_toggle", v)      // チュートリアル 2-5
                        if (v) {
                            root.degWanted = true;
                            if (backend.degraders.items.length === 0) root.attachNew(backend.degraders.createFromPreset("kasada-18"));
                            root.jumpToDegrader();
                        } else { root.degWanted = false; backend.degraders.attach(root.bid, "") }
                    }
                }
                MixedText {
                    anchors.verticalCenter: parent.verticalCenter
                    text: i18n.t1("beam.degrader")
                    role: "bodyStrong"
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: degToggle.toggled(!degToggle.checked) }
                }
                AppButton {
                    objectName: "beam.degraderJump"
                    visible: root.degOn
                    anchors.verticalCenter: parent.verticalCenter
                    compact: true; kind: "quiet"; icon: "chevronDown"; text: i18n.t1("beam.degrader_jump")
                    onClicked: root.jumpToDegrader()
                }
            }
        }
        // 名前の欄の使い方（空のとき）と、打っている間の読み取り結果。1 行で省くので、下の値の位置は動かない
        MixedText {
            objectName: "beam.quick.preview"
            readonly property string kind: root.quick.state      // empty・error・same・ok
            visible: root.single
            x: quickField.x + 1
            text: root.quick.text                                 // 空のときは使い方と例（backend.parseBeamLine）
            role: "caption"
            formulas: false
            color: kind === "error" ? Theme.danger : (kind === "ok" ? Theme.text : Theme.textMuted)
            maxWidth: Math.max(0, pinned.width - x)
        }
    }
    Rectangle {      // 下を回しているときだけ、上に残した名前の行との境目を引く
        anchors.top: flick.top
        x: Theme.space6
        width: parent.width - 2 * Theme.space6
        height: Theme.lineWidth
        color: Theme.line
        visible: flick.contentY > 0
        z: 1
    }

    Flickable {
        id: flick
        anchors.top: pinned.bottom
        anchors.topMargin: Theme.space3
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: bar.top
        contentWidth: width
        contentHeight: content.height + Theme.space2 + Theme.space6
        clip: true
        T.ScrollBar.vertical: AppScrollBar {}
        boundsBehavior: Flickable.StopAtBounds
        // ディグレーダーを外して中身が縮んだら、回しすぎた分を戻す（下が空のまま残らない）
        onContentHeightChanged: if (contentY > Math.max(0, contentHeight - height)) contentY = Math.max(0, contentHeight - height)
        Column {
            id: content
            x: Theme.space6; y: Theme.space2
            width: parent.width - 2 * Theme.space6
            spacing: Theme.space3

            // ---- このビームの値（名前の直下）----
            Flow {
                id: values
                objectName: "beam.values"
                visible: root.ok
                width: parent.width
                spacing: Theme.space5
                Column {
                    spacing: 4
                    MixedText { text: i18n.t1("beam.field.ion"); role: "caption"; muted: true }
                    Row {
                        spacing: Theme.space1
                        TextField {
                            id: ionField
                            objectName: "beam.ion"
                            width: 80
                            value: root.ok && !root.isMixed(root.info.ion) ? root.val(root.info.ion) : ""
                            placeholder: root.ok && root.isMixed(root.info.ion) ? i18n.t1("beam.mixed") : ""
                            hint: root.ionHint; hintDanger: true
                            onEngaged: root.engage("ion")
                            onEdited: (t) => root.ionHint = backend.edit("beam", root.info.ids, "ion", t)
                        }
                        AppButton {
                            id: ptButton
                            objectName: "beam.periodicButton"
                            height: Theme.fieldHeight
                            compact: true; kind: "secondary"; text: i18n.t1("beam.periodic")
                            onClicked: ptPop.show()
                        }
                    }
                }
                Column {
                    spacing: 4
                    MixedText { text: i18n.t1("beam.field.energy"); role: "caption"; muted: true }
                    Row {
                        spacing: Theme.space1
                        NumberField {
                            objectName: "beam.energy"
                            width: 110
                            value: root.energyShown()
                            mixed: root.ok && root.isMixed(root.info.energyKeV)
                            step: root.unit === "MeV" || root.unit === "GeV" ? 0.1 : 10
                            hint: root.energyHint; hintDanger: true
                            onEngaged: root.engage("energy")
                            onEdited: (t) => {
                                var v = Number(t.replace(",", "."));
                                root.energyHint = t.trim() === "" || isNaN(v) ? i18n.t1("beam.err.energy_nan")
                                                : backend.edit("beam", root.info.ids, "energy_keV", String(root.toKeV(v)));
                            }
                        }
                        Dropdown {
                            objectName: "beam.energyUnit"
                            width: 84
                            model: root.units
                            currentIndex: root.units.indexOf(root.unit)
                            onActivated: (i) => root.unit = root.units[i]
                        }
                    }
                }
                Column {
                    spacing: 4
                    MixedText { text: i18n.t1("beam.field.angle"); role: "caption"; muted: true }
                    NumberField {
                        objectName: "beam.angle"
                        width: 90
                        value: root.ok && !root.isMixed(root.info.angle) ? root.fmt(root.val(root.info.angle)) : ""
                        mixed: root.ok && root.isMixed(root.info.angle)
                        unit: "°"
                        step: 1
                        hint: root.angleHint; hintDanger: true
                        onEngaged: root.engage("angle")
                        onEdited: (t) => root.angleHint = backend.edit("beam", root.info.ids, "angle_deg", t)
                    }
                }
                Column {
                    spacing: 4
                    MixedText { text: i18n.t1("beam.field.charge"); role: "caption"; muted: true }
                    NumberField {
                        objectName: "beam.charge"
                        width: 84
                        value: root.ok && !root.isMixed(root.info.charge) && root.val(root.info.charge) !== null
                               && root.val(root.info.charge) !== undefined ? String(root.val(root.info.charge)) : ""
                        mixed: root.ok && root.isMixed(root.info.charge)
                        unit: "+"
                        step: 1
                        hint: root.chargeHint; hintDanger: true
                        onEdited: (t) => root.chargeHint = backend.edit("beam", root.info.ids, "charge", t)
                    }
                }
            }
            // 質量は別の行（質量の欄を押すと右の欄が開いて中央が狭くなる。上の並びが折り返しても、押した欄が動かない）
            Column {
                visible: root.ok
                spacing: 4
                MixedText { text: i18n.t1("beam.field.mass"); role: "caption"; muted: true }
                Row {
                    spacing: Theme.space3
                    NumberField {
                        objectName: "beam.mass"
                        width: 120
                        readonly property bool dflt: root.single && root.info.mass == null
                        value: root.single ? (dflt ? (root.info.massDefault != null ? root.fmt(root.info.massDefault) : "") : root.fmt(root.info.mass)) : ""
                        mixed: root.ok && !root.single
                        unit: "amu"
                        hint: root.massHint; hintDanger: true
                        onEngaged: root.engage("mass")
                        onEdited: (t) => root.massHint = backend.edit("beam", root.info.ids, "mass", t)
                    }
                    MixedText {
                        objectName: "beam.massSource"
                        visible: root.single
                        anchors.verticalCenter: parent.verticalCenter
                        role: "caption"
                        muted: true
                        text: !root.single ? "" : root.info.mass == null ? i18n.t1("beam.mass.default")
                              : (root.info.massSource !== "" ? i18n.t("beam.mass.source", {source: root.info.massSource}) : i18n.t1("beam.no_source"))
                        maxWidth: 220
                    }
                }
            }
            UiText {
                visible: root.ok
                width: parent.width
                topPadding: Theme.space1
                wrapMode: Text.Wrap
                role: "caption"
                muted: true
                text: i18n.t1("beam.note.mass")
            }

            // ---- イオン数（次へ：計算 で作る計算に入る）----
            Rectangle { width: parent.width; height: Theme.lineWidth; color: Theme.line }
            Row {
                objectName: "beam.ionsRow"
                spacing: Theme.space3
                MixedText { anchors.verticalCenter: parent.verticalCenter; text: i18n.t1("beam.ions.title"); role: "bodyStrong" }
                NumberField {
                    objectName: "beam.ions"
                    anchors.verticalCenter: parent.verticalCenter
                    width: 130
                    value: String(backend.flowIons)
                    unit: i18n.tn("beam.ions.unit", Number(backend.flowIons) === 1 ? 1 : 2, {})
                    step: 1000
                    hint: root.ionsHint; hintDanger: true
                    onEdited: (t) => root.ionsHint = backend.setFlowIons(t)
                }
                UiText {
                    anchors.verticalCenter: parent.verticalCenter
                    width: Math.max(160, content.width - 130 - 90 - 2 * Theme.space3)
                    wrapMode: Text.Wrap
                    role: "caption"
                    muted: true
                    text: i18n.t1("beam.ions.note")
                }
            }

            // ---- 使うビーム（複数選べる。選んだ数だけ計算ができる）----
            Rectangle { width: parent.width; height: Theme.lineWidth; color: Theme.line }
            Column {
                width: parent.width
                spacing: Theme.space1
                Row {
                    spacing: Theme.space2
                    MixedText { text: i18n.t1("beam.use.title"); role: "bodyStrong" }
                    MixedText { text: i18n.t1("beam.use.note"); role: "caption"; muted: true; anchors.baseline: parent.children[0].baseline }
                }
                Flow {
                    width: parent.width
                    spacing: Theme.space2
                    Repeater {
                        model: backend.beams
                        Rectangle {
                            id: chip
                            required property var model
                            objectName: "beamChoice." + model.id
                            width: chipRow.implicitWidth + 2 * Theme.space3
                            height: 36
                            radius: Theme.radiusS
                            color: chip.model.selected ? Theme.selection : (ch.hovered ? Theme.hover : "transparent")
                            border.width: chip.model.selected ? 2 : Theme.lineWidth
                            border.color: chip.model.selected ? Theme.accent : Theme.line
                            HoverHandler { id: ch }
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: backend.select("beam", chip.model.id, "toggle") }
                            Row {
                                id: chipRow
                                x: Theme.space3
                                anchors.verticalCenter: parent.verticalCenter
                                spacing: Theme.space2
                                Icon { anchors.verticalCenter: parent.verticalCenter; name: chip.model.selected ? "check" : "beam"; color: chip.model.selected ? Theme.accent : Theme.textMuted }
                                MixedText { anchors.verticalCenter: parent.verticalCenter; text: chip.model.title; formulas: false; medium: chip.model.selected }
                            }
                        }
                    }
                    AppButton {
                        objectName: "beam.new"
                        height: 36
                        kind: "quiet"; icon: "plus"; text: i18n.t1("beam.new")
                        onClicked: backend.create("beam")
                    }
                }
            }

            // ---- ディグレーダー（エネルギー減衰ホイール）：ビームに付ける。docs/design/degrader.md ----
            Rectangle { width: parent.width; height: Theme.lineWidth; color: Theme.line; visible: degSection.visible }
            Column {
                id: degSection
                objectName: "beam.degraderSection"
                visible: root.single && root.degOn
                width: parent.width
                spacing: Theme.space3
                Row {
                    spacing: Theme.space3
                    MixedText { text: i18n.t1("beam.degrader"); role: "bodyStrong" }
                    MixedText {
                        objectName: "beam.degraderSummary"
                        visible: root.degId !== ""
                        anchors.verticalCenter: parent.verticalCenter
                        text: root.degSummary.text || ""
                        role: "caption"; muted: true
                        maxWidth: content.width - 140
                    }
                    MixedText {
                        visible: root.degId === ""
                        anchors.verticalCenter: parent.verticalCenter
                        text: i18n.t1("beam.deg.note_empty")
                        role: "caption"; muted: true
                        maxWidth: content.width - 140
                    }
                }
                Column {
                    spacing: 4
                    MixedText { text: i18n.t1("beam.deg.pick"); role: "caption"; muted: true }
                    Flow {
                        width: content.width
                        spacing: Theme.space2
                        Repeater {
                            model: backend.degraders.items
                            Rectangle {
                                id: dchip
                                required property var modelData
                                readonly property bool on: modelData.id === root.degId
                                objectName: "beam.degrader." + modelData.id
                                width: dRow.implicitWidth + 2 * Theme.space3
                                height: 36
                                radius: Theme.radiusS
                                color: on ? Theme.selection : (dch.hovered ? Theme.hover : "transparent")
                                border.width: on ? 2 : Theme.lineWidth
                                border.color: on ? Theme.accent : Theme.line
                                HoverHandler { id: dch }
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: backend.degraders.attach(root.bid, dchip.modelData.id) }
                                Row {
                                    id: dRow
                                    x: Theme.space3
                                    anchors.verticalCenter: parent.verticalCenter
                                    spacing: Theme.space2
                                    Icon { anchors.verticalCenter: parent.verticalCenter; name: dchip.on ? "check" : "dot"; color: dchip.on ? Theme.accent : Theme.textMuted }
                                    MixedText { anchors.verticalCenter: parent.verticalCenter; text: dchip.modelData.name; formulas: false; medium: dchip.on }
                                    MixedText {
                                        anchors.verticalCenter: parent.verticalCenter
                                        text: dchip.modelData.errors.length > 0 ? i18n.t1("beam.deg.incomplete") : (dchip.modelData.mode === "slots" ? i18n.tn("beam.deg.slots", dchip.modelData.nSlots, {}) : i18n.t1("beam.deg.fractions"))
                                        role: "caption"
                                        color: dchip.modelData.errors.length > 0 ? Theme.danger : Theme.textMuted
                                    }
                                }
                            }
                        }
                        Repeater {
                            model: backend.degraders.presets
                            AppButton {
                                required property var modelData
                                objectName: "beam.degraderPreset." + modelData.id
                                height: 36
                                kind: "quiet"; icon: "plus"; text: i18n.t("beam.deg.from_preset", {name: modelData.name})
                                onClicked: root.attachNew(backend.degraders.createFromPreset(modelData.id))
                            }
                        }
                        AppButton {
                            objectName: "beam.degraderNewSlots"
                            height: 36
                            kind: "quiet"; icon: "plus"; text: i18n.t1("beam.deg.new_slots")
                            onClicked: root.attachNew(backend.degraders.createEmpty("slots"))
                        }
                        AppButton {
                            objectName: "beam.degraderNewFractions"
                            height: 36
                            kind: "quiet"; icon: "plus"; text: i18n.t1("beam.deg.new_fractions")
                            onClicked: root.attachNew(backend.degraders.createEmpty("fractions"))
                        }
                    }
                }
                MixedText {
                    visible: root.degId === ""
                    text: i18n.t1("beam.deg.unattached")
                    role: "caption"; color: Theme.danger
                }
                DegraderEditor {
                    objectName: "beam.degraderEditor"
                    visible: root.degId !== ""
                    width: content.width
                    did: root.degId
                    beamId: root.bid
                }
            }
        }
    }

    // 周期表（「周期表」のボタンの下に浮かせる。いまのイオンを強調。押すか Enter で決まる・Esc で閉じる）
    Popover {
        id: ptPop
        objectName: "beam.ionPopup"
        anchorItem: ptButton
        readonly property var cur: root.ok && !root.isMixed(root.info.ion) ? root.val(root.info.ion) : ""
        // 開くたびに元素を読み直し（SRIM の場所を後から設定しても合う）、枠をいまのイオンに置いてから周期表にフォーカス
        onOpenChanged: {
            if (open) { pt.elements = backend.periodicTable(); pt.cursor = ""; pt.startCursor(); pt.forceActiveFocus() }
            if (backend.tour) backend.tour.report(open ? "periodic_open" : "periodic_closed", true)    // チュートリアル 2-3
        }
        Column {
            spacing: Theme.space2
            Item {
                width: pt.width
                height: 24
                MixedText { anchors.verticalCenter: parent.verticalCenter; text: i18n.t1("beam.pt.title"); role: "bodyStrong" }
                MixedText {
                    objectName: "beam.ionPopup.hot"
                    readonly property var e: pt.elementOf(pt.hot)
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    text: e ? i18n.t(e.symbol === ptPop.cur ? "beam.pt.hot_current" : "beam.pt.hot", {symbol: e.symbol, name: e.name, z: e.z}) : ""
                    formulas: false
                    muted: true
                }
            }
            PeriodicTable {
                id: pt
                objectName: "beam.periodicTable"
                width: 18 * 28 + 17 * 2
                selected: ptPop.cur !== "" ? [ptPop.cur] : []
                onToggled: (s) => root.chooseIon(s)
            }
            UiText {
                text: i18n.t1("beam.pt.help")
                role: "caption"
                muted: true
            }
        }
    }

    // 主ボタンは下端の帯（値の欄まで回しても隠れない）
    readonly property int barHeight: bar.visible ? bar.height : 0     // Main.qml が一言をこの上に出す
    ActionBar {
        id: bar
        anchors.bottom: parent.bottom
        width: parent.width
        note: root.fl.materials.length === 0 ? i18n.t1("beam.bar.no_material")
              : root.fl.pairs > 0 ? root.fl.beams.map(function (b) { return b.title }).join(i18n.t1("beam.sep")) + " → " + root.fl.materials.map(function (m) { return m.name }).join(i18n.t1("beam.sep"))
              : i18n.t1("beam.bar.no_beam")
        noteDetail: root.fl.pairs > 0 ? i18n.tn("beam.bar.detail", root.fl.pairs, {ions: root.thousands(backend.flowIons)}) : ""
        AppButton {
            objectName: "beam.duplicate"
            visible: root.ok
            kind: "secondary"; icon: "copy"; text: i18n.t1("beam.duplicate")
            onClicked: backend.duplicate("beam", root.ok ? root.info.ids : [])
        }
        AppButton {
            objectName: "beam.makeCalc"
            kind: "primary"
            text: root.fl.pairs > 1 ? i18n.t("beam.next_n", {n: root.fl.pairs}) : i18n.t1("beam.next"); keys: ["Ctrl", "Enter"]
            enabled: root.fl.pairs > 0
            onClicked: backend.createFlowCalcs()
        }
    }
}
