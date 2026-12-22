import QtQuick
import QtQuick.Templates as T
import Theme
import components
import "PlotUtil.js" as PlotUtil

// 結果を 2 件以上選んだときの中央：重ね描き（強調は最後に選んだ 1 件）・[損傷｜注入イオン]・数値で比べる表。
Item {
    id: root
    objectName: "compareView"
    // 1440 px 未満で右の欄を重ねるとき、上から何 px は覆わない（見出しの右の書き出しのボタン。Main.qml が読む）
    readonly property int overlayClear: Theme.space6 + 40 + Theme.space2
    readonly property var cmp: backend.compare
    readonly property var info: backend.inspector
    readonly property bool implant: cmp.mode === "implant"
    readonly property real yTop: cmp.yMax > 0 ? cmp.yMax : 1
    // 注入イオンは桁が大きいので、目盛りは 10 の冪で割って「× 10⁴」を軸の名前に添える
    readonly property int expo: implant && cmp.yMax > 0 ? Math.floor(Math.log(cmp.yMax) / Math.LN10 + 1e-9) : 0
    readonly property real scale: Math.pow(10, expo)

    function scaledSeries() {
        var out = [], ss = cmp.series;
        for (var i = 0; i < ss.length; i++) {
            var s = ss[i], ys = [];
            for (var k = 0; k < s.y.length; k++) ys.push(s.y[k] / scale);
            out.push({ "x": s.x, "y": ys, "accent": s.accent, "label": s.label, "peakLabel": s.peakLabel });
        }
        return out;
    }
    function cell(c, unit) {
        if (c.e === "") return { "v": c.m, "u": c.m === "—" ? "" : unit };
        return { "m": c.m, "e": c.e, "u": unit };
    }
    function tableRows() {
        var t = cmp.table, out = [];
        if (!t || !t.rows) return out;
        for (var i = 0; i < t.rows.length; i++) {
            var r = t.rows[i], inLabel = r.key === "impl_peak", row = [inLabel ? r.label + " [" + r.unit + "]" : r.label];
            for (var j = 0; j < r.cells.length; j++) row.push(cell(r.cells[j], r.key === "total_vac" || inLabel ? "" : r.unit));
            out.push(row);
        }
        return out;
    }
    function tableColumns(w) {
        var t = cmp.table, cols = [{ "title": "", "width": 0 }];
        if (!t || !t.columns) return cols;
        var cw = Math.max(96, Math.min(150, Math.floor((w - 200) / Math.max(1, t.columns.length))));
        var maxChars = Math.max(6, Math.floor((cw - 36) / 7));    // 列に収まらない名前は右を省く（表の見出しは折り返さない）
        for (var i = 0; i < t.columns.length; i++)
            cols.push({ "title": t.columns[i].label.length > maxChars ? t.columns[i].label.slice(0, maxChars - 1) + "…" : t.columns[i].label, "width": cw, "align": "right", "swatch": t.columns[i].accent ? "accent" : "secondary" });
        return cols;
    }

    Flickable {
        anchors.fill: parent
        contentWidth: width
        contentHeight: content.height + Theme.space6 * 2
        clip: true
        T.ScrollBar.vertical: AppScrollBar {}
        boundsBehavior: Flickable.StopAtBounds
        Column {
            id: content
            x: Theme.space6; y: Theme.space6
            width: parent.width - 2 * Theme.space6
            spacing: Theme.space5

            Item {
                width: parent.width
                height: 40
                MixedText {
                    anchors.verticalCenter: parent.verticalCenter
                    text: i18n.tn("analysis.compare.title", root.cmp.series.length, {})
                    role: "heading"
                }
                Row {
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: Theme.space2
                    Segmented {
                        objectName: "compare.mode"
                        width: (parseInt(i18n.t1("analysis.layout.compare_seg_w")) || 200)   // 英語は長いので広げる（数字だけの辞書の値）
                        model: [i18n.t1("analysis.compare.damage"), i18n.t1("analysis.compare.implant")]
                        currentIndex: root.implant ? 1 : 0
                        onActivated: (i) => root.cmp.mode = i === 0 ? "damage" : "implant"
                    }
                    AppButton {
                        objectName: "compare.export"
                        text: i18n.t1("analysis.compare.export")
                        onClicked: backend.runCommand("result.exportCompare")
                    }
                }
            }
            MixedText {
                objectName: "compare.sub"
                visible: root.info !== undefined && root.info.kind === "result"
                text: root.info && root.info.kind === "result"
                      ? i18n.tn("analysis.compare.sub", root.info.n_ions, { beam: root.info.beamText, calc: root.info.calcLabel,
                                ions: String(root.info.n_ions).replace(/\B(?=(\d{3})+(?!\d))/g, ","),
                                date: String(root.info.created).slice(0, 10), title: root.info.title })
                      : ""
                muted: true
            }

            Item {
                width: parent.width
                height: 340
                DepthPlot {
                    id: plot
                    objectName: "compare.plot"
                    anchors.fill: parent
                    xMax: root.cmp.xMax > 0 ? root.cmp.xMax : 3
                    yMax: root.yTop / root.scale
                    yTicks: root.cmp.yTicks.map(function (t) { return t / root.scale })
                    yDecimals: PlotUtil.decimals(yTicks)
                    series: root.scaledSeries()
                }
                Row {
                    spacing: 6
                    UiText {
                        text: root.implant ? "Ion distribution [(atoms/cm³)/(atoms/cm²)]" : "Vacancies [1/(Å·ion)]"
                        role: "caption"; muted: true
                    }
                    SciNumber {
                        visible: root.expo !== 0
                        mantissa: ""
                        exponent: (root.expo < 0 ? "−" : "") + Math.abs(root.expo)
                        role: "caption"
                        color: Theme.textMuted
                    }
                }
            }

            Column {
                width: parent.width
                spacing: Theme.space3
                UiText { text: i18n.t1("analysis.compare.table_title"); role: "bodyStrong" }
                DataTable {
                    objectName: "compare.table"
                    width: parent.width
                    rowHeight: 40
                    columns: root.tableColumns(width)
                    rows: root.tableRows()
                }
            }
        }
    }
}
