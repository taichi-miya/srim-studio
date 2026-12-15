import QtQuick
import Theme
import components

// 左：実行の履歴（どのモードでも同じ）。1 行＝1 回の実行（シーケンスを「すべて実行」した 1 回、または 1 バッチだけの実行）。
// 行を開くと中のバッチが並ぶ。準備では「この条件で複製」、分析では押すとその結果がタブで開く。
Rectangle {
    id: pane
    property bool analysis: false
    color: Theme.bg

    readonly property var runs: [
        { "g": "今日" },
        { "t": "Al2O3 の厚さ系列", "time": "14:20", "n": 6, "state": "run", "done": 2, "left": 46, "open": !pane.analysis,
          "kids": [ { "t": "3 MeV Si → Al2O3 1 µm", "s": "完了" }, { "t": "3 MeV Si → Al2O3 2 µm", "s": "完了" },
                    { "t": "3 MeV Si → Al2O3 3 µm", "s": "実行中", "p": 0.4 }, { "t": "5 MeV Si → Al2O3 3 µm", "s": "待ち" } ] },
        { "t": "試走 SiO2", "time": "11:05", "n": 1, "state": "done" },
        { "g": "昨日" },
        { "t": "4 材料の比較", "time": "16:42", "n": 4, "state": "done", "open": false,
          "kids": [ { "t": "3 MeV Si → SiO2", "s": "完了" }, { "t": "3 MeV Si → Al2O3", "s": "完了" },
                    { "t": "3 MeV Si → 8YSZ", "s": "完了", "nf": true }, { "t": "3 MeV Si → F82H", "s": "完了", "nf": true } ] },
        { "g": "2026年12月" },
        { "t": "Au の深さ合わせ", "time": "12/8", "n": 3, "state": "fail", "fail": 1 },
        { "t": "Al2O3 予備", "time": "12/2", "n": 2, "state": "done" },
        { "g": "2026年9月" },
        { "t": "9 月の 5 材料", "time": "9/28", "n": 5, "state": "done", "open": pane.analysis,
          "kids": [ { "t": "3 MeV Si → SiO2", "s": "完了", "sel": true }, { "t": "3 MeV Si → Al2O3", "s": "完了" }, { "t": "3 MeV Si → YSZ", "s": "完了" } ] }
    ]

    // 見出し
    Item {
        width: parent.width; height: 48
        Glyph { x: 16; anchors.verticalCenter: parent.verticalCenter; name: "history"; color: Theme.text }
        UiText { x: 40; anchors.verticalCenter: parent.verticalCenter; text: "実行の履歴"; role: "bodyStrong" }
        UiText { anchors.right: parent.right; anchors.rightMargin: 16; anchors.verticalCenter: parent.verticalCenter; text: "Ctrl+B で閉じる"; role: "caption"; muted: true }
    }
    SearchField { x: 12; y: 48; width: parent.width - 24; placeholder: "履歴を検索（材料・ビーム・日付）" }

    Column {
        x: 8; y: 92
        width: parent.width - 16
        spacing: 2
        Repeater {
            model: pane.runs
            Column {
                id: blk
                required property var modelData
                width: parent.width
                spacing: 2
                GroupHeader { visible: blk.modelData.g !== undefined; text: blk.modelData.g || ""; width: parent.width }
                // 実行の行
                Rectangle {
                    visible: blk.modelData.g === undefined
                    width: parent.width
                    height: 52
                    radius: Theme.radiusS
                    color: blk.modelData.state === "run" && !pane.analysis ? Theme.hover : "transparent"
                    Icon {
                        x: 6; y: 10
                        width: 14; height: 14
                        name: blk.modelData.open ? "chevronDown" : "chevronRight"
                    }
                    MixedText { x: 26; y: 7; text: blk.modelData.t || ""; medium: true; maxWidth: 150 }
                    UiText { anchors.right: parent.right; anchors.rightMargin: 10; y: 9; text: blk.modelData.time || ""; role: "caption"; muted: true; numeric: true }
                    Row {
                        x: 26; y: 30
                        spacing: 8
                        MixedText { text: (blk.modelData.n || 0) + " バッチ"; role: "caption"; muted: true }
                        MixedText {
                            text: blk.modelData.state === "run" ? "実行中 " + blk.modelData.done + " / " + blk.modelData.n
                                : blk.modelData.state === "fail" ? "1 件が止まりました" : "完了"
                            role: "caption"
                            color: blk.modelData.state === "run" ? Theme.accent : blk.modelData.state === "fail" ? Theme.danger : Theme.textMuted
                            medium: blk.modelData.state === "run"
                        }
                    }
                    Row {
                        visible: blk.modelData.state === "run"
                        anchors.right: parent.right; anchors.rightMargin: 10; y: 32
                        spacing: 6
                        ProgressBar { width: 40; value: 0.38; anchors.verticalCenter: parent.verticalCenter }
                        Duration { minutes: blk.modelData.left || 0; role: "caption" }
                    }
                }
                // 中のバッチ
                Repeater {
                    model: blk.modelData.open ? blk.modelData.kids : []
                    Rectangle {
                        required property var modelData
                        width: blk.width
                        height: 32
                        radius: Theme.radiusS
                        color: modelData.sel ? Theme.selection : "transparent"
                        Rectangle { x: 13; width: 1; height: parent.height; color: Theme.line }
                        MixedText { x: 26; anchors.verticalCenter: parent.verticalCenter; text: modelData.t; role: "caption"; medium: modelData.sel === true; formulas: modelData.nf !== true; maxWidth: 186 }
                        MixedText {
                            anchors.right: parent.right; anchors.rightMargin: 10; anchors.verticalCenter: parent.verticalCenter
                            text: modelData.s; role: "caption"
                            color: modelData.s === "実行中" ? Theme.accent : Theme.textMuted
                        }
                    }
                }
            }
        }
    }

    // 下端
    Rectangle { y: parent.height - 48; width: parent.width; height: 1; color: Theme.line }
    Row {
        x: 16; y: parent.height - 48
        height: 48
        spacing: 8
        Icon { name: "plus"; color: Theme.text; anchors.verticalCenter: parent.verticalCenter }
        UiText { text: "新しいシーケンス"; medium: true; anchors.verticalCenter: parent.verticalCenter }
        Keycap { key: "Ctrl"; anchors.verticalCenter: parent.verticalCenter }
        Keycap { key: "N"; anchors.verticalCenter: parent.verticalCenter }
    }
}
