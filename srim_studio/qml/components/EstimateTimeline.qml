import QtQuick
import Theme

// 見積もりの時間の帯。計算ごとの所要を 1 本の時計の軸に順に並べる（キュー式なので、だいたいこの順に終わる）。
// 右端の終了予定だけ強調色。
Item {
    id: root
    property int startMinute: 14 * 60 + 19       // いまの時刻（0:00 からの分）
    property var jobs: [{ "label": "3 MeV Si → SiO2", "minutes": 26 }]
    property string endText: ""                 // 終了予定の表示（見積もりの終了予定。空なら分の和から）
    readonly property int total: {
        var t = 0;
        for (var i = 0; i < jobs.length; i++) t += jobs[i].minutes;
        return t;
    }
    readonly property int endMinute: startMinute + total
    readonly property int barY: 28
    readonly property int barH: 48

    function clock(m) { var h = Math.floor(m / 60) % 24, mm = m % 60; return (h < 10 ? "0" : "") + h + ":" + (mm < 10 ? "0" : "") + mm }
    function xFor(m) { return Math.round((width - 1) * (m - startMinute) / total) }

    // 目盛り（15 分ごと）
    Repeater {
        model: {
            var a = [], first = Math.ceil((root.startMinute + 1) / 15) * 15;
            for (var m = first; m < root.endMinute; m += 15)
                if (m - root.startMinute > root.total * 0.14 && root.endMinute - m > root.total * 0.17) a.push(m);   // いま・終了予定の文字と重ねない
            return a;
        }
        Item {
            required property int modelData
            Rectangle { x: root.xFor(modelData); y: 20; width: 1; height: root.barY + root.barH - 20 + 4; color: Theme.line }
            UiText {
                x: root.xFor(modelData) - Math.round(width / 2)
                y: 0
                text: root.clock(modelData)
                role: "caption"; numeric: true; muted: true
            }
        }
    }
    Row {
        x: 0; y: 0; spacing: 6
        UiText { text: root.clock(root.startMinute); role: "caption"; numeric: true; muted: true }
        UiText { text: i18n.t1("calc.timeline.now"); role: "caption"; muted: true }
    }

    // 計算ごとの区切り
    Repeater {
        model: root.jobs
        Item {
            id: seg
            required property int index
            required property var modelData
            readonly property int before: {
                var t = 0;
                for (var i = 0; i < index; i++) t += root.jobs[i].minutes;
                return t;
            }
            x: root.xFor(root.startMinute + before)
            y: root.barY
            width: root.xFor(root.startMinute + before + modelData.minutes) - x - (index < root.jobs.length - 1 ? 2 : 0)
            height: root.barH
            Rectangle {
                anchors.fill: parent
                radius: Theme.radiusS
                color: Theme.dark ? Theme.surfaceRaised : Theme.surfaceRaised
                border.width: 1
                border.color: Theme.line
            }
            Column {
                x: 12
                anchors.verticalCenter: parent.verticalCenter
                spacing: 2
                MixedText { text: seg.modelData.label; role: "caption"; medium: true }
                Row {
                    spacing: 8
                    Duration { minutes: seg.modelData.minutes; role: "caption"; color: Theme.textMuted }
                }
            }
        }
    }

    // 終了予定
    Rectangle { x: root.width - 2; y: 20; width: 2; height: root.barY + root.barH - 20 + 8; color: Theme.accent }
    Row {
        anchors.right: parent.right
        y: 0
        spacing: 6
        UiText { text: i18n.t1("calc.timeline.finish"); role: "caption"; color: Theme.accent }
        UiText { text: root.endText || root.clock(root.endMinute); role: "caption"; numeric: true; medium: true; color: Theme.accent }
    }
}
