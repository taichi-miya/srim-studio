import QtQuick
import Theme
import components

// 右：選んだ計算 3 件。共通の値は編集でき、違う値は「混在」（Claude の補い）。
Column {
    width: parent ? parent.width : 368

    InspectorHeader { title: "3 件の計算"; subtitle: "今日　うち 2 件は 9/28 の計算から複製" }

    Section {
        title: "基本"
        PropRow {
            id: a
            label: "材料"
            MixedText { y: a.textY; text: "混在（SiO2・Al2O3）"; muted: true }
        }
        PropRow {
            id: b
            label: "ビーム"
            MixedText { y: b.textY; text: "混在（3 MeV Si・1 MeV Au）"; muted: true }
        }
        PropRow {
            id: c
            label: "イオン数"
            minHeight: 36
            NumberField { y: c.fieldY; width: 136; mixed: true; mixedText: "混在" }
        }
        MixedText {
            x: 96
            text: "入れると 3 件ともこの値になります"
            role: "caption"
            muted: true
        }
        Item { width: 1; height: 4 }
        PropRow {
            id: d
            label: "モード"
            Segmented { y: d.fieldY; width: parent.width; small: true; model: ["K-P quick", "Full cascade"]; currentIndex: 0 }
        }
        PropRow {
            id: e
            label: "分割"
            Row {
                y: Math.round((e.minHeight - 18) / 2)
                spacing: 10
                Toggle { checked: true }
                MixedText { text: "16 に分けて並列"; anchors.verticalCenter: parent.verticalCenter }
            }
        }
    }

    Section {
        title: "見積もり"
        PropRow {
            id: f
            label: "試走"
            MixedText { y: f.textY; text: "200 個 × 3 件　14:18" }
        }
        PropRow {
            id: g
            label: "1 イオン"
            MixedText { y: g.textY; text: "0.83〜2.50 秒（1 コアあたり）" }
        }
        PropRow {
            id: h
            label: "所要"
            Row {
                y: h.textY
                spacing: 8
                Duration { minutes: 83; strong: true }
                MixedText { text: "16 コア"; muted: true }
            }
        }
    }

    Section { title: "出力ファイル"; note: "RANGE・VACANCY ほか 5 種"; expanded: false }
    Section { title: "詳細"; note: "乱数の種・出力先"; expanded: false }
}
