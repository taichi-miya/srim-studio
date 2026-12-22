import QtQuick
import QtQuick.Templates as T
import Theme
import components
import "Rich.js" as Rich

// チュートリアルの重ね表示（docs/design/tutorial.md、設計 TM00_CS02 §3）。
// 画面（backend.tour.screen）：opening（序章）・intro（章の入口）・step（段）・end（バッジと移り変わり）。
// 段の吹き出し：見出し＝やること、本文＝なぜ、☐＝できたの条件（✓ がそろうと〔次へ〕が押せる。勝手には進まない）、見るところ、脚注、もっと読む。
// 暗幕（Theme.scrim）と目印の切り抜き。目印は anchors.json の objectName で本物の画面から探す。切り抜きの中はそのまま操作でき、
// 暗幕の上を押しても何も起きない。切り抜きと縁は目印の位置に結び付いていて、スクロール・移動と同じフレームで動く（時計で追いかけない）。
// キーボードのフォーカスは閉じ込めない（F6 で吹き出しとアプリを行き来する）。段が変わると切り抜きは次の目印へすぐ移る（補間しない）。
Item {
    id: ov
    objectName: "tourOverlay"
    property Item appRoot: null
    readonly property var tour: backend.tour
    readonly property string screen: tour.screen
    readonly property var st: tour.step || ({})
    readonly property var cd: tour.card || ({})
    readonly property var qz: tour.quiz || ({})
    readonly property var checks: tour.checks || []
    readonly property var progress: tour.progress
    readonly property string kind: st.kind || ""
    readonly property bool on: tour.active && screen !== ""
    readonly property bool stepMode: screen === "step"
    readonly property var names: stepMode ? (st.anchors || []) : []
    readonly property bool quizMode: stepMode && kind === "quiz"
    readonly property bool centered: !stepMode || (quizMode && names.length === 0)
    readonly property bool nextEnabled: kind === "read" || st.completed === true
    property var targets: []                 // いまの段の目印の部品（見つかったものだけ。names の順）。探すのは discover
    property var passItems: []               // いつも押せる所（練習中の帯・右上の札）の部品
    property bool moreOpen: false
    property bool menuOpen: false
    property bool pendingEnter: false        // 数値の欄に打っただけで、まだ決まっていない（Enter で決まります）
    property var _returnFocus: null
    property int _stable: 0                  // 探し直して切り抜きが動いていなかった回数（テストが「落ち着いた」を待つ）
    property string _lastHoles: ""
    readonly property bool lost: on && stepMode && names.length > 0 && holes.length === 0
    readonly property bool settled: on && !prepTimer.running && !prepTimer2.running && _stable >= 2
    readonly property int pad: 4
    visible: on
    z: 90

    // ---- 目印の位置（測る）：縁と暗幕の切り抜きは、どちらもこの holes だけを読む ----
    // 目印とその親をたどった全部の部品の位置・大きさ・見え方・スクロール（Flickable の contentX/Y）に結び付いた計算なので、
    // スクロールした・動いたその場で（同じフレームのうちに）切り抜きも縁も動く。時計での測り直しや位置の補間はしない。
    function _measure(item, p) {
        if (!item || !appRoot || !on) return null;
        var a = item, dep = ov.width + ov.height;
        while (a && a !== appRoot) {
            if (!a.visible || a.opacity === 0) return null;
            dep += a.x + a.y + a.width + a.height + a.scale + a.rotation;
            if (a.contentY !== undefined) dep += a.contentX + a.contentY;
            a = a.parent;
        }
        if (!a || isNaN(dep)) return null;       // 木から外れた（消えた部品）
        var q = item.mapToItem(ov, 0, 0);
        var r = _clipRect(item, { "x": q.x, "y": q.y, "w": item.width, "h": item.height });
        if (r.w < 4 || r.h < 4) return null;     // スクロールの外
        return { "x": r.x - p, "y": r.y - p, "w": r.w + 2 * p, "h": r.h + 2 * p };
    }
    readonly property var holes: {
        var out = [];
        for (var i = 0; i < targets.length; i++) { var r = _measure(targets[i], pad); if (r) out.push(r) }
        return out;
    }
    readonly property var passHoles: {
        var out = [];
        for (var i = 0; i < passItems.length; i++) { var r = _measure(passItems[i], 0); if (r) out.push(r) }
        return out;
    }
    // 消えた目印（ListView の行の作り直しなど）があれば、すぐ探し直す（250 ms の探し直しを待たない）
    readonly property int _detached: {
        var n = 0;
        for (var i = 0; i < targets.length; i++) {
            var a = targets[i];
            while (a && a !== appRoot) a = a.parent;
            if (!a) n++;
        }
        return n;
    }
    on_DetachedChanged: if (_detached > 0) Qt.callLater(ov.refresh)

    // ---- 目印を探す ----
    function _clipRect(item, r) {
        var p = item.parent;
        while (p && p !== ov.appRoot) {
            if (p.clip) {
                var q = p.mapToItem(ov, 0, 0);
                var x0 = Math.max(r.x, q.x), y0 = Math.max(r.y, q.y);
                var x1 = Math.min(r.x + r.w, q.x + p.width), y1 = Math.min(r.y + r.h, q.y + p.height);
                r = { "x": x0, "y": y0, "w": Math.max(0, x1 - x0), "h": Math.max(0, y1 - y0) };
            }
            p = p.parent;
        }
        var x0b = Math.max(r.x, 0), y0b = Math.max(r.y, 0);
        var x1b = Math.min(r.x + r.w, ov.width), y1b = Math.min(r.y + r.h, ov.height);
        return { "x": x0b, "y": y0b, "w": Math.max(0, x1b - x0b), "h": Math.max(0, y1b - y0b) };
    }
    function _walk(item, want, found) {
        if (!item || item === ov || item.objectName === "palette" || item.objectName === "firstLaunch") return;
        if (!item.visible || item.opacity === 0) return;
        if (want[item.objectName] === true && item.width > 0 && item.height > 0)
            (found[item.objectName] = found[item.objectName] || []).push(item);
        var ch = item.children;
        for (var i = 0; i < ch.length; i++) _walk(ch[i], want, found);
    }
    function _pick(list) {          // 同じ名前の部品が複数あれば、見えている（切り抜ける）ものを先に
        if (!list) return null;
        for (var i = 0; i < list.length; i++) if (_measure(list[i], 0)) return list[i];
        return list[0];
    }
    function find(name) {
        if (!appRoot) return null;
        var want = {}, found = {};
        want[name] = true;
        _walk(appRoot, want, found);
        return _pick(found[name]);
    }
    function _same(a, b) {
        if (a.length !== b.length) return false;
        for (var i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
        return true;
    }
    // 目印の部品を探す（段が変わったとき・準備のとき・250 ms ごと）。位置は測らない（holes が目印に結び付いて動く）。
    // 目印が見えていなければスクロールして見せる（1 つの目印につき 1 段で 4 回まで）。ただし使う人がスクロールしている間
    // （切り抜きの中でホイールを回してから 1.5 秒・ドラッグ中）は引き戻さない（取り合わない）
    function refresh() { discover(false) }
    function discover(scroll) {
        if (!on || !appRoot) {
            if (targets.length) targets = [];
            if (passItems.length) passItems = [];
            return;
        }
        var want = {}, found = {};
        for (var i = 0; i < names.length; i++) {
            var alts = names[i].split("|");
            for (var a = 0; a < alts.length; a++) want[alts[a]] = true;
        }
        for (var k = 0; k < alwaysOpen.length; k++) want[alwaysOpen[k]] = true;
        _walk(appRoot, want, found);
        var ts = [];
        for (var j = 0; j < names.length; j++) {
            var alt = names[j].split("|"), it = null, key = alt[0], n;
            for (n = 0; n < alt.length && !it; n++) { var c = _pick(found[alt[n]]); if (c && _measure(c, 0)) { it = c; key = alt[n] } }
            for (n = 0; n < alt.length && !it; n++) { it = _pick(found[alt[n]]); if (it) key = alt[n] }
            if (!it) continue;
            ts.push(it);
            var r = _measure(it, 0);           // スクロールの外、または一部しか見えていない
            if ((!r || r.h < Math.min(it.height, 48) - 1) && (scroll === true || !_userScrolling(it)) && (_scrolled[key] || 0) < 4) {
                _scrolled[key] = (_scrolled[key] || 0) + 1;
                scrollInto(it);
            }
        }
        var ps = [];
        for (var m = 0; m < alwaysOpen.length; m++) { var g = _pick(found[alwaysOpen[m]]); if (g) ps.push(g) }
        if (!_same(ts, targets)) targets = ts;
        if (!_same(ps, passItems)) passItems = ps;
        var hj = JSON.stringify(holes);
        if (hj !== _lastHoles) { _lastHoles = hj; _stable = 0 } else _stable = Math.min(_stable + 1, 5);
    }
    readonly property var alwaysOpen: ["tour.practiceBand", "tour.profile"]     // 練習中の帯と右上の札は、いつも押せる
    property var _scrolled: ({})
    property real _wheelAt: 0
    property real _pressAt: -1e9
    function _userScrolling(t) {
        if (Date.now() - _wheelAt < 1500) return true;
        if (Date.now() - _pressAt < 600) return true;      // 押している間とその直後（離す所まで）は動かさない（押した先がずれてクリックが外れる）
        for (var fl = t ? t.parent : null; fl; fl = fl.parent) if (fl.moving === true || fl.dragging === true) return true;
        return false;
    }
    function scrollInto(t) {
        var fl = t ? t.parent : null;
        while (fl && fl.contentY === undefined) fl = fl.parent;
        if (!t || !fl) return;
        var y = t.mapToItem(fl.contentItem, 0, 0).y;
        fl.contentY = Math.max(0, Math.min(y - Theme.space4, fl.contentHeight - fl.height));
    }
    // 暗幕は切り抜きが変わったその場で描き直す（Canvas は同じフレームの polish で描く）
    onHolesChanged: scrim.requestPaint()
    onPassHolesChanged: scrim.requestPaint()
    function covers(x, y, w, h) {       // この矩形が、いまの段の目印の切り抜きに重なるか（Main.qml の一言が目印を隠さないように）
        if (!on) return false;
        for (var i = 0; i < holes.length; i++) {
            var o = holes[i];
            if (x < o.x + o.w && o.x < x + w && y < o.y + o.h && o.y < y + h) return true;
        }
        return false;
    }
    function coversCard(x, y, w, h) {   // この矩形が吹き出し（序章・章の入口なども）に重なるか
        return on && x < card.x + card.width && card.x < x + w && y < card.y + card.height && card.y < y + h;
    }
    function inHole(x, y) {
        var all = holes.concat(passHoles);
        for (var i = 0; i < all.length; i++) {
            var h = all[i];
            if (x >= h.x && x <= h.x + h.w && y >= h.y && y <= h.y + h.h) return true;
        }
        return false;
    }

    // ---- 画面だけで決まる準備（右の欄のタブ・絞り込み・節の開閉・スクロール） ----
    property var _prep: ({})
    function applyPrepare() {
        var p = _prep;
        if (p.refTab !== undefined) { var insp = find("inspector"); if (insp) insp.refTab = p.refTab }
        if (p.query !== undefined) { var lib = find("libraryPanel"); if (lib) { lib.source = "library"; lib.query = p.query } }
        if (p.degraderOpen) { var bv = find("beamView"); if (bv && bv.degWanted !== undefined) bv.degWanted = true }
        var ex = p.expand || [], co = p.collapse || [];
        for (var i = 0; i < ex.length; i++) { var a = find(ex[i]); if (a && a.expanded !== undefined) a.expanded = true }
        for (var j = 0; j < co.length; j++) { var c = find(co[j]); if (c && c.expanded !== undefined) c.expanded = false }
        if (p.scrollTo) {
            var t = find(p.scrollTo);
            var fl = t ? t.parent : null;
            while (fl && fl.contentY === undefined) fl = fl.parent;
            if (t && fl) {
                var y = t.mapToItem(fl.contentItem, 0, 0).y;
                fl.contentY = Math.max(0, Math.min(y - Theme.space4, fl.contentHeight - fl.height));
            }
        }
        discover(true);
    }
    Timer { id: prepTimer; interval: 120; onTriggered: { ov.applyPrepare(); prepTimer2.start() } }
    Timer { id: prepTimer2; interval: 300; onTriggered: ov.applyPrepare() }
    Timer { interval: 250; running: ov.on; repeat: true; onTriggered: { ov.discover(false); ov.pendingEnter = ov.typingUncommitted() } }
    function typingUncommitted() {
        var f = ov.Window.activeFocusItem;
        if (!f || f.text === undefined || f.cursorPosition === undefined) return false;
        var p = f.parent;
        if (!p || p._base === undefined) return false;
        return f.text !== p._base;
    }
    Connections {
        target: backend.tour
        function onStepChanged() {
            ov.menuOpen = false; ov._scrolled = ({}); ov._stable = 0;
            ov.discover(true);
            Qt.callLater(ov.announce);
            if (ov.stepMode && ov.st.completed === true && ov.kind === "operate") Qt.callLater(ov.focusNext);
            else if (ov._focusInCard && ov.on) Qt.callLater(function () { if (!ov.cardFocusInside()) card.forceActiveFocus() });
        }
        function onPrepareRequested(p) { ov._prep = p; ov.moreOpen = false; prepTimer.restart() }
        function onAwarded(c) { try { card.Accessible.announce(i18n.t("tour.award_announce", {badge: ov.badgeName(c), count: ov.progress.badges})) } catch (e) { } }
    }
    function focusNext() {          // 吹き出しの〔次へ〕へ（重ね表示の中の部品は find では探さない）
        if (body.item && body.item.focusNext) body.item.focusNext();
    }
    property bool _focusInCard: false
    Connections {
        target: ov.Window.window
        ignoreUnknownSignals: true
        function onActiveFocusItemChanged() {
            var f = ov.Window.activeFocusItem;
            if (f !== null && f !== undefined && f !== ov.Window.contentItem) ov._focusInCard = ov.cardFocusInside();
        }
    }
    function announce() {
        if (!on) return;
        try { card.Accessible.announce(i18n.t("tour.announce", {name: card.Accessible.name, title: ov.st.title || ov.cd.title || ""})) } catch (e) { }
    }
    function toggleFocus() {
        if (!on) return;
        if (card.activeFocus || cardFocusInside()) {
            if (_returnFocus && _returnFocus.visible) _returnFocus.forceActiveFocus();
        } else {
            _returnFocus = ov.Window.activeFocusItem;
            if (body.item && body.item.focusNext && body.item.focusNext()) return;
            card.forceActiveFocus();
        }
    }
    function cardFocusInside() {
        var f = ov.Window.activeFocusItem;
        while (f) { if (f === card) return true; f = f.parent }
        return false;
    }
    function badgeName(c) {
        var cs = progress.chapters || [];
        for (var i = 0; i < cs.length; i++) if (cs[i].id === c) return cs[i].badgeName;
        return i18n.t1("tour.badge");
    }
    function chapterOf(c) {
        var cs = progress.chapters || [];
        for (var i = 0; i < cs.length; i++) if (cs[i].id === c) return cs[i];
        return ({});
    }
    function goNext() {
        if (screen === "opening" || screen === "intro") { backend.tour.begin(); return }
        if (screen === "end") { if (cd.next && !cd.nextLocked) backend.tour.nextChapter(); else backend.tour.finish(); return }
        if (quizMode && qz.phase === "intro") { backend.tour.quizBegin(); return }
        if (nextEnabled) backend.tour.next();
    }

    // ---- 暗幕 ----
    Canvas {
        id: scrim
        objectName: "tour.scrim"
        anchors.fill: parent
        property color tint: Theme.scrim
        onTintChanged: requestPaint()
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        onPaint: {
            var c = getContext("2d");
            c.reset();
            c.fillStyle = tint;
            c.fillRule = Qt.OddEvenFill;
            c.beginPath();
            c.rect(0, 0, width, height);
            for (var i = 0; i < ov.holes.length; i++) {
                var h = ov.holes[i];
                c.roundedRect(h.x, h.y, h.w, h.h, Theme.radiusM, Theme.radiusM);
            }
            for (var j = 0; j < ov.passHoles.length; j++) {
                var p = ov.passHoles[j];
                c.roundedRect(p.x, p.y, p.w, p.h, Theme.radiusS, Theme.radiusS);
            }
            c.fill();
            painted = ov.holes;
        }
        property var painted: []          // いちばん新しく描いた切り抜き（テストが縁と同じかを確かめる）
    }
    MouseArea {      // 暗幕の上は押しても何も起きない。切り抜きの中は下の部品へ通す（押したときに目印を探し直す）
        objectName: "tour.scrimBlocker"
        anchors.fill: parent
        acceptedButtons: Qt.AllButtons
        onPressed: (m) => { ov._pressAt = Date.now(); ov.discover(false); m.accepted = !ov.inHole(m.x, m.y); ov.menuOpen = false }
        onWheel: (w) => { w.accepted = !ov.inHole(w.x, w.y); if (!w.accepted) ov._wheelAt = Date.now() }
    }
    Repeater {       // 目印の縁（いまの段の印だけ signal の色）。暗幕の切り抜きと同じ holes を読む
        model: ov.holes.length
        Rectangle {
            required property int index
            objectName: "tour.frame." + index
            readonly property var h: ov.holes[index] || ({ "x": 0, "y": 0, "w": 0, "h": 0 })
            x: h.x; y: h.y; width: h.w; height: h.h
            radius: Theme.radiusM
            color: "transparent"
            border.width: 2
            border.color: Theme.signalLine
        }
    }

    // ---- カード（吹き出し・序章・章の入口・確認問題・章の終わり） ----
    readonly property int cardW: screen === "opening" ? 760 : (screen === "intro" || screen === "end") ? 600
                                 : quizMode ? 540 : 440
    readonly property int maxCardH: centered ? Math.round(height * 0.9) : Math.round(height * (quizMode ? 0.8 : 0.6))
    function _overlaps(r) {
        var all = holes.concat(passHoles);
        for (var i = 0; i < all.length; i++) {
            var h = all[i];
            if (r.x < h.x + h.w && h.x < r.x + r.w && r.y < h.y + h.h && h.y < r.y + r.h) return true;
        }
        return false;
    }
    readonly property real contentH: body.item ? body.item.implicitHeight : 200
    // 中をスクロールさせて縮めたときの、いちばん低い高さ（見出し・☐・ボタンは常に見え、本文は 2 行以上）
    readonly property real minContentH: body.item && body.item.minH !== undefined ? body.item.minH : contentH
    readonly property var placement: {
        var W = cardW, H = Math.min(maxCardH, contentH + 2 * Theme.space4), m = 16;
        if (centered || holes.length === 0) {
            if (centered || names.length === 0)
                return { "x": Math.round((width - W) / 2), "y": Math.round((height - H) / 2), "h": H };
            return { "x": Math.round((width - W) / 2), "y": height - H - Theme.statusBarHeight - Theme.space5, "h": H };
        }
        var p = holes[holes.length - 1];
        function cy(y) { return Math.max(m + 40, Math.min(height - H - m, y)) }
        function cx(x) { return Math.max(m, Math.min(width - W - m, x)) }
        var cands = [{ "x": p.x + p.w + m, "y": cy(p.y) }, { "x": p.x - m - W, "y": cy(p.y) },
                     { "x": cx(p.x), "y": p.y + p.h + m }, { "x": cx(p.x), "y": p.y - m - H },
                     { "x": width - W - m, "y": height - H - Theme.statusBarHeight - m }, { "x": m, "y": height - H - Theme.statusBarHeight - m },
                     { "x": width - W - m, "y": 48 }, { "x": m, "y": 48 }];
        for (var i = 0; i < cands.length; i++) {
            var c = cands[i];
            if (c.x < m || c.y < m || c.x + W > width - m || c.y + H > height - m) continue;
            if (!_overlaps({ "x": c.x, "y": c.y, "w": W, "h": H })) return { "x": c.x, "y": c.y, "h": H };
        }
        // どこも重なる：目印すべてを囲む矩形の上・下・左・右のうち、広い所に高さを縮めて置く（中はスクロール。どの目印も覆わない）
        var ux0 = 1e9, uy0 = 1e9, ux1 = -1e9, uy1 = -1e9;
        for (var k = 0; k < holes.length; k++) {
            ux0 = Math.min(ux0, holes[k].x); uy0 = Math.min(uy0, holes[k].y);
            ux1 = Math.max(ux1, holes[k].x + holes[k].w); uy1 = Math.max(uy1, holes[k].y + holes[k].h);
        }
        var room = [{ "x": cx(ux0), "y": m, "a": uy0 - 2 * m, "top": true },
                    { "x": cx(ux0), "y": uy1 + m, "a": height - Theme.statusBarHeight - m - (uy1 + m), "top": false }];
        room.sort(function (a, b) { return b.a - a.a });
        var Hmin = Math.min(H, minContentH + 2 * Theme.space4);
        for (var r = 0; r < room.length; r++) {
            var hr = Math.min(H, room[r].a);
            if (hr >= Hmin) return { "x": room[r].x, "y": room[r].top ? Math.max(m, uy0 - m - hr) : room[r].y, "h": hr };
        }
        if (ux0 - 2 * m >= W) return { "x": ux0 - m - W, "y": Math.max(m, Math.min(height - H - m, uy0)), "h": Math.min(H, height - 2 * m) };
        if (width - ux1 - 2 * m >= W) return { "x": ux1 + m, "y": Math.max(m, Math.min(height - H - m, uy0)), "h": Math.min(H, height - 2 * m) };
        var below = height - m - (p.y + p.h + m), above = p.y - 2 * m;
        if (below >= above) return { "x": cx(p.x), "y": p.y + p.h + m, "h": Math.max(240, Math.min(H, below)) };
        var hh2 = Math.max(240, Math.min(H, above));
        return { "x": cx(p.x), "y": Math.max(m, p.y - m - hh2), "h": hh2 };
    }
    Shadow { x: card.x; y: card.y; width: card.width; height: card.height; radius: Theme.radiusL; depth: 14; offsetY: 4; strength: Theme.dark ? 0.6 : 0.12 }
    FocusScope {
        id: card
        objectName: "tour.card"
        x: ov.placement.x
        y: ov.placement.y
        width: ov.cardW
        height: ov.placement.h
        activeFocusOnTab: true
        Accessible.role: Accessible.Dialog
        Accessible.name: ov.stepMode ? (ov.st.counter || i18n.t1("tour.title")) : (ov.cd.title || i18n.t1("tour.title"))
        Accessible.description: ov.st.title || ""
        Keys.onReturnPressed: ov.goNext()
        Keys.onEnterPressed: ov.goNext()
        Keys.onPressed: (e) => { if (e.key === Qt.Key_Left && (e.modifiers & Qt.AltModifier)) { backend.tour.back(); e.accepted = true } }
        Rectangle {
            anchors.fill: parent
            radius: Theme.radiusL
            color: Theme.dark ? Theme.surfaceRaised : Theme.surface
            border.width: Theme.lineWidth
            border.color: Theme.line
        }
        MouseArea { anchors.fill: parent; onPressed: (m) => { ov.menuOpen = false; m.accepted = true } }
        Loader {
            id: body
            x: Theme.space4; y: Theme.space4
            width: parent.width - 2 * Theme.space4
            height: parent.height - 2 * Theme.space4
            sourceComponent: ov.screen === "opening" ? openingComp : ov.screen === "intro" ? introComp : ov.screen === "end" ? endComp
                           : ov.quizMode ? quizComp : ov.stepMode ? stepComp : null
        }
        FocusRing { visible: card.activeFocus; targetRadius: Theme.radiusL }
        // 「…」のメニュー
        Rectangle {
            id: menu
            objectName: "tour.menuPanel"
            visible: ov.menuOpen
            x: parent.width - width - Theme.space3
            y: Theme.space4 + 28
            width: 248
            height: menuCol.implicitHeight + 2 * Theme.space2
            radius: Theme.radiusM
            color: Theme.surface
            border.width: Theme.lineWidth
            border.color: Theme.line
            z: 5
            Column {
                id: menuCol
                x: Theme.space2; y: Theme.space2
                width: parent.width - 2 * Theme.space2
                component MenuItem: Rectangle {
                    id: mi
                    property string text: ""
                    signal triggered()
                    width: menuCol.width; height: 32; radius: Theme.radiusS
                    color: mh.hovered || activeFocus ? Theme.hover : "transparent"
                    activeFocusOnTab: visible
                    Accessible.role: Accessible.MenuItem
                    Accessible.name: text
                    Keys.onReturnPressed: { ov.menuOpen = false; triggered() }
                    UiText { x: Theme.space2; anchors.verticalCenter: parent.verticalCenter; text: mi.text }
                    HoverHandler { id: mh }
                    TapHandler { onTapped: { ov.menuOpen = false; mi.triggered() } }
                }
                MenuItem { objectName: "tour.delegate"; visible: ov.kind === "operate" && ov.st.completed !== true; text: i18n.t1("tour.menu.delegate"); onTriggered: backend.tour.delegate() }
                MenuItem { objectName: "tour.revealMenu"; visible: ov.names.length > 0; text: i18n.t1("tour.reveal"); onTriggered: backend.tour.reveal() }
                MenuItem { objectName: "tour.suspend"; text: i18n.t1("tour.menu.suspend"); onTriggered: backend.tour.suspend() }
                MenuItem { objectName: "tour.resetPractice"; text: i18n.t1("tour.menu.reset_practice"); onTriggered: backend.tour.resetPractice() }
            }
        }
    }

    // ---- 部品 ----
    component Header: Item {
        id: hd
        property string counter: ""
        property string sub: ""
        property bool menu: true
        property bool subIsData: false      // sub が章の題（データの文）のとき
        width: parent ? parent.width : 400
        height: 24
        Row {
            anchors.verticalCenter: parent.verticalCenter
            spacing: Theme.space2
            BusyMark {         // 計算中の印（ステータスバー・履歴の行と同じ形。待ちの見せ方の決まり §7.3）
                objectName: "tour.busy"
                active: backend.tour.busy
                visible: active
                size: 12
                anchors.verticalCenter: parent.verticalCenter
            }
            Rectangle { visible: !backend.tour.busy; width: 6; height: 6; radius: 3; color: Theme.accent; anchors.verticalCenter: parent.verticalCenter }
            UiText { objectName: "tour.counter"; text: hd.counter; role: "caption"; medium: true }
            UiText { objectName: hd.subIsData ? "tour.chapterTitle" : ""; text: hd.sub; role: "caption"; muted: true }
        }
        AppButton {
            objectName: "tour.menu"
            visible: hd.menu
            anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
            width: 32; kind: "quiet"; compact: true; text: "…"
            Accessible.name: i18n.t1("tour.menu.label")
            onClicked: ov.menuOpen = !ov.menuOpen
        }
    }
    component Bullets: Column {
        id: bl
        property var items: []
        property string mark: i18n.t1("tour.bullet")
        property bool muted: false
        property string role: "body"
        spacing: 2
        Repeater {
            model: bl.items
            Row {
                required property string modelData
                width: bl.width
                spacing: 2
                UiText { text: bl.mark; role: bl.role; muted: bl.muted }
                UiText { objectName: bl.objectName !== "" ? bl.objectName + ".item" : ""; width: bl.width - 18; wrapMode: Text.Wrap; textFormat: Text.RichText; text: Rich.html(modelData); role: bl.role; muted: bl.muted }
            }
        }
    }
    component Notes: Column {      // 脚注（*、**…と書誌。DOI は押すとブラウザで開く）
        id: nt
        property var items: []
        spacing: 2
        Repeater {
            model: nt.items
            Row {
                id: nr
                required property var modelData
                required property int index
                width: nt.width
                spacing: 4
                UiText { width: 26; text: nr.modelData.mark; role: "caption"; muted: true }
                Column {
                    width: nt.width - 30
                    UiText { objectName: "tour.note." + nr.index; width: parent.width; wrapMode: Text.Wrap; text: nr.modelData.text; role: "caption"; muted: true }
                    UiText {
                        visible: nr.modelData.link !== ""
                        objectName: "tour.noteLink." + nr.index
                        text: nr.modelData.doi !== "" ? "doi:" + nr.modelData.doi : nr.modelData.link
                        role: "caption"; color: Theme.accent; font.underline: nh.hovered
                        activeFocusOnTab: visible
                        Accessible.role: Accessible.Link
                        Accessible.name: i18n.t("tour.open_reference", {link: text})
                        Keys.onReturnPressed: backend.openLink(nr.modelData.link)
                        HoverHandler { id: nh; cursorShape: Qt.PointingHandCursor }
                        TapHandler { onTapped: backend.openLink(nr.modelData.link) }
                    }
                }
            }
        }
    }

    // 段の吹き出し：見出し（やること）→［本文（なぜ）・図・脚注・もっと読む：中をスクロール］→ ☐（いつも見える）→ 見るところ → ボタン
    Component {
        id: stepComp
        Item {
            id: sc
            implicitHeight: topCol.height + Math.min(scroll.contentHeight, 1000) + bottomCol.height + 2 * Theme.space3
            readonly property real minH: topCol.height + Math.min(scroll.contentHeight, 48) + bottomCol.height + 2 * Theme.space3
            function focusNext() { if (nextBtn.visible && nextBtn.enabled) { nextBtn.forceActiveFocus(); return true } return false }
            Column {
                id: topCol
                width: sc.width
                spacing: Theme.space2
                Header { counter: ov.st.counter || ""; sub: ov.st.chapterTitle || ""; subIsData: true }
                Row {
                    width: parent.width
                    spacing: Theme.space2
                    Rectangle {      // できました（✓ がそろった）
                        objectName: "tour.done"
                        visible: ov.kind === "operate" && ov.st.completed === true
                        width: doneText.implicitWidth + 16; height: 22; radius: 11
                        color: Theme.alpha(Theme.success, 0.15)
                        anchors.top: parent.top; anchors.topMargin: 3
                        UiText { id: doneText; anchors.centerIn: parent; text: backend.tour.message || i18n.t1("tour.done"); role: "caption"; medium: true; color: Theme.success }
                    }
                    UiText {
                        objectName: "tour.title"
                        width: parent.width - (ov.kind === "operate" && ov.st.completed === true ? doneText.implicitWidth + 16 + Theme.space2 : 0)
                        wrapMode: Text.Wrap
                        textFormat: Text.RichText
                        text: Rich.html(ov.st.title || "")
                        role: "title"
                    }
                }
            }
            Flickable {
                id: scroll
                objectName: "tour.stepScroll"
                y: topCol.height + Theme.space3
                width: sc.width
                height: Math.max(48, sc.height - topCol.height - bottomCol.height - 2 * Theme.space3)
                contentWidth: width
                contentHeight: bodyCol.implicitHeight
                clip: true
                interactive: contentHeight > height
                boundsBehavior: Flickable.StopAtBounds
                T.ScrollBar.vertical: AppScrollBar {}
                Column {
                    id: bodyCol
                    width: scroll.width - 10
                    spacing: Theme.space3
                    Rectangle {       // 章から始めたときに用意したもの
                        visible: (ov.st.prepared || []).length > 0
                        width: parent.width
                        height: visible ? prepText.implicitHeight + 2 * Theme.space2 : 0
                        radius: Theme.radiusS
                        color: Theme.selection
                        UiText { id: prepText; objectName: "tour.prepared"; x: Theme.space2; y: Theme.space2; width: parent.width - 2 * Theme.space2; wrapMode: Text.Wrap
                                 text: (ov.st.prepared || []).join(i18n.t1("tour.sentence_sep")) + i18n.t1("tour.sentence_end"); role: "caption" }
                    }
                    UiText {
                        objectName: "tour.text"
                        width: parent.width
                        wrapMode: Text.Wrap
                        textFormat: Text.RichText
                        text: Rich.html(ov.st.body || "")
                    }
                    Schematic { visible: (ov.st.figure || "") !== ""; kind: ov.st.figure || ""; width: parent.width }
                    Notes { width: parent.width; items: ov.st.notes || [] }
                    Column {
                        width: parent.width
                        spacing: 4
                        visible: (ov.st.more || "") !== ""
                        UiText {
                            objectName: "tour.moreLink"
                            text: ov.moreOpen ? i18n.t1("tour.more.close") : i18n.t1("tour.more.open")
                            role: "caption"; medium: true; color: Theme.accent
                            activeFocusOnTab: true
                            Accessible.role: Accessible.Button
                            Accessible.name: text
                            Keys.onReturnPressed: ov.moreOpen = !ov.moreOpen
                            Keys.onSpacePressed: ov.moreOpen = !ov.moreOpen
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: ov.moreOpen = !ov.moreOpen }
                            FocusRing { visible: parent.activeFocus; targetRadius: Theme.radiusXS }
                        }
                        UiText {
                            objectName: "tour.more"
                            visible: ov.moreOpen
                            width: parent.width; wrapMode: Text.Wrap; textFormat: Text.RichText
                            text: Rich.html(ov.st.more || "")
                            role: "caption"
                        }
                    }
                    Row {      // 目印が見えないとき
                        visible: ov.lost
                        spacing: Theme.space2
                        UiText { anchors.verticalCenter: parent.verticalCenter; text: i18n.t1("tour.lost"); role: "caption"; muted: true }
                        AppButton { objectName: "tour.reveal"; compact: true; kind: "secondary"; text: i18n.t1("tour.reveal"); onClicked: backend.tour.reveal() }
                    }
                }
            }
            Column {
                id: bottomCol
                objectName: "tour.stepBottom"
                y: sc.height - height
                width: sc.width
                spacing: Theme.space2
                Rectangle { width: parent.width; height: Theme.lineWidth; color: Theme.line; visible: ov.checks.length > 0 || (ov.st.look || []).length > 0 }
                Repeater {        // ☐ やること（できたら ✓。色だけに頼らず印も）
                    model: ov.checks
                    Column {
                        id: ck
                        required property var modelData
                        required property int index
                        width: bottomCol.width
                        spacing: 2
                        Row {
                            spacing: Theme.space2
                            width: parent.width
                            Rectangle {
                                objectName: "tour.checkBox." + ck.index
                                width: 16; height: 16; radius: 3
                                anchors.top: parent.top; anchors.topMargin: 3
                                color: ck.modelData.done ? Theme.success : "transparent"
                                border.width: 1.5
                                border.color: ck.modelData.done ? Theme.success : Theme.fieldBorder
                                Icon { anchors.centerIn: parent; width: 12; height: 12; visible: ck.modelData.done; name: "check"; color: Theme.dark ? Theme.bg : Theme.surface; stroke: 2 }
                            }
                            UiText {
                                objectName: "tour.check." + ck.index
                                width: parent.width - 16 - Theme.space2
                                wrapMode: Text.Wrap
                                textFormat: Text.RichText
                                text: Rich.html(ck.modelData.text)
                                medium: ck.modelData.done
                                color: ck.modelData.done ? Theme.success : Theme.text
                                Accessible.name: i18n.t(ck.modelData.done ? "tour.check.done" : "tour.check.todo", {text: ck.modelData.text})
                            }
                        }
                        UiText {
                            visible: !ck.modelData.done && ck.modelData.enter && ov.pendingEnter
                            objectName: "tour.enterHint." + ck.index
                            x: 16 + Theme.space2
                            text: i18n.t1("tour.enter_hint"); role: "caption"; color: Theme.signal
                        }
                        UiText {
                            visible: !ck.modelData.done && (ck.modelData.warn || "") !== ""
                            objectName: "tour.warn." + ck.index
                            x: 16 + Theme.space2
                            width: parent.width - x; wrapMode: Text.Wrap
                            text: ck.modelData.warn || ""; role: "caption"; color: Theme.danger
                        }
                    }
                }
                Bullets {
                    objectName: "tour.look"
                    width: parent.width
                    visible: (ov.st.look || []).length > 0
                    items: (ov.st.look || []).map(function (x) { return i18n.t("tour.look", {text: x}) })
                    role: "caption"; muted: true
                }
                Item {
                    width: parent.width
                    height: 34
                    UiText {
                        objectName: "tour.nextHint"
                        visible: !ov.nextEnabled
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width - nextBtn.width - backBtn.width - 2 * Theme.space2
                        wrapMode: Text.Wrap
                        text: i18n.t1("tour.next_hint"); role: "caption"; muted: true
                    }
                    AppButton {
                        id: nextBtn
                        objectName: "tour.next"
                        anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                        enabled: ov.nextEnabled
                        kind: "primary"; compact: true
                        text: i18n.t1("tour.next")
                        keys: ["Enter"]
                        onClicked: ov.goNext()
                    }
                    AppButton {
                        id: backBtn
                        objectName: "tour.back"
                        visible: ov.st.canBack === true
                        anchors.right: nextBtn.left; anchors.rightMargin: Theme.space2; anchors.verticalCenter: parent.verticalCenter
                        kind: "quiet"; compact: true
                        text: i18n.t1("tour.back")
                        onClicked: backend.tour.back()
                    }
                }
            }
        }
    }

    // 確認問題：予告 → 1 問ずつ → 全問合格
    Component {
        id: quizComp
        Item {
            id: qc
            implicitHeight: qtop.height + Math.min(qscroll.contentHeight, 1400) + Theme.space3
            function focusNext() { if (quizNextBtn.visible) { quizNextBtn.forceActiveFocus(); return true } return false }
            Column {
                id: qtop
                width: qc.width
                spacing: Theme.space2
                Header { counter: (ov.st.counter || ""); sub: ov.st.chapterTitle || ""; subIsData: true }
            }
            Flickable {
                id: qscroll
                y: qtop.height + Theme.space3
                width: qc.width
                height: qc.height - qtop.height - Theme.space3
                contentWidth: width
                contentHeight: qcol.implicitHeight
                clip: true
                interactive: contentHeight > height
                boundsBehavior: Flickable.StopAtBounds
                T.ScrollBar.vertical: AppScrollBar {}
                Column {
                    id: qcol
                    width: qscroll.width - 10
                    spacing: Theme.space3
                    // 予告（指摘 13：急にテストが始まらないように）
                    Column {
                        visible: ov.qz.phase === "intro"
                        width: parent.width
                        spacing: Theme.space3
                        UiText { objectName: "quiz.announce"; width: parent.width; wrapMode: Text.Wrap; role: "title"
                                 text: i18n.tn("tour.quiz.announce", ov.qz.total || 0, {}) }
                        UiText { objectName: "quiz.note"; width: parent.width; wrapMode: Text.Wrap; text: ov.qz.note || "" }
                        Bullets {
                            width: parent.width
                            role: "caption"; muted: true
                            items: [i18n.t1("tour.quiz.rule_choose"), i18n.t1("tour.quiz.rule_number"), i18n.t1("tour.quiz.rule_retry")]
                        }
                        Row {
                            spacing: Theme.space2
                            layoutDirection: Qt.RightToLeft
                            width: parent.width
                            AppButton { objectName: "tour.quizBegin"; kind: "primary"; compact: true; text: i18n.t1("tour.start"); keys: ["Enter"]; onClicked: backend.tour.quizBegin() }
                        }
                    }
                    QuizBlock {
                        id: qb
                        visible: ov.qz.phase === "ask"
                        width: parent.width
                        q: ov.qz
                    }
                    Column {
                        visible: ov.qz.phase === "done"
                        width: parent.width
                        spacing: Theme.space3
                        Row {
                            spacing: Theme.space2
                            Icon { name: "check"; color: Theme.success; stroke: 2; anchors.verticalCenter: parent.verticalCenter }
                            UiText { objectName: "quiz.done"; text: i18n.tn("tour.quiz.passed", ov.qz.total || 0, {}); role: "bodyStrong"; color: Theme.success }
                        }
                        Row {
                            spacing: Theme.space2
                            layoutDirection: Qt.RightToLeft
                            width: parent.width
                            AppButton { id: quizNextBtn; objectName: "tour.next"; kind: "primary"; compact: true; text: i18n.t1("tour.next"); keys: ["Enter"]; onClicked: ov.goNext() }
                        }
                    }
                }
            }
            Connections {
                target: backend.tour
                function onQuizChanged() {
                    if (ov.qz.phase === "ask" && ov.qz.locked !== true) Qt.callLater(function () { qb.focusFirst() });
                    if (ov.qz.phase === "done") Qt.callLater(ov.focusNext);
                    qscroll.contentY = 0;
                }
            }
        }
    }

    // 序章：全景（材料 > ビーム > 計算 > 分析）と、終わるとできること
    Component {
        id: openingComp
        Column {
            spacing: Theme.space4
            Header { counter: i18n.t1("tour.opening.counter"); sub: i18n.t("tour.opening.sub", {minutes: ov.cd.minutes || 0}); menu: false }
            UiText { objectName: "tour.openingTitle"; width: parent.width; wrapMode: Text.Wrap; text: ov.cd.title || ""; role: "heading" }
            UiText { objectName: "tour.openingLead"; width: parent.width; wrapMode: Text.Wrap; text: ov.cd.lead || "" }
            Row {
                spacing: Theme.space2
                Repeater {
                    model: ov.cd.boxes || []
                    Row {
                        id: bxr
                        required property var modelData
                        required property int index
                        spacing: Theme.space2
                        Rectangle {
                            objectName: "tour.openingBox." + bxr.modelData.chapter
                            width: 158; height: 196
                            radius: Theme.radiusM
                            color: "transparent"
                            border.width: Theme.lineWidth; border.color: Theme.line
                            Column {
                                x: Theme.space3; y: Theme.space3
                                width: parent.width - 2 * Theme.space3
                                spacing: 6
                                GymBadge {
                                    implicitWidth: 52
                                    kind: bxr.modelData.badge
                                    progress: ov.chapterOf(bxr.modelData.chapter).ring || 0
                                    earned: (ov.chapterOf(bxr.modelData.chapter).earnedAt || "") !== ""
                                    label: ov.badgeName(bxr.modelData.chapter)
                                }
                                UiText { objectName: "tour.openingBoxTitle"; text: bxr.modelData.chapter + "  " + bxr.modelData.title; role: "bodyStrong" }
                                UiText { objectName: "tour.openingBoxText"; width: parent.width; wrapMode: Text.Wrap; text: bxr.modelData.text; role: "caption"; muted: true }
                                UiText { text: i18n.t("tour.about_minutes", {minutes: bxr.modelData.minutes}); role: "caption"; numeric: false }
                            }
                        }
                        UiText { visible: bxr.index < 3; anchors.verticalCenter: parent.verticalCenter; text: i18n.t1("tour.arrow"); muted: true }
                    }
                }
            }
            UiText { text: i18n.t1("tour.opening.can_title"); role: "bodyStrong" }
            Bullets { objectName: "tour.can"; width: parent.width; items: ov.cd.can || [] }
            UiText { objectName: "tour.openingNote"; width: parent.width; wrapMode: Text.Wrap; text: ov.cd.note || ""; role: "caption"; muted: true }
            Row {
                spacing: Theme.space2
                layoutDirection: Qt.RightToLeft
                width: parent.width
                AppButton { objectName: "tour.begin"; kind: "primary"; text: i18n.t1("tour.start"); keys: ["Enter"]; onClicked: backend.tour.begin() }
                AppButton { objectName: "tour.later"; kind: "secondary"; text: i18n.t1("tour.later"); onClicked: backend.tour.later() }
            }
        }
    }

    // 章の入口：ゴール・学ぶこと・時間・進め方と、その章のバッジの影と輪
    Component {
        id: introComp
        Column {
            spacing: Theme.space3
            Header { counter: ov.cd.chapterJa || ""; sub: i18n.t("tour.about_minutes", {minutes: ov.cd.minutes || 0}); menu: false }
            Item {
                width: parent.width
                height: Math.max(introBadge.height, introHead.implicitHeight)
                UiText { id: introHead; objectName: "tour.introTitle"; width: parent.width - 120; wrapMode: Text.Wrap
                         text: i18n.t("tour.chapter_title", {id: ov.cd.chapterId || "", title: ov.cd.title || ""}); role: "heading" }
                GymBadge {
                    id: introBadge
                    objectName: "tour.introBadge"
                    anchors.right: parent.right
                    implicitWidth: 96
                    kind: ov.cd.badge || "crystal"
                    progress: ov.cd.ring ? (ov.cd.ring.total ? ov.cd.ring.done / ov.cd.ring.total : 0) : 0
                    earned: (ov.cd.earnedAt || "") !== ""
                    label: ov.cd.badgeName || ""
                }
            }
            Grid {
                columns: 2
                columnSpacing: Theme.space4
                rowSpacing: Theme.space2
                width: parent.width
                UiText { text: i18n.t1("tour.intro.goal"); role: "caption"; muted: true }
                UiText { objectName: "tour.goal"; width: parent.width - 80; wrapMode: Text.Wrap; text: ov.cd.goal || "" }
                UiText { text: i18n.t1("tour.intro.learn"); role: "caption"; muted: true }
                Bullets { objectName: "tour.learn"; width: parent.width - 80; items: ov.cd.learn || [] }
                UiText { text: i18n.t1("tour.intro.time"); role: "caption"; muted: true }
                UiText { width: parent.width - 80; wrapMode: Text.Wrap; text: i18n.t("tour.intro.time_value", {minutes: ov.cd.minutes || 0}) }
                UiText { text: i18n.t1("tour.intro.how"); role: "caption"; muted: true }
                UiText { width: parent.width - 80; wrapMode: Text.Wrap
                         text: i18n.tn("tour.intro.how_value", ov.cd.quizCount || 0, {badge: ov.cd.badgeName || i18n.t1("tour.badge")}) }
            }
            Rectangle {
                visible: (ov.cd.prepared || []).length > 0
                width: parent.width
                height: visible ? introPrep.implicitHeight + 2 * Theme.space2 : 0
                radius: Theme.radiusS
                color: Theme.selection
                UiText { id: introPrep; objectName: "tour.prepared"; x: Theme.space2; y: Theme.space2; width: parent.width - 2 * Theme.space2; wrapMode: Text.Wrap
                         text: (ov.cd.prepared || []).join(i18n.t1("tour.sentence_sep")) + i18n.t1("tour.sentence_end"); role: "caption" }
            }
            Row {
                spacing: Theme.space2
                layoutDirection: Qt.RightToLeft
                width: parent.width
                AppButton { objectName: "tour.begin"; kind: "primary"; text: ov.cd.resume ? i18n.t1("tour.resume") : i18n.t1("tour.start"); keys: ["Enter"]; onClicked: backend.tour.begin() }
                AppButton { objectName: "tour.later"; kind: "secondary"; text: i18n.t1("tour.later"); onClicked: backend.tour.later() }
            }
        }
    }

    // 章の終わり：「材料の設定が完了しました。次はビームです。」とバッジの授与・この章でやったこと
    Component {
        id: endComp
        Column {
            id: ec
            spacing: Theme.space3
            Header { counter: i18n.t("tour.end.counter", {n: ov.cd.chapterId || ""}); sub: ov.cd.title || ""; subIsData: true; menu: false }
            UiText { objectName: "tour.doneLine"; width: parent.width; wrapMode: Text.Wrap; text: ov.cd.doneLine || ""; role: "title" }
            Row {
                spacing: Theme.space4
                GymBadge {
                    id: endBadge
                    objectName: "tour.endBadge"
                    implicitWidth: 120
                    kind: ov.cd.badge || "crystal"
                    progress: ov.cd.ring ? (ov.cd.ring.total ? ov.cd.ring.done / ov.cd.ring.total : 0) : 0
                    delegatedPart: ov.cd.ring && ov.cd.ring.total ? (ov.cd.ring.delegated || 0) / ov.cd.ring.total : 0
                    earned: (ov.cd.earnedAt || "") !== ""
                    label: ov.cd.badgeName || ""
                    Component.onCompleted: if (ov.cd.justEarned) play(0.85)
                }
                Column {
                    width: ec.width - 120 - Theme.space4
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 6
                    UiText {
                        id: awardText
                        objectName: "tour.awardText"
                        width: parent.width; wrapMode: Text.Wrap
                        text: (ov.cd.earnedAt || "") !== "" ? i18n.t("tour.award.earned", {badge: ov.cd.badgeName || "", count: ov.cd.badgeCount || 0})
                              : ov.cd.delegated > 0 ? i18n.tn("tour.award.delegated", ov.cd.delegated, {badge: ov.cd.badgeName || ""})
                              : i18n.t("tour.award.pending", {badge: ov.cd.badgeName || ""})
                        role: "bodyStrong"
                        color: (ov.cd.earnedAt || "") !== "" ? Theme.text : Theme.textMuted
                        property bool shown: !(ov.cd.justEarned && !Theme.reduceMotion)
                        opacity: shown ? 1 : 0          // 授与の動き：400 ms たってから一言を出す（§6.4）
                        Behavior on opacity { enabled: !Theme.reduceMotion; NumberAnimation { duration: 300; easing.type: Easing.OutCubic } }
                        Timer { interval: 400; running: !awardText.shown; onTriggered: awardText.shown = true }
                    }
                    UiText {
                        objectName: "tour.certified"
                        visible: (ov.cd.certifiedAt || "") !== "" && ov.cd.chapterId === "4"
                        width: parent.width; wrapMode: Text.Wrap
                        text: i18n.t("tour.certified_line", {date: ov.cd.certifiedAt || ""})
                        role: "caption"; color: Theme.accent
                    }
                }
            }
            UiText { text: i18n.t1("tour.end.did_title"); role: "bodyStrong" }
            Bullets { objectName: "tour.did"; width: parent.width; items: ov.cd.did || []; role: "caption" }
            Row {
                spacing: Theme.space2
                layoutDirection: Qt.RightToLeft
                width: parent.width
                AppButton {
                    objectName: "tour.nextChapter"
                    visible: (ov.cd.next || "") !== "" && !ov.cd.nextLocked
                    kind: "primary"; text: i18n.t("tour.end.next_chapter", {n: ov.cd.next || "", title: ov.cd.nextTitle || ""}); keys: ["Enter"]
                    onClicked: backend.tour.nextChapter()
                }
                AppButton {
                    objectName: "tour.stop"
                    kind: (ov.cd.next || "") !== "" && !ov.cd.nextLocked ? "secondary" : "primary"
                    text: (ov.cd.next || "") !== "" ? i18n.t1("tour.end.stop") : i18n.t1("tour.leave_practice")
                    onClicked: backend.tour.finish()
                }
            }
            UiText {
                visible: ov.cd.nextLocked === true
                width: parent.width; wrapMode: Text.Wrap
                text: i18n.t1("tour.end.next_locked")
                role: "caption"; muted: true
            }
        }
    }
}
