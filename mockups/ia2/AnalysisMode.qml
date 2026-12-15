import QtQuick
import Theme
import components
import "../ProfileData.js" as P

// 分析モード：左の履歴で選んだ結果（4 材料の比較 ／ 3 MeV Si → SiO₂）がタブで開いている。
// 中の切り替え：深さの分布／押し込み（PIE）／計算の流れ／比べる。範囲と照射の計画はインスペクター（今と同じ）。
// 絵の向きを準備とそろえる：ビームは真上から、深さは下へ。断面の帯と dpa・濃度の図が同じ深さの軸を共有する。
Item {
    id: view
    readonly property int pad: Theme.space5
    readonly property real phi: 1.0e16
    readonly property real nAt: 7.968e22
    readonly property var dpa: P.vacSiO2.map(function (v) { return v * 1e8 * view.phi / view.nAt })
    readonly property var atp: P.ionSiO2.map(function (c) { return c * view.phi / view.nAt * 100 })
    readonly property real zMax: 3.0
    function maxOf(a) { var m = 0, k = 0; for (var i = 0; i < a.length; i++) if (a[i] > m) { m = a[i]; k = i } return { v: m, d: P.depth[k] } }
    readonly property var dpaPk: maxOf(dpa)
    readonly property var atPk: maxOf(atp)
    readonly property real plateau: { var s = 0, c = 0; for (var i = 0; i < P.depth.length; i++) if (P.depth[i] >= 0.1 && P.depth[i] <= 0.6) { s += dpa[i]; c++ } return s / c }

    Segmented {
        x: view.pad; y: 14
        width: 440
        small: true
        model: ["深さの分布", "押し込み（PIE）", "計算の流れ", "比べる"]
        currentIndex: 0
    }
    UiText { anchors.right: parent.right; anchors.rightMargin: view.pad; y: 20; text: "9 月の 5 材料　9/28　30,000 個"; role: "caption"; muted: true }
    Rectangle { y: 56; width: parent.width; height: 1; color: Theme.line }

    MixedText { id: title; x: view.pad; y: 76; text: "3 MeV Si → SiO2"; role: "heading" }
    Tag { anchors.left: title.right; anchors.leftMargin: 12; anchors.verticalCenter: title.verticalCenter; text: "K-P quick" }
    Row {
        anchors.right: parent.right; anchors.rightMargin: view.pad
        anchors.verticalCenter: title.verticalCenter
        spacing: 8
        AppButton { kind: "secondary"; icon: "copy"; text: "準備で複製"; keys: ["Ctrl", "D"] }
        AppButton { kind: "primary"; text: "分析を書き出す" }
    }

    Row {
        x: view.pad; y: 124
        spacing: 28
        Column { spacing: 4
            UiText { text: "照射量"; role: "caption"; muted: true }
            Item { width: phiV.implicitWidth; height: 28
                SciNumber { id: phiV; anchors.bottom: parent.bottom; anchors.bottomMargin: 2; mantissa: "1.0"; exponent: "16"; unit: "ions/cm²" } } }
        Column { spacing: 4
            UiText { text: "平均 dpa（プラトー）"; role: "caption"; muted: true }
            Quantity { value: view.plateau.toFixed(2); unit: "dpa"; role: "title"; strong: true; color: Theme.accent } }
        Column { spacing: 4
            MixedText { text: "ピーク（" + view.dpaPk.d.toFixed(2) + " µm）"; role: "caption"; muted: true }
            Quantity { value: view.dpaPk.v.toFixed(2); unit: "dpa"; role: "title" } }
        Column { spacing: 4
            MixedText { text: "注入 Si のピーク（" + view.atPk.d.toFixed(2) + " µm）"; role: "caption"; muted: true }
            Quantity { value: view.atPk.v.toFixed(3); unit: "at.%"; role: "title" } }
    }

    // 深さを縦に共有する 3 枚：断面の帯／dpa／注入 Si
    Item {
        id: fig
        x: view.pad; y: 196
        width: view.width - 2 * view.pad
        height: view.height - y - 20
        readonly property int figTop: 52
        readonly property int bot: 36
        readonly property real ph: height - figTop - bot
        function zy(z) { return figTop + ph * z / view.zMax }
        readonly property int stripX: 40
        readonly property int stripW: 96
        readonly property int p1X: stripX + stripW + 28
        readonly property int p1W: Math.round((width - p1X - 48) * 0.55)
        readonly property int p2X: p1X + p1W + 48
        readonly property int p2W: width - p2X - 8

        Canvas {
            anchors.fill: parent
            property color ink: Theme.text
            property color muted: Theme.textMuted
            property color acc: Theme.accent
            property color sec: Theme.chartSecondary
            onInkChanged: requestPaint()
            onAccChanged: requestPaint()
            onPaint: {
                var c = getContext("2d"); c.reset();
                var t = fig.figTop, h = fig.ph;
                // 選んだ範囲（プラトー 0.10–0.60）の帯を 3 枚にまたがって
                c.fillStyle = Qt.rgba(acc.r, acc.g, acc.b, Theme.dark ? 0.15 : 0.10);
                c.fillRect(fig.stripX, fig.zy(0.1), fig.width - fig.stripX - 8, fig.zy(0.6) - fig.zy(0.1));
                // 断面の帯（SiO₂ 2.65 g/cm³ の灰色）
                c.fillStyle = Qt.rgba(ink.r, ink.g, ink.b, Math.min(0.19, 0.03 + 0.032 * 2.65));
                c.fillRect(fig.stripX, t, fig.stripW, h);
                c.strokeStyle = Qt.rgba(muted.r, muted.g, muted.b, 0.75); c.lineWidth = 1;
                c.strokeRect(fig.stripX + 0.5, t + 0.5, fig.stripW - 1, h - 1);
                // ビーム：真上から
                c.strokeStyle = acc; c.fillStyle = acc; c.lineWidth = 1.5;
                for (var b = 0; b < 3; b++) {
                    var bx = fig.stripX + fig.stripW * (0.3 + 0.2 * b);
                    c.beginPath(); c.moveTo(bx, t - 30); c.lineTo(bx, t - 8); c.stroke();
                    c.beginPath(); c.moveTo(bx, t - 1); c.lineTo(bx - 4, t - 9); c.lineTo(bx + 4, t - 9); c.closePath(); c.fill();
                }
                // R_p の線（注入のピーク）
                c.lineWidth = 1.5;
                c.beginPath(); c.moveTo(fig.stripX, fig.zy(view.atPk.d)); c.lineTo(fig.stripX + fig.stripW, fig.zy(view.atPk.d)); c.stroke();

                function axes(x0, w, xmax, ticks) {
                    c.strokeStyle = muted; c.lineWidth = 1;
                    c.beginPath(); c.moveTo(x0, t); c.lineTo(x0, t + h); c.moveTo(x0, t); c.lineTo(x0 + w, t);
                    for (var i = 0; i < ticks.length; i++) { var x = x0 + w * ticks[i] / xmax; c.moveTo(x, t); c.lineTo(x, t - 5); }
                    c.stroke();
                    c.strokeStyle = Qt.rgba(muted.r, muted.g, muted.b, 0.25);
                    c.beginPath();
                    for (var z = 0.5; z < view.zMax + 0.01; z += 0.5) { c.moveTo(x0, fig.zy(z)); c.lineTo(x0 + w, fig.zy(z)); }
                    c.stroke();
                }
                function curve(x0, w, xmax, ys, col) {
                    c.strokeStyle = col; c.lineWidth = 2; c.beginPath();
                    c.moveTo(x0 + w * ys[0] / xmax, fig.zy(0));
                    for (var i = 0; i < ys.length; i++) c.lineTo(x0 + w * ys[i] / xmax, fig.zy(P.depth[i]));
                    c.stroke();
                }
                axes(fig.p1X, fig.p1W, 2.5, [0, 0.5, 1, 1.5, 2, 2.5]);
                curve(fig.p1X, fig.p1W, 2.5, view.dpa, acc);
                axes(fig.p2X, fig.p2W, 0.4, [0, 0.1, 0.2, 0.3, 0.4]);
                curve(fig.p2X, fig.p2W, 0.4, view.atp, sec);
                // ピークの点
                c.fillStyle = acc;
                c.beginPath(); c.arc(fig.p1X + fig.p1W * view.dpaPk.v / 2.5, fig.zy(view.dpaPk.d), 4, 0, Math.PI * 2); c.fill();
                c.fillStyle = sec;
                c.beginPath(); c.arc(fig.p2X + fig.p2W * view.atPk.v / 0.4, fig.zy(view.atPk.d), 4, 0, Math.PI * 2); c.fill();
                // 深さの目盛り
                c.strokeStyle = muted; c.lineWidth = 1; c.beginPath();
                for (var zz = 0; zz <= view.zMax + 0.001; zz += 0.1) {
                    var major = Math.abs(zz * 2 - Math.round(zz * 2)) < 0.01;
                    c.moveTo(fig.stripX - 4, fig.zy(zz)); c.lineTo(fig.stripX - (major ? 10 : 7), fig.zy(zz));
                }
                c.stroke();
            }
        }
        Repeater { model: [0, 0.5, 1, 1.5, 2, 2.5, 3]
            UiText { required property real modelData; text: modelData.toFixed(1); role: "caption"; muted: true; numeric: true; x: fig.stripX - 14 - width; y: fig.zy(modelData) - height / 2 } }
        UiText { x: 0; y: fig.figTop - 26; text: "深さ [µm]"; role: "caption"; muted: true }
        MixedText { x: fig.stripX; y: fig.figTop + fig.ph + 10; text: "SiO2　2.65 g/cm³"; role: "caption"; muted: true }
        MixedText { x: fig.stripX; y: 0; text: "3 MeV Si"; role: "caption"; color: Theme.accent; medium: true }

        // dpa の軸
        UiText { x: fig.p1X; y: 0; text: "dpa"; role: "bodyStrong" }
        Repeater { model: [0, 0.5, 1, 1.5, 2, 2.5]
            UiText { required property real modelData; text: modelData.toFixed(1); role: "caption"; muted: true; numeric: true; x: fig.p1X + fig.p1W * modelData / 2.5 - width / 2; y: fig.figTop - 26 } }
        MixedText { x: fig.p1X + fig.p1W * view.dpaPk.v / 2.5 - width - 10; y: fig.zy(view.dpaPk.d) - 10; text: view.dpaPk.v.toFixed(2) + " dpa　" + view.dpaPk.d.toFixed(2) + " µm"; role: "caption"; color: Theme.accent; medium: true }
        // 濃度の軸
        UiText { x: fig.p2X; y: 0; text: "注入 Si [at.%]"; role: "bodyStrong" }
        Repeater { model: [0, 0.1, 0.2, 0.3, 0.4]
            UiText { required property real modelData; text: modelData.toFixed(1); role: "caption"; muted: true; numeric: true; x: fig.p2X + fig.p2W * modelData / 0.4 - width / 2; y: fig.figTop - 26 } }
        MixedText { x: fig.p2X + fig.p2W * view.atPk.v / 0.4 - width - 14; y: fig.zy(view.atPk.d) - height / 2; text: view.atPk.v.toFixed(3) + " at.%"; role: "caption"; medium: true }
        // 選んだ範囲の名前
        MixedText { x: fig.p1X + fig.p1W * 0.25; y: fig.zy(0.35) - height / 2; text: "プラトー　平均 " + view.plateau.toFixed(2) + " dpa"; role: "caption"; color: Theme.accent; medium: true }
    }
}
