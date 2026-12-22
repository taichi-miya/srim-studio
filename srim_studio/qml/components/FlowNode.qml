import QtQuick
import Theme

// 計算の流れの箱 1 つ（量）。1 行目に名前と記号、2 行目に値（等幅数字）、3 行目に単位。
// kind: "input"（押して編集できる。欄の見た目）／"derived"（計算値）／"result"（答え）／"blank"（後の練習用：値の代わりに空の入力欄）
Item {
    id: root
    property string name: ""
    property string symbol: ""
    property string value: ""          // ふつうの数値
    property string mantissa: ""       // 指数で書くとき（"6.24" と "11"）
    property string exponent: ""
    property string unit: ""
    property string kind: "derived"
    property bool highlighted: false   // インスペクターの出力にホバーしたとき
    signal activated()                 // kind が input のとき、押す・Enter で
    activeFocusOnTab: kind === "input"
    Keys.onReturnPressed: if (kind === "input") root.activated()
    Keys.onEnterPressed: if (kind === "input") root.activated()
    implicitWidth: 132
    implicitHeight: 68

    Rectangle {
        anchors.fill: parent
        radius: Theme.radiusS
        color: root.highlighted ? Theme.selection
             : root.kind === "input" || root.kind === "blank" ? (Theme.dark ? Theme.surfaceRaised : Theme.surface)
             : Theme.dark ? Theme.alpha(Theme.text, 0.04) : Theme.surfaceRaised
        border.width: root.kind === "result" || root.highlighted ? 1.5 : 1
        border.color: root.kind === "result" || root.highlighted ? Theme.accent
                    : root.kind === "input" ? Theme.inputBorder : Theme.line
    }

    Row {
        x: 10; y: 8
        spacing: 6
        UiText { objectName: root.objectName + ".name"; text: root.name; role: "caption"; muted: true }
        MixedText { text: root.symbol; role: "caption"; medium: true; color: Theme.textMuted; visible: root.symbol.length > 0 }
    }
    Item {
        x: 10; y: 26
        width: parent.width - 20
        height: 20
        Quantity {
            visible: root.mantissa.length === 0 && root.kind !== "blank"
            value: root.value
            strong: root.kind === "result"
            color: root.kind === "result" ? Theme.accent : Theme.text
        }
        SciNumber {
            visible: root.mantissa.length > 0 && root.kind !== "blank"
            mantissa: root.mantissa
            exponent: root.exponent
        }
        Rectangle {   // 練習用の空欄（今は使わない）
            visible: root.kind === "blank"
            width: 72; height: 22; radius: 4
            color: Theme.dark ? Theme.surfaceRaised : Theme.surface
            border.width: 1; border.color: Theme.line
        }
    }
    MixedText {   // 単位は 3 行目に弱い色で
        x: 10; y: 46
        visible: root.unit.length > 0
        text: root.unit
        role: "caption"
        muted: true
    }
    FocusRing { visible: root.activeFocus; targetRadius: Theme.radiusS }
    MouseArea {
        anchors.fill: parent
        enabled: root.kind === "input"
        cursorShape: Qt.PointingHandCursor
        onClicked: root.activated()
    }
}
