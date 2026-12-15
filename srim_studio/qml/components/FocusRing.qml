import QtQuick
import Theme

// キーボードのフォーカスの印。全部の部品で同じ見た目（focus 色・2 px・部品の角丸＋2）。
Rectangle {
    property real targetRadius: Theme.radiusS
    anchors.fill: parent
    anchors.margins: -3
    radius: targetRadius + 3
    color: "transparent"
    border.width: Theme.focusWidth
    border.color: Theme.focus
}
