from datetime import datetime

from srim_studio.core.sequence import (RunRecord, Sequence, SequenceQueue, new_run, new_sequence, run_state,
                                       schedule)

T0 = datetime(2026, 12, 11, 15, 52)


def seq3():
    s = new_sequence("エネルギー系列", T0)
    for b in ("a", "b", "c"):
        s.place(b)
    return s


def test_new_sequence_has_one_group_and_place_appends():
    s = seq3()
    assert len(s.groups) == 1 and s.order() == ["a", "b", "c"]
    assert s.groups[0].title == "グループ 1"


def test_unplaced_then_place_at_index():
    s = seq3()
    s.add_unplaced("x")
    assert "x" in s and s.order() == ["a", "b", "c"] and s.all_ids()[-1] == "x"
    s.place("x", s.groups[0].id, 1)
    assert s.order() == ["a", "x", "b", "c"] and s.unplaced == []
    s.add_unplaced("a")                 # 既に入っているものは未配置にしない
    assert s.unplaced == []


def test_move_within_and_across_groups():
    s = seq3()
    g2 = s.add_group("材料を比べる")
    s.place("d", g2.id)
    assert s.move("c", 1) and s.order() == ["a", "b", "c", "d"] and s.group_of("c") is g2
    assert s.move("c", -1) and s.group_of("c") is s.groups[0] and s.order() == ["a", "b", "c", "d"]
    assert s.move("a", 1) and s.order() == ["b", "a", "c", "d"]
    assert not s.move("b", -1)          # 先頭より前には行かない
    assert not s.move("zz", 1)


def test_group_batches_and_drop_empty():
    s = seq3()
    g = s.group_batches(["b", "c"], "あと 2 つ")
    assert g.title == "あと 2 つ" and [x.batch_ids for x in s.groups] == [["a"], ["b", "c"]]
    g1 = s.group_batches(["a"])
    assert s.order() == ["a", "b", "c"] and len(s.groups) == 2 and s.groups[0] is g1


def test_move_group():
    s = seq3()
    g2 = s.add_group()
    s.place("d", g2.id)
    assert s.move_group(g2.id, -1) and s.order() == ["d", "a", "b", "c"]
    assert not s.move_group(g2.id, -1)


def test_roundtrip_and_bad_on_failure():
    s = seq3()
    s.groups[0].on_failure = "stop"
    s.add_unplaced("u")
    d = s.to_dict()
    t = Sequence.from_dict(d)
    assert t == s
    d["groups"][0]["on_failure"] = "explode"
    assert Sequence.from_dict(d).groups[0].on_failure == "continue"
    r = new_run("x", ["a", "b"], s.id, T0)
    assert RunRecord.from_dict(r.to_dict()) == r


def test_schedule_times_and_unknown():
    times, total, end = schedule(["a", "b"], {"a": 600, "b": 540}, T0)
    assert total == 1140 and end == datetime(2026, 12, 11, 16, 11)
    assert times[1] == (datetime(2026, 12, 11, 16, 2), end)
    times, total, end = schedule(["a", "x", "b"], {"a": 60, "b": 60}, T0)
    assert times[0] is not None and times[1] is None and times[2] is None and total is None and end is None


def test_run_state():
    assert run_state(["done", "done"]) == "done"
    assert run_state(["done", "running", "draft"]) == "running"
    assert run_state(["done", "draft"]) == "running"
    assert run_state(["draft", "draft"]) == "queued"
    assert run_state(["done", "failed"]) == "failed"
    assert run_state(["done", "cancelled"]) == "canceled"
    assert run_state(["done"], queued=True) == "queued"


def test_queue_runs_in_order_one_at_a_time():
    q = SequenceQueue.from_sequence(seq3())
    assert q.next() == "a" and q.next() is None     # 1 つずつ
    q.mark("a", "done")
    assert q.next() == "b"
    q.mark("b", "failed")                           # 続ける（既定）
    assert q.next() == "c"
    q.mark("c", "done")
    assert q.done and q.next() is None
    assert q.counts()["done"] == 2 and q.counts()["failed"] == 1


def test_queue_stop_on_failure_skips_rest():
    s = seq3()
    s.groups[0].on_failure = "stop"
    q = SequenceQueue.from_sequence(s)
    q.mark(q.next(), "failed")
    assert q.done and q.states == {"a": "failed", "b": "skipped", "c": "skipped"} and q.stopped_reason


def test_queue_cancel_and_runnable_filter():
    q = SequenceQueue.from_sequence(seq3(), runnable={"b", "c"})
    assert q.next() == "b"
    q.cancel()
    assert q.states["c"] == "cancelled" and not q.done
    q.mark("b", "cancelled")
    assert q.done and q.remaining() == []
