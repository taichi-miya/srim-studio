import QtQuick
import Theme
import components

// 結果そのものの情報の節（基本・論文用の 1 文・使った E_d）。比較のインスペクターと、分析のインスペクターの末尾が使う。
Column {
    id: root
    property bool showBasic: true
    readonly property var info: backend.inspector
    readonly property bool ok: info !== null && info !== undefined && info.kind === "result"
    readonly property var sm: ok ? info.summary : ({})
    width: parent ? parent.width : 368

    function fmt(v, d) { return v === undefined || v === null ? "—" : Number(v).toFixed(d) }
    function thousands(n) { return String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ",") }
    function folderName() { return ok ? info.folder.split(/[\\/]/).pop() : "" }

    Section {
        visible: root.showBasic
        objectName: "result.basicSection"
        title: i18n.t1("analysis.info.basic")
        PropRow {
            id: r1
            label: i18n.t1("analysis.info.total_vac")
            Quantity { y: r1.textY; value: root.sm.total_vac_per_ion !== undefined ? root.thousands(root.sm.total_vac_per_ion) : "—"; unit: "/ion"; strong: true }
        }
        PropRow {
            id: r2
            label: i18n.t1("analysis.info.damage_peak")
            Quantity { y: r2.textY; value: root.fmt(root.sm.peak_damage_um, 2); unit: "µm"; strong: true }
        }
        PropRow {
            id: r3
            label: i18n.t1("analysis.info.range")
            Quantity { y: r3.textY; value: root.fmt(root.sm.mean_range_um, 2); unit: "µm"; strong: true }
        }
        PropRow {
            id: r4
            label: i18n.t1("analysis.info.folder")
            UiText { y: r4.textY; width: parent.width - (parseInt(i18n.t1("analysis.layout.folder_gap")) || 64); text: root.folderName(); elide: Text.ElideMiddle }
            AppButton {
                objectName: "result.openFolder"
                x: parent.width - width; y: r4.fieldY
                compact: true; kind: "quiet"; icon: "folder"; text: i18n.t1("analysis.info.open")
                onClicked: backend.runCommand("result.openFolder")
            }
        }
    }

    Section {
        objectName: "result.methodsSection"
        title: i18n.t1("analysis.info.methods")
        expanded: root.showBasic
        Rectangle {
            width: parent.width - 2 * Theme.space4
            height: methods.implicitHeight + 2 * Theme.space3
            radius: Theme.radiusS
            color: Theme.surfaceRaised
            UiText {
                id: methods
                objectName: "result.methods"
                x: Theme.space3; y: Theme.space3
                width: parent.width - 2 * Theme.space3
                wrapMode: Text.Wrap
                text: root.ok ? root.info.methods : ""
            }
        }
        Item { width: 1; height: Theme.space2 }
        Row {
            spacing: Theme.space2
            AppButton {
                objectName: "result.copyMethods"
                compact: true; icon: "copy"; text: i18n.t1("analysis.info.copy_methods")
                onClicked: backend.runCommand("result.copyMethods")
            }
            AppButton {
                objectName: "result.exportReferences"
                compact: true; text: i18n.t1("analysis.info.export_refs")
                onClicked: backend.runCommand("result.exportReferences")
            }
        }
    }

    // 参考文献：SRIM の論文と、使った値の出典（結果フォルダの references.txt）。開いたことをチュートリアルに知らせる
    Section {
        id: refSection
        objectName: "result.referencesSection"
        title: i18n.t1("analysis.info.refs")
        note: refList.count > 0 ? i18n.tn("analysis.info.refs_count", refList.count, {}) : ""
        expanded: false
        readonly property string rid: root.ok ? String(root.info.id || "") : ""
        property var refs: []
        function reload() { refs = rid !== "" ? backend.referencesOf(rid) : [] }
        function viewed() { if (backend.tour && rid !== "") backend.tour.report("references_viewed", rid) }
        onRidChanged: { reload(); if (expanded) viewed() }   // 開いたまま別の結果に移っても、その結果の引用文献を見ている
        Component.onCompleted: reload()
        onToggled: (open) => { if (open) { reload(); viewed() } }
        UiText {
            visible: refSection.refs.length === 0
            width: parent.width - 2 * Theme.space4; wrapMode: Text.Wrap
            text: i18n.t1("analysis.info.refs_none")
            role: "caption"; muted: true
        }
        Repeater {
            id: refList
            model: refSection.refs
            UiText {
                required property string modelData
                width: parent.width - 2 * Theme.space4; wrapMode: Text.Wrap
                text: modelData
                role: "caption"
            }
        }
    }

    Section {
        objectName: "result.edSection"
        title: i18n.t1("analysis.info.ed")
        expanded: root.showBasic
        Repeater {
            model: root.ok ? root.info.ed : []
            Item {
                required property var modelData
                width: parent.width - 2 * Theme.space4
                height: 32
                MixedText { x: 0; anchors.verticalCenter: parent.verticalCenter; text: modelData.symbol; medium: true; formulas: false }
                Quantity { x: 52; anchors.verticalCenter: parent.verticalCenter; value: String(modelData.e_d); unit: "eV" }
                MixedText { x: 112; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 112; text: modelData.source; muted: true; role: "caption"; formulas: false; maxWidth: width }
            }
        }
    }
    Section {
        objectName: "result.detailSection"
        title: i18n.t1("analysis.info.detail")
        note: i18n.t1("analysis.info.detail_note")
        expanded: false
        PropRow {
            id: d1
            label: i18n.t1("analysis.info.seed")
            minHeight: 36
            UiText { objectName: "result.seeds"; y: d1.textY; width: parent.width; wrapMode: Text.Wrap; text: root.ok ? root.info.details.seedText : "—" }
        }
        PropRow {
            id: d2
            label: i18n.t1("analysis.info.srim_version")
            UiText { objectName: "result.srimVersion"; y: d2.textY; text: root.ok ? root.info.details.srim : "—" }
        }
        PropRow {
            id: d3
            label: i18n.t1("analysis.info.studio_version")
            UiText { objectName: "result.studioVersion"; y: d3.textY; text: root.ok ? root.info.details.studio : "—" }
        }
    }
}
