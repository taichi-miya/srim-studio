"""R41：3 計算・4 シーケンスの「やること」の段と、見積もりの窓（docs/design/ia_v2.md §12.5）。偽の Runner。"""
import pytest
from fakes import FakeRunner
from test_ui_calc_visual import _calc
from test_ui_shell import app_window, click, find, no_qt_messages, open_app, process, text_of  # noqa: F401
from tutorial_helpers import until

from srim_studio.app.qmlcheck import walk


def _phases(app, names):
    return [find(app, n).property("phase") for n in names]


def _strong_buttons(app):
    """いま見えている、強調（primary）のボタンの名前。見積もりの窓が閉じていれば、画面に 1 つだけのはず。"""
    return [it.objectName() for it in walk(app.root)
            if it.property("kind") == "primary" and it.property("text") is not None and it.isVisible()]


def _calc_page(app, n=3000):
    b = app.backend
    cid = _calc(b, n=n)
    b.step = 2
    b.select("calc", cid, "single")
    process(300)
    return b, cid


def test_calc_tasks_in_order_with_one_strong_button(app_window):
    app = app_window
    b, cid = _calc_page(app)
    steps = ["calc.task1", "calc.splitRow", "calc.task3", "calc.task4"]
    assert [find(app, n).property("number") for n in steps] == [1, 2, 3, 4]
    ys = [find(app, n).mapToScene(find(app, n).boundingRect().topLeft()).y() for n in steps]
    assert ys == sorted(ys)                                            # 上から ①②③④
    assert _phases(app, steps) == ["done", "wait", "now", "todo"]     # おまかせでまだ速さが無い：② は ③ で決まる
    assert "③" in text_of(find(app, "taskStep.status")) or "見積もり" in text_of(find(app, "calc.concNote"))
    assert _strong_buttons(app) == ["calc.reestimate"]                 # いまは ③：強調は「見積もる」だけ
    assert find(app, "calc.primary").property("kind") == "secondary" and find(app, "calc.primary").isVisible()
    assert find(app, "calcView.mode").isVisible() and find(app, "calcView.ions").isVisible()   # ① はいつも見える
    with_est = b.run.estimate([cid])
    assert with_est == ""
    until(lambda: find(app, "estimateDialog").property("phase") == "done", 8000)
    click(app, find(app, "estimateDialog.close"))
    process(200)
    assert _phases(app, steps) == ["done", "done", "done", "now"]
    assert _strong_buttons(app) == ["calc.primary"]                    # 見積もりが済めば ④：強調は「実行（並列数 N）」
    assert text_of(find(app, "calc.primary")).startswith("実行（並列数")
    assert text_of(find(app, "calc.reestimate")) == "見積もり直す"


def test_split_details_and_more_settings_hold_the_rare_settings(app_window):
    app = app_window
    b, cid = _calc_page(app)
    assert not find(app, "calc.splitRun").isVisible()                 # 分割実行の切り替えは「分け方の詳細」の中
    click(app, find(app, "calc.splitMore"))
    assert find(app, "calc.splitRun").isVisible()
    click(app, find(app, "calc.splitRun"))
    assert b.ws.calcs[cid].split is False
    assert "分けずに 1 本" in text_of(find(app, "calc.planText"))
    b.setInspectorShown(False)
    click(app, find(app, "calc.moreSettings"))                        # ほかのモード・出力ファイルはインスペクター
    assert b.inspectorShown and find(app, "calc.modeList").isVisible()


def test_estimate_popup_shows_progress_and_cancels(app_window):
    app = app_window
    b, cid = _calc_page(app)
    b._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=4.0, **k)
    click(app, find(app, "calc.reestimate"))
    until(lambda: b.run.phase == "trial", 3000)
    process(1200)
    dlg = find(app, "estimateDialog")
    assert dlg.property("phase") == "running" and find(app, "estimateDialog.card").isVisible()
    assert find(app, "calc.estimateSteps").isVisible() and find(app, "estimateStep.trial.busy").property("moving") is True
    assert find(app, "estimateDialog.busy").property("moving") is True                   # 回る（Windows の設定に関係なく）
    bar = find(app, "estimateDialog.progress")
    assert bar.isVisible() and bar.property("animating") is True and 0 < bar.property("value") < 1
    assert "経過 0 分 0" in text_of(find(app, "calc.elapsed"))
    assert text_of(find(app, "estimateDialog.remaining")).startswith("残り 約")
    assert "（目安）" in text_of(find(app, "estimateDialog.remaining"))                 # 前回の値が無いので目安
    click(app, find(app, "estimateDialog.cancel"))
    assert dlg.property("phase") in ("cancelling", "cancelled")         # 押すとすぐ「中止しています…」（偽の Runner はすぐ止まる）
    until(lambda: b.run.state == "idle", 8000)
    process(200)
    assert dlg.property("phase") == "cancelled" and "中止" in text_of(find(app, "estimateDialog.title"))
    assert not b.run.estimateFor([cid], 16)["perCalc"][0]["minutes"] >= 0              # 速さは測れていない
    click(app, find(app, "estimateDialog.close"))
    assert dlg.property("phase") == "hidden" and not find(app, "estimateDialog.card").isVisible()


def test_estimate_popup_result_leads_to_run(app_window):
    app = app_window
    b, cid = _calc_page(app)
    b.run._est_last.clear()
    click(app, find(app, "calc.reestimate"))
    until(lambda: find(app, "estimateDialog").property("phase") == "done", 8000)
    process(100)
    assert b.run._est_last.get("full", 0) > 0                         # 次の見積もりの残りは、この秒から見込む
    assert text_of(find(app, "estimateDialog.total")) not in ("", "—")
    assert any("止ま" in str(it.property("text")) for it in walk(find(app, "estimateDialog.result"))
               if it.objectName() == "estimateDialog.verdict")
    lead = find(app, "estimateDialog.lead")
    assert lead.property("text") == "④ 実行へ" and lead.property("kind") == "primary"
    assert lead.hasActiveFocus()                                       # Enter で ④ へ
    click(app, lead)
    process(100)
    assert find(app, "estimateDialog").property("phase") == "hidden"
    t4 = find(app, "calc.task4")
    assert t4.property("flashing") is True                             # ④ を一度だけ淡く光らせる
    process(1800)
    assert t4.property("flashing") is False
    assert _strong_buttons(app) == ["calc.primary"]


def test_estimate_popup_ng_leads_to_preview(app_window):
    app = app_window
    b, cid = _calc_page(app)
    b._runner_factory = lambda *a, **k: FakeRunner(*a, preview_ok=lambda i: False, **k)
    click(app, find(app, "calc.reestimate"))
    until(lambda: find(app, "estimateDialog").property("phase") == "done", 8000)
    process(100)
    assert find(app, "estimateDialog.lead").property("text") == "③ で飛跡を見る"
    click(app, find(app, "estimateDialog.lead"))
    process(100)
    assert find(app, "calc.task3").property("phase") == "warn" and find(app, "calc.task3").property("flashing") is True
    assert find(app, "calc.primary").property("kind") == "secondary"   # 突き抜けがあるあいだは実行を強調しない


def test_estimate_failure_tells_what_to_do(app_window):
    class Broken(FakeRunner):
        def estimate(self, jobs):
            raise RuntimeError("TRIM.exe が起動しません")
    app = app_window
    b, cid = _calc_page(app)
    b._runner_factory = lambda *a, **k: Broken(*a, **k)
    click(app, find(app, "calc.reestimate"))
    until(lambda: find(app, "estimateDialog").property("phase") == "failed", 8000)
    process(100)
    assert "TRIM.exe が起動しません" in text_of(find(app, "estimateDialog.error"))
    assert find(app, "estimateDialog.settings").isVisible()
    click(app, find(app, "estimateDialog.close"))
    assert find(app, "estimateDialog").property("phase") == "hidden"


def test_estimate_before_run_closes_when_the_run_starts(app_window):
    app = app_window
    b, cid = _calc_page(app, n=30000)
    b._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=0.6, **k)
    click(app, find(app, "calc.primary"))                             # 見積もる前の「実行」：先に見積もる
    until(lambda: b.run.state == "estimating", 3000)
    process(200)
    assert "実行の前" in text_of(find(app, "estimateDialog.title"))
    until(lambda: b.run.state == "running", 8000)
    process(200)
    assert find(app, "estimateDialog").property("phase") == "hidden"
    assert find(app, "calc.task4").property("phase") == "busy" and find(app, "calc.wait").isVisible()
    b.run.cancel()
    until(lambda: b.run.state == "idle", 8000)


def test_reduce_motion_still_works_in_the_popup(app_window):
    app = app_window
    b, cid = _calc_page(app)
    assert b.setSetting("motion", "reduce") == [] and b.reduceMotion
    b._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=3.0, **k)
    assert b.run.estimate([cid]) == ""
    until(lambda: b.run.phase == "trial", 3000)
    process(300)
    ring = next(it for it in walk(find(app, "estimateDialog.busy")) if it.objectName() == "busyRing")
    assert ring.property("rotation") == 0                              # 減らす：回さずに脈打つ
    b.run.cancel()
    until(lambda: b.run.state == "idle", 8000)


def test_sequence_tasks_and_one_strong_button(app_window):
    app = app_window
    b = app.backend
    ids = [_calc(b, "SiO2"), _calc(b, "Al2O3")]
    b.seq.addToSequence(ids)
    b.step = 3
    process(300)
    steps = ["seq.task1", "seq.task2", "seq.task3"]
    assert _phases(app, steps) == ["done", "now", "todo"]
    assert _strong_buttons(app) == ["seq.estimate"] and text_of(find(app, "seq.estimate")) == "2 件を見積もる"
    assert find(app, "seq.runAll").property("kind") == "secondary"
    click(app, find(app, "seq.estimate"))
    until(lambda: find(app, "estimateDialog").property("phase") == "done", 8000)
    assert find(app, "estimateDialog.lead").property("text") == "③ すべて実行へ"
    click(app, find(app, "estimateDialog.lead"))
    process(100)
    assert _phases(app, steps) == ["done", "done", "now"] and find(app, "seq.task3").property("flashing") is True
    assert _strong_buttons(app) == ["seq.runAll"]


@pytest.mark.parametrize("size", [(1440, 900), (1280, 800)])
def test_figure_beside_tasks_when_wide_inline_when_narrow(app_window, size):
    app = app_window
    app.win.setWidth(size[0])
    app.win.setHeight(size[1])
    b, cid = _calc_page(app)
    process(300)
    lanes, t2 = find(app, "calc.lanes"), find(app, "calc.splitRow")
    pinned = find(app, "calc.figure").isVisible()
    assert pinned == (find(app, "calcView").width() >= 1060)
    lx = lanes.mapToScene(lanes.boundingRect().topLeft()).x()
    tx = t2.mapToScene(t2.boundingRect().topRight()).x()
    assert (lx > tx) if pinned else (lx < tx)                          # 広い：右に固定／狭い：② の中
    app.win.setWidth(1440)
    app.win.setHeight(900)


def _in_view(app, name) -> bool:
    """部品の真ん中が窓の中にあり、回せる面の外（切り抜きの外）に出ていない。"""
    from PySide6.QtCore import QPointF
    it = find(app, name)
    c = it.mapToScene(QPointF(it.width() / 2, it.height() / 2))
    if not (0 <= c.x() < app.win.width() and 0 <= c.y() < app.win.height()):
        return False
    p = it.parentItem()
    while p is not None:
        if p.clip():
            q = p.mapToScene(QPointF(0, 0))
            if not (q.x() <= c.x() <= q.x() + p.width() and q.y() <= c.y() <= q.y() + p.height()):
                return False
        p = p.parentItem()
    return True


@pytest.mark.parametrize("size", [(1440, 900), (1280, 800)])
def test_strong_button_is_always_on_screen(app_window, size):
    """強調のボタンは下端の帯にあるので、段が多くても・バッチが多くても、回さずに見える（計算・シーケンス）。"""
    app = app_window
    app.win.setWidth(size[0])
    app.win.setHeight(size[1])
    b, cid = _calc_page(app)
    assert _strong_buttons(app) == ["calc.reestimate"] and _in_view(app, "calc.reestimate")
    ids = [cid] + [_calc(b, name) for name in ("SiO2", "Al2O3", "YAG") for _ in range(4)]
    b.seq.addToSequence(ids)
    b.step = 3
    process(300)
    assert _strong_buttons(app) == ["seq.estimate"] and _in_view(app, "seq.estimate")
    app.win.setWidth(1440)
    app.win.setHeight(900)


def test_queued_run_estimate_does_not_cover_other_screens(app_window):
    """前の実行のあとに自動で始まる実行の見積もりは、窓を出さない（使う人がほかの画面にいても覆わない）。"""
    app = app_window
    b = app.backend
    first, second = _calc(b, "SiO2", n=30000), _calc(b, "Al2O3")
    b._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=0.3, **k)
    assert b.run.estimate([first]) == ""
    until(lambda: b.run.state == "idle", 8000)
    find(app, "estimateDialog").setProperty("phase", "hidden")
    assert b.seq.runBatches([first]) == ""
    until(lambda: b.run.state == "running", 8000)
    b.seq.newSequence()                                   # 別のタブで、未見積もりのバッチを「すべて実行」→ 待ちに並ぶ
    b.seq.addToSequence([second])
    assert b.seq.runAll() == ""
    until(lambda: b.run.state == "estimating", 20000)     # 前の実行が終わり、待っていた実行の見積もりが始まる
    process(200)
    assert b.seq.estimatingFromQueue is True
    assert find(app, "estimateDialog").property("phase") == "hidden"
    b.run.cancel()
    until(lambda: b.run.state == "idle", 8000)


def test_multi_batch_estimate_popup_leads_to_run(app_window):
    app = app_window
    b = app.backend
    ids = [_calc(b, "SiO2"), _calc(b, "Al2O3")]
    b.step = 2
    b.select("calc", ids[0], "single")
    b.select("calc", ids[1], "toggle")
    process(300)
    assert b.run.estimate(ids) == ""
    until(lambda: find(app, "estimateDialog").property("phase") == "done", 8000)
    process(100)
    assert len([it for it in walk(find(app, "estimateDialog.result")) if it.objectName() == "estimateDialog.verdict"]) == 2
    click(app, find(app, "estimateDialog.lead"))
    process(100)
    assert find(app, "estimateDialog").property("phase") == "hidden"
    assert find(app, "calc.table").isVisible() and find(app, "calc.timeline").isVisible()


def _top_in_flick(app, name):
    from PySide6.QtCore import QPointF
    it = find(app, name)
    fl = it.parentItem()
    while fl is not None and fl.property("contentY") is None:
        fl = fl.parentItem()
    y = it.mapToItem(fl, QPointF(0, 0)).y()
    return y, fl.height()


def test_lead_scrolls_task4_into_view_with_many_batches(app_window):
    app = app_window
    b = app.backend
    ids = [_calc(b, n) for n in ("SiO2", "Al2O3", "YAG")]
    b.step = 2
    b.select("calc", ids[0], "single")
    for i in ids[1:]:
        b.select("calc", i, "toggle")
    process(300)
    assert b.run.estimate(ids) == ""
    until(lambda: find(app, "estimateDialog").property("phase") == "done", 8000)
    click(app, find(app, "estimateDialog.lead"))
    process(600)
    y, h = _top_in_flick(app, "calc.task4")
    assert 0 <= y <= h / 2, (y, h)                                     # ④ の頭が見える所まで回した
