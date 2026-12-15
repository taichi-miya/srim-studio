pragma Singleton
import QtQuick

// 繰り返す動き（計算中の印・進みの分からない帯・実行中のビームの流れ）の時計。docs/design_system.md §6。
// 時計は 1 つ（Timer 16 ms：60 fps まで）。動きを使う部品（components/MotionUse）がいて、窓が見えている間だけ回る。
// 計算が終わって使う部品がいなくなる・窓を最小化する・隠すと止まる（CPU を使い続けない）。time は回っている間だけ進む秒。
QtObject {
    id: m
    property bool live: true            // 窓が見えている（Main.qml が、最小化・隠したときに false にする）
    property int users: 0               // いま動きを使っている部品の数（MotionUse が数える）
    property real time: 0
    readonly property bool running: users > 0 && live
    readonly property int interval: 16
    property real _last: 0
    onRunningChanged: _last = Date.now()
    property Timer _timer: Timer {
        objectName: "motionClock"
        interval: m.interval
        repeat: true
        running: m.running
        onTriggered: {
            var now = Date.now();
            m.time += Math.min(0.1, Math.max(0, (now - m._last) / 1000));      // 止まっていた分は飛ばさない
            m._last = now;
        }
    }
}
