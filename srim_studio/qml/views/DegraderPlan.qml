import QtQuick
import Theme
import components

// 3 計算：ディグレーダー付きのバッチの見込み（backend.degraders.planFor）と、実行中の進み具合（degraders.run.jobs）。
// 種類ごとに「箔＋試料」のジョブ 1 本、箔には透過を見る小さなジョブ 1 本。ふつうの試し撃ちはしない。
Column {
    id: root
    objectName: "degraderPlan"
    property string calcId: ""
    readonly property var dg: backend.degraders
    property var plan: ({})
    readonly property bool ok: plan.error === ""
    readonly property var run: dg.run
    readonly property bool running: run.state === "running" && run.calcId === calcId
    spacing: Theme.space2

    function reload() { plan = calcId !== "" ? dg.planFor(calcId) : ({ "error": "" }) }
    function thousands(n) { return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",") }
    onCalcIdChanged: reload()
    Component.onCompleted: reload()
    Connections { target: root.dg; function onChanged() { Qt.callLater(root.reload) } }
    Connections { target: backend; function onInspectorChanged() { Qt.callLater(root.reload) } }

    Row {
        spacing: Theme.space3
        UiText { text: i18n.t1("degrader.plan.title"); role: "bodyStrong" }
        MixedText {
            anchors.baseline: parent.children[0].baseline
            visible: root.ok && root.plan.types !== undefined
            text: root.ok && root.plan.types ? i18n.t("degrader.plan.summary", {
                      types: root.plan.types.length,
                      transmit: root.plan.types.filter(function (t) { return t.transmitIons > 0 }).length,
                      ions: root.thousands(root.plan.totalIons), duty: root.plan.dutyText }) : ""
            role: "caption"; muted: true
        }
    }
    MixedText { visible: !root.ok; text: root.plan.error || ""; role: "caption"; color: Theme.danger }
    DataTable {
        objectName: "degraderPlan.table"
        visible: root.ok && root.plan.types !== undefined
        width: Math.min(parent.width, 760)
        rowHeight: 32
        columns: [{ "title": i18n.t1("degrader.plan.col.type"), "width": 0 }, { "title": i18n.t1("degrader.plan.col.weight"), "width": 64, "align": "right" },
                  { "title": i18n.t1("degrader.plan.col.layers"), "width": 220 }, { "title": i18n.t1("degrader.plan.col.ions"), "width": 88, "align": "right" },
                  { "title": i18n.t1("degrader.plan.col.transmit"), "width": 96, "align": "right" }]
        rows: root.ok && root.plan.types ? root.plan.types.map(function (t) {
            return [t.label, t.weightText, t.layers.join(" → "), root.thousands(t.nIons), t.transmitIons > 0 ? root.thousands(t.transmitIons) : "—"];
        }) : []
    }
    Repeater {
        model: root.ok && root.plan.adjustments ? root.plan.adjustments : []
        InlineNotice { required property var modelData; text: modelData; tone: "info" }
    }
    Repeater {
        model: root.ok && root.plan.warnings ? root.plan.warnings : []
        InlineNotice { required property var modelData; text: modelData; tone: "danger" }
    }
    UiText {
        visible: root.ok && !root.running
        width: parent.width
        wrapMode: Text.Wrap
        role: "caption"; muted: true
        text: i18n.t1("degrader.plan.note")
    }
    // 実行中：ジョブごとの進み具合
    Row {
        visible: root.running
        spacing: Theme.space3
        ProgressBar { objectName: "degraderPlan.progress"; width: 240; anchors.verticalCenter: parent.verticalCenter; value: root.run.progress }
        UiText { anchors.verticalCenter: parent.verticalCenter; text: i18n.t("degrader.plan.running", { percent: Math.round(root.run.progress * 100) }); muted: true }
    }
    Repeater {
        model: root.running ? root.run.jobs : []
        Row {
            required property var modelData
            spacing: Theme.space2
            UiText { width: 300; text: modelData.name; role: "caption"; elide: Text.ElideRight }
            ProgressBar { width: 120; anchors.verticalCenter: parent.verticalCenter; value: modelData.totalIons > 0 ? modelData.doneIons / modelData.totalIons : 0 }
            UiText { text: modelData.state === "done" ? i18n.t1("degrader.plan.job.done") : modelData.state === "running" ? i18n.t1("degrader.plan.job.running") : i18n.t1("degrader.plan.job.queued"); role: "caption"; muted: true }
        }
    }
}
