import QtQuick
import QtQuick.Templates as T
import QtQuick.Window
import Theme
import components

// 材料のインスペクター。上にパンくず（材料 ／ 層 ／ 元素）。材料・層では「基本」と密度の文献、元素では「基本」「E_d の文献」「詳細」。
Item {
    id: root
    readonly property int cw: width - 2 * Theme.space4      // 節の中身の幅（右の欄の幅はつまみで変わる）
    objectName: "materialInspector"
    readonly property var info: backend.inspector
    readonly property bool single: info !== null && info !== undefined && info.layers !== undefined
    readonly property bool multi: info !== null && info !== undefined && info.ids !== undefined && info.layers === undefined && info.ids.length > 1
    readonly property var fp: backend.focusPath
    readonly property int depth: fp.length
    readonly property string mid: single ? info.id : ""
    readonly property int layerIdx: single ? Math.max(0, Math.min(depth >= 3 ? fp[2] : 0, info.layers.length - 1)) : 0
    readonly property var ly: single ? info.layers[layerIdx] : null
    readonly property string symbol: depth >= 4 ? String(fp[3]) : ""
    readonly property var atom: ly ? ly.atoms.find(function (a) { return a.symbol === symbol }) || null : null
    readonly property bool atomMode: single && atom !== null
    readonly property bool layerMode: single && !atomMode && (depth >= 3 || info.layers.length === 1)
    readonly property bool nameIsFormula: single && info.layers.length > 0 && info.layers[0].formula === info.name
    readonly property string field: backend.focusField          // 中央で押した欄。候補の節をこれに合わせる
    readonly property bool bindingMode: atomMode && (field === "lattice" || field === "surface")
    property var edRows: []
    property string edCaution: ""       // 文献の値に幅がある元素（W・Fe など）の出典つきの注意
    property var densRows: []
    property var latRows: []
    property var surfRows: []
    property var usageRows: []          // 同じ組成で SRIM を使った論文の値の組（R37）
    property string edFilter: ""
    property string edSort: "citations"
    property bool refreshing: false
    property string edHint: ""
    property string stoichHint: ""
    property string densityHint: ""
    property string latticeHint: ""
    property string surfaceHint: ""
    readonly property var filters: ["", "experiment", "calculation", "evaluated"]
    readonly property var sorts: ["citations", "year", "value"]
    readonly property var filterNames: [i18n.t1("material.insp.filter.all"), i18n.t1("material.insp.filter.experiment"), i18n.t1("material.insp.filter.calculation"), i18n.t1("material.insp.filter.evaluated")]

    function fmt(x) { return String(Number(Number(x).toPrecision(8))) }
    function reload() {
        if (!single || ly === null) { edRows = []; edCaution = ""; densRows = []; latRows = []; surfRows = []; usageRows = []; return }
        usageRows = backend.srimUsageSets(mid, layerIdx);
        edCaution = atomMode ? backend.edSpreadNote(symbol) : "";
        if (atomMode) {
            edRows = backend.edCandidates(mid, layerIdx, symbol, edFilter, edSort);
            latRows = backend.paramCandidates(mid, layerIdx, "e_lattice", symbol);
            surfRows = backend.paramCandidates(mid, layerIdx, "e_surface", symbol);
        } else if (layerMode) {
            densRows = backend.paramCandidates(mid, layerIdx, "density", "");
        }
    }
    function up() {
        if (!single || info.breadcrumb.length < 2) return;
        backend.setFocusPath(info.breadcrumb[info.breadcrumb.length - 2].path);
    }
    function clearHints() { edHint = ""; stoichHint = ""; densityHint = ""; latticeHint = ""; surfaceHint = "" }
    onEdFilterChanged: reload()
    onEdSortChanged: reload()
    onFpChanged: { clearHints(); reload() }
    onFieldChanged: Qt.callLater(scrollToField)
    // 押した欄の候補の節が見えるところまで送る（節の順番は変えない）
    function scrollToField() {
        var target = field === "density" ? densSection : (field === "e_d" ? edSection : (bindingMode ? bindingSection : null));
        if (target === null || !target.visible) { flick.contentY = 0; return }
        if (!target.expanded) target._toggle();          // 閉じていた候補の節も開く
        flick.contentY = Math.max(0, Math.min(target.y, flick.contentHeight - flick.height));
    }
    onMidChanged: { clearHints(); reload() }
    Component.onCompleted: reload()
    Connections {
        target: backend
        function onInspectorChanged() { root.reload() }
        function onCitationsRefreshed(n) { root.refreshing = false; root.reload() }
    }
    Shortcut { sequence: "Escape"; enabled: root.single && root.depth > 2 && backend.layerPick.mid === undefined && !(root.Window.activeFocusItem && root.Window.activeFocusItem.cursorPosition !== undefined); onActivated: root.up() }

    // ---- 上の見出し ----
    Item {
        id: head
        width: parent.width
        height: 76
        MixedText {
            x: Theme.space4; y: Theme.space4
            text: root.atomMode ? root.symbol : (root.layerMode && root.info.layers.length > 1 ? i18n.t("material.insp.layer_head", {layer: root.layerIdx + 1, formula: root.ly.formula || i18n.t1("material.insp.empty")}) : root.single ? root.info.name : (root.multi ? i18n.tn("material.insp.n_materials", root.info.ids.length, {}) : ""))
            role: "title"
            formulas: root.atomMode || root.nameIsFormula || (root.layerMode && root.info.layers.length > 1)
            maxWidth: head.width - 2 * Theme.space4
        }
        Row {
            x: Theme.space4; y: 44
            visible: root.single
            spacing: 6
            Repeater {
                model: root.single ? root.info.breadcrumb : []
                Row {
                    id: crumb
                    required property var modelData
                    required property int index
                    spacing: 6
                    MixedText {
                        objectName: "crumb." + crumb.index
                        text: crumb.modelData.label
                        role: "caption"
                        formulas: crumb.modelData.field === undefined && (crumb.index > 0 || root.nameIsFormula)
                        underscores: crumb.modelData.field !== undefined
                        muted: crumb.index === root.info.breadcrumb.length - 1
                        color: crumb.index === root.info.breadcrumb.length - 1 ? Theme.textMuted : Theme.accent
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: backend.setFocusPath(crumb.modelData.path) }
                    }
                    MixedText { visible: crumb.index < root.info.breadcrumb.length - 1; text: "／"; role: "caption"; muted: true }
                }
            }
        }
    }

    Flickable {
        id: flick
        objectName: "inspector.flick"
        anchors.top: head.bottom
        anchors.bottom: parent.bottom
        width: parent.width
        contentWidth: width
        contentHeight: col.height
        clip: true
        T.ScrollBar.vertical: AppScrollBar {}
        boundsBehavior: Flickable.StopAtBounds

        Column {
            id: col
            width: parent.width

            // 複数選択：名前だけまとめて直せる
            Section {
                visible: root.multi
                title: i18n.t1("material.insp.basics")
                TextField {
                    objectName: "inspector.name"
                    width: parent.width - parent.leftPadding - parent.rightPadding
                    value: root.multi && !root.info.name.mixed ? root.info.name.value : ""
                    placeholder: root.multi && root.info.name.mixed ? i18n.t1("material.insp.mixed") : ""
                    onEdited: (t) => { if (t.trim() !== "") backend.edit("material", root.info.ids, "name", t.trim()) }
                }
            }

            // 材料・層
            Section {
                visible: root.single && !root.atomMode
                title: i18n.t1("material.insp.basics")
                PropRow {
                    label: i18n.t1("material.insp.name")
                    TextField {
                        objectName: "inspector.name"
                        y: parent.parent.fieldY
                        width: parent.width
                        value: root.single ? root.info.name : ""
                        onEdited: (t) => { if (t.trim() !== "") backend.edit("material", [root.mid], "name", t.trim()) }
                    }
                }
                PropRow {
                    label: i18n.t1("material.insp.note")
                    TextField {
                        objectName: "inspector.note"
                        y: parent.parent.fieldY
                        width: parent.width
                        value: root.single ? root.info.note : ""
                        placeholder: i18n.t1("material.insp.none")
                        onEdited: (t) => backend.edit("material", [root.mid], "note", t)
                    }
                }
                PropRow {
                    visible: root.layerMode
                    label: i18n.t1("material.insp.formula")
                    TextField {
                        objectName: "inspector.formula"
                        y: parent.parent.fieldY
                        width: parent.width
                        value: root.ly ? root.ly.formula : ""
                        placeholder: i18n.t1("material.example_formula")
                        onEdited: (t) => backend.setLayerFormula(root.mid, root.layerIdx, t)
                    }
                }
                PropRow {
                    visible: root.layerMode
                    label: i18n.t1("material.insp.thickness")
                    NumberField {
                        objectName: "inspector.width"
                        y: parent.parent.fieldY
                        width: 128
                        value: root.ly ? root.fmt(root.ly.widthUm) : ""
                        unit: "µm"
                        step: 0.1
                        onEdited: (t) => root.densityHint = backend.edit("material", [root.mid], "layer" + root.layerIdx + ".width_um", t)
                    }
                }
                PropRow {
                    visible: root.layerMode
                    label: i18n.t1("material.insp.density")
                    minHeight: root.densityHint !== "" ? 56 : 36
                    NumberField {
                        objectName: "inspector.density"
                        y: parent.parent.fieldY
                        width: 128
                        value: root.ly ? root.fmt(root.ly.density) : ""
                        unit: "g/cm³"
                        step: 0.01
                        hint: root.densityHint; hintDanger: true
                        onEdited: (t) => root.densityHint = backend.edit("material", [root.mid], "layer" + root.layerIdx + ".density", t)
                    }
                }
                PropRow {
                    visible: root.layerMode
                    label: i18n.t1("material.insp.density_source")
                    MixedText {
                        objectName: "inspector.densitySource"
                        y: parent.parent.textY
                        width: parent.width
                        text: root.ly && root.ly.densitySource !== "" ? root.ly.densitySource : i18n.t1("material.no_source")
                        muted: !(root.ly && root.ly.densitySource !== "")
                        maxWidth: width
                    }
                }
            }
            Section {
                visible: root.single && !root.atomMode && !root.layerMode
                title: i18n.t1("material.insp.layers")
                note: root.single ? i18n.tn("material.insp.n_layers", root.info.layers.length, {}) : ""
                Repeater {
                    model: root.single && !root.atomMode ? root.info.layers : []
                    Item {
                        id: lrow
                        required property var modelData
                        required property int index
                        width: root.cw; height: 36
                        MixedText { anchors.verticalCenter: parent.verticalCenter; text: i18n.t("material.insp.layer_row", {layer: lrow.index + 1, name: lrow.modelData.formula !== "" ? lrow.modelData.formula : lrow.modelData.name}); color: Theme.accent }
                        Quantity { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; value: root.fmt(lrow.modelData.widthUm); unit: "µm"; muted: true }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: backend.setFocusPath(["material", root.mid, lrow.index]) }
                    }
                }
            }
            Section {
                id: densSection
                objectName: "densitySection"
                visible: root.layerMode
                title: i18n.t1("material.insp.density_lit")
                note: i18n.tn("material.insp.n_candidates", root.densRows.length, {})
                // 同じ組成で SRIM を使った論文（R37）：全元素の E_d と密度を一度に入れる組。いちばん上に出す
                Column {
                    objectName: "usageGroup.density"
                    visible: root.usageRows.length > 0
                    width: root.cw
                    spacing: 2
                    UiText { text: i18n.t1("material.insp.usage_title"); role: "caption"; medium: true }
                    UiText { width: parent.width; wrapMode: Text.Wrap; role: "caption"; muted: true; text: i18n.t1("material.insp.usage_note") }
                    Repeater {
                        model: root.usageRows
                        CandidateRow {
                            required property var modelData
                            row: modelData
                            prefix: "usage"
                            width: root.cw
                            infoKind: "density"
                            onApplyRequested: (id) => backend.applySrimUsageSet(root.mid, root.layerIdx, id)
                        }
                    }
                    Item { width: 1; height: Theme.space2 }
                }
                UiText {
                    visible: root.densRows.length === 0
                    width: root.cw; wrapMode: Text.Wrap; role: "caption"; muted: true
                    text: i18n.t1("material.insp.no_density_lit")
                }
                Repeater {
                    model: root.densRows
                    CandidateRow {
                        required property var modelData
                        row: modelData
                        prefix: "param"
                        width: root.cw
                        infoKind: "density"
                        onApplyRequested: (id) => backend.applyParamRecord(root.mid, root.layerIdx, "density", "", id)
                    }
                }
            }

            // 元素
            Section {
                visible: root.atomMode
                title: i18n.t1("material.insp.basics")
                PropRow {
                    label: "E_d"
                    minHeight: root.edHint !== "" ? 56 : 36
                    NumberField {
                        objectName: "inspector.ed"
                        y: parent.parent.fieldY
                        width: 128
                        value: root.atom ? root.fmt(root.atom.e_d) : ""
                        unit: "eV"
                        step: 1
                        hint: root.edHint; hintDanger: true
                        onEdited: (t) => root.edHint = backend.setAtom(root.mid, root.layerIdx, root.symbol, "e_d", t)
                    }
                }
                PropRow {
                    label: i18n.t1("material.insp.source")
                    UiText {
                        objectName: "inspector.edSource"
                        y: parent.parent.textY
                        width: parent.width
                        text: root.atom && root.atom.source !== "" ? root.atom.source : i18n.t1("material.no_source")
                        wrapMode: Text.Wrap
                    }
                }
                PropRow {
                    label: i18n.t1("material.insp.tier")
                    minHeight: 56
                    Column {
                        y: parent.parent.textY - 3
                        spacing: 4
                        Tag { text: root.atom ? root.atom.tierLabel : "" }
                    }
                }
                PropRow {
                    label: i18n.t1("material.insp.ratio")
                    minHeight: root.stoichHint !== "" ? 56 : 36
                    NumberField {
                        objectName: "inspector.stoich"
                        y: parent.parent.fieldY
                        width: 128
                        value: root.atom ? root.fmt(root.atom.stoich) : ""
                        step: 1
                        hint: root.stoichHint; hintDanger: true
                        onEdited: (t) => root.stoichHint = backend.setAtom(root.mid, root.layerIdx, root.symbol, "stoich", t)
                    }
                }
            }
            Section {
                id: edSection
                objectName: "edSection"
                visible: root.atomMode && !root.bindingMode
                title: i18n.t1("material.insp.ed_lit")
                note: i18n.tn("material.insp.ed_note", root.edRows.length, {filter: root.filterNames[root.filters.indexOf(root.edFilter)]})
                trailing: Component {
                    Row {
                        spacing: Theme.space2
                        AppButton {
                            objectName: "citationsRefresh"
                            compact: true; kind: "quiet"
                            text: root.refreshing ? i18n.t1("material.insp.refreshing") : i18n.t1("material.insp.refresh")
                            enabled: !root.refreshing
                            onClicked: { root.refreshing = true; backend.refreshCitations() }
                        }
                    }
                }
                // 同じ組成で SRIM を使った論文（R37）：全元素の E_d と密度を一度に入れる組。いちばん上に出す
                Column {
                    objectName: "usageGroup.ed"
                    visible: root.usageRows.length > 0
                    width: root.cw
                    spacing: 2
                    UiText { text: i18n.t1("material.insp.usage_title"); role: "caption"; medium: true }
                    UiText { width: parent.width; wrapMode: Text.Wrap; role: "caption"; muted: true; text: i18n.t1("material.insp.usage_note") }
                    Repeater {
                        model: root.usageRows
                        CandidateRow {
                            required property var modelData
                            row: modelData
                            prefix: "usage"
                            width: root.cw
                            onApplyRequested: (id) => backend.applySrimUsageSet(root.mid, root.layerIdx, id)
                        }
                    }
                    Item { width: 1; height: Theme.space2 }
                }
                UiText {
                    objectName: "ed.caution"
                    visible: root.edCaution !== ""
                    width: root.cw; wrapMode: Text.Wrap; role: "caption"
                    text: i18n.t("material.insp.caution", {text: root.edCaution})
                }
                UiText {
                    objectName: "ed.reason"
                    visible: root.atom !== null && root.atom.reason !== ""
                    width: root.cw; wrapMode: Text.Wrap; role: "caption"; muted: true
                    text: root.atom ? root.atom.reason : ""
                }
                Item { width: 1; height: Theme.space2 }
                Segmented {
                    objectName: "ed.filter"
                    width: root.cw
                    small: true
                    model: root.filterNames
                    currentIndex: Math.max(0, root.filters.indexOf(root.edFilter))
                    onActivated: (i) => root.edFilter = root.filters[i]
                }
                Item { width: 1; height: Theme.space2 }
                Row {
                    spacing: Theme.space2
                    UiText { anchors.verticalCenter: parent.verticalCenter; text: i18n.t1("material.insp.sort"); role: "caption"; muted: true }
                    Segmented {
                        objectName: "ed.sort"
                        width: 200
                        small: true
                        model: [i18n.t1("material.insp.sort.citations"), i18n.t1("material.insp.sort.year"), i18n.t1("material.insp.sort.value")]
                        currentIndex: Math.max(0, root.sorts.indexOf(root.edSort))
                        onActivated: (i) => root.edSort = root.sorts[i]
                    }
                }
                Repeater {
                    model: root.edRows
                    CandidateRow {
                        required property var modelData
                        row: modelData
                        prefix: "ed"
                        width: root.cw
                        onApplyRequested: (id) => backend.applyEdRecord(root.mid, root.layerIdx, root.symbol, id)
                    }
                }
            }
            // 中央で lattice・surface を押したとき：その値と文献の候補だけを開いて出す
            Section {
                id: bindingSection
                objectName: "bindingSection"
                visible: root.bindingMode
                title: i18n.t("material.insp.binding_lit", {field: root.field})
                note: i18n.tn("material.insp.n_candidates", root.field === "lattice" ? root.latRows.length : root.surfRows.length, {})
                Column {
                    id: bcol
                    readonly property string key: root.field === "surface" ? "surface" : "lattice"
                    readonly property string param: "e_" + key
                    readonly property var rows: key === "lattice" ? root.latRows : root.surfRows
                    readonly property string src: root.atom ? (key === "lattice" ? root.atom.latticeSource : root.atom.surfaceSource) : ""
                    readonly property var dflt: root.atom ? (key === "lattice" ? root.atom.latticeDefault : root.atom.surfaceDefault) : ({})
                    readonly property bool isDefault: dflt !== undefined && dflt !== null && dflt.rows !== undefined
                    width: root.cw
                    PropRow {
                        label: bcol.key
                        NumberField {
                            objectName: "inspector.binding"
                            y: parent.parent.fieldY
                            width: 128
                            value: root.atom ? root.fmt(bcol.key === "lattice" ? root.atom.lattice : root.atom.surface) : ""
                            unit: "eV"
                            step: 0.1
                            onEdited: (t) => backend.setAtom(root.mid, root.layerIdx, root.symbol, bcol.key, t)
                        }
                    }
                    // SRIM の既定値なら「出典なし」ではなく札「SRIM の既定値」と ⓘ（本人決定 2026-12-12。誤りの扱いにしない）
                    SourceNote {
                        name: "inspector.bindingSource"
                        width: parent.width
                        source: bcol.src
                        defaultInfo: bcol.dflt
                    }
                    UiText {
                        visible: bcol.rows.length === 0
                        width: parent.width; wrapMode: Text.Wrap; role: "caption"; muted: true
                        text: bcol.isDefault ? i18n.t1("material.insp.no_lit_default")
                                             : i18n.t1("material.insp.no_lit_manual")
                    }
                    Repeater {
                        model: root.bindingMode ? bcol.rows : []
                        CandidateRow {
                            required property var modelData
                            row: modelData
                            prefix: "param"
                            width: root.cw
                            onApplyRequested: (id) => backend.applyParamRecord(root.mid, root.layerIdx, bcol.param, root.symbol, id)
                        }
                    }
                }
            }
            Section {
                objectName: "detailSection"
                visible: root.atomMode && !root.bindingMode
                title: i18n.t1("material.insp.detail")
                note: i18n.t1("material.insp.detail_note")
                expanded: false
                Repeater {
                    model: [{ "key": "lattice", "param": "e_lattice", "label": "lattice" }, { "key": "surface", "param": "e_surface", "label": "surface" }]
                    Column {
                        id: bind
                        required property var modelData
                        readonly property var rows: modelData.key === "lattice" ? root.latRows : root.surfRows
                        readonly property string src: root.atom ? (modelData.key === "lattice" ? root.atom.latticeSource : root.atom.surfaceSource) : ""
                        readonly property var dflt: root.atom ? (modelData.key === "lattice" ? root.atom.latticeDefault : root.atom.surfaceDefault) : ({})
                        readonly property bool isDefault: dflt !== undefined && dflt !== null && dflt.rows !== undefined
                        width: root.cw
                        PropRow {
                            label: bind.modelData.label
                            minHeight: 44
                            NumberField {
                                objectName: "inspector." + bind.modelData.key
                                y: parent.parent.fieldY
                                width: 128
                                value: root.atom ? root.fmt(bind.modelData.key === "lattice" ? root.atom.lattice : root.atom.surface) : ""
                                unit: "eV"
                                step: 0.1
                                hint: bind.modelData.key === "lattice" ? root.latticeHint : root.surfaceHint; hintDanger: true
                                onEdited: (t) => {
                                    var r = backend.setAtom(root.mid, root.layerIdx, root.symbol, bind.modelData.key, t);
                                    if (bind.modelData.key === "lattice") root.latticeHint = r; else root.surfaceHint = r;
                                }
                            }
                        }
                        SourceNote {
                            name: "inspector." + bind.modelData.key + "Source"
                            width: parent.width
                            source: bind.src
                            defaultInfo: bind.dflt
                        }
                        UiText {
                            visible: bind.rows.length === 0
                            width: parent.width; wrapMode: Text.Wrap; role: "caption"; muted: true
                            text: bind.isDefault ? i18n.t1("material.insp.no_lit_default")
                                                 : i18n.t1("material.insp.no_lit_manual")
                        }
                        Repeater {
                            model: root.bindingMode ? [] : bind.rows
                            CandidateRow {
                                required property var modelData
                                row: modelData
                                prefix: "param"
                                width: root.cw
                                onApplyRequested: (id) => backend.applyParamRecord(root.mid, root.layerIdx, bind.modelData.param, root.symbol, id)
                            }
                        }
                        Item { width: 1; height: Theme.space3 }
                    }
                }
            }
        }
    }
}
