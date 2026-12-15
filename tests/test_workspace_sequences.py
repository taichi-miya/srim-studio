"""情報設計 v2：シーケンス・実行の保存と、前の版のワークスペースからの移し替え。バッチの並列数。"""
from datetime import datetime

from srim_studio.core.batch import JobSpec, to_job
from srim_studio.core.eta import job_seconds
from srim_studio.core.scheduler import Job, effective_conc, job_cap, resolve_conc
from srim_studio.core.sequence import new_run, new_sequence
from srim_studio.core.workspace import (MIGRATED_TITLE, CalcObj, Workspace, migrate_sequences, run_of,
                                        sequence_of, to_jobspec)

NOW = datetime(2026, 12, 11, 14, 20)


def _ws(tmp_path):
    ws = Workspace(tmp_path / "w.json")
    ws.seed()
    mid, bid = next(iter(ws.materials)), next(iter(ws.beams))
    return ws, mid, bid


def test_sequences_runs_ui_roundtrip(tmp_path):
    ws, mid, bid = _ws(tmp_path)
    ws.calcs["c1"] = CalcObj("c1", mid, bid, threads=4, created_at="2026-12-11T10:00:00")
    s = new_sequence("エネルギー系列", NOW)
    s.place("c1")
    ws.sequences[s.id] = s
    r = new_run("エネルギー系列", ["c1"], s.id, NOW)
    ws.runs[r.id] = r
    ws.ui = {"mode": "setup", "step": 2}
    ws.save()
    ws2 = Workspace(tmp_path / "w.json")
    assert ws2.load() is None
    assert ws2.sequences == ws.sequences and ws2.runs == ws.runs and ws2.ui == ws.ui
    assert ws2.calcs["c1"].threads == 4


def test_old_file_without_v2_keys_loads(tmp_path):
    ws, mid, bid = _ws(tmp_path)
    ws.save()
    import json
    d = json.loads((tmp_path / "w.json").read_text(encoding="utf-8"))
    for k in ("sequences", "runs", "ui"):
        d.pop(k)
    (tmp_path / "w.json").write_text(json.dumps(d), encoding="utf-8")
    ws2 = Workspace(tmp_path / "w.json")
    assert ws2.load() is None and ws2.sequences == {} and ws2.runs == {} and ws2.ui == {}


def test_migrate_drafts_into_one_sequence_and_done_into_runs(tmp_path):
    ws, mid, bid = _ws(tmp_path)
    ws.calcs["d1"] = CalcObj("d1", mid, bid, created_at="2026-12-10T10:00:00")
    ws.calcs["d2"] = CalcObj("d2", mid, bid, created_at="2026-12-10T11:00:00")
    ws.calcs["x1"] = CalcObj("x1", mid, bid, state="done", created_at="2026-12-09T09:00:00")
    ws.calcs["f1"] = CalcObj("f1", mid, bid, state="failed", created_at="2026-12-09T10:00:00")
    assert migrate_sequences(ws, NOW)
    seqs = list(ws.sequences.values())
    assert len(seqs) == 1 and seqs[0].title == MIGRATED_TITLE and seqs[0].order() == ["d1", "d2"]
    assert run_of(ws, "x1").state == "done" and run_of(ws, "f1").state == "failed"
    assert run_of(ws, "x1").started_at.startswith("2026-12-09T09")
    assert not migrate_sequences(ws, NOW)          # 2 回目は何もしない


def test_migrate_drops_deleted_ids(tmp_path):
    ws, mid, bid = _ws(tmp_path)
    ws.calcs["a"] = CalcObj("a", mid, bid)
    s = new_sequence("s", NOW)
    s.place("a")
    s.place("gone")
    ws.sequences[s.id] = s
    ws.runs["r"] = new_run("r", ["gone"], s.id, NOW)
    assert migrate_sequences(ws, NOW)
    assert s.order() == ["a"] and ws.runs == {} and sequence_of(ws, "a") is s


def test_batch_threads_reach_job_and_cap_concurrency(tmp_path):
    ws, mid, bid = _ws(tmp_path)
    c = CalcObj("c", mid, bid, threads=3)
    spec = to_jobspec(c, ws, "x")
    assert spec.threads == 3
    j = Job("a", "a", None, threads=3)
    assert job_cap(j, 16) == 3 and job_cap(Job("b", "b", None), 16) == 16 and job_cap(Job("c", "c", None, threads=40), 8) == 40
    sp = {"sec_per_ion": 0.01, "overhead_sec": 0.0, "curve": {"1": 100.0, "2": 190.0, "4": 360.0, "8": 600.0}}
    assert effective_conc(sp, 1, job_cap(j, 16))[0] <= 3
    assert resolve_conc(j, sp, 16)[0] == 3 and resolve_conc(Job("c", "c", None, threads=40), sp, 8)[0] == 40   # 手動はちょうど
    old = JobSpec(**{k: v for k, v in spec.__dict__.items() if k != "threads"})   # 古いスナップショット
    assert old.threads == 0


def test_job_seconds_uses_batch_threads(tmp_path):
    from srim_studio.core.scheduler import speed_key
    from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput
    si = TargetAtom("Si", 14, 28.0855, 1.0, 15.0, 2.0, 4.7)
    inp = TrimInput(Beam("Si", 14, 27.977, 3000.0), [Layer("Si", 30000.0, 2.33, [si])], 30000, calc=1)
    speeds = {speed_key(inp): {"sec_per_ion": 0.01, "overhead_sec": 0.0}}
    one = job_seconds(Job("a", "a", inp, threads=1), speeds, 16)
    many = job_seconds(Job("a", "a", inp), speeds, 16)
    assert one is not None and many is not None and one > many


def test_jobspec_from_dict_tolerates_unknown_and_missing_keys(tmp_path, caplog):
    """版の違う写しも読める：新しい版の鍵（未知）は捨てて記録に残し、古い版で足りない threads は 0。"""
    import json
    import logging
    from dataclasses import asdict

    from srim_studio.core.batch import load_batch
    from srim_studio.core.workspace import duplicate_calc
    ws, mid, bid = _ws(tmp_path)
    c = CalcObj("c", mid, bid, threads=4, state="done", created_at="2026-12-10T10:00:00")
    snap = asdict(to_jobspec(c, ws, "x"))
    newer = {**snap, "degrader": {"slots": 18}}
    with caplog.at_level(logging.INFO):
        assert JobSpec.from_dict(newer).threads == 4
    assert "degrader" in caplog.text
    older = {k: v for k, v in snap.items() if k != "threads"}
    assert JobSpec.from_dict(older).threads == 0
    c.snapshot = newer
    ws.calcs["c"] = c
    d = duplicate_calc(ws, "c", NOW)
    assert d.state == "draft" and d.threads == 4
    p = tmp_path / "b.json"
    p.write_text(json.dumps({"version": 1, "jobs": [newer, older]}), encoding="utf-8")
    assert [s.threads for s in load_batch(p)] == [4, 0]
