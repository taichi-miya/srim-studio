"""結果を読む・開く（指摘 1-9「分析を開くと何も出ない」・3-1「取り込んだ結果を選べない」）。

- 起動（main.run）で出力先と取り込んだフォルダを読む。読まないと、起動し直したあと履歴のバッチも取り込んだ結果も開けない。
- 起動時の読み込みが練習に入ったあとに終わっても、例題の結果を本人の結果で上書きしない（本人の方は預かりに入る）。
- 分析で何も選んでいないときは、空のカードではなく、次にすることを出す。「結果を見る」は最新の結果を開く。
- チュートリアルで左のペインを閉じていても、取り込んだ例題を押せる（段の準備で開く）。
"""
from __future__ import annotations

import types

import pytest
from fakes import FakeRunner  # noqa: F401
from test_ui_shell import app_window, click, find, open_app, process  # noqa: F401
from tutorial_helpers import until

from srim_studio.app.qmlcheck import walk


@pytest.fixture(autouse=True)
def no_qt_messages(qml_env):
    yield
    assert qml_env.messages == []


def test_run_scans_results_at_startup(monkeypatch):
    from srim_studio.app import main as mmod
    calls = []

    class FakeBackend:
        def refreshResults(self):
            calls.append("scan")

        def shutdown(self):
            pass

    class FakeApp:
        aboutToQuit = types.SimpleNamespace(connect=lambda f: None)

        def setApplicationName(self, n):
            pass

        def setWindowIcon(self, icon):
            calls.append("icon")

        def exec(self):
            calls.append("exec")
            return 0

    fake_app = FakeApp()
    monkeypatch.setattr(mmod, "QApplication", types.SimpleNamespace(instance=lambda: fake_app))
    monkeypatch.setattr(mmod, "Backend", FakeBackend)
    monkeypatch.setattr(mmod, "build_engine", lambda b: types.SimpleNamespace(rootObjects=lambda: [object()]))
    monkeypatch.setattr(mmod, "load_fonts", lambda: None)
    assert mmod.run() == 0
    assert calls == ["icon", "scan", "exec"]


def test_history_batch_opens_after_scan(backend_fake, tmp_path, make_result_dir, qtbot):
    """起動し直した作業：計算の結果フォルダは、読み込むまで履歴のバッチから開けない（resultId が空）。読めば開ける。"""
    from srim_studio.core.workspace import CalcObj
    b = backend_fake
    folder = make_result_dir(tmp_path / "out", "20240928_SiO2_Si_3MeV")
    mid, bid = next(iter(b.ws.materials)), next(iter(b.ws.beams))
    b.ws.calcs["c-old"] = CalcObj("c-old", mid, bid, state="done", result_dir=str(folder))
    assert b._results == {}
    with qtbot.waitSignal(b.resultsRefreshed, timeout=10_000):
        b.refreshResults()
    assert len(b._results) == 1 and b.resultCount == 1
    b.openLatestResult()
    assert b.mode == "analysis" and b.analysis.valid


def test_stale_scan_does_not_replace_practice_results(qapp, tmp_path, monkeypatch, make_result_dir):
    import conftest
    from tutorial_helpers import atom_tutorial
    b = conftest._build_backend(tmp_path, monkeypatch, atom_tutorial(), "")
    try:
        own = make_result_dir(tmp_path / "out", "20240928_SiO2_Si_3MeV")
        b.refreshResults()                      # 起動時の読み込み（まだ終わっていない）
        assert b.tour.start("4") == ""          # 終わる前に練習に入る
        until(lambda: len(b._practice["results"]) == 1, 10_000)
        ex = b.tour.result_ids()["A.kp"]
        assert ex in b._results and len([r for r in b._results if "example" not in r]) == 0
        b.mode = "analysis"
        assert {r["id"] for r in b.seq.looseResults} >= {ex}
        b.openResult(ex, 0)
        assert b.analysis.valid
        b.tour.suspend()
        assert list(b._results) and all("example" not in r for r in b._results)
        assert b._results[next(iter(b._results))].path == own
    finally:
        b.run.shutdown(timeout=3)


def test_newer_scan_wins(backend, tmp_path, make_result_dir, qtbot):
    b = backend
    b.refreshResults()
    make_result_dir(tmp_path / "out", "20240928_SiO2_Si_3MeV")
    with qtbot.waitSignal(b.resultsRefreshed, timeout=10_000):
        b.refreshResults()
    process(200)
    assert len(b._results) == 1


def test_loose_subtitle_tells_examples_apart(qapp, tmp_path, monkeypatch):
    import conftest
    from tutorial_helpers import atom_tutorial
    b = conftest._build_backend(tmp_path, monkeypatch, atom_tutorial(), "")
    try:
        assert b.tour.start("4") == ""
        b.mode = "analysis"
        subs = {r["id"]: r["subtitle"] for r in b.seq.looseResults}
        ids = b.tour.result_ids()
        assert "K-P quick" in subs[ids["A.kp"]] and "Full cascade" in subs[ids["A.fc"]]
        assert subs[ids["A.kp"]] != subs[ids["A.fc"]]
    finally:
        b.tour.suspend()
        b.run.shutdown(timeout=3)


# ---- 画面 ----

def _visible(app, name):
    it = next((x for x in walk(app.root) if x.objectName() == name), None)
    return it is not None and it.isVisible()


def test_empty_analysis_without_results_says_what_to_do(app_window):
    app = app_window
    app.backend.mode = "analysis"
    process(200)
    assert find(app, "result.emptyTitle").property("text") == "まだ結果がありません"
    assert _visible(app, "result.loadFolder") and _visible(app, "result.toSetup")
    assert not _visible(app, "result.openLatest")
    assert _visible(app, "result.inspectorEmpty")


def test_empty_analysis_with_results_opens_latest(app_window, tmp_path, make_result_dir, qtbot):
    app = app_window
    b = app.backend
    make_result_dir(tmp_path / "out", "20240928_SiO2_Si_3MeV")
    with qtbot.waitSignal(b.resultsRefreshed, timeout=10_000):
        b.refreshResults()
    b.mode = "analysis"
    process(200)
    assert find(app, "result.emptyTitle").property("text") == "分析する結果を選んでください"
    assert "取り込んだ結果" in find(app, "result.empty").property("text")
    click(app, find(app, "result.openLatest"))
    process(200)
    assert b.analysis.valid and not _visible(app, "result.emptyState")


def test_empty_analysis_offers_to_open_collapsed_list(app_window, tmp_path, make_result_dir, qtbot):
    app = app_window
    b = app.backend
    make_result_dir(tmp_path / "out", "20240928_SiO2_Si_3MeV")
    with qtbot.waitSignal(b.resultsRefreshed, timeout=10_000):
        b.refreshResults()
    b.leftCollapsed = True
    b.mode = "analysis"
    process(200)
    assert "Ctrl+B" in find(app, "result.emptySteps").property("text")
    click(app, find(app, "result.showList"))
    assert b.leftCollapsed is False


def test_imported_result_row_opens_by_click(app_window, tmp_path, make_result_dir, qtbot):
    """取り込んだフォルダ（どの計算にもつながらない結果）は、左の「取り込んだ結果」を押せば開く。"""
    app = app_window
    b = app.backend
    make_result_dir(tmp_path / "imported", "old_srim_run")
    b.ws.result_dirs.append(str(tmp_path / "imported"))
    with qtbot.waitSignal(b.resultsRefreshed, timeout=10_000):
        b.refreshResults()
    b.mode = "analysis"
    process(200)
    rid = b.seq.looseResults[0]["id"]
    click(app, find(app, "looseResult." + rid))
    process(200)
    assert b.selection == [rid] and b.analysis.valid


def test_tour_opens_collapsed_history_for_example(app_window):
    """チュートリアルの段 4-1（SRIM なし：例題 A を開く）：左のペインを閉じていても、段に入ると開き、例題 A を押して開ける。"""
    app = app_window
    b = app.backend
    b.leftCollapsed = True
    assert b.tour.start("4") == ""
    b.tour.begin()
    process(200)
    assert b.leftCollapsed is False
    b.mode = "analysis"
    process(400)
    rid = b.tour.result_ids()["A.kp"]
    ov = find(app, "tourOverlay")
    from PySide6.QtCore import QMetaObject
    QMetaObject.invokeMethod(ov, "refresh")
    process(100)
    click(app, find(app, "looseResult." + rid))
    process(200)
    assert b.selection == [rid] and b.analysis.valid
    b.tour.suspend()


def test_notice_show_result_opens_the_finished_run(app_window, qtbot):
    """実行が終わった知らせの「結果を見る」は、分析に切り替えるだけでなく、終わった結果を開く。"""
    from test_ui_calc import make_calcs
    app = app_window
    b = app.backend
    ids = make_calcs(b, ["SiO2"], [1000])
    b.seq.runBatches(ids)
    qtbot.waitUntil(lambda: b.ws.calcs[ids[0]].state == "done" and b.notice["action"] == "open_result", timeout=20_000)
    process(100)
    note = find(app, "notice")
    assert note.isVisible()
    click(app, note)
    process(200)
    from pathlib import Path
    import os
    want = os.path.normcase(str(Path(b.ws.calcs[ids[0]].result_dir).absolute()))
    assert b.mode == "analysis" and b.selection == [want] and b.analysis.valid


def test_latest_skips_degrader_type_folders(backend_fake, tmp_path, make_result_dir, qtbot):
    """ディグレーダーの束（combined と type_*）：「結果を見る」は合成を開く（作った時刻が同じでも type_* を選ばない）。"""
    from srim_studio.core.workspace import CalcObj
    b = backend_fake
    bundle = tmp_path / "bundle"
    for n in ("combined", "type_1", "type_2"):
        make_result_dir(bundle, n)
    b.ws.result_dirs.append(str(bundle))
    mid, bid = next(iter(b.ws.materials)), next(iter(b.ws.beams))
    b.ws.calcs["c-dg"] = CalcObj("c-dg", mid, bid, state="done", result_dir=str(bundle / "combined"))
    with qtbot.waitSignal(b.resultsRefreshed, timeout=10_000):
        b.refreshResults()
    assert b.latestResult["id"].endswith("combined")


def test_reveal_switches_to_analysis_and_opens_list(app_window):
    app = app_window
    b = app.backend
    assert b.tour.start("4") == ""
    b.tour.begin()                                   # 段 4-1（SRIM なし：例題 A を開く）
    b.leftCollapsed = True
    assert b.mode == "setup"
    b.tour.reveal()
    process(100)
    assert b.mode == "analysis" and b.leftCollapsed is False
    b.tour.suspend()


def test_hidden_example_comes_back_for_its_step(app_window):
    """練習中に例題 A を「一覧から外す」と取り込んだ結果から消え、例題 A を開く段（4-1）を進められなかった。段に入り直すと戻る。"""
    b = app_window.backend
    assert b.tour.start("4") == ""
    b.tour.begin()
    b.mode = "analysis"
    rid = b.tour.result_ids()["A.kp"]
    b.openResult(rid, 0)
    b.runCommand("sel.delete")
    assert rid in b.ws.hidden_results and rid not in {r["id"] for r in b.seq.looseResults}
    b.tour.suspend()
    assert b.tour.start("4") == ""                  # 同じ段（4-1）から：準備で戻す
    b.tour.begin()
    b.mode = "analysis"
    process(100)
    assert rid not in b.ws.hidden_results and rid in {r["id"] for r in b.seq.looseResults}
    b.tour.suspend()


def test_tour_example_after_chapter3_run(open_app, tmp_path, monkeypatch, qtbot):  # noqa: F811
    """第 3 章で練習の計算を実行したあと（履歴に実行の行がある）でも、例題 A を開く段（4-3）で例題 A を押して開ける。"""
    import conftest
    from PySide6.QtCore import QMetaObject
    from test_tutorial_app import _fake_srim
    from tutorial_helpers import atom_tutorial
    b = conftest._build_backend(tmp_path, monkeypatch, atom_tutorial(), str(_fake_srim(tmp_path)))
    try:
        app = open_app(b)
        assert b.tour.start("3") == ""
        b.tour.begin()
        cid = b.tour._id("calc")
        assert b.edit("material", [b.tour._id("mat")], "layer0.width_um", "2") == ""
        b.seq.runBatches([cid])
        qtbot.waitUntil(lambda: b.ws.calcs[cid].state == "done", timeout=30_000)
        assert b.seq.history
        b.tour.suspend()
        assert b.tour.start("4") == ""
        b.tour.begin()
        b.tour._go(2)                                # 4-3：例題 A だけを開く
        b.mode = "analysis"
        process(400)
        QMetaObject.invokeMethod(find(app, "tourOverlay"), "refresh")
        process(100)
        rid = b.tour.result_ids()["A.kp"]
        click(app, find(app, "looseResult." + rid))
        process(200)
        assert b.selection == [rid] and b.analysis.valid
        b.tour.suspend()
    finally:
        b.run.shutdown(timeout=3)


def test_notice_open_folder_click_opens_folder(app_window, tmp_path):
    """書き出しの知らせを画面で押すと、付けたフォルダを開く（前は何も起きなかった）。"""
    app = app_window
    b = app.backend
    folder = tmp_path / "picked"
    folder.mkdir()
    b._notify("書き出しました（x.xlsx）", "success", "open_folder", str(folder))
    process(100)
    note = find(app, "notice")
    assert note.isVisible()
    b.opened.clear()
    click(app, note)
    process(100)
    from pathlib import Path
    assert [Path(p) for p in b.opened] == [folder]
