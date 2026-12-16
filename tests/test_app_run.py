import os
import time

import pytest
from fakes import FakeRunner


def fake(b):
    """この Backend が最後に作った Runner（まだ作っていなければ None）。"""
    return b.run._runner


def state_of(b, cid):
    return b.ws.calcs[cid].state


def result_dir_of(b, cid):
    return os.path.normcase(os.path.abspath(b.ws.calcs[cid].result_dir))


def result_paths(b):
    return list(b._results)


def make_calcs(b, n_ions):
    mid = next(m.id for m in b.ws.materials.values() if m.name == "SiO2")
    bid = next(iter(b.ws.beams))
    out = []
    for n in n_ions:
        cid = b.createCalcs([mid], [bid])[0]
        assert b.edit("calc", [cid], "n_ions", n) == ""
        out.append(cid)
    return out


@pytest.fixture
def two_calcs(backend_fake):
    return make_calcs(backend_fake, [30000, 30000])


@pytest.fixture
def c1(two_calcs):
    return two_calcs[0]


@pytest.fixture
def two_estimated(backend_fake, two_calcs, qtbot):
    with qtbot.waitSignal(backend_fake.run.estimateDone, timeout=5000):
        assert backend_fake.run.estimate(two_calcs) == ""
    return two_calcs


@pytest.fixture
def calc_zero_ions(backend_fake, c1):
    backend_fake.ws.calcs[c1].n_ions = 0
    return c1


@pytest.fixture
def running(backend_fake, two_calcs, qtbot):
    """ゆっくり進む偽の Runner で実行中にしておく。"""
    backend_fake._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=0.5, **k)
    assert backend_fake.run.start(two_calcs) == ""
    qtbot.waitUntil(lambda: backend_fake.run.runningCount > 0, timeout=5000)
    return two_calcs


def test_estimate_for_r4(backend_fake, two_estimated):
    # おまかせのバッチ：本数の上限は設定の並列数（絵・実行と同じ。estimateFor の workers 引数ではない。2026-12-15）
    backend_fake.workers = 4
    a = backend_fake.run.estimateFor(two_estimated, 4)
    backend_fake.workers = 8
    b = backend_fake.run.estimateFor(two_estimated, 8)
    assert a["perCalc"][0]["minutes"] == round(76.0 / 60) and b["totalMinutes"] < a["totalMinutes"]
    assert a["missing"] == [] and a["finishAtText"] != "—"


def test_estimate_for_unmeasured_lists_missing(backend_fake, two_calcs):
    r = backend_fake.run.estimateFor(two_calcs, 4)
    assert r["totalMinutes"] == -1 and r["finishAtText"] == "—" and len(r["missing"]) == 2
    assert r["trialText"] == ""


def test_trial_text_and_trials_saved(backend_fake, two_estimated):
    t = backend_fake.run.estimateFor(two_estimated, 4)["trialText"]
    assert t.startswith("見積もり 200 個 × 2 件（") and t.endswith("）")
    assert len(backend_fake.ws.trials) == 1       # 同じ材料・ビームなので速さのキーは 1 つ
    assert backend_fake._state_label(backend_fake.ws.calcs[two_estimated[0]]) == "見積もり済み"
    assert backend_fake.ws.calcs[two_estimated[0]].state == "draft"


def test_slider_does_not_retrial(backend_fake, two_calcs, qtbot):
    with qtbot.waitSignal(backend_fake.run.estimateDone, timeout=5000):
        assert backend_fake.run.estimate(two_calcs) == ""
    for w in (2, 8, 16):
        backend_fake.run.estimateFor(two_calcs, w)
    assert fake(backend_fake).calls["estimate"] == 1


def test_validate_before_start(backend_fake, calc_zero_ions):
    msg = backend_fake.run.start([calc_zero_ions])
    assert "イオン数は 1 以上" in msg and fake(backend_fake) is None
    assert backend_fake.notice["tone"] == "danger" and backend_fake.notice["anchor"] == "start"
    assert state_of(backend_fake, calc_zero_ions) == "draft"


def test_checks_srim_and_work_dir(backend_fake, c1):
    backend_fake._cfg.work_dir = "C:\\Users\\x\\OneDrive\\work"
    assert "OneDrive" in backend_fake.run.estimate([c1]) and fake(backend_fake) is None
    backend_fake._cfg.work_dir = ""
    assert "作業フォルダ" in backend_fake.run.start([c1])
    backend_fake._cfg.srim_dir = ""
    assert "SRIM" in backend_fake.run.start([c1]) and fake(backend_fake) is None


def test_duplicate_runs_with_original(backend_fake, c1):
    d = backend_fake.duplicate("calc", [c1])[0]
    assert backend_fake.run.start([c1, d]) == ""


def test_cancel_does_not_block_ui(backend_fake, running, monkeypatch):
    monkeypatch.setattr(FakeRunner, "cancel", lambda self: time.sleep(1.0))
    t0 = time.perf_counter()
    backend_fake.run.cancel()
    assert time.perf_counter() - t0 < 0.1
    monkeypatch.undo()                      # 本物の cancel に戻して、偽の Runner のスレッドを残さず止める
    backend_fake.run.shutdown(timeout=5)
    assert fake(backend_fake).status()["state"] == "cancelled"


def test_cancel_marks_calcs_cancelled(backend_fake, running, qtbot):
    backend_fake.run.cancel()
    qtbot.waitUntil(lambda: backend_fake.run.state == "idle", timeout=10_000)
    assert [state_of(backend_fake, c) for c in running] == ["cancelled", "cancelled"]
    assert backend_fake.notice["text"].startswith("中止しました")


def test_progress_and_done(backend_fake, two_calcs, qtbot):
    backend_fake.run.start(two_calcs)
    qtbot.waitUntil(lambda: backend_fake.run.runningCount + backend_fake.run.waitingCount == 2, timeout=3000)
    qtbot.waitUntil(lambda: backend_fake.run.state == "idle", timeout=10_000)
    assert all(state_of(backend_fake, c) == "done" for c in two_calcs) and backend_fake.results.count == 2
    assert backend_fake.run.progress == 1.0 and backend_fake.notice["text"] == "完了しました"
    assert backend_fake.notice["action"] == "open_result"
    assert all(result_dir_of(backend_fake, c) in result_paths(backend_fake) for c in two_calcs)
    assert backend_fake.ws.calcs[two_calcs[0]].snapshot["n_ions"] == 30000


def test_status_bar_values_while_running(backend_fake, running, qtbot):
    qtbot.waitUntil(lambda: backend_fake.run.remainingMin >= 0, timeout=5000)
    assert backend_fake.run.finishAtText != "—"
    assert [j["calcId"] for j in backend_fake.run.jobs] == running
    assert 0.0 <= backend_fake.run.progress <= 1.0


def test_estimate_during_run_rejected(backend_fake, running):
    assert "実行中" in backend_fake.run.estimate([running[0]])
    assert "実行中" in backend_fake.run.start([running[1]])


def test_shutdown_cancels_and_settles_states(backend_fake, running):
    backend_fake.shutdown()
    assert fake(backend_fake).status()["state"] == "cancelled"
    assert [state_of(backend_fake, c) for c in running] == ["cancelled", "cancelled"]
    assert backend_fake.run.state == "idle"


def test_start_failure_restores_calcs(backend_fake, c1, qtbot, monkeypatch):
    from srim_studio.core.scheduler import SchedulerError

    def boom(self, jobs):
        raise SchedulerError("ワーカーを用意できません")
    monkeypatch.setattr(FakeRunner, "start", boom)
    backend_fake.run.start([c1])
    qtbot.waitUntil(lambda: backend_fake.run.state == "idle", timeout=3000)
    assert state_of(backend_fake, c1) == "draft" and backend_fake.ws.calcs[c1].snapshot is None
    assert "ワーカーを用意できません" in backend_fake.notice["text"]


def test_run_commands(backend_fake, two_calcs, qtbot):
    b = backend_fake
    b.currentKind = "calc"
    b._set_selection("calc", two_calcs)

    def texts():
        return {i["id"]: i["text"] for g in b.commands("") for i in g["items"]}
    assert texts()["run.estimate"] == "選んだ 2 件を見積もる"
    assert texts()["run.start"] == "選んだ 2 件を実行"            # 見積もる前から出す（実行が先に見積もる）
    with qtbot.waitSignal(b.run.estimateDone, timeout=5000):
        assert b.runCommand("run.estimate") == ""
    assert "run.cancel" not in texts()
    assert b.runCommand("run.start") == ""
    qtbot.waitUntil(lambda: b.run.state == "running", timeout=3000)
    assert texts()["run.cancel"] == "実行中の計算を中止"
    assert len(b.ws.runs) == 1 and set(next(iter(b.ws.runs.values())).batch_ids) == set(two_calcs)   # 履歴に 1 行
    cmd = next(i for g in b.commands("中止") for i in g["items"] if i["id"] == "run.cancel")
    assert cmd["danger"] and cmd["confirm"]
    assert b.runCommand("run.estimate") == "いまは実行できません"


def test_stale_running_calcs_recovered_at_startup(backend_fake, c1):
    from srim_studio.app.backend import Backend
    backend_fake.ws.calcs[c1].state = "running"
    b2 = Backend(backend_fake.ws, backend_fake._cfg, backend_fake._atomdata, runner_factory=FakeRunner)
    assert b2.ws.calcs[c1].state == "cancelled"
    assert b2.edit("calc", [c1], "n_ions", 100) == ""
    b2.remove("calc", [c1])
    assert c1 not in b2.ws.calcs


def test_cancel_before_estimate_begins_is_not_lost(backend_fake, c1, qtbot, monkeypatch):
    orig = FakeRunner.estimate

    def late(self, jobs):
        time.sleep(0.3)                     # Runner がまだ idle のうちに cancel が届く
        return orig(self, jobs)
    monkeypatch.setattr(FakeRunner, "estimate", late)
    backend_fake._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=1.0, **k)
    assert backend_fake.run.estimate([c1]) == ""
    backend_fake.run.cancel()
    with qtbot.waitSignal(backend_fake.run.estimateFailed, timeout=5000) as s:
        pass
    assert s.args[0] == "cancelled" and "中止" in s.args[1] and backend_fake.run.state == "idle"
    assert backend_fake.ws.trials == {}


def test_cancel_during_first_self_check_is_immediate(backend_fake, two_calcs, qtbot, monkeypatch):
    """初回の自己確認（start が返る前）は「確認中」と出し、中止はすぐ Runner に届ける。"""
    orig_status = FakeRunner.status

    def checking_start(self, jobs):
        self.calls["start"] += 1
        self._begin("running")
        self._checking = True
        try:
            self._cancel.wait(10)          # 自己確認の TRIM が走っている間
        finally:
            self._checking = False
        with self._lock:
            self._state = "cancelled" if self._cancel.is_set() else "done"

    def status(self):
        return {**orig_status(self), "no_draw": {"active": True, "notice": None,
                                                 "checking": getattr(self, "_checking", False)}}
    monkeypatch.setattr(FakeRunner, "start", checking_start)
    monkeypatch.setattr(FakeRunner, "status", status)
    run = backend_fake.run
    assert run.start(two_calcs) == ""
    qtbot.waitUntil(lambda: run.checking, timeout=5000)
    assert run.state == "running" and not run._started
    t0 = time.perf_counter()
    run.cancel()
    qtbot.waitUntil(lambda: run.state == "idle", timeout=5000)
    assert time.perf_counter() - t0 < 3 and not run.checking
    assert fake(backend_fake).calls["cancel"] >= 1
    assert [state_of(backend_fake, c) for c in two_calcs] == ["cancelled", "cancelled"]


def test_shutdown_during_estimate_stops_it(backend_fake, c1, monkeypatch):
    orig = FakeRunner.estimate

    def late(self, jobs):
        time.sleep(0.3)
        return orig(self, jobs)
    monkeypatch.setattr(FakeRunner, "estimate", late)
    backend_fake._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=1.0, **k)
    assert backend_fake.run.estimate([c1]) == ""
    t0 = time.perf_counter()
    backend_fake.run.shutdown(timeout=5)
    assert time.perf_counter() - t0 < 3 and fake(backend_fake).status()["state"] == "cancelled"


def test_mixed_selection_notes_dropped_calcs(backend_fake, two_calcs, qtbot):
    backend_fake.ws.calcs[two_calcs[1]].state = "done"
    assert backend_fake.run.start(two_calcs) == ""
    assert backend_fake.notice["text"] == "完了済み・実行中の 1 件は除きました"
    qtbot.waitUntil(lambda: backend_fake.run.state == "idle", timeout=10_000)


def test_status_failure_ends_run_as_failed(backend_fake, two_calcs, qtbot, monkeypatch):
    backend_fake._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=0.5, **k)
    assert backend_fake.run.start(two_calcs) == ""
    qtbot.waitUntil(lambda: backend_fake.run._started, timeout=5000)

    def boom(self):
        raise OSError("壊れた")
    monkeypatch.setattr(FakeRunner, "status", boom)
    qtbot.waitUntil(lambda: backend_fake.run.state == "idle", timeout=5000)
    assert [state_of(backend_fake, c) for c in two_calcs] == ["failed", "failed"]
    assert backend_fake.notice["tone"] == "danger" and "壊れた" in backend_fake.notice["text"]
    monkeypatch.undo()


@pytest.fixture
def backend_real(qapp, tmp_path, srim_dir, monkeypatch):
    """本物の Runner と本物の SRIM をつなげた Backend（@pytest.mark.srim のテスト用）。"""
    from srim_studio.app.backend import Backend
    from srim_studio.core.config import Config
    from srim_studio.core.workspace import Workspace
    monkeypatch.delenv("SRIM_STUDIO_SRIM_DIR", raising=False)
    ws = Workspace(tmp_path / "ws" / "workspace.json")
    ws.seed()
    cfg = Config(srim_dir=str(srim_dir), work_dir=str(tmp_path / "work"), out_dir=str(tmp_path / "out"), workers=2)
    b = Backend(ws, cfg)
    yield b
    b.run.shutdown(timeout=30)


@pytest.fixture
def real_calc(backend_real):
    """SiO2 ＋ 3 MeV Si、200 個。"""
    b = backend_real
    mid = next(m.id for m in b.ws.materials.values() if m.name == "SiO2")
    bid = b.create("beam")
    assert b.edit("beam", [bid], "ion", "Si") == "" and b.edit("beam", [bid], "energy_keV", 3000) == ""
    cid = b.createCalcs([mid], [bid])[0]
    assert b.edit("calc", [cid], "n_ions", 200) == ""
    return cid


@pytest.mark.srim
def test_real_estimate_run_done(backend_real, real_calc, qtbot):
    cid = real_calc
    with qtbot.waitSignal(backend_real.run.estimateDone, timeout=120_000):
        assert backend_real.run.estimate([cid]) == ""
    assert backend_real.run.estimateFor([cid], 4)["totalMinutes"] >= 0
    assert backend_real.run.start([cid]) == ""
    qtbot.waitUntil(lambda: state_of(backend_real, cid) == "done", timeout=300_000)
    assert any(r == result_dir_of(backend_real, cid) for r in result_paths(backend_real))


@pytest.mark.srim
def test_real_shutdown_leaves_no_trim(backend_real, real_calc, qtbot, trim_processes):
    cid = real_calc
    before = trim_processes()
    backend_real.edit("calc", [cid], "n_ions", 200000)
    backend_real.run.start([cid])
    qtbot.waitUntil(lambda: backend_real.run.state == "running", timeout=30_000)
    time.sleep(2)
    backend_real.shutdown()
    time.sleep(1)
    assert trim_processes() == before


def test_concurrency_is_effective_value_or_unknown(backend_fake, two_calcs, qtbot):
    b = backend_fake
    assert b.run.concurrency == -1                       # 何も選んでいない
    b.currentKind = "calc"
    b.select("calc", two_calcs[0], "single")
    assert b.run.concurrency == -1                       # 見積もり前は測った値が無い
    with qtbot.waitSignal(b.run.estimateDone, timeout=5000):
        assert b.run.estimate(two_calcs) == ""
    assert b.run.concurrency == 2                        # 偽の曲線は本数に比例。上限 workers=2
    with qtbot.waitSignal(b.run.changed, timeout=1000):
        b.workers = 1
    assert b.run.concurrency == 1
    b.currentKind = "material"
    assert b.run.concurrency == -1                       # 計算を選んでいなければ不明


def test_concurrency_follows_running_jobs(backend_fake, two_estimated, qtbot):
    b = backend_fake
    b._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=0.5, **k)
    assert b.run.start(two_estimated) == ""
    qtbot.waitUntil(lambda: b.run.runningCount > 0, timeout=5000)
    b.currentKind = "material"
    assert b.run.concurrency == 2                        # 選択に関係なく、動いている計算から


def test_estimate_shows_no_draw_notice_once(backend_fake, two_calcs, qtbot):
    """自己確認で描画の停止を自動で切った Runner なら、見積もりの知らせの代わりにその 1 行を出す。"""
    made = []

    def factory(*a, **k):
        r = FakeRunner(*a, **k)
        assert k.get("no_draw") is True               # 設定（既定オン）が Runner に渡る
        r.no_draw_notice = "描画の停止を自動で切りました（確認で結果が一致しませんでした）。通常の速さで計算します"
        made.append(r)
        return r
    backend_fake._runner_factory = factory
    with qtbot.waitSignal(backend_fake.run.estimateDone, timeout=5000):
        assert backend_fake.run.estimate(two_calcs) == ""
    note = backend_fake.run._auto_note(two_calcs)          # おまかせの本数の一言は添える（2026-12-15）
    assert note and backend_fake.notice["text"] == made[0].no_draw_notice.rstrip("。") + note
    assert "\n" not in backend_fake.notice["text"]
    assert backend_fake.run._no_draw_notice(made[0]) == ""    # 同じ Runner では 2 度出さない


def test_status_failure_counts_jobs_already_done(backend_fake, running, qtbot):
    """読めなくなる前に終わっていた計算は、失敗として数えない（deferred: Task 16 _fail_run）。"""
    run = backend_fake.run
    run._timer.stop()
    backend_fake.ws.calcs[running[0]].state = "done"
    run._jobs[0]["state"] = "done"
    with qtbot.waitSignal(run.runFinished, timeout=3000) as sig:
        run._fail_run(OSError("壊れた"))
    assert sig.args[0] == {"done": 1, "failed": 1, "cancelled": 0}
    assert [state_of(backend_fake, c) for c in running] == ["done", "failed"]


def test_shutdown_settles_states_even_if_status_raises(backend_fake, running, monkeypatch):
    """閉じるときに status() が壊れていても、計算は中止で確定し、状態は idle に戻る（deferred: Task 16 shutdown）。"""
    def boom(self):
        raise OSError("壊れた")
    monkeypatch.setattr(FakeRunner, "status", boom)
    backend_fake.run.shutdown(timeout=1.0)
    assert [state_of(backend_fake, c) for c in running] == ["cancelled", "cancelled"]
    assert backend_fake.run.state == "idle"
    monkeypatch.undo()
