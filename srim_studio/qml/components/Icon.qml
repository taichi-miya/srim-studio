import QtQuick
import Theme

// 線のアイコン。16 px・線幅 1.5・色は文字の役割と同じ（自分の色は持たない）。
Canvas {
    id: root
    property string name: "search"
    property color color: Theme.textMuted
    property real stroke: 1.5
    width: 16
    height: 16
    onNameChanged: requestPaint()
    onColorChanged: requestPaint()

    onPaint: {
        var c = getContext("2d");
        c.reset();
        c.strokeStyle = root.color;
        c.fillStyle = root.color;
        c.lineWidth = root.stroke;
        c.lineCap = "round";
        c.lineJoin = "round";
        var s = width / 16;
        c.scale(s, s);
        c.beginPath();
        switch (root.name) {
        case "search":
            c.arc(7, 7, 4.5, 0, Math.PI * 2);
            c.moveTo(10.4, 10.4); c.lineTo(13.5, 13.5);
            break;
        case "plus":
            c.moveTo(8, 3.5); c.lineTo(8, 12.5);
            c.moveTo(3.5, 8); c.lineTo(12.5, 8);
            break;
        case "chevronUp":
            c.moveTo(4.5, 9.75); c.lineTo(8, 6.25); c.lineTo(11.5, 9.75);
            break;
        case "chevronDown":
            c.moveTo(4.5, 6.25); c.lineTo(8, 9.75); c.lineTo(11.5, 6.25);
            break;
        case "chevronRight":
            c.moveTo(6.25, 4.5); c.lineTo(9.75, 8); c.lineTo(6.25, 11.5);
            break;
        case "check":
            c.moveTo(3.5, 8.5); c.lineTo(6.5, 11.5); c.lineTo(12.5, 4.5);
            break;
        case "sort":
            c.moveTo(5, 3.5); c.lineTo(5, 12.5);
            c.moveTo(2.75, 5.75); c.lineTo(5, 3.5); c.lineTo(7.25, 5.75);
            c.moveTo(11, 12.5); c.lineTo(11, 3.5);
            c.moveTo(8.75, 10.25); c.lineTo(11, 12.5); c.lineTo(13.25, 10.25);
            break;
        case "copy":
            c.rect(5.5, 5.5, 8, 8);
            c.moveTo(3.5, 10.5); c.lineTo(2.5, 10.5); c.lineTo(2.5, 2.5); c.lineTo(10.5, 2.5); c.lineTo(10.5, 3.5);
            break;
        case "folder":
            c.moveTo(2.5, 4.5); c.lineTo(6.25, 4.5); c.lineTo(7.5, 6); c.lineTo(13.5, 6);
            c.lineTo(13.5, 12.5); c.lineTo(2.5, 12.5); c.closePath();
            break;
        case "close":
            c.moveTo(4.5, 4.5); c.lineTo(11.5, 11.5);
            c.moveTo(11.5, 4.5); c.lineTo(4.5, 11.5);
            break;
        case "play":
            c.moveTo(5, 3.5); c.lineTo(12.5, 8); c.lineTo(5, 12.5); c.closePath();
            break;
        case "info":
            c.arc(8, 8, 5.75, 0, Math.PI * 2);
            c.moveTo(8, 7.25); c.lineTo(8, 10.75);
            c.stroke();
            c.beginPath();
            c.arc(8, 5.1, 0.85, 0, Math.PI * 2);
            c.fill();
            return;
        case "dot":
            c.arc(8, 8, 3, 0, Math.PI * 2);
            c.fill();
            return;
        case "sidebar":  // 左ペインを開く・閉じる
            c.rect(2.5, 3, 11, 10);
            c.moveTo(6.5, 3); c.lineTo(6.5, 13);
            break;
        case "layers":   // 材料（層の断面）
            c.rect(3, 2.5, 10, 11);
            c.moveTo(3, 6.5); c.lineTo(13, 6.5);
            c.moveTo(3, 9.5); c.lineTo(13, 9.5);
            break;
        case "beam":     // ビーム（標的に当たるイオン：矢印と、斜線つきの標的の面）
            c.moveTo(1.5, 8); c.lineTo(9, 8);
            c.moveTo(6.5, 5.5); c.lineTo(9, 8); c.lineTo(6.5, 10.5);
            c.moveTo(11.5, 2.5); c.lineTo(11.5, 13.5);
            c.moveTo(11.5, 5); c.lineTo(14, 2.5);
            c.moveTo(11.5, 9); c.lineTo(14, 6.5);
            c.moveTo(11.5, 13); c.lineTo(14, 10.5);
            break;
        case "clock":    // 計算（見積もり・実行）
            c.arc(8, 8, 5.75, 0, Math.PI * 2);
            c.moveTo(8, 8); c.lineTo(8, 5);
            c.moveTo(8, 8); c.lineTo(10.5, 9.5);
            break;
        case "chart":    // 結果（深さプロファイル）
            c.moveTo(2.5, 2.5); c.lineTo(2.5, 13.5); c.lineTo(13.5, 13.5);
            c.moveTo(4.5, 11.5); c.lineTo(7, 8.5); c.lineTo(9, 9.5); c.lineTo(12.5, 4.5);
            break;
        case "corner":   // Enter キーの印
            c.moveTo(12.5, 3.5); c.lineTo(12.5, 9.5); c.lineTo(4, 9.5);
            c.moveTo(6.5, 7); c.lineTo(4, 9.5); c.lineTo(6.5, 12);
            break;
        }
        c.stroke();
    }
}
