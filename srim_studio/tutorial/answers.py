"""クイズの答え（と、よくある誤りの値）を、同梱の例題から core の関数で計算する（docs/design/tutorial.md §2.5）。

同梱の値を直書きしない。分析の規則は例題を作った時点の写し（example.json の rules）で計算する。
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

import numpy as np

from srim_studio.core import analysis as an
from srim_studio.core import experiment as ex
from srim_studio.core.outputs import profile, summarize

EXAMPLES = Path(__file__).parent / "examples"
A_DIR = EXAMPLES / "A_si3000_sic2um"
B_DIR = EXAMPLES / "B_he3000_kasada18_f82h"


def example_json(folder: Path) -> dict:
    return json.loads((folder / "example.json").read_text(encoding="utf-8"))


def rules_of(snapshot: dict) -> dict[str, an.Rule]:
    """例題を作ったときのきまり（値と仮の印は写しから。単位・名前・出典は今の言語の辞書から）。
    あとで足したきまり（厳しい側の線 indent_strict_factor など）は同梱の既定値で補う。"""
    base = an.load_rules()
    out = dict(base)
    for k, v in snapshot.items():
        b = base.get(k)
        out[k] = an.Rule(k, v["value"], b.unit if b else "", b.label if b else k, b.source if b else "", bool(v["provisional"]))
    return out


def _inp(result_dir: Path):
    from srim_studio.core.workspace import _inp_from_dict
    recipe = json.loads((result_dir / "recipe.json").read_text(encoding="utf-8"))
    return _inp_from_dict(recipe["trim_input"])


def _profile(result_dir: Path):
    merged = result_dir / "merged"
    pr = profile(merged)
    inp = _inp(result_dir)
    return an.make_profile(pr["depth_um"], pr["vac_per_A_ion"], pr["ion_dist"], inp.layers), inp, summarize(merged)


def _wheel_counts(ex_b: dict) -> tuple[int, int, int]:
    """(スロットの数, 遮蔽のスロットの数, 穴のスロットの数)。例題 B のホイールの並びから数える。"""
    w = ex_b["wheel"]
    kinds = [w["entries"][i]["kind"] for i in w["slot_map"]]
    return len(kinds), kinds.count("shield"), kinds.count("open")


@lru_cache(maxsize=1)
def compute() -> dict:
    """答えの値の dict（キーは quizzes.json が使う名前）。"""
    exa = example_json(A_DIR)
    rules = rules_of(exa["rules"])
    p, inp, s = _profile(A_DIR / "kp")
    pf, _, sf = _profile(A_DIR / "fc")
    y, yf = an.dpa_per_fluence(p), an.dpa_per_fluence(pf)
    auto = an.auto_regions(p, rules, s["mean_range_um"])
    autof = an.auto_regions(pf, rules, sf["mean_range_um"])
    t = auto.damage_end_um
    m = int(np.argmax(p.vac))
    n = float(p.n[0])
    phi = float(exa["plan"]["phi"])
    lay_vac = an.region_mean(p, p.vac, 0.0, t)
    lay_dpa_pf = an.region_mean(p, y, 0.0, t)
    lay_dpa_pf_fc = an.region_mean(pf, yf, 0.0, autof.damage_end_um)
    ind = an.indentation(t, rules)
    pil = an.pillar(p, t, rules)
    atoms = inp.layers[0].atoms
    mean_mass = sum(a.stoich * a.mass for a in atoms) / sum(a.stoich for a in atoms)
    formula_mass = sum(a.mass for a in atoms)         # SiC の組 1 つ（Si 1・C 1）の式量
    plan = exa["plan"]
    flux = ex.particle_flux(plan["current_uA"], plan["charge"], plan["area_cm2"])
    phi_need = ex.fluence_for_dpa(plan["target_dpa"], lay_dpa_pf)
    t_s = ex.time_for_fluence(phi_need, flux)
    peak_pf = float(y[m])
    exb = example_json(B_DIR) if (B_DIR / "example.json").is_file() else None
    n_slots, n_shield, n_open = _wheel_counts(exb) if exb else (18, 3, 3)
    duty = (n_slots - n_shield) / n_slots
    he_flux = ex.particle_flux(0.10, 1, 1.0)
    he_t0 = ex.time_for_fluence(1.0e16, he_flux)
    v = {
        "rp_um": s["mean_range_um"], "drp_um": s["straggle_um"],
        "rp3_um": s["mean_range_um"] + 3 * s["straggle_um"], "rp1_um": s["mean_range_um"] + s["straggle_um"],
        "vac_kp": s["total_vac_per_ion"], "vac_fc": sf["total_vac_per_ion"],
        "fc_kp_ratio": sf["total_vac_per_ion"] / s["total_vac_per_ion"],
        "fc_kp_dpa_ratio": lay_dpa_pf_fc / lay_dpa_pf,
        "bin_nm": float(p.hi_um[0]) * 1000, "thickness_um": float(p.hi_um[-1]),
        "n_atoms": n, "density": inp.layers[0].density, "mass_si": atoms[0].mass, "mass_c": atoms[1].mass,
        "mean_mass": mean_mass, "formula_mass": formula_mass, "n_formula_unit": n * mean_mass / formula_mass,
        "peak_vac": float(p.vac[m]), "peak_depth_um": float((p.lo_um[m] + p.hi_um[m]) / 2),
        "peak_dpa_pf": peak_pf, "peak_dpa": peak_pf * phi,
        "damage_end_um": t, "peak_band_lo_um": auto.peak[0], "peak_band_hi_um": auto.peak[1],
        "layer_vac": lay_vac, "layer_dpa_pf": lay_dpa_pf, "layer_dpa": lay_dpa_pf * phi,
        "layer_dpa_no1e8": lay_dpa_pf * phi * 1e-8, "layer_dpa_div1e8": lay_dpa_pf * phi * 1e-16,
        "layer_dpa_formula_n": lay_vac * 1e8 * phi / (n * mean_mass / formula_mass),
        "peak_over_layer": peak_pf / lay_dpa_pf,
        "phi": phi, "current_uA": plan["current_uA"], "charge": plan["charge"], "area_cm2": plan["area_cm2"],
        "flux": flux, "flux_no_charge": ex.particle_flux(plan["current_uA"], 1, plan["area_cm2"]),
        "flux_no_micro": flux * 1e6, "phi_need": phi_need, "time_s": t_s, "time_min": t_s / 60,
        "time_peak_min": ex.time_for_fluence(ex.fluence_for_dpa(plan["target_dpa"], peak_pf), flux) / 60,
        "time_no_charge_min": ex.time_for_fluence(phi_need, ex.particle_flux(plan["current_uA"], 1, plan["area_cm2"])) / 60,
        "layer_dpa_at_peak_fit": lay_dpa_pf / peak_pf * plan["target_dpa"],
        "h_max_um": ind["h_max_um"], "safe_um": ind["safe_um"], "plastic_k": float(rules["indent_plastic_factor"].value),
        "strict_um": ind["strict_um"], "strict_k": float(rules["indent_strict_factor"].value),
        "h_times_k_um": t * float(rules["indent_plastic_factor"].value),
        "pillar_height_um": pil["height_um"], "pillar_diameter_um": pil["diameter_um"],
        "pillar_ratio": pil["dpa_ratio"], "pillar_uniform_um": pil["uniform_height_um"],
        "pillar_aspect": float(rules["pillar_aspect"].value),
        "deep_indent_um": 0.50, "deep_plastic_um": 0.50 * float(rules["indent_plastic_factor"].value),
        "hemi_dpa": an.hemisphere_mean(p, y, ind["plastic_um"]) * phi,
        "simple_dpa": an.region_mean(p, y, 0.0, ind["h_max_um"]) * phi,
        "slots": n_slots, "shield_slots": n_shield, "open_slots": n_open, "duty": duty,
        "w_open": n_open / (n_slots - n_shield), "w_open_wrong": n_open / n_slots,
        "he_flux": he_flux, "he_t0_min": he_t0 / 60, "he_t_min": he_t0 / duty / 60, "he_t_wrong_min": he_t0 * duty / 60,
        "trace_max_at_pct": 1.0, "usage_tol_at_pct": 0.5, "ions_factor_half": 4.0,
        "drp3_um": 3 * s["straggle_um"], "peak_band_w_um": auto.peak[1] - auto.peak[0],
        "peak_band_bins_5um": math.floor((auto.peak[1] - auto.peak[0]) / (5.0 / 100) + 1e-9),
        "layer_vac_cm": lay_vac * 1e8, "layer_vac_cm3": lay_vac * 1e8 * phi,
        "pillar_uniform_d_um": pil["uniform_height_um"] / float(rules["pillar_aspect"].value),
    }
    for pv in exa.get("previews", []):
        tag = f"{pv['thickness_um']:g}".replace(".", "")
        v[f"preview_{tag}_transmitted"] = pv["transmitted"]
        v[f"preview_{tag}_ok"] = pv["ok"]
    return {k: (float(x) if isinstance(x, (int, float, np.floating)) and not isinstance(x, bool) else x) for k, x in v.items()}


def fmt(value: float, spec: str) -> str:
    """答えの値を文に差し込む書式。"sci3" は「9.64 × 10^22」、"min" は「4 時間 27 分」、ほかは Python の書式。"""
    if spec.startswith("sci"):
        d = int(spec[3:] or 3)
        if value == 0 or not math.isfinite(value):
            return str(value)
        e = math.floor(math.log10(abs(value)))
        mant = value / 10 ** e
        if round(mant, d - 1) >= 10:
            mant, e = mant / 10, e + 1
        return f"{mant:.{d - 1}f} × 10^{e}"
    if spec == "dur":
        return ex.format_duration(value * 60)
    if spec == "comma":
        return f"{value:,.0f}"
    return format(value, spec)
