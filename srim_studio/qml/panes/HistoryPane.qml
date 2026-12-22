import QtQuick
import QtQuick.Templates as T
import Theme
import components

// 左：実行の履歴（どのモードでも同じ）。1 行＝1 回の実行（シーケンスを「すべて実行」した 1 回、またはバッチ 1 つだけの実行）。
// ▸ で開くと中のバッチ。準備では行のホバーで「この条件で新しいシーケンス」、分析ではバッチを押すとその結果がタブで開く
// （Ctrl・Shift を押しながらで、比べる結果に足す）。分析では、どの実行にも属さない結果（取り込んだフォルダ）も下に並ぶ。
Rectangle {
    id: pane
    objectName: "history"
    property bool analysis: false
    property var openIds: ({})
    signal resultChosen(string id, int modifiers)
    signal paletteRequested()
    color: Theme.bg

    readonly property var runs: backend.seq.history
    readonly property var loose: pane.analysis ? backend.seq.looseResults : []
    function holdsSelection(r) {
        if (!pane.analysis) return false;
        for (var i = 0; i < r.batches.length; i++) if (r.batches[i].resultId !== "" && backend.selection.indexOf(r.batches[i].resultId) >= 0) return true;
        return false;
    }
    function isOpen(r) { return pane.openIds[r.id] !== undefined ? pane.openIds[r.id] : (r.state === "running" || pane.holdsSelection(r)) }
    function toggle(r) { var o = Object.assign({}, pane.openIds); o[r.id] = !pane.isOpen(r); pane.openIds = o }
    function focusSearch() { search.forceActiveFocus() }

    Item {
        width: parent.width; height: 48
        Glyph { x: 16; anchors.verticalCenter: parent.verticalCenter; name: "history"; color: Theme.text }
        UiText { x: 40; anchors.verticalCenter: parent.verticalCenter; text: i18n.t1("shell.history.title"); role: "bodyStrong" }
        AppButton {
            objectName: "collapseButton"
            anchors.right: parent.right; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter
            kind: "quiet"; compact: true; icon: "sidebar"; keys: ["Ctrl", "B"]
            onClicked: backend.leftCollapsed = true
        }
    }
    SearchField {
        id: search
        objectName: "historySearch"
        x: 12; y: 48; width: parent.width - 24
        placeholder: i18n.t1("shell.history.search")
        onTextEdited: (t) => backend.seq.setHistorySearch(t)
    }

    Flickable {
        id: fl
        x: 8; y: 92
        width: parent.width - 16
        height: parent.height - y - 48
        contentHeight: col.height + 8
        clip: true
        T.ScrollBar.vertical: AppScrollBar { id: histBar }
        boundsBehavior: Flickable.StopAtBounds
        Column {
            id: col
            width: fl.width - (histBar.visible ? histBar.width : 0)     // バーが出たら行の右端（ホバーの「複製」）にかけない
            spacing: 2
            UiText {
                visible: pane.runs.length === 0 && pane.loose.length === 0
                width: parent.width; wrapMode: Text.Wrap
                topPadding: 8; leftPadding: 8; rightPadding: 8
                text: i18n.t1("shell.history.empty")
                role: "caption"; muted: true
            }
            Repeater {
                model: pane.runs
                Column {
                    id: blk
                    required property var modelData
                    required property int index
                    readonly property bool open: pane.isOpen(modelData)
                    width: col.width
                    spacing: 2
                    GroupHeader {
                        objectName: "historyGroup"
                        visible: blk.index === 0 || pane.runs[blk.index - 1].group !== blk.modelData.group
                        text: blk.modelData.group
                        width: parent.width
                    }
                    Rectangle {
                        id: runRow
                        objectName: "run." + blk.modelData.id
                        width: parent.width
                        height: 52
                        radius: Theme.radiusS
                        color: rh.hovered ? Theme.hover : (blk.modelData.state === "running" ? Theme.alpha(Theme.text, 0.035) : "transparent")
                        HoverHandler { id: rh }
                        TapHandler { onTapped: pane.toggle(blk.modelData) }
                        Icon { x: 6; y: 10; width: 14; height: 14; name: blk.open ? "chevronDown" : "chevronRight" }
                        MixedText { x: 26; y: 7; text: blk.modelData.title; medium: true; maxWidth: parent.width - 26 - 52 }
                        UiText { visible: !rh.hovered; anchors.right: parent.right; anchors.rightMargin: 10; y: 9; text: blk.modelData.time; role: "caption"; muted: true; numeric: true }
                        Row {
                            x: 26; y: 30
                            spacing: 8
                            BusyMark {         // 計算中の印（ステータスバー・タブと同じ形）
                                objectName: "runBusy"
                                active: blk.modelData.state === "running"
                                visible: active
                                size: 11
                                anchors.verticalCenter: parent.verticalCenter
                            }
                            MixedText { text: i18n.tn("shell.count_batches", blk.modelData.count, {}); role: "caption"; muted: true }
                            MixedText {
                                objectName: "runState"
                                text: blk.modelData.stateText
                                role: "caption"
                                color: blk.modelData.state === "running" ? Theme.accent : blk.modelData.danger ? Theme.danger : Theme.textMuted
                                medium: blk.modelData.state === "running"
                            }
                        }
                        Row {
                            visible: blk.modelData.state === "running" && !rh.hovered
                            anchors.right: parent.right; anchors.rightMargin: 10; y: 32
                            spacing: 6
                            // 進み具合は backend.run から直接（一覧は実行中の更新のたびに作り直さない）
                            readonly property int doneCount: blk.modelData.batches.filter(function (x) { return x.state === "done" }).length
                            ProgressBar { width: 40; value: Math.min(1, (parent.doneCount + backend.run.progress) / Math.max(1, blk.modelData.count)); anchors.verticalCenter: parent.verticalCenter
                                          indeterminate: value <= 0.001; moving: true }
                            MixedText { visible: backend.run.remainingSec >= 0; text: backend.run.remainingText; role: "caption" }
                        }
                        // ホバー：右上に「複製」（この条件で新しいシーケンス）／待ち・実行中は「止める」
                        AppButton {
                            objectName: "runAction"
                            visible: rh.hovered
                            anchors.right: parent.right; anchors.rightMargin: 4; y: 3
                            height: 24
                            kind: "quiet"; compact: true
                            text: blk.modelData.state === "queued" || blk.modelData.state === "running" ? i18n.t1("shell.history.stop") : i18n.t1("shell.history.duplicate")
                            onClicked: {
                                if (blk.modelData.state === "queued" || blk.modelData.state === "running") backend.seq.cancelRun(blk.modelData.id);
                                else backend.seq.sequenceFromRun(blk.modelData.id);
                            }
                        }
                    }
                    Repeater {
                        model: blk.open ? blk.modelData.batches : []
                        Rectangle {
                            id: br
                            required property var modelData
                            objectName: "runBatch." + modelData.id
                            readonly property bool sel: pane.analysis ? backend.selection.indexOf(modelData.resultId) >= 0 && modelData.resultId !== ""
                                                                      : false
                            width: blk.width
                            height: 32
                            radius: Theme.radiusS
                            color: sel ? Theme.selection : (bh.hovered && modelData.resultId !== "" ? Theme.hover : "transparent")
                            Rectangle { x: 13; width: 1; height: parent.height; color: Theme.line }
                            MixedText { x: 26; anchors.verticalCenter: parent.verticalCenter; text: br.modelData.title; role: "caption"; medium: br.sel; maxWidth: parent.width - 26 - 64 }
                            MixedText {
                                anchors.right: parent.right; anchors.rightMargin: 10; anchors.verticalCenter: parent.verticalCenter
                                text: br.modelData.stateLabel; role: "caption"
                                color: br.modelData.state === "running" ? Theme.accent : br.modelData.state === "failed" ? Theme.danger : Theme.textMuted
                            }
                            HoverHandler { id: bh }
                            MouseArea {
                                anchors.fill: parent
                                onClicked: (mouse) => { if (br.modelData.resultId !== "") pane.resultChosen(br.modelData.resultId, mouse.modifiers) }
                            }
                        }
                    }
                }
            }
            GroupHeader { visible: pane.loose.length > 0; text: i18n.t1("shell.history.imported"); width: parent.width }
            Repeater {
                model: pane.loose
                Rectangle {
                    id: lr
                    required property var modelData
                    objectName: "looseResult." + modelData.id
                    readonly property bool sel: backend.selection.indexOf(modelData.id) >= 0
                    width: col.width
                    height: 44
                    radius: Theme.radiusS
                    color: sel ? Theme.selection : (lh.hovered ? Theme.hover : "transparent")
                    MixedText { x: 12; y: 5; text: lr.modelData.title; role: "caption"; medium: true; maxWidth: parent.width - 24 }
                    MixedText { x: 12; y: 24; text: lr.modelData.subtitle; role: "caption"; muted: true; maxWidth: parent.width - 24 }
                    HoverHandler { id: lh }
                    MouseArea {
                        anchors.fill: parent
                        onClicked: (mouse) => pane.resultChosen(lr.modelData.id, mouse.modifiers)
                    }
                }
            }
        }
    }

    Rectangle { y: parent.height - 48; width: parent.width; height: 1; color: Theme.line }
    AppButton {
        objectName: "newSequenceButton"
        x: 8; y: parent.height - 40
        kind: "quiet"; compact: true; icon: "plus"
        text: i18n.t1("shell.history.new_sequence"); keys: ["Ctrl", "N"]
        onClicked: backend.newSequence()
    }
}
