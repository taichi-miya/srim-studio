import QtQuick
import Theme
import components

// 下端のステータスバー。左：SRIM の状態（押すと設定）と、いま何をしているかの一言（計算中の印つき）。
// 右：「見積もり → 待ち → 実行」の模式図（いまどこにいるかを青で。チュートリアルを見ての修正点 26：「未見積もり N 件」は
// 止まった列に見えたので外した）、「並列数」、その時だけの項目、「残り」（秒まで）「終了予定」はいつも同じ場所。
// 実行中だけ右端に「中止」（1 回目で 4 秒だけ確認の文言、もう一度押すと止める）。
Item {
    id: root
    height: Theme.statusBarHeight
    signal settingsRequested()

    readonly property var run: backend.run
    readonly property var deg: backend.degraders.run          // ディグレーダーの計算（種類ごとのジョブ）は別の窓口で走る
    readonly property bool degBusy: deg.state === "running"
    readonly property bool estimating: run.state === "estimating"
    readonly property bool busy: run.state === "running" || degBusy
    readonly property bool cancelable: run.state === "running" || run.state === "estimating" || degBusy
    property bool armed: false
    readonly property var estimate: backend.currentKind === "calc" && backend.selection.length > 0 && run.state === "idle"
                                    ? run.estimateFor(backend.selection, backend.workers) : null
    readonly property bool showEstimate: estimate !== null && estimate.totalMinutes >= 0
    // 待ち：シーケンスで後ろに並んだバッチ（待ちの実行・いまの実行の残り）と、いまの Runner の中の待ちのバッチ
    readonly property int waiting: {
        var h = backend.seq.history, n = run.waitingCount;
        for (var i = 0; i < h.length; i++) {
            if (h[i].state === "queued") n += h[i].count;
            else if (h[i].state === "running") n += h[i].batches.filter(function (x) { return x.state === "pending" }).length;
        }
        return n;
    }
    readonly property int remainingSec: degBusy ? (deg.remainingSec !== undefined ? deg.remainingSec : -1) : run.remainingSec
    readonly property string remainingText: degBusy ? (deg.remainingText || "—") : run.remainingText
    function clock(sec) { var d = new Date(Date.now() + sec * 1000); return (d.getHours() < 10 ? "0" : "") + d.getHours() + ":" + (d.getMinutes() < 10 ? "0" : "") + d.getMinutes() }

    onCancelableChanged: armed = false
    Timer { id: disarm; interval: 4000; onTriggered: root.armed = false }

    StatusBar {
        id: bar
        anchors.fill: parent
        srimOk: backend.srimOk
        srimText: backend.srimOk ? i18n.t1("shell.status.srim_detected") : backend.srimText

        lead: [
            BusyMark { objectName: "statusBusy"; active: root.busy || root.estimating; visible: active; anchors.verticalCenter: parent ? parent.verticalCenter : undefined },
            MixedText {
                objectName: "statusActivity"
                anchors.verticalCenter: parent ? parent.verticalCenter : undefined
                text: root.run.activity
                role: "caption"
                medium: root.busy || root.estimating
                muted: !(root.busy || root.estimating)
                maxWidth: Math.max(60, bar.leadRoom - 20)
            }
        ]

        // 見積もり → 待ち → 実行（いまの段だけ青く塗る。数は 0 なら出さない）
        Row {
            id: pipe
            objectName: "statusPipeline"
            spacing: 6
            anchors.verticalCenter: parent ? parent.verticalCenter : undefined
            readonly property var stations: [
                { "key": "estimate", "label": root.estimating ? i18n.t1("shell.status.estimating") : i18n.t1("shell.status.estimate"), "on": root.estimating, "count": root.estimating ? root.run.estimatingCount : 0 },
                { "key": "wait", "label": i18n.t1("shell.status.queued"), "on": root.waiting > 0, "count": root.waiting },
                { "key": "run", "label": root.busy ? i18n.t1("shell.status.running") : i18n.t1("shell.status.run"), "on": root.busy, "count": root.degBusy ? 1 : root.run.runningCount }
            ]
            Repeater {
                model: pipe.stations
                Row {
                    required property var modelData
                    required property int index
                    objectName: "statusPipeline." + modelData.key
                    spacing: 5
                    anchors.verticalCenter: parent.verticalCenter
                    Rectangle {
                        visible: index > 0
                        width: 14; height: 1
                        anchors.verticalCenter: parent.verticalCenter
                        color: modelData.on ? Theme.signal : Theme.line
                    }
                    Item {
                        width: 10; height: 10
                        anchors.verticalCenter: parent.verticalCenter
                        Rectangle {
                            anchors.fill: parent; radius: 5
                            visible: !(modelData.on && modelData.key !== "wait")
                            color: modelData.on ? Theme.signal : "transparent"
                            border.width: modelData.on ? 0 : 1
                            border.color: Theme.textMuted
                        }
                        BusyMark { anchors.centerIn: parent; size: 10; active: modelData.on && modelData.key !== "wait"; visible: active }
                    }
                    UiText {
                        anchors.verticalCenter: parent.verticalCenter
                        text: modelData.label + (modelData.count > 0 ? " " + modelData.count : "")
                        role: "caption"
                        medium: modelData.on
                        color: modelData.on ? Theme.signal : Theme.textMuted
                    }
                }
            }
        }
        StatusItem {
            objectName: "statusConcurrency"
            label: i18n.t1("shell.status.parallel")
            MixedText {
                text: root.run.concurrency > 0 ? root.run.concurrency + " / " + backend.workers
                                               : i18n.t("shell.status.parallel_max", {"n": backend.workers})
                role: "caption"; medium: true
            }
        }
        StatusItem {   // 自己確認で描画の停止を自動で切ったときだけ（設定はオンのまま）
            objectName: "statusNoDraw"
            visible: backend.noDraw.state === "failed"
            label: i18n.t1("shell.status.nodraw")
            MixedText { text: i18n.t1("shell.status.nodraw_off"); role: "caption"; medium: true; formulas: false; color: Theme.danger }
        }
        StatusItem {
            id: runItem
            objectName: "statusRunning"
            visible: root.busy
            label: root.run.checking ? i18n.t1("shell.status.checking") : ""          // 「実行中」は左の模式図が言う
            readonly property real progress: root.degBusy ? root.deg.progress : root.run.progress
            readonly property var seqRun: { var h = backend.seq.history; for (var i = 0; i < h.length; i++) if (h[i].state === "running") return h[i]; return null }
            MixedText {
                visible: !root.run.checking
                text: runItem.seqRun !== null ? runItem.seqRun.title + " " + runItem.seqRun.progressText
                      : root.degBusy ? i18n.tn("shell.status.degrader_jobs", root.deg.jobs.length, {})
                      : i18n.tn("shell.count_items", root.run.runningCount, {})
                role: "caption"; medium: true
                maxWidth: 220
            }
            ProgressBar {
                objectName: "statusProgress"
                width: 64; value: runItem.progress; anchors.verticalCenter: parent.verticalCenter
                indeterminate: root.busy && (runItem.progress <= 0.001 || root.remainingText === "—")
                moving: root.busy
            }
        }
        StatusItem {
            objectName: "statusEstimate"
            label: i18n.t1("shell.status.estimate")
            visible: root.showEstimate && !root.busy
            MixedText { text: i18n.tn("shell.count_items", backend.selection.length, {}); role: "caption" }
            MixedText { text: root.estimate ? root.estimate.totalText : ""; role: "caption"; medium: true }
        }
        StatusItem {
            objectName: "statusRemaining"
            label: i18n.t1("shell.status.remaining")
            visible: root.busy
            Item {          // 秒が変わっても幅が揺れないよう、いちばん長い形（「59 分 59 秒」）の幅を取っておく
                width: Math.max(remainText.implicitWidth, remainMeasure.implicitWidth)
                height: remainText.height
                MixedText { id: remainMeasure; visible: false; text: i18n.t1("shell.status.remaining_widest"); role: "caption"; medium: true }
                MixedText {
                    id: remainText
                    objectName: "statusRemainingText"
                    anchors.right: parent.right
                    text: root.remainingText
                    role: "caption"; medium: true
                }
            }
        }
        StatusItem {
            objectName: "statusFinish"
            label: i18n.t1("shell.status.finish")
            value: !root.busy ? "—" : root.degBusy ? (root.remainingSec >= 0 ? root.clock(root.remainingSec) : "—") : root.run.finishAllText
            accent: root.busy
        }
        AppButton {   // 中止は主ボタンから離し、危険色で
            objectName: "statusCancel"
            visible: root.cancelable
            kind: "danger"
            compact: true
            height: 24
            text: root.armed ? i18n.t1("shell.status.cancel_confirm") : i18n.t1("shell.status.cancel")
            anchors.verticalCenter: parent ? parent.verticalCenter : undefined
            onClicked: {
                if (root.armed) { root.armed = false; disarm.stop(); if (root.degBusy) backend.degraders.cancel(); else backend.run.cancel() }
                else { root.armed = true; disarm.restart() }
            }
        }
    }

    MouseArea {   // 左の SRIM の状態を押すと設定
        objectName: "statusSrim"
        x: 0; y: 0
        width: bar.srimWidth; height: parent.height
        cursorShape: Qt.PointingHandCursor
        onClicked: root.settingsRequested()
    }
}
