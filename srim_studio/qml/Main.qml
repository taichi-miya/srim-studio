import QtQuick
import QtQuick.Window
import Theme
import components
import "panes"
import "tutorial"

// 主画面（情報設計 v2）：上＝タブの帯（モードの切り替え・開いている文書・設定）／左＝実行の履歴（閉じると細い帯）／
// 中央＝準備（段の案内＋模式図＋部品棚、その下に段ごとの編集）または分析（結果）／右＝インスペクター（段ごとに開閉を覚える）／下＝ステータスバー。
Window {
    id: win
    title: "SRIM Studio"
    visible: true
    width: 1440
    height: 900
    minimumWidth: 1280
    minimumHeight: 800
    color: Theme.bg

    signal renameRequested()          // F2。名前を変える欄は種類ごとの画面が受ける

    property bool settingsOpen: false     // 設定のタブがいま前にある
    property bool settingsTab: false      // 設定のタブが開いている（前になくても）
    property bool noticeShown: false
    readonly property bool analysis: backend.mode === "analysis"
    readonly property var setupViews: ["Material", "Beam", "Calc", "Sequence"]
    readonly property string viewFile: analysis ? "views/ResultView.qml" : "views/" + setupViews[backend.step] + "View.qml"
    readonly property int topH: 40
    readonly property int mainH: height - Theme.statusBarHeight - topH
    readonly property bool inspectorOn: backend.inspectorShown && !settingsOpen
    // 1440 px 未満では右の欄を中央に重ねて出す（中央は狭くならず、押した欄が動かない。本人決定 2026-12-12）。1440 以上は横に並べる
    readonly property bool overlay: width < Theme.overlayBelow
    readonly property bool sideInsp: inspectorOn && !overlay
    // 左右のペインの幅：つまみで変え、設定に残す（0 は既定）。ドラッグ中は live に入れ、離したときだけ保存する。
    // 窓の幅に合わせた絞り込みはここで行い、保存した値は書き換えない（窓を広げれば元の幅に戻る）
    property int liveLeft: -1
    property int liveRight: -1
    function clampW(w, lo, hi) { return Math.max(lo, Math.min(hi, w)) }
    readonly property int leftMax: Math.max(Theme.collectionMin, Math.min(Theme.collectionMax, width - Theme.centerMin - (sideInsp ? Theme.inspectorMin : 0)))
    readonly property int leftW: clampW(liveLeft >= 0 ? liveLeft : (backend.leftPaneWidth > 0 ? backend.leftPaneWidth : Theme.collectionWidth), Theme.collectionMin, leftMax)
    readonly property int paneW: backend.leftCollapsed ? Theme.railWidth : leftW
    readonly property int rightMax: Math.max(Theme.inspectorMin, Math.min(Theme.inspectorMax, overlay ? width - paneW - Theme.overlayKeep
                                                                                                   : width - paneW - 2 - Theme.centerMin))
    readonly property int inspW: clampW(liveRight >= 0 ? liveRight : (backend.rightPaneWidth > 0 ? backend.rightPaneWidth : Theme.inspectorWidth), Theme.inspectorMin, rightMax)
    // 重ねるとき：上は段の案内の下（右上の開閉のボタンを覆わない）、下は主ボタンの帯の上（主ボタンを覆わない）
    readonly property int barH: !settingsOpen && centerLoader.item && centerLoader.item.barHeight !== undefined ? centerLoader.item.barHeight : 0
    readonly property int overlayClear: !settingsOpen && centerLoader.item && centerLoader.item.overlayClear !== undefined ? centerLoader.item.overlayClear : 0
    readonly property int overlayTop: topH + Math.max(Theme.overlayTopGap, overlayClear)    // 分析は見出しの「書き出す」の下から
    readonly property int overlayBottom: height - Theme.statusBarHeight - Theme.gutter - (barH > 0 ? barH + Theme.space2 : 0)
    readonly property bool typing: activeFocusItem !== null && activeFocusItem.cursorPosition !== undefined
    readonly property bool paletteOpen: palette.visible

    Binding { target: Theme; property: "followSystem"; value: backend.themeMode === "system" }
    Binding { target: Theme; property: "manualDark"; value: backend.themeMode === "dark" }
    Binding { target: Theme; property: "reduceMotion"; value: backend.reduceMotion }
    // 繰り返す動き（計算中の印など）の時計は、窓が見えている間だけ回す（最小化・隠したら止める）
    Binding { target: Motion; property: "live"; value: win.visible && win.visibility !== Window.Minimized && win.visibility !== Window.Hidden }
    Binding { target: Theme; property: "paletteId"; value: backend.palette }
    Binding { target: backend; property: "narrow"; value: win.overlay }

    function openSettings() { settingsTab = true; settingsOpen = true }
    function closeSettings() { settingsTab = false; settingsOpen = false }

    Component.onCompleted: {
        if (!backend.srimOk) openSettings()           // 初回は SRIM の場所から
        if (backend.notice.text === "") backend.tour.showStoreNotice()   // チュートリアルの記録を読んだときの知らせ（あれば）
        noticeShown = backend.notice.text !== ""
        if (noticeShown) noticeTimer.restart()
    }
    Connections {
        target: backend
        function onCurrentKindChanged() { win.settingsOpen = false }
        function onShellChanged() { win.settingsOpen = false }
        function onNoticeChanged() { win.noticeShown = backend.notice.text !== ""; if (notice.practice) noticeTimer.stop(); else noticeTimer.restart() }
        function onSettingsRequested() { win.openSettings() }
    }

    // ---- 上：タブの帯 ----
    readonly property var docTabs: {
        var t = [];
        if (analysis) {
            var at = backend.analysisTabs, sel = backend.selection;
            for (var i = 0; i < at.length; i++) t.push({ "id": at[i].id, "title": at[i].title, "icon": "chart" });
            if (sel.length > 1) t.push({ "id": "compare", "title": i18n.t("shell.tab.compare", {"n": sel.length}), "icon": "chart" });
        } else {
            var st = backend.seq.tabs;
            for (var j = 0; j < st.length; j++) t.push({ "id": st[j].id, "title": st[j].title, "icon": "queue", "running": st[j].running });
        }
        if (settingsTab) t.push({ "id": "settings", "title": i18n.t1("shell.settings"), "icon": "gear" });
        return t;
    }
    readonly property string currentTab: settingsOpen ? "settings"
                                       : analysis ? (backend.selection.length > 1 ? "compare" : (backend.selection.length === 1 ? backend.selection[0] : ""))
                                       : backend.seq.currentId
    TopTabs {
        id: tabs
        width: win.width
        splitX: win.leftW
        mode: win.analysis ? 1 : 0
        tabs: win.docTabs
        currentId: win.currentTab
        canAdd: !win.analysis
        onModeChosen: (i) => { win.settingsOpen = false; backend.mode = i === 1 ? "analysis" : "setup" }
        onTabClicked: (id) => {
            if (id === "settings") { win.settingsOpen = true; return }
            win.settingsOpen = false;
            if (win.analysis) { if (id !== "compare") backend.select("result", id, "single") }
            else backend.seq.openTab(id);
        }
        onTabClosed: (id) => {
            if (id === "settings") { win.closeSettings(); return }
            if (win.analysis) {
                if (id === "compare") { var s = backend.selection; backend.select("result", s[s.length - 1], "single") }
                else backend.closeAnalysisTab(id);
            } else backend.seq.closeTab(id);
        }
        onAddClicked: { win.settingsOpen = false; backend.newSequence() }
        onPaletteRequested: win.openPalette()
        onSettingsRequested: win.openSettings()
        // チュートリアル：練習中の帯と、右端（⚙ の左）の札（docs/design/tutorial.md §3.5・§7.2）
        profile: Component {
            Row {
                spacing: Theme.space2
                Rectangle {
                    objectName: "tour.practiceBand"
                    visible: backend.practice
                    anchors.verticalCenter: parent.verticalCenter
                    width: bandRow.implicitWidth + 2 * Theme.space2; height: 28
                    radius: height / 2
                    color: Theme.selection
                    Row {
                        id: bandRow
                        anchors.centerIn: parent
                        spacing: Theme.space2
                        UiText { anchors.verticalCenter: parent.verticalCenter; text: i18n.t1("tour.practice_band"); role: "caption"; medium: true }
                        UiText {
                            objectName: "tour.leavePractice"
                            anchors.verticalCenter: parent.verticalCenter
                            text: i18n.t1("tour.leave_practice"); role: "caption"; medium: true; font.underline: true
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: backend.tour.suspend() }
                        }
                    }
                }
                ProfileButton {
                    anchors.verticalCenter: parent.verticalCenter
                    onClicked: win.profileOpen = !win.profileOpen
                }
            }
        }
    }

    // ---- 左：実行の履歴（閉じると細い帯）----
    HistoryPane {
        id: history
        visible: !backend.leftCollapsed
        y: win.topH
        width: win.leftW; height: win.mainH
        analysis: win.analysis
        onResultChosen: (id, mods) => { win.settingsOpen = false; backend.openResult(id, mods) }
    }
    Rectangle {
        objectName: "rail"
        visible: backend.leftCollapsed
        y: win.topH
        width: Theme.railWidth; height: win.mainH
        color: Theme.bg
        AppButton {
            objectName: "railOpen"
            x: 14; y: 10; width: 28; kind: "quiet"; compact: true; icon: "sidebar"
            onClicked: backend.leftCollapsed = false
        }
        Item {
            x: 14; y: 50; width: 28; height: 28
            Glyph { anchors.centerIn: parent; name: "history" }
            TapHandler { onTapped: backend.leftCollapsed = false }
        }
        AppButton {
            objectName: "railNew"
            x: 14; y: 90; width: 28; kind: "quiet"; compact: true; icon: "plus"
            onClicked: backend.newSequence()
        }
    }
    // design/reel：ペインの間の線は引かない（カードと地のすきまで分ける）

    // ---- 中央 ----
    Rectangle {
        id: center
        objectName: "center"
        x: win.paneW + 1; y: win.topH
        width: win.width - win.paneW - 1 - (win.sideInsp ? win.inspW + 1 : 0)
        height: win.mainH
        color: Theme.bg
        clip: true
        // design/reel：段の案内は地の上。模式図と部品棚の帯、その下の編集は、それぞれ白いカードとして浮かせる
        SetupFrame {
            id: frame
            visible: !win.analysis && !win.settingsOpen
            width: parent.width
            height: visible ? frameH : 0
            onDragStarted: (id, title, isFormula) => { dragProxy.materialId = id; dragProxy.title = title; dragProxy.isFormula = isFormula; dragProxy.dragging = true }
            onDragMoved: (p) => { dragProxy.x = p.x - dragProxy.width / 2; dragProxy.y = p.y - dragProxy.height / 2 }
            onDragEnded: { if (dragProxy.dragging) dragProxy.Drag.drop(); dragProxy.dragging = false }
            onInspectRequested: backend.setInspectorShown(true)
        }
        Shadow { anchors.fill: centerCard; radius: Theme.radiusL; depth: 10; offsetY: 3; strength: Theme.dark ? 0.6 : 0.07 }
        Rectangle {
            id: centerCard
            objectName: "centerCard"
            anchors.top: frame.visible ? frame.bottom : parent.top
            anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
            anchors.leftMargin: Theme.gutter; anchors.rightMargin: Theme.gutter; anchors.bottomMargin: Theme.gutter
            radius: Theme.radiusL
            color: Theme.surface
            clip: true
            Loader {
                id: centerLoader
                anchors.fill: parent
                source: win.settingsOpen ? Qt.resolvedUrl("views/SettingsView.qml")
                      : backend.qmlExists(win.viewFile) ? Qt.resolvedUrl(win.viewFile) : ""
            }
        }
        Connections {
            target: centerLoader.item
            ignoreUnknownSignals: true
            function onCloseRequested() { win.closeSettings() }
        }
        // インスペクターを開く・閉じる（どの段でも。段ごとに覚える）
        AppButton {
            objectName: "inspectorToggle"
            visible: !win.settingsOpen
            anchors.right: parent.right; anchors.rightMargin: Theme.gutter + 4
            y: 8; width: 28
            kind: "quiet"; compact: true; icon: "sidebar"
            onClicked: backend.toggleInspector()
        }
    }
    // 右の欄。重ねるときは影を濃くして、中央の上に浮いていることを見せる
    Shadow { visible: win.inspectorOn; x: insp.x; y: insp.y; width: insp.width; height: insp.height; radius: Theme.radiusL
             depth: win.overlay ? 18 : 10; offsetY: win.overlay ? 6 : 3; strength: Theme.dark ? 0.6 : (win.overlay ? 0.16 : 0.07) }
    Rectangle {
        objectName: "inspectorCard"
        visible: win.inspectorOn
        x: insp.x; y: insp.y; width: insp.width; height: insp.height
        radius: Theme.radiusL; color: Theme.surface
        border.width: win.overlay ? Theme.lineWidth : 0
        border.color: Theme.line
        MouseArea {        // 欄の空いたところを押しても、下の中央の部品には届かせない
            objectName: "inspectorBlocker"
            anchors.fill: parent
            acceptedButtons: Qt.AllButtons
            onWheel: (w) => w.accepted = true
        }
    }
    Inspector {
        id: insp
        visible: win.inspectorOn
        x: win.width - win.inspW
        y: win.overlay ? win.overlayTop : win.topH
        width: win.inspW - Theme.gutter
        height: win.overlay ? win.overlayBottom - win.overlayTop : win.mainH - Theme.gutter
        clip: true
        settings: false
    }

    // ---- ペインの幅を変えるつまみ（左＝履歴の右の縁、右＝右の欄の左の縁）----
    PaneSplitter {
        objectName: "leftSplitter"
        label: i18n.t1("shell.splitter.left")
        visible: !backend.leftCollapsed
        z: 40
        x: win.paneW - width / 2; y: win.topH; height: win.mainH
        value: win.leftW; minValue: Theme.collectionMin; maxValue: win.leftMax; sign: 1
        onMoved: (w) => win.liveLeft = w
        onCommitted: (w) => { win.liveLeft = -1; backend.setPaneWidth("left", w) }
        onReset: { win.liveLeft = -1; backend.resetPaneWidth("left") }
    }
    PaneSplitter {
        objectName: "rightSplitter"
        label: i18n.t1("shell.splitter.right")
        visible: win.inspectorOn
        z: 40
        x: insp.x - (win.overlay ? 0 : Theme.gutter / 2 + 1) - width / 2
        y: insp.y; height: insp.height
        value: win.inspW; minValue: Theme.inspectorMin; maxValue: win.rightMax; sign: -1
        onMoved: (w) => win.liveRight = w
        onCommitted: (w) => { win.liveRight = -1; backend.setPaneWidth("right", w) }
        onReset: { win.liveRight = -1; backend.resetPaneWidth("right") }
    }

    AppStatusBar {
        objectName: "statusBar"
        y: win.height - Theme.statusBarHeight
        width: win.width
        onSettingsRequested: win.openSettings()
    }

    // ---- 材料の札をドラッグしているあいだの札（断面図の層の帯が受け取る）----
    Rectangle {
        id: dragProxy
        objectName: "dragProxy"
        property string materialId: ""
        property string title: ""
        property bool isFormula: true
        property bool dragging: false
        visible: dragging
        z: 200
        width: dragLabel.implicitWidth + 2 * Theme.space3
        height: 32
        radius: Theme.radiusS
        color: Theme.dark ? Theme.surfaceRaised : Theme.surface
        border.width: 2
        border.color: Theme.accent
        Drag.active: dragging
        Drag.keys: ["material"]
        Drag.hotSpot.x: width / 2
        Drag.hotSpot.y: height / 2
        MixedText { id: dragLabel; anchors.centerIn: parent; text: dragProxy.title; formulas: dragProxy.isFormula; medium: true }
    }

    // ---- 操作した場所に出す一言 ----
    Timer { id: noticeTimer; objectName: "noticeTimer"; interval: 8000; onTriggered: win.noticeShown = false }
    Rectangle {
        id: notice
        objectName: "notice"
        // 「元に戻す」つきの一言は、チュートリアルの目印（切り抜き）に重なる間は出さない（押すと練習の操作を消してしまうため）。
        // 失敗などの知らせ（元に戻すなし）はいつも出す
        // 「練習を最初からにする」つきの一言は、組ごとに 1 回しか出ないので時間では消さず、重ね表示（z 90）の上に出して押せるようにする。
        // 吹き出しと目印に重なる間だけ隠す
        readonly property bool practice: backend.notice.action === "practice_reset"
        visible: win.noticeShown && backend.notice.text !== ""
                 && !((backend.notice.action === "undo" || practice) && tourOverlay.covers(x, y, width, height))
                 && !(practice && tourOverlay.coversCard(x, y, width, height))
        z: practice ? 90.5 : 50
        x: center.x + Math.round((center.width - width) / 2)
        // 準備の段の下端の帯（主ボタン）があれば、その上に出す（ボタンを覆わない）
        y: win.height - Theme.statusBarHeight - (practice ? 0 : win.barH) - height - Theme.space4
        width: Math.min(center.width - 2 * Theme.space4, noteRow.implicitWidth + 2 * Theme.space4)
        height: practice ? Math.max(40, noteRow.implicitHeight + 2 * Theme.space2) : 40
        radius: Theme.radiusS
        color: Theme.dark ? Theme.surfaceRaised : Theme.surface
        border.width: Theme.lineWidth
        border.color: Theme.line
        InlineNotice {
            id: noteRow
            anchors.centerIn: parent
            text: backend.notice.text
            tone: backend.notice.tone
            actionLabel: backend.notice.actionLabel
            wrapWidth: notice.practice ? Math.min(center.width - 4 * Theme.space4, 720) : 0
        }
        MouseArea {
            anchors.fill: parent
            onClicked: (m) => {
                var a = backend.notice.action;
                var p = mapToItem(noteRow, m.x, m.y);
                if (a === "practice_reset" && !noteRow.onAction(p.x, p.y)) a = "";   // 練習を作り直すのは、ボタンを押した時だけ
                win.noticeShown = false;
                if (a !== "") backend.runNoticeAction();   // 失敗の知らせが出たら onNoticeChanged が出し直す
            }
        }
    }

    // ---- Ctrl+K ----
    property var _returnFocus: null
    property string armedId: ""
    property var rawGroups: []

    function decorate(groups) {
        return groups.map(function (g) {
            return { "title": g.title, "items": g.items.map(function (it) {
                if (it.id !== win.armedId) return it;
                return { "id": it.id, "text": it.id.indexOf("cancel") >= 0 ? i18n.t1("commands.confirm_cancel") : i18n.t1("commands.confirm_run"),
                         "keys": [], "hint": "", "danger": it.danger, "confirm": it.confirm, "current": true };
            }) };
        });
    }
    function refreshPalette() { rawGroups = backend.commands(palette.query); palette.groups = decorate(rawGroups) }
    function openPalette() {
        if (palette.visible) return;
        _returnFocus = activeFocusItem;
        armedId = "";
        palette.query = "";
        refreshPalette();
        palette.visible = true;
        palette.forceActiveFocus();
    }
    function closePalette() {
        if (!palette.visible) return;
        palette.visible = false;
        armedId = "";
        try { if (_returnFocus && _returnFocus.visible) _returnFocus.forceActiveFocus() } catch (e) {}   // 閉じた行などは戻さない
        _returnFocus = null;
    }
    function togglePalette() { if (palette.visible) closePalette(); else openPalette() }
    function runFromPalette(id) {
        var item = null;
        for (var g = 0; g < rawGroups.length; g++)
            for (var i = 0; i < rawGroups[g].items.length; i++)
                if (rawGroups[g].items[i].id === id) item = rawGroups[g].items[i];
        if (item && item.confirm === true && armedId !== id) {
            armedId = id;
            palette.groups = decorate(rawGroups);
            return;
        }
        closePalette();
        backend.runCommand(id);
    }

    CommandPalette {
        id: palette
        objectName: "palette"
        visible: false
        z: 100
        anchors.fill: parent
        onQueryChanged: { win.armedId = ""; win.refreshPalette() }
        onTriggered: (id) => win.runFromPalette(id)
        onClosed: win.closePalette()
    }

    // ---- 見積もりの窓（R41）：見積もりが始まると真ん中に出す。チュートリアルの重ね表示（z 90）より下 ----
    EstimateDialog {
        id: estimateDlg
        anchors.fill: parent
        onLeadRequested: (t) => { if (centerLoader.item && centerLoader.item.leadToTarget) centerLoader.item.leadToTarget(t) }
        onSettingsRequested: win.openSettings()
    }

    // ---- チュートリアル（docs/design/tutorial.md）：重ね表示・初回のダイアログ・札のカード・修了証 ----
    property bool profileOpen: false
    TourOverlay {
        id: tourOverlay
        anchors.fill: parent
        appRoot: win.contentItem
    }
    MouseArea {      // 札のカードの外を押したら閉じる
        visible: win.profileOpen
        anchors.fill: parent
        z: 91
        onPressed: (m) => { win.profileOpen = false; m.accepted = true }
    }
    Shadow { visible: win.profileOpen; x: profileCard.x; y: profileCard.y; width: profileCard.width; height: profileCard.height
             radius: Theme.radiusL; depth: 14; offsetY: 4; strength: Theme.dark ? 0.6 : 0.12; z: 92 }
    FocusScope {
        id: profileCard
        objectName: "tour.profileCard"
        visible: win.profileOpen
        z: 92
        x: win.width - width - 12
        y: win.topH + 6
        width: 420
        height: profilePanel.implicitHeight + 2 * Theme.space4
        Keys.onEscapePressed: win.profileOpen = false
        Accessible.role: Accessible.Dialog
        Accessible.name: i18n.t1("tour.profile_name")
        onVisibleChanged: if (visible) forceActiveFocus()
        Rectangle { anchors.fill: parent; radius: Theme.radiusL; color: Theme.dark ? Theme.surfaceRaised : Theme.surface; border.width: Theme.lineWidth; border.color: Theme.line }
        MouseArea { anchors.fill: parent }
        TutorialPanel {
            id: profilePanel
            x: Theme.space4; y: Theme.space4
            width: parent.width - 2 * Theme.space4
            onDone: win.profileOpen = false
        }
    }
    FirstLaunchDialog {
        id: firstLaunchDlg
        anchors.fill: parent
        held: win.settingsOpen && !backend.srimOk      // SRIM の取り込みの案内（設定）を先に。閉じるか取り込んだら聞く（§4）
    }
    Loader {         // 修了証（書き出すときだけ作る。画面には出さない）
        id: certLoader
        active: false
        x: win.width + 50          // 窓の外に置く（見せずに描く）
        property string path: ""
        sourceComponent: Certificate { }
        onLoaded: certGrab.restart()       // バッジの絵（Canvas）が描けてから写す
    }
    Timer {
        id: certGrab
        interval: 400
        onTriggered: {
            if (!certLoader.item) return;
            certLoader.item.grabToImage(function (r) {
                var ok = r.saveToFile(certLoader.path);
                backend.tour.certificateSaved(ok ? certLoader.path : "");
                certLoader.active = false;
            }, Qt.size(1600, 1132));
        }
    }
    Connections {
        target: backend.tour
        function onCertificateRequested(path) { certLoader.path = path; certLoader.active = false; certLoader.active = true }
    }
    Shortcut { sequence: "F6"; enabled: !win.paletteOpen; onActivated: tourOverlay.toggleFocus() }

    // ---- キー（ia_v2.md §8）。入力欄で文字を打っているときは、文字の編集を優先する ----
    function cmd(id) { backend.runCommand(id) }
    function createNew() {
        if (history.activeFocus || win.analysis) { backend.newSequence(); return }
        var ids = ["create.material", "create.beam", "", "create.calc"];
        var c = ids[backend.step];
        if (c !== "") cmd(c); else backend.newSequence();
    }
    function focusSearch() {
        if (win.analysis) { if (backend.leftCollapsed) backend.leftCollapsed = false; history.focusSearch() }
        else frame.focusSearch();
    }
    function cycleTab(d) { if (win.analysis) backend.cycleAnalysisTab(d); else backend.seq.cycleTab(d) }
    function closeTab() {
        if (win.settingsOpen) { win.closeSettings(); return }
        if (win.analysis) { if (backend.selection.length === 1) backend.closeAnalysisTab(backend.selection[0]) }
        else backend.seq.closeTab(backend.seq.currentId);
    }
    function nextStep() {
        if (win.analysis) return;
        if (backend.step === 0) backend.goToBeams();
        else if (backend.step === 1) cmd("create.calc");
        else if (backend.step === 2 && backend.selection.length > 0) backend.seq.runBatches(backend.selection)   // 計算の段の主ボタン「実行」
    }
    function shiftThreads(d) {
        var inf = backend.inspector;
        if (win.analysis || backend.step !== 2 || !inf || inf.kind !== "calc" || typeof inf.threads !== "number") return;
        backend.seq.setThreads(inf.ids, Math.max(1, Math.min(Math.max(backend.logicalCores, backend.physicalCores), inf.threads + d)));
    }
    function moveBatch(d) {
        if (win.analysis || backend.step !== 3 || backend.selection.length !== 1) return;
        backend.seq.moveBatch(backend.selection[0], d);
    }

    Shortcut { sequence: "Ctrl+K"; onActivated: win.togglePalette() }
    Shortcut { sequence: "Ctrl+1"; enabled: !win.paletteOpen; onActivated: { win.settingsOpen = false; backend.mode = "setup" } }
    Shortcut { sequence: "Ctrl+2"; enabled: !win.paletteOpen; onActivated: { win.settingsOpen = false; backend.mode = "analysis" } }
    Shortcut { sequence: "Alt+1"; enabled: !win.paletteOpen; onActivated: { win.settingsOpen = false; backend.step = 0 } }
    Shortcut { sequence: "Alt+2"; enabled: !win.paletteOpen; onActivated: { win.settingsOpen = false; backend.goToBeams() } }
    Shortcut { sequence: "Alt+3"; enabled: !win.paletteOpen; onActivated: { win.settingsOpen = false; backend.step = 2 } }
    Shortcut { sequence: "Alt+4"; enabled: !win.paletteOpen; onActivated: { win.settingsOpen = false; backend.step = 3 } }
    Shortcut { sequence: "Ctrl+Tab"; enabled: !win.paletteOpen; onActivated: win.cycleTab(1) }
    Shortcut { sequence: "Ctrl+Shift+Tab"; enabled: !win.paletteOpen; onActivated: win.cycleTab(-1) }
    Shortcut { sequence: "Ctrl+W"; enabled: !win.paletteOpen; onActivated: win.closeTab() }
    Shortcut { sequence: "Ctrl+,"; enabled: !win.paletteOpen; onActivated: win.openSettings() }
    Shortcut { sequence: "Ctrl+I"; enabled: !win.paletteOpen; onActivated: backend.toggleInspector() }
    Shortcut { sequence: "Ctrl+Return"; enabled: !win.paletteOpen; onActivated: win.nextStep() }
    Shortcut { sequence: "Ctrl+Enter"; enabled: !win.paletteOpen; onActivated: win.nextStep() }
    Shortcut { sequence: "["; enabled: !win.paletteOpen && !win.typing; onActivated: win.shiftThreads(-1) }
    Shortcut { sequence: "]"; enabled: !win.paletteOpen && !win.typing; onActivated: win.shiftThreads(1) }
    Shortcut { sequence: "Shift+["; enabled: !win.paletteOpen && !win.typing; onActivated: win.shiftThreads(-4) }
    Shortcut { sequence: "Shift+]"; enabled: !win.paletteOpen && !win.typing; onActivated: win.shiftThreads(4) }
    Shortcut { sequence: "Alt+Up"; enabled: !win.paletteOpen && !win.typing; onActivated: win.moveBatch(-1) }
    Shortcut { sequence: "Alt+Down"; enabled: !win.paletteOpen && !win.typing; onActivated: win.moveBatch(1) }
    Shortcut { sequence: "Ctrl+G"; enabled: !win.paletteOpen && !win.typing && !win.analysis; onActivated: win.cmd("seq.group") }
    Shortcut { sequence: "Ctrl+F"; enabled: !win.paletteOpen; onActivated: win.focusSearch() }
    Shortcut { sequence: "Ctrl+N"; enabled: !win.paletteOpen; onActivated: win.createNew() }
    Shortcut { sequence: "Ctrl+D"; enabled: !win.paletteOpen; onActivated: win.cmd("sel.duplicate") }
    Shortcut { sequence: "Ctrl+B"; enabled: !win.paletteOpen; onActivated: win.cmd("view.togglePane") }
    Shortcut { sequence: "Ctrl+E"; enabled: !win.paletteOpen; onActivated: win.analysis ? null : (backend.step === 3 ? backend.seq.estimateAll() : win.cmd("run.estimate")) }
    Shortcut { sequence: "Ctrl+R"; enabled: !win.paletteOpen && !win.analysis; onActivated: backend.seq.runAll() }
    Shortcut { sequence: "Delete"; enabled: !win.paletteOpen && !win.typing && !win.settingsOpen; onActivated: win.cmd("sel.delete") }
    Shortcut { sequence: "Ctrl+Z"; enabled: !win.paletteOpen && !win.typing; onActivated: backend.undo() }
    Shortcut { sequence: "Ctrl+Y"; enabled: !win.paletteOpen && !win.typing; onActivated: backend.redo() }
    Shortcut { sequence: "Ctrl+A"; enabled: !win.paletteOpen && !win.typing; onActivated: backend.select(backend.currentKind, "", "all") }
    Shortcut { sequence: "Escape"; enabled: !win.paletteOpen && !firstLaunchDlg.visible && !win.profileOpen && !win.typing && win.settingsOpen; onActivated: win.settingsOpen = false }
    Shortcut { sequence: "Escape"; enabled: !win.paletteOpen && !firstLaunchDlg.visible && !win.profileOpen && !win.settingsOpen && backend.layerPick.mid !== undefined; onActivated: backend.cancelLayerPick() }
    // 重ねた右の欄は Esc で閉じる（文字を打っていないとき）
    Shortcut { sequence: "Escape"; enabled: !win.paletteOpen && !firstLaunchDlg.visible && !win.profileOpen && !win.typing && !win.settingsOpen && win.overlay && win.inspectorOn && backend.layerPick.mid === undefined
               onActivated: backend.setInspectorShown(false) }
    Shortcut { sequence: "F2"; enabled: !win.paletteOpen && !win.typing && !win.settingsOpen; onActivated: win.renameRequested() }
}
