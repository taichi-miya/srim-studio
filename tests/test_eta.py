from datetime import datetime, timedelta

import pytest

from srim_studio.core.eta import batch_eta, job_seconds
from srim_studio.core.scheduler import Job, speed_key
from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput

NOW = datetime(2026, 12, 10, 14, 19)


def _job(name, energy=3000.0, n=30000, calc=1):
    si = TargetAtom("Si", 14, 28.0855, 1 / 3, 37.0, 2.0, 4.7)
    o = TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
    return Job(name, name, TrimInput(Beam("Si", 14, 27.977, energy), [Layer("SiO2", 30000.0, 2.65, [si, o])], n,
                                     calc=calc))


JOB30K, JOB30K_B, JOB_UNKNOWN = _job("a"), _job("b"), _job("u", energy=1000.0)
KEY = speed_key(JOB30K.inp)
NO_CONTENTION = {str(c): c / 0.01 for c in (1, 2, 4, 8, 16)}   # 本数に比例して伸びる（秒/イオンは 0.01 のまま）


def SPEEDS(oh, curve=NO_CONTENTION):
    return {KEY: {"sec_per_ion": 0.01, "overhead_sec": oh, "best_conc": 16, "curve": curve}}


def test_job_seconds_r4():
    assert job_seconds(JOB30K, SPEEDS(1.0), 4) == pytest.approx(76.0)    # 4 チャンク（同時 4 本の倍数）：(300+4×1)/4
    assert job_seconds(JOB30K, SPEEDS(1.0), 8) == pytest.approx(38.5)


def test_job_seconds_halves_without_overhead():
    assert job_seconds(JOB30K, SPEEDS(0.0), 8) == pytest.approx(job_seconds(JOB30K, SPEEDS(0.0), 4) / 2)


def test_job_seconds_unknown_speed():
    assert job_seconds(JOB_UNKNOWN, SPEEDS(1.0), 4) is None


def test_eta_uses_effective_conc():
    kp = {"sec_per_ion": 0.01, "overhead_sec": 0.0, "best_conc": 2, "curve": {"1": 100.0, "2": 160.0, "3": 150.0}}
    # 上限 16 でも 2 本で走る：30000 イオン ÷ 160 ions/s
    assert job_seconds(JOB30K, {KEY: kp}, 16) == pytest.approx(30000 / 160.0)
    assert job_seconds(JOB30K, {KEY: kp}, 1) == pytest.approx(30000 / 100.0)
    old = {"sec_per_ion": 0.01, "overhead_sec": 0.0}            # 未調整：K-P は 2 本、秒/イオンは試走の値
    assert job_seconds(JOB30K, {KEY: old}, 16) == pytest.approx(30000 * 0.01 / 2)
    fc = _job("f", calc=2)
    assert job_seconds(fc, {speed_key(fc.inp): old}, 16) == pytest.approx(30000 * 0.01 / 4)


def test_batch_eta_cumulative_and_missing():
    e = batch_eta([JOB30K, JOB30K_B], SPEEDS(1.0), 4, NOW)
    assert e["per_job"][1]["finish_at"] == NOW + timedelta(seconds=76.0 * 2)
    assert e["total_sec"] == pytest.approx(152.0) and e["finish_at"] == NOW + timedelta(seconds=152.0)
    assert e["missing"] == []
    m = batch_eta([JOB30K, JOB_UNKNOWN], SPEEDS(1.0), 4, NOW)
    assert m["missing"] == [JOB_UNKNOWN.name] and m["total_sec"] is None and m["finish_at"] is None


def test_eta_separates_concurrent_startup():
    """16 本同時の起動の遅れ（split）を、チャンクの起動時間として 1 回だけ足す（イオン数には比例させない）。
    2026-12-11：試し撃ちの総スループットだけで見積もると 40,000 イオンで見積もり ÷ 実測が 1.32 だった。"""
    curve = {"1": 100.0, "8": 600.0, "16": 750.0}
    sp = {"sec_per_ion": 0.0099, "overhead_sec": 0.3, "best_conc": 16, "curve": curve, "ladder": [1, 8, 16]}
    j40, j10 = _job("k40", n=40000), _job("k10", n=10000)
    old40, old10 = job_seconds(j40, {KEY: sp}, 16), job_seconds(j10, {KEY: sp}, 16)
    assert old40 == pytest.approx(2500 * 16 / 750 + 0.3)              # 53.6 s（実測 40.3 s）
    split = {**sp, "split": {"16": [3.0, 0.0145]}}
    new40, new10 = job_seconds(j40, {KEY: split}, 16), job_seconds(j10, {KEY: split}, 16)
    assert new40 == pytest.approx(3.0 + 2500 * 0.0145) and new10 == pytest.approx(3.0 + 625 * 0.0145)
    assert 0.7 <= new40 / 40.3 <= 1.3 and 0.7 <= new10 / 14.3 <= 1.3 and old40 / 40.3 > 1.3
    # 分かれていない本数（8）は、すすめる並列数と同じ式（起動は測った点の間を直線で見込む。predict_wall）。
    # 2026-12-15 から実行・絵・所要が同じ resolve_conc を使うので、所要もこの式。前の式（起動は 1 本ずつの値）とは 1 割以内
    from srim_studio.core.eta import predict_wall
    s8 = job_seconds(j10, {KEY: split}, 8)
    assert s8 == pytest.approx(predict_wall(j10, split, 8)) and abs(s8 / (10000 / 600.0 + 0.3) - 1) < 0.1
