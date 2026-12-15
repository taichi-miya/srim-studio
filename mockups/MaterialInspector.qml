import QtQuick
import Theme
import components

// 右：選んだ元素（SiO₂ の層 1 の O）。E_d の文献の一覧はここで開く（モーダルにしない）。
Column {
    width: parent.width

    InspectorHeader { title: "O"; trailing: "酸素"; subtitle: "SiO2 ／ 層 1 ／ O" }

    Section {
        title: "基本"
        PropRow {
            id: r1
            label: "E_d"
            NumberField { y: r1.fieldY; width: 112; value: "50"; unit: "eV"; editing: true }
        }
        PropRow {
            id: r2
            label: "出典"
            Column {
                y: r2.textY
                spacing: 2
                MixedText { text: "Zinkle & Kinoshita 1997" }
                MixedText { text: "Table 3（Al2O3 での値）"; role: "caption"; muted: true }
            }
        }
        PropRow {
            id: r3
            label: "段階"
            Row {
                y: Math.round((r3.minHeight - 22) / 2)
                spacing: 8
                Tag { text: "似た物質の値" }
                MixedText { anchors.verticalCenter: parent.verticalCenter; text: "元素の値がないため"; role: "caption"; muted: true }
            }
        }
        PropRow {
            id: r4
            label: "原子比"
            NumberField { y: r4.fieldY; width: 112; value: "2" }
        }
    }

    Section {
        title: "E_d の文献"
        note: "候補 5 件（すべて）"
        MixedText {
            text: "O は元素の値がないので、酸化物の値からおすすめ"
            role: "caption"
            muted: true
        }
        Item { width: 1; height: 8 }
        Segmented { width: parent.width - 32; small: true; model: ["すべて", "実験", "計算", "評価値"]; currentIndex: 0 }
        Item { width: 1; height: 6 }
        Repeater {
            model: [
                { "v": "50", "m": "Al2O3", "on": true },
                { "v": "55", "m": "MgO" },
                { "v": "55", "m": "ZnO" },
                { "v": "60", "m": "MgAl2O4" },
                { "v": "20", "m": "UO2" }
            ]
            Item {
                id: rec
                required property int index
                required property var modelData
                width: parent.width - 32
                height: 72
                Rectangle { x: -8; width: parent.width + 16; height: parent.height - 2; y: 1; radius: Theme.radiusS; color: rec.modelData.on ? Theme.selection : "transparent" }
                Rectangle { y: parent.height - 1; width: parent.width; height: 1; color: Theme.line; visible: rec.index < 4 && !rec.modelData.on }
                Quantity { id: val; y: 10; value: rec.modelData.v; unit: "eV"; strong: true }
                MixedText { id: mat; x: 64; anchors.baseline: val.baseline; text: rec.modelData.m + " での値" }
                Tag { visible: rec.modelData.on === true; anchors.left: mat.right; anchors.leftMargin: 8; anchors.verticalCenter: mat.verticalCenter; text: "おすすめ"; accent: true }
                Loader {
                    anchors.right: parent.right
                    y: 6
                    sourceComponent: rec.modelData.on ? appliedC : applyC
                }
                Component { id: appliedC; Row { spacing: 4; height: 28; Icon { name: "check"; color: Theme.accent; anchors.verticalCenter: parent.verticalCenter } UiText { text: "適用中"; role: "caption"; medium: true; color: Theme.accent; anchors.verticalCenter: parent.verticalCenter } } }
                Component { id: applyC; AppButton { kind: "secondary"; compact: true; text: "適用"; hovered: rec.index === 1 } }
                MixedText { y: 32; text: "評価値　方位 不明　Table 3"; role: "caption"; muted: true }
                MixedText { y: 50; text: "Zinkle & Kinoshita 1997　引用 522（12/10 取得）"; role: "caption"; muted: true }
            }
        }
    }

    Section {
        title: "詳細"
        note: "lattice・surface"
        expanded: false
    }
}
