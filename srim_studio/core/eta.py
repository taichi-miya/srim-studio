"""実行前の所要時間の見積もり（R4：チャンクごとの起動時間を含むので、ワーカーを倍にしても半分にはならない）。
同時本数は分割の図・実行と同じ resolve_conc で決める（手動はちょうどその本数、おまかせは所要が一番短い本数。上限 workers）。
このPCに合う並列数（advise_conc・predict_wall）は scheduler にあり、ここから使えるように名前を出しておく。"""
from __future__ import annotations

from datetime import datetime, timedelta

from .scheduler import (TIE, Job, advise_conc, conc_basis, conc_speed, plan_chunks, predict_wall,  # noqa: F401
                        resolve_conc, run_eta, speed_key)


def job_seconds(job: Job, speeds: dict[str, dict], workers: int) -> float | None:
    """そのジョブだけを回したときの秒。速さが分からなければ None。workers はおまかせの上限。"""
    key = speed_key(job.inp)
    sp = speeds.get(key)
    if not sp or not sp.get("sec_per_ion"):
        return None
    conc, sec = resolve_conc(job, sp, workers)
    o = conc_speed(sp, conc)[0]
    chunks = plan_chunks(job, conc, sec, 1)
    return run_eta([(key, c.n_ions, None) for c in chunks], {key: {"sec_per_ion": sec, "overhead_sec": o}}, conc)


def batch_eta(jobs: list[Job], speeds: dict[str, dict], workers: int, now: datetime) -> dict:
    """キューの順に積み上げた完了見込み。速さが分からないジョブがあれば、全体の秒と時刻は None。"""
    per_job, missing, acc, ok = [], [], 0.0, True
    for j in jobs:
        s = job_seconds(j, speeds, workers)
        if s is None:
            missing.append(j.name)
            ok = False
        elif ok:
            acc += s
        per_job.append({"id": j.id, "seconds": s,
                        "finish_at": now + timedelta(seconds=acc) if ok and s is not None else None})
    return {"per_job": per_job, "total_sec": acc if ok else None,
            "finish_at": now + timedelta(seconds=acc) if ok else None, "missing": missing}
