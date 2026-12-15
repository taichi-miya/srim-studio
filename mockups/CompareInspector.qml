import QtQuick
import Theme
import components

// 右：比べている 2 件のうち、最後に選んだ 1 件（3 MeV Si → SiO₂）。
Item {
    width: parent ? parent.width : 368
    height: parent ? parent.height : 868

    Column {
        width: parent.width

        InspectorHeader { title: "3 MeV Si → SiO2"; subtitle: "結果　2026-09-28 14:52" }

        Section {
            title: "基本"
            PropRow {
                id: a
                label: "元の計算"
                MixedText { y: a.textY; text: "3 MeV Si → SiO2（30,000 個）"; color: Theme.accent }
            }
            PropRow { id: b; label: "総空孔数"; Quantity { y: b.textY; value: "1,620"; unit: "/ion"; strong: true } }
            PropRow { id: c; label: "損傷ピーク"; Quantity { y: c.textY; value: "1.98"; unit: "µm"; strong: true } }
            PropRow { id: d; label: "平均飛程"; Quantity { y: d.textY; value: "2.04"; unit: "µm"; strong: true } }
            PropRow {
                id: e
                label: "フォルダ"
                MixedText { y: e.textY; text: "20260928_SiO2_Si_3MeV"; role: "caption"; numeric: true; width: 150 }
                AppButton { anchors.right: parent.right; y: e.fieldY; kind: "quiet"; compact: true; icon: "folder"; text: "開く" }
            }
        }

        Section {
            title: "論文用の 1 文"
            Rectangle {
                width: parent.width - 32
                height: methods.implicitHeight + 24
                radius: Theme.radiusS
                color: Theme.surfaceRaised
                UiText {
                    id: methods
                    x: 12; y: 12
                    width: parent.width - 24
                    wrapMode: Text.Wrap
                    role: "caption"
                    text: "30,000 ions of 3 MeV Si were simulated in SiO2 with SRIM-2013 (Kinchin–Pease quick calculation) as 16 independent runs with different random seeds and averaged. Displacement energies of 37 eV (Si) and 50 eV (O) were taken from Konobeyev et al. (2017) and Zinkle and Kinoshita (1997)."
                }
            }
            Item { width: 1; height: 8 }
            AppButton { kind: "secondary"; compact: true; icon: "copy"; text: "1 文をコピー" }
        }

        Section {
            title: "使った E_d"
            Repeater {
                model: [["Si", "37", "Konobeyev 2017　Table 4"], ["O", "50", "Zinkle & Kinoshita 1997　Table 3"]]
                Item {
                    required property var modelData
                    width: parent.width - 32
                    height: 30
                    UiText { id: el; y: 6; text: modelData[0]; medium: true }
                    Quantity { x: 72 - width; anchors.baseline: el.baseline; value: modelData[1]; unit: "eV" }
                    MixedText { x: 96; anchors.baseline: el.baseline; text: modelData[2]; role: "caption"; muted: true }
                }
            }
        }

        Section { title: "詳細"; note: "乱数の種・SRIM の版"; expanded: false }
    }

    // 主アクション（過去の結果から始める）
    Item {
        anchors.bottom: parent.bottom
        width: parent.width
        height: 72
        Rectangle { width: parent.width; height: 1; color: Theme.line }
        AppButton {
            x: 16
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width - 32
            kind: "primary"
            icon: "copy"
            text: "複製して新しく作る"
            keys: ["Ctrl", "D"]
        }
    }
}
