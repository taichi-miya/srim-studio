import QtQuick
import Theme
import components
import ".."

// 右：選んだ層（被覆 SiO₂ の層 1 8YSZ）。ここは今までのインスペクターと同じ役目（値の編集と出典）。
Column {
    width: parent.width

    InspectorHeader { title: "層 1　8YSZ"; subtitle: "被覆 SiO2 ／ 層 1" }

    Section {
        title: "基本"
        PropRow { id: r1; label: "化学式"; TextField { y: r1.fieldY; width: 220; value: "Zr0.852Y0.148O1.926"; fontRole: "sans" } }
        PropRow { id: r2; label: "厚さ"; NumberField { y: r2.fieldY; width: 112; value: "0.6"; unit: "µm" } }
        PropRow { id: r3; label: "密度"; NumberField { y: r3.fieldY; width: 112; value: "5.97"; unit: "g/cm³" } }
        PropRow {
            id: r4
            label: "絵"
            Row {
                y: Math.round((r4.minHeight - 22) / 2)
                spacing: 8
                Tag { text: "斜線あり" }
                MixedText { anchors.verticalCenter: parent.verticalCenter; text: "5 g/cm³ を超えるため"; role: "caption"; muted: true }
            }
        }
    }

    Section {
        title: "元素"
        note: "3 つ"
        Repeater {
            model: [ { "e": "Zr", "r": "0.852", "d": "40" }, { "e": "Y", "r": "0.148", "d": "36" }, { "e": "O", "r": "1.926", "d": "50" } ]
            Item {
                required property var modelData
                width: parent.width - 32; height: 36
                UiText { anchors.verticalCenter: parent.verticalCenter; text: modelData.e; role: "bodyStrong" }
                UiText { x: 56; anchors.verticalCenter: parent.verticalCenter; text: "原子比"; role: "caption"; muted: true }
                UiText { x: 104; anchors.verticalCenter: parent.verticalCenter; text: modelData.r; numeric: true }
                MixedText { x: 184; anchors.verticalCenter: parent.verticalCenter; text: "E_d"; underscores: true; role: "caption"; muted: true }
                Quantity { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; value: modelData.d; unit: "eV" }
            }
        }
        MixedText { text: "E_d の値と文献は、元素の行を押すとここに開く（今と同じ）"; role: "caption"; muted: true; underscores: true }
    }

    Section {
        title: "この材料を使うバッチ"
        note: "このタブ 3 件"
        MixedText { text: "1・3・5 MeV Si → 被覆 SiO2　エネルギー系列（未実行）"; role: "caption" }
        Item { width: 1; height: 4 }
        MixedText { text: "変えると、未実行のバッチだけに効きます"; role: "caption"; muted: true }
    }
}
