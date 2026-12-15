import QtQuick
import Theme

// 実行中のビームの流れ（Scene の上に重ねる。待ちを照射そのものの絵で見せる。本人の参考動画の「扉の例」）。
// 青（signal）のイオンの点が、源から束を下り、列へ分かれて試料へ入り、止まる深さで消える。分かれる前の束には淡い光が上から下へ流れる。
// 進みの数が変わらなくても動き続ける。running で、見えていて、窓が見えている間だけ（Theme の Motion の時計。60 fps まで）。
// 点の数は列の数に合わせて減らす（全部で 30 個まで。軽く保つ）。遮蔽の列は板で止まる。
// 動きを減らす設定では点を流さず、束の光と止まる深さの点の濃さがゆっくり脈打つ。
// 位置は Scene の寸法（laneX・bandW・ys0・ys1・by・tanA・depthY）から決める。Scene.qml の Canvas の束の描き方と同じ道筋。
Item {
    id: root
    objectName: "beamFlow"
    property Item scene: null
    property bool running: false
    readonly property bool moving: use.running            // いま動いている（テストが見る）
    readonly property bool ok: scene !== null && running
    visible: ok

    MotionUse { id: use; running: root.ok && root.scene.visible }

    readonly property real period: 1.8                      // 源から止まる深さまでの秒
    readonly property int lanes: ok ? scene.nInt : 0
    readonly property int perLane: lanes > 10 ? 1 : lanes > 5 ? 2 : 3
    readonly property int count: Math.min(30, lanes * perLane)
    readonly property real endY: ok ? (scene.rpKnown ? scene.depthY(scene.rp) : scene.by + scene.bh * 0.25) : 0
    readonly property real slabTop: ok ? scene.ys1 + (scene.by - scene.ys1) * 0.30 : 0
    readonly property real cx: ok ? scene.bx + scene.bw * 0.5 : 0
    function sx(x0, y) { return x0 - scene.tanA * (scene.by - y) }

    // 分かれる前の束を下る光
    Item {
        visible: root.ok
        x: 0
        y: root.ok ? scene.beamTop : 0
        width: parent.width
        height: root.ok ? Math.max(1, scene.ys0 - scene.beamTop) : 0
        clip: true
        Rectangle {
            objectName: "beamShimmer"
            readonly property real p: (use.t / 1.2) % 1
            readonly property real yy: Theme.reduceMotion ? 0 : -height + p * (parent.height + height)
            width: root.ok ? scene.trunkW + 8 : 0
            height: Theme.reduceMotion ? parent.height : 30
            x: root.ok ? root.sx(root.cx, scene.beamTop + yy + height / 2) - width / 2 : 0
            y: yy
            opacity: Theme.reduceMotion ? 0.2 + 0.5 * use.pulse(1.6) : 1
            gradient: Gradient {
                GradientStop { position: 0.0; color: Theme.alpha(Theme.signal, 0) }
                GradientStop { position: 0.5; color: Theme.alpha(Theme.signal, Theme.dark ? 0.30 : 0.22) }
                GradientStop { position: 1.0; color: Theme.alpha(Theme.signal, 0) }
            }
        }
    }

    // イオンの点：列ごとに perLane 個。位相をずらして、途切れずに流れる
    Repeater {
        model: root.ok ? root.count : 0
        Rectangle {
            id: dot
            required property int index
            objectName: "ionDot." + index
            readonly property int lane: root.perLane > 1 ? Math.floor(index / root.perLane) : Math.floor(index * root.lanes / Math.max(1, root.count))
            readonly property int k: root.perLane > 1 ? index % root.perLane : 0
            readonly property bool shield: scene.byType && scene.slotTypes[lane] !== undefined && scene.slotTypes[lane].kind === "shield"
            readonly property bool split: scene.stage >= 3
            readonly property real stop: shield ? root.slabTop : root.endY
            // 0〜1：源 → 分かれ始め（ys0）→ 列（ys1）→ 止まる深さ
            readonly property real p: Theme.reduceMotion ? 1.0 : (use.t / root.period + (k + scene.jitter(lane, k) * 0.6) / root.perLane) % 1
            readonly property real xt: root.cx + ((lane + (k + 0.5) / root.perLane) / Math.max(1, scene.nn) - 0.5) * scene.trunkW
            readonly property real xl: (split ? scene.laneX(lane) : root.cx) + ((k + 0.5) / root.perLane - 0.5) * scene.bandW(lane)
            readonly property var pos: {
                var top = scene.beamTop, y0 = scene.ys0, y1 = scene.ys1, total = stop - top;
                var y = top + p * total;
                if (y <= y0 || !split) return { "x": root.sx(split ? xt : xl, y), "y": y };
                if (y >= y1) return { "x": root.sx(xl, y), "y": y };
                var s = (y - y0) / Math.max(1, y1 - y0), ym = (y0 + y1) / 2, u = 1 - s;   // 分かれる曲線（Canvas と同じ 3 次の曲線）
                var bx = u * u * u * root.sx(xt, y0) + 3 * u * u * s * root.sx(xt, ym) + 3 * u * s * s * root.sx(xl, ym) + s * s * s * root.sx(xl, y1);
                var by = u * u * u * y0 + 3 * u * u * s * ym + 3 * u * s * s * ym + s * s * s * y1;
                return { "x": bx, "y": by };
            }
            visible: scene.laneAlpha(lane) > 0
            width: 4
            height: 4
            radius: 2
            x: pos.x - 2
            y: pos.y - 2
            color: Theme.signal
            // 入ってすぐは薄く、止まる深さの手前で消える（積もった点に混ざる）
            opacity: Theme.reduceMotion ? (0.25 + 0.6 * use.pulse(1.6)) * scene.laneAlpha(lane)
                                        : Math.min(1, p / 0.08, (1 - p) / 0.12) * scene.laneAlpha(lane)
        }
    }
}
