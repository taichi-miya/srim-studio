import QtQuick
import Theme

// 計算を「分けて並列に走らせる」様子。左に材料とビームの組（小さな断面図）、そこから同時に走る本数ぶんの列に分かれ、
// 各列にチャンク（イオン数・種）が並び、右で 1 つの結果に合算される。数はスケジューラの計画そのもの（runctl.lanePlan）。
// 実行中はチャンクが終わった分だけ塗られ、合算中・完了で右の箱が強調される。
// plan: { total, conc, chunks, q, r, rounds, split, seedKnown, lanes: [{ lane, ions, done, chunks: [{ index, ions, seed, state }] }],
//         layers, beamLabel, angle, jobState }
Item {
    id: root
    property var plan: ({})
    readonly property bool ok: plan !== null && plan !== undefined && plan.lanes !== undefined
    readonly property var lanes: ok ? plan.lanes : []
    readonly property int nLanes: lanes.length
    readonly property int laneH: nLanes > 16 ? 10 : 28
    readonly property int laneGap: nLanes > 16 ? 2 : 4
    readonly property int setW: 200
    readonly property int mergeW: 132
    readonly property int laneX: setW + Theme.space7
    readonly property int laneW: Math.max(120, width - laneX - Theme.space7 - mergeW)
    readonly property int lanesH: Math.max(1, nLanes * (laneH + laneGap) - laneGap)
    readonly property int bodyH: Math.max(150, lanesH)
    readonly property bool merged: ok && (plan.jobState === "merging" || plan.jobState === "done")
    function thousands(n) { return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",") }
    function laneY(i) { return Math.round((bodyH - lanesH) / 2) + i * (laneH + laneGap) }
    implicitHeight: summary.height + Theme.space3 + bodyH + Theme.space2
    implicitWidth: 640

    // 1 行の要約：30,000 個 → 並列数 16 × 4 巡 = 64 チャンク（1,875 個ずつ。あまり r は先頭に 1 個ずつ）
    Column {
        id: summary
        width: parent.width
        spacing: 2
        MixedText {
            objectName: "lanes.summary"
            text: !root.ok ? "" : !root.plan.split
                  ? i18n.tn("calc.lanes.single", root.plan.total, {total: root.thousands(root.plan.total)})
                  : i18n.tn(root.plan.r > 0 ? "calc.lanes.split_extra" : "calc.lanes.split", root.plan.total,
                            {total: root.thousands(root.plan.total), lanes: root.nLanes, rounds: root.plan.rounds, chunks: root.plan.chunks,
                             per: root.thousands(root.plan.q), r: root.plan.r, per1: root.thousands(root.plan.q + 1)})
            formulas: false
            maxWidth: parent.width
        }
        UiText {
            objectName: "lanes.seedNote"
            width: parent.width
            wrapMode: Text.Wrap
            role: "caption"
            muted: true
            text: !root.ok ? "" : (root.plan.seedKnown ? i18n.t1("calc.lanes.seed_known") : i18n.t1("calc.lanes.seed_unknown"))
                  + (root.plan.measured ? "" : i18n.t1("calc.lanes.rough"))
        }
    }

    Item {
        id: body
        y: summary.height + Theme.space3
        width: parent.width
        height: root.bodyH
        Behavior on height { NumberAnimation { duration: Theme.durMid; easing.type: Theme.easing } }

        // 材料とビームの組
        Rectangle {
            id: setBox
            objectName: "lanes.set"
            width: root.setW
            height: Math.min(root.bodyH, 150)
            y: Math.round((root.bodyH - height) / 2)
            radius: Theme.radiusS
            color: "transparent"
            border.width: Theme.lineWidth
            border.color: Theme.line
            LayerStack {
                x: 4; y: 2
                width: parent.width - 8
                height: parent.height - 4
                layers: root.ok ? root.plan.layers : []
                beamLabel: root.ok ? root.plan.beamLabel : ""
                beamAngle: root.ok ? root.plan.angle : 0
                acceptDrops: false
                rulerWidth: 0
                minBand: 12
                selectedLayer: -1
                showLabels: false
                topPad: 40
                bottomPad: 4
            }
        }

        // 分かれる線と、まとまる線
        Canvas {
            id: wires
            anchors.fill: parent
            property color ink: Theme.line
            property color hot: Theme.accent
            property bool m: root.merged
            property int n: root.nLanes
            onInkChanged: requestPaint()
            onHotChanged: requestPaint()
            onMChanged: requestPaint()
            onNChanged: requestPaint()
            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()
            onPaint: {
                var c = getContext("2d"); c.reset();
                c.lineWidth = 1;
                var sx = root.setW, sy = height / 2, mx = root.laneX + root.laneW + Theme.space7;
                for (var i = 0; i < n; i++) {
                    var y = root.laneY(i) + root.laneH / 2;
                    c.strokeStyle = ink;
                    c.beginPath(); c.moveTo(sx, sy);
                    c.bezierCurveTo(sx + Theme.space5, sy, root.laneX - Theme.space5, y, root.laneX, y); c.stroke();
                    c.strokeStyle = m ? hot : ink;
                    c.beginPath(); c.moveTo(root.laneX + root.laneW, y);
                    c.bezierCurveTo(root.laneX + root.laneW + Theme.space5, y, mx - Theme.space5, sy, mx, sy); c.stroke();
                }
            }
        }

        // 列（同時に走る 1 本）：チャンクが巡の順に並ぶ。幅はイオン数に比例、終わった分だけ塗る
        Repeater {
            model: root.lanes
            Item {
                id: lane
                required property var modelData
                required property int index
                objectName: "lane." + modelData.lane
                readonly property int ions: modelData.ions
                x: root.laneX
                y: root.laneY(index)
                width: root.laneW
                height: root.laneH
                opacity: 0
                Component.onCompleted: opacity = 1
                Behavior on opacity { NumberAnimation { duration: Theme.durMid; easing.type: Theme.easing } }
                Row {
                    id: segs
                    width: parent.width
                    height: parent.height
                    spacing: 1
                    Repeater {
                        model: lane.modelData.chunks
                        Rectangle {
                            required property var modelData
                            objectName: "chunk." + modelData.index
                            width: Math.max(2, (segs.width - (lane.modelData.chunks.length - 1)) * modelData.ions / Math.max(1, lane.ions))
                            height: segs.height
                            radius: Theme.radiusXS
                            color: modelData.state === "done" ? Theme.accent
                                 : modelData.state === "running" ? Theme.alpha(Theme.accent, 0.4) : Theme.track
                            Behavior on color { ColorAnimation { duration: Theme.durMid } }
                            UiText {
                                visible: root.laneH >= 24 && parent.width > implicitWidth + 8
                                anchors.centerIn: parent
                                text: root.thousands(parent.modelData.ions) + (parent.modelData.seed !== null && parent.modelData.seed !== undefined ? i18n.t("calc.lanes.seed_suffix", {seed: parent.modelData.seed}) : "")
                                role: "caption"
                                numeric: true
                                color: parent.modelData.state === "done" ? Theme.accentText : Theme.text
                            }
                        }
                    }
                }
            }
        }

        // 合算
        Rectangle {
            objectName: "lanes.merge"
            x: root.laneX + root.laneW + Theme.space7
            width: root.mergeW
            height: 56
            y: Math.round((root.bodyH - height) / 2)
            radius: Theme.radiusS
            color: root.merged ? Theme.selection : "transparent"
            border.width: root.merged ? 2 : Theme.lineWidth
            border.color: root.merged ? Theme.accent : Theme.line
            Behavior on color { ColorAnimation { duration: Theme.durMid } }
            Column {
                anchors.centerIn: parent
                spacing: 2
                MixedText { anchors.horizontalCenter: parent.horizontalCenter; text: i18n.t1("calc.lanes.merge"); role: "caption"; medium: true; color: root.merged ? Theme.accent : Theme.text }
                MixedText { anchors.horizontalCenter: parent.horizontalCenter; text: root.ok ? i18n.tn("calc.lanes.merge_total", root.plan.total, {total: root.thousands(root.plan.total)}) : ""; role: "caption"; muted: true }
            }
        }
    }
}
