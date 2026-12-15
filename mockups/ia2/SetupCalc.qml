import QtQuick
import Theme
import components

// 準備 3 計算：インスペクターは閉じ、中央を分割の絵に使う。並列数のスライダーは絵の真上。
// 動かすと、絵の列・ビームの本数・列の下の数・要約・所要がその場で変わる（絵は 220 ms で補間）。
Item {
    id: view
    property int threads: 4
    readonly property int pad: Theme.space5
    readonly property int rounds: 2
    readonly property int ions: 30000
    readonly property int chunks: threads * rounds
    readonly property int q: Math.floor(ions / chunks)
    readonly property int r: ions - q * chunks
    readonly property int minutes: threads >= 16 ? 3 : threads >= 8 ? 5 : 9
    function th(n) { return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",") }

    SetupFrame {
        id: frame
        anchors.fill: parent
        step: 2
        stage: 3
        n: view.threads
        caption: view.threads + " 本 × " + view.rounds + " 巡 ＝ " + view.chunks + " チャンク"
        details: ["被覆 SiO2", "3 MeV Si", "K-P quick", ""]
        done: [true, true, false, false]
        ExplorerStrip {
            anchors.fill: parent
            title: "計算の設定"
            count: 6
            viewMode: "icons"
            selected: 0
            newLabel: "新しい設定"
            items: [
                { "name": "K-P quick", "detail": "30,000 個　損傷を簡易計算", "kind": "calc", "lanes": 4 },
                { "name": "Full cascade", "detail": "5,000 個　反跳原子まで", "kind": "calc", "lanes": 8 },
                { "name": "試走", "detail": "200 個　見積もり用", "kind": "calc", "lanes": 1 },
                { "name": "K-P quick 大", "detail": "100,000 個", "kind": "calc", "lanes": 6 },
                { "name": "表面スパッタ", "detail": "10,000 個", "kind": "calc", "lanes": 2 },
                { "name": "K-P quick 小", "detail": "3,000 個", "kind": "calc", "lanes": 2 }
            ]
        }
    }

    // 見出し
    MixedText { id: title; x: view.pad; y: frame.contentY; text: "3 MeV Si → 被覆 SiO2"; role: "heading" }
    Tag { anchors.left: title.right; anchors.leftMargin: 12; anchors.verticalCenter: title.verticalCenter; text: "K-P quick　30,000 個" }
    Row {
        anchors.right: parent.right; anchors.rightMargin: view.pad
        anchors.verticalCenter: title.verticalCenter
        spacing: 8
        AppButton { kind: "secondary"; text: "見積もり直す"; keys: ["Ctrl", "E"] }
        AppButton { kind: "primary"; icon: "plus"; text: "シーケンスに足す"; keys: ["Ctrl", "Enter"] }
    }

    // スライダーの行（絵の真上）
    Item {
        id: ctl
        x: view.pad; y: frame.contentY + 52
        width: view.width - 2 * view.pad
        height: 84
        Row {
            y: 20
            spacing: 10
            UiText { text: "分割実行"; role: "bodyStrong"; anchors.verticalCenter: parent.verticalCenter }
            Toggle { checked: true; anchors.verticalCenter: parent.verticalCenter }
        }
        Rectangle { x: 136; y: 4; width: 1; height: 64; color: Theme.line }
        UiText { x: 160; y: 0; text: "並列数"; role: "caption"; muted: true }
        CoreSlider {
            x: 150; y: 20
            width: 330
            value: view.threads
            physical: 16
            logical: 32
        }
        Column {
            x: 512; y: 20
            spacing: 4
            MixedText {
                text: view.th(view.ions) + " 個 → " + view.threads + " 本 × " + view.rounds + " 巡 ＝ " + view.chunks + " チャンク"
                role: "body"; medium: true; formulas: false
            }
            MixedText {
                text: "1 チャンク " + view.th(view.q) + (view.r > 0 ? "〜" + view.th(view.q + 1) : "") + " 個。種はチャンクごとに 1 つ"
                role: "caption"; muted: true; formulas: false
            }
        }
        Row {
            anchors.right: parent.right
            y: 0
            spacing: 32
            Column {
                spacing: 2
                UiText { text: "所要（単独で）"; role: "caption"; muted: true }
                Duration { minutes: view.minutes; role: "display"; strong: true }
            }
            Column {
                spacing: 2
                UiText { text: "1 列あたり"; role: "caption"; muted: true }
                MixedText { text: view.th(view.ions / view.threads) + " 個"; role: "title"; formulas: false }
            }
        }
    }

    // 分割の絵（中央の主役）
    Scene {
        id: scene
        x: view.pad; y: ctl.y + ctl.height + 8
        width: view.width - 2 * view.pad - 296
        height: view.height - y - 8
        compact: false
        stage: 3
        n: view.threads
        showLaneLabels: true
        totalIons: view.ions
        rounds: view.rounds
    }

    // 右の細い列：計算の値（インスペクターを閉じた代わり）
    Column {
        x: view.width - view.pad - 264; y: ctl.y + ctl.height + 16
        width: 264
        spacing: 14
        Column { spacing: 6
            UiText { text: "モード"; role: "caption"; muted: true }
            Segmented { width: 264; small: true; model: ["K-P quick", "Full cascade"]; currentIndex: 0 } }
        Column { spacing: 6
            UiText { text: "イオン数"; role: "caption"; muted: true }
            NumberField { width: 140; value: "30,000"; unit: "個" } }
        Column { spacing: 6
            UiText { text: "1 列あたりの巡"; role: "caption"; muted: true }
            NumberField { width: 140; value: "2"; unit: "巡" }
            UiText { width: 264; wrapMode: Text.Wrap; text: "1 列を何回に分けて走らせるか。巡は深さではないので、絵では列の下の刻みで示す"; role: "caption"; muted: true } }
        Rectangle { width: 264; height: 1; color: Theme.line }
        InlineNotice { width: 264; text: "試し撃ちで一番速かったのは 並列数 12" }
        UiText { width: 264; wrapMode: Text.Wrap; text: "詳しい値（出力ファイル・乱数の種）は Ctrl+I でインスペクターを開く"; role: "caption"; muted: true }
    }
}
