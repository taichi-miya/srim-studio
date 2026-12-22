import QtQuick
import QtQuick.Templates as T
import Theme
import components

// ビームのインスペクター。基本（イオン・質量・出典）と、質量の文献の候補。
Item {
    id: root
    readonly property int cw: width - 2 * Theme.space4      // 節の中身の幅（右の欄の幅はつまみで変わる）
    objectName: "beamInspector"
    readonly property var info: backend.inspector
    readonly property bool ok: info !== null && info !== undefined && info.kind === "beam"
    readonly property bool single: ok && info.ids.length === 1
    readonly property string bid: single ? info.ids[0] : ""
    property var rows: []
    function reload() { rows = single ? backend.massCandidates(bid) : [] }
    readonly property string degId: single && typeof info.degraderId === "string" ? info.degraderId : ""
    property var deg: ({})
    function reloadDeg() { deg = degId !== "" ? backend.degraders.detail(degId) : ({}) }
    onDegIdChanged: reloadDeg()
    Connections { target: backend.degraders; function onChanged() { Qt.callLater(root.reloadDeg) } }
    function checkLine(e) {
        var c = backend.degraders.checks[root.bid], i;
        if (e.kind === "shield") {      // 遮蔽はビームを止める物。厚さがあって比べたときだけ結果を出す
            if (c && c.state === "done") for (i = 0; i < c.shields.length; i++)
                if (c.shields[i].label === e.name && c.shields[i].range_um !== null && c.shields[i].range_um !== undefined)
                    return c.shields[i].stops === true ? i18n.t1("beam.insp.stops") : c.shields[i].stops === false ? i18n.t1("beam.insp.may_not_stop") : i18n.t1("beam.insp.stops_beam");
            return i18n.t1("beam.insp.stops_beam");
        }
        if (c && c.state === "done") for (i = 0; i < c.foils.length; i++) if (c.foils[i].label === e.name && c.foils[i].energy_out_keV !== null)
            return i18n.t("beam.insp.exits", {energy: (c.foils[i].energy_out_keV / 1000).toPrecision(3)});
        return i18n.t1("beam.insp.unchecked");
    }
    function fmt(x) { return String(Number(Number(x).toPrecision(8))) }
    Component.onCompleted: { reload(); reloadDeg() }
    Connections { target: backend; function onInspectorChanged() { root.reload() } }

    MixedText {
        x: Theme.space4; y: Theme.space4
        text: root.single ? root.info.energyText + " " + root.info.ion : (root.ok ? i18n.tn("beam.count", root.info.ids.length, {}) : "")
        role: "title"
        formulas: false
    }
    Connections {
        target: backend
        function onFocusPathChanged() { if (backend.focusField === "mass") flick.contentY = Math.max(0, Math.min(massSection.y, flick.contentHeight - flick.height)) }
    }
    Flickable {
        id: flick
        anchors.fill: parent
        anchors.topMargin: 56
        contentWidth: width
        contentHeight: col.height
        clip: true
        T.ScrollBar.vertical: AppScrollBar {}
        boundsBehavior: Flickable.StopAtBounds
        Column {
            id: col
            width: parent.width
            Section {
                visible: root.single
                title: i18n.t1("beam.insp.basics")
                PropRow {
                    label: i18n.t1("beam.field.ion")
                    MixedText { y: parent.parent.textY; text: root.single ? root.info.ion : ""; formulas: false }
                }
                PropRow {
                    label: i18n.t1("beam.field.mass")
                    MixedText {
                        y: parent.parent.textY
                        text: !root.single ? "" : root.fmt(root.info.mass != null ? root.info.mass : (root.info.massDefault != null ? root.info.massDefault : 0)) + " amu"
                    }
                }
                PropRow {
                    label: i18n.t1("beam.insp.source")
                    MixedText {
                        objectName: "inspector.massSource"
                        y: parent.parent.textY
                        width: parent.width
                        text: !root.single ? "" : root.info.mass == null ? i18n.t1("beam.insp.mass_default")
                              : (root.info.massSource !== "" ? root.info.massSource : i18n.t1("beam.no_source"))
                        muted: root.single && root.info.mass != null && root.info.massSource === ""
                        maxWidth: width
                    }
                }
            }
            Section {
                objectName: "inspector.degrader"
                visible: root.single && root.degId !== ""
                title: i18n.t1("beam.degrader")
                note: root.deg.name || ""
                MixedText {
                    width: root.cw
                    text: root.deg.dutyText ? i18n.t("beam.insp.duty", {duty: root.deg.dutyText}) : i18n.t1("beam.insp.deg_incomplete")
                    role: "caption"
                    color: root.deg.dutyText ? Theme.textMuted : Theme.danger
                }
                Repeater {
                    model: root.deg.entries || []
                    Item {
                        required property var modelData
                        width: root.cw; height: 26
                        visible: modelData.kind !== "open"
                        MixedText { objectName: "inspector.degrader.entryName"; anchors.verticalCenter: parent.verticalCenter; text: modelData.name; maxWidth: 150 }
                        MixedText {
                            anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                            text: root.checkLine(modelData)
                            role: "caption"; muted: true
                            maxWidth: 180
                        }
                    }
                }
                UiText {
                    width: root.cw; wrapMode: Text.Wrap; role: "caption"; muted: true
                    text: i18n.t1("beam.insp.deg_edit_note")
                }
            }
            Section {
                id: massSection
                objectName: "massSection"
                visible: root.single
                title: i18n.t1("beam.insp.mass_lit")
                note: i18n.tn(backend.focusField === "mass" ? "beam.insp.cand_field" : "beam.insp.cand", root.rows.length, {})
                UiText {
                    visible: root.rows.length === 0
                    width: root.cw; wrapMode: Text.Wrap; role: "caption"; muted: true
                    text: i18n.t1("beam.insp.no_mass")
                }
                Repeater {
                    model: root.rows
                    CandidateRow {
                        required property var modelData
                        row: modelData
                        prefix: "mass"
                        width: root.cw
                        onApplyRequested: (id) => backend.applyMassRecord(root.bid, id)
                    }
                }
            }
        }
    }
}
