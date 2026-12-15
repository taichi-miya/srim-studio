import QtQuick
import Theme

// ステータスバーの 1 項目「名前 値」。値は数字用の書体。
Row {
    id: root
    property string label: ""
    property string value: ""
    property string unit: ""
    property bool accent: false
    default property alias extra: more.data
    spacing: 6
    baselineOffset: lab.baselineOffset
    UiText { id: lab; text: root.label; role: "caption"; muted: true; anchors.verticalCenter: parent.verticalCenter }
    Quantity {
        visible: root.value.length > 0
        anchors.verticalCenter: parent.verticalCenter
        value: root.value; unit: root.unit; role: "caption"; strong: true
        color: root.accent ? Theme.accent : Theme.text
    }
    Row { id: more; spacing: 6; anchors.verticalCenter: parent.verticalCenter }
}
