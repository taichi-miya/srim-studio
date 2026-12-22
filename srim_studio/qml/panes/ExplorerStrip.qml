import QtQuick
import QtQuick.Templates as T
import Theme
import components

// 中央の上：いまの段の部品棚（エクスプローラーのように）。見出しの行に 検索・並べ替え・表示の切り替え（並べる／詳細）・新しく作る。
// kind: material ／ beam ／ preset（3 計算の「計算の設定」）／ calc（4 シーケンスの「このタブのバッチ」）。
// 押す＝いまのバッチに入れる（材料・ビームは選ぶ、計算の設定は選んでいるバッチに当てる）。ダブルクリック・Enter＝インスペクターで編集。
// 材料は 3 つの棚を切り替える：この作業の材料／材料ライブラリ（分類つき・値は出典つき・おすすめ度）／マイ材料。
// ライブラリとマイ材料の札を押すと、その材料をこの作業に写す（写したあとは自由に直せる）。
Item {
    id: root
    objectName: "explorer"
    property string kind: "material"
    property string viewMode: "icons"
    signal viewModeChosen(string mode)
    signal dragStarted(string id, string title, bool isFormula)
    signal dragMoved(point scenePos)
    signal dragEnded()
    signal inspectRequested()

    readonly property bool isPreset: kind === "preset"
    readonly property string listKind: isPreset ? "calc" : kind
    readonly property var pick: backend.layerPick
    readonly property bool picking: kind === "material" && pick.mid !== undefined
    readonly property var listModel: kind === "material" ? backend.materials : kind === "beam" ? backend.beams : backend.calcs
    readonly property var presets: isPreset ? backend.seq.calcPresets() : []
    readonly property var titles: ({ "material": i18n.t1("shell.title.material"), "beam": i18n.t1("shell.title.beam"), "preset": i18n.t1("shell.title.preset"), "calc": i18n.t1("shell.title.calc") })
    readonly property var newLabels: ({ "material": i18n.t1("shell.new.material"), "beam": i18n.t1("shell.new.beam"), "preset": "", "calc": i18n.t1("shell.new.batch") })
    readonly property var sortChoices: ({
        "material": [["recent", i18n.t1("shell.sort.recent")], ["name", i18n.t1("shell.sort.name")]],
        "beam": [["energy", i18n.t1("shell.sort.energy")], ["recent", i18n.t1("shell.sort.recent")]],
        "calc": [["new", i18n.t1("shell.sort.newest")], ["state", i18n.t1("shell.sort.state")]]
    })
    readonly property var createCommand: ({ "material": "create.material", "beam": "create.beam", "calc": "create.calc" })
    readonly property int count: isPreset ? presets.length : listModel.count
    property string search: ""
    property string sort: ""
    readonly property var calcInfo: backend.inspector && backend.inspector.kind === "calc" ? backend.inspector : null

    function syncFromBackend() { if (!isPreset) { search = backend.searchOf(listKind); sort = backend.sortOf(listKind) } }
    function focusSearch() { searchField.forceActiveFocus() }
    function choose(id, mode) {
        if (picking) backend.fillLayer(pick.mid, pick.layer, id);
        else backend.select(root.listKind, id, mode);
    }
    function presetOn(p) {
        var c = calcInfo;
        return c !== null && c.calc === p.calc && c.n_ions === p.n_ions;
    }
    function applyPreset(p) {
        if (calcInfo === null) { backend.notifyText(i18n.t1("shell.explorer.pick_first"), "danger"); return }
        backend.seq.applyPreset(p.id, calcInfo.ids);
    }
    onKindChanged: { syncFromBackend(); sortMenu.visible = false }
    Component.onCompleted: syncFromBackend()
    Connections {
        target: backend
        function onSelectionChanged() { root.syncFromBackend() }
    }

    // 見出し
    Item {
        id: head
        width: parent.width
        height: 32
        Row {
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width - rightRow.width - 8
            clip: true
            spacing: 8
            UiText { id: ttl; text: root.titles[root.kind]; role: "bodyStrong" }
            UiText { objectName: "countText"; text: i18n.tn("shell.count_items", root.count, {}); role: "caption"; muted: true; anchors.verticalCenter: parent.verticalCenter }
        }
        Row {
            id: rightRow
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            spacing: 6
            SearchField {
                id: searchField
                objectName: "search"
                visible: !root.isPreset
                height: 28
                width: root.width < 640 ? 100 : (root.kind === "material" ? 130 : 150)
                placeholder: (root.kind === "calc" || root.isPreset) ? i18n.t1("shell.search.placeholder") : i18n.t1("shell.search." + root.kind)
                text: root.search
                onTextEdited: (t) => { root.search = t; backend.setSearch(root.listKind, t) }
            }
            AppButton {
                objectName: "sortButton"
                visible: !root.isPreset
                width: 28; height: 28
                kind: "quiet"; compact: true; icon: "sort"
                onClicked: sortMenu.visible = !sortMenu.visible
            }
            Rectangle {   // 表示の切り替え（並べる／詳細）
                visible: true
                width: 60; height: 28; radius: Theme.radiusS; color: Theme.segmentTrack
                Repeater {
                    model: ["icons", "details"]
                    Rectangle {
                        required property int index
                        required property string modelData
                        readonly property bool on: modelData === root.viewMode
                        objectName: "view." + modelData
                        x: 2 + index * 28; y: 2; width: 28; height: 24
                        radius: Theme.radiusS - 2
                        color: on ? (Theme.dark ? Theme.surfaceRaised : Theme.surface) : "transparent"
                        border.width: on ? 1 : 0
                        border.color: Theme.dark ? Theme.line : Theme.alpha(Theme.text, 0.08)
                        Glyph { anchors.centerIn: parent; name: index === 0 ? "grid" : "list"; color: parent.on ? Theme.text : Theme.textMuted }
                        TapHandler { onTapped: root.viewModeChosen(modelData) }
                    }
                }
            }
            AppButton {
                objectName: "createButton"
                visible: root.newLabels[root.kind] !== ""
                kind: "quiet"; compact: true; icon: "plus"; height: 28
                text: root.newLabels[root.kind]
                onClicked: backend.runCommand(root.createCommand[root.listKind])
            }
        }
    }

    // 層に入れる材料を選んでいるあいだの帯（1 層の材料だけに絞っている）
    Rectangle {
        id: pickBanner
        objectName: "pickBanner"
        visible: root.picking
        y: head.height + 4
        width: parent.width
        height: visible ? 36 : 0
        radius: Theme.radiusS
        color: Theme.selection
        MixedText { x: Theme.space3; anchors.verticalCenter: parent.verticalCenter; text: i18n.t("shell.explorer.picking", {"label": root.pick.label || ""}); medium: true; color: Theme.accent; maxWidth: parent.width - 100 }
        AppButton {
            objectName: "pickCancel"
            anchors.right: parent.right; anchors.rightMargin: Theme.space2
            anchors.verticalCenter: parent.verticalCenter
            compact: true; kind: "quiet"; text: i18n.t1("shell.cancel")
            onClicked: backend.cancelLayerPick()
        }
    }

    readonly property int bodyY: head.height + 8 + (picking ? pickBanner.height + 4 : 0)

    // ---- 並べる（絵つきの札 3 列）----
    GridView {
        id: grid
        objectName: "explorerGrid"
        cacheBuffer: 0      // 見えない行を非同期に作らない（作りかけのまま検索で一覧が空になると DelegateModel::cancel の警告が出る）
        visible: root.viewMode === "icons"
        y: root.bodyY
        width: parent.width
        height: Math.min(parent.height - y - 20, 2 * cellHeight)      // 2 段ぶん。残りはスクロール
        clip: true
        T.ScrollBar.vertical: AppScrollBar {}
        cellWidth: Math.floor(width / 3)
        cellHeight: 66
        boundsBehavior: Flickable.StopAtBounds
        model: root.viewMode !== "icons" ? null : (root.isPreset ? root.presets : root.listModel)
        delegate: Item {
            id: tile
            required property int index
            required property var model
            readonly property var d: root.isPreset ? modelData : model
            property var modelData: root.isPreset ? root.presets[index] : null
            readonly property bool on: root.isPreset ? root.presetOn(d) : d.selected
            objectName: (root.isPreset ? "preset." : "row.") + d.id
            activeFocusOnTab: true
            Keys.onReturnPressed: { if (!root.isPreset) { root.choose(tile.d.id, "single"); root.inspectRequested() } else root.applyPreset(tile.d) }
            width: grid.cellWidth
            height: grid.cellHeight
            Rectangle {
                anchors.fill: parent
                anchors.margins: 3
                radius: Theme.radiusS
                color: tile.on ? Theme.selection : (th.hovered ? Theme.hover : "transparent")
                border.width: tile.on ? 1.5 : 0                  // 選んでいる札：淡い青の地＋青の縁
                border.color: Theme.signalLine
                Thumb {
                    x: 8; anchors.verticalCenter: parent.verticalCenter
                    kind: root.isPreset ? "calc" : (root.kind === "calc" ? "batch" : root.kind)
                    layers: root.isPreset ? [] : (tile.d.thumb && tile.d.thumb.layers ? tile.d.thumb.layers : [])
                    lanes: root.isPreset ? Math.max(1, Math.min(8, Math.round(Math.log(tile.d.n_ions) / Math.LN10 * 1.6) - 3)) : (tile.d.thumb && tile.d.thumb.lanes ? tile.d.thumb.lanes : 4)
                    stop: tile.d.thumb && tile.d.thumb.stop !== undefined ? tile.d.thumb.stop : 0.6
                }
                MixedText {
                    x: 56; y: 11
                    text: root.isPreset ? tile.d.name : tile.d.title
                    medium: true; maxWidth: tile.width - 72
                    formulas: root.isPreset ? false : tile.d.titleIsFormula
                }
                MixedText {
                    x: 56; y: 36
                    text: root.isPreset ? root.ionsText(tile.d.n_ions, tile.d.detail) : tile.d.detail
                    role: "caption"; muted: true; maxWidth: tile.width - 72; formulas: false
                }
            }
            HoverHandler { id: th }
            MouseArea {
                anchors.fill: parent
                onClicked: (mouse) => {
                    tile.forceActiveFocus();          // 欄の入力から外す（Delete・Ctrl+Z が一覧に効くように）
                    if (root.isPreset) { root.applyPreset(tile.d); return }
                    root.choose(tile.d.id, (mouse.modifiers & Qt.ControlModifier) ? "toggle" : (mouse.modifiers & Qt.ShiftModifier) ? "range" : "single");
                }
                onDoubleClicked: { if (!root.isPreset) { root.choose(tile.d.id, "single"); root.inspectRequested() } }
            }
            DragHandler {
                target: null
                enabled: root.kind === "material" && !root.isPreset && tile.d.pickable === true
                onActiveChanged: { if (active) { tile.forceActiveFocus(); root.dragStarted(tile.d.id, tile.d.title, tile.d.titleIsFormula) } else root.dragEnded() }
                onCentroidChanged: if (active) root.dragMoved(centroid.scenePosition)
            }
        }
    }

    // ---- 詳細（行の一覧）----
    ListView {
        id: list
        objectName: "list"
        cacheBuffer: 0      // 見えない行を非同期に作らない（作りかけのまま検索で一覧が空になると DelegateModel::cancel の警告が出る）
        visible: root.viewMode === "details"
        y: root.bodyY
        width: parent.width
        height: parent.height - y
        clip: true
        T.ScrollBar.vertical: AppScrollBar {}
        spacing: 2
        boundsBehavior: Flickable.StopAtBounds
        model: root.viewMode !== "details" ? null : (root.isPreset ? root.presets : root.listModel)

        function step(delta, extend) {
            var i = Math.max(0, Math.min(count - 1, currentIndex + delta));
            currentIndex = i;
            positionViewAtIndex(i, ListView.Contain);
            var it = currentItem;
            if (it && !root.isPreset) {
                if (!root.picking) backend.select(root.listKind, it.d.id, extend ? "range" : "single");
                it.forceActiveFocus();
            }
        }

        delegate: ListRow {
            id: row
            required property int index
            required property var model
            property var modelData: root.isPreset ? root.presets[index] : null
            readonly property var d: root.isPreset ? modelData : model
            objectName: (root.isPreset ? "preset." : "row.") + d.id
            width: list.width
            title: root.isPreset ? d.name : d.title
            titleIsFormula: root.isPreset ? false : d.titleIsFormula
            subtitle: root.isPreset ? root.ionsText(d.n_ions, d.detail) : d.subtitle
            trailing: root.isPreset || root.kind === "calc" ? "" : d.trailing
            trailingUnit: root.isPreset || root.kind === "calc" ? "" : d.trailingUnit
            subtrailing: root.isPreset ? "" : (root.kind === "calc" ? d.state : d.subtrailing)
            subtrailingAccent: !root.isPreset && (root.kind === "calc" ? d.stateCode === "failed" : d.subtrailingAccent)
            selected: root.isPreset ? root.presetOn(d) : d.selected
            DragHandler {
                target: null
                enabled: root.kind === "material" && row.d.pickable === true
                onActiveChanged: active ? root.dragStarted(row.d.id, row.d.title, row.d.titleIsFormula) : root.dragEnded()
                onCentroidChanged: if (active) root.dragMoved(centroid.scenePosition)
            }
            onClicked: (m) => {
                list.currentIndex = row.index;
                if (root.isPreset) { root.applyPreset(row.d); return }
                root.choose(row.d.id, (m & Qt.ControlModifier) ? "toggle" : (m & Qt.ShiftModifier) ? "range" : "single");
            }
            onActivated: { if (root.isPreset) root.applyPreset(row.d); else { root.choose(row.d.id, "single"); root.inspectRequested() } }
            Keys.onUpPressed: (e) => list.step(-1, e.modifiers & Qt.ShiftModifier)
            Keys.onDownPressed: (e) => list.step(1, e.modifiers & Qt.ShiftModifier)
        }
    }

    UiText {
        objectName: "explorerMore"
        visible: root.viewMode === "icons" && root.count > 6
        anchors.right: parent.right
        y: grid.y + grid.height + 2
        text: i18n.t("shell.explorer.more", {"n": root.count - 6})
        role: "caption"; muted: true
    }
    UiText {
        visible: root.count === 0 && !root.picking
        y: root.bodyY + 12
        width: parent.width; wrapMode: Text.Wrap
        text: root.kind === "calc" ? i18n.t1("shell.explorer.empty_calc") : i18n.t1("shell.explorer.empty")
        role: "caption"; muted: true
    }


    // design/reel：材料ライブラリ・マイ材料は右の欄（LibraryPanel）へ移した。中央の棚は、この作業の材料だけ

    function thousands(n) { return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",") }
    function ionsText(n, detail) {
        return detail ? i18n.tn("shell.explorer.ions_detail", n, {"count": thousands(n), "detail": detail}) : i18n.tn("shell.explorer.ions", n, {"count": thousands(n)})
    }

    // 並べ替えの選択肢（外を押すと閉じる）
    MouseArea {
        x: -10000; y: -10000; width: 30000; height: 30000
        visible: sortMenu.visible
        z: 19
        onClicked: sortMenu.visible = false
    }
    Rectangle {
        id: sortMenu
        objectName: "sortMenu"
        visible: false
        z: 20
        x: parent.width - width - 200
        y: head.height + 4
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
                model: root.isPreset ? [] : root.sortChoices[root.listKind]
                Item {
                    id: opt
                    required property var modelData
                    readonly property bool current: modelData[0] === root.sort
                    objectName: "sort." + modelData[0]
                    width: col.width
                    height: 32
                    Rectangle { anchors.fill: parent; radius: Theme.radiusXS; color: oh.hovered ? Theme.hover : "transparent" }
                    MixedText { x: Theme.space3; anchors.verticalCenter: parent.verticalCenter; text: opt.modelData[1]; medium: opt.current }
                    Icon { visible: opt.current; anchors.right: parent.right; anchors.rightMargin: Theme.space3; anchors.verticalCenter: parent.verticalCenter; name: "check"; color: Theme.accent }
                    HoverHandler { id: oh }
                    MouseArea {
                        anchors.fill: parent
                        onClicked: { backend.setSort(root.listKind, opt.modelData[0]); root.sort = opt.modelData[0]; sortMenu.visible = false }
                    }
                }
            }
        }
    }
}
