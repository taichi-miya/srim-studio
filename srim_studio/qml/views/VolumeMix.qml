import QtQuick
import Theme
import components

// 層の組成をvol% で入れる欄（材料の画面の「元素と比」→「vol%」）。相（元素か化合物の化学式）ごとにvol% と純物質の密度。
// 密度は文献のおすすめ（相・出典つき）を入れ、無ければ本人に聞く。「vol% で組成にする」で原子比に直して保存する
// （backend.setLayerVolume。層の密度は気孔のない混合則）。行は画面の中だけに持つ（保存するのは原子比）。
Column {
    id: root
    objectName: "material.volume"
    property string mid: ""
    property int layerIdx: 0
    property var rows: []
    property string hint: ""
    signal applied()
    spacing: Theme.space2

    readonly property real total: rows.reduce(function (s, r) { var v = Number(r.vol); return s + (isNaN(v) ? 0 : v) }, 0)
    readonly property bool missing: rows.some(function (r) { return !(Number(r.density) > 0) })
    readonly property int colF: 120
    readonly property int colV: 92
    readonly property int colD: 116

    function fmt(x) { return x === null || x === undefined || x === "" ? "" : String(Number(Number(x).toPrecision(6))) }
    function row(f, v, d) {
        var r = { "formula": f, "vol": v, "density": d.value, "source": d.source || "", "phase": d.phase || "",
                  "found": d.found === true, "error": d.error || "" };
        return r;
    }
    function reseed() {
        hint = "";
        var s = mid !== "" ? backend.volumeSeed(mid, layerIdx) : [];
        rows = s.map(function (x) { return row(x.formula, x.vol, x) });
    }
    function update(i, patch) {
        var rs = rows.slice();
        rs[i] = Object.assign({}, rs[i], patch);
        rows = rs;
    }
    function setFormula(i, t) {
        var d = backend.phaseDensity(t);
        update(i, { "formula": t, "density": d.value, "source": d.source, "phase": d.phase, "found": d.found, "error": d.error });
    }
    function addRow() { rows = rows.concat([row("", "", { "value": null })]) }
    function removeRow(i) { var rs = rows.slice(); rs.splice(i, 1); rows = rs }
    function apply() {
        hint = backend.setLayerVolume(mid, layerIdx,
                                      rows.map(function (r) { return r.formula }),
                                      rows.map(function (r) { return String(r.vol) }),
                                      rows.map(function (r) { return r.density === null || r.density === undefined ? "" : String(r.density) }));
        if (hint === "") root.applied();
    }
    onMidChanged: if (visible) reseed()
    onLayerIdxChanged: if (visible) reseed()
    onVisibleChanged: if (visible) reseed()

    UiText {
        width: parent.width; wrapMode: Text.Wrap
        role: "caption"; muted: true
        text: "相（元素か化合物の化学式）ごとにvol% を入れます。密度は純物質の値で、文献のおすすめを入れます（無ければ入力してください）。"
    }
    Row {           // 見出し
        spacing: Theme.space2
        UiText { width: root.colF; text: "相（化学式）"; role: "caption"; muted: true }
        UiText { width: root.colV; text: "vol%"; role: "caption"; muted: true }
        UiText { width: root.colD; text: "密度（純物質）"; role: "caption"; muted: true }
    }
    Repeater {
        model: root.rows.length
        Column {
            id: vr
            required property int index
            readonly property var r: index < root.rows.length ? root.rows[index] : ({})
            objectName: "material.volume.row." + index
            spacing: 2
            Row {
                spacing: Theme.space2
                TextField {
                    objectName: "material.volume.row." + vr.index + ".formula"
                    width: root.colF
                    value: vr.r.formula || ""
                    placeholder: "例 Al2O3"
                    onEdited: (t) => root.setFormula(vr.index, t)
                }
                NumberField {
                    objectName: "material.volume.row." + vr.index + ".vol"
                    width: root.colV
                    value: root.fmt(vr.r.vol)
                    unit: "%"
                    onEdited: (t) => root.update(vr.index, { "vol": t })
                }
                NumberField {
                    objectName: "material.volume.row." + vr.index + ".density"
                    width: root.colD
                    value: root.fmt(vr.r.density)
                    unit: "g/cm³"
                    onEdited: (t) => root.update(vr.index, { "density": t, "source": "manual", "phase": "", "found": true })
                }
                AppButton {
                    objectName: "material.volume.row." + vr.index + ".remove"
                    anchors.verticalCenter: parent.verticalCenter
                    compact: true; kind: "quiet"; icon: "close"
                    text: ""
                    onClicked: root.removeRow(vr.index)
                }
            }
            UiText {
                objectName: "material.volume.row." + vr.index + ".source"
                width: root.width; wrapMode: Text.Wrap
                role: "caption"
                color: vr.r.error || !(Number(vr.r.density) > 0) && (vr.r.formula || "") !== "" ? Theme.danger : Theme.textMuted
                text: vr.r.error ? vr.r.error
                    : (vr.r.formula || "") === "" ? "化学式を入れると、文献の密度を探します"
                    : !(Number(vr.r.density) > 0) ? vr.r.formula + " の密度は文献に登録されていません。純物質の密度を入れてください（g/cm³。入れた値は次から使います）"
                    : "密度の出典：" + (vr.r.phase ? vr.r.phase + "・" : "") + (backend.sourceDisplay(vr.r.source || "") || "出典なし")
            }
        }
    }
    Flow {
        width: parent.width
        spacing: Theme.space2
        AppButton {
            objectName: "material.volume.add"
            compact: true; kind: "quiet"; icon: "plus"
            text: "相を足す"
            onClicked: root.addRow()
        }
        AppButton {
            objectName: "material.volume.apply"
            compact: true; kind: "secondary"
            text: "vol% で組成にする"
            enabled: root.rows.length > 0 && !root.missing
            onClicked: root.apply()
        }
        UiText {
            objectName: "material.volume.total"
            visible: root.rows.length > 0
            height: 28
            verticalAlignment: Text.AlignVCenter
            role: "caption"
            color: Math.abs(root.total - 100) > 0.01 ? Theme.danger : Theme.textMuted
            text: "合計 " + root.fmt(root.total) + " %" + (Math.abs(root.total - 100) > 0.01 ? "（比として読みます）" : "")
        }
    }
    UiText {
        objectName: "material.volume.hint"
        visible: text !== ""
        width: parent.width; wrapMode: Text.Wrap
        role: "caption"; color: Theme.danger
        text: root.hint
    }
    UiText {
        objectName: "material.volume.explain"
        width: parent.width; wrapMode: Text.Wrap
        role: "caption"; muted: true
        text: "換算：相 j のvol% φ、密度 ρ、式量 M から、式単位の数 ∝ φ·ρ / M。これに化学式の原子の数を掛けて元素ごとに足し、"
              + "原子比にして保存します（下の表の at%）。層の密度は気孔のない混合則 ρ = Σ φ·ρ にします。測った密度があれば、あとで密度の欄を直してください。"
    }
}
