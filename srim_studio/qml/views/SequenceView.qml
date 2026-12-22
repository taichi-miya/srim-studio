import QtQuick
import QtQuick.Templates as T
import QtQuick.Window
import Theme
import components

// 準備 4 シーケンス（中央の下）。R41（docs/design/ia_v2.md §12.5）：見出し → やることの 3 段
//   ① 並べる（表：グループの見出し＋バッチの行、右端に時間の帯・グループを足す・未配置のバッチ）
//   ② 見積もる（未見積もりのバッチ。進み具合は真ん中の見積もりの窓）→ ③ すべて実行（合計・所要・開始・終了予定、実行中の進み具合）。
// 強調するボタンは 1 つ（どちらも下端の帯）：未見積もりがあれば「N 件を見積もる」、無ければ「N バッチをすべて実行」。
// 実行はキュー（上から 1 バッチずつ、バッチの中は並列数の分だけ同時）。並べ替えは行の ↑↓ か Alt+↑／↓、まとめるのは Ctrl+G。
Item {
    id: root
    objectName: "sequenceView"
    readonly property var info: backend.seq.info
    readonly property bool ok: info !== undefined && info !== null && info.id !== undefined
    readonly property var sel: backend.currentKind === "calc" ? backend.selection : []
    readonly property bool busy: ok && (info.running || info.queued)
    readonly property real t0: ok && info.t0 !== null && info.t0 !== undefined ? info.t0 : 0
    readonly property real t1: ok && info.t1 !== null && info.t1 !== undefined ? info.t1 : 0
    // 幅が狭い（インスペクターを開いた 1440 や 1280 の窓）ときは、時間の帯・モード・時刻の列を省いてバッチ名を残す
    readonly property bool narrow: content.width < 1000
    readonly property int bandW: content.width >= 1000 ? 240 : 0
    readonly property int modeW: narrow ? 0 : 112
    readonly property int timeW: narrow ? 0 : 104
    property bool editingTitle: false
    property string editingGroup: ""
    readonly property var cols: [
        { "id": "batch", "t": i18n.t1("sequence.col.batch"), "w": 0 }, { "t": i18n.t1("sequence.col.mode"), "w": modeW },
        { "t": i18n.t1("sequence.col.ions"), "w": 80, "num": true },
        { "t": i18n.t1("sequence.col.parallel"), "w": 60, "num": true }, { "t": i18n.t1("sequence.col.duration"), "w": 96, "num": true },
        { "t": i18n.t1("sequence.col.time"), "w": timeW, "num": true },
        { "t": i18n.t1("sequence.col.state"), "w": 92 }
    ]
    readonly property int fixedW: 28 + 28 + modeW + 80 + 60 + 96 + timeW + 92 + bandW + 12
    function startRename() { editingTitle = true; titleField.forceActiveFocus() }
    Connections {
        target: root.Window.window
        ignoreUnknownSignals: true
        function onRenameRequested() { root.startRename() }
    }
    function thousands(n) { return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",") }
    function xOf(t) { return t1 > t0 ? (t - t0) / (t1 - t0) * (bandW - 16) + 8 : 8 }
    readonly property var ticks: {
        if (!(t1 > t0)) return [];
        var span = t1 - t0, stepS = span > 6 * 3600 ? 7200 : span > 3 * 3600 ? 3600 : span > 3600 ? 1800 : span > 1200 ? 600 : 300;
        var out = [], s = Math.ceil(t0 / stepS) * stepS;
        for (var t = s; t <= t1 && out.length < 6; t += stepS) out.push(t);
        return out;
    }
    function clock(t) { var d = new Date(t * 1000); return ("0" + d.getHours()).slice(-2) + ":" + ("0" + d.getMinutes()).slice(-2) }
    function stateColor(s) { return s === "running" ? Theme.accent : s === "failed" ? Theme.danger : s === "done" ? Theme.success : Theme.textMuted }

    // ---- 段の状態（components/TaskStep.qml の phase。R41）：いまの段は 1 つ ----
    readonly property bool estBusy: backend.run.state === "estimating"
    readonly property string phase1: !ok ? "todo" : info.batchCount > 0 ? "done" : "now"
    readonly property string phase2: !ok || info.batchCount === 0 ? "todo"
                                   : estBusy ? "busy"
                                   : info.todoCount === 0 ? "done"
                                   : info.missing.length > 0 ? "now" : "done"
    readonly property string phase3: !ok || info.batchCount === 0 ? "todo"
                                   : busy ? "busy"
                                   : info.todoCount === 0 ? "done"
                                   : phase2 === "done" ? "now" : "todo"
    // 見積もりの窓の「③ すべて実行へ」：③ が見える所まで回して、一度だけ淡く光らせる
    function leadToTarget(t) {
        content.forceLayout();
        var it = task3;
        var y = it.mapToItem(flick.contentItem, 0, 0).y - Theme.space3;
        var target = Math.max(0, Math.min(y, flick.contentHeight - flick.height));
        if (!(backend.tour && backend.tour.active)) {
            if (Theme.reduceMotion) flick.contentY = target;
            else { scrollAnim.to = target; scrollAnim.restart() }
        }
        it.flash();
    }
    NumberAnimation { id: scrollAnim; target: flick; property: "contentY"; duration: Theme.durMid; easing.type: Theme.easing }

    UiText {
        visible: !root.ok
        x: Theme.space6; y: Theme.space6
        muted: true
        text: i18n.t1("sequence.none")
    }

    Flickable {
        id: flick
        visible: root.ok
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: bar.top
        contentWidth: width
        contentHeight: content.height + Theme.space6 * 2
        clip: true
        T.ScrollBar.vertical: AppScrollBar {}
        boundsBehavior: Flickable.StopAtBounds
        Column {
            id: content
            x: Theme.space6; y: Theme.space4
            width: parent.width - 2 * Theme.space6
            spacing: Theme.space4

            // 見出し・主ボタン
            Item {
                width: parent.width
                height: 40
                Row {
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 12
                    MixedText {
                        objectName: "seq.title"
                        visible: !root.editingTitle
                        anchors.verticalCenter: parent.verticalCenter
                        text: root.ok ? root.info.title : ""
                        role: "heading"
                        maxWidth: content.width - renameBtn.width - (seqTag.visible ? seqTag.width : 0) - 64
                        MouseArea { anchors.fill: parent; onDoubleClicked: root.startRename() }
                    }
                    TextField {
                        id: titleField
                        objectName: "seq.titleField"
                        visible: root.editingTitle
                        anchors.verticalCenter: parent.verticalCenter
                        width: 320
                        value: root.ok ? root.info.title : ""
                        onEdited: (t) => backend.seq.rename(root.info.id, t)
                        onAccepted: root.editingTitle = false
                        onBlurred: root.editingTitle = false
                    }
                    AppButton {
                        id: renameBtn
                        objectName: "seq.rename"
                        visible: !root.editingTitle
                        anchors.verticalCenter: parent.verticalCenter
                        kind: "quiet"; compact: true; text: i18n.t1("sequence.rename"); keys: ["F2"]
                        onClicked: root.startRename()
                    }
                    Tag {
                        id: seqTag
                        visible: !root.narrow
                        anchors.verticalCenter: parent.verticalCenter
                        text: root.ok ? i18n.t("sequence.tag", { batches: i18n.tn("sequence.count.batches", root.info.batchCount, {}), groups: i18n.tn("sequence.count.groups", root.info.groupCount, {}) }) : ""
                    }
                }
            }

            // ---- ① 並べる ----
            TaskStep {
                id: task1
                objectName: "seq.task1"
                number: 1
                title: i18n.t1("sequence.task1.title")
                purpose: i18n.t1("sequence.task1.purpose")
                phase: root.phase1
                statusText: root.ok && root.info.unplaced.length > 0 ? i18n.t("sequence.task1.unplaced", { n: root.info.unplaced.length }) : ""
                // 表
                Column {
                    id: table
                    objectName: "seq.table"
                    width: parent.width
                    spacing: 0
                    Rectangle {
                        width: parent.width; height: 32; radius: Theme.radiusS; color: Theme.surfaceRaised
                        Row {
                            x: 56; anchors.verticalCenter: parent.verticalCenter
                            Repeater {
                                model: root.cols
                                Item {
                                    required property var modelData
                                    width: modelData.w > 0 ? modelData.w : (modelData.id === "batch" ? table.width - root.fixedW : 0)
                                    visible: width > 0
                                    height: 18
                                    UiText {
                                        anchors.right: parent.modelData.num ? parent.right : undefined
                                        anchors.rightMargin: 12
                                        text: parent.modelData.t; role: "caption"; muted: true
                                    }
                                }
                            }
                        }
                        Repeater {   // 時計の軸
                            model: root.bandW > 0 ? root.ticks : []
                            UiText {
                                required property var modelData
                                x: table.width - root.bandW + root.xOf(modelData) - width / 2
                                anchors.verticalCenter: parent.verticalCenter
                                text: root.clock(modelData); role: "caption"; muted: true; numeric: true
                            }
                        }
                    }
                    Repeater {
                        model: root.ok ? root.info.groups : []
                        Column {
                            id: grp
                            required property var modelData
                            required property int index
                            width: table.width
                            // グループの見出し
                            Item {
                                objectName: "seq.group." + grp.index
                                width: parent.width; height: 36
                                HoverHandler { id: gh }
                                AppButton {
                                    x: 4; anchors.verticalCenter: parent.verticalCenter; width: 24
                                    kind: "quiet"; compact: true; icon: grp.modelData.collapsed ? "chevronRight" : "chevronDown"
                                    onClicked: backend.seq.setCollapsed(grp.modelData.id, !grp.modelData.collapsed)
                                }
                                Row {
                                    x: 36; anchors.verticalCenter: parent.verticalCenter
                                    spacing: 10
                                    MixedText {
                                        objectName: "seq.groupTitle." + grp.index
                                        visible: root.editingGroup !== grp.modelData.id
                                        text: grp.modelData.title; role: "bodyStrong"
                                        MouseArea { anchors.fill: parent; onDoubleClicked: { root.editingGroup = grp.modelData.id; gField.forceActiveFocus() } }
                                    }
                                    TextField {
                                        id: gField
                                        objectName: "seq.groupField." + grp.index
                                        visible: root.editingGroup === grp.modelData.id
                                        width: 220
                                        value: grp.modelData.title
                                        onEdited: (t) => backend.seq.renameGroup(grp.modelData.id, t)
                                        onAccepted: root.editingGroup = ""
                                        onBlurred: root.editingGroup = ""
                                    }
                                    UiText { text: i18n.t1("sequence.group.in_order"); role: "caption"; muted: true; anchors.verticalCenter: parent.verticalCenter }
                                    UiText { text: i18n.tn("sequence.count.batches", grp.modelData.count, {}); role: "caption"; muted: true; anchors.verticalCenter: parent.verticalCenter }
                                    UiText { text: grp.modelData.durText; role: "caption"; muted: true; anchors.verticalCenter: parent.verticalCenter }
                                    Item {
                                        objectName: "seq.onFailure." + grp.index
                                        width: fl.implicitWidth + 12; height: 22
                                        anchors.verticalCenter: parent.verticalCenter
                                        Rectangle { anchors.fill: parent; radius: Theme.radiusXS; color: fh.hovered ? Theme.hover : "transparent" }
                                        UiText {
                                            id: fl
                                            anchors.centerIn: parent
                                            text: grp.modelData.onFailure === "stop" ? i18n.t1("sequence.group.on_failure_stop") : i18n.t1("sequence.group.on_failure_continue")
                                            role: "caption"; color: grp.modelData.onFailure === "stop" ? Theme.danger : Theme.textMuted
                                        }
                                        HoverHandler { id: fh }
                                        TapHandler { onTapped: backend.seq.setOnFailure(grp.modelData.id, grp.modelData.onFailure === "stop" ? "continue" : "stop") }
                                    }
                                }
                                Row {
                                    visible: gh.hovered && !root.busy
                                    anchors.right: parent.right; anchors.rightMargin: 4; anchors.verticalCenter: parent.verticalCenter
                                    AppButton { kind: "quiet"; compact: true; icon: "chevronUp"; width: 28; onClicked: backend.seq.moveGroup(grp.modelData.id, -1) }
                                    AppButton { kind: "quiet"; compact: true; icon: "chevronDown"; width: 28; onClicked: backend.seq.moveGroup(grp.modelData.id, 1) }
                                }
                            }
                            Repeater {
                                model: grp.modelData.collapsed ? [] : grp.modelData.rows
                                Rectangle {
                                    id: row
                                    required property var modelData
                                    readonly property bool on: root.sel.indexOf(modelData.id) >= 0
                                    objectName: "seq.row." + modelData.id
                                    width: table.width; height: 36
                                    radius: Theme.radiusS
                                    color: on ? Theme.selection : (rh.hovered ? Theme.hover : "transparent")
                                    Rectangle { visible: !row.on; x: 48; y: parent.height - 1; width: parent.width - 48; height: 1; color: Theme.line }
                                    HoverHandler { id: rh }
                                    MouseArea {
                                        anchors.fill: parent
                                        onClicked: (mouse) => backend.select("calc", row.modelData.id,
                                            (mouse.modifiers & Qt.ControlModifier) ? "toggle" : (mouse.modifiers & Qt.ShiftModifier) ? "range" : "single")
                                    }
                                    Column {   // 並べ替え（↑↓）。Alt+↑／↓ でも動く
                                        visible: rh.hovered && !root.busy
                                        x: 2; anchors.verticalCenter: parent.verticalCenter
                                        Icon { objectName: "seq.up." + row.modelData.id; name: "chevronUp"; width: 14; height: 14; TapHandler { onTapped: backend.seq.moveBatch(row.modelData.id, -1) } }
                                        Icon { objectName: "seq.down." + row.modelData.id; name: "chevronDown"; width: 14; height: 14; TapHandler { onTapped: backend.seq.moveBatch(row.modelData.id, 1) } }
                                    }
                                    Glyph { visible: !(rh.hovered && !root.busy); x: 4; anchors.verticalCenter: parent.verticalCenter; name: "grip" }
                                    UiText { x: 28; anchors.verticalCenter: parent.verticalCenter; text: String(row.modelData.num); muted: true; numeric: true }
                                    Row {
                                        x: 56; anchors.verticalCenter: parent.verticalCenter
                                        Item {
                                            width: table.width - root.fixedW; height: 20
                                            MixedText { anchors.verticalCenter: parent.verticalCenter; text: row.modelData.title; medium: true; maxWidth: parent.width - 8 }
                                        }
                                        Item { width: root.modeW; visible: width > 0; height: 20; UiText { anchors.verticalCenter: parent.verticalCenter; text: row.modelData.mode; role: "caption"; muted: true } }
                                        Item { width: 80; height: 20; UiText { anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter; text: root.thousands(row.modelData.nIons); numeric: true } }
                                        Item { width: 60; height: 20; UiText { anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter; text: !row.modelData.split ? "1" : row.modelData.concUndecided ? "—" : String(row.modelData.threads); numeric: true } }
                                        Item { width: 96; height: 20; UiText { anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter; text: row.modelData.durText } }
                                        Item { width: root.timeW; visible: width > 0; height: 20; UiText { anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter; text: row.modelData.start !== "" ? row.modelData.start + "–" + row.modelData.end : "—"; role: "caption"; muted: true; numeric: true } }
                                        Item {
                                            width: 92; height: 20
                                            UiText {
                                                objectName: "seq.state." + row.modelData.id
                                                anchors.verticalCenter: parent.verticalCenter
                                                text: row.modelData.stateLabel; role: "caption"
                                                color: root.stateColor(row.modelData.state)
                                                medium: row.modelData.stateCode === "not_estimated"
                                            }
                                        }
                                    }
                                    // 時間の帯（選んだ行だけ強調色。未見積もりは枠だけ）
                                    Item {
                                        visible: root.bandW > 0
                                        x: table.width - root.bandW; width: root.bandW; height: parent.height
                                        Rectangle {
                                            visible: row.modelData.t0 !== null
                                            x: row.modelData.t0 !== null ? root.xOf(row.modelData.t0) : 0
                                            width: row.modelData.t0 !== null ? Math.max(4, root.xOf(row.modelData.t1) - root.xOf(row.modelData.t0)) : 0
                                            anchors.verticalCenter: parent.verticalCenter
                                            height: 12; radius: 3
                                            color: row.on ? Theme.accent : Theme.alpha(Theme.text, 0.28)
                                        }
                                        Rectangle {
                                            visible: row.modelData.t0 === null && row.modelData.state === "draft"
                                            x: 8; width: parent.width - 16; height: 12; radius: 3
                                            anchors.verticalCenter: parent.verticalCenter
                                            color: "transparent"; border.width: 1; border.color: Theme.alpha(Theme.text, 0.25)
                                        }
                                        AppButton {
                                            visible: row.modelData.resultId !== ""
                                            anchors.centerIn: parent
                                            height: 24; kind: "quiet"; compact: true; text: i18n.t1("sequence.open_in_analysis")
                                            onClicked: backend.openResult(row.modelData.resultId, 0)
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                // グループを足す・未見積もり
                Row {
                    spacing: Theme.space5
                    AppButton {
                        objectName: "seq.addGroup"
                        kind: "quiet"; icon: "plus"; text: i18n.t1("sequence.add_group")
                        enabled: !root.busy
                        onClicked: backend.seq.addGroup()
                    }
                }

                // 未配置のバッチ
                Column {
                    visible: root.ok && root.info.unplaced.length > 0
                    width: parent.width
                    spacing: 4
                    Rectangle { width: parent.width; height: 1; color: Theme.line }
                    UiText { topPadding: 8; text: i18n.t1("sequence.unplaced.title"); role: "bodyStrong" }
                    Repeater {
                        model: root.ok ? root.info.unplaced : []
                        Rectangle {
                            id: ur
                            required property var modelData
                            readonly property bool on: root.sel.indexOf(modelData.id) >= 0
                            objectName: "seq.unplaced." + modelData.id
                            width: table.width; height: 40; radius: Theme.radiusS
                            color: on ? Theme.selection : "transparent"
                            TapHandler { onTapped: backend.select("calc", ur.modelData.id, "single") }
                            MixedText { x: 12; anchors.verticalCenter: parent.verticalCenter; text: ur.modelData.title; medium: true; maxWidth: parent.width - 320 }
                            UiText { x: parent.width - 300; anchors.verticalCenter: parent.verticalCenter; text: i18n.tn("sequence.unplaced.ions_mode", ur.modelData.nIons, { ions: root.thousands(ur.modelData.nIons), mode: ur.modelData.mode }); role: "caption"; muted: true }
                            AppButton {
                                objectName: "seq.place." + ur.modelData.id
                                anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                                kind: "secondary"; compact: true; text: i18n.t1("sequence.unplaced.place")
                                onClicked: backend.seq.addToSequence([ur.modelData.id])
                            }
                        }
                    }
                }
            }

            // ---- ② 見積もる ----
            TaskStep {
                id: task2
                objectName: "seq.task2"
                number: 2
                title: i18n.t1("sequence.task2.title")
                purpose: i18n.t1("sequence.task2.purpose")
                phase: root.phase2
                statusText: root.phase2 === "busy" ? i18n.t1("sequence.task2.busy") : root.phase2 === "done" && root.ok && root.info.todoCount > 0 ? i18n.t1("sequence.task2.done") : ""
                MixedText {
                    objectName: "seq.missing"
                    text: !root.ok || root.info.todoCount === 0 ? i18n.t1("sequence.est.none_to_run")
                        : root.info.missing.length > 0 ? i18n.t(root.info.missing.length > 2 ? "sequence.est.missing_more" : "sequence.est.missing",
                                                                { names: root.info.missing.slice(0, 2).join(i18n.t1("sequence.est.name_sep")) })
                        : i18n.t1("sequence.est.all_done")
                    role: "caption"; muted: root.phase2 !== "now"
                    maxWidth: task2.body.width
                }
            }

            // ---- ③ すべて実行 ----
            TaskStep {
                id: task3
                objectName: "seq.task3"
                number: 3
                last: true
                title: i18n.t1("sequence.task3.title")
                purpose: i18n.t1("sequence.task3.purpose")
                phase: root.phase3
                statusText: root.phase3 === "busy" ? (root.info.queued ? i18n.t1("sequence.task3.queued") : i18n.t1("sequence.task3.running")) : root.phase3 === "todo" ? i18n.t1("sequence.task3.after2") : ""
                // 合計・所要・開始・終了予定
                Row {
                    objectName: "seq.summary"
                    spacing: Theme.space7
                    Column {
                        spacing: 4
                        UiText { text: i18n.t1("sequence.total"); role: "caption"; muted: true }
                        Quantity { value: root.ok ? root.thousands(root.info.totalIons) : ""; unit: i18n.t1("sequence.unit_ions"); role: "heading"; strong: true }
                    }
                    Column {
                        spacing: 4
                        UiText { text: i18n.t1("sequence.duration"); role: "caption"; muted: true }
                        UiText { objectName: "seq.total"; text: root.ok ? root.info.totalText : ""; role: "heading" }
                        UiText { visible: root.ok && root.info.totalText === "—" && root.info.todoCount > 0; text: i18n.t1("sequence.duration_hint"); role: "caption"; muted: true }
                    }
                    Column {
                        spacing: 4
                        UiText { text: i18n.t1("sequence.start"); role: "caption"; muted: true }
                        UiText { text: root.ok ? (root.info.afterCurrent ? i18n.t("sequence.start_after", { time: root.info.startText }) : root.info.startText) : ""; role: "heading" }
                    }
                    Column {
                        spacing: 4
                        UiText { text: i18n.t1("sequence.finish"); role: "caption"; muted: true }
                        UiText { objectName: "seq.finish"; text: root.ok ? root.info.finishText : ""; role: "heading"; numeric: true; color: Theme.accent }
                    }
                }

                Row {
                    objectName: "seq.runRow"
                    visible: root.ok && root.info.running
                    spacing: Theme.space4
                    BusyMark { size: 14; active: parent.visible; anchors.verticalCenter: parent.verticalCenter }
                    ProgressBar {
                        width: 240; anchors.verticalCenter: parent.verticalCenter
                        value: backend.run.progress
                        indeterminate: backend.run.progress <= 0.001 || backend.run.remainingText === "—"
                        moving: parent.visible
                    }
                    MixedText {
                        anchors.verticalCenter: parent.verticalCenter
                        text: i18n.t("sequence.running_note", { time: backend.run.remainingText })
                        role: "caption"; muted: true
                    }
                }
            }
        }
    }

    // 主ボタンは下端の帯（どの段でも同じ場所）
    readonly property int barHeight: bar.visible ? bar.height : 0     // Main.qml が一言をこの上に出す
    ActionBar {
        id: bar
        visible: root.ok
        anchors.bottom: parent.bottom
        width: parent.width
        busy: root.busy || root.estBusy
        note: !root.ok || root.info.todoCount === 0 ? "" : root.estBusy ? backend.run.activity
              : root.phase2 === "now" ? i18n.tn("sequence.bar.next_estimate", root.info.todoCount, {})
              : i18n.tn("sequence.bar.summary", root.info.todoCount, { time: root.info.totalText })
        noteDetail: !root.ok || root.info.todoCount === 0 ? "" : root.phase2 === "now" ? i18n.t1("sequence.bar.run_anyway")
              : (root.info.finishText !== "—" ? i18n.t("sequence.bar.finish", { time: root.info.finishText }) : i18n.t1("sequence.bar.finish_after_estimate"))
        AppButton {     // ② 見積もる：未見積もりがある間は強調（ほかのときは副ボタン）。中身を回しても見えるように帯に置く
            objectName: "seq.estimate"
            kind: root.phase2 === "now" ? "primary" : "secondary"
            text: root.ok && root.info.missing.length > 0 ? i18n.tn("sequence.btn.estimate_n", root.info.missing.length, {}) : i18n.t1("sequence.btn.re_estimate")
            keys: root.narrow ? [] : ["Ctrl", "E"]
            enabled: root.ok && root.info.todoCount > 0 && backend.run.state === "idle"
            onClicked: backend.seq.estimateAll()
        }
        AppButton {
            objectName: "seq.runAll"
            kind: root.phase3 === "now" ? "primary" : "secondary"; icon: "play"; keys: ["Ctrl", "R"]
            enabled: root.ok && root.info.todoCount > 0 && !root.busy
            text: !root.ok ? "" : root.info.running ? i18n.t1("sequence.btn.running") : root.info.queued ? i18n.t1("sequence.btn.queued")
                  : i18n.tn("sequence.btn.run_all", root.info.todoCount, {})
            onClicked: backend.seq.runAll()
        }
    }
}
