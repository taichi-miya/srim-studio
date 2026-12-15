import QtQuick
import Theme
import components

// 準備 4 シーケンス：作ったバッチを順に並べ、グループにまとめ、すべてを 1 回で実行する。
// いまは別の実行（Al₂O₃ の厚さ系列）が走っているので、このシーケンスはその後ろ（15:52）から始まる見積もり。
Item {
    id: view
    readonly property int pad: Theme.space5
    readonly property int t0: 15 * 60 + 52
    readonly property int t1: 17 * 60 + 44
    function hm(m) { var h = Math.floor(m / 60), mm = m % 60; return h + ":" + (mm < 10 ? "0" : "") + mm }

    readonly property var rows: [
        { "g": "グループ 1　エネルギー 3 点", "note": "順に実行　3 バッチ", "min": 28 },
        { "i": 1, "n": "1 MeV Si → 被覆 SiO2", "mode": "K-P quick", "ions": "30,000", "th": 4, "min": 11, "st": "見積もり済み" },
        { "i": 2, "n": "3 MeV Si → 被覆 SiO2", "mode": "K-P quick", "ions": "30,000", "th": 4, "min": 9, "st": "見積もり済み", "sel": true },
        { "i": 3, "n": "5 MeV Si → 被覆 SiO2", "mode": "K-P quick", "ions": "30,000", "th": 4, "min": 8, "st": "見積もり済み" },
        { "g": "グループ 2　材料を比べる", "note": "順に実行　3 バッチ", "min": 84 },
        { "i": 4, "n": "3 MeV Si → SiO2", "mode": "K-P quick", "ions": "30,000", "th": 16, "min": 3, "st": "見積もり済み" },
        { "i": 5, "n": "3 MeV Si → Al2O3", "mode": "K-P quick", "ions": "30,000", "th": 16, "min": 3, "st": "見積もり済み" },
        { "i": 6, "n": "3 MeV Si → 8YSZ", "mode": "Full cascade", "ions": "5,000", "th": 8, "min": 78, "st": "未見積もり", "est": true }
    ]

    SetupFrame {
        id: frame
        anchors.fill: parent
        step: 3
        stage: 3
        n: 4
        caption: "6 バッチのうち 2 番目"
        details: ["被覆 SiO2", "3 MeV Si", "K-P quick", "6 バッチ"]
        done: [true, true, true, false]
        ExplorerStrip {
            anchors.fill: parent
            title: "このタブのバッチ"
            count: 7
            viewMode: "icons"
            selected: 1
            newLabel: "新しいバッチ"
            more: "引いてシーケンスの好きな位置へ　未配置 1 件"
            items: [
                { "name": "1 MeV Si → 被覆 SiO2", "detail": "30,000 個　4 本", "kind": "batch", "lanes": 4, "layers": [{ "thick": 0.6, "density": 5.97 }, { "thick": 2.4, "density": 2.65 }] },
                { "name": "3 MeV Si → 被覆 SiO2", "detail": "30,000 個　4 本", "kind": "batch", "lanes": 4, "layers": [{ "thick": 0.6, "density": 5.97 }, { "thick": 2.4, "density": 2.65 }] },
                { "name": "5 MeV Si → 被覆 SiO2", "detail": "30,000 個　4 本", "kind": "batch", "lanes": 4, "layers": [{ "thick": 0.6, "density": 5.97 }, { "thick": 2.4, "density": 2.65 }] },
                { "name": "3 MeV Si → SiO2", "detail": "30,000 個　16 本", "kind": "batch", "lanes": 8, "layers": [{ "thick": 1, "density": 2.65 }] },
                { "name": "3 MeV Si → Al2O3", "detail": "30,000 個　16 本", "kind": "batch", "lanes": 8, "layers": [{ "thick": 1, "density": 3.98 }] },
                { "name": "1 MeV Au → SiO2", "detail": "未配置　10,000 個", "kind": "batch", "lanes": 2, "layers": [{ "thick": 1, "density": 2.65 }] }
            ]
        }
    }

    // 見出しと要点
    UiText { id: title; x: view.pad; y: frame.contentY; text: "エネルギー系列"; role: "heading" }
    Tag { anchors.left: title.right; anchors.leftMargin: 12; anchors.verticalCenter: title.verticalCenter; text: "6 バッチ　2 グループ" }
    Row {
        anchors.right: parent.right; anchors.rightMargin: view.pad
        anchors.verticalCenter: title.verticalCenter
        spacing: 8
        AppButton { kind: "secondary"; text: "見積もり直す"; keys: ["Ctrl", "E"] }
        AppButton { kind: "primary"; icon: "play"; text: "6 バッチをすべて実行"; keys: ["Ctrl", "R"] }
    }
    Row {
        x: view.pad; y: frame.contentY + 48
        spacing: 40
        Column { spacing: 0
            UiText { text: "合計"; role: "caption"; muted: true }
            MixedText { text: "155,000 個"; role: "title"; formulas: false } }
        Column { spacing: 0
            UiText { text: "所要"; role: "caption"; muted: true }
            Duration { minutes: 112; role: "title"; strong: true } }
        Column { spacing: 0
            UiText { text: "開始"; role: "caption"; muted: true }
            MixedText { text: "15:52　いまの実行のあと"; role: "title"; formulas: false } }
        Column { spacing: 0
            UiText { text: "終了予定"; role: "caption"; muted: true }
            UiText { text: "17:44"; role: "title"; numeric: true; color: Theme.accent } }
    }

    // 並び（表＋時間の帯）
    Column {
        id: tbl
        x: view.pad; y: frame.contentY + 108
        width: view.width - 2 * view.pad
        readonly property var w: [28, 28, 230, 112, 80, 64, 80, 116, 108]
        readonly property real ganttX: { var s = 8; for (var i = 0; i < w.length; i++) s += w[i]; return s + 16 }
        readonly property real ganttW: width - ganttX - 8
        function gx(m) { return ganttX + ganttW * (m - view.t0) / (view.t1 - view.t0) }

        Rectangle {
            width: parent.width; height: 28; radius: Theme.radiusS; color: Theme.surfaceRaised
            Row {
                x: 8; anchors.verticalCenter: parent.verticalCenter
                Repeater {
                    model: [ ["", 0], ["", 0], ["バッチ", 0], ["モード", 0], ["イオン数", 1], ["並列数", 1], ["所要", 1], ["時刻", 1], ["状態", 0] ]
                    Item {
                        required property var modelData
                        required property int index
                        width: tbl.w[index]; height: 18
                        UiText { text: modelData[0]; role: "caption"; muted: true; anchors.right: modelData[1] ? parent.right : undefined; anchors.rightMargin: 12 }
                    }
                }
            }
            Repeater {
                model: [ [16 * 60, "16:00"], [16 * 60 + 30, "16:30"], [17 * 60, "17:00"], [17 * 60 + 30, "17:30"] ]
                UiText { required property var modelData; x: tbl.gx(modelData[0]) - width / 2; anchors.verticalCenter: parent.verticalCenter; text: modelData[1]; role: "caption"; muted: true; numeric: true }
            }
        }

        Repeater {
            model: view.rows
            Item {
                id: rw
                required property var modelData
                required property int index
                readonly property bool grp: modelData.g !== undefined
                readonly property int start: { var s = view.t0; for (var k = 0; k < index; k++) if (view.rows[k].g === undefined) s += view.rows[k].min; return s }
                width: tbl.width
                height: grp ? 40 : 36
                Rectangle {
                    anchors.fill: parent; anchors.topMargin: rw.grp ? 4 : 0
                    radius: Theme.radiusS
                    color: rw.modelData.sel ? Theme.selection : "transparent"
                }
                Rectangle { visible: !rw.grp && !rw.modelData.sel; y: parent.height - 1; x: 28; width: parent.width - 28; height: 1; color: Theme.line }
                // グループの見出し
                Row {
                    visible: rw.grp
                    x: 8; y: 14
                    spacing: 8
                    Icon { name: "chevronDown"; width: 14; height: 14; anchors.verticalCenter: parent.verticalCenter }
                    MixedText { text: rw.modelData.g || ""; role: "bodyStrong"; formulas: false }
                    MixedText { text: rw.modelData.note || ""; role: "caption"; muted: true; anchors.verticalCenter: parent.verticalCenter }
                    Duration { minutes: rw.modelData.min || 0; role: "caption"; color: Theme.textMuted; anchors.verticalCenter: parent.verticalCenter }
                }
                // バッチの行
                Row {
                    visible: !rw.grp
                    x: 8; anchors.verticalCenter: parent.verticalCenter
                    Item { width: tbl.w[0]; height: 16; Glyph { name: "grip"; anchors.verticalCenter: parent.verticalCenter } }
                    Item { width: tbl.w[1]; height: 20; UiText { anchors.verticalCenter: parent.verticalCenter; text: String(rw.modelData.i || ""); numeric: true; muted: true } }
                    Item { width: tbl.w[2]; height: 20; MixedText { anchors.verticalCenter: parent.verticalCenter; text: rw.modelData.n || ""; medium: true } }
                    Item { width: tbl.w[3]; height: 20; UiText { anchors.verticalCenter: parent.verticalCenter; text: rw.modelData.mode || ""; role: "caption"; muted: true } }
                    Item { width: tbl.w[4]; height: 20; UiText { anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter; text: rw.modelData.ions || ""; numeric: true } }
                    Item { width: tbl.w[5]; height: 20; UiText { anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter; text: String(rw.modelData.th || ""); numeric: true } }
                    Item { width: tbl.w[6]; height: 20; Duration { anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter; minutes: rw.modelData.min || 0; color: rw.modelData.est ? Theme.textMuted : Theme.text } }
                    Item { width: tbl.w[7]; height: 20; UiText { anchors.right: parent.right; anchors.rightMargin: 12; anchors.verticalCenter: parent.verticalCenter; text: view.hm(rw.start) + "–" + view.hm(rw.start + (rw.modelData.min || 0)); role: "caption"; numeric: true; muted: true } }
                    Item { width: tbl.w[8]; height: 20; MixedText { anchors.verticalCenter: parent.verticalCenter; text: rw.modelData.st || ""; role: "caption"; muted: !rw.modelData.est; color: rw.modelData.est ? Theme.text : Theme.textMuted; medium: rw.modelData.est === true } }
                }
                // 時間の帯
                Rectangle {
                    visible: !rw.grp
                    x: tbl.gx(rw.start) + 1
                    width: Math.max(3, tbl.gx(rw.start + (rw.modelData.min || 0)) - tbl.gx(rw.start) - 2)
                    height: 12; anchors.verticalCenter: parent.verticalCenter
                    radius: 2
                    color: rw.modelData.sel ? Theme.accent : rw.modelData.est ? "transparent" : Theme.alpha(Theme.text, 0.32)
                    border.width: rw.modelData.est ? 1 : 0
                    border.color: Theme.strongLine
                }
            }
        }
        Item { width: 1; height: 10 }
        Row {
            spacing: 24
            AppButton { kind: "quiet"; icon: "plus"; text: "グループを足す" }
            InlineNotice { width: 600; text: "未見積もりが 1 件（3 MeV Si → 8YSZ）。すべて実行の前に試し撃ち 200 個をします（約 1 分）" }
        }
    }
    // 終了予定の線
    Rectangle { x: tbl.x + tbl.gx(view.t1) - 1; y: tbl.y + 28; width: 2; height: 8 * 37 + 8; color: Theme.accent }
}
