import QtQuick
import Theme
import components

// 3 計算：このPCに合う並列数（backend.run.concAdvice）。左に「このPCで測った速さ」の小さな棒（並列数ごとの総スループット、測った値だけ）、
// 右に「このPCでは N 本に分けるのがよさそうです」と理由。手動の本数がおすすめと違えば「おまかせにする（N 本）」（おまかせ＝この本数で走る）。「多いほど速いとは限りません」を開くと理由の箇条書き。
// まだ測っていなければ「まだ測っていません — 見積もりで測ります」と「見積もって測る」。数はバッチの大きさ（イオン数・モード）で変わる。
Item {
    id: root
    objectName: "calc.advice"
    property string calcId: ""
    property bool editable: true
    property var advice: ({ "state": "none" })
    property bool explain: false
    readonly property bool measured: advice.state === "measured"
    readonly property var points: measured ? advice.points : []
    readonly property real maxTp: { var m = 0; for (var i = 0; i < points.length; i++) m = Math.max(m, points[i].tp); return m }
    property int hover: -1
    visible: advice.state === "measured" || advice.state === "unmeasured"
    implicitHeight: visible ? Math.max(chartBox.visible ? chartBox.height : 0, side.height) + (root.explain ? why.height + Theme.space3 : 0) : 0
    height: implicitHeight

    function reload() { advice = calcId !== "" ? backend.run.concAdvice(calcId) : ({ "state": "none" }) }
    onCalcIdChanged: reload()
    Component.onCompleted: reload()
    Connections {
        target: backend
        function onInspectorChanged() { root.reload() }
        function onWorkersChanged() { root.reload() }
    }
    Connections { target: backend.run; function onEstimateDone() { root.reload() } }

    // 小さな棒：このPCで測った総スループット（並列数ごと、高いほど速い）。このバッチにすすめる本数は黒、ほかは薄い灰。いまの本数は枠。
    // すすめる本数は棒の高さだけでは決まらない（小さいバッチは起動の分で、少ない本数が早く終わる）。ホバーでそのバッチの所要の見込み
    Item {
        id: chartBox
        objectName: "calc.advice.chart"
        visible: root.measured
        width: Math.max(150, root.points.length * 24 + 8)
        height: 112
        readonly property real plotH: 54
        readonly property real barW: Math.min(16, (width - 8) / Math.max(1, root.points.length) - 6)
        UiText { text: i18n.t1("calc.advice.chart_title"); role: "caption"; muted: true }
        Repeater {
            model: root.points
            Item {
                required property var modelData
                required property int index
                objectName: "calc.advice.bar." + modelData.conc
                x: 4 + index * (chartBox.width - 8) / Math.max(1, root.points.length)
                y: 20
                width: (chartBox.width - 8) / Math.max(1, root.points.length)
                height: chartBox.plotH + 18
                readonly property real h: Math.max(3, chartBox.plotH * modelData.tp / Math.max(1e-9, root.maxTp))
                Rectangle {      // 棒（上だけ角丸。下は基線にそろえる）
                    x: (parent.width - chartBox.barW) / 2
                    y: chartBox.plotH - parent.h
                    width: chartBox.barW; height: parent.h
                    radius: 3
                    color: modelData.best ? Theme.accent : Theme.alpha(Theme.text, root.hover === index ? 0.38 : 0.22)
                    border.width: modelData.current && !modelData.best ? 1.5 : 0
                    border.color: Theme.text
                    Rectangle { visible: parent.height > 4; y: parent.height - 3; width: parent.width; height: 3; color: parent.color }
                }
                UiText {
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: chartBox.plotH + 3
                    text: modelData.conc
                    role: "caption"; numeric: true
                    muted: !modelData.best
                    font.weight: modelData.best ? Theme.weightMedium : Theme.weightRegular
                }
                MouseArea { anchors.fill: parent; hoverEnabled: true; onEntered: root.hover = index; onExited: if (root.hover === index) root.hover = -1 }
            }
        }
        Rectangle { x: 2; y: 20 + chartBox.plotH; width: chartBox.width - 4; height: 1; color: Theme.strongLine }
        UiText { x: 0; y: 20 + chartBox.plotH + 18; text: i18n.t1("calc.advice.axis"); role: "caption"; muted: true; visible: root.hover < 0 }
        // ホバー：その本数の所要と、測った総スループット
        MixedText {
            objectName: "calc.advice.tip"
            visible: root.hover >= 0 && root.hover < root.points.length
            x: 0; y: 20 + chartBox.plotH + 18
            text: visible ? i18n.t("calc.advice.tip", { conc: String(root.points[root.hover].conc),
                                       tp: Math.round(root.points[root.hover].tp).toLocaleString(Qt.locale("en_US"), "f", 0),
                                       time: root.points[root.hover].secText }) : ""
            role: "caption"
        }
    }

    Flow {           // 測っていないときは 1〜2 行に詰める（絵を下へ押しすぎない）
        id: side
        x: chartBox.visible ? chartBox.width + Theme.space5 : 0
        width: parent.width - x
        spacing: Theme.space2
        MixedText {
            objectName: "calc.advice.text"
            text: root.advice.text || ""
            role: "bodyStrong"
            maxWidth: parent.width
        }
        UiText {
            objectName: "calc.advice.reason"
            width: root.measured ? parent.width : undefined
            wrapMode: root.measured ? Text.Wrap : Text.NoWrap
            topPadding: root.measured ? 0 : 3
            text: root.advice.reason || ""
            role: "caption"; muted: true
        }
        Flow {           // 計算の画面の左の列（R41）は狭いので、ボタンは折り返す
            width: parent.width
            spacing: Theme.space3
            AppButton {
                objectName: "calc.advice.apply"
                visible: root.measured && !root.advice.applied
                enabled: root.editable
                kind: "secondary"; compact: true
                text: i18n.t("calc.advice.apply", { n: String(root.advice.best || 0) })
                onClicked: backend.run.applyConcAdvice(root.calcId)
            }
            UiText {
                objectName: "calc.advice.applied"
                visible: root.measured && root.advice.applied === true
                height: 28; verticalAlignment: Text.AlignVCenter
                text: root.advice.auto === true ? i18n.t1("calc.advice.applied_auto") : i18n.t1("calc.advice.applied_same")
                role: "caption"; color: Theme.success
            }
            AppButton {
                objectName: "calc.advice.measure"
                visible: root.advice.state === "unmeasured"
                enabled: root.editable && backend.run.state === "idle"
                kind: "secondary"; compact: true
                text: i18n.t1("calc.advice.measure")
                onClicked: backend.run.estimate([root.calcId])
            }
            AppButton {
                objectName: "calc.advice.why"
                kind: "quiet"; compact: true
                text: root.explain ? i18n.t1("calc.advice.why_close") : i18n.t1("calc.advice.why")
                onClicked: root.explain = !root.explain
            }
        }
    }

    // 理由の箇条書き（開いたときだけ）
    Column {
        id: why
        objectName: "calc.advice.explain"
        visible: root.explain
        y: Math.max(chartBox.visible ? chartBox.height : 0, side.height) + Theme.space3
        width: parent.width
        spacing: Theme.space1
        Repeater {
            model: [
                i18n.t("calc.advice.why.1", { cores: String(backend.physicalCores) }),
                i18n.t1("calc.advice.why.2"),
                i18n.t1("calc.advice.why.3"),
                i18n.t1("calc.advice.why.4"),
                i18n.t1("calc.advice.why.5")
            ]
            Row {
                required property var modelData
                spacing: Theme.space2
                UiText { text: i18n.t1("calc.advice.bullet"); role: "caption"; muted: true }
                UiText { width: why.width - 20; wrapMode: Text.Wrap; text: modelData; role: "caption"; muted: true }
            }
        }
    }
}
