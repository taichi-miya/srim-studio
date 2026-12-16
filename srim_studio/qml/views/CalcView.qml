import QtQuick
import QtQuick.Templates as T
import Theme
import components

// 準備 3 計算（中央の下）。R41（docs/design/ia_v2.md §12.5）：やることの順に 4 段。
//   ① イオン数と計算モード → ② 並列数（おまかせ＝このPCのおすすめ）→ ③ 見積もり → ④ 実行
// 段ごとに番号の丸（済み＝チェック・いま＝青・これから＝白抜き）と 1 行の目的（components/TaskStep.qml）。
// 強調のボタンはいつも 1 つで、いまの段のもの：③ が済むまでは下端の帯の「見積もる」、済めば帯の右端の「実行」（右端の同じ場所。§12.1）。
// 見積もりは真ん中の窓（panes/EstimateDialog.qml）で進み具合を見せ、終わると「④ 実行へ」で ④ へ送って一度だけ淡く光らせる。
// 分割の絵（主役）は、広い中央では右に固定（スクロールしても ② のスライダーと ④ の進み具合の横に見える）。
// 狭い中央（インスペクターを開いた 1440・1280 の窓）では ② の下、実行中・実行後は ④ の下に入る。
// めったに使わない設定（ほかの計算モード・出力ファイル・シード）はインスペクター（Ctrl+I）、分割実行の切り替えは ② の「分け方の詳細」。
Item {
    id: root
    objectName: "calcView"
    readonly property var info: backend.inspector
    readonly property bool ok: info !== null && info !== undefined && info.kind === "calc" && info.rows !== undefined && info.rows.length > 0
    readonly property var rows: ok ? info.rows : []
    readonly property bool single: rows.length === 1
    readonly property var runnable: rows.filter(function (r) { return r.state === "draft" || r.state === "failed" || r.state === "cancelled" })
    readonly property bool anyRunning: rows.some(function (r) { return r.state === "running" })
    readonly property var viewable: rows.filter(function (r) { return r.state === "done" && r.resultId !== "" })
    // ディグレーダー付きのバッチ（1 件）：試し撃ちはせず、backend.degraders で種類ごとのジョブと合成を走らせる
    readonly property bool deg: single && rows[0].degrader === true
    readonly property bool degBusy: backend.degraders.run.state !== "idle"
    readonly property string runState: backend.run.state
    property var est: ({ "perCalc": [], "totalMinutes": -1, "finishAtText": "—", "missing": [], "trialText": "", "secPerIon": [] })
    property var previews: []
    property string previewKey: ""

    // 実行のボタン（下端の帯の右端）：状態で文言と動作が変わる（ooui_objects.md「計算の状態と、できること」）
    readonly property var plan: {
        var n = runnable.length;
        if (!ok) return { "kind": "none", "text": "" };
        if (runState === "estimating") return { "kind": "wait", "text": "見積もっています…" };
        if (runState === "running" || anyRunning) return { "kind": "none", "text": "" };
        // 終わったバッチ：結果があれば「結果を見る」（作った日に関係なく）。条件を変えてもう一度は副ボタンの「複製して新しく作る」。
        // 結果のフォルダが見つからないときだけ、主ボタンを「複製して新しく作る」にする（修正点 30：複製を押し続ける輪を作らない）
        if (n === 0)
            return viewable.length > 0 ? { "kind": "result", "text": "結果を見る" } : { "kind": "duplicate", "text": "複製して新しく作る" };
        if (deg) return degBusy || runState !== "idle" ? { "kind": "none", "text": "" }
                        : { "kind": "run", "text": rows[0].state === "draft" ? "ディグレーダーの計算を実行" : "もう一度実行" };
        // 未見積もりでも「実行」できる（シーケンスに足して、先に見積もってから走らせる）。そのときは強調しない（いまの段は ③）
        if (runnable.every(function (r) { return r.state === "failed" })) return { "kind": "run", "text": "もう一度実行" };
        if (runnable.every(function (r) { return r.state === "cancelled" })) return { "kind": "run", "text": "最初から実行" };
        var c = backend.run.concurrency;
        return { "kind": "run", "text": (n > 1 ? n + " 件を実行" : "実行") + (c > 0 ? "（並列数 " + c + "）" : "") };
    }
    readonly property bool estimated: runnable.some(function (r) { return r.state === "draft" && r.estimated })
    // 見積もりが済んだ（実行するバッチのどれも、保存した速さと試し撃ちがある）
    readonly property bool estDone: runnable.length > 0 && est.missing.length === 0 && est.totalMinutes >= 0
    readonly property bool previewNg: previews.some(function (p) { return p.pv.ok === false || (p.pv.error !== undefined && p.pv.error !== "") })
    readonly property bool editable: ok && info.editable === true
    readonly property bool wide: width >= 1060          // 広い中央（インスペクターを開いた幅では、右の数などを省く）
    // 分割の絵を右に固定する（広い中央で、ディグレーダーでないとき。ディグレーダーは種類の列の名前が長いので、② ④ の下に幅いっぱいで描く）
    readonly property bool pinFigure: wide && !deg
    readonly property bool splittable: ok && rows.every(function (r) { return r.calc === 1 || r.calc === 2 })
    readonly property bool splitOn: splittable && rows.length > 0 && rows.every(function (r) { return r.split })
    // 並列数：走らせる本数（分割の図・実行と同じ。おまかせならすすめた本数）。複数のバッチを選んだときは {value, mixed}。混在なら設定の上限を出す
    readonly property int threads: !ok || info.threads === undefined ? backend.workers
                                 : typeof info.threads === "number" ? info.threads
                                 : (info.threads.value !== null && info.threads.value !== undefined ? info.threads.value : backend.workers)
    // おまかせ（threads 0、既定）か手動（ちょうどその本数）か（2026-12-15 本人の決定）。混在なら手動として見せる
    readonly property bool concAuto: ok && (info.concAuto === true || (info.concAuto !== null && typeof info.concAuto === "object"
                                                                       && info.concAuto.mixed === false && info.concAuto.value === true))
    // 本数の決まり方（lanePlan.basis）：manual／advice／default／unmeasured（おまかせで、実行の前の見積もりで決まる）／nosplit／ran
    readonly property string concBasis: lanePlan.basis !== undefined ? lanePlan.basis : ""
    readonly property bool undecided: lanePlan.undecided === true && !deg
    readonly property var placed: {
        var s = backend.seq.info, out = {};
        if (s && s.groups) for (var g = 0; g < s.groups.length; g++) for (var i = 0; i < s.groups[g].rows.length; i++) out[s.groups[g].rows[i].id] = true;
        return out;
    }
    readonly property bool allPlaced: rows.length > 0 && rows.every(function (r) { return root.placed[r.id] === true })
    // 止まる深さ：試し撃ちの止まった深さの平均と標準偏差（無ければ -1）
    readonly property var stop: {
        var pv = previews.length > 0 ? previews[0].pv : null;
        var d = pv && pv.stopDepths ? pv.stopDepths : [];
        if (d.length === 0) return { "rp": -1, "drp": 0 };
        var m = 0; for (var i = 0; i < d.length; i++) m += d[i]; m /= d.length;
        var v = 0; for (var j = 0; j < d.length; j++) v += (d[j] - m) * (d[j] - m);
        return { "rp": m, "drp": d.length > 1 ? Math.sqrt(v / (d.length - 1)) : 0 };
    }
    function addToSequence() {
        if (allPlaced) { backend.step = 3; return }
        backend.seq.addToSequence(ids(rows));
        backend.step = 3;
    }

    function ids(list) { return list.map(function (r) { return r.id }) }
    function runIds(inf) {
        var rs = inf.rows.filter(function (r) { return r.state === "draft" || r.state === "failed" || r.state === "cancelled" });
        return (rs.length > 0 ? rs : inf.rows).map(function (r) { return r.id });
    }
    function reloadEst() {
        var inf = backend.inspector;
        if (inf && inf.kind === "calc" && inf.rows && inf.rows.length > 0)
            est = backend.run.estimateFor(runIds(inf), backend.workers);
    }
    function reloadPreviews() {
        var inf = backend.inspector, out = [], key = [];
        if (inf && inf.kind === "calc" && inf.rows) {
            for (var j = 0; j < inf.rows.length; j++) key.push(inf.rows[j].id + ":" + inf.rows[j].title + ":" + backend.run.previewRev(inf.rows[j].id));
        }
        var k = key.join("|");
        if (k === previewKey) return;     // 実行中の 500 ms ごとの更新で、図を作り直さない
        previewKey = k;
        if (inf && inf.kind === "calc" && inf.rows) {
            for (var i = 0; i < inf.rows.length; i++) {
                var pv = backend.run.previewFor(inf.rows[i].id);
                if (pv && (pv.paths !== undefined || pv.error !== undefined))
                    out.push({ "index": i, "id": inf.rows[i].id, "title": inf.rows[i].title, "pv": pv });
            }
        }
        previews = out;
    }
    property var lanePlan: ({})
    function reloadLanes() { lanePlan = ok ? backend.run.lanePlan(rows[0].id) : ({}) }
    function reloadAll() { reloadEst(); reloadPreviews(); reloadLanes(); reloadDeg() }
    // 絵に描く分け方（実行と同じ本数・チャンク。実行中・後は実際のチャンク。runctl.lanePlan の view）
    readonly property var view: lanePlan.view !== undefined ? lanePlan.view
                                : ({ "lanes": 1, "laneIons": [], "chunks": 1, "rounds": 1, "perChunk": 0 })
    // ディグレーダー：種類ごとのジョブ（degraders.planFor）。絵の列は種類（箔・穴・遮蔽）
    property var degPlan: ({})
    function reloadDeg() { degPlan = deg ? backend.degraders.planFor(rows[0].id) : ({}) }
    readonly property var slotTypes: {
        if (!deg || !degPlan.types) return [];
        var out = [];
        for (var i = 0; i < degPlan.types.length; i++) {
            var t = degPlan.types[i];
            out.push({ "key": t.key, "label": t.label, "kind": t.kind, "thicknessUm": t.thicknessUm, "density": t.density,
                       "share": t.share, "ions": t.nIons, "details": (t.slots > 0 ? [t.slots + " スロット"] : []).concat(["重み " + t.weightText]) });
        }
        var sh = degPlan.shields || [];
        for (var j = 0; j < sh.length; j++)
            out.push({ "key": "shield" + j, "label": sh[j].label, "kind": "shield", "density": sh[j].density, "share": sh[j].share, "ions": 0,
                       "details": (sh[j].slots > 0 ? [sh[j].slots + " スロット"] : []).concat(["試料に届かない"]) });
        return out;
    }
    readonly property var degRun: backend.degraders.run
    readonly property bool degMine: deg && degRun.state === "running" && degRun.calcId === rows[0].id
    readonly property bool estimating: runState === "estimating"
    readonly property bool runningMine: anyRunning || degMine
    readonly property bool finished: ok && runnable.length === 0 && !runningMine
    // 列ごとの進み（0〜1）。実行中は終わったチャンクのイオン数から、終わったら全部 1。ディグレーダーは種類のジョブの進み
    readonly property var laneDone: {
        if (deg) {
            if (!degMine && !(single && rows[0].state === "done")) return [];
            var jobs = degRun.jobs || [], out = [];
            for (var i = 0; i < slotTypes.length; i++) {
                var st = slotTypes[i];
                if (st.kind === "shield") { out.push(0); continue }
                if (!degMine) { out.push(1); continue }
                var suf = st.key === "open" ? "_deg_open" : "_deg_" + st.key + "_";
                var j = jobs.filter(function (x) { return x.name.indexOf(suf) >= 0 && !/_T$/.test(x.name) })[0];
                out.push(j && j.totalIons > 0 ? j.doneIons / j.totalIons : 0);
            }
            return out;
        }
        if (lanePlan.lanes === undefined) return [];
        if (lanePlan.jobState === "done") return lanePlan.lanes.map(function () { return 1 });
        if (lanePlan.jobState !== "running") return [];
        return lanePlan.lanes.map(function (l) { return l.progress !== undefined ? l.progress : (l.ions > 0 ? l.done / l.ions : 0) });
    }

    // ---- 段の状態（TaskStep.phase）：done／now／todo／busy／warn／wait ----
    // いまの段は 1 つ：見積もりが済むまでは ③、済めば ④（ディグレーダーは見積もらないので ④）。実行中は ④ が回る、終われば全部済み
    readonly property string phase1: "done"
    readonly property string phase2: deg || !splitOn ? "done" : undecided && runnable.length > 0 ? "wait" : "done"
    readonly property string phase3: deg ? "wait"
                                   : runnable.length === 0 ? "done"
                                   : estimating ? "busy"
                                   : previewNg ? "warn"
                                   : estDone ? "done" : "now"
    readonly property string phase4: runningMine ? "busy"
                                   : finished ? "done"
                                   : (deg || phase3 === "done") && runState === "idle" ? "now" : "todo"
    // 強調するボタン：③ の「見積もる」か、帯の「実行」（結果を見る・複製）
    readonly property bool runIsPrimary: plan.kind === "result" || plan.kind === "duplicate" || (plan.kind === "run" && phase4 === "now")

    function clockText(s) { var m = Math.floor(s / 60), r = s % 60; return m + " 分 " + (r < 10 ? "0" : "") + r + " 秒" }
    function minOf(id) {
        for (var i = 0; i < est.perCalc.length; i++) if (est.perCalc[i].id === id) return est.perCalc[i];
        return null;
    }
    function titleOf(id) {
        for (var i = 0; i < rows.length; i++) if (rows[i].id === id) return rows[i].title;
        return "";
    }
    function thousands(n) { return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",") }
    function nowMinute() { var d = new Date(); return d.getHours() * 60 + d.getMinutes() }
    function primaryClicked() {
        var k = plan.kind;
        // 履歴に 1 行残る実行（未見積もりなら先に見積もる。ディグレーダー付きはシーケンスの順番で degraders へ回る）。Ctrl+Enter と同じ道
        if (k === "run") backend.seq.runBatches(ids(runnable));
        else if (k === "duplicate") backend.duplicate("calc", ids(rows));
        else if (k === "result" && viewable.length > 0) backend.openResult(viewable[0].resultId, 0)
    }

    // ---- 視線を運ぶ：段の頭が見える所まで回して、一度だけ淡く光らせる（見積もりの窓の「④ 実行へ」・実行の始まりと終わり）----
    // チュートリアルが目印へ回している間は、自分からは回さない（取り合わない）。光らせるのはいつも
    function stepItem(n) { return n === 1 ? task1 : n === 2 ? task2 : n === 3 ? task3 : task4 }
    function leadTo(n, scroll) {
        var it = stepItem(n);
        if (!it || !it.visible) return;
        if (scroll !== false && !(backend.tour && backend.tour.active)) {
            content.forceLayout();
            var y = it.mapToItem(flick.contentItem, 0, 0).y - Theme.space3;
            var target = Math.max(0, Math.min(y, flick.contentHeight - flick.height));
            if (Theme.reduceMotion) flick.contentY = target;
            else { scrollAnim.to = target; scrollAnim.restart() }
        }
        it.flash();
    }
    function leadToTarget(t) {       // 見積もりの窓から（Main.qml）
        if (t === "preview") { leadTo(3); return }
        leadTo(4);
    }
    NumberAnimation { id: scrollAnim; target: flick; property: "contentY"; duration: Theme.durMid; easing.type: Theme.easing }
    // 実行が始まった：④ の進み具合へ。終わった：④ が済みになり、帯の「結果を見る」。選ぶバッチを替えただけでは運ばない
    property string prevRunState: backend.run.state
    Timer { id: leadTimer; interval: 0; onTriggered: if (root.runningMine || root.finished) root.leadTo(4) }   // 並びが決まってから（画面と一緒に消える）

    Component.onCompleted: reloadAll()
    Connections {
        target: backend
        function onInspectorChanged() { root.reloadAll() }
        function onWorkersChanged() { root.reloadEst(); root.reloadLanes() }
    }
    Connections {
        target: backend.run
        function onPreviewsChanged() { root.reloadAll() }
        function onEstimateDone() { root.reloadAll() }
        function onChanged() {
            root.reloadLanes();      // 実行中の進み具合・同時本数
            var s = backend.run.state;
            if (s !== root.prevRunState) {
                if (s === "running" || root.prevRunState === "running") leadTimer.restart();
                root.prevRunState = s;
            }
        }
    }
    Connections {
        target: backend.degraders
        function onChanged() { Qt.callLater(root.reloadDeg) }
    }

    // バッチが 1 つも無いタブ（バッチがあれば、段を開いたときに backend が 1 つ選ぶ。修正点 22）
    Column {
        objectName: "calc.empty"
        visible: !root.ok
        x: Theme.space6; y: Theme.space6
        width: parent.width - 2 * Theme.space6
        spacing: Theme.space3
        UiText {
            width: parent.width; wrapMode: Text.Wrap
            muted: true
            text: "このシーケンスにはまだバッチがありません。2 ビームで「次へ：計算」を押すと、選んだ材料とビームのバッチができ、ここで分け方を決められます。"
        }
        AppButton {
            objectName: "calc.emptyToBeam"
            kind: "secondary"; text: "2 ビームへ"; keys: ["Alt", "2"]
            onClicked: backend.goToBeams()
        }
    }

    readonly property bool waiting: estimating || runningMine
    readonly property int figW: pinFigure ? Math.round(Math.min(640, Math.max(460, width * 0.5))) : 0     // 4 本の列に数が書ける幅

    // ---- 分割の絵（主役）。置き場所は幅と状態で変わる（広い：右に固定／狭い：② の下、実行中・後は ④ の下）----
    Item {
        id: figure
        objectName: "calc.figure"
        visible: root.ok && root.pinFigure
        x: root.width - root.figW - Theme.space5
        y: Theme.space4
        width: root.figW
        height: flick.height - Theme.space4
    }
    Item {
        id: sceneBox
        objectName: "calc.lanesBlock"
        visible: root.ok && root.lanePlan.lanes !== undefined
        parent: root.pinFigure ? figure : ((root.runningMine || root.finished) ? host4 : host2)
        width: parent ? parent.width : 400
        height: root.pinFigure ? Math.min(420, Math.max(300, figure.height)) : 400
        Scene {
            id: bigScene
            objectName: "calc.lanes"
            readonly property bool merged: root.lanePlan.jobState === "done"
            anchors.fill: parent
            compact: false
            stage: 3
            // 並列数のスライダー・数の欄にすぐ付いてくる（実行と同じ本数で分けた絵。修正点 52・2026-12-15）
            n: root.splitOn && !root.deg ? root.view.lanes : 1
            undecided: root.undecided && root.splitOn
            layers: root.lanePlan.layers || []
            angle: root.lanePlan.angle || 0
            beamLabel: root.lanePlan.beamLabel || ""
            rp: root.stop.rp
            drp: root.stop.drp
            showLaneLabels: true
            totalIons: root.lanePlan.total || 0
            rounds: root.view.rounds || 1
            chunks: root.splitOn ? root.view.chunks : 1
            perChunk: root.view.perChunk || 0
            laneIons: root.view.laneIons
            laneDone: root.laneDone
            running: root.runningMine
            wheel: root.single ? (root.rows[0].wheel || []) : []
            slotTypes: root.slotTypes
        }
    }

    Flickable {
        id: flick
        visible: root.ok
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.rightMargin: root.pinFigure ? root.figW + Theme.space5 + Theme.space6 : 0     // 絵の下の文は絵より少し広く出るので、すき間を取る
        anchors.bottom: bar.top
        contentWidth: width
        contentHeight: content.height + Theme.space6 * 2
        clip: true
        T.ScrollBar.vertical: AppScrollBar {}
        boundsBehavior: Flickable.StopAtBounds
        onContentHeightChanged: if (contentY > Math.max(0, contentHeight - height)) contentY = Math.max(0, contentHeight - height)
        Column {
            id: content
            x: Theme.space6; y: Theme.space4
            width: parent.width - 2 * Theme.space6 - (root.pinFigure ? Theme.space3 : 0)
            spacing: Theme.space4

            // 見出し：バッチの名前と状態
            Item {
                width: parent.width
                height: 40
                Row {
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: Theme.space3
                    MixedText {
                        anchors.verticalCenter: parent.verticalCenter
                        text: root.single ? root.rows[0].title : root.rows.length + " バッチ"
                        role: "heading"
                        maxWidth: content.width - 140
                    }
                    Tag {
                        objectName: "calc.stateTag"
                        visible: root.single
                        anchors.verticalCenter: parent.verticalCenter
                        text: root.single ? root.rows[0].stateLabel : ""
                    }
                }
            }

            // ---- ① イオン数と計算モード ----
            TaskStep {
                id: task1
                objectName: "calc.task1"
                number: 1
                title: "イオン数と計算モード"
                purpose: "何個のイオンを撃つか、はじかれた原子（反跳原子）の先まで追うか"
                phase: root.phase1
                Flow {
                    width: parent.width
                    spacing: Theme.space5
                    Column {
                        spacing: 6
                        UiText { text: "イオン数"; role: "caption"; muted: true }
                        // このバッチの数。変えると、ビームの画面の「イオン数」（次に作る計算の数）も同じにする（どちらで見ても同じ数）
                        NumberField {
                            objectName: "calcView.ions"
                            width: 140
                            readOnly: !root.editable
                            mixed: !root.single && root.rows.some(function (r) { return r.n_ions !== root.rows[0].n_ions })
                            value: String(root.rows.length ? root.rows[0].n_ions : 0)
                            unit: "個"
                            step: 1000
                            onEdited: (t) => {
                                if (backend.edit("calc", root.ids(root.rows), "n_ions", t) === "" && root.rows.length)
                                    backend.setFlowIons(String(root.rows[0].n_ions));
                            }
                        }
                    }
                    Column {
                        spacing: 6
                        readonly property int code: root.single ? root.rows[0].calc : (root.rows.length ? root.rows[0].calc : 1)
                        UiText { text: "計算モード"; role: "caption"; muted: true }
                        Segmented {
                            objectName: "calcView.mode"
                            width: 280
                            enabled: root.editable
                            model: ["K-P quick", "Full cascade"]
                            currentIndex: parent.code === 2 ? 1 : parent.code === 1 ? 0 : -1
                            onActivated: (i) => { backend.edit("calc", root.ids(root.rows), "calc", i + 1); if (backend.tour) backend.tour.report("calc_mode", i + 1) }
                        }
                        UiText {
                            objectName: "calc.modeNote"
                            width: 280; wrapMode: Text.Wrap
                            text: parent.code === 1 ? "損傷を式で見積もる・速い"
                                : parent.code === 2 ? "反跳原子の連鎖まで追う・数倍〜数十倍遅い"
                                : parent.code === 3 ? "いまは表面スパッタリング（詳しい設定で選んだ）"
                                : "詳しい設定で選んだモード（番号 " + parent.code + "）"
                            role: "caption"; muted: true
                        }
                        UiText {    // dpa の目的なら K-P（出典つき。指導教員のコメント 2026-12-15）
                            objectName: "calcView.modeCaution"
                            visible: parent.code === 2
                            width: 280; wrapMode: Text.Wrap
                            text: "注意：" + backend.fcModeCaution
                            role: "caption"
                        }
                    }
                }
                AppButton {     // めったに使わない設定はインスペクター（右の欄）へ
                    objectName: "calc.moreSettings"
                    kind: "quiet"; compact: true; icon: "sidebar"
                    text: "詳しい設定（ほかのモード・出力ファイル・シード）"
                    keys: ["Ctrl", "I"]
                    onClicked: backend.setInspectorShown(true)
                }
            }

            // ---- ② 並列数 ----
            TaskStep {
                id: task2
                objectName: "calc.splitRow"
                number: 2
                title: "並列数"
                purpose: root.deg ? "ディグレーダーは種類ごとのジョブを、それぞれおまかせの本数で走らせます"
                                  : "同時に走らせる TRIM の本数。おまかせなら、このPCで一番早く終わる本数になります"
                phase: root.phase2
                statusText: root.phase2 === "wait" ? "③ の見積もりで決まります" : ""
                // おまかせ（このPCのおすすめ。既定）か手動か。絵も実行もここに出ている本数ちょうど（2026-12-15 本人の決定）。
                // おまかせのときスライダーと数の欄はすすめた本数を薄い色で出し、動かす・数を入れると手動になる
                Row {
                    visible: !root.deg
                    spacing: 8
                    Toggle {
                        objectName: "calc.concAuto"
                        anchors.verticalCenter: parent.verticalCenter
                        enabled: root.editable && root.splitOn && !root.deg
                        checked: root.concAuto
                        // 入れる：おまかせ（0）。切る：いま走らせる本数の手動（絵が跳ばないように）
                        onToggled: (v) => backend.seq.setThreads(root.ids(root.rows), v ? 0 : root.threads)
                    }
                    UiText {
                        objectName: "calc.concAutoLabel"
                        anchors.verticalCenter: parent.verticalCenter
                        text: "おまかせ（このPCのおすすめ）"
                        muted: !root.concAuto
                        opacity: root.editable && root.splitOn && !root.deg ? 1 : 0.4
                        MouseArea {     // 文字を押してもスイッチと同じ
                            anchors.fill: parent
                            enabled: root.editable && root.splitOn && !root.deg
                            cursorShape: Qt.PointingHandCursor
                            onClicked: backend.seq.setThreads(root.ids(root.rows), root.concAuto ? root.threads : 0)
                        }
                    }
                }
                Row {
                    visible: !root.deg
                    spacing: 12
                    CoreSlider {
                        id: cores
                        objectName: "calc.cores"
                        showBox: false
                        enabled: root.editable && root.splitOn && !root.deg      // ディグレーダーはおまかせ（設定の並列数まで）で走る
                        width: Math.max(160, Math.min(320, content.width - task2.textX - 80))
                        value: root.threads
                        auto: root.concAuto
                        undecided: root.undecided
                        physical: backend.physicalCores
                        logical: Math.max(backend.logicalCores, backend.physicalCores)
                        onMoved: (v) => backend.seq.setThreads(root.ids(root.rows), v)
                    }
                    NumberField {
                        objectName: "calc.coresField"
                        y: -2
                        width: 56
                        enabled: root.editable && root.splitOn && !root.deg
                        value: String(root.threads)
                        mixed: root.undecided           // おまかせでまだ速さが無い：本数は見積もりで決まる
                        mixedText: "—"
                        step: 1
                        onEdited: (t) => {
                            var v = parseInt(t);
                            if (!isNaN(v)) backend.seq.setThreads(root.ids(root.rows), Math.max(1, Math.min(cores.logical, v)));
                        }
                    }
                }
                UiText {
                    objectName: "calc.degThreads"
                    visible: root.deg
                    width: parent.width; wrapMode: Text.Wrap
                    text: "ディグレーダーの計算は、種類ごとのジョブをそれぞれおまかせの本数（設定の並列数 " + backend.workers + " まで）に分けて走らせます"
                    role: "caption"; muted: true
                }
                // いまの本数がどう決まったか（絵と実行はこの本数ちょうど）
                UiText {
                    objectName: "calc.concNote"
                    visible: !root.deg && root.splitOn && root.concBasis !== "" && root.concBasis !== "nosplit"
                    width: parent.width; wrapMode: Text.Wrap
                    text: root.concBasis === "ran" ? "この本数で走らせました（" + (root.concAuto ? "おまかせ" : "手動") + "）"
                          : !root.concAuto ? "手動：ちょうど " + root.threads + " 本で走らせます"
                          : root.concBasis === "advice" ? "おまかせ：このバッチは " + root.threads + " 本が一番早く終わる見込みです（このPCで測った速さから）"
                          : root.concBasis === "default" ? "おまかせ：並列数ごとの速さを測り切っていないので " + root.threads + " 本。③ で見積もると決め直します"
                          : "おまかせ：③ の見積もりで速さを測り、一番早く終わる本数に決めます"
                    role: "caption"; muted: true
                }
                Column {
                    width: parent.width
                    spacing: 2
                    MixedText {
                        objectName: "calc.planText"
                        visible: root.lanePlan.lanes !== undefined
                        text: root.lanePlan.lanes === undefined ? ""
                              : root.deg ? "種類ごとのジョブ " + root.slotTypes.filter(function (t) { return t.kind !== "shield" }).length + " 本を順に実行して合成"
                              : !root.splitOn ? root.thousands(root.lanePlan.total || 0) + " 個 → 分けずに 1 本"
                              : root.undecided ? root.thousands(root.lanePlan.total || 0) + " 個 → 本数は見積もりで決めます"
                              : root.thousands(root.lanePlan.total || 0) + " 個 → " + root.view.lanes + " 本 × " + root.view.rounds + " 回 ＝ " + root.view.chunks + " チャンク"
                        role: "bodyStrong"
                        maxWidth: parent.width
                    }
                    UiText {
                        objectName: "calc.narrowStats"
                        visible: !root.wide && root.lanePlan.lanes !== undefined
                        width: parent.width; wrapMode: Text.Wrap
                        text: "所要（単独で）" + (root.est.totalMinutes >= 0 ? (root.est.totalText || "—") : "—")
                              + "　1 列あたり " + (root.view.laneIons.length && !root.undecided ? root.thousands(root.view.laneIons[0]) + " 個" : "—")
                        role: "caption"
                    }
                }
                DegraderPlan {
                    visible: root.deg
                    width: parent.width
                    calcId: root.deg ? root.rows[0].id : ""
                }
                // このPCに合う並列数（測った速さとバッチの大きさから。実行中は出さない）
                ConcAdvice {
                    width: parent.width
                    calcId: root.single && !root.deg ? root.rows[0].id : ""
                    editable: root.editable
                    visible: root.single && !root.deg && root.splitOn && !root.waiting && root.runnable.length > 0
                             && (advice.state === "measured" || advice.state === "unmeasured")
                }
                // 分け方の詳細（めったに変えない）：分割実行の切り替え・1 チャンクのイオン数・1 列あたりの回数
                AppButton {
                    id: splitMoreBtn
                    objectName: "calc.splitMore"
                    property bool open: false
                    kind: "quiet"; compact: true
                    icon: open ? "chevronDown" : "chevronRight"
                    text: "分け方の詳細（分割実行・チャンク）"
                    visible: !root.deg
                    onClicked: open = !open
                }
                Column {
                    objectName: "calc.splitDetails"
                    visible: splitMoreBtn.open && !root.deg
                    width: parent.width
                    spacing: Theme.space2
                    Row {
                        spacing: Theme.space3
                        Toggle {
                            objectName: "calc.splitRun"
                            anchors.verticalCenter: parent.verticalCenter
                            enabled: root.editable && root.splittable
                            checked: root.single ? root.rows[0].split : root.rows.every(function (r) { return r.split })
                            onToggled: (v) => backend.edit("calc", root.ids(root.rows), "split", v)
                        }
                        UiText {
                            anchors.verticalCenter: parent.verticalCenter
                            text: "分割実行（イオンをチャンクに分けて同時に走らせ、最後に合算する）"
                        }
                    }
                    UiText {
                        visible: !root.splittable
                        width: parent.width; wrapMode: Text.Wrap
                        text: "K-P quick と Full cascade のときだけ分割できます"
                        role: "caption"; muted: true
                    }
                    UiText {
                        objectName: "calc.perChunk"
                        visible: root.lanePlan.lanes !== undefined && root.splitOn && !root.undecided
                        width: parent.width; wrapMode: Text.Wrap
                        text: "1 チャンク約 " + root.thousands(root.view.perChunk || 0) + " 個。シード（乱数の種）はチャンクごとに 1 つ。"
                              + "1 列あたりの回数は " + (root.lanePlan.rounds !== undefined ? root.lanePlan.rounds + " 回" : "—")
                              + "（自動。1 チャンク約 1 分の目安。図では列の下の刻み）"
                        role: "caption"; muted: true
                    }
                }
                Item { id: host2; width: parent.width; height: sceneBox.parent === host2 ? sceneBox.height : 0; visible: height > 0 }
            }

            // ---- ③ 見積もり ----
            TaskStep {
                id: task3
                objectName: "calc.task3"
                number: 3
                title: "見積もり"
                purpose: root.deg ? "ディグレーダー付きのバッチは見積もらずに、④ で種類ごとのジョブを走らせます"
                                  : "少ないイオン（30 個）で、標的の厚さが足りるかと、かかる時間を確かめます"
                phase: root.phase3
                statusText: root.phase3 === "busy" ? "見積もっています（真ん中の窓）"
                          : root.phase3 === "warn" ? "突き抜けがあります"
                          : root.phase3 === "done" && root.runnable.length > 0 ? "済み" : ""
                UiText {
                    objectName: "calc.estimateNote"
                    visible: !root.deg && text !== ""
                    width: parent.width; wrapMode: Text.Wrap
                    text: root.runnable.length === 0 ? (root.est.trialText !== "" ? root.est.trialText + " から見積もりました" : "")
                        : root.est.missing.length > 0 ? (root.rows.length > 1 ? "まだ見積もっていないバッチがあります（" + root.est.missing.join("、") + "）。" : "")
                                                        + "右下の「見積もる」（Ctrl+E）で始めます。初めての条件では 30 秒〜1 分ほど、2 回目からは数秒です"
                        : root.est.trialText + " から。並列数を変えても、見積もり直さずに所要を出し直します"
                    role: "caption"; muted: !(root.phase3 === "now")
                }
                // 見積もりの飛跡（試し撃ちで標的の厚さが足りるか）
                Repeater {
                    model: root.previews
                    PreviewPanel {
                        required property var modelData
                        width: task3.body.width
                        index: modelData.index
                        calcId: modelData.id
                        title: modelData.title
                        pv: modelData.pv
                    }
                }
            }

            // ---- ④ 実行 ----
            TaskStep {
                id: task4
                objectName: "calc.task4"
                number: 4
                last: true
                title: "実行"
                purpose: root.finished ? "計算が終わりました。結果は分析で開きます（右下の「結果を見る」）"
                       : "シーケンスに足して、この分け方で走らせます（右下の「実行」・Ctrl+Enter）"
                phase: root.phase4
                statusText: root.phase4 === "busy" ? "実行中" : root.phase4 === "todo" && !root.deg ? "③ のあと" : ""
                // 実行の前：所要と終了予定
                Row {
                    objectName: "calc.runSummary"
                    visible: !root.runningMine && !root.finished
                    spacing: Theme.space6
                    Column {
                        spacing: 4
                        UiText { text: "所要（単独で）"; role: "caption"; muted: true }
                        Item {
                            width: 120; height: 40
                            Duration {
                                objectName: "calc.total"
                                visible: root.est.totalMinutes >= 1 && root.est.totalSec >= 600     // 10 分未満は秒まで（下の文字）
                                minutes: Math.max(0, root.est.totalMinutes)
                                role: "display"; strong: true
                            }
                            MixedText { objectName: "calc.totalShort"; visible: root.est.totalMinutes >= 0 && !(root.est.totalSec >= 600); y: 4; text: root.est.totalText || ""; role: "heading" }
                            UiText { visible: root.est.totalMinutes < 0; text: "—"; role: "display"; muted: true }
                        }
                    }
                    Column {
                        spacing: 4
                        UiText { text: "終了予定（いま実行した場合）"; role: "caption"; muted: true }
                        Quantity {
                            objectName: "calc.finishAt"
                            value: root.est.finishAtText
                            role: "heading"; strong: true
                        }
                    }
                }
                // 実行中：進み具合・残り（秒まで、1 秒ごとに減る）・終了予定。中止はステータスバー
                Column {
                    id: waitPanel
                    objectName: "calc.wait"
                    visible: root.runningMine
                    width: parent.width
                    spacing: Theme.space3
                    Row {
                        objectName: "calc.runRow"
                        spacing: Theme.space4
                        BusyMark { objectName: "calc.runBusy"; size: 14; active: root.runningMine; anchors.verticalCenter: parent.verticalCenter }
                        ProgressBar {       // 進みが分からない間（始めの数十秒）は流れる帯、分かれば塗りの上を光が流れる
                            objectName: "calc.progress"
                            readonly property real v: root.deg ? root.degRun.progress : backend.run.progress
                            width: Math.min(240, task4.body.width - 260); anchors.verticalCenter: parent.verticalCenter
                            value: v
                            indeterminate: root.runningMine && (v <= 0.001 || (root.deg ? (root.degRun.remainingText || "—") : backend.run.remainingText) === "—")
                            moving: root.runningMine
                        }
                        UiText {
                            anchors.verticalCenter: parent.verticalCenter
                            text: Math.round((root.deg ? root.degRun.progress : backend.run.progress) * 100) + " %"
                            role: "caption"; numeric: true
                        }
                        MixedText {
                            objectName: "calc.remaining"
                            anchors.verticalCenter: parent.verticalCenter
                            text: "残り " + (root.deg ? (root.degRun.remainingText || "—") : backend.run.remainingText)
                            role: "bodyStrong"
                        }
                    }
                    MixedText {
                        visible: !root.deg
                        text: "終了予定 " + backend.run.finishAllText + "　中止は画面のいちばん下の「中止」"
                        role: "caption"; muted: true
                    }
                    TipsCarousel {
                        objectName: "calc.tipsBelow"
                        visible: backend.tips.length > 0
                        width: Math.min(parent.width, 760)
                        tips: backend.tips
                    }
                }
                // 実行の順番と時刻（複数のバッチを選んだとき）
                Column {
                    visible: !root.single && root.est.totalMinutes >= 0 && root.est.perCalc.length > 0
                    width: parent.width
                    spacing: Theme.space3
                    UiText { text: "実行の順番と時刻"; role: "bodyStrong" }
                    EstimateTimeline {
                        objectName: "calc.timeline"
                        width: parent.width
                        height: 84
                        startMinute: root.nowMinute()
                        endText: root.est.finishAtText
                        jobs: root.est.perCalc.map(function (p) {
                            return { "label": root.titleOf(p.id), "minutes": Math.max(1, p.minutes) }
                        })
                    }
                }
                // 計算ごと（複数のときだけ。1 件なら見出しと ① ② で足りる）
                DataTable {
                    objectName: "calc.table"
                    visible: !root.single
                    width: parent.width
                    rowHeight: 40
                    // 左の列は狭いので 3 列（イオン数は ①、終了予定は上の順番と時刻にある）
                    columns: [
                        { "title": "計算", "width": 0 },
                        { "title": "所要", "width": 96, "align": "right" },
                        { "title": "状態", "width": 100 }
                    ]
                    rows: root.rows.map(function (r) {
                        var m = root.minOf(r.id);
                        return [r.title, m && m.minutes >= 0 ? { "min": m.minutes } : "—", r.stateLabel];
                    })
                    footer: ["合計 " + root.thousands(root.rows.reduce(function (s, r) { return s + r.n_ions }, 0)) + " 個",
                             root.est.totalMinutes >= 0 ? { "min": root.est.totalMinutes } : "—", ""]
                }
                Item { id: host4; width: parent.width; height: sceneBox.parent === host4 ? sceneBox.height : 0; visible: height > 0 }
            }
        }
    }

    // 下端の帯：右端に「実行」（③ が済むまでは強調しない。結果を見る・複製もここ）。副ボタンは複製・照射時間・シーケンスに足す
    readonly property int barHeight: bar.visible ? bar.height : 0     // Main.qml が一言をこの上に出す
    ActionBar {
        id: bar
        visible: root.ok
        anchors.bottom: parent.bottom
        width: parent.width
        busy: root.waiting
        note: !root.ok ? "" : root.waiting ? backend.run.activity
              : root.runnable.length === 0 ? (root.plan.kind === "result" ? "計算が終わりました" : root.plan.kind === "duplicate" ? "結果のフォルダが見つかりません" : "")
              : root.deg ? "④ ディグレーダーの計算（種類ごとのジョブ）"
              : root.phase3 === "now" ? "次は ③ 見積もり"
              : root.phase3 === "warn" ? "③ の飛跡を確かめてください"
              : root.est.totalMinutes >= 0 ? "④ 約 " + (root.est.totalText || "") + "で終わります" : "まだ見積もっていません"
        noteDetail: !root.ok ? "" : root.estimating ? "見積もり　経過 " + root.clockText(backend.run.elapsedSec)
              : root.runningMine ? "残り " + (root.deg ? (root.degRun.remainingText || "—") : backend.run.remainingText)
                                   + (root.deg ? "" : "　終了予定 " + backend.run.finishAllText)
              : root.runnable.length === 0 ? (root.plan.kind === "result" ? "結果は分析で開きます。条件を変えてもう一度走らせるときは「複製して新しく作る」"
                                                                  : root.plan.kind === "duplicate" ? "同じ条件のバッチを複製すると、もう一度実行できます" : "")
              : root.deg ? "見積もりはしません。「実行」で種類ごとのジョブと透過のジョブを順に走らせます"
              : root.phase3 === "now" ? "「実行」も押せます（先に見積もってから走らせます）"
              : root.phase3 === "warn" ? "突き抜けたイオンがあります。材料の厚さを直すか、このまま実行します"
              : root.est.totalMinutes >= 0 ? "終了予定 " + root.est.finishAtText + "（いま実行した場合）" : ""
        AppButton {   // 終わったバッチ：同じ条件で新しいバッチを作る（主ボタンは「結果を見る」）
            objectName: "calc.duplicate"
            visible: root.plan.kind === "result"
            kind: "secondary"; icon: "copy"; text: "複製して新しく作る"; keys: root.wide ? ["Ctrl", "D"] : []
            onClicked: backend.duplicate("calc", root.ids(root.rows))
        }
        AppButton {   // 終わった計算から、その結果の「照射の計画」（目標 dpa から）へ
            objectName: "calc.planIrradiation"
            readonly property var done: root.rows.filter(function (x) { return x.state === "done" && x.resultId !== "" })
            visible: done.length > 0
            kind: "secondary"; icon: "clock"; text: "照射時間を見積もる"
            onClicked: {
                backend.select("result", done[0].resultId, "single");
            }
        }
        AppButton {   // ③ 見積もり：③ がいまの段の間は強調（ほかのときは副ボタン）
            objectName: "calc.reestimate"
            visible: !root.deg && root.runnable.length > 0 && root.runState === "idle" && !root.anyRunning
            kind: root.phase3 === "now" ? "primary" : "secondary"
            text: root.estimated ? "見積もり直す" : "見積もる"; keys: root.wide ? ["Ctrl", "E"] : []
            onClicked: backend.run.estimate(root.ids(root.runnable))
        }
        AppButton {   // 複数のバッチを順に流したいときだけ使う
            objectName: "calc.addToSequence"
            visible: root.runnable.length > 0
            kind: "quiet"; icon: root.allPlaced ? "" : "plus"
            text: root.allPlaced ? "シーケンスを見る" : "シーケンスに足す"
            onClicked: root.addToSequence()
        }
        AppButton {
            objectName: "calc.primary"
            visible: root.plan.kind !== "none"
            enabled: root.plan.kind !== "wait" && root.plan.enabled !== false
            kind: root.runIsPrimary ? "primary" : "secondary"
            icon: root.plan.kind === "run" ? "play" : ""
            text: root.plan.text
            keys: root.wide && root.plan.kind === "run" ? ["Ctrl", "Enter"] : []
            onClicked: root.primaryClicked()
        }
    }
}
