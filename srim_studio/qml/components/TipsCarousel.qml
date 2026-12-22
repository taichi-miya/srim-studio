import QtQuick
import Theme

// 計算を待つ間に読む「照射の Tips」のカード（チュートリアルを見ての修正点 28。docs/design/tips.md）。
// 中身は srim_studio/data/tips.json（backend.tips）。1 枚も無ければ何も出さない（高さ 0）。
// 自動で次へ（1 枚の長さに合わせて 8〜20 秒。interval で固定もできる）。ポインタを置くと止まる。
// キー：← →（前・次）、Space（止める・再開）。押して選べる ‹ › と「止める」。動きを減らす設定では、切り替えの薄い重ねと残り時間の細い帯を出さない。
FocusScope {
    id: root
    objectName: "tips"
    property var tips: []                  // [{ id, title, body, citation, imageUrl }]
    property int interval: 0               // 0 なら文字数から（読み終わる前に替えない）
    property bool autoPlay: true
    property int index: 0
    property bool held: false              // 本人が止めた（Space・「止める」）
    readonly property int count: tips ? tips.length : 0
    readonly property bool narrow: width < 420          // 狭いカード（3 計算の右の細い列）：前／次は中身の下、画像は上
    readonly property var current: count > 0 ? tips[Math.max(0, Math.min(index, count - 1))] : null
    readonly property bool paused: held || hover.hovered
    readonly property int dwell: interval > 0 ? interval
                               : current === null ? 8000
                               : Math.max(8000, Math.min(20000, 4000 + 60 * ((current.title || "").length + (current.body || "").length)))
    visible: count > 0
    implicitHeight: count > 0 ? card.height : 0
    activeFocusOnTab: count > 0

    function go(i) {
        if (count === 0) return;
        index = ((i % count) + count) % count;
        if (!Theme.reduceMotion) fade.restart();
        if (advance.running) advance.restart();
        bar.restartBar();
    }
    function next() { go(index + 1) }
    function prev() { go(index - 1) }
    onTipsChanged: { if (index >= count) index = 0; bar.restartBar() }
    Keys.onRightPressed: next()
    Keys.onLeftPressed: prev()
    Keys.onSpacePressed: held = !held

    Timer {
        id: advance
        objectName: "tips.timer"
        interval: root.dwell
        repeat: true
        running: root.visible && root.autoPlay && !root.paused && root.count > 1
        onTriggered: root.next()
    }
    HoverHandler { id: hover }

    Rectangle {
        id: card
        width: parent.width
        height: root.narrow ? nav.y + nav.height + Theme.space2 : body.y + body.height + Theme.space4
        radius: Theme.radiusM
        color: Theme.dark ? Theme.surfaceRaised : Theme.alpha(Theme.signal, 0.045)
        border.width: Theme.lineWidth
        border.color: root.activeFocus ? Theme.focus : Theme.alpha(Theme.signal, Theme.dark ? 0.35 : 0.22)

        // 見出しの行：印・「照射の Tips」・前／次と枚数・止める
        Row {
            id: head
            x: Theme.space4; y: Theme.space3
            spacing: Theme.space2
            Rectangle { width: 8; height: 8; radius: 4; color: Theme.signal; anchors.verticalCenter: parent.verticalCenter }
            UiText { text: i18n.t1("tour.tips.head"); role: "caption"; medium: true; color: Theme.signal; anchors.verticalCenter: parent.verticalCenter }
        }
        Row {        // 前／次・枚数・止める（狭いカードでは中身の下）
            id: nav
            x: root.narrow ? Theme.space2 : parent.width - width - Theme.space3
            y: root.narrow ? body.y + body.height + Theme.space2 : Theme.space2
            spacing: 2
            Repeater {
                model: [{ "name": "tips.prev", "flip": true }, { "name": "tips.next", "flip": false }]
                Rectangle {
                    required property var modelData
                    required property int index
                    objectName: modelData.name
                    visible: root.count > 1
                    width: 28; height: 28; radius: 14
                    color: nh.hovered ? Theme.hover : "transparent"
                    Icon { anchors.centerIn: parent; name: "chevronRight"; rotation: modelData.flip ? 180 : 0 }
                    HoverHandler { id: nh; cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: { if (modelData.flip) root.prev(); else root.next() } }
                    Accessible.role: Accessible.Button
                    Accessible.name: modelData.flip ? i18n.t1("tour.tips.prev") : i18n.t1("tour.tips.next")
                }
            }
            UiText {
                objectName: "tips.counter"
                anchors.verticalCenter: parent.verticalCenter
                text: (root.index + 1) + " / " + root.count
                role: "caption"; muted: true; numeric: true
                leftPadding: 4; rightPadding: 8
            }
            Rectangle {
                objectName: "tips.pause"
                visible: root.count > 1
                width: pauseText.implicitWidth + 20; height: 28; radius: 14
                color: ph.hovered ? Theme.hover : "transparent"
                UiText { id: pauseText; anchors.centerIn: parent; text: root.held ? i18n.t1("tour.tips.resume") : i18n.t1("tour.tips.pause"); role: "caption"; muted: true }
                HoverHandler { id: ph; cursorShape: Qt.PointingHandCursor }
                TapHandler { onTapped: root.held = !root.held }
                Accessible.role: Accessible.Button
                Accessible.name: root.held ? i18n.t1("tour.tips.resume_label") : i18n.t1("tour.tips.pause_label")
            }
        }

        // 中身（切り替えるたびに薄く重ねて出す）
        Item {
            id: body
            objectName: "tips.body"
            x: Theme.space4; y: head.y + head.height + Theme.space3
            width: parent.width - 2 * Theme.space4
            height: root.narrow ? textCol.y + textCol.height : Math.max(textCol.height, pic.visible ? pic.height : 0)
            NumberAnimation on opacity { id: fade; from: 0.0; to: 1.0; duration: Theme.durMid; easing.type: Theme.easing; running: false }
            Column {
                id: textCol
                y: root.narrow && pic.visible ? pic.height + Theme.space3 : 0
                width: parent.width - (pic.visible && !root.narrow ? pic.width + Theme.space4 : 0)
                spacing: Theme.space2
                UiText {
                    objectName: "tips.title"
                    width: parent.width; wrapMode: Text.Wrap
                    text: root.current ? root.current.title : ""
                    role: "bodyStrong"
                }
                UiText {
                    objectName: "tips.text"
                    width: parent.width; wrapMode: Text.Wrap
                    text: root.current ? root.current.body : ""
                }
                UiText {
                    objectName: "tips.citation"
                    width: parent.width; wrapMode: Text.Wrap
                    text: root.current ? root.current.citation : ""
                    role: "caption"; muted: true
                }
            }
            Image {
                id: pic
                objectName: "tips.image"
                x: root.narrow ? 0 : parent.width - width
                visible: root.current !== null && (root.current.imageUrl || "") !== "" && status === Image.Ready
                source: root.current && root.current.imageUrl ? root.current.imageUrl : ""
                width: root.narrow ? parent.width : 160; height: 120
                fillMode: Image.PreserveAspectFit
                asynchronous: true
            }
        }

        // 次へ移るまでの細い帯（止めているあいだは止まる。動きを減らす設定では出さない）
        Rectangle {
            id: bar
            objectName: "tips.dwellBar"
            visible: root.count > 1 && !Theme.reduceMotion && root.autoPlay
            x: Theme.space4; y: parent.height - 6
            height: 2; radius: 1
            color: Theme.signal
            property real frac: 0
            width: (parent.width - 2 * Theme.space4) * frac
            function restartBar() { grow.stop(); frac = 0; if (advance.running) grow.start() }
            NumberAnimation on frac { id: grow; from: 0; to: 1; duration: root.dwell; running: false }
            Connections { target: advance; function onRunningChanged() { bar.restartBar() } }
        }
    }
}
