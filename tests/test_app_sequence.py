"""backend.seq：シーケンスのタブ・並び・すべて実行のキュー・実行の履歴（偽の Runner）。"""
from fakes import FakeRunner

from srim_studio.core.workspace import sequence_of


def make(b, n_ions):
    mid = next(m.id for m in b.ws.materials.values() if m.name == "SiO2")
    bid = next(iter(b.ws.beams))
    out = []
    for n in n_ions:
        cid = b.createCalcs([mid], [bid])[0]
        assert b.edit("calc", [cid], "n_ions", n) == ""
        out.append(cid)
    return out


def test_new_calcs_land_unplaced_in_current_tab(backend_fake):
    b = backend_fake
    seq = b.seq
    assert len(seq.tabs) == 1
    ids = make(b, [1000, 2000])
    s = seq.current()
    assert s.unplaced == ids and s.order() == []
    seq.addToSequence(ids)
    assert s.order() == ids and s.unplaced == []
    info = seq.info
    assert info["batchCount"] == 2 and info["groups"][0]["rows"][0]["num"] == 1


def test_tabs_open_close_cycle(backend_fake):
    seq = backend_fake.seq
    make(backend_fake, [1000])           # 中身のあるタブは閉じても残る（空なら消える）
    first = seq.currentId
    sid = seq.newSequence()
    assert seq.currentId == sid and [t["id"] for t in seq.tabs] == [first, sid]
    seq.cycleTab(1)
    assert seq.currentId == first
    seq.closeTab(first)
    assert seq.currentId == sid and len(seq.tabs) == 1
    seq.closeTab(sid)                    # 最後の 1 枚を閉じると新しい空のタブ
    assert len(seq.tabs) == 1 and seq.currentId != sid
    seq.openTab(first)
    assert seq.currentId == first


def test_reorder_group_and_threads(backend_fake):
    b = backend_fake
    seq = b.seq
    ids = make(b, [1000, 2000, 3000])
    seq.addToSequence(ids)
    seq.moveBatch(ids[2], -1)
    assert seq.current().order() == [ids[0], ids[2], ids[1]]
    gid = seq.groupBatches([ids[1]])
    assert gid and len(seq.info["groups"]) == 2
    seq.setOnFailure(gid, "stop")
    assert seq.current().group(gid).on_failure == "stop"
    seq.setThreads([ids[0]], 3)
    assert b.ws.calcs[ids[0]].threads == 3 and seq.info["groups"][0]["rows"][0]["threads"] == 3
    seq.placeAt(ids[1], 0)
    assert seq.current().order()[0] == ids[1]


def test_saved_and_reloaded(backend_fake):
    from srim_studio.core.workspace import Workspace
    b = backend_fake
    ids = make(b, [1000])
    b.seq.addToSequence(ids)
    b._save()
    ws = Workspace(b.ws.path)
    assert ws.load() is None and sequence_of(ws, ids[0]) is not None
    assert ws.ui["currentSeq"] == b.seq.currentId


def test_run_all_runs_batches_one_at_a_time_in_order(backend_fake, qtbot):
    b = backend_fake
    starts = []
    real = FakeRunner.start

    def spy(self, jobs):
        starts.append([j.name for j in jobs])
        return real(self, jobs)
    FakeRunner.start = spy
    try:
        ids = make(b, [1000, 2000])
        b.seq.addToSequence(list(reversed(ids)))
        assert b.seq.runAll() == ""
        hist = b.seq.history
        assert hist[0]["count"] == 2 and hist[0]["state"] in ("running", "queued")
        qtbot.waitUntil(lambda: all(b.ws.calcs[i].state == "done" for i in ids), timeout=15000)
        qtbot.waitUntil(lambda: b.seq.history[0]["state"] == "done", timeout=5000)
    finally:
        FakeRunner.start = real
    assert len(starts) == 2 and all(len(s) == 1 for s in starts)     # 1 バッチずつ
    assert b.notice["text"].endswith("すべて完了しました") and b.notice["action"] == "open_result"
    h = b.seq.history[0]
    assert h["stateText"] == "完了" and [x["id"] for x in h["batches"]] == list(reversed(ids))
    assert all(x["resultId"] for x in h["batches"])


def test_second_run_waits_for_first(backend_fake, qtbot):
    b = backend_fake
    b._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=0.2, **k)
    a = make(b, [1000])
    b.seq.addToSequence(a)
    assert b.seq.runAll() == ""
    s2 = b.seq.newSequence()
    c = make(b, [1000])
    b.seq.addToSequence(c)
    assert b.seq.runAll() == ""
    assert next(h for h in b.seq.history if h["sequenceId"] == s2)["state"] == "queued" and b.seq.info["queued"]
    qtbot.waitUntil(lambda: b.ws.calcs[c[0]].state == "done", timeout=20000)
    assert b.ws.calcs[a[0]].state == "done" and s2


def test_cancel_stops_rest(backend_fake, qtbot):
    b = backend_fake
    b._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=0.5, **k)
    ids = make(b, [1000, 1000, 1000])
    b.seq.addToSequence(ids)
    with qtbot.waitSignal(b.run.estimateDone, timeout=5000):
        b.run.estimate(ids)
    assert b.seq.runAll() == ""
    qtbot.waitUntil(lambda: b.run.runningCount > 0, timeout=5000)
    b.run.cancel()
    qtbot.waitUntil(lambda: b.seq.history[0]["state"] == "canceled", timeout=10000)
    assert b.ws.calcs[ids[0]].state == "cancelled"
    assert [b.ws.calcs[i].state for i in ids[1:]] == ["draft", "draft"]
    assert b.run.state == "idle"


def test_unestimated_sequence_trials_first(backend_fake, qtbot):
    b = backend_fake
    ids = make(b, [1000])
    b.seq.addToSequence(ids)
    assert b.seq.runAll() == ""
    qtbot.waitUntil(lambda: b.ws.calcs[ids[0]].state == "done", timeout=15000)
    assert b.ws.trials                     # 先に試走した


def test_sequence_from_run_duplicates_into_new_tab(backend_fake, qtbot):
    b = backend_fake
    ids = make(b, [1000])
    b.seq.addToSequence(ids)
    b.seq.runAll()
    qtbot.waitUntil(lambda: b.seq.history and b.seq.history[0]["state"] == "done", timeout=15000)
    sid = b.seq.sequenceFromRun(b.seq.history[0]["id"])
    assert b.seq.currentId == sid
    new = b.seq.current().order()
    assert len(new) == 1 and new[0] != ids[0] and b.ws.calcs[new[0]].state == "draft"


def test_presets_apply_mode_and_ions(backend_fake):
    b = backend_fake
    ids = make(b, [1000])
    assert b.seq.applyPreset("fc", ids) == ""
    assert b.ws.calcs[ids[0]].calc == 2 and b.ws.calcs[ids[0]].n_ions == 5000


def test_direct_run_appears_in_history(backend_fake, qtbot):
    b = backend_fake
    ids = make(b, [1000])
    assert b.run.start(ids) == ""
    qtbot.waitUntil(lambda: b.ws.calcs[ids[0]].state == "done", timeout=15000)
    b._refresh()
    assert any(ids[0] in [x["id"] for x in h["batches"]] for h in b.seq.history)


def test_close_empty_tab_deletes_and_closed_tab_reopens_from_palette(backend_fake):
    b = backend_fake
    seq = b.seq
    empty = seq.newSequence()
    seq.closeTab(empty)
    assert empty not in b.ws.sequences                    # 空のシーケンスは閉じたら消える
    full = seq.newSequence()
    seq.rename(full, "厚さ比較")
    seq.addToSequence(make(b, [1000]))
    seq.closeTab(full)
    assert full in b.ws.sequences and full not in [t["id"] for t in seq.tabs]
    items = [i for g in b.commands("厚さ") for i in g["items"]]
    hit = next(i for i in items if i["id"] == f"seqopen|{full}")
    assert "厚さ比較" in hit["text"]
    assert b.runCommand(hit["id"]) == "" and seq.currentId == full and b.mode == "setup"


def test_rename_sequence_and_group(backend_fake):
    b = backend_fake
    s = b.seq.current()
    b.seq.rename(s.id, "  エネルギー系列 ")
    b.seq.renameGroup(s.groups[0].id, "3 点")
    assert s.title == "エネルギー系列" and s.groups[0].title == "3 点"
    b.seq.rename(s.id, "   ")                             # 空の名前にはしない
    assert s.title == "エネルギー系列"


def test_cancel_also_cancels_waiting_runs(backend_fake, qtbot):
    b = backend_fake
    b._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=0.5, **k)
    a = make(b, [1000])
    b.seq.addToSequence(a)
    with qtbot.waitSignal(b.run.estimateDone, timeout=5000):
        b.run.estimate(a)
    assert b.seq.runAll() == ""
    s2 = b.seq.newSequence()
    c = make(b, [1000])
    b.seq.addToSequence(c)
    assert b.seq.runAll() == ""
    qtbot.waitUntil(lambda: b.run.runningCount > 0, timeout=5000)
    b.run.cancel()
    qtbot.waitUntil(lambda: b.run.state == "idle" and b.seq._queue is None, timeout=10000)
    states = {h["sequenceId"]: h["state"] for h in b.seq.history}
    assert states[s2] == "canceled" and b.ws.calcs[c[0]].state == "draft"
    assert not b.seq.info["queued"]


def test_history_does_not_rebuild_on_every_tick(backend_fake, qtbot):
    b = backend_fake
    b._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=0.4, **k)
    ids = make(b, [1000])
    b.seq.addToSequence(ids)
    with qtbot.waitSignal(b.run.estimateDone, timeout=5000):
        b.run.estimate(ids)
    assert b.seq.runAll() == ""
    qtbot.waitUntil(lambda: b.run.runningCount > 0, timeout=5000)
    n = []
    b.seq.changed.connect(lambda: n.append(1))
    ticks = []
    b.run.changed.connect(lambda: ticks.append(1))
    qtbot.wait(1200)
    assert len(ticks) >= 2 and len(n) < len(ticks)        # 500 ms ごとの進み具合では一覧を作り直さない
    qtbot.waitUntil(lambda: b.run.state == "idle", timeout=10000)


# ---- 本物の SRIM：2 バッチのシーケンスを、すべて実行 ----

import pytest  # noqa: E402


@pytest.fixture
def backend_real_seq(qapp, tmp_path, srim_dir, monkeypatch):
    from srim_studio.app.backend import Backend
    from srim_studio.core.config import Config
    from srim_studio.core.workspace import Workspace
    monkeypatch.delenv("SRIM_STUDIO_SRIM_DIR", raising=False)
    ws = Workspace(tmp_path / "ws" / "workspace.json")
    ws.seed()
    cfg = Config(srim_dir=str(srim_dir), work_dir=str(tmp_path / "work"), out_dir=str(tmp_path / "out"), workers=2)
    b = Backend(ws, cfg)
    try:
        yield b
    finally:
        b.seq.shutdown()
        b.run.shutdown(timeout=30)        # 走っている TRIM を止めて残さない（Runner の job object も閉じる）


@pytest.mark.srim
def test_real_two_batch_sequence(backend_real_seq, qtbot):
    b = backend_real_seq
    mid = next(m.id for m in b.ws.materials.values() if m.name == "SiO2")
    bid = b.create("beam")
    assert b.edit("beam", [bid], "ion", "Si") == "" and b.edit("beam", [bid], "energy_keV", 3000) == ""
    ids = [b.createCalcs([mid], [bid])[0] for _ in range(2)]
    for cid, n in zip(ids, (200, 300)):
        assert b.edit("calc", [cid], "n_ions", n) == ""
    b.seq.setThreads(ids, 2)
    b.seq.addToSequence(ids)
    assert b.seq.runAll() == ""
    qtbot.waitUntil(lambda: b.seq.history and b.seq.history[0]["state"] in ("done", "failed", "canceled")
                    and b.run.state == "idle", timeout=600_000)
    h = b.seq.history[0]
    assert h["state"] == "done" and [x["id"] for x in h["batches"]] == ids
    assert all(b.ws.calcs[i].state == "done" and x["resultId"] for i, x in zip(ids, h["batches"]))
    assert b.ws.calcs[ids[0]].snapshot["threads"] == 2
