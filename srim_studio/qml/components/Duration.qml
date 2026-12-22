import QtQuick
import Theme

// 所要時間「1 時間 23 分」。数字は数字用の書体、単位は弱い色。時刻（15:42）と見分けるため「:」は使わない。
Row {
    id: root
    property int minutes: 0
    property string role: "body"
    property bool strong: false
    property color color: Theme.text
    readonly property int h: Math.floor(minutes / 60)
    readonly property int m: minutes % 60
    spacing: role === "display" ? 6 : 4
    baselineOffset: hq.visible ? hq.baselineOffset : mq.baselineOffset

    Quantity { id: hq; visible: root.h > 0; value: root.h; unit: i18n.t1("shell.unit.hour"); role: root.role; strong: root.strong; color: root.color }
    Quantity { id: mq; value: root.m; unit: i18n.t1("shell.unit.minute"); role: root.role; strong: root.strong; color: root.color }
}
