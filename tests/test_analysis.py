import math
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from srim_studio import i18n
from srim_studio.core import analysis
from srim_studio.core.analysis import (
    AutoRegions, Region, atomic_density, auto_regions, default_regions, dpa, dpa_per_fluence,
    hemisphere_mean, implanted, indentation, load_rules, make_profile, new_custom_region, nice_ticks,
    pillar, region_mean, region_stats, validate_rule, with_overrides,
)
from srim_studio.core.elements import load_atomdata
from srim_studio.core.trimin import Layer, TargetAtom, read_trim_in

SI = TargetAtom("Si", 14, 28.0855, 1 / 3, 37.0, 2.0, 4.7)
O = TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
SIO2_ATOMS = [SI, O]
SIO2 = Layer("SiO2", 30000.0, 2.65, SIO2_ATOMS)
RULES = load_rules()
N_SIO2 = 7.968e22


def synth(depth_hi, vac, ion, density=2.65, layers=None):
    layers = layers or [Layer("SiO2", 30000.0, density, SIO2_ATOMS)]
    return make_profile(np.asarray(depth_hi, float), np.asarray(vac, float), np.asarray(ion, float), layers)


def grid(n, step):
    return np.round(step * np.arange(1, n + 1), 10)


def synth_rising():
    return synth(grid(20, 0.1), np.linspace(0.01, 0.2, 20), np.zeros(20))


def synth_falling():
    return synth(grid(20, 0.1), 0.1 * np.exp(-np.arange(20) / 3), np.zeros(20))


def synth_zero():
    return synth(grid(10, 0.1), np.zeros(10), np.zeros(10))


def synth_flat_then_peak():
    v = np.zeros(30)
    v[:20] = 0.01
    v[20:25] = [0.03, 0.05, 0.06, 0.05, 0.03]
    return synth(grid(30, 0.1), v, np.zeros(30))


def synth_narrow_plateau():
    v = np.zeros(30)
    v[:2] = 0.01
    v[2:25] = np.linspace(0.02, 0.1, 23)
    return synth(grid(30, 0.1), v, np.zeros(30))


def synth_peak_at(c, width):
    d = grid(30, 0.1)
    centres = d - 0.05
    return synth(d, np.exp(-0.5 * ((centres - c) / width) ** 2), np.zeros(30))


def synth_ratio3(t=0.6):
    v = np.array([0.03, 0.03, 0.02, 0.02, 0.015, 0.01, 0.01, 0.005, 0.0, 0.0])
    return synth(grid(10, 0.1), v, np.zeros(10))


def two_bins():
    return synth([0.1, 0.2, 0.3], [1, 3, 1], [0, 0, 0]), np.array([1.0, 3.0, 1.0])


# ---- 原子密度・ビン・dpa -------------------------------------------------
def test_atomic_density_sio2():
    assert atomic_density(2.65, SIO2_ATOMS) == pytest.approx(N_SIO2, rel=1e-3)


def test_atomic_density_unnormalized_stoich():
    assert atomic_density(2.65, [replace(SI, stoich=1), replace(O, stoich=2)]) == pytest.approx(N_SIO2, rel=1e-3)


def test_bins_from_upper_edges():
    p = synth([0.1, 0.2, 0.3], [1, 1, 1], [0, 0, 0])
    assert p.lo_um.tolist() == [0, 0.1, 0.2]
    assert p.hi_um.tolist() == [0.1, 0.2, 0.3]


def test_two_layers_density_by_bin_centre():
    layers = [Layer("SiO2", 1500.0, 2.65, SIO2_ATOMS), Layer("Si", 30000.0, 2.33, [replace(SI, stoich=1)])]
    p = synth([0.1, 0.2, 0.3], [1, 1, 1], [0, 0, 0], layers=layers)
    assert p.n[0] == pytest.approx(N_SIO2, rel=1e-3)           # 中心 0.05
    assert p.n[1] == pytest.approx(2.33 * analysis.N_A / 28.0855, rel=1e-6)   # 中心 0.15 は境界以上 → Si
    assert p.n[2] == p.n[1]


def test_deeper_than_layers_uses_last_layer():
    layers = [Layer("SiO2", 1000.0, 2.65, SIO2_ATOMS)]
    p = synth([0.05, 0.5], [1, 1], [0, 0], layers=layers)
    assert p.n[1] == pytest.approx(N_SIO2, rel=1e-3)


def test_dpa_formula():
    p = synth([0.1], [0.01], [0])
    assert dpa(p, 1e16)[0] == pytest.approx(0.01 * 1e8 * 1e16 / 7.968e22, rel=1e-3)
    assert dpa_per_fluence(p)[0] * 1e16 == pytest.approx(dpa(p, 1e16)[0])


def test_implanted_at_pct():
    p = synth([0.1], [0.01], [3e5])
    c, at = implanted(p, 1e16)
    assert c[0] == pytest.approx(3e5 * 1e16)
    assert at[0] == pytest.approx(c[0] / p.n[0] * 100)


# ---- 平均 -----------------------------------------------------------------
def test_region_mean_overlap_weighted():
    p = synth([0.1, 0.2], [1, 3], [0, 0])
    y = np.array([1.0, 3.0])
    assert region_mean(p, y, 0.05, 0.2) == pytest.approx((0.05 * 1 + 0.1 * 3) / 0.15)


def test_region_mean_swapped_and_clamped():
    p, y = two_bins()
    assert region_mean(p, y, 0.2, 0.05) == region_mean(p, y, 0.05, 0.2)
    assert region_mean(p, y, -1, 99) == region_mean(p, y, 0, p.hi_um[-1])


def test_region_mean_zero_width_is_nan():
    p, y = two_bins()
    assert math.isnan(region_mean(p, y, 0.1, 0.1))
    assert math.isnan(region_mean(p, y, 5.0, 6.0))      # 範囲外


def test_hemisphere_mean():
    n = 100
    p_const = synth(grid(n, 0.01), np.ones(n), np.zeros(n))
    y_const = np.full(n, 2.5)
    assert hemisphere_mean(p_const, y_const, 1.0) == pytest.approx(2.5)
    centres = (p_const.lo_um + p_const.hi_um) / 2
    assert hemisphere_mean(p_const, centres, 1.0) == pytest.approx(3 / 8, rel=1e-3)


def test_hemisphere_mean_radius_beyond_profile_uses_available_bins():
    p = synth([0.1, 0.2], [1, 1], [0, 0])
    assert hemisphere_mean(p, np.array([2.0, 2.0]), 5.0) == pytest.approx(2.0)
    assert math.isnan(hemisphere_mean(p, np.array([2.0, 2.0]), 0.0))


# ---- 自動判定 -------------------------------------------------------------
def test_truncated_when_ions_transmit():
    p = synth_rising()
    a = auto_regions(p, RULES, 9.9)
    assert a.truncated and a.damage_end_um == p.hi_um[-1]


def test_not_truncated_for_normal_profile():
    a = auto_regions(synth_flat_then_peak(), RULES, 1.2)
    assert not a.truncated and a.damage_end_um == pytest.approx(2.6)
    assert a.peak == pytest.approx((2.0, 2.5))


def test_no_plateau_when_peak_at_surface():
    p = synth_falling()
    a = auto_regions(p, RULES, 0.5)
    assert a.plateau is None and a.plateau_reason
    assert [r.kind for r in default_regions(p, RULES, 0.5)][0] == "damage_layer"


def test_all_zero_vacancies():
    a = auto_regions(synth_zero(), RULES, 1.0)
    assert a.damage_end_um is None and a.peak is None and a.plateau is None and a.plateau_reason
    assert default_regions(synth_zero(), RULES, 1.0) == []


def test_plateau_capped_by_half_rp():
    assert auto_regions(synth_flat_then_peak(), RULES, 1.2).plateau == pytest.approx((0.0, 0.6))


def test_plateau_too_narrow_reason():
    a = auto_regions(synth_narrow_plateau(), RULES, 5.0)
    assert a.plateau is None and "20%" in a.plateau_reason


def test_peak_mode_edge():
    rules = with_overrides(RULES, {"damage_edge_mode": {"value": "peak", "source": ""}})
    p = synth_peak_at(1.95, width=0.1)
    a = auto_regions(p, rules, 1.5)
    assert a.damage_end_um == pytest.approx(1.95) and not a.truncated


def test_fallback_to_damage_layer_is_visible_in_result():
    a = auto_regions(synth_falling(), RULES, 0.5)
    assert isinstance(a, AutoRegions) and a.plateau is None and a.damage_end_um is not None


# ---- きまりのファイル -----------------------------------------------------
def test_rules_file_fields():
    rules = load_rules()
    assert set(rules) == {
        "damage_edge_mode", "damage_edge_fraction", "damage_smooth_bins", "plateau_factor", "plateau_surface_bins",
        "plateau_rp_cap", "plateau_min_width", "peak_fraction", "indent_plastic_factor", "indent_strict_factor",
        "indent_safe_divisor",
        "indent_min_um", "plastic_mean_method", "pillar_aspect", "pillar_height_fraction",
        "pillar_min_diameter_um", "pillar_uniform_ratio_max", "beam_power_warn_W_cm2"}
    assert {k for k, r in rules.items() if r.provisional} == {
        "damage_edge_fraction", "damage_smooth_bins", "plateau_factor", "plateau_surface_bins",
        "plateau_min_width", "peak_fraction", "plastic_mean_method", "pillar_uniform_ratio_max",
        "beam_power_warn_W_cm2"}
    assert all(r.source for r in rules.values() if not r.provisional)
    assert all(r.label for r in rules.values())
    assert rules["indent_plastic_factor"].value == 5 and rules["pillar_aspect"].value == 2.0
    assert rules["damage_edge_fraction"].value == 0.01


def test_override_provisional_flag():
    r = with_overrides(load_rules(), {"indent_plastic_factor": {"value": 4, "source": ""}})["indent_plastic_factor"]
    assert r.source == ""
    assert r.value == 4 and r.provisional
    r = with_overrides(load_rules(), {"indent_plastic_factor": {"value": 4, "source": "研究室の決まり"}})["indent_plastic_factor"]
    assert r.value == 4 and not r.provisional and r.source == "研究室の決まり"
    assert load_rules()["indent_plastic_factor"].value == 5     # 元は変わらない


def test_override_unknown_key_raises():
    with pytest.raises(KeyError):
        with_overrides(RULES, {"nope": {"value": 1, "source": ""}})


# ---- PIE -----------------------------------------------------------------
def test_indentation_from_t():
    assert indentation(2.40, RULES) == pytest.approx({"h_max_um": 0.48, "strict_um": 2.40 / 8.4, "safe_um": 0.24,
                                                      "plastic_um": 2.40, "min_um": 0.1})


def test_pie_two_limits_rule_and_conversion():
    """本人の決定（2026-12-15・案 C）：既定の h ≦ t/5（Kiener 2012・Kareer 2018）に、Geng 2024 の R ＝ 3a を
    換算した厳しい側 h ≦ t/8.4 を並べる。8.4 はチュートリアルの「もっと読む」・設計の追記と同じ数（3/tan 19.7° ≈ 8.38 の丸め）。"""
    r = RULES["indent_strict_factor"]
    assert r.value == 8.4 and not r.provisional
    assert round(3 / math.tan(math.radians(19.7)), 1) == r.value
    assert "Geng et al. 2024" in r.source and "155013" in r.source and "3a" in r.source
    assert "Kiener et al. 2012" in RULES["indent_plastic_factor"].source
    assert "Kareer et al. 2018" in RULES["indent_plastic_factor"].source
    assert analysis.short_cite(RULES["indent_plastic_factor"].source) == "Kiener 2012・Kareer 2018"
    assert analysis.short_cite(r.source) == "Geng 2024"
    assert analysis.short_cite("研究室の決まり") == "研究室の決まり" and analysis.short_cite("") == ""


def test_pie_two_limits_for_example_a():
    """同梱の例題 A（3 MeV Si → SiC、t ＝ 1.70 µm）：上限 0.34、厳しい側 0.20（202 nm）、安全側 0.17 µm。"""
    from srim_studio.tutorial import answers
    v = answers.compute()
    assert v["damage_end_um"] == pytest.approx(1.70, abs=0.005)
    ind = indentation(v["damage_end_um"], RULES)
    assert ind["h_max_um"] == pytest.approx(0.34, abs=0.001)
    assert ind["strict_um"] == pytest.approx(0.2024, abs=0.0005)
    assert ind["safe_um"] == pytest.approx(0.17, abs=0.001)
    assert ind["safe_um"] < ind["strict_um"] < ind["h_max_um"]          # 厳しい側は t/5 と t/10 の間


def test_pie_methods_text_cites_both_limits():
    text = analysis.pie_methods_text(1.70, RULES)
    first, rest = text.split("\n\n", 1)
    assert "t = 1.70 µm" in first and "falls to 1 % of its peak" in first
    assert "h ≤ t/5 = 0.34 µm" in first and "Kiener et al. 2012; Kareer et al. 2018" in first
    assert "h ≤ t/8.4 = 0.20 µm" in first and "R = 3a used by Geng et al. (2024)" in first and "tan 19.7°" in first
    assert "J. Mater. Res. 27, 2724 / Kareer et al. 2018, J. Nucl. Mater. 498, 274" in rest and "conversion made in SRIM Studio" in rest
    # 帯の端を手で動かしたとき（L）と、厳しい側のきまりを研究室の値に変えたとき
    rules = with_overrides(RULES, {"indent_strict_factor": {"value": 10, "source": "研究室の決まり"},
                                   "damage_edge_mode": {"value": "peak", "source": "x"}})
    t2 = analysis.pie_methods_text(1.45, rules, limit_um=1.5)
    assert "depth of the damage peak" in t2 and "L = 1.50 µm" in t2 and "h ≤ L/5 = 0.30 µm" in t2
    assert "h ≤ L/10 = 0.15 µm" in t2 and "(研究室の決まり)" in t2 and "Geng" not in t2


def test_pillar_warnings():
    w = pillar(synth_ratio3(), 0.6, RULES)
    assert w["height_um"] == pytest.approx(0.6) and w["diameter_um"] == pytest.approx(0.3)
    assert w["dpa_ratio"] == pytest.approx(3.0) and len(w["warnings"]) == 2


def test_pillar_ratio_inf_when_bottom_zero():
    p = synth_ratio3()
    assert pillar(p, 0.9, RULES)["dpa_ratio"] == math.inf


def test_pillar_no_warnings_when_gentle():
    p = synth([0.5, 1.0, 1.5, 2.0], [1.0, 1.1, 1.2, 1.3], [0] * 4)
    w = pillar(p, 1.0, RULES)
    assert w["warnings"] == [] and w["diameter_um"] == pytest.approx(0.5)


def test_new_custom_region_and_ids():
    p = synth_flat_then_peak()
    r1 = new_custom_region(p, RULES, [])
    assert r1.id == "custom-1" and r1.kind == "custom" and r1.manual
    t = auto_regions(p, RULES, 1.2).damage_end_um
    assert (r1.from_um, r1.to_um) == pytest.approx((t / 4, t / 2))
    r2 = new_custom_region(p, RULES, [r1])
    assert r2.id == "custom-2"


def test_region_stats_plain_and_indent():
    p = synth_flat_then_peak()
    phi = 1e16
    d = dpa(p, phi)
    s = region_stats(p, phi, Region("peak", "peak", "ピーク", 2.0, 2.5), RULES)
    assert s["dpa"] == pytest.approx(region_mean(p, d, 2.0, 2.5)) and s["atoms_cm3"] == 0 and s["at_pct"] == 0
    ind = Region("indent", "indent", "押し込みの塑性域", 0.0, 2.0)
    s = region_stats(p, phi, ind, RULES)
    assert s["dpa"] == pytest.approx(hemisphere_mean(p, d, 2.0))
    assert s["dpa_simple"] == pytest.approx(region_mean(p, d, 0.0, 2.0 / 5))
    simple = with_overrides(RULES, {"plastic_mean_method": {"value": "simple", "source": ""}})
    s2 = region_stats(p, phi, ind, simple)
    assert s2["dpa"] == pytest.approx(region_mean(p, d, 0.0, 2.0))


def test_nice_ticks():
    for v in (2.24, 0.345, 7e-4, 1.0, 0.3, 1e-9):
        top, ticks = nice_ticks(v)
        assert top >= v and ticks[0] == 0 and 2 <= len(ticks) <= 5
        assert np.allclose(np.diff(ticks), ticks[1] - ticks[0])
        assert top == ticks[-1]
    assert nice_ticks(2.24)[0] == 2.5
    assert nice_ticks(0)[0] > 0


# ---- 実データ -------------------------------------------------------------
ATOMDATA = Path(__file__).parent / "fixtures" / "ATOMDATA_mini"


def real_sio2_profile(real_srim_dir):
    from srim_studio.core.outputs import profile
    d = Path(real_srim_dir) / "20260928_SiO2_Si_3MeV"
    if not (d / "VACANCY.txt").exists():
        pytest.skip("実 SRIM 出力が無い")
    inp = read_trim_in((d / "TRIM.IN").read_text(encoding="utf-8", errors="replace"), load_atomdata(ATOMDATA))
    pr = profile(d)
    return make_profile(np.array(pr["depth_um"]), np.array(pr["vac_per_A_ion"]), np.array(pr["ion_dist"]), inp.layers)


def test_real_sio2_mockup_numbers(real_srim_dir):
    p = real_sio2_profile(real_srim_dir)
    assert p.n[0] == pytest.approx(7.97e22, rel=2e-3)
    d = dpa(p, 1e16)
    k = int(np.argmax(d))
    assert d[k] == pytest.approx(2.24, abs=0.005)
    assert (p.lo_um[k] + p.hi_um[k]) / 2 == pytest.approx(1.98, abs=0.03)
    assert region_mean(p, d, 0.10, 0.60) == pytest.approx(0.31, abs=0.005)
    assert region_mean(p, d, 0, 2.28) == pytest.approx(0.89, abs=0.005)
    assert region_mean(p, implanted(p, 1e16)[1], 0, 2.28) == pytest.approx(0.052, abs=0.001)
    assert implanted(p, 1e16)[1].max() == pytest.approx(0.345, abs=0.002)


def test_real_sio2_study_defaults(real_srim_dir):
    p = real_sio2_profile(real_srim_dir)
    d = dpa(p, 1e16)
    rp = 2.043
    a = auto_regions(p, RULES, rp)
    assert a.damage_end_um == pytest.approx(2.40, abs=1e-3) and not a.truncated
    assert a.plateau is None and "9%" in a.plateau_reason
    assert a.peak == pytest.approx((1.47, 2.19), abs=1e-3)
    assert region_mean(p, d, 0, a.damage_end_um) == pytest.approx(0.85, abs=0.005)
    ind = indentation(a.damage_end_um, RULES)
    assert ind["h_max_um"] == pytest.approx(0.48, abs=1e-3)
    assert hemisphere_mean(p, d, ind["plastic_um"]) == pytest.approx(0.69, abs=0.005)
    assert region_mean(p, d, 0, ind["h_max_um"]) == pytest.approx(0.28, abs=0.005)
    pl = pillar(p, a.damage_end_um, RULES)
    assert pl["diameter_um"] == pytest.approx(1.20, abs=1e-3) and pl["warnings"]
    assert [r.kind for r in default_regions(p, RULES, rp)] == ["damage_layer", "peak", "indent", "pillar"]


# ---- 査読の修正（I1〜I5） --------------------------------------------------
def _surface_peak(y0):
    v = np.zeros(100)
    v[: len(y0)] = y0
    return synth(grid(100, 0.03), v, np.zeros(100))


@pytest.mark.parametrize("y0", [[1, 0.3, 0.05, 0.005], [0.6, 1, 0.3, 0.05, 0.005]])
def test_surface_peak_has_no_plateau_overlapping_peak_band(y0):
    p = _surface_peak(y0)
    a = auto_regions(p, RULES, 0.05)
    assert a.plateau is None and "ピークが表面に近い" in a.plateau_reason
    assert [r.kind for r in default_regions(p, RULES, 0.05)] == ["damage_layer", "peak", "indent", "pillar"]


def test_plateau_never_overlaps_peak_band_in_normal_case():
    a = auto_regions(synth_flat_then_peak(), RULES, 1.2)
    assert a.plateau[1] <= a.peak[0]


def test_unsourced_override_roundtrip_stays_provisional():
    r = with_overrides(load_rules(), {"indent_plastic_factor": {"value": 4, "source": ""}})
    ser = analysis.serialize_overrides(r)
    assert set(ser) == {"indent_plastic_factor"} and ser["indent_plastic_factor"]["provisional"] is True
    again = with_overrides(load_rules(), ser)["indent_plastic_factor"]
    assert again.value == 4 and again.provisional and again.source == ""
    s2 = analysis.serialize_overrides(with_overrides(load_rules(), {"indent_plastic_factor": {"value": 4, "source": "研究室"}}))
    assert s2["indent_plastic_factor"]["provisional"] is False
    assert not with_overrides(load_rules(), s2)["indent_plastic_factor"].provisional


def test_region_stats_indent_reversed_and_out_of_range():
    p = synth_flat_then_peak()
    d = dpa(p, 1e16)
    fwd = region_stats(p, 1e16, Region("indent", "indent", "x", 0.5, 2.4), RULES)
    rev = region_stats(p, 1e16, Region("indent", "indent", "x", 2.4, 0.5), RULES)
    assert rev["dpa"] == pytest.approx(fwd["dpa"]) and rev["dpa_simple"] == pytest.approx(fwd["dpa_simple"])
    assert fwd["dpa"] == pytest.approx(hemisphere_mean(p, d, 2.4))
    big = region_stats(p, 1e16, Region("indent", "indent", "x", 0.0, 99.0), RULES)
    assert big["dpa"] == pytest.approx(hemisphere_mean(p, d, p.hi_um[-1]))
    assert big["dpa_simple"] == pytest.approx(region_mean(p, d, 0, p.hi_um[-1] / 5))


def test_truncated_in_peak_mode_too():
    rules = with_overrides(RULES, {"damage_edge_mode": {"value": "peak", "source": ""}})
    a = auto_regions(synth_rising(), rules, 9.9)
    assert a.truncated and a.damage_end_um == pytest.approx(1.95)


def test_pillar_buried_peak_warns_and_reports_uniform_height():
    v = np.array([0.2, 0.2, 0.2, 1.0, 0.5, 0.3, 0.2, 0.2, 0.1, 0.0])
    p = synth(grid(10, 0.1), v, np.zeros(10))
    pl = pillar(p, 0.8, RULES)
    assert pl["dpa_ratio"] == pytest.approx(5.0) and pl["warnings"]
    assert any("断面" in w for w in pl["warnings"])
    assert pl["uniform_height_um"] == pytest.approx(0.3)      # 0.2→0.2→0.2、4 つ目で 5 倍


def test_pillar_ratio_uses_bins_inside_height_only():
    v = np.array([0.2, 0.2, 0.2, 1.0, 0.5, 0.3, 0.2, 0.2, 0.1, 0.0])
    p = synth(grid(10, 0.1), v, np.zeros(10))
    pl = pillar(p, 0.3, RULES)
    assert pl["dpa_ratio"] == pytest.approx(1.0) and pl["warnings"][:0] == [] and len(pl["warnings"]) == 1  # 直径のみ
    assert pl["uniform_height_um"] == pytest.approx(0.3)


def test_real_pillar_ratio_inside_height(real_srim_dir):
    p = real_sio2_profile(real_srim_dir)
    a = auto_regions(p, RULES, 2.043)
    pl = pillar(p, a.damage_end_um, RULES)
    y = dpa_per_fluence(p)
    assert pl["dpa_ratio"] == pytest.approx(y[p.lo_um < a.damage_end_um - 1e-9].max() / y[p.lo_um < a.damage_end_um - 1e-9].min())
    assert 0 < pl["uniform_height_um"] < 1.0 and pl["warnings"]
    print("real pillar", pl)


# ---- validate_rule ----------------------------------------------------------


@pytest.mark.parametrize("key", ["indent_plastic_factor", "indent_strict_factor", "indent_safe_divisor", "pillar_aspect"])
@pytest.mark.parametrize("bad", [0, -1, float("nan"), float("inf")])
def test_validate_rule_positive_keys(key, bad):
    assert validate_rule(key, bad)
    assert validate_rule(key, 2.5) is None


def test_validate_rule_bins_must_be_odd_integers():
    for bad in (0, -3, 2, 4, 2.5):
        assert validate_rule("damage_smooth_bins", bad), bad
    for ok in (1, 3, 5):
        assert validate_rule("damage_smooth_bins", ok) is None
    assert validate_rule("plateau_surface_bins", 0)
    assert validate_rule("plateau_surface_bins", 2) is None


def test_validate_rule_enums_and_unknown_keys():
    assert validate_rule("damage_edge_mode", "peak") is None
    assert validate_rule("damage_edge_mode", "median")
    assert validate_rule("damage_edge_mode", 1)
    assert validate_rule("plastic_mean_method", "simple") is None
    assert validate_rule("plastic_mean_method", "x")
    assert validate_rule("no_such_rule", 1)
    assert validate_rule("indent_plastic_factor", "5")      # 数値のきまりに文字は入らない
    assert validate_rule("indent_plastic_factor", True)


def test_validate_rule_every_default_passes():
    for k, r in RULES.items():
        assert validate_rule(k, r.value) is None, k


def test_validate_rule_fractions():
    assert validate_rule("damage_edge_fraction", 1.0)
    assert validate_rule("damage_edge_fraction", 0.05) is None
    assert validate_rule("peak_fraction", 1.5)
    assert validate_rule("plateau_factor", 0.9)


def test_pillar_height_clamped_to_profile_like_its_region():
    """t·hf がプロファイルより深くても、数値は範囲と同じ clamp した高さから出す（deferred: Task 17）。"""
    p = synth_falling()                                   # 深さ 2.0 µm まで
    rules = with_overrides(RULES, {"pillar_height_fraction": {"value": 3.0, "source": ""}})
    pc = pillar(p, 1.5, rules)
    region = next(r for r in default_regions(p, rules, 1.0) if r.kind == "pillar")
    assert pc["height_um"] == pytest.approx(2.0) == pytest.approx(region.to_um)
    assert pc["diameter_um"] == pytest.approx(2.0 / float(rules["pillar_aspect"].value))


def test_load_rules_cached_but_returns_fresh_dict():
    a, b = load_rules(), load_rules()
    assert a == b and a is not b
    a.pop("indent_plastic_factor")
    assert "indent_plastic_factor" in load_rules()
