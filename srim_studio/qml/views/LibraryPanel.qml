import QtQuick
import QtQuick.Templates as T
import Theme
import components

// 右の欄の「ライブラリ」（design/reel）。中央＝いま設定している材料、右＝参照するデータ。
// 材料ライブラリ・マイ材料を 1 行ずつ（名前・組成・密度・おすすめ度）並べ、「入れる」で中央の選んでいる層に写す。
// ＋ は新しい材料としてこの作業に足す（前の棚の札を押したときと同じ）。
Item {
    id: root
    objectName: "libraryPanel"
    readonly property var info: backend.inspector
    readonly property bool single: info !== null && info !== undefined && info.layers !== undefined
    readonly property var fp: backend.focusPath
    readonly property string mid: single ? info.id : ""
    readonly property int layerIdx: single ? Math.max(0, Math.min(fp.length >= 3 ? fp[2] : 0, info.layers.length - 1)) : 0
    property string source: "library"            // library ／ mine
    property string cat: ""
    property string query: ""
    property int rev: 0
    readonly property var items: rev >= 0 ? backend.libraryItems(source, source === "library" ? cat : "", query) : []
    readonly property var cats: backend.libraryCategories()
    Connections { target: backend; function onLibraryChanged() { root.rev++ } }
    function fill(e) { if (root.single) backend.library.fillLayer(root.mid, root.layerIdx, e.id) }
    property var detail: ({})                    // 中身を開いているライブラリの 1 件（backend.library.entry）
    function openDetail(e) {
        detail = backend.library.entry(e.entryId || "");
        if (backend.tour) backend.tour.report("library_detail", e.entryId || "");
    }
    function edText(a) {
        var ed = a.ed || {};
        if (ed.value === undefined || ed.value === null) return i18n.t1("library.ed_missing");
        return ed.grade ? i18n.t("library.ed_value_grade", {value: ed.value, grade: ed.grade}) : i18n.t("library.ed_value", {value: ed.value});
    }
    function dens(e) { return e.density === null || e.density === undefined ? i18n.t1("library.density_missing") : Number(e.density).toPrecision(4).replace(/\.?0+$/, "") + " g/cm³" }

    Column {
        id: head
        x: Theme.space4; y: Theme.space3
        width: parent.width - 2 * Theme.space4
        spacing: Theme.space3
        Row {   // 入れる先（中央で選んでいる材料の層）
            spacing: Theme.space2
            UiText { text: i18n.t1("library.target"); role: "caption"; muted: true; anchors.verticalCenter: parent.verticalCenter }
            MixedText {
                objectName: "library.target"
                anchors.verticalCenter: parent.verticalCenter
                text: root.single ? i18n.t("library.target_layer", {name: root.info.name, layer: root.layerIdx + 1}) : i18n.t1("library.target_none")
                medium: true
                maxWidth: head.width - 64
            }
        }
        Segmented {
            objectName: "library.source"
            width: parent.width
            small: true
            model: [i18n.t1("library.source.library"), i18n.t1("library.source.mine")]
            currentIndex: root.source === "mine" ? 1 : 0
            onActivated: (i) => { root.source = i === 1 ? "mine" : "library"; root.query = "" }
        }
        SearchField {
            objectName: "library.search"
            width: parent.width
            placeholder: i18n.t1("library.search")
            text: root.query
            onTextEdited: (t) => root.query = t
        }
        Flow {   // 分類（折り返す）
            objectName: "library.categories"
            visible: root.source === "library"
            width: parent.width
            spacing: 4
            Repeater {
                model: [{ "id": "", "label": i18n.t1("library.category_all") }].concat(root.cats)
                Rectangle {
                    required property var modelData
                    readonly property bool on: modelData.id === root.cat
                    objectName: "library.category." + (modelData.id || "all")
                    width: cl.implicitWidth + 16; height: 24; radius: 12
                    color: on ? Theme.selection : (ch.hovered ? Theme.hover : "transparent")
                    border.width: on ? 0 : 1
                    border.color: Theme.line
                    UiText { id: cl; objectName: "library.categoryLabel"; anchors.centerIn: parent; text: parent.modelData.label; role: "caption"; muted: !parent.on }
                    HoverHandler { id: ch }
                    TapHandler { onTapped: root.cat = parent.modelData.id }
                }
            }
        }
    }

    ListView {
        id: list
        objectName: "library.list"
        anchors.top: head.bottom; anchors.topMargin: Theme.space3
        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
        anchors.leftMargin: Theme.space2; anchors.rightMargin: Theme.space2
        clip: true
        T.ScrollBar.vertical: AppScrollBar {}
        boundsBehavior: Flickable.StopAtBounds
        model: root.items
        delegate: Item {
            id: row
            required property var modelData
            required property int index
            objectName: "library.row." + modelData.id
            width: list.width
            height: 58
            readonly property bool hot: rh.hovered || fillBtn.activeFocus || addBtn.activeFocus
            Rectangle {
                anchors.fill: parent; anchors.margins: 2
                radius: Theme.radiusS
                color: row.hot ? Theme.hover : "transparent"
            }
            Rectangle { visible: row.index > 0; x: 12; width: parent.width - 24; height: Theme.lineWidth; color: Theme.line }
            // 1 行目：化学式（名前）・おすすめ度・密度。2 行目：説明（相・別名）と要入力。幅いっぱいに使う
            MixedText {
                id: ttl
                objectName: "library.rowTitle"
                x: 12; y: 9
                text: row.modelData.title
                medium: true
                formulas: row.modelData.isFormula
                maxWidth: row.width - 24 - densText.implicitWidth - (grade.visible ? 28 : 0) - 12
            }
            GradeLetter {
                id: grade
                objectName: "library.grade"
                visible: row.modelData.grade !== ""
                anchors.left: ttl.right; anchors.leftMargin: 8; y: 9
                grade: row.modelData.grade
            }
            UiText {
                id: densText
                visible: !row.hot
                anchors.right: parent.right; anchors.rightMargin: 12; y: 11
                text: root.dens(row.modelData)
                role: "caption"; numeric: row.modelData.density !== null && row.modelData.density !== undefined   // 「密度 要入力」は日本語の書体
                color: row.modelData.density === null || row.modelData.density === undefined ? Theme.danger : Theme.textMuted
            }
            MixedText {
                objectName: "library.rowSubtitle"
                x: 12; y: 33
                text: (row.modelData.subtitle || "") + (row.modelData.status === "needs_input" ? i18n.t(row.modelData.subtitle ? "library.needs_after" : "library.needs", {items: row.modelData.missing.join(i18n.t1("library.sep"))}) : "")
                role: "caption"; muted: true; formulas: false
                maxWidth: row.width - 24 - (row.hot ? fillBtn.width + addBtn.width + 12 : 0) - (infoBtn.visible ? infoBtn.width + 8 : 0)
            }
            Rectangle {   // 中身（組成・密度・元素ごとの E_d と出典）を開く。ライブラリの材料だけ
                id: infoBtn
                objectName: "library.info." + row.modelData.id
                z: 2
                visible: root.source === "library"
                anchors.right: parent.right; anchors.rightMargin: 8; y: 29
                width: 24; height: 24
                radius: Theme.radiusXS
                color: ih.hovered ? Theme.hover : "transparent"
                activeFocusOnTab: visible
                Accessible.role: Accessible.Button
                Accessible.name: i18n.t1("library.open_detail")
                Keys.onReturnPressed: root.openDetail(row.modelData)
                Keys.onSpacePressed: root.openDetail(row.modelData)
                HoverHandler { id: ih }
                Icon { anchors.centerIn: parent; name: "info"; color: Theme.textMuted }
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.openDetail(row.modelData) }
                FocusRing { visible: infoBtn.activeFocus; targetRadius: infoBtn.radius }
            }
            HoverHandler { id: rh }
            MouseArea { anchors.fill: parent; onDoubleClicked: root.fill(row.modelData) }
            // ポインタを置いた行（またはキーで来た行）だけ、右に「＋」「入れる」を出す
            AppButton {   // 新しい材料としてこの作業に足す
                id: addBtn
                objectName: "library.add." + row.modelData.id
                opacity: row.hot ? 1 : 0
                anchors.right: fillBtn.left; anchors.rightMargin: 4
                anchors.verticalCenter: parent.verticalCenter
                width: 30
                kind: "quiet"; compact: true; icon: "plus"
                onClicked: backend.useLibraryItem(row.modelData.id)
            }
            AppButton {   // 中央の選んでいる層に入れる
                id: fillBtn
                objectName: "library.fill." + row.modelData.id
                opacity: row.hot ? 1 : 0
                anchors.right: parent.right; anchors.rightMargin: 8 + (infoBtn.visible ? infoBtn.width + 4 : 0)
                anchors.verticalCenter: parent.verticalCenter
                enabled: root.single
                kind: "secondary"; compact: true; text: i18n.t1("library.use")
                onClicked: root.fill(row.modelData)
            }
        }
    }
    UiText {
        visible: root.items.length === 0
        x: Theme.space4; y: list.y + 12
        width: parent.width - 2 * Theme.space4; wrapMode: Text.Wrap
        text: root.source === "mine" ? i18n.t1("library.empty_mine") : i18n.t1("library.empty")
        role: "caption"; muted: true
    }

    // 中身の札：密度（値・出典・おすすめ度）と元素ごとの E_d（段・出典・借りた値の注記）。練習の材料は変えない
    Rectangle {
        id: detailCard
        objectName: "library.detail"
        readonly property bool open: root.detail.id !== undefined
        visible: open
        z: 5
        x: Theme.space2; y: list.y
        width: parent.width - 2 * Theme.space2
        height: Math.min(parent.height - y - Theme.space2, detailCol.implicitHeight + 2 * Theme.space3)
        radius: Theme.radiusM
        color: Theme.surfaceRaised
        border.width: Theme.lineWidth
        border.color: Theme.line
        MouseArea { anchors.fill: parent; onWheel: (w) => w.accepted = true }
        Flickable {
            x: Theme.space3; y: Theme.space3
            width: parent.width - 2 * Theme.space3
            height: parent.height - 2 * Theme.space3
            contentHeight: detailCol.implicitHeight
            clip: true
            T.ScrollBar.vertical: AppScrollBar {}
            boundsBehavior: Flickable.StopAtBounds
            Column {
                id: detailCol
                width: parent.width
                spacing: 6
                Item {
                    width: parent.width; height: 28
                    MixedText { objectName: "library.detail.name"; anchors.verticalCenter: parent.verticalCenter; text: root.detail.name || ""; medium: true; formulas: false; maxWidth: parent.width - 40 }
                    AppButton {
                        objectName: "library.detail.close"
                        anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                        width: 28; kind: "quiet"; compact: true; icon: "close"
                        onClicked: root.detail = ({})
                    }
                }
                UiText {
                    width: parent.width; wrapMode: Text.Wrap
                    text: detailCard.open && root.detail.density && root.detail.density.value !== undefined && root.detail.density.value !== null
                          ? i18n.t(root.detail.density.grade ? "library.detail.density_grade" : "library.detail.density",
                                   {value: root.detail.density.value, grade: root.detail.density.grade || "", source: root.detail.density.source || ""})
                          : i18n.t1("library.density_missing")
                    role: "caption"
                }
                Repeater {
                    model: detailCard.open ? root.detail.atoms : []
                    Column {
                        required property var modelData
                        width: detailCol.width
                        spacing: 0
                        Rectangle { width: parent.width; height: Theme.lineWidth; color: Theme.line }
                        Item { width: 1; height: 4 }
                        UiText {
                            text: i18n.t("library.detail.atom", {symbol: modelData.symbol, pct: Number(modelData.at_pct).toPrecision(3), ed: root.edText(modelData)})
                            role: "caption"; medium: true
                        }
                        UiText {
                            objectName: "library.detail.reason"
                            width: parent.width; wrapMode: Text.Wrap
                            text: (modelData.ed && modelData.ed.reason) ? modelData.ed.reason : ""
                            role: "caption"; muted: true
                        }
                    }
                }
            }
        }
    }
    Connections { target: backend; function onFocusPathChanged() { if (detailCard.open && root.mid === "") root.detail = ({}) } }
}
