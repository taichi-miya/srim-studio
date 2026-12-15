"""このPCに合う並列数（3 計算の「このPCでは N 本に分けるのがよさそうです」）：ETA と同じ式（起動 ＋ イオン数 × 秒/イオン）で
並列数ごとの所要を見積もり、バッチの大きさで変わる本数をすすめる。backend.run.concAdvice・applyConcAdvice とチュートリアルの状態。"""
from __future__ import annotations

import pytest
from test_ui_calc import runners  # noqa: F401
from test_ui_material import mid_of
from test_tutorial_app import b_srim  # noqa: F401
from test_ui_shell import app_window, click, find, no_qt_messages, open_app, process, text_of  # noqa: F401

from srim_studio.core.batch import to_job
from srim_studio.core.eta import advise_conc, job_seconds, predict_wall
from srim_studio.core.scheduler import Job, speed_key
from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput

# このPCの測定に近い形（K-P の Si 3 MeV → SiO2）：16 本は起動が取り合いで 1 本ずつの約 8 倍
ENTRY = {"sec_per_ion": 0.0035, "overhead_sec": 1.2,
         "curve": {"1": 280, "2": 550, "3": 800, "4": 1050, "6": 1500, "8": 1900, "12": 2400, "16": 2700},
         "split": {"16": [9.5, 0.0058]}}


def _job(n, calc=1, split=True):
    si = TargetAtom("Si", 14, 28.0855, 1 / 3, 37.0, 2.0, 4.7)
    o = TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
    return Job("x", "x", TrimInput(Beam("Si", 14, 27.977, 3000.0), [Layer("SiO2", 30000.0, 2.65, [si, o])], n,
                                   calc=calc, seed=1), split)


def test_small_batches_get_fewer_lanes():
    best = {n: advise_conc(_job(n), ENTRY, 32)["best"] for n in (300, 3000, 30000)}
    assert best[300] < best[3000] < best[30000] <= 16
    assert best[300] <= 2 and best[30000] >= 8


def test_advice_points_follow_the_curve_and_pick_the_shortest():
    a = advise_conc(_job(30000), ENTRY, 32)
    assert [p["conc"] for p in a["points"]] == [1, 2, 3, 4, 6, 8, 12, 16]
    fastest = min(p["sec"] for p in a["points"])
    assert next(p for p in a["points"] if p["conc"] == a["best"])["sec"] <= fastest * 1.03
    assert advise_conc(_job(30000), ENTRY, 8)["best"] <= 8           # 上限より多い本数はすすめない


def test_split_point_matches_the_eta_shown_elsewhere():
    """分けて測った本数では、所要の見込みは ETA（job_seconds）と同じ式・同じ値。"""
    j = _job(30000)
    key = speed_key(j.inp)
    from dataclasses import replace
    assert predict_wall(j, ENTRY, 16) == pytest.approx(job_seconds(replace(j, threads=16), {key: ENTRY}, 16))


@pytest.mark.parametrize("entry,job", [(None, _job(3000)), ({"sec_per_ion": 0.003}, _job(3000)),
                                       (ENTRY, _job(3000, split=False)), (ENTRY, _job(3000, calc=3))])
def test_no_advice_without_measurement_or_split(entry, job):
    assert advise_conc(job, entry, 32) is None


# ---- backend.run.concAdvice（画面とチュートリアルが読む）----

def _calc(b, n):
    cid = b.createCalcs([mid_of(b, "SiO2")], [next(iter(b.ws.beams))])[0]
    b.edit("calc", [cid], "n_ions", str(n))
    return cid


def _measured(b, cid, entry=ENTRY):
    key = speed_key(to_job(b.run._specs([b.ws.calcs[cid]])[0], b._atomdata).inp)
    b._speeds = lambda: {key: entry}


def test_backend_advice_states_and_apply(backend_fake):
    b = backend_fake
    cid = _calc(b, 3000)
    assert b.run.concAdvice(cid)["state"] == "unmeasured"
    _measured(b, cid)
    a = b.run.concAdvice(cid)
    assert a["state"] == "measured" and a["text"] == f"このPCでは {a['best']} 本に分けるのがよさそうです"
    assert "3,000 個の K-P" in a["reason"]
    assert a["auto"] is True and a["current"] == a["best"] and a["applied"] is True     # 新しいバッチはおまかせ＝おすすめの本数
    b.seq.setThreads([cid], 1)                                     # 手動でおすすめと違う本数
    m = b.run.concAdvice(cid)
    assert m["auto"] is False and m["current"] == 1 and m["applied"] is (m["best"] == 1)
    assert b.run.applyConcAdvice(cid) == ""                         # おまかせにする
    a2 = b.run.concAdvice(cid)
    assert b.ws.calcs[cid].threads == 0 and a2["applied"] is True and a2["current"] == a2["best"] == a["best"]
    b.edit("calc", [cid], "split", False)
    assert b.run.concAdvice(cid)["state"] == "nosplit"


def test_advice_depends_on_ions_in_backend(backend_fake):
    b = backend_fake
    small, big = _calc(b, 300), _calc(b, 30000)
    _measured(b, small)
    s = b.run.concAdvice(small)["best"]
    _measured(b, big)
    assert s < b.run.concAdvice(big)["best"]


def test_ui_shows_advice_and_applies(app_window):
    app, b = app_window, app_window.backend
    b._cfg.workers = 16                 # おまかせの上限（設定の並列数）。おすすめが手動の 2 本と違うように
    cid = _calc(b, 30000)
    b.step = 2
    b.select("calc", cid, "single")
    process(200)
    assert "まだ測っていません" in text_of(find(app, "calc.advice.text"))
    assert find(app, "calc.advice.measure").isVisible()
    _measured(b, cid)
    b.seq.setThreads([cid], 2)          # 並列数を変えると読み直す
    process(300)
    a = b.run.concAdvice(cid)
    assert text_of(find(app, "calc.advice.text")) == a["text"]
    assert a["best"] != 2 and not a["applied"]
    assert find(app, "calc.advice.chart").isVisible()
    assert find(app, f"calc.advice.bar.{a['best']}").isVisible()
    click(app, find(app, "calc.advice.why"))
    assert find(app, "calc.advice.explain").isVisible()
    click(app, find(app, "calc.advice.apply"))      # おまかせにする
    process(500)                        # 分割の絵の n は 220 ms で補間される
    assert b.ws.calcs[cid].threads == 0 and b.run.conc_of(b.ws.calcs[cid])["conc"] == a["best"]
    assert find(app, "calc.advice.applied").isVisible() and not find(app, "calc.advice.apply").isVisible()
    assert find(app, "calc.lanes").property("n") == pytest.approx(a["best"])     # 分割の絵も付いてくる


def test_tutorial_state_exposes_advice(b_srim):
    """練習のバッチにすすめる並列数を、チュートリアルの条件から読める（practice.advice.best・practice.calc.threads）。"""
    from srim_studio.tutorial import cond
    b = b_srim
    assert b.tour.start("3") == ""
    b.tour.begin()                                   # 練習用のバッチを用意した第 3 章
    cid = b.tour._id("calc")
    assert b.tour.state()["practice"]["advice"]["state"] == "unmeasured"
    _measured(b, cid)
    st = b.tour.state()
    assert st["practice"]["advice"]["state"] == "measured" and st["practice"]["advice"]["best"] >= 1
    assert b.run.applyConcAdvice(cid) == ""
    assert cond.check("practice.calc.threads == practice.advice.best", b.tour.state())
    b.tour.suspend()
