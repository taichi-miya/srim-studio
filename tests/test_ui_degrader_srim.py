"""ディグレーダーの画面の通し（本物の TRIM.exe・SR Module）。笠田研のプリセット、He 3 MeV → SiO₂、イオンは少なく。
起動した TRIM は、この試験が作った Runner の cancel で止める（ほかの TRIM.exe には触らない）。"""
from pathlib import Path

import pytest
from test_ui_shell import click, find, no_qt_messages, open_app, process  # noqa: F401

pytestmark = pytest.mark.srim


def test_kasada_wheel_through_the_ui(srim_dir, tmp_path, monkeypatch, open_app, qtbot, trim_processes):
    import conftest
    from srim_studio.core.elements import load_atomdata
    from srim_studio.core.scheduler import Runner
    from srim_studio.core.workspace import BeamObj
    before = trim_processes()
    b = conftest._build_backend(tmp_path, monkeypatch, load_atomdata(srim_dir / "Data" / "ATOMDATA"), str(srim_dir))
    b._cfg.no_draw = False
    made = []

    def factory(*a, **k):
        r = Runner(*a, **k)
        made.append(r)
        return r
    b._runner_factory = factory
    he = BeamObj("b-he3", "He", None, 3000.0)
    b.ws.beams[he.id] = he
    sio2 = next(m for m in b.ws.materials.values() if m.name == "SiO2")
    sio2.layers[0].width_um = 15.0
    b.select("material", sio2.id, "single")
    app = open_app(b)
    app.win.resize(1440, 2300)
    try:
        b.goToBeams()
        b.select("beam", he.id, "single")
        process(150)
        click(app, find(app, "beam.useDegrader"))                     # 笠田研 18 穴ホイールを作って付ける
        did = b.ws.beams[he.id].degrader_id
        assert did and b.ws.degraders[did].preset_id == "kasada-18"
        click(app, find(app, "degrader.check"))                       # SR Module：箔を抜けたエネルギー
        qtbot.waitUntil(lambda: (b.degraders.checks.get(he.id) or {}).get("state") in ("done", "failed"), timeout=120000)
        assert b.degraders.checks[he.id]["state"] == "done", b.degraders.checks[he.id]
        process(100)
        foil = next(f for f in b.degraders.checks[he.id]["foils"] if f["label"] == "Al 5 µm")
        assert 1500 < foil["energy_out_keV"] < 2000                                  # 3 MeV He が Al 5 µm を抜けたあと
        shown_mev = float(find(app, "degrader.check.1").property("text").removeprefix("抜けて約 ").removesuffix(" MeV"))
        assert shown_mev == pytest.approx(foil["energy_out_keV"] / 1000, abs=0.006)
        assert find(app, "degrader.check.4").property("text") == "ビームを止める"          # 遮蔽（厚さ不明）は止める物
        cid = b.createCalcs([sio2.id], [he.id])[0]
        b.ws.calcs[cid].n_ions = 200
        b.step = 2
        b.select("calc", cid, "single")
        process(200)
        assert find(app, "calc.primary").property("text") == "ディグレーダーの計算を実行"
        with qtbot.waitSignal(b.degraders.runFinished, timeout=600000) as sig:
            click(app, find(app, "calc.primary"))
        assert sig.args[0]["state"] == "done", sig.args[0]
        c = b.ws.calcs[cid]
        assert c.state == "done" and Path(c.result_dir).name == "combined"
        rid = next(r.id for r in b._results.values() if Path(r.path).name == "combined")
        b.mode = "analysis"
        b.openResult(rid, 0)
        b.analysis.setPhi("1e16")
        process(300)
        assert find(app, "analysis.degrader").isVisible()
        bd = b.degraders.breakdown(rid)
        e = {t["key"]: float(t["meanEnergy"]) for t in bd["types"] if t["meanEnergy"] != "—"}
        assert e["open"] == 3.0 and 1.6 < e["foil1"] < 1.95 and e["foil3"] < e["foil2"] < e["foil1"]
        assert bd["dutyText"] == "5/6"
    finally:
        for r in made:
            r.cancel()
            r.wait(30)
    assert trim_processes() <= before
