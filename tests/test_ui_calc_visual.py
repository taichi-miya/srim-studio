"""3 計算・ステータスバー（チュートリアルを見ての修正点 22・23・26・28・29・30・52・53）。Backend は FakeRunner につないだもの。"""
from __future__ import annotations


import pytest
from fakes import FakeRunner, write_result
from test_ui_calc import primary, runners  # noqa: F401
from test_ui_material import mid_of
from test_ui_shell import app_window, click, find, key, no_qt_messages, open_app, process, text_of  # noqa: F401
from test_ui_tutorial import tapp  # noqa: F401
from tutorial_helpers import step_id, until, wait_step

from srim_studio.app.qmlcheck import walk


def _calc(b, name="SiO2", n=3000):  # noqa: D103
    cid = b.createCalcs([mid_of(b, name)], [next(iter(b.ws.beams))])[0]
    b.edit("calc", [cid], "n_ions", str(n))
    return cid


def _unselect_calcs(b):
    b._sel["calc"] = []
    b._sync_selection()


# ---- 修正点 22：行を選ぶ前に「計算」を押しても行き止まりにしない ----

def test_calc_step_without_row_picks_first_runnable(app_window):
    app, b = app_window, app_window.backend
    first, second = _calc(b), _calc(b, "Al2O3")
    b.ws.calcs[first].state = "done"
    b._refresh()
    b.step = 3
    _unselect_calcs(b)
    process()
    click(app, find(app, "flowStep.2"))              # 段の案内の「計算」
    process(100)
    assert b.step == 2 and b.selection == [second]   # 完了したものより、未実行のものを先に
    assert find(app, "calc.primary").isVisible() and primary(app).startswith("実行")
    assert not find(app, "calc.empty").isVisible()


def test_calc_step_in_empty_tab_says_how_to_make_one(app_window):
    app, b = app_window, app_window.backend
    _calc(b)
    b.seq.newSequence()                              # バッチの無いタブ
    _unselect_calcs(b)
    b.step = 2
    process(100)
    assert b.selection == []
    assert find(app, "calc.empty").isVisible() and "まだバッチがありません" in " ".join(
        str(it.property("text")) for it in walk(find(app, "calc.empty")) if it.inherits("QQuickText"))
    click(app, find(app, "calc.emptyToBeam"))
    assert b.step == 1


def test_tutorial_calc_step_before_row_is_not_a_dead_end(tapp):
    """チュートリアル第 3 章：バッチの行を選ぶ前に段の案内の「計算」を押しても、練習のバッチが選ばれて進める（修正点 22）。"""
    app, b = tapp, tapp.backend
    assert b.tour.start("3") == ""
    b.tour.begin()
    wait_step(b, "3-1")
    b.step = 1
    _unselect_calcs(b)
    process(200)
    click(app, find(app, "flowStep.2"))              # 行を押す前に「計算」
    until(lambda: b.step == 2)
    assert b.selection == [b.tour._id("calc")]
    until(lambda: b.tour.step["completed"] is True)    # 「バッチが選ばれているのを確かめる」が済む
    process(300)
    assert find(app, "calc.reestimate").isVisible()
    b.tour.suspend()


def test_ctrl_e_rejection_is_told(app_window):
    """Ctrl+E（コマンドの見積もり）で断られたら、理由を知らせる（黙って何も起きない、を作らない。修正点 23）。"""
    app, b = app_window, app_window.backend
    cid = _calc(b)
    b.step = 2
    b.select("calc", cid, "single")
    b._cfg.work_dir = ""
    process()
    assert b.runCommand("run.estimate") != ""
    assert "作業フォルダ" in b.notice["text"]


# ---- 修正点 30：終わったバッチは「結果を見る」。複製は副ボタン ----

def _done_with_result(b, tmp_path, created="2026-09-28T10:00:00"):
    cid = _calc(b)
    c = b.ws.calcs[cid]
    from srim_studio.core.batch import to_job
    job = to_job(b.run._specs([c])[0], b._atomdata)
    d = write_result(tmp_path / "out", "past_SiO2", job.inp)
    c.state, c.created_at, c.result_dir = "done", created, str(d)
    from srim_studio.core.workspace import scan_result_dir
    r, _ = scan_result_dir(str(d), b._atomdata)
    b._results[r.id] = r
    b._save()
    b._refresh()
    b.step = 2
    b.select("calc", cid, "single")
    process(100)
    return cid, r.id


def test_finished_batch_from_an_earlier_day_opens_its_result(app_window, tmp_path):
    app, b = app_window, app_window.backend
    cid, rid = _done_with_result(b, tmp_path)
    assert primary(app) == "結果を見る"                 # 前の日に作ったバッチでも、まず結果
    assert find(app, "calc.duplicate").isVisible()
    assert text_of(find(app, "actionBar.note")) == "計算が終わりました"
    click(app, find(app, "calc.primary"))
    process(100)
    assert b.mode == "analysis" and b.selection == [rid]


def test_finished_batch_duplicate_is_secondary_and_runs_again(app_window, tmp_path):
    app, b = app_window, app_window.backend
    cid, _ = _done_with_result(b, tmp_path)
    click(app, find(app, "calc.duplicate"))
    process(100)
    new = b.selection[0]
    assert new != cid and b.ws.calcs[new].state == "draft"
    assert primary(app).startswith("実行")


def test_practice_run_then_result_opens_for_chapter4(tapp):
    """練習のバッチを実行したあと、主ボタンは「結果を見る」（複製を押し続けない。修正点 30）。第 4 章はその結果を「自分の結果」として使う。"""
    from test_ui_tutorial import click_target, settled
    app, b = tapp, tapp.backend
    assert b.tour.start("3") == ""
    b.tour.begin()
    cid = b.tour._id("calc")
    b.edit("material", [b.tour._id("mat")], "layer0.width_um", "2")
    b.tour._go(next(i for i, s in enumerate(b.tour._steps) if s["id"] == "3-9"))
    wait_step(b, "3-9")
    settled(app)
    click_target(app, "calc.primary")
    until(lambda: b.ws.calcs[cid].state == "done", 30000)
    until(lambda: b.run.state == "idle" and b.seq._queue is None, 10000)
    b.select("calc", cid, "single")
    process(700)
    assert primary(app) == "結果を見る"
    b.tour.suspend()
    assert b.tour.start("4") == ""
    b.tour.begin()
    wait_step(b, "4-1")
    assert b.tour.state()["tour"]["has_mine"]        # 第 4 章は自分の結果から（履歴のバッチの行で開く。test_ui_tutorial）
    b.tour.suspend()


# ---- 修正点 52：並列数に分割の絵が付いてくる（見積もる前でも）・束の横のイオン数 ----

@pytest.mark.parametrize("threads", [1, 4, 16])
def test_split_drawing_follows_threads_before_estimate(app_window, threads):
    app, b = app_window, app_window.backend
    b._cfg.workers = 16
    cid = _calc(b, n=30000)
    b.step = 2
    b.select("calc", cid, "single")
    b.seq.setThreads([cid], threads)
    process(500)
    sc = find(app, "calc.lanes")
    v = b.run.lanePlan(cid)["view"]
    assert v["lanes"] == threads and sc.property("n") == pytest.approx(threads)
    li = sc.property("laneIons")
    li = li.toVariant() if hasattr(li, "toVariant") else li
    assert sum(int(x) for x in li) == 30000 and len(li) == threads
    assert sc.property("chunks") == v["chunks"] and v["chunks"] % threads == 0
    assert text_of(under(sc, "sceneIons")) == "30,000 個"            # 分かれる前の束の横
    plan = text_of(find(app, "calc.planText"))
    assert f"{threads} 本" in plan and f"{v['chunks']} チャンク" in plan
    if threads == 4:
        assert text_of(under(sc, "sceneLaneIons.0")) == "7,500"     # 分かれた束の横（列が広いとき）
    if threads == 16:
        assert "16 列に分けて 1 列 1,875 個" in text_of(under(sc, "sceneLaneIonsAll"))   # 狭いときは束の右にまとめて


def test_split_drawing_snaps_with_reduced_motion(app_window):
    app, b = app_window, app_window.backend
    b._cfg.workers = 16
    cid = _calc(b)
    b.step = 2
    b.select("calc", cid, "single")
    process(300)
    from srim_studio.app.qmlcheck import walk
    theme = next(it for it in walk(app.root) if it.objectName() == "calc.lanes")
    eng_theme = app.engine.singletonInstance("Theme", "Theme")
    eng_theme.setProperty("reduceMotion", True)
    b.seq.setThreads([cid], 8)
    process(30)
    assert theme.property("n") == pytest.approx(8)                  # 補間せず、すぐ新しい絵
    eng_theme.setProperty("reduceMotion", False)
    b.seq.setThreads([cid], 2)
    process(40)
    assert 2 < theme.property("n") < 8                              # 220 ms でなめらかに
    process(400)
    assert theme.property("n") == pytest.approx(2)


# ---- 修正点 53：ディグレーダーは種類ごとの列と、その前に置く物 ----

def test_degrader_lanes_show_what_sits_in_front(app_window):
    app, b = app_window, app_window.backend
    bid = next(iter(b.ws.beams))
    did = b.degraders.createFromPreset("kasada-18")
    assert b.degraders.attach(bid, did) == ""
    cid = b.createCalcs([mid_of(b, "SiO2")], [bid])[0]
    b.step = 2
    b.select("calc", cid, "single")
    process(400)
    sc = find(app, "calc.lanes")
    st = sc.property("slotTypes")
    st = st.toVariant() if hasattr(st, "toVariant") else st
    assert [t["kind"] for t in st] == ["open", "foil", "foil", "foil", "shield"]
    assert sc.property("nn") == pytest.approx(5)
    labels = [" ".join(str(t.property("text")) for t in walk(under(sc, f"sceneSlot.{i}")) if t.inherits("QQuickText")) for i in range(5)]
    assert labels[0].startswith("穴") and "5" in labels[1] and "遮蔽" in labels[4]
    assert "スロット" in labels[1] and "重み" in labels[1] and "4/15" in labels[1]
    assert "種類ごとのジョブ" in text_of(find(app, "calc.planText"))
    assert not find(app, "calc.cores").property("enabled") and find(app, "calc.degThreads").isVisible()   # 並列数は設定の値
    assert "見積もりはしません" in text_of(find(app, "actionBar.note")) or "ディグレーダー" in text_of(find(app, "actionBar.note"))


# ---- 修正点 26・29：ステータスバーの模式図・いまの一言・残り（秒まで）----

def test_status_bar_shows_estimating_then_running(app_window):
    app, b = app_window, app_window.backend
    cid = _calc(b)
    b.step = 2
    b.select("calc", cid, "single")
    process(100)
    assert text_of(find(app, "statusActivity")) == "計算の分け方を設定中"
    assert not find(app, "statusBusy").isVisible()
    b._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=3.0, **k)
    assert b.run.estimate([cid]) == ""
    until(lambda: b.run.phase == "trial", 3000)
    process(300)
    assert find(app, "statusBusy").isVisible()
    assert "速さを測っています" in text_of(find(app, "statusActivity"))
    est = find(app, "statusPipeline.estimate")
    assert "見積もり中 1" in alltext(est)
    assert find(app, "calc.estimateSteps").isVisible() and "経過" in text_of(find(app, "calc.elapsed"))
    assert find(app, "actionBar.busy").isVisible()
    until(lambda: b.run.state == "idle", 8000)
    b._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=1.0, merge_sec=1.2, **k)
    assert b.seq.runBatches([cid]) == ""
    until(lambda: b.run.state == "running" and b.run.progress > 0, 8000)
    process(600)
    assert "分割して実行中" in text_of(find(app, "statusActivity"))
    assert "実行中 1" in alltext(find(app, "statusPipeline.run"))
    rem = text_of(find(app, "statusRemainingText"))
    assert rem.endswith("秒") and "分" not in rem or "分" in rem
    assert find(app, "calc.runRow").isVisible() and text_of(find(app, "calc.remaining")).startswith("残り ")
    until(lambda: "合算" in b.run.activity or "書き出し" in b.run.activity, 10000)
    until(lambda: b.run.state == "idle", 10000)
    process(200)
    assert not find(app, "statusBusy").isVisible()


def test_tab_and_history_show_the_same_busy_mark(app_window):
    app, b = app_window, app_window.backend
    cid = _calc(b)
    b._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=1.0, **k)
    b.step = 2
    b.select("calc", cid, "single")
    b.seq.newSequence()                              # いまのタブを替えると、走っているタブに印
    process(100)
    sid = next(t["id"] for t in b.seq.tabs if t["id"] != b.seq.currentId)
    b.seq.openTab(sid)
    assert b.seq.runBatches([cid]) == ""
    b.seq.cycleTab(1)
    until(lambda: b.run.state == "running", 8000)
    process(600)
    assert find(app, f"tabBusy.{sid}").isVisible()
    assert any(it.isVisible() for it in find_all_named(app, "runBusy"))
    b.run.cancel()
    until(lambda: b.run.state == "idle", 8000)


def alltext(item):
    return "".join(str(t.property("text")) for t in walk(item) if t.inherits("QQuickText") and t.isVisible())


def under(item, name):
    return next(it for it in walk(item) if it.objectName() == name)


def find_all_named(app, name):
    return [it for it in walk(app.root) if it.objectName() == name]


# ---- イオン数はビームの画面と 3 計算で同じ値（main の beam.ions と 1 つの値に）----

def test_ion_count_is_one_value_on_beam_and_calc_steps(app_window):
    from test_ui_shell import set_text
    app, b = app_window, app_window.backend
    b.select("material", mid_of(b, "SiO2"), "single")
    b.goToBeams()
    process(100)
    cid = b.createFlowCalcs()[0]
    b.step = 2
    b.select("calc", cid, "single")
    process(200)
    assert b.ws.calcs[cid].n_ions == b.flowIons
    set_text(app, find(app, "calcView.ions"), "12000")          # 3 計算で変える → ビームの画面の数も同じ
    process(100)
    assert b.ws.calcs[cid].n_ions == 12000 and b.flowIons == 12000
    b.goToBeams()
    process(200)
    assert find(app, "beam.ions").property("value") == "12000"
    assert b.setFlowIons("20000") == ""                          # ビームの画面で変える → 選んでいる未実行のバッチも同じ
    assert b.ws.calcs[cid].n_ions == 20000
    b.step = 2
    process(200)
    assert find(app, "calcView.ions").property("value") == "20000"


# ---- 修正点 23：チュートリアル 3-4 の「見積もる」を重ね表示の上から押す（1440・1280、すぐ・落ち着いてから）----

@pytest.mark.parametrize("size", [(1440, 900), (1280, 800)])
@pytest.mark.parametrize("settle", [0, 400])
def test_tutorial_estimate_click_through_overlay(tapp, size, settle):
    from test_ui_tutorial import in_hole, refresh
    app, b = tapp, tapp.backend
    app.win.setWidth(size[0])
    app.win.setHeight(size[1])
    process(200)
    b._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=1.0, **k)
    assert b.tour.start("3") == ""
    b.tour.begin()
    b.tour._go(next(i for i, s in enumerate(b.tour._steps) if s["id"] == "3-4"))
    wait_step(b, "3-4")
    process(settle)
    btn = find(app, "calc.reestimate")
    assert btn.isVisible()
    refresh(app)
    until(lambda: (refresh(app), in_hole(app, btn))[1], 4000)
    click(app, btn)
    process(100)
    started = b.run.state == "estimating"          # 1 回目の押しで始まる（暗幕に取られない）
    assert started, f"{size} settle={settle}: 見積もりが始まらない（state={b.run.state}）"
    assert find(app, "calc.estimateSteps").isVisible() and find(app, "statusBusy").isVisible()
    b.run.cancel()
    until(lambda: b.run.state == "idle", 8000)
    b.tour.suspend()
