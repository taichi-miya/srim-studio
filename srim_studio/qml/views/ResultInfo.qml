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
        title: "基本"
        PropRow {
            id: r1
            label: "総空孔数"
            Quantity { y: r1.textY; value: root.sm.total_vac_per_ion !== undefined ? root.thousands(root.sm.total_vac_per_ion) : "—"; unit: "/ion"; strong: true }
        }
        PropRow {
            id: r2
            label: "損傷ピーク"
            Quantity { y: r2.textY; value: root.fmt(root.sm.peak_damage_um, 2); unit: "µm"; strong: true }
        }
        PropRow {
            id: r3
            label: "射影飛程"
            Quantity { y: r3.textY; value: root.fmt(root.sm.mean_range_um, 2); unit: "µm"; strong: true }
        }
        PropRow {
            id: r4
            label: "フォルダ"
            UiText { y: r4.textY; width: parent.width - 64; text: root.folderName(); elide: Text.ElideMiddle }
            AppButton {
                objectName: "result.openFolder"
                x: parent.width - width; y: r4.fieldY
                compact: true; kind: "quiet"; icon: "folder"; text: "開く"
                onClicked: backend.runCommand("result.openFolder")
            }
        }
    }

    Section {
        objectName: "result.methodsSection"
        title: "論文用の 1 文"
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
                compact: true; icon: "copy"; text: "1 文をコピー"
                onClicked: backend.runCommand("result.copyMethods")
            }
            AppButton {
                objectName: "result.exportReferences"
                compact: true; text: "引用文献を書き出す"
                onClicked: backend.runCommand("result.exportReferences")
            }
        }
    }

    // 参考文献：SRIM の論文と、使った値の出典（結果フォルダの references.txt）。開いたことをチュートリアルに知らせる
    Section {
        id: refSection
        objectName: "result.referencesSection"
        title: "引用文献"
        note: refList.count > 0 ? refList.count + " 件" : ""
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
            text: "引用文献はまだありません。上の「引用文献を書き出す」で作れます。"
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
        title: "使った E_d"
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
        title: "詳細"
        note: "シード・SRIM の版"
        expanded: false
        PropRow {
            id: d1
            label: "シード"
            minHeight: 36
            UiText { objectName: "result.seeds"; y: d1.textY; width: parent.width; wrapMode: Text.Wrap; text: root.ok ? root.info.details.seedText : "—" }
        }
        PropRow {
            id: d2
            label: "SRIM の版"
            UiText { objectName: "result.srimVersion"; y: d2.textY; text: root.ok ? root.info.details.srim : "—" }
        }
        PropRow {
            id: d3
            label: "SRIM Studio の版"
            UiText { objectName: "result.studioVersion"; y: d3.textY; text: root.ok ? root.info.details.studio : "—" }
        }
    }
}
