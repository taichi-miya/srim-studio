import QtQuick
import QtQuick.Templates as T
import Theme
import components

// 左：コレクション。上から 見出し → 種類の切り替え（位置固定）→ 検索＋並べ替え → 一覧 → 新しく作る・件数。
Rectangle {
    id: pane
    objectName: "collection"
    color: Theme.bg
    signal paletteRequested()
    signal kindChosen()
    signal dragStarted(string id, string title, bool isFormula)    // 材料の行を断面図の層へドラッグする
    signal dragMoved(point scenePos)
    signal dragEnded()
    readonly property var pick: backend.layerPick
    readonly property bool picking: kind === "material" && pick.mid !== undefined
    function choose(id, mode) {
        if (picking) backend.fillLayer(pick.mid, pick.layer, id);   // 「この層に入れる材料を選ぶ」モード
        else backend.select(pane.kind, id, mode);
    }

    readonly property var kinds: ["material", "beam", "calc", "result"]
    readonly property var kindNames: [i18n.t1("shell.kind.material"), i18n.t1("shell.kind.beam"), i18n.t1("shell.kind.calc"), i18n.t1("shell.kind.result")]
    readonly property string kind: backend.currentKind
    readonly property int kindIndex: kinds.indexOf(kind)
    readonly property string kindName: kindNames[kindIndex]
    readonly property var listModel: kind === "material" ? backend.materials : kind === "beam" ? backend.beams
                                   : kind === "calc" ? backend.calcs : backend.results
    readonly property var sortChoices: ({
        "material": [["recent", i18n.t1("shell.sort.recent")], ["name", i18n.t1("shell.sort.name")]],
        "beam": [["energy", i18n.t1("shell.sort.energy")], ["recent", i18n.t1("shell.sort.recent")]],
        "calc": [["new", i18n.t1("shell.sort.newest")], ["state", i18n.t1("shell.sort.state")]],
        "result": [["new", i18n.t1("shell.sort.newest")], ["material", i18n.t1("shell.sort.material")]]
    })
    readonly property var createCommand: ({ "material": "create.material", "beam": "create.beam", "calc": "create.calc" })
    property string search: ""            // 検索欄の文字（持ち主は Backend。ここは映すだけ）
    property string sort: ""

    function syncFromBackend() { search = backend.searchOf(kind); sort = backend.sortOf(kind) }
    function focusSearch() { searchField.forceActiveFocus() }
    onKindChanged: { syncFromBackend(); sortMenu.visible = false }
    Component.onCompleted: syncFromBackend()
    Connections {
        target: backend
        function onSelectionChanged() { pane.syncFromBackend() }   // 名前で開くと検索が空になる
    }

    // 見出し：左に開閉（Ctrl+B）、右にコマンド（Ctrl+K）
    Item {
        id: head
        width: parent.width
        height: 48
        AppButton {
            objectName: "collapseButton"
            x: 6; anchors.verticalCenter: parent.verticalCenter; width: 28
            kind: "quiet"; compact: true; icon: "sidebar"
            onClicked: backend.leftCollapsed = true
        }
        UiText { x: 40; anchors.verticalCenter: parent.verticalCenter; text: "SRIM Studio"; role: "bodyStrong" }
        AppButton {
            objectName: "paletteButton"
            anchors.right: parent.right
            anchors.rightMargin: Theme.space2
            anchors.verticalCenter: parent.verticalCenter
            kind: "quiet"; compact: true; icon: "search"; keys: ["Ctrl", "K"]
            onClicked: pane.paletteRequested()
        }
    }

    Segmented {
        objectName: "kindSwitch"
        x: Theme.space3; y: 48
        width: parent.width - 2 * Theme.space3
        model: pane.kindNames
        currentIndex: pane.kindIndex
        onActivated: (i) => { backend.currentKind = pane.kinds[i]; pane.kindChosen() }
    }

    SearchField {
        id: searchField
        objectName: "search"
        x: Theme.space3; y: 92
        width: parent.width - 2 * Theme.space3 - 40
        placeholder: i18n.t1("shell.search." + pane.kind)
        text: pane.search
        onTextEdited: (t) => { pane.search = t; backend.setSearch(pane.kind, t) }
    }
    AppButton {
        objectName: "sortButton"
        x: parent.width - Theme.space3 - 32; y: 92
        width: 32
        kind: "secondary"; icon: "sort"
        onClicked: sortMenu.visible = !sortMenu.visible
    }

    // 層に入れる材料を選んでいるあいだの帯（1 層の材料だけに絞っている）
    Rectangle {
        id: pickBanner
        objectName: "pickBanner"
        visible: pane.picking
        x: Theme.space2; y: 132
        width: parent.width - 2 * Theme.space2
        height: visible ? pickCol.implicitHeight + 2 * Theme.space2 : 0
        radius: Theme.radiusS
        color: Theme.selection
        Column {
            id: pickCol
            x: Theme.space3; y: Theme.space2
            width: parent.width - 2 * Theme.space3 - 64
            spacing: 2
            MixedText { text: i18n.t("shell.pick.title", {"label": pane.pick.label || ""}); medium: true; color: Theme.accent }
            UiText { width: parent.width; wrapMode: Text.Wrap; text: i18n.t1("shell.pick.note"); role: "caption"; muted: true }
        }
        AppButton {
            objectName: "pickCancel"
            anchors.right: parent.right; anchors.rightMargin: Theme.space2
            anchors.verticalCenter: parent.verticalCenter
            compact: true; kind: "quiet"; text: i18n.t1("shell.cancel")
            onClicked: backend.cancelLayerPick()
        }
    }

    ListView {
        id: list
        objectName: "list"
        x: Theme.space2; y: 136 + (pane.picking ? pickBanner.height + Theme.space1 : 0)
        width: parent.width - 2 * Theme.space2
        height: parent.height - y - 48
        clip: true
        T.ScrollBar.vertical: AppScrollBar {}
        spacing: 2
        model: pane.listModel
        boundsBehavior: Flickable.StopAtBounds
        section.property: "group"
        section.criteria: ViewSection.FullString
        section.delegate: GroupHeader {
            required property string section
            objectName: "groupHeader"
            width: list.width
            height: section === "" ? 0 : implicitHeight
            visible: section !== ""
            text: section
        }

        function step(delta, extend) {
            var i = Math.max(0, Math.min(count - 1, currentIndex + delta));
            currentIndex = i;
            positionViewAtIndex(i, ListView.Contain);
            var it = currentItem;
            if (it) {
                if (!pane.picking) backend.select(pane.kind, it.model.id, extend ? "range" : "single");
                it.forceActiveFocus();
            }
        }

        delegate: ListRow {
            id: row
            required property int index
            required property var model
            readonly property bool past: pane.kind === "result"
                                         || (pane.kind === "calc" && ["done", "failed", "cancelled"].indexOf(model.stateCode) >= 0)
            objectName: "row." + model.id
            clip: true
            width: list.width
            title: model.title
            titleIsFormula: model.titleIsFormula
            subtitle: model.subtitle
            trailing: pane.kind === "calc" ? "" : model.trailing
            trailingUnit: pane.kind === "calc" ? "" : model.trailingUnit
            subtrailing: pane.kind === "calc" ? model.state : model.subtrailing
            subtrailingAccent: pane.kind === "calc" ? model.stateCode === "failed" : model.subtrailingAccent
            selected: model.selected
            hoverAction: past ? i18n.t1("shell.duplicate_as_new") : ""
            DragHandler {
                id: dh
                objectName: "rowDrag"
                target: null
                enabled: pane.kind === "material" && row.model.pickable === true
                onActiveChanged: active ? pane.dragStarted(row.model.id, row.model.title, row.model.titleIsFormula) : pane.dragEnded()
                onCentroidChanged: if (active) pane.dragMoved(centroid.scenePosition)
            }
            hoverKeys: ["Ctrl", "D"]
            onClicked: (m) => {
                list.currentIndex = row.index;
                pane.choose(model.id, (m & Qt.ControlModifier) ? "toggle" : (m & Qt.ShiftModifier) ? "range" : "single");
            }
            onActivated: pane.choose(model.id, "single")
            onHoverActionClicked: backend.duplicate(pane.kind, [model.id])
            Keys.onUpPressed: (e) => list.step(-1, e.modifiers & Qt.ShiftModifier)
            Keys.onDownPressed: (e) => list.step(1, e.modifiers & Qt.ShiftModifier)
        }
    }

    // 下端：新しく作る・件数
    Item {
        y: parent.height - 48
        width: parent.width
        height: 48
        Rectangle { width: parent.width; height: Theme.lineWidth; color: Theme.line }
        AppButton {
            objectName: "createButton"
            x: Theme.space2
            anchors.verticalCenter: parent.verticalCenter
            kind: "quiet"; compact: true; icon: "plus"
            text: i18n.t1("shell.new." + pane.kind)
            keys: ["Ctrl", "N"]
            visible: pane.kind !== "result"
            onClicked: backend.runCommand(pane.createCommand[pane.kind])
        }
        MixedText {
            objectName: "countText"
            anchors.right: parent.right
            anchors.rightMargin: Theme.space4
            anchors.verticalCenter: parent.verticalCenter
            readonly property int selCount: backend.selection.length
            text: selCount > 1 ? i18n.tn("shell.count_selected_of", pane.listModel.count, {"sel": selCount}) : i18n.tn("shell.count_items", pane.listModel.count, {})
            role: "caption"
            muted: true
        }
    }

    // 並べ替えの選択肢（外を押すと閉じる）
    MouseArea {
        anchors.fill: parent
        visible: sortMenu.visible
        z: 19
        onClicked: sortMenu.visible = false
    }
    Rectangle {
        id: sortMenu
        objectName: "sortMenu"
        visible: false
        z: 20
        x: parent.width - Theme.space3 - width
        y: 92 + Theme.controlHeight + Theme.space1
        width: 176
        height: col.implicitHeight + 2 * Theme.space1
        radius: Theme.radiusS
        color: Theme.dark ? Theme.surfaceRaised : Theme.surface
        border.width: Theme.lineWidth
        border.color: Theme.line
        Column {
            id: col
            x: Theme.space1; y: Theme.space1
            width: parent.width - 2 * Theme.space1
            Repeater {
                model: pane.sortChoices[pane.kind]
                Item {
                    id: opt
                    required property var modelData
                    readonly property bool current: modelData[0] === pane.sort
                    objectName: "sort." + modelData[0]
                    width: col.width
                    height: 32
                    Rectangle {
                        anchors.fill: parent
                        radius: Theme.radiusXS
                        color: oh.hovered ? Theme.hover : "transparent"
                    }
                    MixedText { x: Theme.space3; anchors.verticalCenter: parent.verticalCenter; text: opt.modelData[1]; medium: opt.current }
                    Icon { visible: opt.current; anchors.right: parent.right; anchors.rightMargin: Theme.space3; anchors.verticalCenter: parent.verticalCenter; name: "check"; color: Theme.accent }
                    HoverHandler { id: oh }
                    MouseArea {
                        anchors.fill: parent
                        onClicked: { backend.setSort(pane.kind, opt.modelData[0]); pane.sort = opt.modelData[0]; sortMenu.visible = false }
                    }
                }
            }
        }
    }
}
