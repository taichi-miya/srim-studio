import QtQuick
import Theme
import components

// 動きの見本：並列数を 4 → 16 にしたときの分割の絵の途中のコマ（220 ms・OutCubic）。アプリの画面ではなく説明の 1 枚。
Rectangle {
    id: sheet
    color: Theme.surface
    readonly property var frames: [0, 55, 110, 165, 220]
    function nAt(t) { var u = t / 220; return 4 + 12 * (1 - Math.pow(1 - u, 3)) }

    UiText { x: 48; y: 40; text: "分割の動き　並列数 4 → 16"; role: "heading" }
    MixedText { x: 48; y: 84; text: "スライダーを離した（または数を入れた）とき。区切りの位置を実数の n で 220 ms 補間する（OutCubic）。下は途中のコマ"; muted: true }

    Row {
        x: 48; y: 132
        spacing: 24
        Repeater {
            model: sheet.frames
            Column {
                required property int modelData
                required property int index
                spacing: 8
                Rectangle {
                    width: 249; height: 230
                    radius: Theme.radiusS
                    color: "transparent"
                    border.width: 1
                    border.color: index === 0 || index === 4 ? Theme.strongLine : Theme.line
                    Scene { x: 14; y: 14; width: parent.width - 28; height: parent.height - 28; compact: true; animate: false; stage: 3; n: sheet.nAt(parent.parent.modelData) }
                }
                MixedText { text: modelData + " ms"; role: "bodyStrong"; numeric: true }
                MixedText { text: "n = " + sheet.nAt(modelData).toFixed(1); role: "caption"; muted: true }
            }
        }
    }

    // 補間の曲線
    Item {
        id: plot
        x: 48; y: 470
        width: 560; height: 300
        readonly property int l: 40
        readonly property int b: 32
        function px(t) { return l + (width - l - 8) * t / 220 }
        function py(n) { return height - b - (height - b - 12) * (n - 4) / 12 }
        UiText { x: 0; y: -36; text: "n の補間（OutCubic）"; role: "bodyStrong" }
        Canvas {
            anchors.fill: parent
            property color acc: Theme.accent
            property color muted: Theme.textMuted
            onPaint: {
                var c = getContext("2d"); c.reset();
                c.strokeStyle = muted; c.lineWidth = 1;
                c.beginPath(); c.moveTo(plot.l, 12); c.lineTo(plot.l, plot.height - plot.b); c.lineTo(plot.width - 8, plot.height - plot.b); c.stroke();
                c.strokeStyle = acc; c.lineWidth = 2; c.beginPath();
                for (var t = 0; t <= 220; t += 2) { var x = plot.px(t), y = plot.py(sheet.nAt(t)); if (t === 0) c.moveTo(x, y); else c.lineTo(x, y); }
                c.stroke();
                c.fillStyle = acc;
                for (var i = 0; i < sheet.frames.length; i++) { c.beginPath(); c.arc(plot.px(sheet.frames[i]), plot.py(sheet.nAt(sheet.frames[i])), 4, 0, Math.PI * 2); c.fill(); }
            }
        }
        Repeater { model: [4, 10, 16]
            UiText { required property int modelData; text: String(modelData); role: "caption"; muted: true; numeric: true; x: plot.l - 8 - width; y: plot.py(modelData) - height / 2 } }
        Repeater { model: [0, 110, 220]
            UiText { required property int modelData; text: String(modelData); role: "caption"; muted: true; numeric: true; x: plot.px(modelData) - width / 2; y: plot.height - plot.b + 6 } }
        UiText { text: "時間 [ms]"; role: "caption"; muted: true; x: plot.width - width - 8; y: plot.height - 14 }
    }

    // 決まり
    Column {
        x: 680; y: 434
        width: 712
        spacing: 10
        UiText { text: "何が動くか"; role: "bodyStrong" }
        Repeater {
            model: [
                "区切り（列の境目）：x = 幅 × i ÷ n の位置へ横に滑る。番号 i が n 以上の区切りは、n が i を越えるにつれて 0 → 1 の濃さで右端から現れる",
                "ビームの矢：列の中心（幅 × (i + 0.5) ÷ n）に 1 本ずつ。区切りと同じ n で動くので、矢と列がずれない",
                "列の下の数（1 列のイオン数）と巡の刻み：列といっしょに動き、新しい列のものは同じ濃さで現れる",
                "数字（要約・所要・列の幅・ステータスバー）は補間しない。離した瞬間に新しい値へ切り替える（数字が流れると読めない）",
                "ドラッグ中：つまみが 1 目盛り動くたびに、その値へ 150 ms で向かう（途中で次の値が来たら、そこから向きを変える）。止めたら 220 ms で落ち着く",
                "左上の模式図も同じ n を使い、同じ時間で動く",
                "動きを減らす（Windows の設定または アプリの設定）：補間しない。新しい n の絵にすぐ切り替える。濃さの変化もなし"
            ]
            Row {
                required property string modelData
                spacing: 10
                Rectangle { width: 4; height: 4; radius: 2; color: Theme.textMuted; y: 9 }
                UiText { width: 698; text: modelData; wrapMode: Text.Wrap; role: "body" }
            }
        }
    }
}
