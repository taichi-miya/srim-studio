import QtQuick
import Theme

// 繰り返す動きの時計（Theme の Motion）を使う印。見えない部品。running の間だけ時計を回し、t（秒）が進む。
// 部品の側で t から角度・位置・濃さを決める。動きを減らす設定でも時計は止めない（回す代わりに濃さを脈打たせる）。
// pulse(周期) は 0〜1 をゆっくり行き来する値（動きを減らす設定の、控えめな脈打ち）。
Item {
    id: u
    property bool running: false
    readonly property real t: running ? Motion.time : 0
    property bool _held: false
    visible: false
    width: 0
    height: 0
    function pulse(period) { return 0.5 + 0.5 * Math.cos(2 * Math.PI * t / period) }
    function _sync() {
        if (running && !_held) { _held = true; Motion.users = Motion.users + 1 }
        else if (!running && _held) { _held = false; Motion.users = Math.max(0, Motion.users - 1) }
    }
    onRunningChanged: _sync()
    Component.onCompleted: _sync()
    Component.onDestruction: if (_held) { _held = false; Motion.users = Math.max(0, Motion.users - 1) }
}
