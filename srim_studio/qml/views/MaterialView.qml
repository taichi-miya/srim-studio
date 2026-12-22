import QtQuick
import QtQuick.Templates as T
import QtQuick.Window
import Theme
import components

// 材料の画面（中央）。見出し（名前・判定）／要点／左に断面図／右に選んだ層の組成と元素表。マイ材料・複製・主ボタン「次へ：ビーム」は下端の帯。
// 作り方はモーダルなし：「新しい材料」→ 名前の欄 → 化学式（または元素と比）で Enter → 元素が展開される。
// 中央の欄を押す（またはフォーカスが入る）と、インスペクターはその欄の候補（密度・E_d・lattice・surface）に替わる。
Item {
    id: root
    objectName: "materialView"
    readonly property var info: backend.inspector
    readonly property bool single: info !== null && info !== undefined && info.layers !== undefined
    readonly property var fp: backend.focusPath
    readonly property string mid: single ? info.id : ""
    readonly property int layerIdx: single ? Math.max(0, Math.min(fp.length >= 3 ? fp[2] : 0, info.layers.length - 1)) : 0
    readonly property var ly: single ? info.layers[layerIdx] : null
    readonly property bool lyEmpty: ly !== null && ly.atoms.length === 0
    readonly property string focusSymbol: fp.length >= 4 ? String(fp[3]) : ""
    readonly property string focusField: backend.focusField
    readonly property bool nameIsFormula: single && info.layers.length > 0 && info.layers[0].formula === info.name
    readonly property var fl: backend.flow
    property bool editingName: false
    property string densityHint: ""
    property string widthHint: ""
    property string compHint: ""
    property string compMode: "formula"          // formula | ratio（どちらも同じ層の組成を映すだけ。切り替えても値は変わらない）
    property string basis: "at"                  // at（原子比）| wt（wt%）| atpct（at%）| vol（vol%）。material.basis の番号は 0〜3 の順
    readonly property var bases: ["at", "wt", "atpct", "vol"]
    readonly property string ratioLabel: compMode !== "ratio" ? i18n.t1("material.ratio_short") : basis === "wt" ? "wt%" : basis === "at" ? i18n.t1("material.ratio_short") : "at%"
    property bool picking: false                 // 周期表を開いている
    property var pending: []                     // 周期表で選んでいる元素
    // 元素表の欄の幅：右の列の幅に合わせる（1280 の窓でも surface まで収まる）
    readonly property int cw: Math.max(48, Math.min(76, Math.floor((rightCol.width - 44 - 3 * Theme.space1) / 4)))
    function colX(i) { return 44 + i * (cw + Theme.space1) }
    // 元素表の出典を、幅 w に収まる 1 行目と残り（2 行目）に分ける。区切り（空白・「・」・括弧の前）で切れるならそこで
    FontMetrics { id: srcFm; font.family: Theme.fontSans; font.pixelSize: Theme.caption }
    function splitSource(s, w) {
        var room = w - Theme.space3;            // 数字は等幅の書体で少し広く描くので、その分の余裕
        if (room <= 0 || srcFm.advanceWidth(s) <= room) return [s, ""];
        var lo = 1, hi = s.length - 1;
        while (lo < hi) {
            var mid = Math.ceil((lo + hi) / 2);
            if (srcFm.advanceWidth(s.substring(0, mid)) <= room) lo = mid; else hi = mid - 1;
        }
        var cut = lo;
        for (var i = lo; i > Math.floor(lo * 0.6); i--) {
            if (" 　・、，,;".indexOf(s.charAt(i - 1)) >= 0 || "(（".indexOf(s.charAt(i)) >= 0) { cut = i; break }   // i18n: keep 出典の文字列を切る区切りの文字（表示文ではない）
        }
        return [s.substring(0, cut).replace(/\s+$/, ""), s.substring(cut).replace(/^\s+/, "")];
    }
    property Item tipFor: null                  // 全文を浮かせて出している出典（元素表の行の中の Item）
    function showTip(item, on) {
        if (on) tipFor = item;
        else if (tipFor === item) tipFor = null;
    }

    function fmt(x) { return String(Number(Number(x).toPrecision(8))) }
    function layerPath() { return ["material", root.mid, root.layerIdx] }
    function engage(field) { backend.setFocusField(layerPath(), field) }
    function engageAtom(sym, field) { backend.setFocusField(["material", root.mid, root.layerIdx, sym], field) }
    function startRename() {
        if (!single) return;
        editingName = true;
        nameField.input.text = info.name;
        nameField.forceActiveFocus();
    }
    function commitName(text) {
        var t = text.trim();
        editingName = false;
        if (t !== "" && t !== info.name) backend.edit("material", [mid], "name", t);
    }
    // 元素表の比の欄の値。wt%・at% は表示では 4 桁に丸め、入れ直すとき（raw）は丸めない。vol% のときは at% を見せる（読むだけ）
    function atomValue(a, raw) {
        var b = compMode === "ratio" ? basis : "at";
        if (b === "at") return a.stoich;
        var v = b === "wt" ? a.wt : a.atpct;
        return raw ? v : Number(v.toPrecision(4));
    }
    // 元素表・周期表で比を変えたとき：層の組成を丸ごと入れ直す（残る元素の E_d・出典はそのまま）
    function commitComposition(symbols, values, b) {
        compHint = backend.setLayerComposition(mid, layerIdx, symbols, values, b || basis);
        return compHint;
    }
    function commitRatio(sym, text, b) {
        var v = Number(String(text).replace(",", "."));
        if (isNaN(v)) { compHint = i18n.t1("material.err.ratio_nan"); return }
        var syms = [], vals = [];
        for (var i = 0; i < ly.atoms.length; i++) {
            syms.push(ly.atoms[i].symbol);
            vals.push(ly.atoms[i].symbol === sym ? v : (b === "at" ? ly.atoms[i].stoich : b === "wt" ? ly.atoms[i].wt : ly.atoms[i].atpct));
        }
        commitComposition(syms, vals, b);
    }
    function openPicker() { pending = ly ? ly.atoms.map(function (a) { return a.symbol }) : []; picking = true }
    function togglePending(sym) {
        var p = pending.slice(), i = p.indexOf(sym);
        if (i >= 0) p.splice(i, 1); else p.push(sym);
        pending = p;
    }
    function confirmPicker() {
        if (pending.length === 0) { compHint = i18n.t1("material.err.no_elements"); return }
        var cur = {}, i;
        for (i = 0; i < ly.atoms.length; i++) cur[ly.atoms[i].symbol] = atomValue(ly.atoms[i], true);
        if (root.basis === "vol") root.basis = "atpct";      // 周期表で元素を足すのは at% で（vol% は相の欄で入れる）
        var vals = pending.map(function (s) { return cur[s] !== undefined ? cur[s] : (root.basis === "at" ? 1 : 10) });
        if (commitComposition(pending, vals) === "") picking = false;
    }
    onMidChanged: { densityHint = ""; widthHint = ""; compHint = ""; picking = false }
    onLayerIdxChanged: { densityHint = ""; widthHint = ""; compHint = ""; picking = compMode === "ratio" && basis !== "vol" && lyEmpty }
    onCompModeChanged: if (compMode === "ratio" && basis !== "vol" && lyEmpty) openPicker()
    onBasisChanged: if (basis === "vol") picking = false

    Connections {
        target: backend
        function onObjectCreated(kind, id) { if (kind === "material") Qt.callLater(root.startRename) }
        function onFieldFocusRequested(name) { if (name.indexOf("material.width.") === 0) Qt.callLater(function () { widthField.forceActiveFocus() }) }
    }
    Connections {
        target: root.Window.window
        ignoreUnknownSignals: true
        function onRenameRequested() { root.startRename() }
    }

    UiText {
        visible: !root.single
        x: Theme.space6; y: Theme.space6
        width: parent.width - 2 * Theme.space6
        wrapMode: Text.Wrap
        muted: true
        text: root.info && root.info.ids && root.info.ids.length > 1
              ? i18n.tn("material.none.multi", root.info.ids.length, {})
              : i18n.t1("material.none.pick")
    }

    Flickable {
        id: flick
        visible: root.single
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: bar.top
        contentWidth: width
        contentHeight: content.height + Theme.space6 * 2
        clip: true
        T.ScrollBar.vertical: AppScrollBar {}
        boundsBehavior: Flickable.StopAtBounds

        Item {
            id: content
            x: Theme.space6; y: Theme.space5
            width: parent.width - 2 * Theme.space6
            height: body.y + body.height

            // ---- 見出し ----
            Item {
                id: head
                width: parent.width
                height: 40
                MixedText {
                    id: nameText
                    visible: !root.editingName
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.single ? root.info.name : ""
                    role: "heading"
                    formulas: root.nameIsFormula
                    maxWidth: head.width - 120
                    MouseArea { anchors.fill: parent; onDoubleClicked: root.startRename() }
                }
                TextField {
                    id: nameField
                    objectName: "material.name"
                    visible: root.editingName
                    width: 240
                    anchors.verticalCenter: parent.verticalCenter
                    value: root.single ? root.info.name : ""
                    onEdited: (t) => root.commitName(t)
                    onAccepted: { root.editingName = false; formulaField.forceActiveFocus() }
                    onBlurred: root.editingName = false
                }
                Tag {
                    visible: root.single && root.info.classLabel !== "" && !root.editingName
                    anchors.left: nameText.right
                    anchors.leftMargin: Theme.space3
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.single ? root.info.classLabel : ""
                }
            }

            // ---- 要点 ----
            Row {
                id: facts
                y: head.height + Theme.space3
                spacing: Theme.space6
                Row { spacing: Theme.space2; MixedText { text: i18n.t1("material.fact.thickness"); muted: true }
                    Quantity { value: root.single ? root.fmt(root.info.totalUm) : ""; unit: "µm"; strong: true } }
                Row { spacing: Theme.space2; MixedText { text: i18n.t1("material.fact.layers"); muted: true }
                    Quantity { value: root.single ? String(root.info.layers.length) : ""; strong: true } }
                Row { spacing: Theme.space2; MixedText { text: i18n.t1("material.fact.atom_density"); muted: true }
                    SciNumber { mantissa: root.single ? root.info.nAtoms.m : ""; exponent: root.single ? root.info.nAtoms.e : ""; unit: "atoms/cm³" } }
            }
            Rectangle { y: facts.y + facts.height + Theme.space4; width: parent.width; height: Theme.lineWidth; color: Theme.line }

            // ---- 周期表（「元素と比」で元素を選ぶあいだだけ。幅いっぱいに出し、狭い窓でも押せる大きさにする）----
            Column {
                id: picker
                visible: root.compMode === "ratio" && root.picking
                y: facts.y + facts.height + Theme.space5
                width: parent.width
                spacing: Theme.space2
                MixedText { text: i18n.t("material.picker.title", {layer: root.layerIdx + 1}); role: "bodyStrong" }
                PeriodicTable {
                    objectName: "material.periodicTable"
                    width: Math.min(parent.width, 18 * 34 + 17 * 2)
                    elements: root.picking ? backend.periodicTable() : []
                    selected: root.pending
                    onToggled: (s) => root.togglePending(s)
                }
                Row {
                    id: pickerActions
                    spacing: Theme.space2
                    AppButton {
                        objectName: "material.confirmElements"
                        compact: true; kind: "secondary"
                        text: i18n.tn("material.picker.confirm", root.pending.length, {})
                        enabled: root.pending.length > 0
                        onClicked: root.confirmPicker()
                    }
                    AppButton { compact: true; kind: "quiet"; text: i18n.t1("material.picker.cancel"); onClicked: root.picking = false }
                    MixedText {
                        anchors.verticalCenter: parent.verticalCenter
                        text: root.pending.join(i18n.t1("material.sep"))
                        role: "caption"; muted: true
                        formulas: false
                    }
                }
                UiText {
                    width: parent.width; wrapMode: Text.Wrap; role: "caption"; muted: true
                    text: i18n.t("material.picker.note", {ratio: root.basis === "at" ? "1" : "10 %"})
                }
                Rectangle { width: parent.width; height: Theme.lineWidth; color: Theme.line }
            }

            // ---- 本体 ----
            Item {
                id: body
                y: picker.visible ? picker.y + picker.height + Theme.space5 : facts.y + facts.height + Theme.space5
                width: parent.width
                height: Math.max(stackCol.height, rightCol.height)

                Column {
                    id: stackCol
                    width: Math.min(340, Math.round(parent.width * 0.46))
                    spacing: Theme.space2
                    Row {
                        spacing: Theme.space2
                        MixedText { text: i18n.t1("material.stack.title"); role: "bodyStrong" }
                        MixedText { text: i18n.t1("material.stack.note"); role: "caption"; muted: true; anchors.baseline: parent.children[0].baseline }
                    }
                    LayerStack {
                        objectName: "material.stack"
                        width: parent.width
                        height: 440
                        layers: root.single ? root.info.layers.map(function (l) {
                            return { "formula": l.formula !== "" ? l.formula : "", "thickness": l.widthUm, "density": l.density, "empty": l.atoms.length === 0 } }) : []
                        selectedLayer: root.layerIdx
                        beamLabel: root.fl.beams.length === 1 ? i18n.t("material.stack.beam", {title: root.fl.beams[0].title})
                                 : root.fl.beams.length > 1 ? i18n.tn("material.stack.beams", root.fl.beams.length, {}) : i18n.t1("material.stack.beam_default")
                        onLayerClicked: (i) => backend.setFocusField(["material", root.mid, i], "layer")
                        onEmptyLayerClicked: (i) => backend.startLayerPick(root.mid, i)
                        onMaterialDropped: (i, id) => { var r = backend.fillLayer(root.mid, i, id); if (r !== "") root.compHint = r }
                    }
                    Row {
                        spacing: Theme.space2
                        AppButton {
                            objectName: "material.addLayer"
                            kind: "quiet"; compact: true; icon: "plus"; text: i18n.t1("material.add_layer")
                            onClicked: { backend.addLayer(root.mid); backend.setFocusField(["material", root.mid, backend.inspector.layers.length - 1], "layer") }
                        }
                        AppButton {
                            objectName: "material.pickForLayer"
                            kind: "quiet"; compact: true; icon: "layers"
                            text: i18n.t("material.pick_for_layer", {layer: root.layerIdx + 1})
                            onClicked: backend.startLayerPick(root.mid, root.layerIdx)
                        }
                    }
                    UiText {
                        visible: backend.layerPick.mid === root.mid
                        width: parent.width
                        wrapMode: Text.Wrap
                        role: "caption"
                        color: Theme.accent
                        text: i18n.t("material.layer_pick_hint", {label: backend.layerPick.label || ""})
                    }
                }

                Column {
                    id: rightCol
                    x: stackCol.width + Theme.space5
                    width: parent.width - x
                    spacing: Theme.space3

                    // 選んだ層の組成：化学式か、元素と比か
                    Item {
                        width: parent.width
                        height: 28
                        MixedText { anchors.verticalCenter: parent.verticalCenter; text: i18n.t("material.comp.title", {layer: root.layerIdx + 1}); role: "bodyStrong" }
                        Segmented {
                            objectName: "material.compMode"
                            anchors.right: parent.right
                            width: 176
                            small: true
                            model: [i18n.t1("material.comp.formula"), i18n.t1("material.comp.ratio")]
                            currentIndex: root.compMode === "ratio" ? 1 : 0
                            onActivated: (i) => root.compMode = i === 1 ? "ratio" : "formula"
                        }
                    }
                    Flow {
                        width: parent.width
                        spacing: Theme.space3
                        Column {
                            visible: root.compMode === "formula"
                            spacing: 4
                            MixedText { text: i18n.t1("material.field.formula"); role: "caption"; muted: true }
                            TextField {
                                id: formulaField
                                objectName: "material.formula." + root.layerIdx
                                width: 132
                                value: root.ly ? root.ly.formula : ""
                                placeholder: i18n.t1("material.example_formula")
                                hint: root.ly ? root.ly.error : ""
                                hintDanger: true
                                onEngaged: root.engage("formula")
                                onEdited: (t) => backend.setLayerFormula(root.mid, root.layerIdx, t)
                            }
                        }
                        Column {
                            spacing: 4
                            MixedText { text: i18n.t1("material.field.density"); role: "caption"; muted: true }
                            NumberField {
                                objectName: "material.density." + root.layerIdx
                                width: 112
                                value: root.ly ? root.fmt(root.ly.density) : ""
                                unit: "g/cm³"
                                step: 0.01
                                onEngaged: root.engage("density")
                                onEdited: (t) => root.densityHint = backend.edit("material", [root.mid], "layer" + root.layerIdx + ".density", t)
                            }
                        }
                        Column {
                            spacing: 4
                            MixedText { text: i18n.t1("material.field.thickness"); role: "caption"; muted: true }
                            NumberField {
                                id: widthField
                                objectName: "material.width." + root.layerIdx
                                width: 100
                                value: root.ly ? root.fmt(root.ly.widthUm) : ""
                                unit: "µm"
                                step: 0.1
                                onEngaged: root.engage("width")
                                onEdited: (t) => root.widthHint = backend.edit("material", [root.mid], "layer" + root.layerIdx + ".width_um", t)
                            }
                        }
                    }
                    Item { width: 1; height: root.compMode === "formula" && root.ly && root.ly.error !== "" ? 14 : 0 }   // 化学式の欄の下の一言の場所
                    UiText {   // 欄の直下の一言（化学式の誤り・値の範囲）
                        objectName: "material.compHint"
                        visible: text !== ""
                        width: parent.width
                        wrapMode: Text.Wrap
                        role: "caption"
                        color: Theme.danger
                        text: root.compMode === "formula" && root.ly && root.ly.error !== "" ? "" : (root.ly && root.ly.error !== "" ? root.ly.error : (root.compHint || root.densityHint || root.widthHint))
                    }

                    // 元素と比：周期表で元素を選び（複数）、決定してから元素表の比を入れる
                    Flow {
                        visible: root.compMode === "ratio"
                        width: parent.width
                        spacing: Theme.space2
                        Segmented {
                            objectName: "material.basis"
                            width: 300
                            small: true
                            model: [i18n.t1("material.ratio_short"), "wt%", "at%", "vol%"]
                            currentIndex: Math.max(0, root.bases.indexOf(root.basis))
                            onActivated: (i) => root.basis = root.bases[i]
                        }
                        AppButton {
                            objectName: "material.openTable"
                            visible: root.basis !== "vol"
                            compact: true; kind: "secondary"
                            text: root.picking ? i18n.t1("material.table.close") : i18n.t1("material.table.open")
                            onClicked: root.picking ? root.picking = false : root.openPicker()
                        }
                    }
                    UiText {   // 入れ方の意味（原子比と at% の違い・wt% の直し方）
                        objectName: "material.basisNote"
                        visible: root.compMode === "ratio" && root.basis !== "vol"
                        width: parent.width; wrapMode: Text.Wrap
                        role: "caption"; muted: true
                        text: root.basis === "at" ? i18n.t1("material.basis.at_note")
                            : root.basis === "atpct" ? i18n.t1("material.basis.atpct_note")
                            : i18n.t1("material.basis.wt_note")
                    }
                    VolumeMix {
                        visible: root.compMode === "ratio" && root.basis === "vol"
                        width: parent.width
                        mid: root.mid
                        layerIdx: root.layerIdx
                    }

                    Row {
                        spacing: Theme.space2
                        visible: root.single && root.info.layers.length > 1
                        AppButton { objectName: "material.layerUp"; compact: true; kind: "quiet"; text: i18n.t1("material.layer.up"); enabled: root.layerIdx > 0
                            onClicked: backend.moveLayer(root.mid, root.layerIdx, root.layerIdx - 1) }
                        AppButton { objectName: "material.layerDown"; compact: true; kind: "quiet"; text: i18n.t1("material.layer.down"); enabled: root.single && root.layerIdx < root.info.layers.length - 1
                            onClicked: backend.moveLayer(root.mid, root.layerIdx, root.layerIdx + 1) }
                        AppButton { objectName: "material.layerRemove"; compact: true; kind: "quiet"; text: i18n.t1("material.layer.remove")
                            onClicked: { var r = backend.removeLayer(root.mid, root.layerIdx); if (r !== "") root.widthHint = r } }
                    }

                    // 元素表（値はその場で直せる。押すとインスペクターがその値の文献の候補になる）
                    Item {
                        width: parent.width
                        height: 28
                        visible: root.ly !== null && root.ly.atoms.length > 0
                        Rectangle { anchors.fill: parent; radius: Theme.radiusS; color: Theme.hover }
                        MixedText { x: 8; anchors.verticalCenter: parent.verticalCenter; text: i18n.t1("material.table.element"); role: "caption"; muted: true }
                        MixedText { objectName: "material.ratioHeader"; x: root.colX(0); anchors.verticalCenter: parent.verticalCenter; text: root.ratioLabel; role: "caption"; muted: true }
                        MixedText { x: root.colX(1); anchors.verticalCenter: parent.verticalCenter; text: "E_d [eV]"; underscores: true; role: "caption"; muted: true }
                        MixedText { x: root.colX(2); anchors.verticalCenter: parent.verticalCenter; text: "lattice"; role: "caption"; muted: true }
                        MixedText { x: root.colX(3); anchors.verticalCenter: parent.verticalCenter; text: "surface"; role: "caption"; muted: true }
                    }
                    Column {
                        width: parent.width
                        Repeater {
                            model: root.ly ? root.ly.atoms.length : 0       // 数だけを渡す（値が変わっても欄を作り直さず、フォーカスが残る）
                            Item {
                                id: arow
                                required property int index
                                readonly property var a: root.ly && index < root.ly.atoms.length ? root.ly.atoms[index] : null
                                readonly property string sym: a ? a.symbol : ""
                                objectName: "atom." + root.layerIdx + "." + sym
                                readonly property bool current: root.focusSymbol === sym
                                // E_d の出典：1 行に収まらなければ 2 行目へ。行の高さは文字と幅だけで決まる（ホバー・フォーカスでは変わらない）
                                readonly property string srcText: a ? i18n.t("material.src_tier", {source: a.source !== "" ? a.source : i18n.t1("material.no_source"), tier: a.tierLabel}) : ""
                                readonly property real srcW: width - root.colX(0) - 8
                                readonly property var srcLines: root.splitSource(srcText, srcW)
                                readonly property bool twoLines: srcLines[1] !== ""
                                // 2 行でも切れるときだけ、全文を浮かせて出す（出典にホバー、または E_d の欄に入力中）
                                readonly property bool tipWanted: src.truncated && (srcHover.hovered || edField.inputFocused)
                                onTipWantedChanged: root.showTip(src, tipWanted)
                                Component.onDestruction: root.showTip(src, false)
                                width: parent.width
                                height: twoLines ? 60 + Theme.lineCaption : 60
                                Rectangle { anchors.fill: parent; radius: Theme.radiusS; color: arow.current ? Theme.selection : (hh.hovered ? Theme.hover : "transparent") }
                                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: Theme.lineWidth; color: Theme.line; visible: !arow.current }
                                HoverHandler { id: hh }
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                    onClicked: backend.setFocusPath(["material", root.mid, root.layerIdx, arow.sym]) }
                                MixedText { x: 8; y: 10; text: arow.sym; role: "bodyStrong" }
                                NumberField {
                                    objectName: "atom." + root.layerIdx + "." + arow.sym + ".ratio"
                                    x: root.colX(0); y: 4; width: root.cw
                                    value: arow.a ? root.fmt(root.atomValue(arow.a)) : ""
                                    readOnly: root.compMode === "ratio" && root.basis === "vol"     // vol% は上の相の欄で入れる
                                    step: 0
                                    onEngaged: root.engageAtom(arow.sym, "stoich")
                                    onEdited: (t) => root.commitRatio(arow.sym, t, root.compMode === "ratio" ? root.basis : "at")
                                }
                                NumberField {
                                    id: edField
                                    objectName: "atom." + root.layerIdx + "." + arow.sym + ".ed"
                                    x: root.colX(1); y: 4; width: root.cw
                                    value: arow.a ? root.fmt(arow.a.e_d) : ""
                                    step: 1
                                    onEngaged: root.engageAtom(arow.sym, "e_d")
                                    onEdited: (t) => root.compHint = backend.setAtom(root.mid, root.layerIdx, arow.sym, "e_d", t)
                                }
                                NumberField {
                                    objectName: "atom." + root.layerIdx + "." + arow.sym + ".lattice"
                                    x: root.colX(2); y: 4; width: root.cw
                                    value: arow.a ? root.fmt(arow.a.lattice) : ""
                                    step: 0.1
                                    onEngaged: root.engageAtom(arow.sym, "lattice")
                                    onEdited: (t) => root.compHint = backend.setAtom(root.mid, root.layerIdx, arow.sym, "lattice", t)
                                }
                                NumberField {
                                    objectName: "atom." + root.layerIdx + "." + arow.sym + ".surface"
                                    x: root.colX(3); y: 4; width: root.cw
                                    value: arow.a ? root.fmt(arow.a.surface) : ""
                                    step: 0.1
                                    onEngaged: root.engageAtom(arow.sym, "surface")
                                    onEdited: (t) => root.compHint = backend.setAtom(root.mid, root.layerIdx, arow.sym, "surface", t)
                                }
                                Item {
                                    id: src
                                    objectName: "atom." + root.layerIdx + "." + arow.sym + ".source"
                                    readonly property string fullText: arow.srcText
                                    readonly property bool truncated: srcLine2.shown !== srcLine2.text || srcLine1.shown !== srcLine1.text
                                    x: root.colX(0); y: 38
                                    width: arow.srcW
                                    height: arow.twoLines ? 2 * Theme.lineCaption : Theme.lineCaption
                                    Accessible.role: Accessible.StaticText
                                    Accessible.name: fullText
                                    HoverHandler { id: srcHover }
                                    MixedText {
                                        id: srcLine1
                                        text: arow.srcLines[0]
                                        role: "caption"; muted: true
                                        maxWidth: arow.srcW
                                    }
                                    MixedText {
                                        id: srcLine2
                                        y: Theme.lineCaption
                                        visible: arow.twoLines
                                        text: arow.srcLines[1]
                                        role: "caption"; muted: true
                                        maxWidth: arow.srcW
                                    }
                                }
                            }
                        }
                    }
                    UiText {
                        visible: root.lyEmpty && root.compMode === "formula"
                        width: parent.width; wrapMode: Text.Wrap; role: "caption"; muted: true
                        text: i18n.t1("material.empty_hint")
                    }

                    // 判定の理由
                    MixedText { text: i18n.t1("material.why.title"); role: "bodyStrong"; visible: root.ly !== null && root.ly.atoms.length > 0 }
                    UiText {
                        objectName: "material.reasons"
                        visible: root.ly !== null && root.ly.atoms.length > 0
                        width: parent.width
                        wrapMode: Text.Wrap
                        muted: true
                        text: root.ly ? (root.ly.classLabel !== "" ? i18n.t("material.classified", {label: root.ly.classLabel}) + "\n" : "")
                                           + root.ly.atoms.map(function (a) { return a.reason }).filter(function (r) { return r !== "" }).join("\n") : ""
                    }
                    Row {
                        visible: root.ly !== null && root.ly.atoms.length > 0
                        spacing: 6
                        readonly property bool allRec: root.ly ? root.ly.atoms.every(function (a) { return a.recommended }) : false
                        Icon { visible: parent.allRec; name: "check"; color: Theme.success; anchors.verticalCenter: parent.verticalCenter }
                        MixedText {
                            anchors.verticalCenter: parent.verticalCenter
                            role: "caption"
                            muted: true
                            text: parent.allRec ? i18n.tn("material.recommended.all", root.ly.atoms.length, {}) : i18n.t1("material.recommended.some")
                        }
                        AppButton {
                            visible: !parent.allRec
                            objectName: "material.applyRecommendations"
                            compact: true; kind: "secondary"; text: i18n.t1("material.recommended.apply")
                            onClicked: backend.applyRecommendations(root.mid)
                        }
                    }

                    // この材料を使う計算
                    Row {
                        spacing: Theme.space2
                        MixedText { text: i18n.t1("material.used_by.title"); role: "bodyStrong" }
                        UiText { text: i18n.tn("material.used_by.count", root.single ? root.info.usedBy.length : 0, {}); role: "caption"; muted: true }
                    }
                    Column {
                        width: parent.width
                        Repeater {
                            model: root.single ? root.info.usedBy : []
                            Item {
                                id: urow
                                required property var modelData
                                objectName: "material.usedBy." + modelData.id
                                width: parent.width
                                height: 36
                                Rectangle { anchors.top: parent.top; width: parent.width; height: Theme.lineWidth; color: Theme.line }
                                MixedText { anchors.verticalCenter: parent.verticalCenter; text: urow.modelData.title; color: Theme.accent; maxWidth: urow.width - 120 }
                                MixedText { objectName: "material.usedByState"; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; text: urow.modelData.stateLabel; role: "caption"; muted: true }
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: backend.select("calc", urow.modelData.id, "single") }
                            }
                        }
                    }
                    UiText {
                        visible: root.single && root.info.usedBy.length > 0
                        width: parent.width
                        wrapMode: Text.Wrap
                        role: "caption"
                        muted: true
                        text: i18n.t1("material.used_by.note")
                    }
                }
            }
        }
    }

    // 主ボタンは下端の帯（どの段でも同じ場所）
    readonly property int barHeight: bar.visible ? bar.height : 0     // Main.qml が一言をこの上に出す
    ActionBar {
        id: bar
        visible: root.single
        anchors.bottom: parent.bottom
        width: parent.width
        note: root.single ? i18n.tn("material.bar.note", root.info.layers.length, {name: root.info.name, um: root.fmt(root.info.totalUm)}) : ""
        noteDetail: i18n.t1("material.bar.detail")
        AppButton {
            objectName: "material.saveMine"
            visible: root.single
            kind: "quiet"; text: i18n.t1("material.bar.save_mine")
            onClicked: backend.saveToMyMaterials(root.mid)
        }
        AppButton {
            objectName: "material.duplicate"
            kind: "secondary"; icon: "copy"; text: i18n.t1("material.bar.duplicate")
            onClicked: backend.duplicate("material", [root.mid])
        }
        AppButton {
            objectName: "material.pickBeam"
            kind: "primary"; text: i18n.t1("material.bar.next"); keys: ["Ctrl", "Enter"]
            onClicked: backend.goToBeams()
        }
    }

    // 元素表の出典の全文。行の中ではなくここ（中央の欄の上）に置く：Flickable と MixedText の切り抜きの外に出すため
    Rectangle {
        id: tip
        objectName: "material.sourceTip"
        readonly property Item src: root.tipFor
        readonly property real maxW: Math.min(420, root.width - 2 * Theme.space4)
        readonly property point at: {
            var dep = flick.contentY + root.width + root.height;      // 回したとき・窓の大きさを変えたときも付いていく
            return src ? src.mapToItem(root, 0, 0) : Qt.point(0, 0);
        }
        // 出典が回して見えなくなったら（E_d の欄に入力中のまま回したときなど）出さない
        readonly property bool srcInView: src !== null && at.y >= flick.y && at.y + src.height <= flick.y + flick.height
        visible: srcInView
        z: 20
        width: Math.min(maxW, srcFm.advanceWidth(tipLabel.text) + 2 * Theme.space3 + 2)
        height: tipLabel.implicitHeight + 2 * Theme.space2
        x: Math.max(Theme.space2, Math.min(at.x - Theme.space2, root.width - width - Theme.space2))
        // ふつうは出典の下。下端の帯にかかるなら、その行の上（入力中の値の欄を覆わない）
        y: !src ? 0 : at.y + src.height + Theme.space1 + height > bar.y ? at.y - src.y - height - Theme.space1 : at.y + src.height + Theme.space1
        radius: Theme.radiusS
        color: Theme.dark ? Theme.surfaceRaised : Theme.surface
        border.width: Theme.lineWidth
        border.color: Theme.line
        Shadow { anchors.fill: parent; radius: parent.radius; depth: 8; offsetY: 3; z: -1 }
        UiText {
            id: tipLabel
            objectName: "material.sourceTip.text"
            x: Theme.space3; y: Theme.space2
            width: parent.width - 2 * Theme.space3
            wrapMode: Text.Wrap
            role: "caption"
            text: tip.src ? tip.src.fullText : ""
        }
    }

    // 周期表を開いたら、「決定」まで見えるように回す（下端の帯の上に隠れないように）
    onPickingChanged: if (picking) Qt.callLater(function () {
        var y = pickerActions.mapToItem(flick.contentItem, 0, 0).y + pickerActions.height + Theme.space4;
        if (y > flick.contentY + flick.height) flick.contentY = Math.min(y - flick.height, Math.max(0, flick.contentHeight - flick.height));
    })
}
