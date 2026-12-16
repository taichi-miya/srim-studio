"""段 0（Task 8）：見積もり失敗・実行の進み・ディグレーダーの知らせ・チュートリアルの知らせを、文言でなくコードで判定する。"""
import json
import time

from fakes import FakeRunner
from test_app_run import c1, two_calcs  # noqa: F401  fixtures
from test_app_sequence import make
from test_ui_calc_visual import mid_of
from test_ui_shell import app_window, find, no_qt_messages, open_app, process  # noqa: F401

from srim_studio.tutorial.progress import TutorialStore


def test_estimate_cancel_code(backend_fake, c1, qtbot, monkeypatch):
    orig = FakeRunner.estimate

    def late(self, jobs):
        time.sleep(0.3)
        return orig(self, jobs)
    monkeypatch.setattr(FakeRunner, "estimate", late)
    backend_fake._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=1.0, **k)
    assert backend_fake.run.estimate([c1]) == ""
    backend_fake.run.cancel()
    with qtbot.waitSignal(backend_fake.run.estimateFailed, timeout=5000) as s:
        pass
    assert s.args[0] == "cancelled"


def test_sequence_row_progress_text(backend_fake, qtbot):
    b = backend_fake
    b._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=0.3, **k)
    ids = make(b, [1000, 2000])
    b.seq.addToSequence(ids)
    assert b.seq.runAll() == ""
    qtbot.waitUntil(lambda: b.seq.history[0]["state"] == "running", timeout=5000)
    assert b.seq.history[0]["progressText"] in ("1 / 2", "2 / 2")   # 取りこぼしても書式は同じ
    qtbot.waitUntil(lambda: b.seq.history[0]["state"] == "done", timeout=20000)
    assert b.seq.history[0]["progressText"] == ""


def test_store_notice_tone_danger_when_backed_up(tmp_path):
    p = tmp_path / "tutorial.json"
    p.write_text("{broken", encoding="utf-8")
    st = TutorialStore(p, "2026.12-2")
    assert st.notice and st.notice_tone == "danger"


def test_store_notice_tone_info_when_renewed(tmp_path):
    p = tmp_path / "tutorial.json"
    p.write_text(json.dumps({"version": 1, "badge": {"issued_at": "2026-01-01"}}), encoding="utf-8")
    st = TutorialStore(p, "2026.12-2")
    assert st.notice and st.notice_tone == "info"


def test_scene_details_list(app_window):
    app, b = app_window, app_window.backend
    bid = next(iter(b.ws.beams))
    did = b.degraders.createFromPreset("kasada-18")
    assert b.degraders.attach(bid, did) == ""
    cid = b.createCalcs([mid_of(b, "SiO2")], [bid])[0]
    b.step = 2
    b.select("calc", cid, "single")
    process(400)
    st = find(app, "calc.lanes").property("slotTypes")
    st = st.toVariant() if hasattr(st, "toVariant") else st
    assert all(isinstance(t["details"], list) and t["details"] for t in st)
    assert any("4/15" in " ".join(t["details"]) for t in st)
