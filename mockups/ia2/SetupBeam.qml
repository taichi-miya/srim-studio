import QtQuick
import Theme
import components

// 準備 2 ビーム：棚（詳細の表示）から 3 MeV Si を選んだ。左に値、右に試し撃ちの飛跡（真上から・深さは下へ）。
Item {
    id: view
    readonly property int pad: Theme.space5

    SetupFrame {
        id: frame
        anchors.fill: parent
        step: 1
        stage: 2
        caption: "3 MeV Si → 被覆 SiO2"
        details: ["被覆 SiO2", "3 MeV Si", "", ""]
        done: [true, false, false, false]
        ExplorerStrip {
            anchors.fill: parent
            title: "ビーム"
            count: 5
            viewMode: "details"
            selected: 1
            newLabel: "新しいビーム"
            columns: [ { "t": "名前", "w": 150 }, { "t": "イオン", "w": 64 }, { "t": "エネルギー", "w": 96, "num": true }, { "t": "入射角", "w": 72, "num": true }, { "t": "使ったバッチ", "w": 92, "num": true } ]
            items: [
                { "kind": "beam", "stop": 0.35, "cols": ["1 MeV Si", "Si", "1 MeV", "0°", "4"] },
                { "kind": "beam", "stop": 0.6, "cols": ["3 MeV Si", "Si", "3 MeV", "0°", "11"] },
                { "kind": "beam", "stop": 0.85, "cols": ["5 MeV Si", "Si", "5 MeV", "0°", "2"] },
                { "kind": "beam", "stop": 0.3, "cols": ["1 MeV Au", "Au", "1 MeV", "7°", "3"] }
            ]
        }
    }

    MixedText { id: title; x: view.pad; y: frame.contentY; text: "3 MeV Si"; role: "heading" }
    Row {
        anchors.right: parent.right; anchors.rightMargin: view.pad
        anchors.verticalCenter: title.verticalCenter
        spacing: 8
        AppButton { kind: "secondary"; text: "試し撃ち（200 個）" }
        AppButton { kind: "primary"; text: "次へ：計算"; keys: ["Ctrl", "Enter"] }
    }

    // 値
    Column {
        x: view.pad; y: frame.contentY + 56
        width: 300
        spacing: 14
        Column { spacing: 6
            UiText { text: "イオン"; role: "caption"; muted: true }
            TextField { width: 120; value: "Si" } }
        Column { spacing: 6
            UiText { text: "エネルギー"; role: "caption"; muted: true }
            Row { spacing: 8
                NumberField { width: 120; value: "3"; unit: "MeV" }
                Segmented { width: 112; small: true; model: ["keV", "MeV"]; currentIndex: 1 } } }
        Column { spacing: 6
            UiText { text: "入射角"; role: "caption"; muted: true }
            NumberField { width: 120; value: "0"; unit: "°" }
            UiText { width: 290; wrapMode: Text.Wrap; text: "0° は真上から（表面に垂直）。傾けると、絵の矢も同じ角度で傾く"; role: "caption"; muted: true } }
        Column { spacing: 6
            UiText { text: "質量"; role: "caption"; muted: true }
            Row { spacing: 8
                NumberField { width: 120; value: "27.977"; unit: "amu" }
                UiText { anchors.verticalCenter: parent.verticalCenter; text: "既定（最多同位体）"; role: "caption"; muted: true } } }
        InlineNotice { width: 290; text: "試し撃ち 200 個（11:05）の結果を右に表示" }
    }

    TrackView {
        x: view.pad + 316; y: frame.contentY + 48
        width: view.width - x - view.pad
        height: view.height - y - 16
    }
}
