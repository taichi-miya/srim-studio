import QtQuick
import Theme

// 計算の流れの矢印（演算）。横向き。上に演算の式、下に使う値（あれば）。
// 10 のべき乗を掛ける式は opExp ＋ opPost で書く（例 opExp "8"、opPost "Å/cm" → × 10⁸ Å/cm）。
Item {
    id: root
    property string op: ""           // 例 "÷ q·e·A"
    property string opExp: ""
    property string opPost: ""
    property string note: ""         // 例 "q = 2"
    property string note2: ""        // 2 行目（例 "A = 1.00 cm²"）
    property bool highlighted: false
    implicitHeight: 68
    readonly property int mid: Math.round(height / 2)
    readonly property color ink: highlighted ? Theme.accent : Theme.textMuted
    readonly property color opInk: highlighted ? Theme.accent : Theme.text

    Rectangle { x: 4; y: root.mid; width: root.width - 12; height: 1; color: root.ink }
    Canvas {
        x: root.width - 10; y: root.mid - 4
        width: 8; height: 9
        property color fill: root.ink
        onFillChanged: requestPaint()
        onPaint: {
            var c = getContext("2d"); c.reset();
            c.fillStyle = fill;
            c.beginPath(); c.moveTo(0, 0); c.lineTo(7, 4.5); c.lineTo(0, 9); c.closePath(); c.fill();
        }
    }
    Row {
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.horizontalCenterOffset: -2
        y: root.mid - 22
        MixedText { visible: root.opExp.length === 0; text: root.op; underscores: true; role: "caption"; medium: true; color: root.opInk }
        SciNumber {
            visible: root.opExp.length > 0
            mantissa: ""
            exponent: root.opExp
            role: "caption"
            color: root.opInk
        }
        UiText { visible: root.opPost.length > 0; text: root.opPost; role: "caption"; color: root.opInk }
    }
    MixedText {
        visible: root.note.length > 0
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.horizontalCenterOffset: -2
        y: root.mid + 6
        text: root.note
        role: "caption"
        muted: true
    }
    MixedText {
        visible: root.note2.length > 0
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.horizontalCenterOffset: -2
        y: root.mid + 22
        text: root.note2
        role: "caption"
        muted: true
    }
}
