import json
import re
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import pytest

from srim_studio.core.analysis import atomic_density, dpa, dpa_per_fluence, load_rules, make_profile, region_mean
from srim_studio.core.elements import load_atomdata
from srim_studio.core.experiment import (
    Plan, fluence_for_dpa, fluence_for_time, format_duration_ja, parse_quantity, particle_flux, plan_errors,
    plan_outputs, power_density, time_for_fluence,
)
from srim_studio.core.flow import calc_flow, sci_parts
from srim_studio.core.trimin import read_trim_in

RULES = load_rules()
# 出力密度の目安は既定では無し（比べない）。比べる場合の試験は、設定で 1 W/cm² を入れたときと同じきまりで
RULES_WARN = {**RULES, "beam_power_warn_W_cm2": replace(RULES["beam_power_warn_W_cm2"], value=1.0)}
SIO2_FLOW_ARGS = dict(plan=Plan(0.20, 2, 1.0), flux=6.2415e11, time_s=16021.8, phi=1e16, vac_mean_per_A=0.0248,
                      region_label="プラトー 0.10–0.60 µm", density=2.65, mean_mass=20.03, n=7.968e22, dpa_mean=0.31)


@pytest.mark.parametrize("s", ["1e16", "1.0E+16", "1.0×10^16", "1.0 × 10¹⁶", "１．０ｅ１６", " 1e16 ", "1.0×10^+16"])
def test_parse_quantity(s):
    assert parse_quantity(s) == pytest.approx(1e16)


def test_parse_quantity_negative_exponent():
    assert parse_quantity("1.5×10⁻³") == pytest.approx(1.5e-3)
    assert parse_quantity("2e−3") == pytest.approx(2e-3)


@pytest.mark.parametrize("s", ["", "abc", "1e", "×10^16"])
def test_parse_quantity_errors(s):
    with pytest.raises(ValueError, match=r"[ぁ-んァ-ン一-龥]"):
        parse_quantity(s)


@pytest.mark.parametrize("s", ["1e999", "1.0×10^999", "1e99999999999", "-1e999"])
def test_parse_quantity_overflow(s):
    with pytest.raises(ValueError, match=r"[ぁ-んァ-ン一-龥]"):
        parse_quantity(s)


def test_parse_quantity_underflow_is_zero():
    assert parse_quantity("1e-999") == 0.0
    assert "current_uA" in plan_errors(Plan(current_uA=parse_quantity("1e-999")))   # 0 は plan 側で弾く


@pytest.mark.parametrize("sec", [float("nan"), float("inf"), -1.0, -float("inf")])
def test_format_duration_non_finite(sec):
    assert format_duration_ja(sec) == "—"


def test_flux_time_power():
    f = particle_flux(0.20, 2, 1.0)
    assert f == pytest.approx(6.2415e11, rel=1e-4)
    t = time_for_fluence(1e16, f)
    assert t == pytest.approx(16021.8, rel=1e-4) and format_duration_ja(t) == "4 時間 27 分"
    assert fluence_for_time(f, t) == pytest.approx(1e16)
    assert power_density(3000.0, f) == pytest.approx(0.300, rel=1e-3)
    assert fluence_for_dpa(0.31, 3.1e-17) == pytest.approx(1e16)


@pytest.mark.parametrize("sec,text", [(45, "45 秒"), (1620, "27 分"), (16021.8, "4 時間 27 分"), (3600, "1 時間 0 分"),
                                      (183600, "2 日 3 時間"), (59.7, "1 分")])
def test_format_duration_ja(sec, text):
    assert format_duration_ja(sec) == text
    assert ":" not in text


def test_plan_modes():
    base = dict(current_uA=0.20, charge=2, area_cm2=1.0)
    o = plan_outputs(Plan(**base, mode="time", time_s=3600), None, 3000.0, 3.1e-17, RULES)
    assert o["phi"] == pytest.approx(6.2415e11 * 3600, rel=1e-4)
    o = plan_outputs(Plan(**base, mode="dpa", target_dpa=0.31), None, 3000.0, 3.1e-17, RULES)
    assert o["phi"] == pytest.approx(1e16, rel=1e-3)
    o = plan_outputs(Plan(**base), 1e16, 3000.0, 3.1e-17, RULES_WARN)
    assert o["dpa_rate"] == pytest.approx(3.1e-17 * 6.2415e11, rel=1e-3) and o["power_ok"]
    assert o["time_text"] == "4 時間 27 分" and o["power_W_cm2"] == pytest.approx(0.3, rel=1e-3)


def test_plan_power_warning_only_with_a_threshold():
    """出力密度の目安は既定では無し：値（P = E·φ）は出すが比べない。目安を入れたときだけ比べる（本人 2026-12-12）。"""
    assert RULES["beam_power_warn_W_cm2"].value is None
    o = plan_outputs(Plan(current_uA=5.0, charge=1, area_cm2=0.1), 1e16, 3000.0, 3.1e-17, RULES)
    assert o["power_W_cm2"] == pytest.approx(150.0, rel=1e-3) and o["power_ok"] is None
    o = plan_outputs(Plan(current_uA=5.0, charge=1, area_cm2=0.1), 1e16, 3000.0, 3.1e-17, RULES_WARN)
    assert o["power_ok"] is False


def test_plan_missing_current():
    o = plan_outputs(Plan(), 1e16, 3000.0, 3.1e-17, RULES)
    assert o["flux"] is None and o["time_s"] is None and o["dpa_rate"] is None and o["power_ok"] is None


def test_plan_errors():
    assert set(plan_errors(Plan(current_uA=0, charge=0, area_cm2=-1))) == {"current_uA", "charge", "area_cm2"}
    assert plan_errors(Plan(current_uA=0.2)) == {}
    assert set(plan_errors(Plan(mode="time", time_s=0))) == {"time_s"}
    assert set(plan_errors(Plan(mode="dpa", target_dpa=-1))) == {"target_dpa"}
    assert all(re.search(r"[ぁ-んァ-ン一-龥]", m) for m in plan_errors(Plan(current_uA=0)).values())


def test_plan_invalid_current_gives_no_outputs():
    o = plan_outputs(Plan(current_uA=0.0), 1e16, 3000.0, 3.1e-17, RULES)
    assert o["flux"] is None


@pytest.mark.parametrize("v,d,exp", [(6.2415e11, 3, ("6.24", "11")), (1e16, 2, ("1.0", "16")),
                                     (1.94e-5, 3, ("1.94", "−5")), (0.0247, 3, ("0.0247", "")),
                                     (1620, 3, ("1,620", "")), (0, 3, ("0", "")), (None, 3, ("—", "")),
                                     (0.31, 2, ("0.31", "")), (9.999e11, 3, ("1.00", "12")), (-5.0e11, 3, ("−5.00", "11"))])
def test_sci_parts(v, d, exp):
    assert sci_parts(v, d) == exp


def test_no_superscripts_anywhere():
    f = calc_flow(**SIO2_FLOW_ARGS)
    s = json.dumps([asdict(x) for x in f["nodes"] + f["edges"]], ensure_ascii=False) + json.dumps(f["equation"], ensure_ascii=False)
    assert not re.search(r"[⁰⁴-⁹⁻₀-₉]", s)


def test_flow_shape():
    f = calc_flow(**SIO2_FLOW_ARGS)
    assert [n.id for n in f["nodes"]] == ["I", "flux", "phi", "vac", "vac_cm", "rho", "n", "dpa"]
    assert {n.kind for n in f["nodes"]} <= {"input", "derived", "answer"} and f["nodes"][-1].kind == "answer"
    assert f["highlight"]["flux"] == ["flux", "I-flux"]
    assert [e.id for e in f["edges"]] == ["I-flux", "flux-phi", "vac-vac_cm", "rho-n", "join"]
    e = {x.id: x for x in f["edges"]}
    assert (e["I-flux"].op, e["I-flux"].note, e["I-flux"].note2) == ("÷ q·e·A", "q = 2", "A = 1.00 cm²")
    assert (e["flux-phi"].op, e["flux-phi"].note) == ("× t", "4 時間 27 分")
    assert (e["vac-vac_cm"].op, e["vac-vac_cm"].op_exp, e["vac-vac_cm"].op_post) == ("× 10", "8", "Å/cm")
    assert e["vac-vac_cm"].note == "プラトー 0.10–0.60 µm の平均"
    assert e["rho-n"].note == "M = 20.03 g/mol（原子 1 個あたりの平均）"
    assert (e["join"].src, e["join"].dst, e["join"].op) == (["phi", "vac_cm", "n"], "dpa", "× × ÷")
    assert f["equation"] == [{"text": "dpa ="}, {"m": "2.48", "e": "6"}, {"text": "×"}, {"m": "1.0", "e": "16"},
                             {"text": "÷"}, {"m": "7.97", "e": "22"}, {"text": "="},
                             {"m": "0.31", "e": "", "answer": True}]


def test_flow_missing_current():
    f = calc_flow(**{**SIO2_FLOW_ARGS, "plan": Plan(), "flux": None, "time_s": None})
    nodes = {n.id: n for n in f["nodes"]}
    assert (nodes["I"].mantissa, nodes["I"].exponent) == ("—", "") and nodes["flux"].mantissa == "—"
    assert (nodes["phi"].mantissa, nodes["phi"].exponent) == ("1.0", "16")


# ---- 実データ -------------------------------------------------------------
ATOMDATA = Path(__file__).parent / "fixtures" / "ATOMDATA_mini"


def real_sio2_flow(real_srim_dir):
    from srim_studio.core.outputs import profile
    d = Path(real_srim_dir) / "20260928_SiO2_Si_3MeV"
    if not (d / "VACANCY.txt").exists():
        pytest.skip("実 SRIM 出力が無い")
    inp = read_trim_in((d / "TRIM.IN").read_text(encoding="utf-8", errors="replace"), load_atomdata(ATOMDATA))
    pr = profile(d)
    p = make_profile(np.array(pr["depth_um"]), np.array(pr["vac_per_A_ion"]), np.array(pr["ion_dist"]), inp.layers)
    plan = Plan(0.20, 2, 1.0)
    phi = 1e16
    flux = particle_flux(plan.current_uA, plan.charge, plan.area_cm2)
    layer = inp.layers[0]
    mass = layer.density * 6.02214076e23 / atomic_density(layer.density, layer.atoms)
    return calc_flow(plan=plan, flux=flux, time_s=time_for_fluence(phi, flux), phi=phi,
                     vac_mean_per_A=region_mean(p, p.vac, 0.10, 0.60), region_label="プラトー 0.10–0.60 µm",
                     density=layer.density, mean_mass=mass, n=float(p.n[0]),
                     dpa_mean=region_mean(p, dpa(p, phi), 0.10, 0.60))


def test_real_sio2_flow(real_srim_dir):
    f = real_sio2_flow(real_srim_dir)
    nodes = {n.id: n for n in f["nodes"]}
    assert (nodes["flux"].mantissa, nodes["flux"].exponent) == ("6.24", "11")
    assert (nodes["n"].mantissa, nodes["n"].exponent) == ("7.97", "22")
    assert (nodes["vac_cm"].mantissa, nodes["vac_cm"].exponent) == ("2.48", "6")
    assert (nodes["dpa"].mantissa, nodes["dpa"].exponent) == ("0.31", "")
    assert next(e for e in f["edges"] if e.id == "flux-phi").note == "4 時間 27 分"
