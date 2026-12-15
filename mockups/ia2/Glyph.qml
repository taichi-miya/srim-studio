import QtQuick
import Theme
import components

// 見本だけで足すアイコン（16 px・線幅 1.5）。無い名前は部品の Icon に任せる。
Item {
    id: root
    property string name: "gear"
    property color color: Theme.textMuted
    width: 16
    height: 16
    readonly property bool own: ["gear", "grid", "list", "grip", "history", "split", "queue", "block"].indexOf(name) >= 0

    Icon { anchors.fill: parent; visible: !root.own; name: root.own ? "dot" : root.name; color: root.color }
    Canvas {
        anchors.fill: parent
        visible: root.own
        property color ink: root.color
        onInkChanged: requestPaint()
        onPaint: {
            var c = getContext("2d");
            c.reset();
            c.strokeStyle = ink; c.fillStyle = ink;
            c.lineWidth = 1.5; c.lineCap = "round"; c.lineJoin = "round";
            c.scale(width / 16, height / 16);
            c.beginPath();
            switch (root.name) {
            case "gear":
                c.arc(8, 8, 2.2, 0, Math.PI * 2);
                c.moveTo(13, 8);
                c.arc(8, 8, 5, 0, Math.PI * 2);
                for (var i = 0; i < 6; i++) {
                    var a = i * Math.PI / 3;
                    c.moveTo(8 + Math.cos(a) * 5, 8 + Math.sin(a) * 5);
                    c.lineTo(8 + Math.cos(a) * 6.6, 8 + Math.sin(a) * 6.6);
                }
                break;
            case "grid":
                c.rect(2.5, 2.5, 4.5, 4.5); c.rect(9, 2.5, 4.5, 4.5); c.rect(2.5, 9, 4.5, 4.5); c.rect(9, 9, 4.5, 4.5);
                break;
            case "list":
                c.moveTo(2.5, 4); c.lineTo(13.5, 4); c.moveTo(2.5, 8); c.lineTo(13.5, 8); c.moveTo(2.5, 12); c.lineTo(13.5, 12);
                break;
            case "grip":
                c.stroke(); c.beginPath();
                for (var r = 0; r < 3; r++) for (var k = 0; k < 2; k++) { c.moveTo(6 + k * 4 + 1, 4 + r * 4); c.arc(6 + k * 4, 4 + r * 4, 1, 0, Math.PI * 2); }
                c.fill();
                return;
            case "history":
                c.arc(8, 8, 5.5, -Math.PI * 0.9, Math.PI * 0.75);
                c.moveTo(2.3, 4.5); c.lineTo(2.4, 7.3); c.lineTo(5.1, 6.8);
                c.moveTo(8, 5); c.lineTo(8, 8.2); c.lineTo(10.2, 9.6);
                break;
            case "split":
                c.moveTo(8, 2); c.lineTo(8, 5.5);
                c.moveTo(3, 8); c.lineTo(3, 14); c.moveTo(6.3, 8); c.lineTo(6.3, 14); c.moveTo(9.7, 8); c.lineTo(9.7, 14); c.moveTo(13, 8); c.lineTo(13, 14);
                c.moveTo(3, 8); c.lineTo(13, 8);
                break;
            case "queue":
                c.rect(2.5, 2.5, 11, 3); c.rect(2.5, 6.5, 11, 3); c.rect(2.5, 10.5, 7, 3);
                break;
            case "block":
                c.rect(2.5, 5, 8.5, 8.5); c.moveTo(2.5, 5); c.lineTo(5.5, 2.5); c.lineTo(13.5, 2.5); c.lineTo(13.5, 11); c.lineTo(11, 13.5);
                c.moveTo(11, 5); c.lineTo(13.5, 2.5);
                break;
            }
            c.stroke();
        }
    }
}
