"""ディグレーダー（R34）の本物の TRIM.exe・SR Module での確認。イオン数は少なく、起動した TRIM は fixture で止める。"""
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from srim_studio.core import srmodule
from srim_studio.core.degrader import (builtin_presets, check_shields, degrader_from_preset, finish, foil_estimates,
                                       plan_jobs, run_plan)
from srim_studio.core.elements import load_atomdata
from srim_studio.core.materials import Material
from srim_studio.core.scheduler import Job, Runner
from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput
from srim_studio.core.workspace import scan_result_dir

pytestmark = pytest.mark.srim
N = 300


def _mat(atomdata, sym, density):
    el = atomdata[sym]
    return Material(sym, sym, density, [TargetAtom(sym, el.z, el.natural_weight, 1.0, 25.0, 3.0, el.heat_subl or 2.0,
                                                   "test E_d")], density_source="test density")


@pytest.fixture
def setup(srim_dir, tmp_path):
    atomdata = load_atomdata(srim_dir / "Data" / "ATOMDATA")
    mats = {"Al": _mat(atomdata, "Al", 2.702), "Ta": _mat(atomdata, "Ta", 16.65)}
    d = degrader_from_preset(builtin_presets()[0], "dg-1", resolve=lambda f: mats[f])
    d.entries[-1].thickness_um = 50.0
    si = TargetAtom("Si", 14, 28.0855, 1 / 3, 37.0, 2.0, 4.7)
    o = TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
    sample = TrimInput(Beam("He", 2, 4.0026, 3000.0), [Layer("SiO2", 150000.0, 2.65, [si, o])], N, calc=1, seed=7)
    return d, Job("s", "SiO2_He_3MeV", sample, split=False), mats


def test_wheel_end_to_end(srim_dir, tmp_path, setup, trim_processes):
    before = trim_processes()
    d, sample, mats = setup

    def table(m):
        return srmodule.stopping_table(srim_dir, tmp_path / "w", 2, 4.0026, m.density, m.atoms, 3500.0)
    plan = plan_jobs(d, sample)
    win = [t.window_A for t in plan.types]
    assert win[1] == 0 and win[2] > 0 and all(t.aligned for t in plan.types)   # Al 5 µm + 15 µm はもともとそろう
    assert all(t.stack.inp.layers[-1].width_A == 150000.0 for t in plan.types)  # 標的は変えない
    assert [t.key for t in plan.types] == ["open", "foil1", "foil2", "foil3"]
    assert [str(t.weight) for t in plan.types] == ["1/5", "4/15", "4/15", "4/15"] and str(plan.duty) == "5/6"
    r = Runner(srim_dir, tmp_path / "w", tmp_path / "raw", workers=4)
    try:
        stack, trans = run_plan(r, plan)
    finally:
        r.cancel()
        r.wait()
    checks = check_shields(d, sample.inp.beam, table)
    est = foil_estimates(d, sample.inp.beam, table)
    summary = finish(plan, stack, trans, tmp_path / "bundle", {"srim-studio": "test"}, checks)
    assert trim_processes() == before

    # 遮蔽：Ta 50 µm は He 3 MeV（射影飛程 数 µm）を止める
    assert checks[0]["stops"] is True and checks[0]["range_um"] < 20
    types = {t["key"]: t for t in summary["types"]}
    assert not summary["warnings"] and len(summary["adjustments"]) == 2      # 5.5・6.0 µm は表の範囲を広げた
    assert all(t["stats"]["balance"] == pytest.approx(1.0, abs=2e-3) for t in summary["types"])
    for k, e in zip(("foil1", "foil2", "foil3"), est):
        st = types[k]["stats"]
        # 全部抜ける厚さ（5〜6 µm Al ≪ 飛程 ~10 µm）。抜けたあとの平均エネルギーは CSDA の見積もりと 3 % 以内
        assert st["transmitted_fraction"] > 0.97
        assert st["mean_energy_keV"] == pytest.approx(e["energy_out_keV"], rel=0.03)
        # 窓の中の飛程分布の積分 = 試料で止まった割合 ≈ 箔を抜けた割合（試料 15 µm で全部止まる）
        assert st["stopped_in_sample_fraction"] == pytest.approx(st["transmitted_fraction"], abs=0.02)
    e1, e3 = types["foil1"]["stats"]["mean_energy_keV"], types["foil3"]["stats"]["mean_energy_keV"]
    assert 3000 > e1 > e3 > 1000

    # 合成 = Σ w × 種類ごと（深さは試料の表面から、ビンは共通）
    comb = np.loadtxt(tmp_path / "bundle" / "combined" / "profile.csv", delimiter=",", skiprows=1, encoding="utf-8-sig")
    parts = {k: np.loadtxt(tmp_path / "bundle" / f"type_{k}" / "profile.csv", delimiter=",", skiprows=1, encoding="utf-8-sig")
             for k in types}
    assert comb[0, 0] == pytest.approx(0.15, rel=1e-3)          # 15 µm / 100 ビンの上端
    want = sum(types[k]["weight"] * parts[k][:, 1] for k in types)
    np.testing.assert_allclose(comb[:, 1], want, rtol=1e-3, atol=1e-12)
    # 穴のイオンがいちばん深く止まる（箔の分だけ浅くなる）
    mean_depth = {k: float((p[:, 0] * p[:, 2]).sum() / p[:, 2].sum()) for k, p in parts.items()}
    assert mean_depth["open"] > mean_depth["foil1"] > mean_depth["foil3"]

    # 結果フォルダとして読める（既存の解析・一覧へ）
    res, problems = scan_result_dir(tmp_path / "bundle" / "combined", None)
    assert res is not None and not problems and [ly.name for ly in res.inp.layers] == ["SiO2"]
    recipe = json.loads((tmp_path / "bundle" / "combined" / "recipe.json").read_text(encoding="utf-8"))
    assert recipe["degrader"]["duty"] == pytest.approx(5 / 6)
    refs = (tmp_path / "bundle" / "combined" / "references.txt").read_text(encoding="utf-8")
    assert "Al foil" in refs and "Ta foil" in refs       # 箔・遮蔽の材料の値の出典も載る
    print({k: (round(t["stats"].get("mean_energy_keV") or 0), round(t["stats"]["stopped_in_sample_fraction"], 3))
           for k, t in types.items()}, [round(x["energy_out_keV"]) for x in est], round(checks[0]["range_um"], 2))


def test_sr_module_matches_known_table(srim_dir, tmp_path):
    """He in Al：SR Module の 1 MeV の射影飛程 3.18 µm（SRIM-2013 の表）と、CSDA の自己整合。"""
    el = load_atomdata(srim_dir / "Data" / "ATOMDATA")["Al"]
    atoms = [TargetAtom("Al", 13, el.natural_weight, 1.0, 25.0, 3.0, 3.36)]
    tb = srmodule.stopping_table(srim_dir, tmp_path / "w", 2, 4.003, 2.702, atoms, 10000.0)
    assert tb.at(1000.0, "range_um") == pytest.approx(3.18, rel=0.01)
    # 飛程より厚ければ 0、薄ければ E は単調に減る
    assert tb.residual_energy(1000.0, 10.0) == 0.0
    assert 1000 > tb.residual_energy(1000.0, 1.0) > tb.residual_energy(1000.0, 2.0) > 0


def test_fractions_wheel_with_lossy_and_opaque_foils(srim_dir, tmp_path, setup, trim_processes):
    """割合で定義：穴 50 %・Al 4.7 µm 30 %（He 1.5 MeV の飛程付近で一部が止まる）・Al 10 µm 20 %（全部止まる）。"""
    from srim_studio.core.degrader import Degrader, DegraderEntry
    before = trim_processes()
    _, sample, mats = setup
    inp = sample.inp
    sample = Job("s2", "SiO2_He_1p5MeV", TrimInput(Beam("He", 2, 4.0026, 1500.0), inp.layers, N, calc=1, seed=9),
                 split=True)      # 本番と同じく分割して並列（窓つきの表の合算も通す）
    d = Degrader("f", "frac", "fractions", 0, [DegraderEntry("open", percent=50.0),
                                               DegraderEntry("foil", mats["Al"], 4.7, percent=30.0),
                                               DegraderEntry("foil", mats["Al"], 10.0, percent=20.0)])
    plan = plan_jobs(d, sample)
    assert plan.types[1].aligned and plan.types[1].window_A > 197000      # 表の範囲を標的（19.7 µm）より深く
    r = Runner(srim_dir, tmp_path / "w", tmp_path / "raw", workers=4)
    try:
        stack, trans = run_plan(r, plan)
    finally:
        r.cancel()
        r.wait()
    summary = finish(plan, stack, trans, tmp_path / "bundle", {"srim-studio": "test"})
    assert trim_processes() == before
    t = {x["key"]: x for x in summary["types"]}
    lossy, opaque = t["foil1"]["stats"], t["foil2"]["stats"]
    assert 0.1 < lossy["loss_fraction"] < 0.9
    # 勘定が閉じる：箔で止まった + 試料で止まった（+ 伸ばした分）+ 後方散乱 + 突き抜け = 1（積層のジョブ）
    for x in t.values():
        assert x["stats"]["balance"] == pytest.approx(1.0, abs=2e-3)
    # 積層で箔に止まる割合は、箔だけのジョブの「抜けなかった」割合より少し多い（試料から戻ってくる分）。
    # 窓を使っていた版では差が 0.07 あった（窓の外の計算が粗くなる）。いまは統計の幅（n=300 で ±0.05）に収まる
    assert lossy["stopped_in_foil_fraction"] == pytest.approx(lossy["loss_fraction"], abs=0.06)
    assert lossy["stopped_in_sample_fraction"] == pytest.approx(lossy["transmitted_fraction"], abs=0.06)
    assert opaque["transmitted_fraction"] == 0 and opaque["mean_energy_keV"] is None
    assert opaque["stopped_in_sample_fraction"] == 0
    assert summary["duty"] == pytest.approx(1.0) and [x["weight"] for x in summary["types"]] == pytest.approx([.5, .3, .2])
    comb = np.loadtxt(tmp_path / "bundle" / "combined" / "profile.csv", delimiter=",", skiprows=1, encoding="utf-8-sig")
    dz_cm = 0.15e-4
    # 合成した飛程分布の積分 = Σ w × 試料で止まった割合（箔で止まった分は Φ に数えたまま失われる）
    want = sum(x["weight"] * x["stats"]["stopped_in_sample_fraction"] for x in summary["types"])
    assert float(comb[:, 2].sum() * dz_cm) == pytest.approx(want, rel=1e-3)
    print({k: (round(x["stats"]["loss_fraction"], 3), round(x["stats"]["stopped_in_foil_fraction"], 3),
               round(x["stats"]["stopped_in_sample_fraction"], 3),
               x["stats"].get("mean_energy_keV")) for k, x in t.items()})


def test_tally_range_beyond_target_does_not_change_physics(srim_dir, tmp_path, setup, trim_processes):
    """表の深さの範囲を標的の底より深くしても、TRIM の計算（止まった位置）は窓なしと同じ（同じ種）。
    標的の一部だけに絞った窓は、窓の外を粗く計算して止まる位置を変えた（だから使わない）。"""
    from srim_studio.core.preview import read_range_3d
    before = trim_processes()
    _, _, mats = setup
    m = mats["Al"]
    al = Layer("Al", 47000.0, m.density, m.atoms)
    si = TargetAtom("Si", 14, 28.0855, 1 / 3, 37.0, 2.0, 4.7)
    o = TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
    sio2 = Layer("SiO2", 150000.0, 2.65, [si, o])
    base = TrimInput(Beam("He", 2, 4.0026, 1500.0), [al, sio2], 500, calc=1, seed=21, disk=(1, 0, 0, 0, 0, 0))
    jobs = [Job("full", "full", base, split=False),
            Job("deep", "deep", replace(base, plot_window_A=(0.0, 47000.0 * 100 / 23)), split=False)]
    r = Runner(srim_dir, tmp_path / "w", tmp_path / "o", workers=2)
    try:
        r.start(jobs)
        r.wait()
    finally:
        r.cancel()
        r.wait()
    assert trim_processes() == before
    pos = {}
    for j in r.status()["jobs"]:
        assert j["state"] == "done", j
        t = (Path(j["out_dir"]) / "chunks" / "c001" / "RANGE_3D.txt").read_bytes().decode("latin-1")
        pos[j["name"]] = [p[0] for p in read_range_3d(t)]
    assert len(pos["full"]) == 500 and pos["full"] == pos["deep"]
