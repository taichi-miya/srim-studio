import QtQuick
import Theme
import components

// 右：分析している結果。Φ（結果のプロパティ）→ 深さの範囲（一覧）→ PIE の計画 → 照射の計画。
Column {
    id: insp
    width: parent ? parent.width : 368

    InspectorHeader { title: "3 MeV Si → SiO2"; subtitle: "結果　2026-09-28　30,000 個" }

    // Φ は結果に 1 つ。ここだけで入れる
    Item {
        width: parent.width
        height: 44
        UiText { x: 16; anchors.verticalCenter: parent.verticalCenter; text: "照射量 Φ"; muted: true }
        Rectangle {
            x: 112; anchors.verticalCenter: parent.verticalCenter
            width: parent.width - 112 - 16
            height: Theme.fieldHeight
            radius: Theme.radiusS
            color: Theme.dark ? Theme.surfaceRaised : Theme.surface
            border.width: 1
            border.color: Theme.line
            UiText { id: phiU; anchors.right: parent.right; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter; text: "ions/cm²"; role: "caption"; muted: true }
            SciNumber { anchors.right: phiU.left; anchors.rightMargin: 4; anchors.baseline: phiU.baseline; mantissa: "1.0"; exponent: "16" }
        }
    }
    Item { width: 1; height: 4 }

    // 深さの範囲（Figma のレイヤーのような一覧）
    Section {
        title: "深さの範囲"
        note: "● は平均 dpa に使う"
        trailing: Component { AppButton { kind: "quiet"; compact: true; icon: "plus"; text: "範囲を足す" } }
        Item {
            width: parent.width - 32
            height: 22
            UiText { x: 22; text: "名前"; role: "caption"; muted: true }
            UiText { x: 222 - width; text: "深さ [µm]"; role: "caption"; muted: true }
            UiText { x: 272 - width; text: "dpa"; role: "caption"; muted: true }
            UiText { x: parent.width - width; text: "at.%"; role: "caption"; muted: true }
        }
        Repeater {
            model: [
                { "n": "損傷層の全体", "r": "0.00–2.28", "d": "0.89", "c": "0.052" },
                { "n": "プラトー", "r": "0.10–0.60", "d": "0.31", "c": "< 0.001", "rep": true, "sel": true },
                { "n": "ピーク", "r": "1.80–2.10", "d": "2.09", "c": "0.193" },
                { "n": "任意", "r": "0.50–1.00", "d": "0.45", "c": "< 0.001" },
                { "n": "押し込みの塑性域", "r": "0.00–1.14", "d": "0.40", "c": "< 0.001" },
                { "n": "マイクロピラー", "r": "0.00–2.28", "d": "0.89", "c": "0.052" }
            ]
            Item {
                id: rg
                required property var modelData
                width: parent.width - 32
                height: 28
                Rectangle { x: -8; width: parent.width + 16; height: parent.height; radius: Theme.radiusS; color: rg.modelData.sel ? Theme.selection : "transparent" }
                Rectangle {   // 代表の印（ラジオ）
                    x: 2; anchors.verticalCenter: parent.verticalCenter
                    width: 12; height: 12; radius: 6
                    color: "transparent"
                    border.width: 1.5
                    border.color: rg.modelData.rep ? Theme.accent : Theme.alpha(Theme.textMuted, 0.7)
                    Rectangle { anchors.centerIn: parent; width: 6; height: 6; radius: 3; color: Theme.accent; visible: rg.modelData.rep === true }
                }
                MixedText { id: nm; x: 22; anchors.verticalCenter: parent.verticalCenter; text: rg.modelData.n; medium: rg.modelData.sel === true }
                MixedText { x: 222 - width; anchors.baseline: nm.baseline; text: rg.modelData.r; role: "caption"; numeric: true; muted: true }
                MixedText { x: 272 - width; anchors.baseline: nm.baseline; text: rg.modelData.d; numeric: true; medium: true }
                MixedText { x: parent.width - width; anchors.baseline: nm.baseline; text: rg.modelData.c; role: "caption"; numeric: true; muted: true }
            }
        }
        Item {
            width: parent.width - 32
            height: 32
            RuleLine { anchors.verticalCenter: parent.verticalCenter; pre: "損傷層の端：ピークの"; value: "10"; post: "% まで下がる深さ" }
        }
    }

    // PIE の計画：使っているナノインデンテーションだけ開く
    Section {
        title: "ナノインデンテーション"
        Item {
            width: parent.width - 32
            height: 44
            UiText { id: l1; y: 2; text: "押し込みの上限 h"; muted: true }
            Quantity { anchors.right: parent.right; anchors.baseline: l1.baseline; value: "228"; unit: "nm"; strong: true }
            RuleLine { y: 22; pre: "損傷層 2.28 µm の 1/"; value: "10"; post: "まで" }
        }
        Item {
            width: parent.width - 32
            height: 44
            UiText { id: l2; y: 2; text: "塑性域 k·h"; muted: true }
            Row {
                anchors.right: parent.right
                anchors.baseline: l2.baseline
                baselineOffset: kh.baselineOffset
                spacing: 6
                Quantity { id: kh; value: "1.14"; unit: "µm"; strong: true }
                UiText { anchors.baseline: kh.baseline; text: "　平均"; role: "caption"; muted: true }
                Quantity { anchors.baseline: kh.baseline; value: "0.40"; unit: "dpa"; strong: true }
            }
            RuleLine { y: 22; pre: "k ="; value: "5" }
        }
    }
    Section {
        title: "マイクロピラー"
        note: "直径 0.91 µm（縦横比 2.5 : 1、仮）"
        expanded: false
    }

    // 照射の計画（初めての人向け）。出力にホバーすると、中央の計算の流れの箱が光る
    Section {
        title: "照射の計画"
        trailing: Component { Segmented { width: 152; small: true; model: ["Φ から", "時間から"]; currentIndex: 0 } }
        Row {
            spacing: 8
            Repeater {
                model: [["ビーム電流 I", "0.20", "µA"], ["電荷状態 q", "2", ""], ["照射面積 A", "1.00", "cm²"]]
                Column {
                    required property var modelData
                    spacing: 4
                    MixedText { text: modelData[0]; role: "caption"; muted: true }
                    NumberField { width: 104; value: modelData[1]; unit: modelData[2] }
                }
            }
        }
        Item { width: 1; height: 8 }
        Repeater {
            model: [
                { "l": "粒子フラックス φ", "m": "6.24", "e": "11", "u": "ions/(cm²·s)", "hl": true },
                { "l": "必要な時間", "min": 267 },
                { "l": "dpa 速度（プラトー）", "m": "1.93", "e": "−5", "u": "dpa/s" },
                { "l": "ビームの出力密度 P", "v": "0.30", "u": "W/cm²", "note": "目安 1 未満" }
            ]
            Item {
                id: out
                required property var modelData
                width: parent.width - 32
                height: 30
                Rectangle { x: -8; width: parent.width + 16; height: parent.height; radius: Theme.radiusS; color: out.modelData.hl ? Theme.selection : "transparent" }
                MixedText { id: ol; anchors.verticalCenter: parent.verticalCenter; text: out.modelData.l; role: "caption"; color: out.modelData.hl ? Theme.accent : Theme.textMuted; medium: out.modelData.hl === true }
                Loader {
                    id: outV
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    sourceComponent: out.modelData.min !== undefined ? durC : out.modelData.e !== undefined ? sciC : qtyC
                }
                Row {   // 発熱の目安（仮）。超えたら危険色で「試料の温度上昇に注意」
                    visible: out.modelData.note !== undefined
                    anchors.right: outV.left
                    anchors.rightMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 4
                    Icon { name: "check"; color: Theme.success; anchors.verticalCenter: parent.verticalCenter }
                    MixedText { text: out.modelData.note || ""; role: "caption"; muted: true; anchors.verticalCenter: parent.verticalCenter }
                }
                Component { id: durC; Duration { minutes: out.modelData.min; strong: true } }
                Component { id: sciC; SciNumber { mantissa: out.modelData.m; exponent: out.modelData.e; unit: out.modelData.u } }
                Component { id: qtyC; Quantity { value: out.modelData.v; unit: out.modelData.u; strong: true } }
            }
        }
    }
}
