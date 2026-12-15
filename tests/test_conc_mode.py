"""並列数の 2 つのモード（2026-12-15 本人の決定）：おまかせ（このPCのおすすめ。既定）と手動（ちょうどその本数）。
分割の絵の本数と、実際に同時に走る TRIM の本数はいつも同じ。バッチの threads が 0 ならおまかせ、1 以上なら手動。"""
from __future__ import annotations

import json
import time
from dataclasses import replace

import pytest
from test_calc_advice import ENTRY
from test_scheduler import _FakeTrim, _fake_run_env, job
from test_ui_calc import runners  # noqa: F401
from test_ui_material import mid_of
from test_ui_shell import app_window, find, no_qt_messages, open_app, process, set_text, text_of  # noqa: F401

from srim_studio.core import scheduler
from srim_studio.core.batch import to_job
from srim_studio.core.config import config_dir
from srim_studio.core.scheduler import (Runner, advise_conc, choose_conc, effective_conc, resolve_conc, speed_key,
                                        _curve)


class _SlowTrim(_FakeTrim):
    """1 本 0.3 秒の偽の TRIM（同時に走る本数の山を確実に数えるため）。"""

    def poll(self):
        if time.perf_counter() - self._t < 0.3:
            return None
        with _FakeTrim.lock:
            if not getattr(self, "_done", False):
                _FakeTrim.active -= 1
                self._done = True
        return 0


def _env(tmp_path, monkeypatch, speeds):
    p = _fake_run_env(tmp_path, monkeypatch, speeds)
    monkeypatch.setattr(scheduler, "TrimRun", _SlowTrim)
    return p


def _peak() -> int:
    """同時に走った TRIM の本数の最大（starts は起動の直前に走っていた本数）。"""
    return max(a for _, a in _FakeTrim.starts) + 1


def _run(r: Runner, jobs) -> None:
    r.start(jobs)
    r.wait(60)
    assert r.status()["state"] == "done"


# ---- スケジューラ：手動はちょうど N 本、おまかせは所要が一番短い本数 ----

def test_manual_runs_exactly_n_even_when_trials_prefer_fewer(tmp_path, monkeypatch):
    j = replace(job("M", 2400), threads=6)
    curve = {"1": 100.0, "2": 180.0, "3": 170.0}         # 試し撃ちでは 2 本が一番速い（3 本で止める規則に当たる）
    entry = {"sec_per_ion": 0.01, "overhead_sec": 0.0, "curve": curve}
    assert choose_conc(_curve(entry)) == 2 and effective_conc(entry, 1, 6)[0] == 2   # 前はここで黙って 2 本に減らしていた
    p = _env(tmp_path, monkeypatch, {speed_key(j.inp): entry})
    r = Runner(tmp_path, tmp_path / "w", tmp_path / "o", 8, speeds_path=p)
    _run(r, [j])
    chunks = r.chunks("M")
    assert _peak() == 6 and len(chunks) % 6 == 0 and r.status()["jobs"][0]["conc"] == 6


def test_manual_runs_exactly_n_without_speeds(tmp_path, monkeypatch):
    j = replace(job("N", 90), threads=3)
    p = _env(tmp_path, monkeypatch, {})
    r = Runner(tmp_path, tmp_path / "w", tmp_path / "o", 8, speeds_path=p)
    _run(r, [j])
    assert _peak() == 3 and len(r.chunks("N")) % 3 == 0


def test_manual_above_runner_limit_is_not_clipped(tmp_path, monkeypatch):
    """手動の本数は Runner の上限（設定の並列数）より多くても、そのまま走る（アプリは上限をその本数に上げて作る）。"""
    j = replace(job("H", 50), threads=5)
    p = _env(tmp_path, monkeypatch, {})
    r = Runner(tmp_path, tmp_path / "w", tmp_path / "o", 2, speeds_path=p)
    _run(r, [j])
    assert _peak() == 5 and len(r.chunks("H")) % 5 == 0


def _auto_size() -> tuple[int, int]:
    """おすすめ（所要が一番短い本数）と、試し撃ちで総スループットが一番高い本数が違う大きさ。"""
    for n in (1000, 2000, 3000, 5000, 8000):
        best = advise_conc(job("A", n), ENTRY, 16)["best"]
        if 1 < best < choose_conc(_curve(ENTRY)):
            return n, best
    raise AssertionError("おすすめと一番速い本数が分かれる大きさが無い")


def test_auto_runs_the_predicted_best(tmp_path, monkeypatch):
    n, best = _auto_size()
    j = job("A", n)                                              # threads 0 ＝ おまかせ
    assert resolve_conc(j, ENTRY, 16)[0] == best
    p = _env(tmp_path, monkeypatch, {speed_key(j.inp): ENTRY})
    r = Runner(tmp_path, tmp_path / "w", tmp_path / "o", 16, speeds_path=p)
    _run(r, [j])
    assert _peak() == best and len(r.chunks("A")) % best == 0 and r.status()["jobs"][0]["conc"] == best


def test_auto_without_curve_uses_the_default_for_drawing_and_run():
    """曲線が無い・初期値の本数まで測り切っていない：おまかせは calc ごとの初期値（絵と実行で同じ）。"""
    kp, fc = job("K", 3000), job("F", 3000, calc=2)
    only_trial = {"sec_per_ion": 0.003, "overhead_sec": 1.0}
    cut = {**only_trial, "curve": {"1": 300.0, "2": 590.0}}          # FC の初期値 4 本まで測っていない
    assert resolve_conc(kp, only_trial, 16)[0] == 2 and resolve_conc(fc, only_trial, 16)[0] == 4
    assert resolve_conc(fc, cut, 16)[0] == 4 and advise_conc(fc, cut, 16) is None
    assert resolve_conc(kp, None, 1)[0] == 1                         # 上限 1 なら 1 本


def test_manual_off_the_ladder_has_a_speed():
    """手動で測っていない本数（5・24）でも所要が出る（測った点の間は直線、上は頭打ち）。"""
    from srim_studio.core.eta import job_seconds
    j = job("X", 30000)
    key = speed_key(j.inp)
    s4, s5, s6 = (job_seconds(replace(j, threads=t), {key: ENTRY}, 16) for t in (4, 5, 6))
    assert s4 > s5 > s6
    s16, s24 = (job_seconds(replace(j, threads=t), {key: ENTRY}, 16) for t in (16, 24))
    assert s24 is not None and s24 >= s16 * 0.95       # 測った一番多い本数より上は速くならない


# ---- アプリ：絵の本数 ＝ 実際の実行の本数（本物の Runner と偽の TRIM）----

def _calc(b, n):
    cid = b.createCalcs([mid_of(b, "SiO2")], [next(iter(b.ws.beams))])[0]
    b.edit("calc", [cid], "n_ions", str(n))
    return cid


def _key(b, cid):
    return speed_key(to_job(b.run._specs([b.ws.calcs[cid]])[0], b._atomdata).inp)


@pytest.mark.parametrize("threads", [0, 5])
def test_drawing_equals_real_run(backend_fake, qtbot, tmp_path, monkeypatch, threads):
    b = backend_fake
    b._cfg.workers, b._cfg.no_draw = 16, False
    n, best = _auto_size()
    cid = _calc(b, n)
    _env(tmp_path, monkeypatch, {})
    config_dir().mkdir(parents=True, exist_ok=True)
    (config_dir() / "speeds.json").write_text(json.dumps({_key(b, cid): ENTRY}), encoding="utf-8")
    b._speeds_cache = None
    made = []

    def factory(*a, **k):
        made.append(Runner(*a, **k))
        return made[-1]
    b._runner_factory = factory
    b.seq.setThreads([cid], threads)
    plan = b.run.lanePlan(cid)
    view = plan["view"]
    assert plan["auto"] is (threads == 0) and view["lanes"] == (best if threads == 0 else 5)
    assert b.run.conc_of(b.ws.calcs[cid])["conc"] == view["lanes"] == b.inspector["threads"]
    assert b.seq.runBatches([cid]) == ""
    qtbot.waitUntil(lambda: b.ws.calcs[cid].state == "done", timeout=30000)
    r = made[-1]
    rec = r._recs[0]
    assert _peak() == view["lanes"] == rec.conc
    assert len(rec.chunks) == view["chunks"] and [c.n_ions for c in rec.chunks] == plan["chunkIons"]
    assert b.ws.calcs[cid].snapshot["threads"] == view["lanes"]       # 結果の写しには実際に走った本数
    assert b.ws.calcs[cid].threads == threads                         # モードはそのまま


# ---- 画面：スイッチ・スライダー・絵・ボタンの数がそろう ----

def test_ui_auto_and_manual(app_window, runners):
    app, b = app_window, app_window.backend
    b._cfg.workers = 16
    n, best = _auto_size()
    cid = _calc(b, n)
    b.step = 2
    b.select("calc", cid, "single")
    process(300)
    tog, sc = find(app, "calc.concAuto"), find(app, "calc.lanes")
    assert tog.property("checked") is True                            # 新しいバッチはおまかせ
    assert "見積もり" in text_of(find(app, "calc.concNote"))          # まだ測っていない：見積もりで決める
    assert b.run.lanePlan(cid)["undecided"] is True and sc.property("undecided") is True
    assert "（並列数" not in text_of(find(app, "calc.primary"))
    key = _key(b, cid)
    b._speeds = lambda: {key: ENTRY}
    b._refresh()
    process(500)
    assert sc.property("n") == pytest.approx(best) and find(app, "calc.cores").property("value") == best
    assert f"{best} 本" in text_of(find(app, "calc.concNote")) and f"並列数 {best}" in text_of(find(app, "calc.primary"))
    assert find(app, "calc.advice.applied").isVisible()                # おまかせ＝おすすめどおり
    set_text(app, find(app, "calc.coresField"), "7")                  # 数を入れると手動
    process(500)
    assert b.ws.calcs[cid].threads == 7 and tog.property("checked") is False
    assert sc.property("n") == pytest.approx(7) and "7 本" in text_of(find(app, "calc.concNote"))
    assert find(app, "calc.advice.apply").isVisible() and f"{best} 本" in text_of(find(app, "calc.advice.apply"))
    from test_ui_shell import click
    click(app, find(app, "calc.advice.apply"))                        # おすすめにする ＝ おまかせに戻す
    process(500)
    assert b.ws.calcs[cid].threads == 0 and tog.property("checked") is True and sc.property("n") == pytest.approx(best)
    click(app, tog)                                                   # スイッチを切ると、いまの本数の手動
    process(300)
    assert b.ws.calcs[cid].threads == best and tog.property("checked") is False


def _has(app, name) -> bool:
    from srim_studio.app.qmlcheck import walk
    return any(it.objectName() == name for it in walk(app.root))


def test_ui_no_discrepancy_note(app_window):
    """「実行は N 本ずつ（見積もりで一番速かった本数）」の一言は無くなった（絵と実行が同じなので）。"""
    assert not _has(app_window, "calc.concurrency")


# ---- 保存とシーケンス ----

def test_mode_persists_per_batch(backend_fake):
    from srim_studio.core.workspace import Workspace
    b = backend_fake
    a, m = _calc(b, 3000), _calc(b, 3000)
    b.seq.setThreads([m], 6)
    b._save()
    ws = Workspace(b.ws.path)
    assert ws.load() is None
    assert ws.calcs[a].threads == 0 and ws.calcs[m].threads == 6
    raw = json.loads(b.ws.path.read_text(encoding="utf-8"))
    raw["calcs"][a].pop("threads")                                   # 古い版の保存：鍵が無ければおまかせ
    b.ws.path.write_text(json.dumps(raw), encoding="utf-8")
    ws2 = Workspace(b.ws.path)
    assert ws2.load() is None and ws2.calcs[a].threads == 0
    ca, cm = b.run.conc_of(b.ws.calcs[a]), b.run.conc_of(b.ws.calcs[m])
    assert ca["auto"] is True and (cm["conc"], cm["auto"], cm["basis"]) == (6, False, "manual")


def test_sequence_honours_each_batch_mode(backend_fake, qtbot):
    from fakes import FakeRunner
    b = backend_fake
    b._cfg.workers = 16
    n, best = _auto_size()
    a, m = _calc(b, n), _calc(b, n)
    b.seq.setThreads([m], 3)
    key = _key(b, a)
    b._speeds = lambda: {key: ENTRY}
    started = []
    real = FakeRunner.start

    def spy(self, jobs):
        started.append([(j.name, j.threads, self.workers) for j in jobs])
        return real(self, jobs)
    FakeRunner.start = spy
    try:
        b.seq.addToSequence([a, m])
        assert b.seq.runAll() == ""
        qtbot.waitUntil(lambda: all(b.ws.calcs[i].state == "done" for i in (a, m)), timeout=15000)
    finally:
        FakeRunner.start = real
    assert [s[0][1] for s in started] == [best, 3]
    assert all(w >= t for s in started for _, t, w in s)              # Runner の上限は走らせる本数以上
    assert b.ws.calcs[a].threads == 0 and b.ws.calcs[m].threads == 3


def test_after_cancel_drawing_follows_the_new_count(backend_fake, qtbot, tmp_path, monkeypatch):
    """中止のあと並列数を変えたら、絵は前の実行のチャンクではなく新しい本数で分け直し、次の実行もその本数（本物の Runner）。"""
    b = backend_fake
    b._cfg.workers, b._cfg.no_draw = 16, False
    n, best = _auto_size()
    cid = _calc(b, n)
    _env(tmp_path, monkeypatch, {})
    config_dir().mkdir(parents=True, exist_ok=True)
    (config_dir() / "speeds.json").write_text(json.dumps({_key(b, cid): ENTRY}), encoding="utf-8")
    b._speeds_cache = None
    made = []

    def factory(*a, **k):
        made.append(Runner(*a, **k))
        return made[-1]
    b._runner_factory = factory
    assert b.seq.runBatches([cid]) == ""
    qtbot.waitUntil(lambda: _FakeTrim.active > 0, timeout=10000)
    b.run.cancel()
    qtbot.waitUntil(lambda: b.ws.calcs[cid].state == "cancelled" and b.run.state == "idle", timeout=10000)
    b.seq.setThreads([cid], 7)
    plan = b.run.lanePlan(cid)
    fresh = scheduler.plan_chunks(replace(job("x", n), threads=7), 7, scheduler.conc_speed(ENTRY, 7)[1], 1)
    assert plan["view"]["lanes"] == 7 and plan["chunkIons"] == [c.n_ions for c in fresh] and plan["jobState"] == "cancelled"
    _FakeTrim.active, _FakeTrim.starts = 0, []
    assert b.seq.runBatches([cid]) == ""
    qtbot.waitUntil(lambda: b.ws.calcs[cid].state == "done", timeout=30000)
    assert _peak() == 7 and made[-1]._recs[0].conc == 7 and len(made[-1]._recs[0].chunks) == plan["view"]["chunks"]


def test_auto_without_speeds_estimates_then_tells_and_runs_that_count(backend_fake, qtbot):
    """おまかせでまだ速さが無い：「実行」は先に見積もり、決まった本数を知らせ、その本数で走らせて写しに残す。"""
    from fakes import FakeRunner
    b = backend_fake
    b._cfg.workers = 16
    cid = _calc(b, 30000)
    assert b.run.lanePlan(cid)["undecided"] is True
    notes, started = [], []
    real_notify, real_start = b._notify, FakeRunner.start

    def notify(text, *a, **k):
        notes.append(text)
        return real_notify(text, *a, **k)

    def spy(self, jobs):
        started.extend(j.threads for j in jobs)
        return real_start(self, jobs)
    b._notify = notify
    FakeRunner.start = spy
    try:
        assert b.seq.runBatches([cid]) == ""
        qtbot.waitUntil(lambda: b.ws.calcs[cid].state == "done", timeout=15000)
    finally:
        FakeRunner.start = real_start
    expected = b.run.conc_of(b.ws.calcs[cid])["conc"]
    told = [t for t in notes if "おまかせの並列数は" in t]
    assert started == [expected] and expected > 1
    assert told and f"おまかせの並列数は {expected} 本です" in told[0]
    assert b.ws.calcs[cid].snapshot["threads"] == expected and b.ws.calcs[cid].threads == 0
