import QtQuick
import Theme
import components

// 準備の中央の上（4 つの段で同じ位置・同じ大きさ）。上端＝段の案内（1 材料 › 2 ビーム › 3 計算 › 4 シーケンス）。
// その下の帯＝左に「いまのバッチ」の模式図（いつも見える。材料 → 真上からのビーム → 並列数の列、と段に合わせて育つ）、右に部品棚。
Item {
    id: root
    objectName: "setupFrame"
    signal dragStarted(string id, string title, bool isFormula)
    signal dragMoved(point scenePos)
    signal dragEnded()
    signal inspectRequested()
    readonly property int pad: Theme.space5
    readonly property int stepsH: 44
    readonly property int bandH: 208
    readonly property int frameH: stepsH + 8 + bandH + 13

    readonly property int step: backend.step
    readonly property var fl: backend.flow
    readonly property var seqInfo: backend.seq.info
    readonly property var calcInfo: backend.inspector && backend.inspector.kind === "calc" && backend.inspector.rows ? backend.inspector : null
    readonly property string calcId: calcInfo !== null && calcInfo.rows.length > 0 ? calcInfo.rows[0].id : ""
    readonly property bool degCalc: calcInfo !== null && calcInfo.rows.length > 0 && calcInfo.rows[0].degrader === true
    property var plan: ({})
    property var stop: ({ "rp": -1, "drp": 0 })
    property string pvKey: ""
    function reload() {
        plan = calcId !== "" ? backend.run.lanePlan(calcId) : ({});
        var key = calcId === "" ? "" : calcId + ":" + backend.run.previewRev(calcId);
        if (key === pvKey) return;            // 試し撃ちが変わっていなければ取り直さない（実行中の更新のたびに読まない）
        pvKey = key;
        var pv = calcId !== "" ? backend.run.previewFor(calcId) : null, d = pv && pv.stopDepths ? pv.stopDepths : [];
        if (d.length === 0) { stop = { "rp": -1, "drp": 0 }; return }
        var m = 0; for (var i = 0; i < d.length; i++) m += d[i]; m /= d.length;
        var v = 0; for (var j = 0; j < d.length; j++) v += (d[j] - m) * (d[j] - m);
        stop = { "rp": m, "drp": d.length > 1 ? Math.sqrt(v / (d.length - 1)) : 0 };
    }
    onCalcIdChanged: reload()
    Component.onCompleted: reload()
    Connections {
        target: backend
        function onInspectorChanged() { root.reload() }
    }
    Connections {
        target: backend.run
        function onPreviewsChanged() { root.reload() }
        function onEstimateDone() { root.reload() }
    }

    readonly property bool hasMat: fl.materials.length > 0
    readonly property bool hasBeam: fl.beams.length > 0
    readonly property bool hasCalc: calcId !== "" && plan.lanes !== undefined
    readonly property int stage: step <= 0 ? (hasMat ? 1 : 0)
                               : step === 1 ? (hasMat ? (hasBeam ? 2 : 1) : 0)
                               : hasCalc ? 3 : (hasMat ? (hasBeam ? 2 : 1) : 0)
    readonly property var layers: hasCalc && step >= 2 ? plan.layers : (hasMat ? fl.materials[0].layers : [])
    // ディグレーダー：計算の段は選んだバッチのビーム、それ以前は選んだビームのホイール
    readonly property var wheel: step >= 2 && calcInfo !== null && calcInfo.rows.length > 0 ? (calcInfo.rows[0].wheel || [])
                               : (hasBeam && fl.beams[0].wheel ? fl.beams[0].wheel : [])
    function thick(ls) { var t = 0; for (var i = 0; i < ls.length; i++) t += ls[i].thickness; return t }
    function fmt(v) { return Number(v).toPrecision(3).replace(/\.?0+$/, "") }
    readonly property int batchIndex: {
        if (!seqInfo || !seqInfo.groups || calcId === "") return 0;
        for (var g = 0; g < seqInfo.groups.length; g++) for (var i = 0; i < seqInfo.groups[g].rows.length; i++)
            if (seqInfo.groups[g].rows[i].id === calcId) return seqInfo.groups[g].rows[i].num;
        return 0;
    }
    readonly property string caption: {
        if (stage === 0) return step === 0 ? "材料を選ぶ" : "先に材料を選ぶ";
        var m = fl.materials.length > 0 ? fl.materials[0] : null;
        var mname = m ? m.name + (fl.materials.length > 1 ? " ほか" : "") : "";
        if (step === 0 || stage === 1) return mname + "　" + layers.length + " 層　" + fmt(thick(layers)) + " µm";
        if (stage === 2) return (fl.beams.length > 0 ? fl.beams[0].title : "") + (wheel.length > 0 ? " → ホイール" : "") + " → " + mname;
        if (step === 3 && seqInfo && seqInfo.batchCount > 0)
            return batchIndex > 0 ? seqInfo.batchCount + " バッチのうち " + batchIndex + " 番目" : "未配置のバッチ";
        if (root.degCalc) return "ディグレーダー：種類ごとのジョブ"
        if (plan.undecided === true) return "本数は見積もりで決めます";
        return plan.view && plan.view.chunks > 1 ? plan.view.lanes + " 本 × " + plan.view.rounds + " 回 ＝ " + plan.view.chunks + " チャンク" : "分けずに 1 本";
    }

    FlowSteps {
        objectName: "flowSteps"
        x: Theme.space3
        width: parent.width - 2 * Theme.space3
        height: root.stepsH
        labels: ["材料", "ビーム", "計算", "シーケンス"]
        current: root.step
        done: [root.hasMat, root.hasBeam, root.calcId !== "" && root.step > 2, false]
        details: [root.hasMat ? (root.fl.materials.length === 1 ? root.fl.materials[0].name : root.fl.materials.length + " 件") : "",
                  root.hasBeam ? (root.fl.beams.length === 1 ? root.fl.beams[0].title : root.fl.beams.length + " 件") : "",
                  root.calcInfo !== null && root.calcInfo.rows.length > 0 ? root.calcInfo.rows[0].mode : "",
                  root.seqInfo && root.seqInfo.batchCount !== undefined ? root.seqInfo.batchCount + " バッチ" : ""]
        detailFormulas: [root.fl.materials.length === 1 ? root.fl.materials[0].isFormula : false, false, false, false]
        onStepClicked: (i) => { if (i === 1) backend.goToBeams(); else backend.step = i }
    }
    // design/reel：模式図と部品棚の帯は白いカード（地の上に浮かせる）。段の案内との間の線は引かない
    Shadow { anchors.fill: bandCard; radius: Theme.radiusL; depth: 10; offsetY: 3; strength: Theme.dark ? 0.6 : 0.07 }
    Rectangle {
        id: bandCard
        objectName: "setupBand"
        x: Theme.gutter; y: root.stepsH + 2
        width: parent.width - 2 * Theme.gutter; height: root.frameH - root.stepsH - 2 - Theme.gutter
        radius: Theme.radiusL
        color: Theme.surface
    }

    // 模式図
    Rectangle {
        id: card
        objectName: "schematic"
        x: root.pad; y: root.stepsH + 16
        width: 216; height: root.bandH - 8
        radius: Theme.nested(Theme.radiusL, y - (root.stepsH + 2))   // 上の帯のカードの角に沿う（20−14＝6 → 半分の 10）
        color: "transparent"
        border.width: 1
        border.color: Theme.line
        UiText { x: 12; y: 8; text: "いまのバッチ"; role: "caption"; muted: true }
        Scene {
            objectName: "schematicScene"
            x: 12; y: 30
            width: parent.width - 24
            height: parent.height - 30 - 34
            compact: true
            stage: root.stage
            n: root.hasCalc && root.plan.view !== undefined && !root.degCalc ? root.plan.view.lanes : 1     // 3 計算の大きな絵と同じ（選んだ並列数）
            layers: root.layers
            angle: root.hasCalc ? (root.plan.angle || 0) : (root.hasBeam ? root.fl.beams[0].angle : 0)
            rp: root.stop.rp
            drp: root.stop.drp
            wheel: root.wheel
        }
        MixedText {
            objectName: "schematicCaption"
            x: 12; y: parent.height - 26
            text: root.caption
            role: "caption"
            maxWidth: parent.width - 24
        }
    }

    ExplorerStrip {
        id: explorer
        x: card.x + card.width + Theme.space5
        y: root.stepsH + 8
        width: root.width - x - root.pad
        height: root.bandH
        kind: ["material", "beam", "preset", "calc"][root.step]
        viewMode: backend.explorerView
        onViewModeChosen: (m) => backend.setExplorerView(m)
        onDragStarted: (id, title, f) => root.dragStarted(id, title, f)
        onDragMoved: (p) => root.dragMoved(p)
        onDragEnded: root.dragEnded()
        onInspectRequested: root.inspectRequested()
    }
    function focusSearch() { explorer.focusSearch() }

}
