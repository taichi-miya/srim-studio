"""計算の画面（CalcView・CalcInspector）：見積もり・実行・履歴からの複製・試し撃ちの表示。Backend は FakeRunner につないだもの。"""
from dataclasses import asdict
from datetime import datetime

import pytest
from PySide6.QtCore import QMetaObject
from test_ui_material import click_segment, focused_name, mid_of, settle
from test_ui_shell import app_window, click, close_estimate_dialog, find, find_all, key, no_qt_messages, open_app, process, set_text, text_of  # noqa: F401

from srim_studio.app.qmlcheck import missing_glyphs, walk
from srim_studio.core.workspace import CalcObj, _now_iso, to_jobspec


def shown(item):
    return item.property("shownText")


def texts(item):
    return " ".join(str(it.property("text")) for it in walk(item) if it.inherits("QQuickText") and it.isVisible())


def primary(app):
    return text_of(find(app, "calc.primary"))


def total_min(app):
    return find(app, "calc.total").property("minutes")


class RunnerLog(list):
    kw: dict = {}      # 次に作る FakeRunner へ渡す引数（例 preview_ok）


@pytest.fixture
def runners(backend_fake):
    """この Backend が作った FakeRunner を記録する（試走が何回走ったかを数える）。"""
    made, base = RunnerLog(), backend_fake._runner_factory
    made.kw = {}

    def factory(*a, **k):
        r = base(*a, **k, **made.kw)
        made.append(r)
        return r
    backend_fake._runner_factory = factory
    return made


def estimate_calls(runners):
    return sum(r.calls["estimate"] for r in runners)


def n_of(b):
    return [c.n_ions for c in b.ws.calcs.values()]


def make_calcs(b, names, ions):
    mids = [mid_of(b, n) for n in names]
    bid = next(iter(b.ws.beams))
    ids = []
    for m, n in zip(mids, ions):
        cid = b.createCalcs([m], [bid])[0]
        assert b.edit("calc", [cid], "n_ions", n) == ""
        ids.append(cid)
    b.currentKind = "calc"
    b.select("calc", ids[0], "single")
    for i in ids[1:]:
        b.select("calc", i, "toggle")
    return ids


@pytest.fixture
def three_calcs_selected(app_window, runners):
    make_calcs(app_window.backend, ["SiO2", "Al2O3", "YAG"], [30000, 30000, 10000])
    app_window.backend.setInspectorShown(True)        # 3 計算ではインスペクターは既定で閉じている
    process()
    return app_window


@pytest.fixture
def one_calc(app_window, runners):
    make_calcs(app_window.backend, ["SiO2"], [1000])
    app_window.backend.setInspectorShown(True)
    process()
    return app_window


def estimate_all(app, qtbot):
    click(app, find(app, "calc.reestimate"))
    qtbot.waitUntil(lambda: text_of(find(app, "calc.reestimate")) == "見積もり直す", timeout=5000)
    process()
    close_estimate_dialog(app)          # 終わった見積もりの窓を閉じる（R41）


@pytest.fixture
def three_estimated(three_calcs_selected, qtbot):
    estimate_all(three_calcs_selected, qtbot)
    return three_calcs_selected


@pytest.fixture
def done_calc_928(app_window, runners):
    b = app_window.backend
    ids = make_calcs(b, ["SiO2"], [30000])
    c = b.ws.calcs[ids[0]]
    c.state, c.created_at = "done", "2026-09-28T10:00:00"
    c.snapshot = asdict(to_jobspec(c, b.ws, "SiO2_Si_3MeV"))
    c.result_dir = None
    b._save()
    b._refresh()
    b.select("calc", c.id, "single")
    b.setInspectorShown(True)
    process()
    return app_window


def scroll_to(app, item):
    """中央の Flickable を動かして、item を窓の中に入れる。"""
    flick = item.parentItem()
    while flick is not None and flick.property("contentY") is None:
        flick = flick.parentItem()
    y = item.mapToItem(flick.property("contentItem"), 0, 0).y()
    flick.setProperty("contentY", max(0, y - 200))
    process(100)


def open_section(app, name):
    sec = find(app, name)
    if not sec.property("expanded"):
        QMetaObject.invokeMethod(sec, "_toggle")
        settle(app)


def test_estimate_then_run_button_text(three_calcs_selected, qtbot):
    """主ボタンは見積もる前から「実行」。見積もりは副ボタン（見積もる → 見積もり直す）。"""
    app = three_calcs_selected
    b, est = find(app, "calc.primary"), find(app, "calc.reestimate")
    assert text_of(b).startswith("3 件を実行") and text_of(est) == "見積もる"
    click(app, est)
    qtbot.waitUntil(lambda: text_of(est) == "見積もり直す", timeout=5000)
    assert text_of(b).startswith("3 件を実行") and "並列数 2" in text_of(b)   # 偽の曲線は本数に比例。上限 workers=2


def test_slider_recomputes_without_trial(three_estimated, runners):
    app = three_estimated
    before = total_min(app)
    assert before > 0
    set_text(app, find(app, "calc.coresField"), "1")
    assert total_min(app) != before and estimate_calls(runners) == 1
    assert all(app.backend.ws.calcs[i].threads == 1 for i in app.backend.selection)   # 並列数はバッチの値
    assert find(app, "calc.cores").property("value") == 1


def test_cores_note_and_concurrency_line(three_estimated):
    app = three_estimated
    assert "並列数" in texts(find(app, "calcView")) and "分割実行" in texts(find(app, "calcView"))
    set_text(app, find(app, "calc.coresField"), str(app.backend.physicalCores + 1))
    assert "物理コア数を超えると伸びは小さくなります" in texts(find(app, "calcView"))


def test_timeline_end_is_the_finish_time(three_estimated):
    """帯の右端の終了予定は、上の「終了予定」・表の合計と同じ時刻（分に丸めた所要の和から出さない）。"""
    app = three_estimated
    fin = find(app, "calc.finishAt").property("value")
    assert fin and fin != "—"
    assert f"終了予定 {fin}" in texts(find(app, "calc.timeline"))


def test_mixed_ions_edit(three_calcs_selected):
    app, b = three_calcs_selected, three_calcs_selected.backend
    assert shown(find(app, "calc.ions")) == "混在"
    set_text(app, find(app, "calc.ions"), "50000")
    assert n_of(b) == [50000] * 3
    key(app, "Ctrl+Z")
    assert n_of(b) != [50000] * 3


def test_split_disabled_for_other_modes(one_calc):
    app = one_calc
    assert find(app, "calc.split").property("enabled")
    click(app, find(app, "calc.mode.3"))                           # 表面スパッタリング
    assert next(iter(app.backend.ws.calcs.values())).calc == 3
    assert not find(app, "calc.split").property("enabled") and find(app, "calc.splitReason").isVisible()
    assert "K-P quick と Full cascade のときだけ分割できます" in text_of(find(app, "calc.splitReason"))
    click(app, find(app, "calc.mode.4"))                           # TRIM.DAT が要るモードは選べない
    assert next(iter(app.backend.ws.calcs.values())).calc == 3
    assert "未対応" in text_of(find(app, "calc.mode.4.reason"))


def test_mode_options_are_named(one_calc):
    import re
    from srim_studio.app.qmlcheck import walk
    app = one_calc
    labels = [str(it.property("text")) for it in walk(find(app, "calc.modeList")) if it.inherits("QQuickText")]
    labels = [t for t in labels if t.strip()]
    assert labels and not any(re.fullmatch(r"\s*\d+\s*(番)?\s*", t) for t in labels)
    for code in (1, 2, 3):
        assert find(app, f"calc.mode.{code}").isVisible()
    click(app, find(app, "calc.mode.2"))
    assert next(iter(app.backend.ws.calcs.values())).calc == 2


def test_collision_warning(one_calc):
    app = one_calc
    open_section(app, "calc.diskSection")
    assert not find(app, "calc.disk.warning").isVisible()
    scroll_to(app, find(app, "calc.disk.4"))                # モードの一覧の分だけ下にある
    click(app, find(app, "calc.disk.4"))
    assert "非常に大きく" in text_of(find(app, "calc.disk.warning")) and find(app, "calc.disk.warning").isVisible()
    assert next(iter(app.backend.ws.calcs.values())).disk[4] > 0


def test_duplicate_past_row(done_calc_928):
    app = done_calc_928
    assert primary(app) == "複製して新しく作る"
    key(app, "Ctrl+D")
    assert focused_name(app) == "calc.ions"
    assert "から複製しました" in app.backend.notice["text"]
    assert "9/28" in text_of(find(app, "calc.origin"))
    assert primary(app).startswith("実行") and text_of(find(app, "calc.reestimate")) == "見積もる"


def test_origin_click_moves_to_source(done_calc_928):
    app, b = done_calc_928, done_calc_928.backend
    src = b.selection[0]
    key(app, "Ctrl+D")
    assert b.selection[0] != src
    click(app, find(app, "calc.origin"))
    assert b.selection == [src]


def test_run_shows_status_and_finishes(three_estimated, qtbot):
    app = three_estimated
    click(app, find(app, "calc.primary"))
    qtbot.waitUntil(lambda: find(app, "statusCancel").isVisible(), timeout=3000)
    assert not find(app, "calc.primary").isVisible()
    qtbot.waitUntil(lambda: primary(app) == "結果を見る", timeout=10_000)
    assert find(app, "calc.primary").isVisible()
    click(app, find(app, "calc.primary"))
    assert app.backend.currentKind == "result"


def test_running_fields_are_locked(three_estimated, qtbot):
    app = three_estimated
    click(app, find(app, "calc.primary"))
    qtbot.waitUntil(lambda: find(app, "statusCancel").isVisible(), timeout=3000)
    assert "実行中は変えられません" in texts(find(app, "inspector"))
    assert find(app, "calc.ions").property("readOnly")
    assert not find(app, "calc.split").property("enabled")


def test_failed_and_cancelled_button_text(app_window, runners):
    b = app_window.backend
    ids = make_calcs(b, ["SiO2"], [1000])
    c = b.ws.calcs[ids[0]]
    c.state, c.error = "failed", "x"
    b._refresh()
    process()
    assert primary(app_window) == "もう一度実行"
    c.state = "cancelled"
    b._refresh()
    process()
    assert primary(app_window) == "最初から実行"


def test_preview_panel_after_estimate(three_calcs_selected, runners, qtbot):
    app, b = three_calcs_selected, three_calcs_selected.backend
    runners.kw["preview_ok"] = lambda i: i != 1       # 2 番目の計算は標的を突き抜ける
    assert not find_all(app, "calc.preview.verdict.0")
    estimate_all(app, qtbot)
    assert find(app, "calc.preview.verdict.0").isVisible()
    assert "十分" not in text_of(find(app, "calc.preview.verdict.0"))
    pv = b.run.previewFor(b.selection[0])
    assert pv["ok"] and len(pv["paths"]) == 6 and pv["verdict"] == text_of(find(app, "calc.preview.verdict.0"))
    assert not find(app, "calc.preview.fix.0").isVisible()
    assert find(app, "calc.preview.fix.1").isVisible()
    assert "標的を厚くする" in text_of(find(app, "calc.preview.fix.1"))
    assert find(app, "calc.preview.canvas.0").isVisible()


def test_preview_fix_link_focuses_thickness(three_calcs_selected, runners, qtbot):
    app, b = three_calcs_selected, three_calcs_selected.backend
    runners.kw["preview_ok"] = lambda i: i != 1
    estimate_all(app, qtbot)
    cid = b.selection[1]
    scroll_to(app, find(app, "calc.preview.fix.1"))
    click(app, find(app, "calc.preview.fix.1"))
    process(100)
    assert b.currentKind == "material" and b.selection == [b.ws.calcs[cid].material_id]
    assert focused_name(app) == "material.width.0"


def test_preview_is_dropped_when_material_changes(three_estimated):
    app, b = three_estimated, three_estimated.backend
    cid = b.selection[0]
    assert b.run.previewFor(cid)
    mid = b.ws.calcs[cid].material_id
    assert b.edit("material", [mid], "layer0.width_um", 9.5) == ""
    assert b.run.previewFor(cid) == {}


def test_glyphs_light_and_dark(three_estimated):
    app = three_estimated
    for mode in ("light", "dark"):
        app.backend.themeMode = mode
        process(100)
        assert missing_glyphs(app.root) == []


@pytest.fixture
def app_window_real(open_app, qapp, tmp_path, srim_dir, monkeypatch):
    from srim_studio.app.backend import Backend
    from srim_studio.core.config import Config
    from srim_studio.core.workspace import Workspace
    monkeypatch.delenv("SRIM_STUDIO_SRIM_DIR", raising=False)
    ws = Workspace(tmp_path / "ws" / "workspace.json")
    ws.seed()
    cfg = Config(srim_dir=str(srim_dir), work_dir=str(tmp_path / "work"), out_dir=str(tmp_path / "out"), workers=2)
    b = Backend(ws, cfg)
    app = open_app(b)
    yield app
    b.run.shutdown(timeout=30)


@pytest.mark.srim
def test_real_ui_flow(app_window_real, qtbot):   # SiO2 ＋ 3 MeV Si、200 個。計算は Backend で作り、あとは画面のボタンで
    app, b = app_window_real, app_window_real.backend
    make_calcs(b, ["SiO2"], [200])
    process()
    click(app, find(app, "calc.reestimate"))
    qtbot.waitUntil(lambda: text_of(find(app, "calc.reestimate")) == "見積もり直す", timeout=180_000)
    close_estimate_dialog(app)                         # 終わった見積もりの窓を閉じる（R41）
    assert find(app, "calc.preview.verdict.0").isVisible()
    click(app, find(app, "calc.primary"))            # 実行（履歴に 1 行残る）
    qtbot.waitUntil(lambda: primary(app) == "結果を見る", timeout=300_000)
    click(app, find(app, "calc.primary"))
    assert b.currentKind == "result" and b.analysis.valid


def test_run_tick_does_not_recreate_preview_panels(three_estimated, qtbot):
    app, b = three_estimated, three_estimated.backend
    cv = find(app, "calc.preview.canvas.0")
    cv.setProperty("marker", 7)                       # 作り直されたら消える
    fetched = b.run.preview_fetches
    b._refresh()                                      # 実行中の 500 ms ごとの更新と同じ（inspectorChanged）
    process(100)
    assert find(app, "calc.preview.canvas.0").property("marker") == 7
    assert b.run.preview_fetches == fetched           # 図の元データを取り直してもいない
    click(app, find(app, "calc.primary"))
    qtbot.waitUntil(lambda: find(app, "statusCancel").isVisible(), timeout=3000)
    process(1200)                                      # 実行中の tick を何度か受ける
    assert find(app, "calc.preview.canvas.0").property("marker") == 7


def test_preview_entries_purged_when_calc_deleted(three_estimated):
    b = three_estimated.backend
    cid = b.selection[0]
    assert cid in b.run._previews
    assert b.remove("calc", [cid]) == ""
    assert cid not in b.run._previews


def test_finished_without_result_offers_duplicate(three_estimated, qtbot):
    """結果のフォルダが無い完了のバッチ：押せない「結果を見る」（行き止まり）ではなく、複製を主ボタンに（修正点 30）。"""
    app, b = three_estimated, three_estimated.backend
    for i in b.selection:
        b.ws.calcs[i].state = "done"
        b.ws.calcs[i].result_dir = None
    b._refresh()
    process()
    assert primary(app) == "複製して新しく作る" and find(app, "calc.primary").property("enabled")
    assert text_of(find(app, "actionBar.note")) == "結果のフォルダが見つかりません"
    assert not find(app, "calc.duplicate").isVisible()


def test_duplicate_from_result_row(app_window, runners, make_result_dir, qtbot, tmp_path):
    from pathlib import Path
    b = app_window.backend
    make_result_dir(Path(b._cfg.out_dir), "20240928_SiO2_Si_3MeV")
    with qtbot.waitSignal(b.resultsRefreshed, timeout=10_000):
        b.refreshResults()
    b.currentKind = "result"
    rid = next(iter(b._results))
    b.select("result", rid, "single")
    process()
    before = set(b.ws.calcs)
    key(app_window, "Ctrl+D")
    assert b.currentKind == "calc" and len(set(b.ws.calcs) - before) == 1
    assert focused_name(app_window) == "calc.ions"
    assert "から複製しました" in b.notice["text"]
