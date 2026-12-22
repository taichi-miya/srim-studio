import QtQuick
import Theme

// 使うコア数。1〜論理コア数。物理コア数に目印。超えたら直下に一言。
// auto：値はアプリが決めた本数（おまかせ）。選んだところまでの帯とつまみを薄い色にする（動かせば使う側が手動にする）。
// undecided：本数がまだ決まっていない（見積もりのあとに決まる）。帯とつまみを出さない。
Item {
    id: root
    property int value: 16
    property int physical: 16
    property int logical: 32
    property bool showBox: true            // false なら数の箱を出さない（使う側が数値の欄を横に置く）
    property bool auto: false
    property bool undecided: false
    signal moved(int value)               // 整数（1〜logical）。値は使う側が更新する
    implicitWidth: 280
    implicitHeight: 56
    activeFocusOnTab: true
    Keys.onLeftPressed: _emit(value - 1)
    Keys.onRightPressed: _emit(value + 1)
    function _emit(v) {
        v = Math.max(1, Math.min(logical, v))
        if (v !== value) moved(v)
    }
    function _valueAt(x) { return Math.round(1 + (x - 10) / (track.width - 20) * (logical - 1)) }

    function xFor(v) { return Math.round(10 + (track.width - 20) * (v - 1) / (logical - 1)) }

    Item {
        id: track
        width: parent.width - (showBox ? valueBox.width + 12 : 0)
        height: 24
        Rectangle {   // 全体の溝
            x: 10; width: parent.width - 20
            anchors.verticalCenter: parent.verticalCenter
            height: 4; radius: 2
            color: Theme.track
        }
        Rectangle {   // 選んだところまで（おまかせは薄い色）
            visible: !root.undecided
            x: 10; width: root.xFor(root.value) - 10
            anchors.verticalCenter: parent.verticalCenter
            height: 4; radius: 2
            color: root.auto ? Theme.alpha(Theme.accent, 0.4) : Theme.accent
        }
        Rectangle {   // 物理コア数の目印
            x: root.xFor(root.physical) - 1
            width: 2; height: 12; radius: 1
            anchors.verticalCenter: parent.verticalCenter
            color: Theme.textMuted
            visible: root.physical !== root.value || root.undecided
        }
        Rectangle {   // つまみ
            visible: !root.undecided
            width: 16; height: 16; radius: 8
            x: root.xFor(root.value) - 8
            anchors.verticalCenter: parent.verticalCenter
            color: Theme.dark ? Theme.text : Theme.surface
            border.width: 2
            border.color: root.auto ? Theme.alpha(Theme.accent, 0.5) : Theme.accent
        }
    }
    Rectangle {
        id: valueBox
        visible: root.showBox
        anchors.right: parent.right
        width: 48
        height: Theme.fieldHeight
        y: -2
        radius: Theme.radiusS
        color: Theme.dark ? Theme.surfaceRaised : Theme.surface
        border.width: Theme.lineWidth
        border.color: Theme.line
        UiText {
            anchors.centerIn: parent
            text: root.undecided ? "—" : root.value
            numeric: true
            medium: true
        }
    }
    FocusRing { visible: root.activeFocus; width: track.width; height: track.height; targetRadius: 6 }
    MouseArea {
        x: 0; y: 0
        width: track.width; height: track.height
        cursorShape: Qt.PointingHandCursor
        function pick(m) { var v = Math.max(1, Math.min(root.logical, root._valueAt(m.x))); if (v !== root.value) root.moved(v) }
        onPressed: (m) => { root.forceActiveFocus(); pick(m) }
        onPositionChanged: (m) => pick(m)
    }
    MixedText {
        x: 10
        y: 32
        text: root.value > root.physical ? i18n.t1("calc.core.beyond")
                                         : i18n.t("calc.core.counts", { p: String(root.physical), l: String(root.logical) })
        role: "caption"
        muted: true
    }
}
