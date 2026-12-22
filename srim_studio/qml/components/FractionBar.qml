import QtQuick
import Theme
import "DegraderTone.js" as Tone

// ディグレーダーの割合の帯：横 1 本を種類の割合（全体に対する %）で区切る。遮蔽は斜線（ビームが当たらない時間）。
// 下に「ビームが当たる時間」（duty）を大きく。entries: detail(id).entries（percent・name・kind）。
Item {
    id: root
    property var entries: []
    property string dutyText: ""
    property real duty: -1
    property int highlightEntry: -1
    readonly property real total: { var t = 0; for (var i = 0; i < entries.length; i++) t += Math.max(0, entries[i].percent || 0); return t }
    readonly property int barH: 36
    implicitHeight: barH + 8 + dutyRow.height + (dutyNote.visible ? dutyNote.height + 2 : 0)

    function segX(i) {
        var t = 0;
        for (var j = 0; j < i; j++) t += Math.max(0, entries[j].percent || 0);
        return total > 0 ? Math.round(width * t / total) : 0;
    }
    function segW(i) { return total > 0 ? segX(i + 1) - segX(i) : 0 }

    Rectangle {
        width: parent.width; height: root.barH
        radius: Theme.radiusXS
        color: "transparent"
        border.width: Theme.lineWidth
        border.color: Theme.line
        visible: root.total <= 0
        UiText { anchors.centerIn: parent; text: i18n.t1("degrader.bar.empty"); role: "caption"; muted: true }
    }
    Repeater {
        model: root.total > 0 ? root.entries.length : 0
        Item {
            id: seg
            required property int index
            readonly property var e: root.entries[index]
            readonly property var t: Tone.tone(root.entries, index)
            objectName: "fractionSeg." + index
            x: root.segX(index)
            width: root.segW(index)
            height: root.barH
            visible: width > 0
            clip: true
            Rectangle { anchors.fill: parent; color: seg.t.a > 0 ? Theme.alpha(Theme.text, seg.t.a) : "transparent" }
            Canvas {
                id: hatch
                anchors.fill: parent
                visible: seg.t.hatch
                property color ink: Theme.text
                onInkChanged: requestPaint()
                onWidthChanged: requestPaint()
                onPaint: {
                    var c = getContext("2d"); c.reset();
                    c.strokeStyle = Theme.alpha(ink, 0.45); c.lineWidth = 1;
                    c.beginPath();
                    for (var h = -height; h < width; h += 6) { c.moveTo(h, height); c.lineTo(h + height, 0) }
                    c.stroke();
                }
            }
            Rectangle {
                anchors.fill: parent
                color: "transparent"
                border.width: root.highlightEntry === seg.index ? 2 : Theme.lineWidth
                border.color: root.highlightEntry === seg.index ? Theme.signalLine : Theme.alpha(Theme.textMuted, 0.8)
            }
            Rectangle {     // 斜線の上でも読めるように、名前の下に地を敷く
                visible: segLabel.visible && seg.t.hatch
                anchors.centerIn: segLabel
                width: segLabel.width + 6; height: segLabel.height
                color: Theme.surface
            }
            MixedText {
                id: segLabel
                anchors.centerIn: parent
                visible: seg.width > width + 8
                text: Tone.shortName(seg.e, i18n.t1("degrader.short.open"), i18n.t1("degrader.short.shield"))
                role: "caption"; medium: true
            }
        }
    }
    Row {
        id: dutyRow
        y: root.barH + 8
        spacing: Theme.space3
        UiText { anchors.baseline: dutyVal.baseline; text: i18n.t1("degrader.bar.duty"); role: "caption"; muted: true }
        UiText {
            id: dutyVal
            objectName: "fractionBar.duty"
            text: root.dutyText !== "" ? root.dutyText : "—"
            role: "title"; numeric: true
        }
        MixedText {
            anchors.verticalCenter: dutyVal.verticalCenter
            visible: root.duty >= 0 && root.dutyText.indexOf("%") < 0
            text: i18n.t("degrader.bar.percent", { percent: (100 * root.duty).toFixed(1) })
            role: "caption"; muted: true
        }
    }
    UiText {
        id: dutyNote
        y: dutyRow.y + dutyRow.height + 2
        width: root.width
        visible: root.duty >= 0 && root.duty < 1
        wrapMode: Text.Wrap
        text: i18n.t1("degrader.bar.note")
        role: "caption"; muted: true
    }
}
