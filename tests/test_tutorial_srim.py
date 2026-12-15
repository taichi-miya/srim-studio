"""チュートリアルの本物の SRIM の通し（@pytest.mark.srim）。SRIM_STUDIO_SRIM_DIR に SRIM-2013 のフォルダを入れて走らせる。

- 第 3 章を本物の試し撃ち・見積もり・分割実行で通す：1.5 µm で 30 個中 14 個が突き抜け（赤い ×＝fate が transmitted の飛跡）、
  2.0 µm で 30 個すべて止まる（最も深い 1.64 µm）。すすめる並列数にして 10,000 個を分けて計算し、第 4 章で例題 A と重ねて
  平均飛程・損傷層の端・損傷層の平均 dpa がほぼ同じ（統計のゆらぎの範囲）であることを確かめる。
- 例題 A の K-P を同じ入力・同じシードで作り直すと、chunks/ の TRIM の出力がバイト単位で同じ。
起動した TRIM は、このテストが作った Runner の cancel・wait で止める（ほかの TRIM.exe には触らない）。
"""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from qt_helpers import wait
from tutorial_helpers import act_next, begin_chapter, pass_quizzes, step_id, until, wait_done, wait_step

pytestmark = pytest.mark.srim
EX = Path(__file__).resolve().parents[1] / "srim_studio" / "tutorial" / "examples" / "A_si3000_sic2um"


def test_chapter3_with_real_srim(srim_dir, tmp_path, monkeypatch, qapp, trim_processes, record_property):
    import conftest
    from srim_studio.core.elements import load_atomdata
    from srim_studio.core.scheduler import Runner
    before = trim_processes()
    b = conftest._build_backend(tmp_path, monkeypatch, load_atomdata(srim_dir / "Data" / "ATOMDATA"), str(srim_dir))
    work = tmp_path / "trimwork"
    work.mkdir()
    b._cfg.work_dir = str(work)
    made = []

    def factory(*a, **k):
        r = Runner(*a, **k)
        made.append(r)
        return r
    b._runner_factory = factory
    try:
        assert b.tour.srimAvailable
        begin_chapter(b, "3")
        wait_step(b, "3-1")
        assert b.tour.step["title"] == "練習用のバッチを用意しました"
        act_next(b)
        cid = b.tour._id("calc")
        wait_step(b, "3-2")
        b.edit("calc", [cid], "calc", 1)
        b.tour.report("calc_mode", 1)
        act_next(b)
        wait_step(b, "3-3")
        b.edit("calc", [cid], "n_ions", 10000)
        act_next(b)
        wait_step(b, "3-4")
        b.select("calc", cid, "single")
        assert b.run.estimate([cid]) == "", b.notice
        wait_done(b, 600000)
        pv = b.run.previewFor(cid)
        fates = [p["fate"] for p in pv["paths"]]
        record_property("preview_1_5um", json.dumps({"ok": pv["ok"], "transmitted": pv["transmitted"],
                                                     "red": fates.count("transmitted"), "maxStopUm": pv["maxStopUm"]}))
        assert pv["ok"] is False and pv["transmitted"] == 14 and fates.count("transmitted") == 14
        b.tour.next()
        wait_step(b, "3-5")
        assert "30 個中 14 個" in b.tour.step["body"]
        b.tour.next()
        wait_step(b, "3-6")
        b.focusLastLayerThickness(cid)
        b.tour.report("thicken", cid)
        assert b.edit("material", [b.tour._id("mat")], "layer0.width_um", "2") == ""
        act_next(b)
        wait_step(b, "3-7")
        b.step = 2
        b.select("calc", cid, "single")
        assert b.run.estimate([cid]) == ""
        wait_done(b, 600000)
        pv2 = b.run.previewFor(cid)
        record_property("preview_2_0um", json.dumps({"ok": pv2["ok"], "maxStopUm": pv2["maxStopUm"]}))
        assert pv2["ok"] is True and round(pv2["maxStopUm"], 2) == 1.64
        assert not any(p["fate"] == "transmitted" for p in pv2["paths"])
        b.tour.next()
        wait_step(b, "3-8")
        adv = b.run.concAdvice(cid)
        record_property("advice", json.dumps({k: adv.get(k) for k in ("best", "current", "text")}, ensure_ascii=False))
        if not adv["applied"]:
            assert b.run.applyConcAdvice(cid) == ""
        act_next(b)
        wait_step(b, "3-9")
        b.seq.runBatches([cid])
        act_next(b, 600000)
        wait_step(b, "3-10")
        wait_done(b, 1800000)
        b.tour.next()
        wait_step(b, "3-q")
        pass_quizzes(b)
        until(lambda: b.tour.screen == "end")
        assert b.tour.card["earnedAt"]
        # 第 4 章：自分の結果を開き、例題 A を重ねる
        assert b.tour.nextChapter() == ""
        b.tour.begin()
        wait_step(b, "4-1")
        ids = b.tour.result_ids()
        assert ids.get("mine")
        b.mode = "analysis"
        b.openResult(ids["mine"], 0)
        act_next(b)
        wait_step(b, "4-2")
        b.select("result", ids["A.kp"], "toggle")
        act_next(b)
        from srim_studio.tutorial import answers as A
        from srim_studio.core import analysis as an
        p, inp, s = A._profile(Path(b.ws.calcs[cid].result_dir))
        rules = A.rules_of(A.example_json(A.A_DIR)["rules"])
        auto = an.auto_regions(p, rules, s["mean_range_um"])
        mine = {"rp": s["mean_range_um"], "t": auto.damage_end_um,
                "layer": an.region_mean(p, an.dpa_per_fluence(p), 0.0, auto.damage_end_um)}
        v = A.compute()
        record_property("mine_vs_A", json.dumps({"mine": mine, "A": {"rp": v["rp_um"], "t": v["damage_end_um"],
                                                                     "layer": v["layer_dpa_pf"]}}))
        assert mine["rp"] == pytest.approx(v["rp_um"], rel=0.02)
        assert mine["t"] == pytest.approx(v["damage_end_um"], abs=0.021)
        assert mine["layer"] == pytest.approx(v["layer_dpa_pf"], rel=0.03)
        assert inp.n_ions == 10000 and inp.calc == 1 and inp.layers[0].width_A == 20000.0
        b.tour.suspend()
    finally:
        b.run.shutdown(timeout=60)
        for r in made:
            r.cancel()
            r.wait(60)
    wait(200)
    assert trim_processes() == before


def test_example_a_kp_regenerates_byte_for_byte(srim_dir, tmp_path, monkeypatch, trim_processes):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "lad"))
    from srim_studio.core.scheduler import Job, Runner
    from srim_studio.core.workspace import _inp_from_dict
    before = trim_processes()
    recipe = json.loads((EX / "kp" / "recipe.json").read_text(encoding="utf-8"))
    inp = _inp_from_dict(recipe["trim_input"])
    assert inp.seed == 1 and inp.n_ions == 10000
    r = Runner(srim_dir, tmp_path / "work", tmp_path / "out", 1, no_draw=True)
    try:
        r.start([Job("A_kp", "regen_A_kp", replace(inp), split=False)])
        r.wait(1800)
        st = r.status()
        assert st["state"] == "done", st
        out = Path(st["jobs"][0]["out_dir"])
    finally:
        r.cancel()
        r.wait(30)
    for name in ("VACANCY.txt", "RANGE.txt", "NOVAC.txt", "IONIZ.txt", "PHONON.txt", "E2RECOIL.txt", "LATERAL.txt"):
        assert (out / "chunks" / "c001" / name).read_bytes() == (EX / "kp" / "chunks" / "c001" / name).read_bytes(), name
    assert trim_processes() == before
