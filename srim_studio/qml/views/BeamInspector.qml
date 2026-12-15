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
                    return c.shields[i].stops === true ? "止まる" : c.shields[i].stops === false ? "止まらない恐れ" : "ビームを止める";
            return "ビームを止める";
        }
        if (c && c.state === "done") for (i = 0; i < c.foils.length; i++) if (c.foils[i].label === e.name && c.foils[i].energy_out_keV !== null)
            return "抜けて約 " + (c.foils[i].energy_out_keV / 1000).toPrecision(3) + " MeV";
        return "未確認";
    }
    function fmt(x) { return String(Number(Number(x).toPrecision(8))) }
    Component.onCompleted: { reload(); reloadDeg() }
    Connections { target: backend; function onInspectorChanged() { root.reload() } }

    MixedText {
        x: Theme.space4; y: Theme.space4
        text: root.single ? root.info.energyText + " " + root.info.ion : (root.ok ? root.info.ids.length + " 件のビーム" : "")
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
                title: "基本"
                PropRow {
                    label: "イオン"
                    MixedText { y: parent.parent.textY; text: root.single ? root.info.ion : ""; formulas: false }
                }
                PropRow {
                    label: "質量"
                    MixedText {
                        y: parent.parent.textY
                        text: !root.single ? "" : root.fmt(root.info.mass != null ? root.info.mass : (root.info.massDefault != null ? root.info.massDefault : 0)) + " amu"
                    }
                }
                PropRow {
                    label: "出典"
                    MixedText {
                        objectName: "inspector.massSource"
                        y: parent.parent.textY
                        width: parent.width
                        text: !root.single ? "" : root.info.mass == null ? "既定（SRIM の原子データ）"
                              : (root.info.massSource !== "" ? root.info.massSource : "出典なし")
                        muted: root.single && root.info.mass != null && root.info.massSource === ""
                        maxWidth: width
                    }
                }
            }
            Section {
                objectName: "inspector.degrader"
                visible: root.single && root.degId !== ""
                title: "ディグレーダー"
                note: root.deg.name || ""
                MixedText {
                    width: root.cw
                    text: root.deg.dutyText ? "ビームが当たる時間 " + root.deg.dutyText : "未完成（エラーを直してください）"
                    role: "caption"
                    color: root.deg.dutyText ? Theme.textMuted : Theme.danger
                }
                Repeater {
                    model: root.deg.entries || []
                    Item {
                        required property var modelData
                        width: root.cw; height: 26
                        visible: modelData.kind !== "open"
                        MixedText { anchors.verticalCenter: parent.verticalCenter; text: modelData.name; maxWidth: 150 }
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
                    text: "編集と SR Module での確認は、中央の「ディグレーダー」の節で。"
                }
            }
            Section {
                id: massSection
                objectName: "massSection"
                visible: root.single
                title: "質量の文献"
                note: "候補 " + root.rows.length + " 件" + (backend.focusField === "mass" ? "（質量の欄）" : "")
                UiText {
                    visible: root.rows.length === 0
                    width: root.cw; wrapMode: Text.Wrap; role: "caption"; muted: true
                    text: "このイオンの質量は登録されていません。手で入力してください（出典なし）"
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
