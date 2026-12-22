import QtQuick
import Theme

// 「計算中」の小さな印（どこでも同じ形：ステータスバー・履歴の行・タブ・計算の画面・見積もりの段・チュートリアルの吹き出し）。
// 青（signal）の細い輪の一部が回り続ける（1 周 1.2 秒）。演出の長さに頼らない（止まっていないことを示すだけ）。
// active で、見えていて、窓が見えている間だけ動く（Theme の Motion の時計。60 fps まで。最小化・計算が終わると止まる）。
// 動きを減らす設定では回さず、4 分の 3 の輪の濃さがゆっくり脈打つ（1.6 秒。止まっていないことは分かる）。active が false なら何も描かない。
// docs/design_system.md §6 の「繰り返す動きは使わない」の例外（チュートリアルを見ての修正点 26・本人の参考動画・2026-12-15 の指摘）。
Item {
    id: root
    property bool active: true
    property int size: 12
    readonly property bool moving: use.running          // いま動いている（テストが見る）
    implicitWidth: size
    implicitHeight: size
    width: size
    height: size
    Accessible.role: Accessible.Animation
    Accessible.name: i18n.t1("shell.busy")

    MotionUse { id: use; running: root.active && root.visible }

    Canvas {
        id: ring
        objectName: "busyRing"
        anchors.fill: parent
        visible: root.active
        antialiasing: true
        rotation: Theme.reduceMotion ? 0 : (use.t * 300) % 360
        opacity: Theme.reduceMotion ? 0.35 + 0.65 * use.pulse(1.6) : 1
        property color tone: Theme.signal
        onToneChanged: requestPaint()
        onWidthChanged: requestPaint()
        onPaint: {
            var c = getContext("2d");
            c.reset();
            var r = Math.max(2, width / 2 - 1.5), cx = width / 2, cy = height / 2;
            c.lineWidth = Math.max(1.5, width / 8);
            c.lineCap = "round";
            c.strokeStyle = Theme.alpha(tone, 0.22);
            c.beginPath(); c.arc(cx, cy, r, 0, 2 * Math.PI); c.stroke();
            c.strokeStyle = tone;
            c.beginPath(); c.arc(cx, cy, r, -Math.PI / 2, -Math.PI / 2 + (Theme.reduceMotion ? 1.5 : 0.6) * Math.PI); c.stroke();
        }
        Connections { target: Theme; function onReduceMotionChanged() { ring.requestPaint() } }
    }
}
