import json
import os
import shutil
import subprocess
import sys
import textwrap
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest

from srim_studio.core import scheduler
from srim_studio.core.merge import MergeError
from srim_studio.core.messages import render
from srim_studio.core.platform import powershell_exe
from srim_studio.core.scheduler import (Job, Runner, choose_conc, claim_job_dir, effective_conc, ema_update,
                                        eta_seconds, fit_speed, next_conc, plan_chunks, run_eta, speed_key)
from srim_studio.core.srimtxt import parse_table, read_total_ions
from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput
from srim_studio.core.worker import TrimRun

ROOT = Path(__file__).resolve().parents[1]


def _inp(n: int, calc: int = 1, seed: int = 0) -> TrimInput:
    si = TargetAtom("Si", 14, 28.0855, 1 / 3, 37.0, 2.0, 4.7)
    o = TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
    return TrimInput(Beam("Si", 14, 27.977, 3000.0), [Layer("SiO2", 30000.0, 2.65, [si, o])], n, calc=calc, seed=seed)


def job(name: str = "A", n: int = 100, calc: int = 1, split: bool = True, seed: int = 0) -> Job:
    return Job(name, name, _inp(n, calc, seed), split)


@pytest.fixture
def runners():
    """作った Runner を必ず止める（失敗したテストから TRIM.exe を漏らさない）。"""
    made = []

    def make(*a, **kw) -> Runner:
        r = Runner(*a, **kw)
        made.append(r)
        return r
    yield make
    for r in made:
        r.cancel()
        r.wait()


def _seed_of(trim_in: Path) -> int:
    return int(trim_in.read_text().splitlines()[4].split()[1])


# ---- 計画・見積もりの計算（TRIM を使わない） ----

def test_chunks_sum_and_unique_seeds():
    ch = plan_chunks(job(n=30000), workers=16, sec_per_ion=0.05, base_seed=100)
    assert sum(c.n_ions for c in ch) == 30000 and len({c.seed for c in ch}) == len(ch)
    assert len(ch) == 32 and all(1 <= c.seed <= 99999 for c in ch)   # 30000*0.05/60=25 → 16 本の 2 巡＝32


def test_chunks_multiple_of_concurrency_40k_case():
    # 受け入れ測定（docs/acceptance_20261211.md）：40,000 イオン・同時 16 本・608.8 ions/s → 以前は 18 チャンク
    ch = plan_chunks(job(n=40000), workers=16, sec_per_ion=16 / 608.8, base_seed=1)
    assert len(ch) == 16 and {c.n_ions for c in ch} == {2500}


@pytest.mark.parametrize("n,conc,spi,k", [
    (40000, 16, 16 / 608.8, 16), (10000, 16, 16 / 650.0, 16), (100000, 16, 16 / 600.0, 48),
    (40000, 2, 2 / 100.0, 14), (40000, 3, 0.03, 21), (5, 16, 0.01, 5), (20, 16, 0.01, 16),
    (1000, 1, 0.5, 8), (10 ** 6, 16, 1.0, 992), (1000, 16, None, 64)])
def test_chunk_count_is_multiple_of_conc(n, conc, spi, k):
    got = scheduler.chunk_count(n, conc, spi)
    assert got == k and got <= min(n, scheduler.MAX_CHUNKS)
    assert got % conc == 0 or got == n


def test_fewer_ions_than_workers():
    ch = plan_chunks(job(n=5), workers=16, sec_per_ion=None, base_seed=1)
    assert len(ch) == 5 and all(c.n_ions == 1 for c in ch)


def test_single_ion():
    assert [c.n_ions for c in plan_chunks(job(n=1), 16, None, 1)] == [1]


def test_no_split_for_other_modes():
    assert len(plan_chunks(job(n=1000, calc=3), 16, 0.1, 1)) == 1


def test_no_split_flag():
    ch = plan_chunks(job(n=1000, split=False), 16, 0.1, 7)
    assert [(c.n_ions, c.seed) for c in ch] == [(1000, 7)]


def test_seed_wraps():
    ch = plan_chunks(job(n=1000), 16, None, 99990)
    assert all(1 <= c.seed <= 99999 for c in ch) and len({c.seed for c in ch}) == len(ch) == 64
    assert [c.seed for c in ch[8:12]] == [99998, 99999, 1, 2]


def test_remainder_goes_to_first_chunks_and_indices_start_at_1():
    ch = plan_chunks(job(n=10), 4, 0.0001, 1)
    assert [c.n_ions for c in ch] == [3, 3, 2, 2] and [c.index for c in ch] == [1, 2, 3, 4]
    assert all(c.state == "pending" and c.job_id == "A" for c in ch)


def test_eta():
    assert eta_seconds({"a": 1000, "b": 500}, {"a": 0.1, "b": 0.2}, 4) == pytest.approx(50.0)


def test_eta_with_overhead():
    assert eta_seconds({"a": 1000}, {"a": 0.1}, 4, overhead={"a": 2.0}, chunks_left={"a": 4}) == pytest.approx(27.0)


def test_run_eta_tail_is_not_divided_by_idle_workers():
    sp = {"k": {"sec_per_ion": 0.1, "overhead_sec": 1.0}}
    assert run_eta([("k", 100, None)], sp, 16) == pytest.approx(11.0)          # 1 チャンクは 1 ワーカーでしか走らない
    assert run_eta([("k", 100, 4.0), ("k", 100, None)], sp, 16) == pytest.approx((7.0 + 11.0) / 2)
    assert run_eta([("k", 100, 50.0)], sp, 4) == 0.0                           # 予定を過ぎても負にしない
    assert run_eta([], sp, 4) == 0.0
    assert run_eta([("x", 10, None)], sp, 4) is None                           # 速さが分からない
    assert run_eta([("k", 10, None)], {"k": {"sec_per_ion": None, "overhead_sec": 0.0}}, 4) is None


def test_speed_key_ignores_ions_and_seed():
    a, b = _inp(100, seed=1), _inp(5000, seed=77)
    b.disk, b.title = (1, 0, 0, 0, 0, 0), "other"
    assert speed_key(a) == speed_key(b)
    assert speed_key(a) != speed_key(_inp(100, calc=2))
    assert speed_key(a) != speed_key(replace(a, beam=replace(a.beam, energy_keV=1000.0)))
    assert speed_key(a) != speed_key(replace(a, layers=[replace(a.layers[0], width_A=1000.0)]))
    atoms = [replace(a.layers[0].atoms[0], e_d=25.0), a.layers[0].atoms[1]]
    assert speed_key(a) != speed_key(replace(a, layers=[replace(a.layers[0], atoms=atoms)]))
    assert speed_key(a) == speed_key(_inp(100))  # 毎回同じ（プロセスごとに変わる hash() を使わない）


def test_fit_speed_separates_startup_from_per_ion_time():
    sp = fit_speed(1.2, 4.8)
    assert sp["sec_per_ion"] == pytest.approx(3.6 / 180) and sp["overhead_sec"] == pytest.approx(0.8)
    assert fit_speed(2.0, 1.5) == {"sec_per_ion": pytest.approx(1.5 / 200), "overhead_sec": 0.0}
    assert fit_speed(0.1, 3.7)["overhead_sec"] == 0.0


def test_ema_update():
    e = {"sec_per_ion": 0.01, "overhead_sec": 1.0}
    assert ema_update(e, 1.0 + 100 * 0.02, 100) == {"sec_per_ion": pytest.approx(0.7 * 0.01 + 0.3 * 0.02),
                                                     "overhead_sec": 1.0}
    assert ema_update(e, 0.5, 10) == e                       # 起動時間より短い＝測れていない
    assert ema_update({"sec_per_ion": None, "overhead_sec": 0.0}, 3.0, 100)["sec_per_ion"] == pytest.approx(0.03)


def test_claim_job_dir_suffixes_and_sanitizes(tmp_path):
    a = claim_job_dir(tmp_path, "SiO2 3MeV", "20261210")
    b = claim_job_dir(tmp_path, "SiO2 3MeV", "20261210")
    c = claim_job_dir(tmp_path, "SiO2 3MeV", "20261210")
    assert [p.name for p in (a, b, c)] == ["20261210_SiO2 3MeV", "20261210_SiO2 3MeV_2", "20261210_SiO2 3MeV_3"]
    assert all(p.is_dir() for p in (a, b, c))
    assert claim_job_dir(tmp_path, 'a/b:c*?"<>|. ', "20261210").name == "20261210_a_b_c______"
    assert claim_job_dir(tmp_path, "石英", "20261210").name == "20261210_石英"


def test_speeds_file_is_loaded_and_bad_content_ignored(tmp_path):
    p = tmp_path / "speeds.json"
    p.write_text(json.dumps({"good": {"sec_per_ion": 0.02, "overhead_sec": 0.9},
                             "neg": {"sec_per_ion": -1, "overhead_sec": 0.0},
                             "str": "x", "nan": {"sec_per_ion": float("nan"), "overhead_sec": 0.0}}))
    assert Runner(tmp_path, tmp_path / "w", tmp_path / "o", 2, speeds_path=p).speeds == {
        "good": {"sec_per_ion": 0.02, "overhead_sec": 0.9}}
    p.write_text("{broken")
    assert Runner(tmp_path, tmp_path / "w", tmp_path / "o", 2, speeds_path=p).speeds == {}


def _with_speeds(tmp_path, speeds: dict):
    p = tmp_path / "speeds.json"
    p.write_text(json.dumps(speeds))
    return p


def _with_trial_speed(tmp_path):
    key = speed_key(job("A", 30000).inp)
    trial = {"sec_per_ion": 0.01, "overhead_sec": 1.0}
    return _with_speeds(tmp_path, {key: trial}), key, trial


def test_runtime_ema_refines_eta_but_is_not_saved(tmp_path):
    p, key, trial = _with_trial_speed(tmp_path)
    j = job("A", 30000)
    r = Runner(tmp_path / "SRIM", tmp_path / "w", tmp_path / "o", 4, speeds_path=p)
    chunks = plan_chunks(j, 2, trial["sec_per_ion"], 1)      # 未調整の K-P は 2 本同時
    r._recs = [scheduler._JobRec(j, key, chunks, tmp_path / "o", next_seed=len(chunks) + 1, conc=2)]  # 実行中の状態
    r._state = "running"
    todo = [(key, c.n_ions, None) for c in chunks]
    assert r.status()["eta_sec"] == pytest.approx(run_eta(todo, {key: trial}, 2))
    r._record_speed(key, 1.0 + 100 * 0.05, 100)           # チャンクの実測（試走より遅い）
    live = ema_update(trial, 1.0 + 100 * 0.05, 100)
    assert r.status()["eta_sec"] == pytest.approx(run_eta(todo, {key: live}, 2))
    assert r.status()["eta_sec"] > run_eta(todo, {key: trial}, 2)
    assert json.loads(p.read_text()) == {key: trial} and r.speeds == {key: trial}
    r._state = "idle"


def test_next_start_plans_from_trial_speed_not_runtime_ema(tmp_path):
    p, key, trial = _with_trial_speed(tmp_path)
    r = Runner(tmp_path / "noSRIM", tmp_path / "w", tmp_path / "o", 4, speeds_path=p)
    r._record_speed(key, 1.0 + 100 * 0.6, 100)            # 混み合った前回の実行のような実測
    r.start([job("A", 30000)])   # SRIM が無いので実行環境の準備で失敗して止まる（TRIM は起動しない）
    r.wait(30)
    assert len(r.chunks("A")) == 4                        # 30000*0.01/60=5 を同時 2 本の倍数に。EMA の値なら 300 チャンク
    st = r.status()
    assert st["state"] == "done" and st["jobs"][0]["state"] == "failed" and "準備" in render(st["jobs"][0]["error"])
    assert json.loads(p.read_text()) == {key: trial}


def test_idle_cancel_leaves_status_idle(tmp_path):
    r = Runner(tmp_path, tmp_path / "w", tmp_path / "o", 3)
    r.cancel()                                   # 次の estimate/start のために覚えるだけで、状態は変えない
    r.wait()
    assert r.status() == {"state": "idle", "jobs": [], "eta_sec": None, "finish_at": None, "workers": 3,
                          "error": None, "no_draw": {"active": False, "notice": None, "checking": False},
                          "phase": "", "ladder_conc": 0,           # 見積もりの段（表示だけ。見積もり中だけ phase が入る）
                          "background": {"hidden": scheduler.hidden_desktop().ok, "reason": scheduler.hidden_desktop().reason}}


def test_late_cancel_after_finished_action_is_noop(tmp_path, monkeypatch):
    """一度始めた Runner への遅れた中止（estimate 後の idle、start 後の done）は、次の呼び出しを中止にしない。"""
    measured = []
    monkeypatch.setattr(Runner, "_measure", lambda self, todo: measured.append(set(todo)))
    monkeypatch.setattr(Runner, "_tune", lambda self, todo: None)
    r = Runner(tmp_path, tmp_path / "w", tmp_path / "o", 2)
    r.estimate([job("A")])
    r.cancel()                                   # estimate が終わって idle
    r.estimate([job("A")])
    assert len(measured) == 2 and r.status()["state"] == "idle"
    r.start([job("A", 10)])                      # SRIM が無いので準備で失敗して done
    r.wait(10)
    assert r.status()["state"] == "done"
    r.cancel()
    r.estimate([job("A")])
    assert len(measured) == 3 and r.status()["state"] == "idle"


def test_cancel_before_begin_is_kept_once(tmp_path, monkeypatch):
    """estimate() が _begin に届く前に来た中止は、次の 1 回の estimate/start を中止にする。"""
    measured = []
    monkeypatch.setattr(Runner, "_measure", lambda self, todo: measured.append(set(todo)))
    monkeypatch.setattr(Runner, "_tune", lambda self, todo: None)
    r = Runner(tmp_path, tmp_path / "w", tmp_path / "o", 2)
    r.cancel()                                   # まだ idle
    assert r.estimate([job("A")]) == {} and measured == [] and r.status()["state"] == "cancelled"
    r.estimate([job("A")])                       # 一度きり：次はふつうに試走する
    assert len(measured) == 1 and r.status()["state"] == "idle"


def test_cancel_before_begin_cancels_start(tmp_path, monkeypatch):
    monkeypatch.setattr(scheduler, "ensure_runtime", lambda *a: pytest.fail("中止済みなのに準備した"))
    r = Runner(tmp_path, tmp_path / "w", tmp_path / "o", 2)
    r.cancel()
    r.start([job("A", 10)])
    r.wait(10)
    st = r.status()
    assert st["state"] == "cancelled" and st["jobs"][0]["state"] == "cancelled"


# ---- 同時本数の自動調整（R15 / Task 6b） ----

def test_choose_conc_kp_curve():
    assert choose_conc({1: 51.6, 2: 71.4, 3: 66.5}) == 2


def test_choose_conc_fc_curve():
    assert choose_conc({1: 5.4, 2: 8.8, 4: 15.2, 8: 17.8, 16: 14.6}) == 8


def test_choose_conc_small_gain_stops():   # 5% 未満の伸びで止まる。採るのはスループット最大の conc
    assert choose_conc({1: 10.0, 2: 10.3, 3: 20.0}) == 2 and next_conc({1: 10.0, 2: 10.3}, cap=16) is None


def test_next_conc_respects_cap():
    assert next_conc({1: 1.0, 2: 2.0, 3: 3.0, 4: 4.0}, cap=5) is None


def test_next_conc_climbs_the_ladder():
    assert next_conc({}, cap=16) == 1 and next_conc({1: 5.0}, cap=16) == 2
    assert next_conc({1: 1.0, 2: 2.0, 3: 3.0, 4: 4.0}, cap=16) == 6
    assert next_conc({1: 1.0, 2: 2.0}, cap=2) is None and next_conc({}, cap=1) == 1
    assert next_conc({1: 1.0, 2: 2.0, 3: 1.0}, cap=16) is None      # 最大の 0.9 倍を下回った


def test_default_conc_by_calc():
    assert effective_conc(None, 1, 16) == (2, None) and effective_conc(None, 2, 16) == (4, None)
    assert effective_conc(None, 1, 1) == (1, None) and effective_conc(None, 2, 3) == (3, None)
    old = {"sec_per_ion": 0.02, "overhead_sec": 0.5}                  # 古い speeds.json（best_conc なし）
    assert effective_conc(old, 2, 16) == (4, 0.02)


def test_effective_conc_uses_throughput_at_best():
    e = {"sec_per_ion": 0.02, "overhead_sec": 0.5, "best_conc": 2, "curve": {"1": 50.0, "2": 80.0, "3": 70.0}}
    assert effective_conc(e, 1, 16) == (2, pytest.approx(2 / 80.0))   # sec_per_ion_eff = best_conc / throughput
    assert effective_conc(e, 1, 1) == (1, pytest.approx(1 / 50.0))    # 上限より上の点は使わない
    bad = {"sec_per_ion": 0.02, "overhead_sec": 0.5, "curve": {"x": "y"}}
    assert effective_conc(bad, 1, 16) == (2, 0.02)


def test_run_eta_per_key_conc():
    sp = {"a": {"sec_per_ion": 0.1, "overhead_sec": 0.0}, "b": {"sec_per_ion": 0.1, "overhead_sec": 0.0}}
    todo = [("a", 100, None), ("a", 100, None), ("b", 100, None), ("b", 100, None)]
    assert run_eta(todo, sp, 16, conc={"a": 1, "b": 2}) == pytest.approx(20.0 + 10.0)
    assert run_eta(todo, sp, 1, conc={"a": 1, "b": 2}) == pytest.approx(40.0)   # 上限が先


def test_old_speeds_file_without_best_conc(tmp_path):
    p = tmp_path / "speeds.json"
    tuned = {"sec_per_ion": 0.02, "overhead_sec": 0.9, "best_conc": 2, "curve": {"1": 50.0, "2": 71.0, "3": 66.0}}
    p.write_text(json.dumps({"old": {"sec_per_ion": 0.02, "overhead_sec": 0.9}, "tuned": tuned,
                             "badtune": {"sec_per_ion": 0.03, "overhead_sec": 0.1, "best_conc": "x",
                                         "curve": {"1": -1}}}))
    assert Runner(tmp_path, tmp_path / "w", tmp_path / "o", 2, speeds_path=p).speeds == {
        "old": {"sec_per_ion": 0.02, "overhead_sec": 0.9}, "tuned": tuned,
        "badtune": {"sec_per_ion": 0.03, "overhead_sec": 0.1}}


def _ladder_runner(tmp_path, monkeypatch, curve_by_conc, workers=16, speeds=None):
    """試走（20/200）と 1 段の試し撃ちを差し替え、段の順と保存だけを見る。"""
    steps = []
    p = tmp_path / "speeds.json"
    if speeds is not None:
        p.write_text(json.dumps(speeds))

    def measure(self, todo):
        for k in todo:
            self._speeds[k] = {"sec_per_ion": 0.02, "overhead_sec": 0.5}

    def step(self, inp, conc, n, runtime):   # 壁時計 = 起動時間 0.5 s ＋ conc·n ÷ 総スループット
        steps.append((conc, n, inp.n_ions))
        return conc * n / curve_by_conc[conc] + 0.5
    monkeypatch.setattr(Runner, "_measure", measure)
    monkeypatch.setattr(Runner, "_ladder_wall", step)
    monkeypatch.setattr(scheduler, "ensure_runtime", lambda *a: tmp_path / "MSVBVM50.DLL")
    return Runner(tmp_path, tmp_path / "w", tmp_path / "o", workers, speeds_path=p), steps, p


def test_estimate_tunes_and_saves_best_conc(tmp_path, monkeypatch):
    r, steps, p = _ladder_runner(tmp_path, monkeypatch, {1: 51.6, 2: 71.4, 3: 66.5, 4: 47.0})
    assert r.estimate([job("A", 30000)]) == {"A": 0.02}
    # 試し撃ち 1・2・3 本（350 イオン＝round(7/0.02)）のあと、選んだ 2 本で 4 分の 1 の大きさをもう 1 段（起動秒を分ける）
    assert [(c, n) for c, n, _ in steps] == [(1, 350), (2, 350), (3, 350), (2, 87)]
    saved = json.loads(p.read_text())[speed_key(job().inp)]
    assert saved["best_conc"] == 2 and saved["curve"] == pytest.approx({"1": 51.6, "2": 71.4, "3": 66.5})
    assert saved["split"]["2"] == pytest.approx([0.5, 2 / 71.4])
    r.estimate([job("A", 30000)])                                    # 次からは省く
    assert len(steps) == 4


def test_estimate_ladder_ions_are_clamped(tmp_path, monkeypatch):
    r, steps, _ = _ladder_runner(tmp_path, monkeypatch, {1: 1.0, 2: 1.0}, workers=2)
    monkeypatch.setattr(Runner, "_measure", lambda self, todo: self._speeds.update(
        {k: {"sec_per_ion": 0.0001, "overhead_sec": 0.0} for k in todo}))
    r.estimate([job("A")])
    assert {n for _, n, _ in steps[:-1]} == {2000} and steps[-1][:2] == (2, 500)   # 最後は起動秒を分ける小さい段


def test_ladder_resumes_when_cap_rises(tmp_path, monkeypatch):
    key = speed_key(job().inp)
    old = {key: {"sec_per_ion": 0.02, "overhead_sec": 0.5, "best_conc": 2, "curve": {"1": 5.0, "2": 9.0}}}
    r, steps, p = _ladder_runner(tmp_path, monkeypatch, {3: 13.0, 4: 16.0, 6: 15.0}, workers=8, speeds=old)
    r.estimate([job("A")])
    assert [c for c, _, _ in steps] == [3, 4, 6, 4]
    assert json.loads(p.read_text())[key]["best_conc"] == 4 and "4" in json.loads(p.read_text())[key]["split"]


def test_ladder_cancel_keeps_partial_curve(tmp_path, monkeypatch):
    r, steps, p = _ladder_runner(tmp_path, monkeypatch, {})

    def step(self, inp, conc, n, runtime):
        steps.append(conc)
        if conc == 2:
            self.cancel()
            return None
        return n / 50.0 + 0.5
    monkeypatch.setattr(Runner, "_ladder_wall", step)
    r.estimate([job("A")])
    saved = json.loads(p.read_text())[speed_key(job().inp)]
    assert steps == [1, 2] and saved["curve"] == pytest.approx({"1": 50.0}) and r.status()["state"] == "cancelled"
    # 途中までの曲線（1 本だけ）でも、初期値の 2 本より少なくは走らせない
    assert scheduler.effective_conc(saved, 1, 16) == (2, 0.02)


def test_split_step_for_old_finished_curve(tmp_path, monkeypatch):
    """曲線を測り終えた古い記録（split なし）は、選ぶ本数で小さい段を 1 回だけ走らせて分ける。"""
    key = speed_key(job().inp)
    curve = {"1": 100.0, "8": 600.0, "16": 750.0}
    old = {key: {"sec_per_ion": 0.01, "overhead_sec": 0.3, "best_conc": 16, "curve": curve, "ladder": [1, 8, 16]}}
    r, steps, p = _ladder_runner(tmp_path, monkeypatch, {}, workers=16, speeds=old)

    def step(self, inp, conc, n, runtime):   # 16 本同時：起動 3.0 s ＋ 1 イオン 14 ms
        steps.append((conc, n))
        return 3.0 + n * 0.014
    monkeypatch.setattr(Runner, "_ladder_wall", step)
    r.estimate([job("A")])
    assert steps == [(16, 175)]                                       # 4 分の 1（700 // 4）
    o, s = json.loads(p.read_text())[key]["split"]["16"]
    # 大きい段の壁時計は曲線から戻す：16·700/750 ＋ 0.3 = 15.23 s
    assert s == pytest.approx((16 * 700 / 750 + 0.3 - (3.0 + 175 * 0.014)) / (700 - 175))
    assert o == pytest.approx(3.0 + 175 * 0.014 - 175 * s)
    assert effective_conc(json.loads(p.read_text())[key], 1, 16) == (16, pytest.approx(s))
    r.estimate([job("A")])
    assert len(steps) == 1                                            # 2 回目は測らない


def test_split_step_failure_keeps_old_behaviour(tmp_path, monkeypatch):
    key = speed_key(job().inp)
    old = {key: {"sec_per_ion": 0.01, "overhead_sec": 0.3, "best_conc": 2, "curve": {"1": 100.0, "2": 150.0, "3": 140.0}}}
    r, steps, p = _ladder_runner(tmp_path, monkeypatch, {}, workers=16, speeds=old)

    def step(self, inp, conc, n, runtime):
        steps.append(conc)
        raise scheduler.SchedulerError("x")
    monkeypatch.setattr(Runner, "_ladder_wall", step)
    r.estimate([job("A")])
    saved = json.loads(p.read_text())[key]
    assert steps == [2] and saved["split"]["2"] == pytest.approx([0.3, 2 / 150.0])   # 今までと同じ扱いで残す
    assert effective_conc(saved, 1, 16) == (2, pytest.approx(2 / 150.0))


def test_fit_split_from_measured_points():
    """2026-12-11 の測定（16 本同時、K-P）：20 イオン 3.2 s、625 イオン 13.5 s、2,500 イオン 39.5 s。"""
    o, s = scheduler.fit_split(16, 20, 3.2, 625, 13.5, 0.3, None)
    assert s == pytest.approx(10.3 / 605) and o == pytest.approx(3.2 - 20 * 10.3 / 605)
    # 今までの扱い（起動 0.3 s と、625 イオンの段の総スループットから出した 1 イオンの秒）だと 2,500 イオンは長すぎる
    old = 0.3 + 2500 * (13.5 - 0.3) / 625
    new = o + 2500 * s
    assert old / 39.5 > 1.3 and 0.9 < new / 39.5 < 1.2
    # 測りそこね：傾きが 0 以下、起動が 1 本ずつより短い → 今までと同じ扱い
    assert scheduler.fit_split(16, 156, 13.6, 625, 13.5, 0.3, 750.0) == (0.3, pytest.approx(16 / 750.0))
    assert scheduler.fit_split(16, 156, 0.4, 625, 13.5, 0.5, 750.0) == (0.5, pytest.approx(16 / 750.0))


def test_split_is_saved_and_sanitized():
    v = {"sec_per_ion": 0.01, "overhead_sec": 0.3, "best_conc": 16, "curve": {"1": 100.0, "16": 750.0},
         "split": {"16": [3.0, 0.017], "8": ["x", 1], "4": [-1.0, 0.01], "2": [1.0, 0.0]}}
    out = scheduler._clean_speed(v)
    assert out["split"] == {"16": [3.0, 0.017]}
    assert scheduler.conc_overhead(out, 16) == 3.0 and scheduler.conc_overhead(out, 8) == 0.3
    assert "split" not in scheduler._clean_speed({**v, "split": {"x": [1, 1]}})
    assert scheduler.needs_split(out, 16) is None
    assert scheduler.needs_split({**out, "split": {}}, 16) == 16


def test_ladder_throughput_excludes_launch_overhead():
    # 起動時間は run_eta がチャンクごとに足すので、総スループットからは除く（二重計上しない）
    assert scheduler.ladder_throughput(2, 100, 5.0, 1.0) == pytest.approx(50.0)
    assert scheduler.ladder_throughput(2, 100, 0.8, 1.0) == pytest.approx(250.0)   # 起動時間より短い：壁時計のまま
    assert scheduler.ladder_throughput(2, 100, 0.0, 0.0) is None


def test_partial_curve_never_runs_below_default():
    fc_one = {"sec_per_ion": 0.18, "overhead_sec": 0.5, "best_conc": 1, "curve": {"1": 5.4}}
    assert effective_conc(fc_one, 2, 16) == (4, 0.18)                  # 試し撃ちが 1 段で止まった（中止・失敗）
    kp_one = {"sec_per_ion": 0.014, "overhead_sec": 0.4, "best_conc": 1, "curve": {"1": 72.0}}
    assert effective_conc(kp_one, 1, 16) == (2, 0.014)
    fc_part = {"sec_per_ion": 0.18, "overhead_sec": 0.5, "best_conc": 6,
               "curve": {"1": 5.0, "2": 9.0, "3": 13.0, "4": 16.0, "6": 20.0}}
    assert effective_conc(fc_part, 2, 16) == (6, pytest.approx(6 / 20.0))   # 途中でも初期値より上の点はそのまま
    kp_small_cap = {"sec_per_ion": 0.014, "overhead_sec": 0.4, "best_conc": 2, "curve": {"1": 68.0, "2": 102.0}}
    assert effective_conc(kp_small_cap, 1, 16) == (2, pytest.approx(2 / 102.0))  # 上限 2 で測ったあと上限 16
    done_at_one = {"sec_per_ion": 0.1, "overhead_sec": 0.5, "best_conc": 1, "curve": {"1": 10.0, "2": 8.0}}
    assert effective_conc(done_at_one, 2, 16) == (1, pytest.approx(0.1))       # 止める規則に当たった曲線は従う


class _FakeTrim:
    """TrimRun の代わり。同時に走っている本数を数え、poll は一定時間後に 0 を返す。"""
    lock = None
    active = 0
    starts: list = []

    def __init__(self, wdir, inp, job=None, no_draw=False, **kw):
        self.wdir, self.inp, self._t = wdir, inp, None

    def start(self):
        with _FakeTrim.lock:
            _FakeTrim.starts.append((self.inp.calc, _FakeTrim.active))
            _FakeTrim.active += 1
        self._t = time.perf_counter()

    def poll(self):
        if time.perf_counter() - self._t < 0.08:
            return None
        with _FakeTrim.lock:
            if not getattr(self, "_done", False):
                _FakeTrim.active -= 1
                self._done = True
        return 0

    def kill(self):
        pass


def _fake_run_env(tmp_path, monkeypatch, speeds):
    import threading
    _FakeTrim.lock, _FakeTrim.active, _FakeTrim.starts = threading.Lock(), 0, []
    monkeypatch.setattr(scheduler, "TrimRun", _FakeTrim)
    monkeypatch.setattr(scheduler, "ensure_runtime", lambda *a: tmp_path / "MSVBVM50.DLL")
    monkeypatch.setattr(scheduler, "prepare_worker", lambda s, w, i, runtime_dll=None: tmp_path / f"w{i:02d}")
    monkeypatch.setattr(Runner, "_collect", staticmethod(lambda run, dest, code: None))
    monkeypatch.setattr(Runner, "_merge", lambda self, rec: setattr(rec, "state", "done"))
    p = tmp_path / "speeds.json"
    p.write_text(json.dumps(speeds))
    return p


def test_gate_limits_concurrent_trim(tmp_path, monkeypatch):
    kp, fc = job("K", 360), job("F", 16, calc=2)       # K は 6 チャンク（門で待つ）、F は 4 チャンク
    p = _fake_run_env(tmp_path, monkeypatch, {
        speed_key(kp.inp): {"sec_per_ion": 0.001, "overhead_sec": 0.0, "best_conc": 2, "curve": {"1": 1.0, "2": 2.0}},
        speed_key(fc.inp): {"sec_per_ion": 0.001, "overhead_sec": 0.0, "best_conc": 4,
                            "curve": {"1": 1.0, "2": 2.0, "4": 4.0}}})
    r = Runner(tmp_path, tmp_path / "w", tmp_path / "o", 8, speeds_path=p)
    r.start([kp, fc])
    r.wait(30)
    assert r.status()["state"] == "done"
    starts = _FakeTrim.starts
    assert len(starts) == len(r.chunks("K")) + len(r.chunks("F"))
    assert all(a < 2 for c, a in starts if c == 1) and all(a < 4 for c, a in starts if c == 2)
    assert max(a for c, a in starts if c == 1) == 1 and max(a for c, a in starts if c == 2) == 3  # 並列にはなる
    calcs = [c for c, _ in starts]
    assert calcs == sorted(calcs)               # 先頭から順に：K の待ちを F が追い越さない


def test_batch_threads_cap_and_raise_concurrency(tmp_path, monkeypatch):
    """バッチの並列数（Job.threads、手動）：Runner の上限より小さくても大きくても、ちょうどその本数（2026-12-15）。"""
    curve = {str(c): float(c) for c in (1, 2, 4, 8, 12, 16)}
    small, big = replace(job("S", 1200), threads=2), replace(job("B", 1200), threads=12)
    p = _fake_run_env(tmp_path, monkeypatch, {
        speed_key(small.inp): {"sec_per_ion": 0.0001, "overhead_sec": 0.0, "best_conc": 16, "curve": curve,
                               "ladder": [1, 2, 4, 8, 12, 16]}})
    r = Runner(tmp_path, tmp_path / "w", tmp_path / "o", 8, speeds_path=p)
    r.start([small])
    r.wait(30)
    assert r.status()["state"] == "done" and max(a for _, a in _FakeTrim.starts) < 2      # 8 本まで使えても 2 本
    _FakeTrim.active, _FakeTrim.starts = 0, []
    r2 = Runner(tmp_path, tmp_path / "w2", tmp_path / "o2", 12, speeds_path=p)          # アプリは max(上限, 並列数) で作る
    r2.start([big])
    r2.wait(30)
    assert r2.status()["state"] == "done" and max(a for _, a in _FakeTrim.starts) >= 8   # 設定の 8 本を超えて走れる


class _SlowStartTrim(_FakeTrim):
    """描画を止める書き換えに時間がかかる起動の代わり。"""
    delay = 1.0

    def start(self):
        time.sleep(_SlowStartTrim.delay)
        super().start()


def test_status_not_blocked_while_trim_starts(tmp_path, monkeypatch):
    j = job("A", 20)
    p = _fake_run_env(tmp_path, monkeypatch, {speed_key(j.inp): {"sec_per_ion": 0.001, "overhead_sec": 0.0}})
    monkeypatch.setattr(scheduler, "TrimRun", _SlowStartTrim)
    r = Runner(tmp_path, tmp_path / "w", tmp_path / "o", 1, speeds_path=p)
    r.start([j])
    t_end, worst, seen_running = time.perf_counter() + 0.8, 0.0, False
    while time.perf_counter() < t_end:
        t0 = time.perf_counter()
        st = r.status()
        worst = max(worst, time.perf_counter() - t0)
        seen_running |= st["jobs"][0]["state"] == "running"
        time.sleep(0.01)
    r.wait(30)
    assert seen_running and worst < 0.2 and r.status()["state"] == "done"   # 起動は 1 秒かかる。0.2 秒でも区別できる（負荷で揺れない幅）


def test_cancel_while_trim_starts_stops_it(tmp_path, monkeypatch):
    killed = []

    class _Run(_SlowStartTrim):
        def kill(self):
            killed.append(self._t is not None)    # 起動し終えた run を止めたか
    j = job("A", 20)
    p = _fake_run_env(tmp_path, monkeypatch, {speed_key(j.inp): {"sec_per_ion": 0.001, "overhead_sec": 0.0}})
    monkeypatch.setattr(scheduler, "TrimRun", _Run)
    r = Runner(tmp_path, tmp_path / "w", tmp_path / "o", 1, speeds_path=p)
    r.start([j])
    time.sleep(0.3)
    r.cancel()                    # まだ起動中（kill は起動前の run に当たる）
    r.wait(30)
    assert r.status()["state"] == "cancelled" and True in killed   # 起動し終えたところでもう一度止めた


class _FallbackTrim(_FakeTrim):
    """描画を止めるつもりで起動したが、止められずに描くまま走った TRIM。"""

    def __init__(self, wdir, inp, job=None, no_draw=False, **kw):
        super().__init__(wdir, inp, job, no_draw)
        self.no_draw, self.no_draw_applied, self.no_draw_reason = no_draw, False, "win32u.dll の形が想定と違います"


def test_fallback_trial_measures_drawing_speed_with_mark(tmp_path, monkeypatch):
    """描画を止めた試走が失敗しても見積もりは止めず、描画ありで測り直して印を付ける（次の見積もりで測り直す）。"""
    j = job("A", 20)
    _fake_run_env(tmp_path, monkeypatch, {})
    monkeypatch.setattr(scheduler, "TrimRun", _FallbackTrim)
    monkeypatch.setattr(scheduler, "physical_cores", lambda: 4)
    p = tmp_path / "speeds_nodraw.json"
    r = Runner(tmp_path, tmp_path / "w", tmp_path / "o", 4, speeds_path=p)
    r._nd = True
    r._measure({speed_key(j.inp): j.inp})
    sp = json.loads(p.read_text())[speed_key(j.inp)]
    assert sp["drawing_fallback"] is True and "ladder" not in sp and "curve" not in sp
    assert "描画ありの速さで見積もりました" in r.no_draw_notice and "描画を止められなかった" in r.no_draw_notice


def test_estimate_retries_fallback_key_and_skips_tuning(tmp_path, monkeypatch):
    j = job("A", 20)
    key = speed_key(j.inp)
    p = _fake_run_env(tmp_path, monkeypatch, {key: {"sec_per_ion": 0.001, "overhead_sec": 0.0,
                                                    "drawing_fallback": True}})
    measured, tuned = [], []
    monkeypatch.setattr(Runner, "_measure", lambda self, todo: measured.append(set(todo)))
    monkeypatch.setattr(Runner, "_tune", lambda self, todo: tuned.append(set(todo)))
    monkeypatch.setattr(Runner, "_shoot_previews", lambda self, jobs: None)
    r = Runner(tmp_path, tmp_path / "w", tmp_path / "o", 4, speeds_path=p)
    r._nd_settled = True
    r.estimate([j])
    assert measured == [{key}] and tuned == []


def test_estimate_still_fails_when_drawing_trial_fails_too(tmp_path, monkeypatch):
    class _Crash(_FakeTrim):
        def poll(self):
            return None if super().poll() is None else 3
    j = job("A", 20)
    _fake_run_env(tmp_path, monkeypatch, {})
    monkeypatch.setattr(scheduler, "TrimRun", _Crash)
    r = Runner(tmp_path, tmp_path / "w", tmp_path / "o", 4, speeds_path=tmp_path / "speeds_nodraw.json")
    r._nd = True
    with pytest.raises(scheduler.SchedulerError, match="終了コード 3"):
        r._measure({speed_key(j.inp): j.inp})
    assert speed_key(j.inp) not in r.speeds


def test_tune_failure_in_nodraw_keeps_partial_curve(tmp_path, monkeypatch):
    j1, j2 = job("A", 20), job("B", 20, calc=2)
    _fake_run_env(tmp_path, monkeypatch, {})
    r = Runner(tmp_path, tmp_path / "w", tmp_path / "o", 4, speeds_path=tmp_path / "speeds_nodraw.json")
    r._nd = True
    for jj in (j1, j2):
        r._speeds[speed_key(jj.inp)] = {"sec_per_ion": 0.01, "overhead_sec": 0.0, "ladder": [1, 2, 4]}
    calls = []

    def wall(self, inp, conc, n, runtime):
        calls.append((inp.calc, conc))
        if inp.calc == 1 and conc == 2:
            raise scheduler.SchedulerError("TRIM がエラーを出しました：x")
        return n * 0.01 / conc
    monkeypatch.setattr(Runner, "_ladder_wall", wall)
    r._tune({speed_key(j1.inp): j1.inp, speed_key(j2.inp): j2.inp})
    assert calls == [(1, 1), (1, 2), (2, 1), (2, 2), (2, 4), (2, 4)]   # 最後は起動秒を分ける小さい段。失敗したキーで止めず、次のキーへ
    assert list(r._speeds[speed_key(j1.inp)]["curve"]) == ["1"] and "見積もりが途中で失敗" in r.no_draw_notice


def test_fallback_ladder_step_not_saved(tmp_path, monkeypatch):
    _fake_run_env(tmp_path, monkeypatch, {})
    monkeypatch.setattr(scheduler, "TrimRun", _FallbackTrim)
    r = Runner(tmp_path, tmp_path / "w", tmp_path / "o", 4, speeds_path=tmp_path / "speeds_nodraw.json")
    r._nd = True
    assert r._ladder_wall(_inp(20), 2, 20, tmp_path / "MSVBVM50.DLL") is None


def test_fallback_chunk_speed_not_used(tmp_path, monkeypatch):
    j = job("A", 20)
    p = _fake_run_env(tmp_path, monkeypatch, {speed_key(j.inp): {"sec_per_ion": 0.001, "overhead_sec": 0.0}})
    monkeypatch.setattr(scheduler, "TrimRun", _FallbackTrim)
    r = Runner(tmp_path, tmp_path / "w", tmp_path / "o", 1, speeds_path=p)
    r._nd = True
    r.start([j])
    r.wait(30)
    assert r.status()["state"] == "done" and r._live == {}


def test_start_plans_and_eta_with_effective_conc(tmp_path, monkeypatch):
    j = job("A", 30000)
    key = speed_key(j.inp)
    tuned = {"sec_per_ion": 0.01, "overhead_sec": 1.0, "best_conc": 2, "curve": {"1": 100.0, "2": 160.0}}
    r = Runner(tmp_path / "noSRIM", tmp_path / "w", tmp_path / "o", 15,
               speeds_path=_with_speeds(tmp_path, {key: tuned}))
    chunks = plan_chunks(j, 2, 2 / 160.0, 1)
    r._recs = [scheduler._JobRec(j, key, chunks, tmp_path / "o", next_seed=len(chunks) + 1, conc=2)]
    r._state = "running"
    todo = [(key, c.n_ions, None) for c in chunks]
    eff = {key: {"sec_per_ion": 2 / 160.0, "overhead_sec": 1.0}}
    assert r.status()["eta_sec"] == pytest.approx(run_eta(todo, eff, 2))
    r._state = "idle"
    r.start([j])                    # SRIM が無いので準備で失敗して止まる
    r.wait(30)
    assert len(r.chunks("A")) == scheduler.chunk_count(30000, 2, 2 / 160.0) == 6


# ---- ここから本物の TRIM.exe（@pytest.mark.srim）。イオン数は数秒で終わる量にする ----
# この PC では TRIM を並列に走らせると 1 本ずつが遅くなる（4 本同時の 20 イオンで約 3 秒）。
# そのため計画の例よりイオン数を減らしている（task-6-report.md 参照）。

@pytest.mark.srim
def test_real_two_jobs_split(srim_dir, tmp_path, runners, monkeypatch):
    merged_calls = []
    monkeypatch.setattr(Runner, "_on_job_merged", lambda self, j, chunks, d: merged_calls.append(
        (j.id, [c.state for c in chunks], (d / "merged" / "VACANCY.txt").is_file())))
    r = runners(srim_dir, tmp_path / "w", tmp_path / "o", workers=4)
    r.start([job("A", 8), job("B", 4)])
    r.wait()
    st = r.status()
    assert st["state"] == "done" and all(j["state"] == "done" for j in st["jobs"])
    assert [(j["done_ions"], j["total_ions"]) for j in st["jobs"]] == [(8, 8), (4, 4)]
    a = Path(st["jobs"][0]["out_dir"])
    assert a.name == f"{datetime.now():%Y%m%d}_A" and a.parent == tmp_path / "o"
    assert read_total_ions((a / "merged" / "VACANCY.txt").read_text()) == 8
    seeds = [_seed_of(t) for t in a.glob("chunks/c*/TRIM.IN")]
    assert len(seeds) >= 4 and len(set(seeds)) == len(seeds)
    assert sorted(seeds) == sorted(c.seed for c in r.chunks("A"))
    tables = [parse_table(v.read_text()) for v in a.glob("chunks/c*/VACANCY.txt")]
    assert not np.allclose(tables[0], tables[1])   # 種が違えば中身も違う
    assert merged_calls == [("A", ["done"] * 8, True), ("B", ["done"] * 4, True)]
    assert isinstance(st["eta_sec"], float) and datetime.fromisoformat(st["finish_at"])


@pytest.mark.srim
def test_real_estimate_then_eta(srim_dir, tmp_path, runners):
    sp_path = tmp_path / "speeds.json"
    r = runners(srim_dir, tmp_path / "w", tmp_path / "o", workers=4, speeds_path=sp_path)
    est = r.estimate([job("A", 200)])
    assert est["A"] > 0 and r.status()["state"] == "idle"
    key = speed_key(job("A", 200).inp)
    saved = json.loads(sp_path.read_text())[key]
    assert saved["sec_per_ion"] == est["A"] and saved["overhead_sec"] >= 0 and r.speeds[key] == saved
    assert not list((tmp_path / "w").glob("w*/VACANCY.txt"))   # 試走の出力は捨てる
    r.start([job("A", 200)])
    assert isinstance(r.status()["eta_sec"], float)              # 保存済みの速さで最初から出る
    time.sleep(3)
    st = r.status()
    assert isinstance(st["eta_sec"], float) and datetime.fromisoformat(st["finish_at"])
    r.wait()
    assert r.status()["state"] == "done"
    assert json.loads(sp_path.read_text())[key] == saved and r.speeds[key] == saved   # 実行中の実測は保存しない


@pytest.mark.srim
def test_real_estimate_tunes_conc(srim_dir, tmp_path, trim_processes, runners):
    before = trim_processes()
    sp_path = tmp_path / "speeds.json"
    r = runners(srim_dir, tmp_path / "w", tmp_path / "o", workers=4, speeds_path=sp_path)
    r.estimate([job("A", 200)])
    saved = json.loads(sp_path.read_text())[speed_key(job().inp)]
    curve = {int(k): v for k, v in saved["curve"].items()}
    assert sorted(curve)[0] == 1 and all(v > 0 for v in curve.values()) and max(curve) <= 4
    assert saved["best_conc"] == choose_conc(curve) and next_conc(curve, 4) is None
    assert not list((tmp_path / "w").glob("w*/VACANCY.txt")) and trim_processes() == before


@pytest.mark.srim
def test_real_estimate_cached(srim_dir, tmp_path, monkeypatch, runners):
    r = runners(srim_dir, tmp_path / "w", tmp_path / "o", workers=2, speeds_path=tmp_path / "speeds.json")
    r.estimate([job("A", 100)])
    monkeypatch.setattr(TrimRun, "start", lambda self: pytest.fail("試走し直した"))
    r.estimate([job("A", 100)])
    r2 = runners(srim_dir, tmp_path / "w", tmp_path / "o", workers=2, speeds_path=tmp_path / "speeds.json")
    assert r2.estimate([job("B", 5000, seed=9)])["B"] == r.speeds[speed_key(job().inp)]["sec_per_ion"]


@pytest.mark.srim
def test_real_cancel(srim_dir, tmp_path, trim_processes, runners):
    before = trim_processes()
    r = runners(srim_dir, tmp_path / "w", tmp_path / "o", workers=2)
    r.start([job("A", 200000)])
    time.sleep(3)
    r.cancel()
    r.wait()
    time.sleep(1)
    st = r.status()
    assert st["state"] == "cancelled" and trim_processes() == before
    assert st["jobs"][0]["state"] == "cancelled" and st["eta_sec"] is None
    assert all(c.state == "cancelled" for c in r.chunks("A"))


@pytest.mark.srim
def test_real_cancel_keeps_finished_chunks(srim_dir, tmp_path, trim_processes, runners):
    before = trim_processes()
    r = runners(srim_dir, tmp_path / "w", tmp_path / "o", workers=1, speeds_path=tmp_path / "speeds.json")
    r.start([job("A", 40)])                                     # 速さ未測定 → 4 チャンク × 10 イオン
    t0 = time.time()
    while r.status()["jobs"][0]["done_ions"] < 10:
        assert time.time() - t0 < 60 and r.status()["state"] == "running"
        time.sleep(0.05)
    r.cancel()
    r.wait()
    st = r.status()
    a = Path(st["jobs"][0]["out_dir"])
    assert st["state"] == "cancelled" and st["jobs"][0]["state"] == "cancelled" and trim_processes() == before
    assert (a / "chunks" / "c001" / "VACANCY.txt").is_file() and not (a / "merged").exists()
    states = [c.state for c in r.chunks("A")]
    assert states[0] == "done" and "pending" not in states and "running" not in states
    assert not (tmp_path / "speeds.json").exists()              # 試走していない速さは保存しない


@pytest.mark.srim
def test_real_atexit_cancels(srim_dir, tmp_path, trim_processes):
    before = trim_processes()
    code = textwrap.dedent(f"""
        import time
        from pathlib import Path
        from srim_studio.core.scheduler import Job, Runner
        from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput
        si = TargetAtom("Si", 14, 28.0855, 1 / 3, 37.0, 2.0, 4.7)
        o = TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
        inp = TrimInput(Beam("Si", 14, 27.977, 3000.0), [Layer("SiO2", 30000.0, 2.65, [si, o])], 200000)
        r = Runner(Path({str(srim_dir)!r}), Path({str(tmp_path / 'w')!r}), Path({str(tmp_path / 'o')!r}), 2)
        r.start([Job("A", "A", inp)])
        t0 = time.time()
        while r.status()["jobs"][0]["state"] != "running" and time.time() - t0 < 30:
            time.sleep(0.1)
        print(r.status()["jobs"][0]["state"], flush=True)
    """)
    try:
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=90)
        time.sleep(1)
        left = trim_processes()
    finally:  # 失敗しても、このテストが起動した TRIM.exe（tmp_path 配下のもの）だけは止める
        ps = ("Get-CimInstance Win32_Process -Filter \"Name='TRIM.exe'\" | Where-Object { $_.ExecutablePath "
              "-like ($env:SRIM_STUDIO_TEST_DIR + '*') } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }")
        subprocess.run([powershell_exe(), "-NoProfile", "-Command", ps], capture_output=True, timeout=60,
                       env={**os.environ, "SRIM_STUDIO_TEST_DIR": str(tmp_path)})
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "running" and left == before


@pytest.mark.srim
def test_real_hard_exit_leaves_no_trim(srim_dir, tmp_path, trim_processes):
    """Python が後片付けなしで落ちても（os._exit で atexit も飛ばす）、ジョブオブジェクトで TRIM.exe が止まる。"""
    before = trim_processes()
    code = textwrap.dedent(f"""
        import os, time
        from pathlib import Path
        from srim_studio.core.scheduler import Job, Runner
        from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput
        si = TargetAtom("Si", 14, 28.0855, 1 / 3, 37.0, 2.0, 4.7)
        o = TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
        inp = TrimInput(Beam("Si", 14, 27.977, 3000.0), [Layer("SiO2", 30000.0, 2.65, [si, o])], 200000)
        r = Runner(Path({str(srim_dir)!r}), Path({str(tmp_path / 'w')!r}), Path({str(tmp_path / 'o')!r}), 2)
        r.start([Job("A", "A", inp)])
        t0 = time.time()
        while r.status()["jobs"][0]["state"] != "running" and time.time() - t0 < 30:
            time.sleep(0.1)
        time.sleep(1)
        print(r.status()["jobs"][0]["state"], flush=True)
        os._exit(1)
    """)
    try:
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=90)
        time.sleep(2)
        left = trim_processes()
    finally:  # 失敗しても、このテストが起動した TRIM.exe（tmp_path 配下のもの）だけは止める
        ps = ("Get-CimInstance Win32_Process -Filter \"Name='TRIM.exe'\" | Where-Object { $_.ExecutablePath "
              "-like ($env:SRIM_STUDIO_TEST_DIR + '*') } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }")
        subprocess.run([powershell_exe(), "-NoProfile", "-Command", ps], capture_output=True, timeout=60,
                       env={**os.environ, "SRIM_STUDIO_TEST_DIR": str(tmp_path)})
    assert out.returncode == 1, out.stderr
    assert out.stdout.strip() == "running" and left == before


@pytest.mark.srim
def test_real_missing_output_retried_then_failed(srim_dir, tmp_path, monkeypatch, runners):
    # SRIM にはわざと失敗させる操作が無いので、本物の実行のあとに出力を消して「出力が無い」状態を作る
    orig_collect, orig_start, started = TrimRun.collect, TrimRun.start, []

    def collect_and_drop(self, dest):
        orig_collect(self, dest)
        (Path(dest) / "VACANCY.txt").unlink(missing_ok=True)

    def start(self):
        started.append(self.inp.seed)
        orig_start(self)
    monkeypatch.setattr(TrimRun, "collect", collect_and_drop)
    monkeypatch.setattr(TrimRun, "start", start)
    r = runners(srim_dir, tmp_path / "w", tmp_path / "o", workers=1)
    r.start([job("A", 10, split=False, seed=500)])
    r.wait()
    j = r.status()["jobs"][0]
    assert j["state"] == "failed" and "VACANCY" in render(j["error"])
    assert len(started) == 2 and started[0] == 500 and started[1] != 500
    assert [c.state for c in r.chunks("A")] == ["failed"] and r.chunks("A")[0].seed == started[1]
    assert _seed_of(Path(j["out_dir"]) / "chunks" / "c001" / "TRIM.IN") == started[1]
    assert not (Path(j["out_dir"]) / "merged").exists() and r.status()["state"] == "done"


@pytest.mark.srim
def test_real_retry_succeeds_and_other_jobs_continue(srim_dir, tmp_path, monkeypatch, runners):
    orig_collect, dropped = TrimRun.collect, []

    def collect(self, dest):
        orig_collect(self, dest)
        name = Path(dest).parents[1].name
        if name.endswith("_bad") or (name.endswith("_once") and "once" not in dropped):
            dropped.append(name.rsplit("_", 1)[1])
            (Path(dest) / "VACANCY.txt").unlink()
    monkeypatch.setattr(TrimRun, "collect", collect)
    r = runners(srim_dir, tmp_path / "w", tmp_path / "o", workers=2)
    r.start([job("bad", 5, split=False), job("once", 5, split=False), job("ok", 5, split=False)])
    r.wait()
    st = {j["name"]: j for j in r.status()["jobs"]}
    assert st["bad"]["state"] == "failed" and st["once"]["state"] == "done" and st["ok"]["state"] == "done"
    assert read_total_ions((Path(st["once"]["out_dir"]) / "merged" / "VACANCY.txt").read_text()) == 5
    assert dropped.count("bad") == 2 and dropped.count("once") == 1


@pytest.mark.srim
def test_real_nonzero_exit_code_fails_job(srim_dir, tmp_path, monkeypatch, runners):
    orig_poll = TrimRun.poll
    monkeypatch.setattr(TrimRun, "poll", lambda self: None if (c := orig_poll(self)) is None else (c or 3))
    r = runners(srim_dir, tmp_path / "w", tmp_path / "o", workers=1)
    r.start([job("A", 5, split=False)])
    r.wait()
    j = r.status()["jobs"][0]
    assert j["state"] == "failed" and "終了コード 3" in render(j["error"])


@pytest.mark.srim
def test_real_merge_or_hook_error_fails_job(srim_dir, tmp_path, monkeypatch, runners):
    orig_merge = scheduler.merge_job

    def merge(dirs, ions, dest):
        if Path(dest).parent.name.endswith("_M"):
            raise MergeError("チャンク 1 の行数が違います（テスト）")
        return orig_merge(dirs, ions, dest)

    def hook(self, j, chunks, d):
        if j.name == "H":
            raise ValueError("profile failed")
    monkeypatch.setattr(scheduler, "merge_job", merge)
    monkeypatch.setattr(Runner, "_on_job_merged", hook)
    r = runners(srim_dir, tmp_path / "w", tmp_path / "o", workers=2)
    r.start([job("M", 5, split=False), job("H", 5, split=False)])
    r.wait()
    st = {j["name"]: j for j in r.status()["jobs"]}
    assert st["M"]["state"] == "failed" and st["M"]["error"] == "チャンク 1 の行数が違います（テスト）"
    assert st["H"]["state"] == "failed" and render(st["H"]["error"], "ja") == "合算後の処理に失敗しました: profile failed"


class _DialogTrim(_FakeTrim):
    """エラーのダイアログを出して止まる TRIM。見張り（check_dialog）が読むと止まる。"""
    starts_n = 0

    def start(self):
        super().start()
        _DialogTrim.starts_n += 1
        self.error_text = None

    def check_dialog(self):
        self.error_text = "TRIM がエラーを出しました：Run-time error '62'（TRIM）"
        return self.error_text

    def poll(self):
        return 1 if self.error_text else None


def test_error_dialog_fails_chunk_with_text_and_no_retry(tmp_path, monkeypatch):
    j = job("A", 20)
    p = _fake_run_env(tmp_path, monkeypatch, {speed_key(j.inp): {"sec_per_ion": 0.001, "overhead_sec": 0.0}})
    monkeypatch.setattr(scheduler, "TrimRun", _DialogTrim)
    monkeypatch.setattr(scheduler, "DIALOG_CHECK_SEC", 0.05)
    monkeypatch.setattr(Runner, "_collect", staticmethod(lambda run, dest, code: scheduler._exit_reason(run, code, "x")))
    _DialogTrim.starts_n = 0
    r = Runner(tmp_path, tmp_path / "w", tmp_path / "o", 1, speeds_path=p)
    r.start([j])
    r.wait(30)
    st = r.status()["jobs"][0]
    assert st["state"] == "failed" and "TRIM がエラーを出しました：Run-time error '62'" in render(st["error"])
    assert render(st["error"]).startswith("チャンク 1 で") and _DialogTrim.starts_n == 1
    assert "hidden" in r.status()["background"]


def test_exit_reason_prefers_dialog_text():
    class R:
        error_text = None
    assert scheduler._exit_reason(R(), 3, "試走で TRIM が異常終了しました") == "試走で TRIM が異常終了しました（終了コード 3）"
    R.error_text = "TRIM がエラーを出しました：x"
    assert scheduler._exit_reason(R(), 1, "y") == "TRIM がエラーを出しました：x"


def test_pool_threads_capped_at_largest_job_conc(tmp_path, monkeypatch):
    """同時本数 2 のジョブだけなら、上限 8 でもスレッドと作業フォルダは 2 つ（deferred: Task 6b）。"""
    kp = job("K", 360)
    p = _fake_run_env(tmp_path, monkeypatch, {
        speed_key(kp.inp): {"sec_per_ion": 0.001, "overhead_sec": 0.0, "best_conc": 2, "curve": {"1": 1.0, "2": 2.0}}})
    slots = []
    monkeypatch.setattr(scheduler, "prepare_worker",
                        lambda s, w, i, runtime_dll=None: slots.append(i) or tmp_path / f"w{i:02d}")
    r = Runner(tmp_path, tmp_path / "w", tmp_path / "o", 8, speeds_path=p)
    r.start([kp])
    r.wait(30)
    assert r.status()["state"] == "done" and len(r.chunks("K")) > 2
    assert sorted(slots) == [1, 2]


@pytest.mark.parametrize("name", ["CON", "nul", "Com1", "lpt9", "aux.txt", "PRN.x.y"])
def test_safe_name_avoids_windows_reserved_names(name):
    got = scheduler._safe_name(name)
    assert got.split(".")[0].upper() not in scheduler._WIN_RESERVED and got != name
    assert scheduler._safe_name("calc-1a2b") == "calc-1a2b" and scheduler._safe_name("CONSOLE") == "CONSOLE"


def test_save_speeds_keeps_other_runners_keys(tmp_path):
    """別の Runner が後から保存したキーを、自分の保存で消さない（deferred: Task 6 last-writer-wins）。"""
    p = _with_speeds(tmp_path, {"mine": {"sec_per_ion": 0.02, "overhead_sec": 0.9}})
    r = Runner(tmp_path, tmp_path / "w", tmp_path / "o", 2, speeds_path=p)
    p.write_text(json.dumps({"mine": {"sec_per_ion": 0.02, "overhead_sec": 0.9},
                             "other": {"sec_per_ion": 0.05, "overhead_sec": 1.0}}))
    r._speeds["mine"] = {"sec_per_ion": 0.01, "overhead_sec": 0.8}
    r._save_speeds()
    data = json.loads(p.read_text())
    assert data["mine"]["sec_per_ion"] == 0.01 and data["other"]["sec_per_ion"] == 0.05


def test_merge_of_chunks_with_different_target_fails_job_without_merged_dir(tmp_path):
    """規則 7：TRIM.IN の違うチャンクは合算せず、ジョブを失敗にして merged/ を残さない。"""
    from srim_studio.core.trimin import write_trim_in
    fix = ROOT / "tests" / "fixtures"
    j = job("A", 400)
    chunks = [scheduler.Chunk("A", 1, 100, 11, state="done"), scheduler.Chunk("A", 2, 300, 12, state="done")]
    job_dir = tmp_path / "o" / "A"
    other = replace(j.inp, beam=replace(j.inp.beam, energy_keV=2000.0))
    for c, src, inp in zip(chunks, ("chunkA", "chunkB"), (j.inp, other)):
        d = job_dir / "chunks" / f"c{c.index:03d}"
        shutil.copytree(fix / src, d)
        (d / "TRIM.IN").write_bytes(write_trim_in(replace(inp, n_ions=c.n_ions, seed=c.seed)).encode("latin-1"))
    r = Runner(tmp_path / "noSRIM", tmp_path / "w", tmp_path / "o", 2)
    rec = scheduler._JobRec(j, speed_key(j.inp), chunks, job_dir, next_seed=13)
    rec.state = "merging"
    called = []
    r._on_job_merged = lambda *a: called.append(a)
    r._merge(rec)
    assert rec.state == "failed" and "TRIM.IN: チャンク 2 の「Energy [keV]」がチャンク 1 と違います" in render(rec.error)
    assert not called and not (job_dir / "merged").exists() and not (job_dir / "merged.tmp").exists()


@pytest.mark.srim
def test_real_full_cascade_chunks_pass_the_same_target_check(srim_dir, tmp_path, runners):
    """規則 7 の比べ方が本物の出力（フルカスケード・複数チャンク）を誤って止めないこと。"""
    r = runners(srim_dir, tmp_path / "w", tmp_path / "o", workers=2)
    r.start([job("F", 4, calc=2)])
    r.wait()
    j = r.status()["jobs"][0]
    assert j["state"] == "done", j["error"]
    d = Path(j["out_dir"])
    assert len(list(d.glob("chunks/c*/TRIM.IN"))) >= 2
    assert read_total_ions((d / "merged" / "VACANCY.txt").read_text(encoding="latin-1")) == 4
