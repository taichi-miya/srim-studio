import QtQuick
import Theme
import components

// 中央：選んだ計算 3 件の見積もり（16 コア）。所要・終了予定・コア数 → 時間の帯 → 計算ごとの表。
Item {
    id: view
    readonly property int pad: Theme.space6

    MixedText { id: title; x: view.pad; y: 24; text: "3 件の計算"; role: "heading" }
    Row {
        anchors.right: parent.right
        anchors.rightMargin: view.pad
        anchors.verticalCenter: title.verticalCenter
        spacing: 8
        AppButton { kind: "secondary"; text: "見積もり直す" }
        AppButton { kind: "primary"; icon: "play"; text: "3 件を実行"; keys: [] }
    }

    // 所要・終了予定・使うコア
    Item {
        x: view.pad; y: 84
        width: parent.width - view.pad * 2
        height: 84
        Column {
            spacing: 6
            UiText { text: "所要"; role: "caption"; muted: true }
            Duration { minutes: 83; role: "display"; strong: true }
        }
        Column {
            x: 232
            spacing: 6
            UiText { text: "終了予定"; role: "caption"; muted: true }
            Row {
                spacing: 8
                Quantity { id: fin; value: "15:42"; role: "display"; strong: true; color: Theme.accent }
                UiText { anchors.baseline: fin.baseline; text: "今日"; muted: true }
            }
        }
        Column {
            x: 424
            width: parent.width - 424
            spacing: 6
            UiText { text: "使うコア"; role: "caption"; muted: true }
            CoreSlider { width: parent.width; value: 16; physical: 16; logical: 32 }
        }
    }
    InlineNotice {
        x: view.pad; y: 176
        text: "試走 200 個 × 3 件（14:18）から見積もりました。コアの数を変えると、試走し直さずに計算し直します"
    }
    Rectangle { x: view.pad; y: 212; width: parent.width - view.pad * 2; height: 1; color: Theme.line }

    // 時間の帯
    UiText { x: view.pad; y: 236; text: "実行の順番と時刻"; role: "bodyStrong" }
    EstimateTimeline {
        x: view.pad; y: 272
        width: parent.width - view.pad * 2
        height: 84
        startMinute: 14 * 60 + 19
        jobs: [
            { "label": "3 MeV Si → SiO2", "minutes": 26 },
            { "label": "3 MeV Si → Al2O3", "minutes": 31 },
            { "label": "1 MeV Au → SiO2", "minutes": 26 }
        ]
    }

    // 計算ごと
    UiText { x: view.pad; y: 396; text: "計算ごと"; role: "bodyStrong" }
    DataTable {
        x: view.pad; y: 428
        width: parent.width - view.pad * 2
        rowHeight: 40
        columns: [
            { "title": "計算", "width": 0 },
            { "title": "イオン数", "width": 84, "align": "right", "numeric": true },
            { "title": "モード", "width": 100 },
            { "title": "分割", "width": 52, "align": "right", "numeric": true },
            { "title": "所要", "width": 108, "align": "right" },
            { "title": "終了予定", "width": 80, "align": "right", "numeric": true },
            { "title": "状態", "width": 100 }
        ]
        rows: [
            ["3 MeV Si → SiO2", "30,000", "K-P quick", "16", { "min": 26 }, "14:45", "見積もり済み"],
            ["3 MeV Si → Al2O3", "30,000", "K-P quick", "16", { "min": 31 }, "15:16", "見積もり済み"],
            ["1 MeV Au → SiO2", "10,000", "K-P quick", "16", { "min": 26 }, "15:42", "見積もり済み"]
        ]
        footer: ["合計", "70,000", "", "", { "min": 83 }, "15:42", ""]
    }

}
