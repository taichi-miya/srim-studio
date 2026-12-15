import QtQuick
import QtQuick.Templates as T
import Theme
import components

// 結果を 1 件分析しているときのインスペクター。照射量 Φ → 深さの範囲 → きまり → ナノインデンテーション → マイクロピラー
// → 照射の計画 → 結果の情報。きまりの値は小さな欄で直せて、根拠が無ければ「仮の既定値」と出す。
Item {
    id: root
    objectName: "analysisInspector"
    readonly property var an: backend.analysis
    readonly property var info: backend.inspector
    readonly property bool ok: info !== null && info !== undefined && info.kind === "result"
    readonly property var ind: an.indent
    readonly property bool hasInd: ind.hMaxNm !== undefined
    readonly property var pil: an.pillar
    readonly property bool hasPil: pil.heightUm !== undefined
    readonly property var po: an.planOut
    // ディグレーダーの結果：ビームが試料に当たる時間の割合（遮蔽のスロットの間は当たらない）
    readonly property string dutyText: po.duty === undefined ? "" : (Math.abs(po.duty * 6 - Math.round(po.duty * 6)) < 1e-9 && po.duty < 1
                                       ? Math.round(po.duty * 6) + "/6" : (100 * po.duty).toFixed(1) + " %")
    readonly property var pl: an.plan
    readonly property string mode: pl.mode !== undefined ? pl.mode : "dpa"
    readonly property var modes: ["dpa", "phi", "time"]
    property var planHints: ({})

    function rule(key) {
        var rs = an.rules;
        for (var i = 0; i < rs.length; i++) if (rs[i].key === key) return rs[i];
        return null;
    }
    function ruleValue(key) { var r = rule(key); return r ? r.value : 0 }
    function nm(v) { return v >= 100 ? v.toFixed(0) : v.toFixed(1) }
    function depthText(r) { return r.fromUm.toFixed(2) + "–" + r.toUm.toFixed(2) }
    function setPlan(key, t) {
        var h = Object.assign({}, planHints);
        h[key] = an.setPlan(key, t);
        planHints = h;
    }
    // 欄に入れた値が悪いときの理由。空の欄は「まだ入れていない」だけなので、赤くしない
    function planHint(key) {
        if (planHints[key]) return planHints[key];
        var v = key === "time_s" ? pl.time_s : key === "target_dpa" ? pl.target_dpa : pl[key];
        return v !== undefined && v !== "" ? (an.planErrors[key] || "") : "";
    }
    property string _rid: ""
    Connections {
        target: root.an
        function onChanged() { if (root.an.resultId !== root._rid) { root._rid = root.an.resultId; root.planHints = ({}) } }
    }

    // きまりの 1 行：名前・小さな欄・（仮のときだけ）「仮の既定値」・出典の弱い文字
    component RuleRow: Item {
        id: rr
        required property string key
        property string hint: ""
        readonly property var r: root.rule(key)
        width: parent ? parent.width - (parent.leftPadding || 0) - (parent.rightPadding || 0) : 336
        visible: r !== null
        height: visible ? col.height + Theme.space2 : 0
        Column {
            id: col
            width: parent.width
            spacing: 4
            MixedText { width: parent.width; text: rr.r ? rr.r.label : ""; formulas: false; maxWidth: width; role: "caption" }
            Row {
                spacing: Theme.space2
                NumberField {
                    objectName: "rule." + rr.key
                    width: 96
                    value: rr.r ? String(rr.r.value) : ""
                    unit: rr.r ? rr.r.unit : ""
                    hint: rr.hint
                    hintDanger: true
                    onEdited: (t) => rr.hint = root.an.setRule(rr.key, t, "")   // 値を変えたら、前の出典は付けない（仮に戻る）
                }
                Tag { objectName: "rule." + rr.key + ".tag"; anchors.verticalCenter: parent.verticalCenter; visible: rr.r !== null && rr.r.provisional; text: "仮の既定値" }
            }
            Item { width: 1; height: rr.hint !== "" ? 18 : 0 }
            TextField {   // 根拠（出典）を入れると「仮の既定値」が消える
                objectName: "rule." + rr.key + ".sourceField"
                width: parent.width
                value: rr.r && !rr.r.provisional ? rr.r.source : ""
                placeholder: "出典を入れると「仮」が消えます"
                onEdited: (t) => rr.hint = root.an.setRule(rr.key, rr.r ? String(rr.r.value) : "", t)
            }
            UiText {
                objectName: "rule." + rr.key + ".source"
                visible: rr.r !== null && rr.r.source !== "" && rr.r.provisional
                width: parent.width
                wrapMode: Text.Wrap
                text: rr.r ? "出典：" + rr.r.source : ""
                role: "caption"; muted: true
            }
        }
    }

    MixedText {
        id: head
        x: Theme.space4; y: Theme.space4
        width: parent.width - 2 * Theme.space4
        text: root.an.title
        role: "title"
        maxWidth: width
    }
    UiText {
        id: sub
        x: Theme.space4
        y: head.y + head.height + 4
        text: root.ok ? "結果　" + String(root.info.created).slice(0, 10) + "　" + String(root.info.n_ions).replace(/\B(?=(\d{3})+(?!\d))/g, ",") + " 個" : ""
        muted: true
    }

    Flickable {
        anchors.fill: parent
        anchors.topMargin: sub.y + sub.height + Theme.space2
        anchors.bottomMargin: 72
        contentWidth: width
        contentHeight: col.height
        clip: true
        T.ScrollBar.vertical: AppScrollBar {}
        boundsBehavior: Flickable.StopAtBounds
        Column {
            id: col
            width: parent.width

            // 照射量 Φ
            Item {
                width: parent.width
                height: 40 + (phiField.hint !== "" ? 22 : 0)
                MixedText { x: Theme.space4; y: 8; text: "照射量 Φ"; muted: true }
                NumberField {
                    id: phiField
                    objectName: "analysis.phi"
                    x: 112; y: 6
                    width: parent.width - 112 - Theme.space4
                    value: root.an.phiText
                    unit: "ions/cm²"
                    hint: root.an.phiError
                    hintDanger: true
                    onEdited: (t) => root.an.setPhi(t)
                }
            }

            // 照射の計画（いちばん上に開いて置く）。既定は「目標 dpa から」：目標の dpa と深さの範囲、ビーム電流・価数・面積から、
            // 必要な照射量 Φ・照射時間・dpa 速度・出力密度を出す。出力にホバーすると中央の計算の流れの箱が光る
            Section {
                id: planSection
                objectName: "analysis.planSection"
                title: "照射の計画"
                note: ["目標 dpa から", "Φ から", "時間から"][root.modes.indexOf(root.mode)]
                      + (root.po.timeText !== undefined && root.po.timeText !== "—" ? "　必要な時間 " + root.po.timeText : "")
                Segmented {
                    objectName: "plan.mode"
                    width: parent.width - 2 * Theme.space4
                    small: true
                    model: ["目標 dpa から", "Φ から", "時間から"]
                    currentIndex: Math.max(0, root.modes.indexOf(root.mode))
                    onActivated: (i) => root.an.setPlanMode(root.modes[i])
                }
                Item { width: 1; height: Theme.space3 }
                // 目標 dpa と、その dpa をどの深さの範囲の平均にするか
                Column {
                    visible: root.mode === "dpa"
                    width: parent.width - 2 * Theme.space4
                    spacing: 4
                    MixedText { text: "目標の dpa（どの深さの平均か）"; role: "caption"; muted: true; formulas: false }
                    Flow {
                        objectName: "plan.regions"
                        width: parent.width
                        spacing: Theme.space1
                        Repeater {
                            model: root.an.regions.filter(function (r) { return r.kind !== "pillar" })
                            Rectangle {
                                id: rchip
                                required property var modelData
                                readonly property bool on: root.po.regionId === modelData.id
                                objectName: "plan.region." + modelData.id
                                width: rlab.implicitWidth + 2 * Theme.space2
                                height: 26
                                radius: Theme.radiusXS
                                color: on ? Theme.selection : (rh.hovered ? Theme.hover : "transparent")
                                border.width: on ? 2 : Theme.lineWidth
                                border.color: on ? Theme.accent : Theme.line
                                HoverHandler { id: rh }
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.an.setPlanRegion(rchip.modelData.id) }
                                MixedText {
                                    id: rlab
                                    anchors.centerIn: parent
                                    text: rchip.modelData.name + (rchip.modelData.representative ? "（代表）" : "")
                                    role: "caption"
                                    formulas: false
                                    medium: rchip.on
                                    color: rchip.on ? Theme.accent : Theme.text
                                }
                            }
                        }
                    }
                    Row {
                        spacing: Theme.space2
                        NumberField {
                            objectName: "plan.target_dpa"
                            width: 140
                            value: root.pl.target_dpa || ""
                            unit: "dpa"
                            hint: root.planHint("target_dpa")
                            hintDanger: true
                            onEdited: (t) => root.setPlan("target_dpa", t)
                        }
                        Quantity {
                            anchors.verticalCenter: parent.verticalCenter
                            visible: root.po.regionFromUm !== undefined && root.po.regionFromUm !== null
                            value: visible ? root.po.regionFromUm.toFixed(2) + "–" + root.po.regionToUm.toFixed(2) : ""
                            unit: "µm の平均"
                            muted: true
                        }
                    }
                    Item { width: 1; height: root.planHint("target_dpa") !== "" ? 18 : 0 }
                }
                Column {
                    visible: root.mode === "time"
                    spacing: 4
                    MixedText { text: "照射時間"; role: "caption"; muted: true; formulas: false }
                    NumberField {
                        objectName: "plan.time_s"
                        width: 140
                        value: root.pl.time_s || ""
                        unit: "s"
                        hint: root.planHint("time_s")
                        hintDanger: true
                        onEdited: (t) => root.setPlan("time_s", t)
                    }
                    Item { width: 1; height: 18 }
                }
                Item { width: 1; height: Theme.space2 }
                Row {
                    spacing: Theme.space2
                    Repeater {
                        model: [{ "k": "current_uA", "t": "ビーム電流 I", "u": "µA" }, { "k": "charge", "t": "電荷状態 q", "u": "" },
                                { "k": "area_cm2", "t": "照射面積 A", "u": "cm²" }]
                        Column {
                            required property var modelData
                            spacing: 4
                            MixedText { text: modelData.t; role: "caption"; muted: true; formulas: false }
                            NumberField {
                                objectName: "plan." + modelData.k
                                width: Math.floor((planSection.width - 2 * Theme.space4 - 2 * Theme.space2) / 3)
                                value: root.pl[modelData.k] !== undefined ? root.pl[modelData.k] : ""
                                unit: modelData.u
                                // q を入れていなければ、どこから来た値か（「ビームの価数（3+）」）を弱い色で。空にすると既定に戻る
                                hint: root.planHint(modelData.k) || (modelData.k === "charge" ? (root.pl.chargeNote || "") : "")
                                hintDanger: root.planHint(modelData.k) !== ""
                                onEdited: (t) => root.setPlan(modelData.k, t)
                            }
                        }
                    }
                }
                Item { width: 1; height: 28 }
                // 出力。ホバーすると、中央の計算の流れの対応する箱と矢印が強調される。下の小さな字は求め方
                component OutRow: Item {
                    id: orow
                    property string out: ""
                    property string label: ""
                    property string how: ""
                    default property alias content: slot.data
                    width: parent.width - 2 * Theme.space4
                    height: 48
                    objectName: "planOut." + out
                    Rectangle { anchors.fill: parent; radius: Theme.radiusS; color: Theme.selection; visible: hh.hovered }
                    HoverHandler { id: hh; onHoveredChanged: root.an.hoverOutput = hovered ? orow.out : (root.an.hoverOutput === orow.out ? "" : root.an.hoverOutput) }
                    MixedText { x: 8; y: 6; text: orow.label; color: hh.hovered ? Theme.accent : Theme.textMuted; formulas: false }
                    MixedText { objectName: "planOut." + orow.out + ".how"; x: 8; y: 27; text: orow.how; role: "caption"; muted: true; formulas: false; underscores: false }
                    Item { id: slot; x: 0; y: 0; width: parent.width; height: 30 }
                }
                OutRow {
                    visible: root.mode !== "phi"
                    out: "phi"; label: root.mode === "dpa" ? "必要な照射量 Φ" : "照射量 Φ"
                    how: root.mode === "dpa" ? "目標 dpa ÷（" + (root.po.regionName || "") + " の 1 ions/cm² あたりの dpa）" : "φ × 照射時間"
                    NumParts { anchors.right: parent.right; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter; m: root.po.phi ? root.po.phi.m : "—"; e: root.po.phi ? root.po.phi.e : ""; unit: "ions/cm²"; strong: true }
                }
                OutRow {
                    out: "flux"; label: "粒子フラックス φ"; how: "I ÷（q × 電気素量 × A）"
                    NumParts { anchors.right: parent.right; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter; m: root.po.flux ? root.po.flux.m : "—"; e: root.po.flux ? root.po.flux.e : ""; unit: "ions/(cm²·s)" }
                }
                OutRow {
                    out: "time"; label: "必要な時間"; how: root.po.duty !== undefined ? "Φ ÷（φ × 当たる時間 " + root.dutyText + "）" : "Φ ÷ φ"
                    MixedText { objectName: "planOut.time.value"; anchors.right: parent.right; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter; text: root.po.timeText !== undefined ? root.po.timeText : "—"; formulas: false; medium: true }
                }
                UiText {
                    objectName: "planOut.duty"
                    visible: root.po.duty !== undefined
                    x: 8
                    width: parent.width - 2 * Theme.space4 - 16
                    wrapMode: Text.Wrap
                    role: "caption"; color: Theme.accent
                    text: "ディグレーダー：ビームが試料に当たる時間は " + root.dutyText + "（遮蔽のスロットの間は当たらない）。必要な時間はその分だけ長くしてあります"
                }
                OutRow {
                    out: "dpa_rate"; label: "dpa 速度（" + (root.po.regionName || root.an.header.repName || "") + "）"
                    how: root.po.duty !== undefined ? "φ × 当たる時間 ×（1 ions/cm² あたりの dpa）" : "φ ×（1 ions/cm² あたりの dpa）"
                    NumParts { anchors.right: parent.right; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter; m: root.po.dpaRate ? root.po.dpaRate.m : "—"; e: root.po.dpaRate ? root.po.dpaRate.e : ""; unit: "dpa/s" }
                }
                OutRow {
                    id: powerRow
                    out: "power"; label: "ビームの出力密度 P"; how: "ビームのエネルギー E × φ"
                    // 目安と比べるのは、設定で「ビームの出力密度の目安」を入れたときだけ（既定は無し。値はいつも出す。本人 2026-12-12）
                    readonly property bool known: root.po.powerOk !== null && root.po.powerOk !== undefined
                    Row {
                        anchors.right: parent.right; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter
                        spacing: 8
                        Icon { visible: powerRow.known && root.po.powerOk; name: "check"; color: Theme.success; anchors.verticalCenter: parent.verticalCenter }
                        UiText {
                            objectName: "planOut.power.verdict"
                            visible: powerRow.known
                            anchors.verticalCenter: parent.verticalCenter
                            readonly property string lim: String(root.ruleValue("beam_power_warn_W_cm2"))
                            text: root.po.powerOk ? "目安 " + lim + " 未満" : "目安 " + lim + " W/cm² を超えています"
                            role: "caption"
                            color: root.po.powerOk ? Theme.success : Theme.danger
                        }
                        NumParts { anchors.verticalCenter: parent.verticalCenter; m: root.po.powerWcm2 ? root.po.powerWcm2.m : "—"; e: root.po.powerWcm2 ? root.po.powerWcm2.e : ""; unit: "W/cm²"; strong: true }
                    }
                }
                AppButton {
                    objectName: "plan.showFlow"
                    compact: true; kind: "quiet"; icon: "chart"
                    text: "求め方を計算の流れで見る"
                    onClicked: root.an.showFlow()
                }
            }

            Section {
                objectName: "analysis.regionsSection"
                title: "深さの範囲"
                note: root.an.regions.length + " 件"
                trailing: Component {
                    AppButton {
                        objectName: "analysis.addRegion"
                        compact: true; kind: "quiet"; icon: "plus"; text: "範囲を足す"
                        onClicked: root.an.addRegion()
                    }
                }
                UiText { text: "● は平均 dpa に使う範囲（押して選ぶ）"; role: "caption"; muted: true }
                Item { width: 1; height: Theme.space2 }
                Repeater {
                    model: root.an.regions
                    Item {
                        id: row
                        required property var modelData
                        readonly property bool selected: modelData.id === root.an.selectedRegion
                        objectName: "region." + modelData.id
                        width: parent.width - 2 * Theme.space4
                        height: 58
                        Rectangle { anchors.fill: parent; radius: Theme.radiusS; color: row.selected ? Theme.selection : "transparent" }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.an.selectRegion(row.modelData.id) }
                        Rectangle {   // 代表の印
                            objectName: "region." + row.modelData.id + ".rep"
                            x: 4; y: 8; width: 20; height: 20; radius: 10
                            color: "transparent"
                            border.width: 1.5
                            border.color: row.modelData.representative ? Theme.accent : Theme.textMuted
                            Rectangle { anchors.centerIn: parent; width: 10; height: 10; radius: 5; color: Theme.accent; visible: row.modelData.representative }
                            MouseArea { anchors.fill: parent; anchors.margins: -4; cursorShape: Qt.PointingHandCursor; onClicked: root.an.setRepresentative(row.modelData.id) }
                        }
                        MixedText { x: 32; y: 7; width: parent.width - 32 - 66 - 90; text: row.modelData.name; maxWidth: width; medium: row.selected; formulas: false }
                                        NumParts {
                            x: parent.width - 66 - implicitWidth; y: 7
                            m: row.modelData.dpa.m; e: row.modelData.dpa.e; role: "caption"; strong: true
                        }
                        UiText { x: parent.width - implicitWidth - 6; y: 9; text: row.modelData.atPct; role: "caption"; numeric: true; muted: true }
                        Row {
                            x: 32; y: 34
                            spacing: Theme.space3
                            UiText { objectName: "region." + row.modelData.id + ".depth"; text: root.depthText(row.modelData); role: "caption"; numeric: true; muted: true }
                            UiText {
                                objectName: "region." + row.modelData.id + ".ratio"
                                visible: row.modelData.edgeRatio !== null && row.modelData.edgeRatio !== undefined
                                text: visible ? "プラトーの端は表面の " + row.modelData.edgeRatio.toFixed(2) + " 倍" : ""
                                role: "caption"; color: Theme.accent
                            }
                            UiText {
                                objectName: "region." + row.modelData.id + ".reset"
                                visible: row.modelData.manual && row.modelData.auto
                                text: "自動に戻す"; role: "caption"; medium: true; color: Theme.accent
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.an.resetRegion(row.modelData.id) }
                            }
                            UiText {
                                objectName: "region." + row.modelData.id + ".remove"
                                visible: row.modelData.removable
                                text: "消す"; role: "caption"; medium: true; color: Theme.danger
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.an.removeRegion(row.modelData.id) }
                            }
                        }
                    }
                }
                UiText {
                    objectName: "analysis.surfaceNote"
                    width: parent.width - 2 * Theme.space4
                    wrapMode: Text.Wrap
                    text: "「表面」は、最初の " + Math.round(root.ruleValue("plateau_surface_bins")) + " ビンの平均です"
                    role: "caption"; muted: true
                }
            }

            Section {
                objectName: "analysis.rulesSection"
                title: "範囲の決め方のきまり"
                note: "プラトー " + root.ruleValue("plateau_factor") + " 倍・端 "
                      + (root.ruleValue("damage_edge_mode") === "peak" ? "ピーク深さ" : Math.round(root.ruleValue("damage_edge_fraction") * 1000) / 10 + " %")
                expanded: false
                RuleRow { key: "plateau_factor" }
                RuleRow { key: "plateau_surface_bins" }
                RuleRow { key: "plateau_rp_cap" }
                RuleRow { key: "plateau_min_width" }
                RuleRow { key: "peak_fraction" }
                RuleRow { key: "damage_smooth_bins" }
            }

            Section {
                id: indentSection
                objectName: "analysis.indentSection"
                title: "ナノインデンテーション"
                note: root.hasInd ? "h_max " + root.nm(root.ind.hMaxNm) + " nm" : ""
                // t の決め方と k を並べて出す：t を変えると h_max（= t/k）が変わる
                MixedText { width: parent.width - 2 * Theme.space4; text: "損傷層の端 t の決め方"; role: "caption"; muted: true; formulas: false }
                Item { width: 1; height: 4 }
                Segmented {
                    objectName: "rule.damage_edge_mode"
                    width: parent.width - 2 * Theme.space4
                    small: true
                    model: ["ピークの何割まで下がる深さ", "ピークの深さ"]
                    currentIndex: root.ruleValue("damage_edge_mode") === "peak" ? 1 : 0
                    onActivated: (i) => root.an.setRule("damage_edge_mode", i === 0 ? "fraction" : "peak", "")
                }
                Item { width: 1; height: Theme.space2 }
                UiText {
                    objectName: "indent.tLabel"
                    width: parent.width - 2 * Theme.space4
                    wrapMode: Text.Wrap
                    text: root.hasInd ? root.ind.tLabel : ""
                    medium: true
                }
                Item { width: 1; height: Theme.space2 }
                RuleRow { visible: root.ruleValue("damage_edge_mode") !== "peak"; key: "damage_edge_fraction" }
                RuleRow { key: "indent_plastic_factor" }
                RuleRow { key: "indent_strict_factor" }
                RuleRow { key: "indent_safe_divisor" }
                PropRow {
                    id: ih
                    visible: root.hasInd
                    label: "押し込みの上限 h_max"
                    labelWidth: 150
                    Quantity { objectName: "indent.hMax"; x: 0; y: ih.textY; value: root.hasInd ? root.nm(root.ind.hMaxNm) : ""; unit: "nm"; strong: true }
                    UiText { x: 80; y: ih.textY; text: "= t / k（図の実線）"; role: "caption"; muted: true }
                }
                // 厳しい側の上限（Geng 2024 の R ＝ 3a をこちらで換算）。図の破線（本人の決定 2026-12-15・案 C）
                PropRow {
                    id: ist
                    visible: root.hasInd && root.ind.strictNm !== undefined
                    label: "厳しい側の線 t/" + (root.hasInd && root.ind.strictK !== undefined ? root.ind.strictK : "")
                    labelWidth: 150
                    Quantity { objectName: "indent.strict"; x: 0; y: ist.textY; value: root.hasInd && root.ind.strictNm !== undefined ? root.nm(root.ind.strictNm) : ""; unit: "nm" }
                    UiText { x: 80; y: ist.textY; text: "図の破線"; role: "caption"; muted: true }
                }
                PropRow {
                    id: is
                    visible: root.hasInd
                    label: "安全側の線 t/" + Math.round(root.ruleValue("indent_safe_divisor"))
                    labelWidth: 150
                    Quantity { objectName: "indent.safe"; y: is.textY; value: root.hasInd ? root.nm(root.ind.safeNm) : ""; unit: "nm" }
                }
                PropRow {
                    id: im
                    visible: root.hasInd
                    label: "下限（表示だけ）"
                    labelWidth: 150
                    Quantity { objectName: "indent.min"; y: im.textY; value: root.hasInd ? root.nm(root.ind.minNm) : ""; unit: "nm" }
                }
                PropRow {
                    id: ip
                    visible: root.hasInd
                    label: "塑性域 k·h"
                    labelWidth: 150
                    Quantity { objectName: "indent.plastic"; y: ip.textY; value: root.hasInd ? root.ind.plasticUm.toFixed(2) : ""; unit: "µm" }
                }
                PropRow {
                    id: ipd
                    visible: root.hasInd
                    label: "塑性域の平均（半球の体積平均）"
                    labelWidth: 150
                    minHeight: 40
                    NumParts {
                        objectName: "indent.plasticDpa"
                        y: ipd.textY
                        m: root.hasInd ? root.ind.plasticDpa.m : ""; e: root.hasInd ? root.ind.plasticDpa.e : ""; unit: "dpa"; strong: true
                    }
                }
                Row {
                    visible: root.hasInd
                    x: 150
                    spacing: 4
                    UiText { text: "0〜h の単純平均"; role: "caption"; muted: true }
                    NumParts { objectName: "indent.plasticDpaSimple"; m: root.hasInd ? root.ind.plasticDpaSimple.m : ""; e: root.hasInd ? root.ind.plasticDpaSimple.e : ""; unit: "dpa"; role: "caption"; muted: true }
                }
                UiText {
                    visible: root.hasInd
                    width: parent.width - 2 * Theme.space4
                    wrapMode: Text.Wrap
                    text: "t の定義を変えると h_max が変わります。文献の k は、使った t と組みです（Song 2020 は分布の終わり、Kareer 2018 はピークの深さ）。"
                          + "厳しい側の線は、Geng 2024 の塑性域の半径 R ＝ 3a（a ＝ h/tan 19.7°）を、こちらで h に換算したもの（約 8.4h）です。"
                    role: "caption"; muted: true
                }
            }

            Section {
                id: pillarSection
                objectName: "analysis.pillarSection"
                title: "マイクロピラー"
                note: root.hasPil ? "直径 " + root.pil.diameterUm.toFixed(2) + " µm（縦横比 " + root.ruleValue("pillar_aspect") + " : 1）" : ""
                expanded: false
                onToggled: (open) => { if (open && backend.tour) backend.tour.report("pillar_open", true) }
                PropRow {
                    id: ph
                    visible: root.hasPil
                    label: "高さ"
                    Quantity { y: ph.textY; value: root.hasPil ? root.pil.heightUm.toFixed(2) : ""; unit: "µm" }
                }
                PropRow {
                    id: pd
                    visible: root.hasPil
                    label: "直径"
                    Quantity { y: pd.textY; value: root.hasPil ? root.pil.diameterUm.toFixed(2) : ""; unit: "µm" }
                }
                PropRow {
                    id: pr
                    visible: root.hasPil
                    label: "上端と下端の dpa の比"
                    labelWidth: 150
                    Quantity { objectName: "pillar.ratio"; y: pr.textY; value: root.hasPil ? root.pil.dpaRatioText : "" }
                }
                Repeater {
                    model: root.hasPil ? root.pil.warnings : []
                    UiText {
                        required property int index
                        required property string modelData
                        objectName: "pillar.warning." + index
                        width: parent.width - 2 * Theme.space4
                        wrapMode: Text.Wrap
                        text: modelData
                        role: "caption"; color: Theme.danger
                    }
                }
                Item { width: 1; height: Theme.space2 }
                RuleRow { key: "pillar_aspect" }
                RuleRow { key: "pillar_height_fraction" }
                RuleRow { key: "pillar_min_diameter_um" }
                RuleRow { key: "pillar_uniform_ratio_max" }
            }

            ResultInfo { showBasic: false }
        }
    }

    AppButton {
        objectName: "result.duplicate"
        x: Theme.space4
        y: parent.height - height - Theme.space4
        width: parent.width - 2 * Theme.space4
        kind: "secondary"; icon: "copy"; text: "複製して新しく作る"; keys: ["Ctrl", "D"]   // 強調は中央の「分析を書き出す」だけ
        onClicked: backend.runCommand("sel.duplicate")
    }
}
