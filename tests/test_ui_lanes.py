"""左上の模式図のビーム、計算の画面の分割実行の図（数はスケジューラの計画と同じ）。"""
import pytest
from test_ui_calc import estimate_all, runners  # noqa: F401
from test_ui_material import mid_of
from test_ui_shell import app_window, find, find_all, no_qt_messages, open_app, process, set_text, text_of  # noqa: F401

from srim_studio.core.batch import to_job
from srim_studio.core.scheduler import conc_speed, plan_chunks, resolve_conc, speed_key


def _calc(b, n, **kw):
    b.select("material", mid_of(b, "SiO2"), "single")
    bid = next(iter(b.ws.beams))
    cid = b.createCalcs([mid_of(b, "SiO2")], [bid])[0]
    b.edit("calc", [cid], "n_ions", str(n))
    for k, v in kw.items():
        b.edit("calc", [cid], k, v)
    return cid


def _expected(b, cid):
    c = b.ws.calcs[cid]
    job = to_job(b.run._specs([c])[0], b._atomdata)
    entry = b._speeds().get(speed_key(job.inp))
    conc = resolve_conc(job, entry, b._cfg.workers)[0] if job.split and job.inp.calc in (1, 2) else 1   # 実行と同じ本数
    chunks = plan_chunks(job, conc, conc_speed(entry, conc)[1], 1)
    return min(conc, len(chunks)), [ch.n_ions for ch in chunks]


@pytest.mark.parametrize("n,workers,extra", [(30000, 16, {}), (30001, 16, {}), (30007, 3, {}), (10, 16, {}),
                                             (30000, 16, {"split": "0"}), (30000, 16, {"calc": "3"})])
def test_lane_plan_matches_scheduler(backend_fake, n, workers, extra):
    b = backend_fake
    b._cfg.workers = workers
    cid = _calc(b, n, **extra)
    lanes, ions = _expected(b, cid)
    p = b.run.lanePlan(cid)
    assert p["chunkIons"] == ions and sum(ions) == n
    assert len(p["lanes"]) == lanes and sum(ln["ions"] for ln in p["lanes"]) == n
    q, r = divmod(n, len(ions))
    assert (p["q"], p["r"]) == (q, r) and ions.count(q + 1) == r
    if extra:
        assert len(ions) == 1 and not p["split"]


def test_split_scene_shows_plan(app_window, runners, qtbot):
    """3 計算の分割の図（Scene）：列の数・1 列のイオン数・要約の文は、スケジューラの計画（lanePlan）そのもの。"""
    app, b = app_window, app_window.backend
    b._cfg.workers = 16
    cid = _calc(b, 30001)
    b.step = 2
    b.select("calc", cid, "single")
    process()
    estimate_all(app, qtbot)
    p = b.run.lanePlan(cid)
    sc = find(app, "calc.lanes")
    process(400)
    assert sc.property("n") == pytest.approx(len(p["lanes"])) == p["view"]["lanes"]     # 絵の本数 ＝ 実行の本数
    li = sc.property("laneIons")
    assert [int(x) for x in (li.toVariant() if hasattr(li, "toVariant") else li)] == [ln["ions"] for ln in p["lanes"]]
    s = text_of(find(app, "calc.planText"))
    assert "30,001 個" in s and f"{len(p['lanes'])} 本" in s and f"{p['chunks']} チャンク" in s
    b.seq.setThreads([cid], 2)                        # 並列数を変えると、列の数がその場で変わる
    process(400)
    p2 = b.run.lanePlan(cid)
    assert len(p2["lanes"]) <= 2 and sc.property("n") == pytest.approx(len(p2["lanes"]))


def _walk(app):
    from srim_studio.app.qmlcheck import walk
    return [it for it in walk(app.root) if it.isVisible()]


def test_beam_drawing_follows_energy_and_angle(app_window):
    """ビームの画面の断面の絵は外した（本人 2026-12-15）。左上の「いまのバッチ」の模式図が入射角とビームの名前に付いていく。"""
    app, b = app_window, app_window.backend
    b.select("material", mid_of(b, "SiO2"), "single")
    b.goToBeams()
    process()
    bid = b.selection[0]
    scene = find(app, "schematicScene")
    assert scene.isVisible() and len(scene.property("layers")) == 1
    set_text(app, find(app, "beam.energy"), "5")
    assert b.ws.beams[bid].energy_keV == 5000
    assert "5 MeV" in text_of(find(app, "schematicCaption"))
    set_text(app, find(app, "beam.angle"), "30")
    assert b.ws.beams[bid].angle_deg == 30
    assert scene.property("angle") == 30


def test_lanes_fill_and_merge_after_run(app_window, runners, qtbot):
    from test_ui_calc import primary
    from test_ui_shell import click
    app, b = app_window, app_window.backend
    cid = _calc(b, 30000)
    process()
    estimate_all(app, qtbot)
    click(app, find(app, "calc.primary"))
    qtbot.waitUntil(lambda: primary(app) == "結果を見る", timeout=10_000)
    b.select("calc", cid, "single")
    process(100)
    p = b.run.lanePlan(cid)
    assert p["jobState"] == "done"
    assert all(ch["state"] == "done" for ln in p["lanes"] for ch in ln["chunks"])
    assert find(app, "calc.lanes").property("merged")   # 合算の箱が強調される
