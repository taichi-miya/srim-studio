import QtQuick
import Theme
import components

// 見積もりの窓（R41。docs/design/ia_v2.md §12.5）。見積もりが始まると（どこから始めても：3 計算の「見積もる」・Ctrl+E・
// 4 シーケンスの「見積もる」・このPCに合う並列数の「見積もって測る」・チュートリアルの代わりにやる）真ん中に出す。
// 見積もりの間：計算中の印・段の印（EstimateSteps）・進み具合の帯（経過 ÷ 見込み。段が進めば段の分まで）・経過と残りの秒・いまの一言・Tips・「中止」。
// 終わったら：所要・終了予定・並列数・試し撃ちの判定と、次へ運ぶボタン（3 計算は「④ 実行へ」、突き抜けがあれば「③ で飛跡を見る」、
// 4 シーケンスは「③ すべて実行へ」）。失敗は理由と次にすること。「実行」の前の見積もり（終わるとそのまま走る）は、結果を出さずに閉じる。
// 窓の中の印と帯は Theme の Motion の時計で動く（設定の「動き」が「減らす」なら脈打つ）。
// z はチュートリアルの重ね表示（90）より下：吹き出しは窓の上に出て、窓の札（estimateDialog.card）は目印として切り抜ける。
Item {
    id: root
    objectName: "estimateDialog"
    // hidden（出さない）／running（見積もり中）／cancelling（中止しています）／done（終わった）／failed（失敗）／cancelled（中止した）
    property string phase: "hidden"
    property bool forRun: false           // 「実行」の前の見積もり
    property int count: 1                 // 見積もっているバッチの数
    property string subject: ""           // 何を見積もっているか（バッチの名前・N バッチ）
    property var est: ({})                // estimateDone の中身（estimateFor）
    property var verdicts: []             // [{title, ok, text}]：試し撃ちの判定
    property string failText: ""
    property string tourStepId: ""
    readonly property bool shown: phase !== "hidden"
    // チュートリアルの間は窓を小さく（説明と Tips を省き、上に寄せる）：吹き出しが窓の下に収まるように
    readonly property bool compact: backend.tour !== null && backend.tour !== undefined && backend.tour.active === true
    readonly property bool onSequence: backend.step === 3
    readonly property bool anyNg: verdicts.some(function (v) { return !v.ok })
    readonly property var r: backend.run
    signal leadRequested(string target)   // run（④ 実行・③ すべて実行）／preview（③ の飛跡）
    signal settingsRequested()
    visible: shown
    z: 85

    function begin() {
        forRun = backend.seq.estimatingForRun === true;
        count = Math.max(1, r.estimatingCount);
        var inf = backend.inspector;
        subject = backend.step === 2 && inf && inf.kind === "calc" && inf.rows && inf.rows.length === 1 && count === 1
                  ? inf.rows[0].title : i18n.tn("calc.batches", count, {});
        est = ({}); verdicts = []; failText = "";
        tourStepId = backend.tour && backend.tour.active && backend.tour.step ? (backend.tour.step.id || "") : "";
        phase = "running";
    }
    function finish(e) {
        if (forRun) { phase = "hidden"; return }     // そのまま実行へ（窓は閉じ、3 計算の ④ が進み具合を見せる）
        est = e || ({});
        var out = [], per = est.perCalc || [];
        for (var i = 0; i < per.length; i++) {
            var pv = r.previewFor(per[i].id);
            if (pv && pv.verdict !== undefined)
                out.push({ "ok": pv.ok === true, "text": pv.verdict, "title": per.length > 1 ? i18n.t("calc.dlg.batch_n", { n: String(i + 1) }) : "" });
            else if (pv && pv.error)
                out.push({ "ok": false, "text": i18n.t("calc.dlg.track_error", { error: pv.error }), "title": "" });
        }
        verdicts = out;
        phase = "done";
        focusLead.restart();
    }
    function fail(code, msg) {
        if (forRun && phase === "running" && code !== "cancelled") { phase = "failed"; failText = msg; return }
        phase = code === "cancelled" ? "cancelled" : "failed";
        failText = msg;
        focusClose.restart();
    }
    function close() { phase = "hidden" }
    Timer { id: focusLead; interval: 0; onTriggered: leadBtn.forceActiveFocus() }
    Timer { id: focusClose; interval: 0; onTriggered: closeBtn.forceActiveFocus() }
    function lead(target) { phase = "hidden"; leadRequested(target) }
    function clockText(s) { var m = Math.floor(s / 60), x = s % 60; return i18n.t("calc.clock", { m: String(m), s: (x < 10 ? "0" : "") + x }) }
    // 進み具合：経過 ÷ 見込み（最大 0.95）と、段の進み（済みの段・いまの段の半分）の大きいほう
    readonly property real fraction: {
        var st = r.estimateSteps || [], n = st.length, done = 0;
        for (var i = 0; i < n; i++) { if (st[i].state === "done" || st[i].state === "skip") done += 1; else if (st[i].state === "now") done += 0.5 }
        var bySteps = n > 0 ? done / n : 0;
        var byTime = r.estimateExpectSec > 0 ? Math.min(0.95, r.elapsedSec / r.estimateExpectSec) : 0;
        return Math.min(0.97, Math.max(bySteps, byTime));
    }

    Connections {
        target: backend.run
        function onChanged() {
            var s = backend.run.state;
            // 待っていた実行が自動で始めた見積もりは出さない（ほかの画面を覆わない。進み具合はステータスバー）
            if (s === "estimating" && backend.seq.estimatingFromQueue !== true
                && (root.phase === "hidden" || root.phase === "done" || root.phase === "failed" || root.phase === "cancelled")) root.begin();
            else if (s === "running" && root.shown) root.phase = "hidden";        // 実行が始まった（実行の前の見積もり）
        }
        function onEstimateDone(e) { if (root.phase === "running" || root.phase === "cancelling") root.finish(e) }
        function onEstimateFailed(code, m) { if (root.phase === "running" || root.phase === "cancelling") root.fail(code, m) }
    }
    Connections {        // チュートリアルの段が変わったら閉じる（次の段の目印を窓で隠さない）
        target: backend.tour
        ignoreUnknownSignals: true
        function onStepChanged() {
            if (!root.shown || root.phase === "running" || root.phase === "cancelling") return;
            var id = backend.tour.active && backend.tour.step ? (backend.tour.step.id || "") : "";
            if (id !== root.tourStepId) root.close();
        }
    }
    Component.onCompleted: if (backend.run.state === "estimating") begin()

    Shortcut {
        sequence: "Escape"
        enabled: root.shown && root.phase !== "running" && root.phase !== "cancelling"
        onActivated: root.close()
    }
    Rectangle { anchors.fill: parent; color: Theme.scrim }
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; onWheel: (w) => w.accepted = true }
    Shadow { x: card.x; y: card.y; width: card.width; height: card.height; radius: Theme.radiusL; depth: 16; offsetY: 6; strength: Theme.dark ? 0.6 : 0.14 }
    FocusScope {
        id: card
        objectName: "estimateDialog.card"
        width: Math.min(560, root.width - 2 * Theme.space6)
        height: col.implicitHeight + 2 * Theme.space5
        // ふだんは真ん中。チュートリアルの間は上に寄せる（下に吹き出しが入る場所を空ける）
        x: Math.round((root.width - width) / 2)
        y: root.compact ? 72 : Math.round((root.height - height) / 2)
        Accessible.role: Accessible.Dialog
        Accessible.name: i18n.t1("calc.dlg.name")
        Rectangle { anchors.fill: parent; radius: Theme.radiusL; color: Theme.dark ? Theme.surfaceRaised : Theme.surface; border.width: Theme.lineWidth; border.color: Theme.line }
        MouseArea { anchors.fill: parent }
        Column {
            id: col
            x: Theme.space5; y: Theme.space5
            width: parent.width - 2 * Theme.space5
            spacing: Theme.space4

            // ---- 見出し ----
            Row {
                spacing: Theme.space3
                Item {
                    width: 22; height: 28
                    BusyMark {
                        objectName: "estimateDialog.busy"
                        anchors.centerIn: parent
                        size: 20
                        active: root.phase === "running" || root.phase === "cancelling"
                    }
                    Icon {
                        visible: root.phase === "done"
                        anchors.centerIn: parent
                        name: root.anyNg ? "info" : "check"
                        color: root.anyNg ? Theme.danger : Theme.success
                    }
                    Icon {
                        visible: root.phase === "failed" || root.phase === "cancelled"
                        anchors.centerIn: parent
                        name: "info"
                        color: root.phase === "failed" ? Theme.danger : Theme.textMuted
                    }
                }
                Column {
                    spacing: 2
                    UiText {
                        objectName: "estimateDialog.title"
                        text: root.phase === "running" ? (root.forRun ? i18n.t1("calc.dlg.title.running_for_run") : i18n.t1("calc.dlg.title.running"))
                            : root.phase === "cancelling" ? i18n.t1("calc.dlg.title.cancelling")
                            : root.phase === "done" ? (root.anyNg ? i18n.t1("calc.dlg.title.done_ng") : i18n.t1("calc.dlg.title.done"))
                            : root.phase === "failed" ? i18n.t1("calc.dlg.title.failed") : i18n.t1("calc.dlg.title.cancelled")
                        role: "title"
                    }
                    MixedText {
                        text: root.subject
                        role: "caption"; muted: true
                        maxWidth: col.width - 40
                    }
                }
            }

            // ---- 見積もりの間 ----
            Column {
                visible: root.phase === "running" || root.phase === "cancelling"
                width: parent.width
                spacing: Theme.space3
                EstimateSteps {
                    objectName: "calc.estimateSteps"
                    width: parent.width
                    title: i18n.t1("calc.dlg.steps")
                    active: root.phase === "running"
                    steps: backend.run.estimateSteps
                    showBar: false
                }
                ProgressBar {
                    objectName: "estimateDialog.progress"
                    width: parent.width
                    value: root.fraction
                    indeterminate: root.fraction <= 0.001
                    moving: root.phase === "running"
                }
                Item {
                    width: parent.width
                    height: elapsed.implicitHeight
                    UiText {
                        id: elapsed
                        objectName: "calc.elapsed"
                        text: i18n.t("calc.dlg.elapsed", { time: root.clockText(backend.run.elapsedSec) })
                        role: "caption"; numeric: true
                    }
                    UiText {
                        objectName: "estimateDialog.remaining"
                        anchors.right: parent.right
                        text: backend.run.estimateRemainingSec > 0
                              ? i18n.t(backend.run.estimateMeasured ? "calc.dlg.left_measured" : "calc.dlg.left_guess", { time: root.clockText(backend.run.estimateRemainingSec) })
                              : backend.run.estimateRemainingSec === 0 ? i18n.t1("calc.dlg.over") : ""
                        role: "caption"; numeric: true
                        muted: true
                    }
                }
                MixedText {
                    objectName: "estimateDialog.activity"
                    text: backend.run.activity
                    medium: true
                    maxWidth: parent.width
                }
                UiText {
                    visible: !root.compact
                    width: parent.width; wrapMode: Text.Wrap
                    text: i18n.t1(root.forRun ? "calc.dlg.desc_run" : "calc.dlg.desc")
                    role: "caption"; muted: true
                }
                TipsCarousel {
                    objectName: "calc.tips"
                    visible: backend.tips.length > 0 && root.phase === "running" && !root.compact
                    width: parent.width
                    tips: backend.tips
                }
            }

            // ---- 終わった ----
            Column {
                objectName: "estimateDialog.result"
                visible: root.phase === "done"
                width: parent.width
                spacing: Theme.space3
                Row {
                    spacing: Theme.space6
                    Column {
                        spacing: 2
                        UiText { text: root.onSequence ? i18n.t1("calc.dlg.dur_after") : i18n.t1("calc.dur.alone"); role: "caption"; muted: true }
                        UiText { objectName: "estimateDialog.total"; text: root.est.totalText || "—"; role: "heading" }
                    }
                    Column {
                        spacing: 2
                        UiText { text: i18n.t1("calc.finish_now"); role: "caption"; muted: true }
                        UiText { text: root.est.finishAtText || "—"; role: "heading"; numeric: true }
                    }
                    Column {
                        visible: backend.run.concurrency > 0 && !root.onSequence
                        spacing: 2
                        UiText { text: i18n.t1("calc.task2.title"); role: "caption"; muted: true }
                        UiText { text: i18n.tn("calc.dlg.conc_value", backend.run.concurrency, {}); role: "heading" }
                    }
                }
                Repeater {
                    model: root.verdicts
                    Row {
                        required property var modelData
                        spacing: Theme.space2
                        width: col.width
                        Icon { name: modelData.ok ? "check" : "info"; color: modelData.ok ? Theme.success : Theme.danger; y: 1 }
                        UiText {
                            objectName: "estimateDialog.verdict"
                            width: parent.width - 24
                            wrapMode: Text.Wrap
                            text: modelData.title !== "" ? i18n.t("calc.dlg.verdict", { title: modelData.title, text: modelData.text }) : modelData.text
                            color: modelData.ok ? Theme.text : Theme.danger
                        }
                    }
                }
                UiText {
                    width: parent.width; wrapMode: Text.Wrap
                    text: root.anyNg ? i18n.t1("calc.dlg.next_ng")
                        : root.onSequence ? i18n.t1("calc.dlg.next_seq")
                        : i18n.t1("calc.dlg.next_run")
                    role: "caption"; muted: true
                }
            }

            // ---- 失敗・中止 ----
            Column {
                visible: root.phase === "failed" || root.phase === "cancelled"
                width: parent.width
                spacing: Theme.space2
                UiText {
                    objectName: "estimateDialog.error"
                    visible: root.phase === "failed"
                    width: parent.width; wrapMode: Text.Wrap
                    text: root.failText
                    color: root.phase === "failed" ? Theme.danger : Theme.text
                }
                UiText {
                    width: parent.width; wrapMode: Text.Wrap
                    text: root.phase === "cancelled" ? i18n.t1("calc.dlg.hint_cancelled")
                        : i18n.t1("calc.dlg.hint_failed")
                    role: "caption"; muted: true
                }
            }

            // ---- ボタン（右寄せ。中止は危険色で、主ボタンと並べない）----
            Item {
                width: parent.width
                height: Theme.fieldHeight + 4
                AppButton {
                    objectName: "estimateDialog.cancel"
                    visible: root.phase === "running" || root.phase === "cancelling"
                    anchors.right: parent.right
                    kind: "danger"
                    enabled: root.phase === "running"
                    text: root.phase === "cancelling" ? i18n.t1("calc.dlg.cancelling") : i18n.t1("calc.dlg.cancel")
                    onClicked: { root.phase = "cancelling"; backend.run.cancel() }
                }
                Row {
                    visible: !(root.phase === "running" || root.phase === "cancelling")
                    anchors.right: parent.right
                    spacing: Theme.space2
                    AppButton {
                        objectName: "estimateDialog.settings"
                        visible: root.phase === "failed"
                        kind: "secondary"; text: i18n.t1("calc.dlg.settings")
                        onClicked: { root.close(); root.settingsRequested() }
                    }
                    AppButton {
                        id: closeBtn
                        objectName: "estimateDialog.close"
                        kind: root.phase === "done" ? "quiet" : "primary"
                        text: i18n.t1("calc.dlg.close"); keys: ["Esc"]
                        onClicked: root.close()
                    }
                    AppButton {
                        id: leadBtn
                        objectName: "estimateDialog.lead"
                        visible: root.phase === "done"
                        kind: "primary"
                        text: root.anyNg ? i18n.t1("calc.dlg.lead.preview") : root.onSequence ? i18n.t1("calc.dlg.lead.seq") : i18n.t1("calc.dlg.lead.run")
                        keys: ["Enter"]
                        onClicked: root.lead(root.anyNg ? "preview" : "run")
                    }
                }
            }
        }
    }
}
