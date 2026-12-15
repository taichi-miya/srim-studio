import QtQuick
import Theme

// コレクションの 1 行（2 行組み）。選択＝強調色の薄い地、ホバー＝わずかな地、キーボードの位置＝フォーカスリング。
Item {
    id: root
    property string title: ""
    property string trailing: ""            // 1 行目の右（数値）
    property string trailingUnit: ""
    property string subtitle: ""
    property string subtrailing: ""         // 2 行目の右（状態や日付）
    property bool subtrailingAccent: false
    property bool selected: false
    property bool titleIsFormula: true      // false なら名前の数字を下付きにしない（「F82H」）
    property bool hovered: false            // 見本で強制表示する用。本物のホバーは hot
    property bool showFocus: false
    property string hoverAction: ""         // ホバー中に右端に出るボタンの文言（例「複製」）
    property var hoverKeys: []
    signal clicked(int modifiers)
    signal hoverActionClicked()
    signal activated()                      // ダブルクリック・Enter
    readonly property bool hot: hovered || hh.hovered
    readonly property bool focusShown: showFocus || activeFocus
    activeFocusOnTab: true
    Keys.onReturnPressed: root.activated()
    Keys.onEnterPressed: root.activated()
    HoverHandler { id: hh }
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton
        onPressed: root.forceActiveFocus()
        onClicked: (m) => root.clicked(m.modifiers)
        onDoubleClicked: root.activated()
    }

    implicitHeight: Theme.rowHeight
    implicitWidth: 240

    Rectangle {
        id: bgRect
        anchors.fill: parent
        radius: Theme.radiusS
        color: root.selected ? Theme.selection : (root.hot ? Theme.hover : "transparent")
    }

    MixedText {
        id: t1
        x: 12
        y: 9
        text: root.title
        formulas: root.titleIsFormula
        maxWidth: root.width - 24 - (qty.visible ? qty.implicitWidth + 8 : 0)
        medium: true
    }
    Quantity {
        id: qty
        visible: root.trailing.length > 0 && !(root.hot && root.hoverAction.length)
        anchors.right: parent.right
        anchors.rightMargin: 12
        anchors.baseline: t1.baseline
        value: root.trailing
        unit: root.trailingUnit
        role: "caption"
        muted: true
    }
    MixedText {
        id: t2
        objectName: "subtitle"
        x: 12
        maxWidth: root.width - 24 - (sub2.visible ? sub2.implicitWidth + 8 : 0)
        anchors.top: t1.bottom
        anchors.topMargin: 1
        text: root.subtitle
        role: "caption"
        muted: true
    }
    MixedText {
        id: sub2
        visible: root.subtrailing.length > 0 && !(root.hot && root.hoverAction.length)
        anchors.right: parent.right
        anchors.rightMargin: 12
        anchors.baseline: t2.baseline
        text: root.subtrailing
        role: "caption"
        color: root.subtrailingAccent ? Theme.accent : Theme.textMuted
    }

    // ホバー中だけ出る操作（例：過去の計算を複製）。行の右端にアイコンのボタン、その下に名前とキーの吹き出し
    Rectangle {
        id: act
        visible: root.hot && root.hoverAction.length > 0
        anchors.right: parent.right
        anchors.rightMargin: 10
        anchors.verticalCenter: parent.verticalCenter
        width: 28; height: 28
        radius: Theme.radiusS
        color: Theme.dark ? Theme.surfaceRaised : Theme.surface
        border.width: Theme.lineWidth
        border.color: Theme.line
        Icon { anchors.centerIn: parent; name: "copy"; color: Theme.text }
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.hoverActionClicked() }
    }
    Rectangle {
        visible: act.visible
        z: 10
        anchors.right: act.right
        anchors.top: act.bottom
        anchors.topMargin: 6
        width: tipRow.implicitWidth + 20
        height: 30
        radius: Theme.radiusS
        color: Theme.text
        Row {
            id: tipRow
            anchors.centerIn: parent
            spacing: 8
            UiText { text: root.hoverAction; role: "caption"; medium: true; color: Theme.surface; anchors.verticalCenter: parent.verticalCenter }
            UiText { text: root.hoverKeys.join("+"); role: "caption"; numeric: true; color: Theme.alpha(Theme.surface, 0.7); anchors.verticalCenter: parent.verticalCenter }
        }
    }

    FocusRing { visible: root.focusShown; targetRadius: Theme.radiusS; anchors.margins: -1 }
}
