import QtQuick
import Theme
import components

// 右：インスペクター。種類ごとの views/<Kind>Inspector.qml を出す（無ければ空）。設定のときは見出し「設定」だけ。
// design/reel：材料では右は「参照する欄」。上の切り替えで「ライブラリ」（材料を層に入れる）と「値の候補」（押した欄の文献の値）。
// 層・元素・候補のある欄を押すと「値の候補」に、材料だけを選んだ状態では「ライブラリ」に替わる（手でも切り替えられる）。
Item {
    id: root
    objectName: "inspector"
    property bool settings: false
    readonly property var names: ({ "material": "Material", "beam": "Beam", "calc": "Calc", "result": "Result" })
    readonly property string file: "views/" + names[backend.currentKind] + "Inspector.qml"
    readonly property bool refTabs: !settings && backend.currentKind === "material"
    property int refTab: 0                      // 0 ライブラリ ／ 1 値の候補
    readonly property var peekFields: ["density", "e_d", "lattice", "surface", "stoich", "width", "formula", "layer"]
    function syncTab() {
        if (!refTabs) return;
        refTab = backend.focusPath.length >= 3 || peekFields.indexOf(backend.focusField) >= 0 ? 1 : 0;
    }
    Connections { target: backend; function onFocusPathChanged() { root.syncTab() } }
    Component.onCompleted: syncTab()

    Segmented {
        id: tabs
        objectName: "inspector.refTabs"
        visible: root.refTabs
        x: Theme.space3; y: Theme.space3              // 角から縦横とも同じすき間（入れ子の角丸のため）
        width: parent.width - 2 * Theme.space3
        model: [i18n.t1("shell.inspector.library"), i18n.t1("shell.inspector.candidates")]
        radius: Theme.nested(Theme.radiusL, Theme.space3)   // カードの角に沿う：20−12＝8 → 半分の 10 で止める
        currentIndex: root.refTab
        onActivated: (i) => root.refTab = i
    }
    Loader {
        anchors.fill: parent
        anchors.topMargin: root.refTabs ? tabs.y + tabs.height + Theme.space2 : 0
        source: root.settings ? ""
              : root.refTabs && root.refTab === 0 ? Qt.resolvedUrl("../views/LibraryPanel.qml")
              : backend.qmlExists(root.file) ? Qt.resolvedUrl("../" + root.file) : ""
    }
    MixedText {
        visible: root.settings
        x: Theme.space4; y: Theme.space4
        text: i18n.t1("shell.settings")
        role: "title"
    }
}
