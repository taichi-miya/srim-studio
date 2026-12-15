import QtQuick
import Theme
import components

// 中央：材料（SiO₂）。断面図と、層の元素表。元素の行 O を選んでいる。
Item {
    id: view
    readonly property int pad: Theme.space6

    // 見出し
    MixedText { id: title; x: view.pad; y: 24; text: "SiO2"; role: "heading" }
    Tag { anchors.left: title.right; anchors.leftMargin: 12; anchors.verticalCenter: title.verticalCenter; text: "化合物（酸化物）" }
    Row {
        anchors.right: parent.right
        anchors.rightMargin: view.pad
        anchors.verticalCenter: title.verticalCenter
        spacing: 8
        AppButton { kind: "secondary"; icon: "copy"; text: "複製" }
        AppButton { kind: "primary"; text: "この材料で計算を作る" }
    }

    // 要点の値
    Row {
        x: view.pad; y: 76
        spacing: 32
        Row { spacing: 8; UiText { text: "厚さ"; muted: true } Quantity { value: "3.0"; unit: "µm"; strong: true } }
        Row { spacing: 8; UiText { text: "密度"; muted: true } Quantity { value: "2.65"; unit: "g/cm³"; strong: true } }
        Row { spacing: 8; UiText { text: "層"; muted: true } Quantity { value: "1"; strong: true } }
        Row { spacing: 8; UiText { text: "原子数密度"; muted: true } SciNumber { mantissa: "7.97"; exponent: "22"; unit: "atoms/cm³" } }
    }
    Rectangle { x: view.pad; y: 116; width: parent.width - view.pad * 2; height: 1; color: Theme.line }

    // 断面図
    UiText { x: view.pad; y: 136; text: "断面"; role: "bodyStrong" }
    LayerStack {
        x: view.pad; y: 168
        width: 260
        height: 560
        layers: [{ "formula": "SiO2", "thickness": 3.0 }]
        total: 3.0
    }
    AppButton {
        x: view.pad + 60 - 10; y: 168 + 560 - 4
        kind: "quiet"; compact: true; icon: "plus"; text: "層を足す"
    }

    // 層の元素
    Item {
        id: elems
        x: view.pad + 300
        y: 136
        width: parent.width - x - view.pad
        height: 600

        MixedText { id: h2; text: "層 1 の元素"; role: "bodyStrong" }
        MixedText { anchors.left: h2.right; anchors.leftMargin: 8; anchors.baseline: h2.baseline; text: "SiO2　2.65 g/cm³　3.0 µm"; role: "caption"; muted: true }

        readonly property var cols: [56, 56, 72]
        Item {   // 表の見出し
            y: 32
            width: parent.width
            height: 32
            Rectangle { anchors.fill: parent; radius: Theme.radiusS; color: Theme.surfaceRaised }
            UiText { x: 12; anchors.verticalCenter: parent.verticalCenter; text: "元素"; role: "caption"; muted: true }
            UiText { x: 56 + 56 - 8 - width; anchors.verticalCenter: parent.verticalCenter; text: "原子比"; role: "caption"; muted: true }
            MixedText { x: 56 + 56 + 72 - 8 - width; anchors.verticalCenter: parent.verticalCenter; text: "E_d"; role: "caption"; muted: true }
            UiText { x: 56 + 56 + 72 + 16; anchors.verticalCenter: parent.verticalCenter; text: "出典と段階"; role: "caption"; muted: true }
        }
        Repeater {
            model: [
                { "el": "Si", "n": "1", "ed": "37", "src": "Konobeyev 2017　Table 4", "tier": "元素の値（推定値）" },
                { "el": "O", "n": "2", "ed": "50", "src": "Zinkle & Kinoshita 1997　Table 3", "tier": "似た物質の値（元素の値なし）", "sel": true }
            ]
            Item {
                id: er
                required property int index
                required property var modelData
                y: 68 + index * 60
                width: elems.width
                height: 58
                Rectangle { anchors.fill: parent; radius: Theme.radiusS; color: er.modelData.sel ? Theme.selection : "transparent" }
                Rectangle { y: parent.height + 1; width: parent.width; height: 1; color: Theme.line; visible: er.index === 0 }
                UiText { id: elT; x: 12; y: 10; text: er.modelData.el; role: "bodyStrong" }
                Quantity { x: 56 + 56 - 8 - width; anchors.baseline: elT.baseline; value: er.modelData.n }
                Quantity { x: 56 + 56 + 72 - 8 - width; anchors.baseline: elT.baseline; value: er.modelData.ed; unit: "eV"; strong: true }
                MixedText { x: 56 + 56 + 72 + 16; anchors.baseline: elT.baseline; text: er.modelData.src }
                MixedText { x: 56 + 56 + 72 + 16; y: 32; text: er.modelData.tier; role: "caption"; muted: true }
            }
        }

        // 判定
        Column {
            y: 212
            width: parent.width
            spacing: 8
            UiText { text: "判定の理由"; role: "bodyStrong" }
            UiText {
                width: parent.width
                wrapMode: Text.Wrap
                text: "O を含むので化合物（酸化物）と判定しました。はじき出しエネルギーは元素の値（Konobeyev 2017）を優先し、元素の値がない O だけ、似た物質（酸化物）の値（Zinkle & Kinoshita 1997）を使います。優先の順は設定で変えられます。"
                muted: true
            }
            InlineNotice { tone: "success"; text: "2 元素ともおすすめの値を使っています" }
            Item { width: 1; height: 20 }
            Row {
                spacing: 8
                UiText { text: "この材料を使う計算"; role: "bodyStrong" }
                MixedText { text: "4 件"; role: "caption"; muted: true; anchors.bottom: parent.bottom; anchors.bottomMargin: 2 }
            }
            Repeater {
                model: [
                    ["3 MeV Si → SiO2", "今日　未見積もり"],
                    ["1 MeV Au → SiO2", "今日　未見積もり"],
                    ["3 MeV Si → SiO2（100 個）", "12/8　完了"],
                    ["3 MeV Si → SiO2", "9/28　完了"]
                ]
                Item {
                    required property var modelData
                    width: parent.width
                    height: 36
                    Rectangle { width: parent.width; height: 1; color: Theme.line }
                    MixedText { id: cn; x: 0; anchors.verticalCenter: parent.verticalCenter; text: modelData[0]; color: Theme.accent }
                    MixedText { anchors.right: parent.right; anchors.baseline: cn.baseline; text: modelData[1]; role: "caption"; muted: true }
                }
            }
            Rectangle { width: parent.width; height: 1; color: Theme.line }
            MixedText { text: "使っている計算があるあいだは、この材料は消せません（複製はできます）"; role: "caption"; muted: true }
        }
    }
}
