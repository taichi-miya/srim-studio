import QtQuick
import Theme
import components

// 設定タブ（Ctrl+,）。VS Code の設定と同じく、左に分類、右に項目（見出し・説明・操作）。検索で絞れる。
// 変えた値はその場で効く（保存ボタンなし）。既定から変えた項目は左に細い強調色の線。
Item {
    id: view
    readonly property int pad: Theme.space6

    UiText { x: view.pad; y: 24; text: "設定"; role: "heading" }
    SearchField { x: view.pad; y: 72; width: 520; placeholder: "設定を検索" }
    Rectangle { x: view.pad; y: 120; width: view.width - 2 * view.pad; height: 1; color: Theme.line }

    // 分類
    Column {
        x: view.pad - 8; y: 136
        width: 200
        spacing: 2
        Repeater {
            model: ["外観", "実行と分割", "SRIM", "保存と履歴", "キーボード"]
            Rectangle {
                required property string modelData
                required property int index
                width: 200; height: 34; radius: Theme.radiusS
                color: index === 1 ? Theme.selection : "transparent"
                UiText { x: 12; anchors.verticalCenter: parent.verticalCenter; text: modelData; medium: parent.index === 1 }
            }
        }
    }
    Rectangle { x: view.pad + 208; y: 136; width: 1; height: view.height - 160; color: Theme.line }

    // 項目
    Column {
        id: items
        x: view.pad + 240; y: 136
        width: Math.min(720, view.width - x - view.pad)
        spacing: 0

        component Setting: Item {
            id: st
            property string title: ""
            property string desc: ""
            property bool changed: false
            default property alias control: ctl.data
            width: items.width
            height: Math.max(84, dsc.y + dsc.height + 16)
            Rectangle { visible: st.changed; x: -16; y: 14; width: 2; height: parent.height - 28; color: Theme.accent }
            UiText { id: ttl; y: 12; text: st.title; role: "bodyStrong" }
            UiText { id: dsc; y: 38; width: items.width - 300; wrapMode: Text.Wrap; text: st.desc; role: "caption"; muted: true }
            Item { id: ctl; x: items.width - 280; y: 12; width: 280; height: 40 }
            Rectangle { y: parent.height - 1; width: parent.width; height: 1; color: Theme.line }
        }

        UiText { text: "実行と分割"; role: "title"; height: 40 }
        Setting {
            title: "並列数の既定"
            desc: "新しい計算の「並列数」の初めの値。試し撃ちで一番速かった数をおすすめとして横に出す"
            changed: true
            CoreSlider { width: 280; value: 12; physical: 16; logical: 32 }
        }
        Setting {
            title: "1 列あたりの巡"
            desc: "1 列を何回に分けて走らせるか。多いほど途中経過が細かく出るが、合算の手間が増える"
            NumberField { width: 96; value: "2"; unit: "巡" }
        }
        Setting {
            title: "シーケンスの途中で止まったとき"
            desc: "1 件が失敗したとき、残りのバッチを続けるか止めるか。グループごとに上書きできる"
            Segmented { width: 220; small: true; model: ["続ける", "止める"]; currentIndex: 0 }
        }
        Setting {
            title: "動きを減らす"
            desc: "分割の絵の補間・節の開閉の動きをなくし、すぐに切り替える。「自動」は Windows の「アニメーション効果」に合わせる"
            Segmented { width: 280; small: true; model: ["自動", "減らす", "減らさない"]; currentIndex: 0 }
        }
        Item { width: 1; height: 24 }
        UiText { text: "外観"; role: "title"; height: 40 }
        Setting {
            title: "テーマ"
            desc: "「自動」は Windows のアプリの表示モードに合わせる。明るい＝計測器の配色、暗い＝夜の実験室の配色。Ctrl+K「テーマを切り替える」でも変えられる"
            Segmented { width: 280; small: true; model: ["自動", "明るい", "暗い"]; currentIndex: Theme.dark ? 2 : 1 }
        }
    }
}
