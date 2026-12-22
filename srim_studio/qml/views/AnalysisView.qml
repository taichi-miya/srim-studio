import QtQuick
import QtQuick.Templates as T
import Theme
import components
import "PlotUtil.js" as PlotUtil

// 結果を 1 件選んだときの中央：見出しの要点 → dpa と at.% の図（横軸を共有）→ 範囲の段 → 折りたたみの「計算の流れ」。
// 範囲の帯の端はドラッグで動かす（動かしている間は保存せず、離したときに 1 回だけ保存する）。
Item {
    id: root
    objectName: "analysisView"
    // 1440 px 未満で右の欄を重ねるとき、上から何 px は覆わない（見出しの右の書き出しのボタン。Main.qml が読む）
    readonly property int overlayClear: Theme.space6 + 40 + Theme.space2
    readonly property var an: backend.analysis
    readonly property var hd: an.header
    readonly property bool hasPhi: an.phiText !== ""
    readonly property var regions: an.regions
    readonly property var sel: {
        for (var i = 0; i < regions.length; i++) if (regions[i].id === an.selectedRegion) return regions[i];
        return null;
    }
    readonly property var bandsOn: sel ? [{ "from": sel.fromUm, "to": sel.toUm, "selected": true }] : []
    readonly property var bandsOff: sel ? [{ "from": sel.fromUm, "to": sel.toUm, "selected": true, "grips": false }] : []
    readonly property var fl: an.flow
    property int _flowScrollTick: 0

    // 線の横の名前と「ピーク」の印だけ DepthPlot に任せ、数値は指数つきの書き方で自前で描く（peakLabel は空に）
    function plotSeries(s) {
        if (!s || !s.x) return [];
        return [{ "x": s.x, "y": s.y, "accent": s.accent, "peakLabel": "" }];
    }
    function peakY(s) {
        var m = 0;
        if (s && s.y) for (var i = 0; i < s.y.length; i++) if (s.y[i] > m) m = s.y[i];
        return m;
    }
    function depthText(r) { return r.fromUm.toFixed(2) + "–" + r.toUm.toFixed(2) }
    // 「計算の流れ」を開き、その節の頭を上端へ送る。待ち時間は置かない：送り先は開き終わった後の高さ（fullHeight）で
    // 決まっていて（flick.contentHeight も最初からその高さ）、開くアニメーションの途中で送り先が変わらない
    function showFlow() {
        flowSection.expanded = true;
        content.forceLayout();          // 直前に上の段の高さが変わっていても、節の位置を確定させてから測る
        var y = flowSection.mapToItem(flick.contentItem, 0, 0).y - Theme.space4;
        flick.contentY = Math.max(0, Math.min(y, flick.contentHeight - flick.height));
    }
    function nodeOf(id) {
        var ns = fl.nodes || [];
        for (var i = 0; i < ns.length; i++) if (ns[i].id === id) return ns[i];
        return null;
    }
    function edgeOf(id) {
        var es = fl.edges || [];
        for (var i = 0; i < es.length; i++) if (es[i].id === id) return es[i];
        return null;
    }

    Connections { target: backend.analysis; function onFlowRequested() { root.showFlow() } }

    // 基準線の形（Theme.refLinePrimary／refLineCompare の色・太さ・破線）。縦の線（図の中）と横の見本（名前の前）
    component RefLine: Item {
        id: rl
        property var st: Theme.refLinePrimary
        property bool vertical: true
        readonly property real len: vertical ? height : width
        readonly property int step: st.dash.length ? st.dash[0] + st.dash[1] : 0
        Repeater {
            model: rl.st.dash.length ? Math.ceil(rl.len / rl.step) : 1
            Rectangle {
                required property int index
                readonly property real at: index * rl.step
                readonly property real seg: rl.st.dash.length ? Math.max(0, Math.min(rl.st.dash[0], rl.len - at)) : rl.len
                x: rl.vertical ? 0 : at
                y: rl.vertical ? at : Math.round((rl.height - height) / 2)
                width: rl.vertical ? Math.max(1, rl.st.width) : seg
                height: rl.vertical ? seg : Math.max(1, rl.st.width)
                color: rl.st.color
            }
        }
    }

    Flickable {
        id: flick
        objectName: "analysis.scroll"
        anchors.fill: parent
        contentWidth: width
        // 「計算の流れ」（いちばん下の節）が開いていく途中も、開き終わった高さを先に取る（途中の高さで送り先が切り詰められない）
        contentHeight: Math.max(content.height, flowSection.y + flowSection.fullHeight) + Theme.space6 * 2
        clip: true
        T.ScrollBar.vertical: AppScrollBar {}
        boundsBehavior: Flickable.StopAtBounds
        Column {
            id: content
            x: Theme.space6; y: Theme.space6
            width: parent.width - 2 * Theme.space6
            spacing: Theme.space4

            // 見出し・書き出し
            Item {
                width: parent.width
                height: 40
                Row {
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: Theme.space3
                    MixedText {
                        id: titleText
                        anchors.verticalCenter: parent.verticalCenter
                        text: root.an.title
                        role: "heading"
                        // 題は、計算モードの札と書き出しの列を除いた幅まで（間はそれぞれ space3・space4）
                        maxWidth: Math.max(120, content.width - exportRow.width - calcTag.width - Theme.space3 - Theme.space4)
                    }
                    Tag {
                        id: calcTag
                        objectName: "analysis.calcLabel"
                        anchors.verticalCenter: parent.verticalCenter
                        text: root.hd.calcLabel !== undefined ? root.hd.calcLabel : ""
                    }
                }
                // 「書き出す」＋形式のプルダウン。押すと保存の窓で場所と名前を決める（Φ が無くても書ける）
                Row {
                    id: exportRow
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: Theme.space2
                    AppButton {
                        objectName: "analysis.export"
                        anchors.verticalCenter: parent.verticalCenter
                        kind: "primary"
                        text: i18n.t1("analysis.export")
                        enabled: root.an.valid
                        onClicked: backend.runCommand("result.export")
                    }
                    Dropdown {
                        objectName: "analysis.exportFormat"
                        anchors.verticalCenter: parent.verticalCenter
                        width: 176
                        enabled: root.an.valid
                        model: root.an.exportFormatLabels
                        currentIndex: root.an.exportFormatIndex
                        Accessible.name: i18n.t1("analysis.export_format")
                        onActivated: (i) => root.an.setExportFormat(i)
                    }
                }
            }

            // 要点
            Flow {
                width: parent.width
                spacing: Theme.space4
                Column {
                    spacing: 4
                    UiText { text: i18n.t1("analysis.phi"); role: "caption"; muted: true }
                    NumParts {
                        visible: root.hasPhi
                        objectName: "analysis.phiView"
                        m: root.an.phiParts.m; e: root.an.phiParts.e; unit: "ions/cm²"
                    }
                    UiText { visible: !root.hasPhi; objectName: "analysis.prompt"; text: root.hd.prompt || ""; color: Theme.accent }
                }
                Column {
                    spacing: 4
                    UiText { text: i18n.t("analysis.mean_dpa", { name: root.hd.repName || "" }); role: "caption"; muted: true }
                    Row {
                        spacing: Theme.space2
                        NumParts {
                            objectName: "analysis.repDpa"
                            anchors.verticalCenter: parent.verticalCenter
                            m: root.hd.repDpa ? root.hd.repDpa.m : "—"; e: root.hd.repDpa ? root.hd.repDpa.e : ""
                            unit: "dpa"; role: "heading"; strong: true
                            color: Theme.accent
                        }
                        UiText {
                            objectName: "analysis.howLink"
                            anchors.verticalCenter: parent.verticalCenter
                            text: i18n.t1("analysis.how_link")
                            role: "caption"; medium: true; color: Theme.accent
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.showFlow() }
                        }
                    }
                    UiText {
                        objectName: "analysis.dpaCaution"
                        visible: (root.hd.dpaCaution || "") !== ""
                        width: 300
                        wrapMode: Text.Wrap
                        text: i18n.t("analysis.caution", { text: root.hd.dpaCaution || "" })
                        role: "caption"
                    }
                    UiText {
                        objectName: "analysis.plateauNote"
                        visible: (root.hd.plateauNote || "") !== ""
                        width: 300
                        wrapMode: Text.Wrap
                        text: root.hd.plateauNote || ""
                        role: "caption"; muted: true
                    }
                }
                Column {
                    spacing: 4
                    UiText {
                        text: root.hd.peakDepthUm !== null && root.hd.peakDepthUm !== undefined ? i18n.t("analysis.peak_at", { depth: root.hd.peakDepthUm.toFixed(2) }) : i18n.t1("analysis.peak")
                        role: "caption"; muted: true
                    }
                    NumParts { objectName: "analysis.peakDpa"; m: root.hd.peakDpa ? root.hd.peakDpa.m : "—"; e: root.hd.peakDpa ? root.hd.peakDpa.e : ""; unit: "dpa"; role: "bodyStrong" }
                }
                Column {
                    spacing: 4
                    UiText { text: i18n.t1("analysis.damaged_layer"); role: "caption"; muted: true }
                    Quantity {
                        objectName: "analysis.damageEnd"
                        value: root.hd.damageEndUm !== null && root.hd.damageEndUm !== undefined ? root.hd.damageEndUm.toFixed(2) : "—"
                        unit: root.hd.damageEndUm !== null && root.hd.damageEndUm !== undefined ? "µm" : ""
                        role: "bodyStrong"
                    }
                    UiText { visible: root.hd.truncated === true; text: i18n.t1("analysis.truncated"); role: "caption"; muted: true }
                }
                Column {
                    spacing: 4
                    UiText {
                        text: root.hd.implPeakDepthUm !== null && root.hd.implPeakDepthUm !== undefined ? i18n.t("analysis.impl_peak_at", { depth: root.hd.implPeakDepthUm.toFixed(2) }) : i18n.t1("analysis.impl_peak")
                        role: "caption"; muted: true
                    }
                    Quantity { objectName: "analysis.implPeak"; value: root.hd.implPeakAtPct || "—"; unit: "at.%"; role: "bodyStrong" }
                }
            }
            Rectangle { width: parent.width; height: Theme.lineWidth; color: Theme.line }

            // 図 2 段（横軸を共有）と範囲の段
            Item {
                id: plots
                width: parent.width
                height: dpaBox.height + atBox.height + ranges.height + Theme.space2

                Item {
                    id: dpaBox
                    z: 1            // 押し込みの上限の ⓘ の札が下の図（注入イオン）にかかっても隠れない
                    width: parent.width
                    height: 230
                    DepthPlot {
                        id: dpaPlot
                        objectName: "analysis.dpaPlot"
                        anchors.fill: parent
                        xMax: root.an.xMax > 0 ? root.an.xMax : 3
                        yMax: root.an.dpaSeries.yMax !== undefined ? root.an.dpaSeries.yMax : 1
                        yTicks: root.an.dpaSeries.yTicks !== undefined ? root.an.dpaSeries.yTicks : [0, 0.5, 1]
                        yDecimals: PlotUtil.decimals(yTicks)
                        yLabel: "dpa"
                        showXLabels: false
                        series: root.plotSeries(root.an.dpaSeries)
                        bands: root.bandsOn
                        onBandDragged: (i, f, t) => root.an.setRegionBounds(root.an.selectedRegion, f, t, false)
                        onBandReleased: (i, f, t) => root.an.setRegionBounds(root.an.selectedRegion, f, t, true)
                        onBandDragCanceled: (i) => root.an.cancelPreview()
                    }
                    UiText {
                        visible: !root.hasPhi
                        anchors.centerIn: parent
                        text: i18n.t1("analysis.plot_empty")
                        muted: true
                    }
                    // ピークの値（指数つきの書き方で）
                    Row {
                        visible: root.hasPhi && root.an.dpaSeries.x !== undefined
                        spacing: 4
                        x: dpaPlot.px(root.hd.peakDepthUm || 0) + 12
                        y: dpaPlot.py(root.peakY(root.an.dpaSeries)) - Math.round(height / 2)
                        NumParts { m: root.hd.peakDpa ? root.hd.peakDpa.m : ""; e: root.hd.peakDpa ? root.hd.peakDpa.e : ""; role: "caption"; color: Theme.accent }
                        UiText { text: "dpa"; role: "caption"; color: Theme.accent }
                    }
                    // 代表の帯のプラトーの端：表面の何倍か（ドラッグ中もそのまま追従する）
                    Rectangle {
                        id: ratioTag
                        readonly property bool edge: root.sel !== null && root.sel.edgeRatio !== null && root.sel.edgeRatio !== undefined
                        visible: edge && root.hasPhi
                        readonly property real edgeX: dpaPlot.px(dpaPlot.drawnBands.length > 0 ? dpaPlot.drawnBands[0].to : 0)
                        x: edgeX + 10 + width > dpaBox.width ? edgeX - 10 - width : edgeX + 10
                        y: 0
                        width: ratioText.implicitWidth + 16
                        height: 22
                        radius: Theme.radiusXS
                        color: Theme.dark ? Theme.surfaceRaised : Theme.surface
                        border.width: Theme.lineWidth
                        border.color: Theme.accent
                        UiText {
                            id: ratioText
                            objectName: "analysis.edgeRatio"
                            anchors.centerIn: parent
                            text: ratioTag.edge ? i18n.t("analysis.edge_tag", { ratio: root.sel.edgeRatio.toFixed(2) }) : ""
                            role: "caption"; medium: true; color: Theme.accent
                        }
                    }
                    // 押し込みの塑性域を選んでいるとき（PIE）：押し込み深さの上限を 2 本（本人の決定 2026-12-15・案 C）。
                    // 既定の t/k（Kiener 2012・Kareer 2018）は実線、Geng 2024 の R ＝ 3a をこちらで換算した厳しい側 t/8.4 は破線。
                    // 名前は線の右に縦に並べる（線の形の見本・式・いまの損傷層での値・短い出典・ⓘ）。ⓘ でその場に出典の全文
                    Item {
                        id: limits
                        objectName: "analysis.indentLimits"
                        anchors.fill: parent
                        readonly property var lines: root.hasPhi && root.sel !== null && root.sel.kind === "indent"
                                                     && root.an.indent.limits !== undefined ? root.an.indent.limits : []
                        visible: lines.length > 0
                        property string openId: ""
                        onLinesChanged: if (lines.length === 0) openId = ""
                        readonly property real xRight: {
                            var m = 0;
                            for (var i = 0; i < lines.length; i++) m = Math.max(m, dpaPlot.px(lines[i].um));
                            return m;
                        }
                        readonly property real xLeft: {
                            var m = dpaBox.width;
                            for (var i = 0; i < lines.length; i++) m = Math.min(m, dpaPlot.px(lines[i].um));
                            return m;
                        }
                        function styleOf(id) { return id === "primary" ? Theme.refLinePrimary : Theme.refLineCompare }

                        Repeater {
                            model: limits.lines
                            RefLine {
                                required property var modelData
                                objectName: "analysis.limit." + modelData.id
                                st: limits.styleOf(modelData.id)
                                x: dpaPlot.px(modelData.um)
                                y: dpaPlot.topPad
                                height: dpaPlot.plotH
                            }
                        }
                        Rectangle {
                            id: limitBox
                            objectName: "analysis.limitLabels"
                            readonly property bool fitsRight: limits.xRight + 8 + width <= dpaBox.width - dpaPlot.rightPad
                            x: fitsRight ? limits.xRight + 8 : Math.max(dpaPlot.leftPad + 4, limits.xLeft - 8 - width)
                            y: dpaPlot.topPad + 4
                            width: limitCol.implicitWidth + 8
                            height: limitCol.implicitHeight + 4
                            radius: Theme.radiusXS
                            color: Theme.alpha(Theme.surface, 0.92)
                            Column {
                                id: limitCol
                                x: 4; y: 2
                                Repeater {
                                    model: limits.lines
                                    Row {
                                        id: lr
                                        required property var modelData
                                        objectName: "analysis.limitLabel." + modelData.id
                                        readonly property bool primary: modelData.id === "primary"
                                        height: 22
                                        spacing: 5
                                        RefLine { anchors.verticalCenter: parent.verticalCenter; vertical: false; width: 15; height: 8; st: limits.styleOf(lr.modelData.id) }
                                        MixedText {
                                            anchors.verticalCenter: parent.verticalCenter
                                            text: "h ≦ " + lr.modelData.expr
                                            role: "caption"; medium: lr.primary; formulas: false
                                        }
                                        UiText {
                                            objectName: "analysis.limitValue." + lr.modelData.id
                                            anchors.verticalCenter: parent.verticalCenter
                                            text: (lr.modelData.nm >= 100 ? lr.modelData.nm.toFixed(0) : lr.modelData.nm.toFixed(1)) + " nm"
                                            role: "caption"; numeric: true; medium: lr.primary
                                        }
                                        MixedText {
                                            objectName: "analysis.limitCite." + lr.modelData.id
                                            anchors.verticalCenter: parent.verticalCenter
                                            text: lr.modelData.cite !== "" ? lr.modelData.cite : i18n.t1("analysis.no_source")
                                            role: "caption"; muted: true; formulas: false
                                            maxWidth: Math.max(80, dpaBox.width - limitBox.x - 220)
                                        }
                                        Rectangle {   // ⓘ：出典の全文をその場で開く（脚注のかわり）
                                            id: infoBtn
                                            objectName: "analysis.limitInfo." + lr.modelData.id
                                            readonly property bool open: limits.openId === lr.modelData.id
                                            anchors.verticalCenter: parent.verticalCenter
                                            width: 20; height: 20
                                            radius: Theme.radiusXS
                                            color: open ? Theme.selection : (ih.hovered ? Theme.hover : "transparent")
                                            activeFocusOnTab: true
                                            Accessible.role: Accessible.Button
                                            Accessible.name: i18n.t(open ? "analysis.limit.source_close" : "analysis.limit.source_open", { expr: lr.modelData.expr })
                                            Keys.onReturnPressed: limits.openId = open ? "" : lr.modelData.id
                                            Keys.onSpacePressed: limits.openId = open ? "" : lr.modelData.id
                                            HoverHandler { id: ih }
                                            Icon { anchors.centerIn: parent; name: "info"; color: infoBtn.open ? Theme.text : Theme.textMuted }
                                            MouseArea {
                                                anchors.fill: parent
                                                cursorShape: Qt.PointingHandCursor
                                                onClicked: limits.openId = infoBtn.open ? "" : lr.modelData.id
                                            }
                                            FocusRing { visible: infoBtn.activeFocus; targetRadius: infoBtn.radius }
                                        }
                                    }
                                }
                            }
                        }
                        Rectangle {
                            id: limitCard
                            objectName: "analysis.limitCard"
                            readonly property var line: {
                                for (var i = 0; i < limits.lines.length; i++) if (limits.lines[i].id === limits.openId) return limits.lines[i];
                                return null;
                            }
                            visible: line !== null
                            width: Math.min(400, dpaBox.width - dpaPlot.leftPad - 8)
                            x: Math.max(dpaPlot.leftPad + 4, Math.min(limitBox.x, dpaBox.width - width - dpaPlot.rightPad))
                            y: limitBox.y + limitBox.height + 4
                            height: cardCol.implicitHeight + 2 * Theme.space3
                            radius: Theme.radiusS
                            color: Theme.surfaceRaised
                            border.width: Theme.lineWidth
                            border.color: Theme.line
                            Column {
                                id: cardCol
                                x: Theme.space3; y: Theme.space3
                                width: parent.width - 2 * Theme.space3
                                spacing: 4
                                UiText {
                                    objectName: "analysis.limitCard.rule"
                                    width: parent.width; wrapMode: Text.Wrap
                                    text: limitCard.line ? i18n.t("analysis.limit.card", { expr: limitCard.line.expr, rule: limitCard.line.rule }) : ""
                                    role: "caption"; muted: true
                                }
                                UiText {
                                    objectName: "analysis.limitCard.source"
                                    width: parent.width; wrapMode: Text.Wrap
                                    text: limitCard.line ? i18n.t("analysis.source_line", { source: limitCard.line.source !== "" ? limitCard.line.source : i18n.t1("analysis.no_source") }) : ""
                                    role: "caption"
                                }
                            }
                        }
                    }
                }
                Item {
                    id: atBox
                    y: dpaBox.height
                    width: parent.width
                    height: 172
                    DepthPlot {
                        id: atPlot
                        objectName: "analysis.atPlot"
                        anchors.fill: parent
                        xMax: dpaPlot.xMax
                        yMax: root.an.atSeries.yMax !== undefined ? root.an.atSeries.yMax : 1
                        yTicks: root.an.atSeries.yTicks !== undefined ? root.an.atSeries.yTicks : [0, 0.5, 1]
                        yDecimals: PlotUtil.decimals(yTicks)
                        yLabel: i18n.t1("analysis.at_axis")
                        showXLabels: true
                        series: root.plotSeries(root.an.atSeries)
                        bands: root.bandsOff
                    }
                    UiText {
                        visible: root.hasPhi && root.an.atSeries.x !== undefined
                        x: atPlot.px(root.hd.implPeakDepthUm || 0) + 12
                        y: atPlot.py(root.peakY(root.an.atSeries)) - Math.round(height / 2)
                        text: (root.hd.implPeakAtPct || "") + " at.%"
                        role: "caption"; numeric: true; color: Theme.accent
                    }
                }

                // 範囲の段：図の横軸と同じ目盛りで、各範囲を括弧で示す。押すとその範囲が選ばれる
                Column {
                    id: ranges
                    y: dpaBox.height + atBox.height + Theme.space2
                    width: parent.width
                    Repeater {
                        model: root.regions
                        Item {
                            id: rr
                            required property var modelData
                            readonly property bool selected: modelData.id === root.an.selectedRegion
                            readonly property real x0: dpaPlot.px(modelData.fromUm)
                            readonly property real x1: Math.max(dpaPlot.px(modelData.toUm), x0 + 2)
                            readonly property bool labelRight: x1 + lab.implicitWidth + 12 < ranges.width
                            objectName: "band." + modelData.id
                            width: ranges.width
                            height: 28
                            readonly property color ink: selected ? Theme.accent : Theme.textMuted
                            Rectangle { x: rr.x0; y: 13; width: rr.x1 - rr.x0; height: rr.selected ? 2 : 1; color: rr.ink }
                            Rectangle { x: rr.x0; y: 8; width: 1; height: 11; color: rr.ink }
                            Rectangle { x: rr.x1; y: 8; width: 1; height: 11; color: rr.ink }
                            Rectangle {   // 右に収まらないときは括弧の中へ入れ、線を地の色で切る
                                visible: !rr.labelRight
                                x: lab.x - 4; y: 4; width: lab.implicitWidth + 8; height: 20
                                color: Theme.surface
                            }
                            Row {
                                id: lab
                                spacing: 8
                                x: rr.labelRight ? rr.x1 + 8 : Math.max(rr.x0 + 8, rr.x1 - 8 - implicitWidth)
                                anchors.verticalCenter: parent.verticalCenter
                                MixedText { objectName: "analysis.regionName"; text: rr.modelData.name; role: "caption"; medium: rr.selected; color: rr.ink; formulas: false }
                                UiText { text: root.depthText(rr.modelData); role: "caption"; numeric: true; color: rr.ink }
                            }
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.an.selectRegion(rr.modelData.id) }
                        }
                    }
                }
            }

            // ディグレーダーの合成なら、種類ごとの結果を同時に（docs/design/degrader.md §5.4）
            DegraderBreakdown {
                width: parent.width
                resultId: root.an.resultId
            }

            // 計算の流れ（折りたたみ）
            Section {
                id: flowSection
                objectName: "analysis.flowSection"
                title: i18n.t1("analysis.flow.title")
                note: i18n.t("analysis.flow.note", { name: root.hd.repName || "" })
                expanded: false
                Flickable {
                    id: flowScroll
                    width: parent.width - 2 * Theme.space4
                    height: flowBox.height
                    contentWidth: Math.max(width, 660)
                    contentHeight: flowBox.height
                    interactive: contentWidth > width
                    clip: true
                    T.ScrollBar.horizontal: AppScrollBar {}
                    boundsBehavior: Flickable.StopAtBounds
                    Item {
                        id: flowBox
                        width: flowScroll.contentWidth
                        height: 3 * rowH + eqRow.height + Theme.space3
                        readonly property int rowH: 84
                        readonly property int nodeW: width < 720 ? 112 : 128
                        readonly property int joinW: 44
                        readonly property real edgeW: (width - 4 * nodeW - joinW) / 2
                        readonly property real x2: nodeW + edgeW
                        readonly property real x3: 2 * (nodeW + edgeW)
                        readonly property real xj: x3 + nodeW
                        readonly property real x4: width - nodeW
                        readonly property real xv: xj + joinW / 2

                        component Node: FlowNode {
                            required property string nid
                            readonly property var d: root.nodeOf(nid)
                            objectName: "flow." + nid
                            width: flowBox.nodeW; height: 68
                            name: d ? d.name : ""
                            symbol: d && d.symbol !== "—" ? d.symbol : ""
                            mantissa: d && d.exponent !== "" ? d.mantissa : ""
                            exponent: d ? d.exponent : ""
                            value: d && d.exponent === "" ? d.mantissa : ""
                            unit: d ? d.unit : ""
                            kind: d ? (d.kind === "answer" ? "result" : d.kind) : "derived"
                            highlighted: d ? d.highlighted === true : false
                        }
                        component Edge: FlowEdge {
                            required property string eid
                            readonly property var d: root.edgeOf(eid)
                            objectName: "flowEdge." + eid
                            height: 68
                            op: d ? d.op : ""
                            opExp: d ? d.op_exp : ""
                            opPost: d ? d.op_post : ""
                            note: d ? d.note : ""
                            note2: d ? d.note2 : ""
                            highlighted: d ? d.highlighted === true : false
                        }

                        Node { nid: "I"; x: 0; y: 0 }
                        Edge { eid: "I-flux"; x: flowBox.nodeW; y: 0; width: flowBox.edgeW }
                        Node { nid: "flux"; x: flowBox.x2; y: 0 }
                        Edge { eid: "flux-phi"; x: flowBox.x2 + flowBox.nodeW; y: 0; width: flowBox.edgeW }
                        Node { nid: "phi"; x: flowBox.x3; y: 0 }
                        Node { nid: "vac"; x: 0; y: flowBox.rowH }
                        Edge { eid: "vac-vac_cm"; x: flowBox.nodeW; y: flowBox.rowH; width: flowBox.x3 - flowBox.nodeW }
                        Node { nid: "vac_cm"; x: flowBox.x3; y: flowBox.rowH }
                        Node { nid: "rho"; x: 0; y: 2 * flowBox.rowH }
                        Edge { eid: "rho-n"; x: flowBox.nodeW; y: 2 * flowBox.rowH; width: flowBox.x3 - flowBox.nodeW }
                        Node { nid: "n"; x: flowBox.x3; y: 2 * flowBox.rowH }

                        // 3 本をまとめる線と、×・×・÷ の丸
                        Rectangle { x: flowBox.xv; y: 34; width: 1; height: 2 * flowBox.rowH; color: Theme.textMuted }
                        Repeater {
                            model: ["×", "×", "÷"]
                            Item {
                                required property int index
                                required property string modelData
                                y: 34 + index * flowBox.rowH
                                Rectangle { x: flowBox.x3 + flowBox.nodeW; width: flowBox.xv - x; height: 1; color: Theme.textMuted }
                                Rectangle {
                                    x: flowBox.x3 + flowBox.nodeW + 6; y: -9; width: 18; height: 18; radius: 9
                                    color: Theme.surface; border.width: 1; border.color: Theme.textMuted
                                    UiText { anchors.centerIn: parent; text: modelData; role: "caption"; color: Theme.text }
                                }
                            }
                        }
                        Rectangle { x: flowBox.xv; y: 34 + flowBox.rowH; width: flowBox.x4 - flowBox.xv - 6; height: 1; color: Theme.textMuted }
                        Canvas {
                            x: flowBox.x4 - 10; y: 34 + flowBox.rowH - 4; width: 8; height: 9
                            property color ink: Theme.textMuted
                            onInkChanged: requestPaint()
                            onPaint: {
                                var c = getContext("2d"); c.reset();
                                c.fillStyle = ink;
                                c.beginPath(); c.moveTo(0, 0); c.lineTo(7, 4.5); c.lineTo(0, 9); c.closePath(); c.fill();
                            }
                        }
                        Node { nid: "dpa"; x: flowBox.x4; y: flowBox.rowH }

                        // 式の 1 行
                        Flow {
                            id: eqRow
                            objectName: "flow.equation"
                            property int partCount: eqRep.count
                            y: 3 * flowBox.rowH
                            width: flowBox.width
                            spacing: Theme.space2
                            Repeater {
                                id: eqRep
                                model: root.fl.equation || []
                                Item {
                                    id: part
                                    required property var modelData
                                    implicitWidth: pn.visible ? pn.implicitWidth : pt.implicitWidth
                                    implicitHeight: 24
                                    UiText { id: pt; visible: part.modelData.text !== undefined; text: part.modelData.text || ""; numeric: true; anchors.verticalCenter: parent.verticalCenter }
                                    NumParts {
                                        id: pn
                                        visible: part.modelData.text === undefined
                                        anchors.verticalCenter: parent.verticalCenter
                                        m: part.modelData.m !== undefined ? part.modelData.m : ""
                                        e: part.modelData.e !== undefined ? part.modelData.e : ""
                                        strong: part.modelData.answer === true
                                        color: part.modelData.answer === true ? Theme.accent : Theme.text
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
