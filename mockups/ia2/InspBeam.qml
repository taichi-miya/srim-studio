import QtQuick
import Theme
import components
import ".."

// 右：選んだビーム（3 MeV Si）。値の出典と、このビームを使ったバッチ。
Column {
    width: parent.width

    InspectorHeader { title: "3 MeV Si"; subtitle: "ビーム　棚 ／ 3 MeV Si" }

    Section {
        title: "基本"
        PropRow { id: r1; label: "イオン"; MixedText { y: r1.textY; text: "Si（Z 14）" } }
        PropRow { id: r2; label: "質量"; Quantity { y: r2.textY; value: "27.977"; unit: "amu" } }
        PropRow { id: r3; label: "出典"; MixedText { y: r3.textY; text: "既定（SRIM の原子データ）" } }
    }
    Section {
        title: "試し撃ち"
        note: "200 個　11:05"
        PropRow { id: s1; label: "止まる深さ"; MixedText { y: s1.textY; text: "1.70 ± 0.17 µm"; color: Theme.accent; medium: true } }
        PropRow { id: s2; label: "1 イオン"; MixedText { y: s2.textY; text: "0.83 秒（1 本あたり）" } }
        MixedText { width: 320; text: "R_p は見本の仮の値（計算していない）"; role: "caption"; muted: true; underscores: true; maxWidth: 336 }
    }
    Section {
        title: "このビームを使ったバッチ"
        note: "履歴 11 件"
        Repeater {
            model: [ "3 MeV Si → 被覆 SiO2　エネルギー系列（未実行）", "3 MeV Si → SiO2　4 材料の比較（昨日）", "3 MeV Si → Al2O3　4 材料の比較（昨日）" ]
            Item { required property string modelData; width: 320; height: 28
                MixedText { anchors.verticalCenter: parent.verticalCenter; text: modelData; role: "caption" } }
        }
    }
}
