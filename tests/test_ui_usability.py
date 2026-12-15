"""使い勝手の直し（2026-12-11 の測定の重み 3）：計算の段で実行・主ボタンを下端に固定・見積もりの言葉。"""
from PySide6.QtCore import QPointF, QRectF
from test_ui_shell import app_window, click, find, key, open_app, process  # noqa: F401

from srim_studio.app.qmlcheck import walk


def _mid(b, name="SiO2"):
    return next(m.id for m in b.ws.materials.values() if m.name == name)


def _shown(app, item) -> bool:
    """的の中心が、窓の中かつ clip する親すべての中にある（棚の裏や回る領域の外に隠れていない）。"""
    c = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
    if not item.isVisible() or not QRectF(0, 0, app.win.width(), app.win.height()).contains(c):
        return False
    a = item.parentItem()
    while a is not None:
        if a.clip() and not a.mapRectToScene(QRectF(0, 0, a.width(), a.height())).contains(c):
            return False
        a = a.parentItem()
    return True


def test_calc_step_runs_without_sequence_step(app_window, qtbot):
    """計算の段の「実行」は見積もる前から押せる（R41 からは、見積もる前は「見積もる」が強調で「実行」は副ボタン）。
    押すとシーケンスに足して、そのバッチだけを走らせ、履歴に 1 行残る。"""
    b = app_window.backend
    bid = next(iter(b.ws.beams))
    mine, other = b.createCalcs([_mid(b)], [bid])[0], b.createCalcs([_mid(b, "Al2O3")], [bid])[0]
    b.seq.addToSequence([other])                 # 並びにもう 1 件あっても、それは走らせない
    b.step = 2
    b.select("calc", mine, "single")
    process()
    prim = find(app_window, "calc.primary")
    assert prim.property("text").startswith("実行") and prim.property("kind") == "secondary"
    est = find(app_window, "calc.reestimate")
    assert est.property("text") == "見積もる" and est.property("kind") == "primary"     # 強調はいまの段（③）の 1 つだけ
    click(app_window, prim)
    qtbot.waitUntil(lambda: b.ws.calcs[mine].state == "done", timeout=8000)
    assert b.step == 2                                                   # シーケンスの段へ移らない
    assert mine in b.seq.current().order() and b.ws.trials             # 並びに入り、先に見積もった
    assert b.ws.calcs[other].state == "draft"
    runs = list(b.ws.runs.values())
    assert len(runs) == 1 and runs[0].batch_ids == [mine]


def test_ctrl_enter_on_calc_step_runs(app_window, qtbot):
    b = app_window.backend
    cid = b.createCalcs([_mid(b)], [next(iter(b.ws.beams))])[0]
    b.step = 2
    b.select("calc", cid, "single")
    process()
    key(app_window, "Ctrl+Return")
    qtbot.waitUntil(lambda: b.ws.calcs[cid].state == "done", timeout=8000)
    assert len(b.ws.runs) == 1


def test_beam_primary_stays_visible_after_editing_values(app_window):
    """新しいビームの値の欄まで回しても、主ボタン「次へ：計算」は下端の帯にあって隠れない。"""
    b = app_window.backend
    b.select("material", _mid(b), "single")
    b.goToBeams()
    process()
    click(app_window, find(app_window, "beam.new"))
    ion = find(app_window, "beam.ion")
    flick = ion.parentItem()
    while flick is not None and flick.property("contentY") is None:
        flick = flick.parentItem()
    flick.setProperty("contentY", max(0.0, flick.property("contentHeight") - flick.height()))   # いちばん下まで回す
    process()
    assert _shown(app_window, ion)
    make = find(app_window, "beam.makeCalc")
    assert _shown(app_window, make) and make.property("text") == "次へ：計算"
    click(app_window, make)
    assert b.step == 2


def test_primary_button_same_place_on_every_step(app_window):
    """材料・ビーム・計算・シーケンスの主ボタンは、どれも中央の下端の帯の右端にある。"""
    b = app_window.backend
    cid = b.createCalcs([_mid(b)], [next(iter(b.ws.beams))])[0]
    b.seq.addToSequence([cid])
    places = []
    for step, name in ((0, "material.pickBeam"), (1, "beam.makeCalc"), (2, "calc.primary"), (3, "seq.runAll")):
        b.step = step
        if step == 0:
            b.select("material", _mid(b), "single")
        if step >= 2:
            b.select("calc", cid, "single")
        b.setInspectorShown(False)
        process(80)
        it = find(app_window, name)
        assert _shown(app_window, it), name
        bar = it.parentItem()
        while bar is not None and bar.objectName() != "actionBar":
            bar = bar.parentItem()
        assert bar is not None, f"{name} が下端の帯に無い"
        r = it.mapRectToScene(QRectF(0, 0, it.width(), it.height()))
        places.append((round(r.right()), round(r.center().y())))
    assert len(set(places)) == 1, places


def test_estimate_has_one_name_on_screen(app_window, qtbot):
    """見積もりの操作は、画面では「見積もり」だけで呼ぶ（試走・試し撃ちは出さない）。"""
    b = app_window.backend
    cid = b.createCalcs([_mid(b)], [next(iter(b.ws.beams))])[0]
    b.step = 2
    b.select("calc", cid, "single")
    process()
    with qtbot.waitSignal(b.run.estimateDone, timeout=5000):
        click(app_window, find(app_window, "calc.reestimate"))
    process(200)
    shown = [t.property("text") or "" for t in walk(app_window.root) if t.inherits("QQuickText") and t.isVisible()]
    assert not [s for s in shown if "試走" in s or "試し撃ち" in s]
    assert any("見積もり" in s for s in shown)


def test_run_batches_keeps_batch_in_its_own_tab(app_window, qtbot):
    """ほかのタブのシーケンスに入っているバッチを「実行」しても、そのタブから黙って移さない（走らせはする）。"""
    from srim_studio.core.workspace import sequence_of
    b = app_window.backend
    cid = b.createCalcs([_mid(b)], [next(iter(b.ws.beams))])[0]
    b.seq.addToSequence([cid])
    home = b.seq.current()
    b.newSequence()
    assert b.seq.current() is not home
    assert b.seq.runBatches([cid]) == ""
    qtbot.waitUntil(lambda: b.ws.calcs[cid].state == "done", timeout=8000)
    assert sequence_of(b.ws, cid) is home and cid not in b.seq.current().order()


def test_run_batches_while_same_tab_running_says_so(app_window, qtbot):
    b = app_window.backend
    bid = next(iter(b.ws.beams))
    c1, c2 = (b.createCalcs([_mid(b)], [bid])[0] for _ in range(2))
    assert b.seq.runBatches([c1]) == ""
    msg = b.seq.runBatches([c2])
    assert "もう実行しています" in msg and "もう実行しています" in b.notice["text"]
    qtbot.waitUntil(lambda: b.ws.calcs[c1].state == "done", timeout=8000)
    assert b.ws.calcs[c2].state == "draft"


def test_notice_sits_above_action_bar(app_window):
    """操作の一言は下端の帯の上に出て、主ボタンを覆わない（覆うと押せなくなる）。"""
    b = app_window.backend
    b.select("material", _mid(b), "single")
    b.step = 0
    process()
    b.notifyText("とても長い知らせ " * 8, "info")
    app_window.win.setProperty("noticeShown", True)
    process(100)
    note = find(app_window, "notice")
    assert note.isVisible()
    n = note.mapRectToScene(QRectF(0, 0, note.width(), note.height()))
    for name in ("material.pickBeam", "material.duplicate", "material.saveMine"):
        it = find(app_window, name)
        r = it.mapRectToScene(QRectF(0, 0, it.width(), it.height()))
        assert not n.intersects(r), name
