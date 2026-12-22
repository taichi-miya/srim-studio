"""ディグレーダー（R34）：モデル・2 つの定義と換算・検証・ジョブの組み立て・合成・書き出し・保存・duty。TRIM は使わない。"""
import json
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

from srim_studio.core import degrader as dg
from srim_studio.core import srmodule
from srim_studio.core.degrader import Degrader, DegraderEntry, DegraderError
from srim_studio.core.experiment import Plan, plan_outputs
from srim_studio.core.materials import Material, material_from_formula
from srim_studio.core.merge import EVENTS_ONLY_FILES, merge_job
from srim_studio.core.scheduler import Job
from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput, read_trim_in, write_trim_in
from srim_studio.core.workspace import BeamObj, Workspace, delete_degrader, scan_result_dir

FIX = Path(__file__).parent / "fixtures"


def al(t=None):
    return Material("Al", "Al", 2.70, [TargetAtom("Al", 13, 26.982, 1.0, 25.0, 3.0, 3.36, "ed src")],
                    density_source="dens src")


def ta():
    return Material("Ta", "Ta", 16.65, [TargetAtom("Ta", 73, 180.95, 1.0, 90.0, 3.0, 8.1)])


def kasada(ta_um=None):
    d = dg.degrader_from_preset(dg.builtin_presets()[0], "dg-1",
                                resolve=lambda f: {"Al": al(), "Ta": ta()}[f])
    d.entries[-1].thickness_um = ta_um
    return d


def sample_job(n=1000, width_A=30000.0):
    si = TargetAtom("Si", 14, 28.0855, 1 / 3, 37.0, 2.0, 4.7)
    o = TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
    inp = TrimInput(Beam("He", 2, 4.0026, 3000.0), [Layer("SiO2", width_A, 2.65, [si, o])], n, calc=2, seed=5)
    return Job("s1", "SiO2_He", inp)


# ---- プリセット・内部の形 ------------------------------------------------------
def test_kasada_preset_weights_and_duty():
    d = kasada()
    assert d.mode == "slots" and d.n_slots == 18 and d.counts() == [3, 4, 4, 4, 3]
    assert [e.kind for e in d.entries] == ["open", "foil", "foil", "foil", "shield"]
    assert [e.thickness_um for e in d.entries[1:4]] == [5.0, 5.5, 6.0]
    m = dg.mix(d)
    assert m.weights == [Fraction(3, 15), Fraction(4, 15), Fraction(4, 15), Fraction(4, 15), 0]
    assert m.duty == Fraction(15, 18) and not m.normalized
    errs, warns = dg.validate(d)
    assert not errs and not warns                  # Ta の厚さは不明だが、遮蔽なのでビームを止める扱い（注意も出さない）
    assert d.slot_map == [1, 1, 1, 1, 4, 2, 2, 2, 2, 3, 3, 3, 3, 4, 0, 0, 0, 4]   # 12 時から時計回り
    assert not hasattr(d.entries[4], "declared_stops") and "declared_stops" not in d.entries[4].to_dict()


def test_preset_unresolved_material_keeps_formula():
    d = dg.degrader_from_preset(dg.builtin_presets()[0], "x", resolve=lambda f: (_ for _ in ()).throw(ValueError()))
    assert d.entries[1].material is None and d.entries[1].formula == "Al"
    errs, _ = dg.validate(d)
    assert any("材料を選んで" in e for e in errs)


# ---- 検証 ----------------------------------------------------------------------
def test_validate_slots_errors():
    d = kasada(100.0)
    d.slot_map[0] = None
    d.entries[1].thickness_um = 0
    errs, _ = dg.validate(d)
    assert any("割り当てていないスロットが 1 個" in e for e in errs)
    assert any("厚さは 0 より大きく" in e for e in errs)
    only_shield = Degrader("x", "遮蔽だけ", "slots", 2, [DegraderEntry("shield", ta(), 50.0)], [0, 0])
    assert any("穴か箔が 1 つもありません" in e for e in dg.validate(only_shield)[0])
    d2 = kasada(100.0)
    d2.n_slots = 17
    assert any("スロットの数（17）と違います" in e for e in dg.validate(d2)[0])


def test_fractions_mode_normalises_with_warning():
    d = Degrader("f", "割合", "fractions", 0, [DegraderEntry("open", percent=10.0),
                                             DegraderEntry("foil", al(), 5.0, percent=30.0),
                                             DegraderEntry("shield", ta(), 50.0, percent=10.0)])
    errs, warns = dg.validate(d)
    assert not errs and any("合計が 50 %" in w for w in warns)
    m = dg.mix(d)
    assert m.normalized and m.weights[0] == pytest.approx(0.25) and m.weights[1] == pytest.approx(0.75)
    assert m.duty == pytest.approx(0.8)
    d.entries[0].percent = -1
    assert any("0 以上" in e for e in dg.validate(d)[0])


def test_fractions_without_shield_have_full_duty():
    d = Degrader("f", "穴とAl", "fractions", 0, [DegraderEntry("open", percent=20.0),
                                              DegraderEntry("foil", al(), 5.0, percent=80.0)])
    m = dg.mix(d)
    assert m.duty == pytest.approx(1.0) and m.weights == pytest.approx([0.2, 0.8])


# ---- 換算 ----------------------------------------------------------------------
def test_slots_to_fractions_is_exact():
    d = kasada(100.0)
    f = dg.to_fractions(d)
    assert f.mode == "fractions"
    assert [e.percent for e in f.entries] == pytest.approx([100 * 3 / 18, 100 * 4 / 18, 100 * 4 / 18, 100 * 4 / 18,
                                                            100 * 3 / 18], rel=1e-15)
    mf, ms = dg.mix(f), dg.mix(d)
    assert [float(w) for w in ms.weights] == pytest.approx(mf.weights, rel=1e-12)
    assert float(ms.duty) == pytest.approx(mf.duty, rel=1e-12)
    # 割合 → スロット（同じ数）で元に戻る
    back, report, warns = dg.to_slots(f, 18)
    assert back.counts() == d.counts() and not warns
    assert all(abs(r["errorPct"]) < 1e-9 for r in report)


def test_fractions_to_slots_largest_remainder_and_report():
    d = Degrader("f", "割合", "fractions", 0, [DegraderEntry("open", percent=20.0),
                                             DegraderEntry("foil", al(), 5.0, percent=27.0),
                                             DegraderEntry("foil", al(), 5.5, percent=27.0),
                                             DegraderEntry("foil", al(), 6.0, percent=24.0),
                                             DegraderEntry("shield", ta(), 50.0, percent=2.0)])
    s, report, warns = dg.to_slots(d, 18)
    assert sum(s.counts()) == 18 and len(s.slot_map) == 18 and s.mode == "slots"
    assert s.counts() == [4, 5, 5, 4, 0]           # 3.6 4.86 4.86 4.32 0.36 → 床 3 4 4 4 0、余り 2 は 0.86 の 2 つ…
    assert report[0]["slots"] == 4 and report[0]["errorPct"] == pytest.approx(100 * 4 / 18 - 20)
    assert any("0 個になります" in w for w in warns) and any("丸めのずれ" in w for w in warns)
    with pytest.raises(DegraderError):
        dg.to_slots(d, 0)


# ---- ジョブの組み立て ------------------------------------------------------------
def test_plan_jobs_layers_alignment_and_transmit():
    d = kasada(100.0)
    plan = dg.plan_jobs(d, sample_job())
    assert [t.key for t in plan.types] == ["open", "foil1", "foil2", "foil3"]
    assert plan.duty == Fraction(5, 6) and len(plan.jobs()) == 7
    op = plan.types[0]
    assert op.transmit is None and [ly.width_A for ly in op.stack.inp.layers] == [30000.0]
    f = plan.types[1]                                   # Al 5.0 µm + SiO2 3 µm
    inp = f.stack.inp
    assert [ly.name for ly in inp.layers] == ["Al foil", "SiO2"] and inp.layers[0].width_A == pytest.approx(50000.0)
    assert inp.calc == 2 and inp.n_ions == 1000 and f.aligned
    # 標的は変えない（試料 3 µm のまま）。表の深さの範囲を標的の底より深くして境界をビンの端に：
    # k = floor(100·5/8) = 62 → Xmax = 100·5/62 µm = 8.0645 µm（標的 8 µm を含む）
    assert inp.layers[1].width_A == 30000.0
    assert inp.plot_window_A == pytest.approx((0.0, 50000.0 * 100 / 62)) and f.window_A >= 80000.0
    assert "深さの範囲" in f.adjustment() and "変えていない" in f.adjustment()
    # Al 5.0 µm + 3 µm で 100·f/全体 が整数ならもともとそろう → 窓なし
    t = f.transmit
    assert t.events_only and not t.split and t.inp.calc == 1 and t.inp.disk == (0, 1, 1, 0, 0, 0)
    assert [ly.name for ly in t.inp.layers] == ["Al foil"]
    assert len({j.id for j in plan.jobs()}) == 7 and len({j.name for j in plan.jobs()}) == 7
    exact = Degrader("e", "exact", "slots", 1, [DegraderEntry("foil", al(), 2.0)], [0])   # 2/(2+3) = 40/100
    te = dg.plan_jobs(exact, sample_job()).types[0]
    assert te.aligned and te.window_A == 0 and te.stack.inp.plot_window_A == (0.0, 0.0) and te.adjustment() == ""
    # 薄すぎる箔（全体の 1 % 未満）はそろえられない → 窓なしで境界のビンを按分
    thin = Degrader("t", "thin", "slots", 1, [DegraderEntry("foil", al(), 0.02)], [0])
    tp = dg.plan_jobs(thin, sample_job()).types[0]
    assert not tp.aligned and tp.window_A == 0 and "按分" in tp.adjustment()


def test_trim_in_plot_window_roundtrip():
    from srim_studio.core.elements import load_atomdata
    inp = replace(sample_job().inp, beam=Beam("Si", 14, 27.977, 3000.0), plot_window_A=(5000.0, 20000.0))
    text = write_trim_in(inp)
    assert "5 5000.0 20000.0" in text.splitlines()[10]
    back = read_trim_in(text, load_atomdata(FIX / "ATOMDATA_mini"))      # ATOMDATA_mini に He は無い
    assert back.plot_window_A == pytest.approx((5000.0, 20000.0))
    assert "5 0.0 0.0" in write_trim_in(replace(inp, plot_window_A=(0.0, 0.0))).splitlines()[10]


def test_plan_groups_duplicate_foils_and_skips_unused():
    d = Degrader("x", "重複", "slots", 4, [DegraderEntry("open"), DegraderEntry("foil", al(), 5.0),
                                         DegraderEntry("foil", al(), 5.0, label="同じAl"),
                                         DegraderEntry("foil", al(), 9.0)], [0, 1, 2, 2])
    plan = dg.plan_jobs(d, sample_job())
    assert [t.key for t in plan.types] == ["open", "foil1"]
    assert plan.types[1].weight == Fraction(3, 4) and plan.types[1].entries == [1, 2]


def test_plan_rejects_invalid():
    d = kasada()
    d.slot_map[0] = None
    with pytest.raises(DegraderError):
        dg.plan_jobs(d, sample_job())


# ---- 合成（偽の TRIM 出力） -----------------------------------------------------
def _fake_merged(folder: Path, total_A: float, vac, ion, n_ions=1000, trans=0, back=0):
    """箔＋試料の全体を len(vac) ビンにした表（窓なし）。trans/back は RANGE.txt の 3 行ブロック。"""
    depth_hi = np.arange(1, len(vac) + 1) * total_A / len(vac)
    m = folder / "merged"
    m.mkdir(parents=True)
    rows_v = "\r\n".join(f"{d:.6E}  {v / 2:.6E}  {v / 2:.6E}" for d, v in zip(depth_hi, vac))
    rows_r = "\r\n".join(f"{d:.6E}  {c:.6E}  0.0000E+00" for d, c in zip(depth_hi, ion))
    head = f" Total Ions calculated ={n_ions:.2f}\r\n"
    blk = (f" Transmitted Ions ={trans if trans else ''};  Backscattered Ions ={back if back else ''}\r\n"
           " (These are not included in Projected Range or Straggle calculations.)\r\n\r\n") if trans or back else ""
    (m / "VACANCY.txt").write_bytes((head + "   DEPTH   VAC\r\n-----\r\n" + rows_v + "\r\n").encode("latin-1"))
    (m / "RANGE.txt").write_bytes((head + blk + "   DEPTH   IONS\r\n-----\r\n" + rows_r + "\r\n").encode("latin-1"))
    return folder


def _fake_transmit(folder: Path, energies_eV, n_back=0):
    m = folder / "merged"
    m.mkdir(parents=True)
    t = ["=== TRANSMIT.txt ===", " Ion  Atom   Energy  Depth"] + [
        f"T {i + 1:4d}  2 {e:.7E}   5000015E-02 -.8494E+03 -.2669E+03   .9996620 -.0096461 -.0241416"
        for i, e in enumerate(energies_eV)]
    b = ["=== BACKSCAT ==="] + [f"B {i + 1:4d}  2 .1000000E+05   -.1E+00 .1E+01 .1E+01  -.9 .1 .1" for i in range(n_back)]
    (m / "TRANSMIT.txt").write_bytes("\r\n".join(t).encode("latin-1"))
    (m / "BACKSCAT.txt").write_bytes("\r\n".join(b).encode("latin-1"))
    return folder


def _fake_run(tmp_path, d):
    """各種類：試料の部分は一様（vac = 1e-3·(k+1) /Å/ion、止まった割合 0.5）、箔の部分は vac 5e-3・止まった割合 0.3、
    後方散乱 0.02、突き抜け 0.03。穴は試料に 0.95 が止まる。"""
    plan = dg.plan_jobs(d, sample_job())
    stack, trans = {}, {}
    for k, t in enumerate(plan.types):
        lay = t.stack.inp.layers
        target = sum(ly.width_A for ly in lay)
        total = t.window_A or target                            # 表の深さの範囲（標的より深いことがある）
        z_hi = np.arange(1, 101) * total / 100
        z_lo = z_hi - total / 100
        foil = t.thickness_um * 1e4 if t.kind == "foil" else 0.0
        in_foil = z_hi <= foil + 1e-6
        # 試料の中にある長さの割合（標的の底をまたぐビンは一部だけ。TRIM はビン幅あたりで書く）
        frac_in = np.clip((np.minimum(z_hi, target) - np.maximum(z_lo, foil)) / (total / 100), 0.0, 1.0)
        frac_in[in_foil] = 0.0
        n_f = int(in_foil.sum())
        w = total / 100 * 1e-8                                  # ビン幅 [cm]
        vac = np.where(in_foil, 5e-3, 1e-3 * (k + 1) * frac_in)
        frac_s = 0.95 if t.kind == "open" else 0.5
        ion = np.where(in_foil, 0.3 / max(n_f, 1) / w, frac_s * frac_in / frac_in.sum() / w)
        stack[t.key] = _fake_merged(tmp_path / f"run_{t.key}", total, vac, ion, trans=30, back=20)
        if t.transmit is not None:
            trans[t.key] = _fake_transmit(tmp_path / f"tr_{t.key}", [1.8e6 - 1e5 * k] * 990 + [1.7e6 - 1e5 * k] * 5, 3)
    return plan, stack, trans


def test_combine_rezero_rebin_and_bookkeeping(tmp_path):
    plan, stack, trans = _fake_run(tmp_path, kasada(100.0))
    res = dg.combine(plan, stack, trans)
    assert len(res.depth_um) == 100
    assert res.depth_um[0] == pytest.approx(0.03) and res.depth_um[-1] == pytest.approx(3.0)
    want = sum(float(t["weight"]) * t["vac"] for t in res.types)
    np.testing.assert_allclose(res.combined_vac, want)
    st = {t["key"]: t["stats"] for t in res.types}
    for k, t in enumerate(res.types):          # 箔の空孔（5e-3）は入らない。試料の値はそのまま
        np.testing.assert_allclose(t["vac"], 1e-3 * (k + 1), rtol=1e-5)    # 表は有効数字 7 桁
    f1 = st["foil1"]
    assert f1["stopped_in_foil_fraction"] == pytest.approx(0.3)
    assert f1["backscattered_fraction_stack"] == pytest.approx(0.02)
    assert f1["transmitted_fraction_stack"] == pytest.approx(0.03)
    # 試料の部分（0.5）は 3 µm までとその先（試料の最後の層を伸ばした分）に分かれる。合計で 1 に閉じる
    ext = (plan.types[1].stack.inp.layers[1].width_A - 30000.0) / plan.types[1].stack.inp.layers[1].width_A
    assert f1["stopped_beyond_sample_fraction"] == pytest.approx(0.5 * ext, rel=1e-4)   # 表は有効数字 7 桁
    assert f1["stopped_in_sample_fraction"] == pytest.approx(0.5 * (1 - ext), rel=1e-5)
    assert f1["balance"] == pytest.approx(0.85, rel=1e-5) and not f1["boundary_bin_mixed"]
    assert st["open"]["stopped_in_foil_fraction"] == 0 and st["open"]["stopped_in_sample_fraction"] == pytest.approx(0.95)
    assert st["open"]["loss_fraction"] == 0.0
    assert f1["n_ions"] == 1000 and f1["transmitted"] == 995 and f1["backscattered"] == 3
    assert f1["loss_fraction"] == pytest.approx(0.005) and f1["stopped_fraction"] == pytest.approx(0.002)
    assert f1["mean_energy_keV"] == pytest.approx((990 * 1700 + 5 * 1600) / 995)     # foil1 は 2 番目（k=1）


def test_rebin_conserves_integral():
    lo, hi = np.array([0.0, 0.7, 1.4]), np.array([0.7, 1.4, 2.1])
    val = np.array([1.0, 2.0, 3.0])
    edges = np.linspace(0, 2.1, 7)
    out = dg.rebin(lo, hi, val, edges)
    assert float((out * np.diff(edges)).sum()) == pytest.approx(float((val * (hi - lo)).sum()))
    assert out[0] == pytest.approx(1.0) and out[2] == pytest.approx(2.0)


def test_unaligned_boundary_bin_is_split_by_length(tmp_path):
    d = Degrader("t", "thin", "slots", 1, [DegraderEntry("foil", al(), 0.02)], [0])
    plan = dg.plan_jobs(d, sample_job())
    total = sum(ly.width_A for ly in plan.types[0].stack.inp.layers)       # 3.02 µm（そろえられない）
    vac = np.full(100, 1e-3)
    ion = np.full(100, 1.0 / (total * 1e-8))                                 # 一様に全部止まる
    stack = {"foil1": _fake_merged(tmp_path / "f", total, vac, ion)}
    res = dg.combine(plan, stack, {})
    s = res.types[0]["stats"]
    assert s["boundary_bin_mixed"] and s["stopped_in_foil_fraction"] == pytest.approx(200 / total)
    assert s["balance"] == pytest.approx(1.0)


def test_all_ions_stopped_in_foil(tmp_path):
    d = Degrader("x", "厚いAl", "slots", 2, [DegraderEntry("open"), DegraderEntry("foil", al(), 50.0)], [0, 1])
    plan = dg.plan_jobs(d, sample_job())
    tot = sum(ly.width_A for ly in plan.types[1].stack.inp.layers)
    stack = {"open": _fake_merged(tmp_path / "o", 30000.0, np.ones(100) * 1e-3, np.ones(100)),
             "foil1": _fake_merged(tmp_path / "f", tot, np.zeros(100), np.zeros(100))}
    trans = {"foil1": _fake_transmit(tmp_path / "t", [])}
    res = dg.combine(plan, stack, trans)
    f = res.types[1]["stats"]
    assert f["transmitted_fraction"] == 0 and f["loss_fraction"] == 1.0 and f["mean_energy_keV"] is None
    np.testing.assert_allclose(res.combined_vac, 0.5e-3)


def test_write_results_are_scannable_and_cite_foils(tmp_path, atom_mini):
    from srim_studio.core.ed import load_db
    recs, srcs = load_db()
    al_db = material_from_formula("Al", "Al", 2.70, atom_mini, recs, srcs, "element_only")
    d = kasada(100.0)
    for e in d.entries[1:4]:
        e.material = al_db
    plan, stack, trans = _fake_run(tmp_path, d)
    checks = [{"label": "Ta", "stops": True, "text": "ok"}]
    summary = dg.finish(plan, stack, trans, tmp_path / "bundle", {"srim-studio": "9.9"}, checks)
    b = tmp_path / "bundle"
    assert sorted(p.name for p in b.iterdir()) == ["combined", "degrader.json", "degrader_summary.csv",
                                                   "type_foil1", "type_foil2", "type_foil3", "type_open"]
    assert summary["duty"] == pytest.approx(15 / 18) and summary["duty_text"] == "5/6"
    assert [t["weight_text"] for t in summary["types"]] == ["1/5", "4/15", "4/15", "4/15"]
    assert summary["shield_checks"] == checks
    for name in ("combined", "type_foil2"):
        r, problems = scan_result_dir(b / name, None)
        assert r is not None and not problems
        assert [ly.name for ly in r.inp.layers] == ["SiO2"] and r.n_ions == 1000
    prof = np.loadtxt(b / "combined" / "profile.csv", delimiter=",", skiprows=1, encoding="utf-8-sig")
    np.testing.assert_allclose(prof[:, 1], dg.combine(plan, stack, trans).combined_vac, rtol=1e-4)
    refs = (b / "combined" / "references.txt").read_text(encoding="utf-8")
    assert "Konobeyev" in refs and "Al foil" in refs        # 箔（Al）の E_d の出典
    methods = (b / "combined" / "methods.txt").read_text(encoding="utf-8")
    assert "18-slot degrader wheel" in methods and "5/6" in methods and "4/15" in methods
    assert scan_result_dir(b / "combined", None)[0].duty == pytest.approx(15 / 18)
    assert dg.recipe_duty({}) == 1.0


# ---- 時間の換算（duty） -----------------------------------------------------------
class _R:
    def __init__(self, v):
        self.value = v


def test_plan_outputs_duty():
    rules = {"beam_power_warn_W_cm2": _R(1.0)}
    p = Plan(current_uA=1.0, charge=1, area_cm2=1.0)
    full = plan_outputs(p, 1e16, 3000.0, 1e-16, rules)
    wheel = plan_outputs(p, 1e16, 3000.0, 1e-16, rules, duty=15 / 18)
    assert "duty" not in full
    assert wheel["time_s"] == pytest.approx(full["time_s"] * 18 / 15)
    assert wheel["dpa_rate"] == pytest.approx(full["dpa_rate"] * 15 / 18)
    assert wheel["power_W_cm2"] == full["power_W_cm2"] and wheel["flux"] == full["flux"]
    t = plan_outputs(replace(p, mode="time", time_s=3600.0), None, 3000.0, 1e-16, rules, duty=0.5)
    assert t["phi"] == pytest.approx(full["flux"] * 3600 * 0.5)


# ---- 保存 ------------------------------------------------------------------------
def test_workspace_roundtrip_and_delete(tmp_path):
    ws = Workspace(tmp_path / "ws.json")
    d = kasada(100.0)
    ws.degraders[d.id] = d
    ws.beams["b1"] = BeamObj("b1", "He", None, 3000.0, degrader_id=d.id)
    ws.save()
    ws2 = Workspace(tmp_path / "ws.json")
    assert ws2.load() is None
    assert ws2.degraders[d.id].to_dict() == d.to_dict() and ws2.beams["b1"].degrader_id == d.id
    raw = ws2.get_raw("degrader", d.id)
    ws2.put_raw("degrader", "copy", {**raw, "id": "copy"})
    assert ws2.degraders["copy"].counts() == d.counts()
    assert "ビーム 1 件" in delete_degrader(ws2, d.id)
    ws2.beams["b1"].degrader_id = ""
    assert delete_degrader(ws2, d.id) is None and d.id not in ws2.degraders


def test_old_workspace_without_degraders_loads(tmp_path):
    p = tmp_path / "ws.json"
    p.write_text(json.dumps({"version": 1, "beams": {"b": {"id": "b", "ion": "Si", "energy_keV": 3000.0}}}),
                 encoding="utf-8")
    ws = Workspace(p)
    assert ws.load() is None and ws.degraders == {} and ws.beams["b"].degrader_id == ""


# ---- 部品 ------------------------------------------------------------------------
def test_merge_job_only_events(tmp_path):
    c = tmp_path / "c1"
    c.mkdir()
    (c / "TRANSMIT.txt").write_bytes(b"=== T ===\r\nT    1  2 .1E+07  5E+04 0 0 1 0 0\r\n")
    (c / "BACKSCAT.txt").write_bytes(b"=== B ===\r\n")
    (c / "TDATA.txt").write_bytes(b"Total Ions calculated =  000001\r\n")
    (c / "RANGE.txt").write_bytes(b" Total Ions calculated =0.41\r\n")      # 突き抜けると端数（合算できない）
    written = merge_job([c], [1], tmp_path / "m", only=EVENTS_ONLY_FILES)
    assert sorted(written) == ["BACKSCAT.txt", "TDATA.txt", "TRANSMIT.txt"]


def test_srmodule_parse_and_csda():
    tb = srmodule.parse_output((FIX / "sr_module" / "He_in_Al.txt").read_text(encoding="latin-1"))
    assert tb.energy_keV[0] == 10.0 and tb.energy_keV[-1] == 10000.0
    assert tb.at(1000.0, "range_um") == pytest.approx(3.18) and tb.at(3000.0, "range_um") == pytest.approx(10.68)
    assert tb.at(10.0, "range_um") == pytest.approx(0.0882)
    # CSDA：飛程の差の厚さを抜けたら、ほぼ下のエネルギーになる（直進の近似なので射影飛程とは数 % ずれる）
    e = tb.residual_energy(3000.0, 10.68 - 3.18)
    assert e == pytest.approx(1000.0, rel=0.15)
    assert tb.residual_energy(3000.0, 20.0) == 0.0 and tb.residual_energy(3000.0, 0.0) == 3000.0
    with pytest.raises(srmodule.SRModuleError):
        srmodule.parse_output("nothing")


def test_stopping_table_with_fake_runner_and_shield_check(tmp_path):
    srim = tmp_path / "SRIM"
    (srim / "SR Module").mkdir(parents=True)
    (srim / "SR Module" / "SRModule.exe").write_bytes(b"")
    srmodule.clear_cache()
    calls = []

    def fake(exe, cwd, timeout):
        calls.append((cwd / "SR.IN").read_text(encoding="ascii"))
        (cwd / srmodule.OUT_NAME).write_bytes((FIX / "sr_module" / "He_in_Al.txt").read_bytes())

    def table(m):
        return srmodule.stopping_table(srim, tmp_path / "w", 2, 4.003, m.density, m.atoms, 3500.0, runner=fake)
    d = Degrader("x", "w", "slots", 3, [DegraderEntry("open"), DegraderEntry("shield", al(), 11.5),
                                        DegraderEntry("shield", al(), 100.0)], [0, 1, 2])
    beam = Beam("He", 2, 4.003, 3000.0)
    rows = dg.check_shields(d, beam, table)
    assert [r["stops"] for r in rows] == [False, True]          # 10.68 + 3×0.42 = 11.95 µm
    assert rows[0]["range_um"] == pytest.approx(10.68) and "厚くして" in rows[0]["text"]
    assert len(calls) == 1 and '13   "Al"   1.0   26.982' in calls[0]       # 同じ材料は 1 回だけ
    est = dg.foil_estimates(Degrader("y", "f", "slots", 1, [DegraderEntry("foil", al(), 5.0)], [0]), beam, table)
    assert 1000 < est[0]["energy_out_keV"] < 3000
    srmodule.clear_cache()


def test_to_slots_in_slots_mode_uses_current_counts():
    d = kasada(100.0)
    d.slot_map = [0] * 9 + [1] * 9          # 編集後（percent は作った時の値のまま）
    s, report, _ = dg.to_slots(d, 6)
    assert s.counts() == [3, 3, 0, 0, 0] and report[0]["percent"] == pytest.approx(50.0)


def test_transmission_reads_wide_ion_numbers(tmp_path):
    m = tmp_path / "merged"
    m.mkdir()
    (m / "TRANSMIT.txt").write_bytes(b"== T ==\r\nT 9999  2 .1000000E+07  5E+04 0 0 1 0 0\r\n"
                                     b"T10000  2 .2000000E+07  5E+04 0 0 1 0 0\r\n")
    st = dg.transmission(m, 10000)
    assert st["transmitted"] == 2 and st["mean_energy_keV"] == pytest.approx(1500.0) and st["backscattered"] == 0


def test_window_recorded_in_results(tmp_path):
    plan, stack, trans = _fake_run(tmp_path, kasada(100.0))
    summary = dg.finish(plan, stack, trans, tmp_path / "b", {"srim-studio": "t"})
    assert len(summary["adjustments"]) == 3 and all("深さの範囲" in a for a in summary["adjustments"])
    assert not summary["warnings"]
    m = (tmp_path / "b" / "type_foil1" / "methods.txt").read_text(encoding="utf-8")
    assert "depth tally range was set to" in m and "target was not changed" in m
    assert "beyond the target bottom" in (tmp_path / "b" / "combined" / "methods.txt").read_text(encoding="utf-8")
    js = json.loads((tmp_path / "b" / dg.DEGRADER_FILE).read_text(encoding="utf-8"))
    assert js["types"][1]["stats"]["window_A"] == pytest.approx(plan.types[1].window_A)


@pytest.mark.parametrize("n,article", [(1, "a"), (6, "a"), (8, "an"), (10, "a"), (11, "an"), (12, "a"), (18, "an"), (80, "an"),
                                       (89, "an"), (90, "a"), (100, "a"), (118, "a"), (180, "a"), (800, "an"), (1000, "a")])
def test_wheel_article(n, article):
    assert dg.wheel_text(n) == f"{article} {n}-slot degrader wheel"


def test_methods_article_in_sentence():
    assert dg.methods_text(dg.plan_jobs(kasada(100.0), sample_job()), 1000, "t").startswith(
        "The sample was irradiated through an 18-slot degrader wheel (")
