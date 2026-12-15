"""`backend.analysis`（結果 1 件の分析）と `backend.compare`（結果 2 件以上の重ね描き）。

計算は Qt 非依存の `build_view` に集め、QObject は選択・保存（`ws.analyses`）・元に戻す・書き出しだけを受け持つ。
画面へ渡す値はすべて素の Python（dict・list・float・str）。指数は仮数と指数の組（上付き文字は使わない）。"""
from __future__ import annotations

import copy
import csv
import json
import math
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path

import numpy as np
from PySide6.QtCore import Property, QObject, Signal, Slot

from srim_studio.core import outputs
from srim_studio.core.analysis import (KIND_JA, Profile, Region, auto_regions, default_regions, dpa, dpa_per_fluence,
                                       implanted, indentation, load_rules, make_profile, new_custom_region, nice_ticks,
                                       pie_methods_text, pillar, region_stats, serialize_overrides, short_cite,
                                       validate_rule, with_overrides)
from srim_studio.core.degrader import result_duty
from srim_studio.core.experiment import Plan, plan_errors, plan_outputs, parse_quantity
from srim_studio.core.cautions import dpa_caution_en, dpa_caution_ja
from srim_studio.core.flow import HIGHLIGHT, calc_flow, sci_parts

from .commands import Command

CALC_LABELS = {1: "K-P quick", 2: "Full cascade", 3: "表面スパッタリング", 4: "TRIM.DAT の入射（K-P）", 5: "TRIM.DAT の入射（Full）",
               6: "反跳原子から（K-P）", 7: "反跳原子から（Full）"}
NO_PHI = "照射量を入れてください"
PLAN_KEYS = ("current_uA", "charge", "area_cm2", "time_s", "target_dpa")
PLAN_MODES = ("phi", "time", "dpa")
COMPARE_MODES = ("damage", "implant")
_EMPTY_PARTS = {"m": "", "e": ""}


# ---- 小さな道具 ----------------------------------------------------------
def parts(v, digits: int = 2) -> dict:
    m, e = sci_parts(None if v is None else float(v), digits)
    return {"m": m, "e": e}


def plain_sci(p: dict) -> str:
    return p["m"] if not p["e"] else f"{p['m']}e{p['e']}"


def at_text(v) -> str:
    """at.%：0.001 未満は「< 0.001」、それ以外は小数 3 桁。"""
    if v is None or not math.isfinite(v):
        return "—"
    return "< 0.001" if v < 0.001 else f"{v:.3f}"


def phi_text_of(phi: float) -> str:
    s = f"{phi:.3g}"
    if "e" in s:
        m, e = s.split("e")
        s = f"{m}e{int(e)}"
    return s


def num_text(v) -> str:
    return "" if v is None else f"{v:g}"


def json_safe(o):
    if isinstance(o, dict):
        return {str(k): json_safe(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [json_safe(v) for v in o]
    if isinstance(o, np.ndarray):
        return json_safe(o.tolist())
    if isinstance(o, (np.floating, float)):
        return float(o) if math.isfinite(o) else None
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return o


def _num(v) -> str:
    return "" if v is None or not math.isfinite(v) else f"{v:.6g}"


def unique_dir(parent: Path, stem: str) -> Path:
    parent.mkdir(parents=True, exist_ok=True)
    n = 1
    while True:
        d = parent / (stem if n == 1 else f"{stem}_{n}")
        try:
            d.mkdir()
            return d
        except FileExistsError:
            n += 1


def _stamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M")


class ProfileCache:
    """結果ごとの Profile（ディスクから読むのは 1 回）。結果の作り直し（refreshResults）で古くなったら読み直す。"""

    def __init__(self):
        self._d: dict[str, tuple[object, Profile]] = {}

    def get(self, r) -> Profile:
        hit = self._d.get(r.id)
        if hit is not None and hit[0] is r:
            return hit[1]
        merged = Path(r.path) / "merged"
        prof = outputs.profile(merged if merged.is_dir() else Path(r.path))
        p = make_profile(prof["depth_um"], prof["vac_per_A_ion"], prof["ion_dist"], r.inp.layers)
        self._d[r.id] = (r, p)
        return p


# ---- 保存する状態 --------------------------------------------------------
def empty_state() -> dict:
    return {"phi": None, "phi_text": "", "regions": [], "representative": None, "rules": {},
            "plan": {"current_uA": None, "charge": None, "area_cm2": 1.0, "mode": "dpa", "time_s": None,
                     "target_dpa": None, "region": None}}      # 既定は「目標 dpa から」。region は目標 dpa の深さの範囲（None は代表）
    # charge が None なら既定：結果を作ったビームに価数があればそれ、無ければ 1（build_view の beam_charge）


def _opt_float(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def parse_state(raw) -> dict:
    """保存された値を、壊れていても落ちない形に直す。読めない部分は既定に戻す。"""
    st = empty_state()
    if not isinstance(raw, dict):
        return st
    phi = _opt_float(raw.get("phi"))
    if phi is not None and phi > 0:
        st["phi"], st["phi_text"] = phi, str(raw.get("phi_text") or phi_text_of(phi))
    regs = []
    for d in raw.get("regions") or []:
        try:
            lo, hi = float(d["from_um"]), float(d["to_um"])
            if math.isfinite(lo) and math.isfinite(hi):
                regs.append({"id": str(d["id"]), "kind": str(d["kind"]), "name": str(d.get("name") or d["id"]),
                             "from_um": lo, "to_um": hi, "manual": True})
        except (KeyError, TypeError, ValueError):
            continue
    st["regions"] = regs
    if isinstance(raw.get("representative"), str):
        st["representative"] = raw["representative"]
    base = load_rules()
    rules = raw.get("rules")
    if isinstance(rules, dict):
        for k, o in rules.items():
            if k in base and isinstance(o, dict) and "value" in o and validate_rule(k, o["value"]) is None:
                st["rules"][k] = {"value": o["value"], "source": str(o.get("source") or ""),
                                  "provisional": bool(o.get("provisional", not o.get("source")))}
    pl = raw.get("plan")
    if isinstance(pl, dict):
        p = st["plan"]
        p["current_uA"], p["time_s"], p["target_dpa"] = (_opt_float(pl.get(k)) for k in ("current_uA", "time_s",
                                                                                          "target_dpa"))
        ch = _opt_float(pl.get("charge"))
        p["charge"] = int(ch) if ch is not None and ch == int(ch) and ch >= 1 else None     # 読めなければ既定に
        ar = _opt_float(pl.get("area_cm2"))
        p["area_cm2"] = ar if ar is not None else 1.0
        p["mode"] = pl.get("mode") if pl.get("mode") in PLAN_MODES else "dpa"
        p["region"] = pl.get("region") if isinstance(pl.get("region"), str) else None
    return st


# ---- 計算（Qt 非依存）----------------------------------------------------
def _layer_at(p: Profile, layers, mid_um: float):
    """代表範囲の中央が入っている層（calc_flow の n・密度・平均質量はその層のもの）。"""
    edges = np.cumsum([la.width_A for la in layers]) / 1e4
    bi = int(min(np.searchsorted(p.hi_um, mid_um, side="left"), len(p.hi_um) - 1))
    centre = float(p.lo_um[bi] + p.hi_um[bi]) / 2          # make_profile と同じ規則：ビンの中心で層を決める
    li = int(min(np.searchsorted(edges, centre, side="right"), len(layers) - 1))
    return layers[li], float(p.n[bi])


def _edge_ratio(p: Profile, rules, to_um: float):
    """プラトーの端の dpa ÷ 表面の dpa。auto_regions と同じく、端を含む最後のビン（上端が端以上の最初のビン）で読む。"""
    y = dpa_per_fluence(p)
    r = float(np.mean(y[: max(int(rules["plateau_surface_bins"].value), 1)]))
    if not r > 0:
        return None
    j = min(int(np.searchsorted(p.hi_um, to_um - 1e-9, side="left")), len(y) - 1)
    return float(y[j] / r)


def build_view(r, p: Profile, st: dict, preview: dict | None = None, beam_charge: int | None = None,
               power_warn: float | None = None) -> dict:
    """結果 r・プロファイル p・保存状態 st から画面に出す値を全部作る。preview は {範囲 id: (from, to)}（ドラッグ中）。
    beam_charge は結果を作ったビームの価数（照射の計画の q を入れていないときの既定。None なら 1）。
    power_warn は設定の「ビームの出力密度の目安」[W/cm²]。None（既定）なら出力密度を目安と比べない（値は出す）。"""
    base = load_rules()
    rules = with_overrides(base, st["rules"])
    pk = "beam_power_warn_W_cm2"
    if power_warn is not None and pk in rules and rules[pk].value is None:
        rules[pk] = replace(rules[pk], value=float(power_warn), source="設定（ビームの出力密度の目安）", provisional=False)
    layers = r.inp.layers
    thickness = float(sum(la.width_A for la in layers) / 1e4)
    mean_range = float(r.summary.get("mean_range_um", float("nan")))
    phi = st["phi"]
    auto = auto_regions(p, rules, mean_range)
    defaults = default_regions(p, rules, mean_range)
    auto_ids = {d.id: d for d in defaults}

    stored = {d["id"]: d for d in st["regions"]}
    regions: list[Region] = []
    for d in defaults:
        o = stored.get(d.id)
        regions.append(replace(d, from_um=o["from_um"], to_um=o["to_um"], manual=True) if o else d)
    for d in st["regions"]:
        if d["id"] not in auto_ids:
            regions.append(Region(d["id"], d["kind"], d["name"], d["from_um"], d["to_um"], True))
    for rid_, (lo, hi) in (preview or {}).items():
        regions = [replace(x, from_um=lo, to_um=hi, manual=True) if x.id == rid_ else x for x in regions]
    ids = [x.id for x in regions]
    rep_id = st["representative"] if st["representative"] in ids else next(
        (i for i in ("plateau", "damage_layer") if i in ids), ids[0] if ids else None)
    rep = next((x for x in regions if x.id == rep_id), None)

    stats = {x.id: region_stats(p, phi, x, rules) if phi else None for x in regions}
    unit_stats = {x.id: region_stats(p, 1.0, x, rules) for x in regions}

    reg_out = []
    for x in regions:
        s = stats[x.id]
        d0 = auto_ids.get(x.id)
        reg_out.append({
            "id": x.id, "kind": x.kind, "name": x.name, "fromUm": float(x.from_um), "toUm": float(x.to_um),
            "dpa": parts(s["dpa"] if s else None), "atPct": at_text(s["at_pct"] if s else None),
            "manual": bool(x.manual), "auto": d0 is not None, "representative": x.id == rep_id,
            "removable": x.kind == "custom",
            "autoFromUm": float(d0.from_um) if d0 else None, "autoToUm": float(d0.to_um) if d0 else None,
            "edgeRatio": _edge_ratio(p, rules, x.to_um) if x.kind == "plateau" else None})

    # 見出し
    y_unit = dpa_per_fluence(p)
    c_unit = p.ion
    k_vac = int(np.argmax(y_unit)) if y_unit.size and y_unit.max() > 0 else None
    k_ion = int(np.argmax(c_unit)) if c_unit.size and c_unit.max() > 0 else None
    centre = (p.lo_um + p.hi_um) / 2
    d_arr = dpa(p, phi) if phi else None
    c_arr, at_arr = implanted(p, phi) if phi else (None, None)
    note = f"{auto.plateau_reason}（代表は損傷層の全体）" if auto.damage_end_um is not None and auto.plateau is None else ""
    header = {
        "prompt": "" if phi else NO_PHI,
        "repName": rep.name if rep else "",
        "repDpa": parts(stats[rep.id]["dpa"] if rep and stats[rep.id] else None),
        "plateauNote": note,
        "peakDpa": parts(float(d_arr.max()) if d_arr is not None and k_vac is not None else None),
        "peakDepthUm": float(centre[k_vac]) if k_vac is not None else None,
        "damageEndUm": auto.damage_end_um, "truncated": bool(auto.truncated),
        "implPeakAtPct": at_text(float(at_arr.max())) if at_arr is not None and k_ion is not None else "—",
        "implPeakDepthUm": float(centre[k_ion]) if k_ion is not None else None,
        "calcLabel": CALC_LABELS.get(r.inp.calc, f"計算モード {r.inp.calc}"),
        "dpaCaution": dpa_caution_ja(r.inp.calc)}

    def series(y, label, unit_label):
        top, ticks = nice_ticks(float(y.max()) if len(y) else 0.0)
        pk = float(centre[int(np.argmax(y))]) if len(y) else 0.0
        return {"x": centre.tolist(), "y": np.asarray(y, dtype=float).tolist(), "accent": True, "label": label,
                "peakX": pk, "peakLabel": unit_label, "yMax": top, "yTicks": ticks}
    dpa_series = at_series = {}
    if phi and d_arr is not None:
        pk_d = parts(float(d_arr.max()))
        dpa_series = series(d_arr, "dpa", f"{plain_sci(pk_d)} dpa")
        pk_a = at_text(float(at_arr.max()))
        at_series = series(at_arr, "母材の原子に対する at.%", f"{pk_a} at.%")

    # きまり
    rules_out = [{"key": k, "label": v.label_ja, "value": v.value, "unit": v.unit, "source": v.source,
                  "provisional": v.provisional} for k, v in rules.items()]

    # 押し込み・ピラー
    indent, pil = {}, {}
    t = auto.damage_end_um
    if t is not None:
        k_f = float(rules["indent_plastic_factor"].value)
        ks_f = float(rules["indent_strict_factor"].value)
        ind_r = next((x for x in regions if x.kind == "indent"), None)
        ind = indentation(t, rules)
        if ind_r is not None and ind_r.manual:   # 帯の端（塑性域）を手で動かしたら、2 本の上限もその端から
            ind = {**ind, "plastic_um": float(ind_r.to_um), "h_max_um": float(ind_r.to_um) / k_f,
                   "strict_um": float(ind_r.to_um) / ks_f}
        frac = float(rules["damage_edge_fraction"].value)
        t_label = ("損傷層の端 t：ピークの深さ" if rules["damage_edge_mode"].value == "peak"
                   else f"損傷層の端 t：ピークの {frac * 100:g} % まで下がる深さ")
        s_ind = stats.get(ind_r.id) if ind_r else None
        # 図の 2 本の線（本人の決定 2026-12-15・案 C）：既定の t/k を主に、Geng 2024 の R ＝ 3a の換算 t/8.4 を厳しい側に並べる
        geng = base["indent_strict_factor"].source

        def cite(id_, r_):   # 既定の Geng の出典なら、引いたのは R ＝ 3a だと添える（8.4 への換算はこちら）
            c = short_cite(r_.source)
            return f"R ＝ 3a（{c}）" if id_ == "strict" and r_.source == geng else c
        limits = [{"id": id_, "um": um, "nm": um * 1000, "expr": f"t/{kk:g}", "cite": cite(id_, r_),
                   "source": r_.source, "rule": r_.label_ja, "provisional": r_.provisional}
                  for id_, um, kk, r_ in (("primary", ind["h_max_um"], k_f, rules["indent_plastic_factor"]),
                                          ("strict", ind["strict_um"], ks_f, rules["indent_strict_factor"]))]
        indent = {"tLabel": t_label, "k": k_f, "hMaxNm": ind["h_max_um"] * 1000, "safeNm": ind["safe_um"] * 1000,
                  "strictK": ks_f, "strictNm": ind["strict_um"] * 1000, "limits": limits,
                  "minNm": ind["min_um"] * 1000, "plasticUm": ind["plastic_um"],
                  "plasticDpa": parts(s_ind["dpa"] if s_ind else None),
                  "plasticDpaSimple": parts(s_ind.get("dpa_simple") if s_ind else None)}
        pil_r = next((x for x in regions if x.kind == "pillar"), None)
        hf = float(rules["pillar_height_fraction"].value)
        pc = pillar(p, (float(pil_r.to_um) if pil_r is not None and pil_r.manual else t * hf) / hf, rules)
        if pil_r is not None and pil_r.manual:
            pc["height_um"] = float(pil_r.to_um)
            pc["diameter_um"] = pc["height_um"] / float(rules["pillar_aspect"].value)
        ratio = pc["dpa_ratio"]
        pil = {"heightUm": float(pc["height_um"]), "diameterUm": float(pc["diameter_um"]),
               "dpaRatio": float(ratio) if math.isfinite(ratio) else None,
               "dpaRatioText": "無限大" if math.isinf(ratio) else f"{ratio:.1f}",
               "uniformHeightUm": float(pc["uniform_height_um"]), "warnings": list(pc["warnings"])}

    # 照射の計画と計算の流れ
    pl = st["plan"]
    # q：入れていれば その値。入れていなければ、ビームの価数（あれば）か 1。どこから来たかを欄の下に出す
    q_from_beam = pl["charge"] is None and beam_charge is not None
    charge = pl["charge"] if pl["charge"] is not None else (beam_charge if beam_charge is not None else 1)
    pl = dict(pl, charge=charge)
    plan = Plan(pl["current_uA"], charge, pl["area_cm2"], pl["mode"], pl["time_s"], pl["target_dpa"])
    errs = plan_errors(plan)
    # 目標 dpa から決めるときは、選んだ深さの範囲（既定は代表）の平均 dpa を目標にする
    plan_reg = next((x for x in regions if x.id == pl.get("region")), None) if pl["mode"] == "dpa" else None
    plan_reg = plan_reg or rep
    per = unit_stats[plan_reg.id]["dpa"] if plan_reg else float("nan")
    per = float(per) if math.isfinite(per) else 0.0
    duty = result_duty(getattr(r, "path", None))     # ディグレーダーの結果なら、ビームが試料に当たる時間の割合（R34）
    out = plan_outputs(plan, phi, r.inp.beam.energy_keV, per, rules, duty=duty)
    plan_out = {"phi": parts(out["phi"] if out["phi"] is not None else phi),
                "flux": parts(out["flux"], 3), "timeS": out["time_s"],
                "timeText": out["time_text"] or "—", "dpaRate": parts(out["dpa_rate"]),
                "powerWcm2": parts(out["power_W_cm2"], 2), "powerOk": out["power_ok"],
                "regionId": plan_reg.id if plan_reg else "", "regionName": plan_reg.name if plan_reg else "",
                "regionFromUm": float(plan_reg.from_um) if plan_reg else None,
                "regionToUm": float(plan_reg.to_um) if plan_reg else None}
    if duty != 1.0:
        plan_out.update(duty=duty, fluxMean=parts(out["flux_mean"], 3))
    flow = {}
    if plan_reg is not None:
        rep_f = plan_reg
        lay, n_at = _layer_at(p, layers, (rep_f.from_um + rep_f.to_um) / 2)
        mass = sum(a.stoich * a.mass for a in lay.atoms) / sum(a.stoich for a in lay.atoms)
        # 空孔数は代表範囲の dpa（Φ あたり）から逆算し、「空孔 × Φ ÷ n = dpa」が塑性域（半球平均）でも成り立つようにする
        vac_mean = per * n_at / 1e8
        f = calc_flow(plan=plan, flux=out["flux"], time_s=out["time_s"], phi=phi,
                      vac_mean_per_A=vac_mean, region_label=rep_f.name,
                      density=lay.density, mean_mass=mass, n=n_at,
                      dpa_mean=stats[rep_f.id]["dpa"] if stats[rep_f.id] else None)
        flow = {"nodes": [asdict(n) for n in f["nodes"]], "edges": [asdict(e) for e in f["edges"]],
                "equation": f["equation"], "highlight": f["highlight"]}
    plan_text = {"current_uA": num_text(plan.current_uA), "charge": num_text(plan.charge),
                 "area_cm2": num_text(plan.area_cm2), "time_s": num_text(plan.time_s),
                 "target_dpa": num_text(plan.target_dpa), "mode": plan.mode, "region": pl.get("region") or "",
                 "chargeNote": f"ビームの価数（{charge}+）" if q_from_beam else ""}

    return {"title": r.title, "xMax": thickness, "header": header, "dpaSeries": dpa_series, "atSeries": at_series,
            "regions": reg_out, "rules": rules_out, "indent": indent, "pillar": pil, "plan": plan_text,
            "planErrors": errs, "planOut": plan_out, "flow": flow, "repId": rep_id, "regionIds": ids,
            "phiOut": out["phi"],
            "_raw": {"p": p, "phi": phi, "d": d_arr, "c": c_arr, "at": at_arr, "regions": regions, "stats": stats,
                     "rep": rep, "rules": rules, "plan": pl, "plan_out": out}}


# ---- 書き出し（Qt を触らない。別スレッドでも動く）----------------------------
def _png_style(ax):
    ax.grid(False)
    ax.tick_params(direction="out", colors="black")
    for s in ax.spines.values():
        s.set_color("black")
    ax.xaxis.label.set_color("black")
    ax.yaxis.label.set_color("black")


def _save_fig(fig, path: Path) -> None:
    """tight_layout と保存（数式の解析）は outputs.PLOT_LOCK の中で（Runner のスレッドと重ならないように）。"""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    FigureCanvasAgg(fig)
    with outputs.PLOT_LOCK:
        fig.tight_layout()
        fig.savefig(path)


PNG_FONTS = ["DejaVu Sans", "Yu Gothic", "Meiryo", "MS Gothic"]   # 題に日本語の材料名が入っても豆腐にしない


def _phi_math(phi: float) -> str:
    m, e = f"{phi:.2e}".split("e")
    return rf"$%s\times10^{{%d}}$ ions/cm$^2$" % (m, int(e))


def write_analysis(parent: Path, snap: dict) -> Path:
    from matplotlib.figure import Figure
    d = unique_dir(parent, f"analysis_{_stamp()}")
    p, phi = snap["p"], snap["phi"]
    with open(d / "dpa_profile.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["depth_lo_um", "depth_hi_um", "dpa", "implanted_atoms_cm3", "implanted_at_pct"])
        for i in range(len(p.lo_um)):
            w.writerow([_num(p.lo_um[i]), _num(p.hi_um[i]), _num(snap["d"][i]), _num(snap["c"][i]),
                        _num(snap["at"][i])])
    reg_rows = []
    with open(d / "regions.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "kind", "from_um", "to_um", "mean_dpa", "mean_at_pct", "representative"])
        for x in snap["regions"]:
            w.writerow([x["name"], x["kind"], _num(x["from_um"]), _num(x["to_um"]), _num(x["mean_dpa"]),
                        _num(x["mean_at_pct"]), "yes" if x["representative"] else "no"])
            reg_rows.append(x)
    (d / "analysis.json").write_text(json.dumps(json_safe(snap["json"]), ensure_ascii=False, indent=1),
                                     encoding="utf-8")
    if snap.get("methods"):   # 押し込み深さの上限 2 本の英文と出典（結果の methods.txt は計算のときのもので、ここでは触らない）
        (d / "methods.txt").write_text(snap["methods"] + "\n", encoding="utf-8")
    centre = (p.lo_um + p.hi_um) / 2
    fig = Figure(figsize=(6, 6.5), dpi=150)
    top, bot = fig.subplots(2, 1, sharex=True)
    top.plot(centre, snap["d"], color="black", linestyle="-")
    top.set_ylabel("Damage [dpa]")
    bot.plot(centre, snap["at"], color="black", linestyle="-")
    bot.set_ylabel("Implanted ion [at.%]")
    bot.set_xlabel("Depth [µm]")
    rep = next((x for x in snap["regions"] if x["representative"]), None)
    for ax in (top, bot):
        _png_style(ax)
        if rep is not None:
            for e in (rep["from_um"], rep["to_um"]):
                ax.axvline(e, color="black", linestyle=":", linewidth=0.8)
        ax.set_ylim(bottom=0)
    top.set_title(f"{snap['title']}\ndpa: {snap['calc_label']},  \u03a6 = {_phi_math(phi)}", fontsize=10,
                  color="black", fontfamily=PNG_FONTS)
    _save_fig(fig, d / "analysis.png")
    return d


def write_compare(parent: Path, snap: dict) -> Path:
    from matplotlib.figure import Figure
    d = unique_dir(parent, f"compare_{_stamp()}")
    fig = Figure(figsize=(6.5, 4.5), dpi=150)
    ax = fig.subplots()
    styles = ["-", "--", "-.", ":"]
    for i, s in enumerate(snap["series"]):
        ax.plot(s["x"], s["y"], color="black", linestyle=styles[i % 4], linewidth=1.6 if s["accent"] else 1.0)
        k = int(np.argmax(s["y"]))
        ax.annotate(s["label"], (s["x"][k], s["y"][k]), textcoords="offset points", xytext=(5, 4 + 9 * i),
                    fontsize=8, color="black", fontfamily=PNG_FONTS)
    ax.set_xlabel("Depth [µm]")
    ax.set_ylabel(snap["ylabel"])
    ax.set_xlim(0, snap["xMax"])
    ax.set_ylim(0, snap["yMax"])
    _png_style(ax)
    ax.set_title(snap["png_title"], fontsize=10, color="black", fontfamily=PNG_FONTS)
    _save_fig(fig, d / "compare.png")
    with open(d / "compare.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["quantity", "unit", *[s["label"] for s in snap["series"]]])
        for row in snap["rows"]:
            w.writerow([row["label"], row["unit"], *[_num(v) for v in row["values"]]])
    return d


# ---- 1 件の分析 ----------------------------------------------------------
class ResultAnalysis(QObject):
    changed = Signal()
    flowChanged = Signal()
    hoverOutputChanged = Signal()
    flowRequested = Signal()        # インスペクターの「計算の流れで見る」：中央の計算の流れを開いてそこまで送る

    @Slot()
    def showFlow(self) -> None:
        self.flowRequested.emit()

    def __init__(self, backend):
        super().__init__(backend)
        self._b = backend
        self._rid: str | None = None
        self._state = empty_state()
        self._v: dict = {}
        self._valid = False
        self._error = ""
        self._phi_error = ""
        self._selected = ""
        self._hover = ""
        self._preview: dict = {}
        self._sent = None            # 最後に画面へ知らせた時の中身
        self.blank: list[str] = []   # チュートリアルが空欄にする計算の流れの箱（"n"・"dpa"）。空ならふつう
        self.mask: set[str] = set()  # チュートリアルのクイズの間だけ隠す値（"dpa"・"plan"）

    # ---- 同期 ----
    def sync(self) -> None:
        b = self._b
        ids = b._sel_ids()
        rid = ids[0] if b._kind == "result" and len(ids) == 1 else None
        if rid != self._rid:
            self._preview.clear()
            self._phi_error = ""
        self._rid = rid
        self._v, self._valid, self._error = {}, False, ""
        if rid is not None:
            r = b._results[rid]
            self._state = parse_state(b.ws.analyses.get(rid))
            try:
                p = b._profiles.get(r)
                self._v = build_view(r, p, self._state, self._preview, self._beam_q(r), self._power_warn())
                self._valid = True
            except Exception as e:  # noqa: BLE001  1 件の結果の不具合で選択全体を壊さない
                self._error = f"結果を分析できません（{e.__class__.__name__}）"
        if self._v and self._selected not in self._v["regionIds"]:
            self._selected = (self._v["planOut"].get("regionId") if self._state["plan"]["mode"] == "dpa" else "") or self._v["repId"] or ""
        if self._signature() != self._sent:   # 実行中の再読み込みなど、中身が同じなら画面を揺らさない
            self._emit()

    def _signature(self):
        return (self._rid, self._valid, self._error, self._selected, self._phi_error, self._state["phi_text"],
                {k: v for k, v in self._v.items() if k != "_raw"})

    def _emit(self) -> None:
        self._sent = self._signature()
        self.changed.emit()
        self.flowChanged.emit()

    def _beam_q(self, r) -> int | None:
        return self._b._beam_charge_for_result(self._rid, r)

    def _power_warn(self) -> float | None:
        return getattr(self._b._cfg, "power_warn_W_cm2", None)

    def _rebuild_view(self) -> None:
        r = self._b._results[self._rid]
        self._v = build_view(r, self._b._profiles.get(r), self._state, self._preview, self._beam_q(r), self._power_warn())

    # ---- 読み出し ----
    def _g(self, key, default):
        return self._v.get(key, default) if self._valid else default

    valid = Property(bool, lambda s: s._valid, notify=changed)
    resultId = Property(str, lambda s: s._rid or "", notify=changed)
    title = Property(str, lambda s: s._g("title", ""), notify=changed)
    error = Property(str, lambda s: s._error, notify=changed)
    phiText = Property(str, lambda s: s._state["phi_text"] if s._valid else "", notify=changed)
    phiParts = Property("QVariant", lambda s: parts(s._state["phi"], 2) if s._valid and s._state["phi"]
                        else dict(_EMPTY_PARTS), notify=changed)
    phiError = Property(str, lambda s: s._phi_error, notify=changed)
    header = Property("QVariant", lambda s: s._masked("header"), notify=changed)
    dpaSeries = Property("QVariant", lambda s: s._g("dpaSeries", {}), notify=changed)
    atSeries = Property("QVariant", lambda s: s._g("atSeries", {}), notify=changed)
    xMax = Property(float, lambda s: s._g("xMax", 0.0), notify=changed)
    regions = Property("QVariantList", lambda s: s._masked("regions"), notify=changed)
    selectedRegion = Property(str, lambda s: s._selected if s._valid else "", notify=changed)
    rules = Property("QVariantList", lambda s: s._g("rules", []), notify=changed)
    indent = Property("QVariant", lambda s: s._g("indent", {}), notify=changed)
    pillar = Property("QVariant", lambda s: s._g("pillar", {}), notify=changed)
    plan = Property("QVariant", lambda s: s._g("plan", {}), notify=changed)
    planErrors = Property("QVariant", lambda s: s._g("planErrors", {}), notify=changed)
    planOut = Property("QVariant", lambda s: s._masked("planOut"), notify=changed)

    def _masked(self, key: str):
        """チュートリアルのクイズの間だけ、答えになる値を「?」で隠す（mask の "dpa"・"plan"）。"""
        v = self._g(key, [] if key == "regions" else {})
        q = {"m": "?", "e": ""}
        if key == "header" and "dpa" in self.mask and v:
            v = {**v, "repDpa": dict(q), "peakDpa": dict(q)}
        elif key == "regions" and "dpa" in self.mask:
            v = [{**r, "dpa": dict(q)} for r in v]
        elif key == "planOut" and "plan" in self.mask and v:
            v = {**v, "flux": dict(q), "phi": dict(q), "dpaRate": dict(q), "timeText": "?", "timeS": None}
        return v

    def _get_flow(self) -> dict:
        f = self._g("flow", {})
        if not f:
            return {}
        hl = set(HIGHLIGHT.get(self._hover, []))
        blank = set(self.blank)
        nodes = [{**n, "highlighted": n["id"] in hl} for n in f["nodes"]]
        eq = f["equation"]
        if blank:      # チュートリアルの空欄（P3）：答えの箱と式の同じ所を隠す
            nodes = [{**n, "kind": "blank", "mantissa": "", "exponent": ""} if n["id"] in blank else n for n in nodes]
            hide = {"n": 5, "dpa": 7}
            eq = [{"text": "n" if i == 5 else "?"} if any(hide[b] == i for b in blank if b in hide) else p
                  for i, p in enumerate(eq)]
        edges = [{**e, "highlighted": e["id"] in hl} for e in f["edges"]]
        if "plan" in self.mask:    # 照射の計画のクイズの間：フラックスの箱と時間の注記も隠す
            nodes = [{**n, "kind": "blank", "mantissa": "", "exponent": ""} if n["id"] == "flux" else n for n in nodes]
            edges = [{**e, "note": ""} if e["id"] == "flux-phi" else e for e in edges]
        return {**f, "nodes": nodes, "equation": eq, "edges": edges}

    flow = Property("QVariant", _get_flow, notify=flowChanged)

    def _get_hover(self) -> str:
        return self._hover

    def _set_hover(self, v: str) -> None:
        v = v if v in HIGHLIGHT else ""
        if v != self._hover:
            self._hover = v
            self.hoverOutputChanged.emit()
            self.flowChanged.emit()

    hoverOutput = Property(str, _get_hover, _set_hover, notify=hoverOutputChanged)

    # ---- 編集の共通処理（1 回 = 1 つの元に戻す）----
    def _derive_phi(self, st: dict) -> None:
        """時間・目標 dpa から Φ を決めるモードでは、出せるときだけ Φ を書く（置き場は結果の Φ 1 か所）。"""
        if st["plan"]["mode"] == "phi":
            return
        r = self._b._results[self._rid]
        out = build_view(r, self._b._profiles.get(r), st, beam_charge=self._beam_q(r), power_warn=self._power_warn())["phiOut"]
        if out is not None and math.isfinite(out) and out > 0:
            st["phi"], st["phi_text"] = float(out), phi_text_of(out)

    def _edit(self, text: str, mutate) -> str:
        if not self._valid:
            return "結果を 1 件だけ選んでください"
        st = copy.deepcopy(self._state)
        reason = mutate(st)
        if reason:
            return reason
        self._derive_phi(st)
        rid, b = self._rid, self._b
        self._preview.clear()
        b._commit(text, [("analysis", rid)], lambda: b.ws.analyses.__setitem__(rid, st))
        self.sync()
        return ""

    # ---- Φ ----
    @Slot(str, result=str)
    def setPhi(self, text: str) -> str:
        try:
            v = parse_quantity(text)
        except ValueError as e:
            self._phi_error = str(e)
            self._emit()
            return self._phi_error
        if not v > 0:
            self._phi_error = "照射量は 0 より大きい値にしてください"
            self._emit()
            return self._phi_error
        self._phi_error = ""

        def mutate(st):
            st["phi"], st["phi_text"] = v, (text or "").strip()
            st["plan"]["mode"] = "phi"          # 直接入れたら、Φ から決めるモードに戻す
        reason = self._edit("照射量 Φ を変更", mutate)
        if reason:
            self._phi_error = reason
        return reason

    # ---- 深さの範囲 ----
    def _region(self, id_: str) -> dict | None:
        return next((x for x in self._g("regions", []) if x["id"] == id_), None)

    @Slot(str)
    def selectRegion(self, id: str) -> None:
        if self._valid and id in self._v["regionIds"] and id != self._selected:
            self._selected = id
            self._emit()

    @Slot(str, float, float, bool)
    def setRegionBounds(self, id: str, from_um: float, to_um: float, commit: bool) -> None:
        reg = self._region(id)
        if reg is None or not (math.isfinite(from_um) and math.isfinite(to_um)):
            return
        top = self._v["xMax"]
        lo, hi = sorted((min(max(from_um, 0.0), top), min(max(to_um, 0.0), top)))
        if hi - lo < 1e-9:
            return
        if not commit:
            self._preview[id] = (lo, hi)
            self._rebuild_view()
            self._emit()
            return

        def mutate(st):
            e = {"id": id, "kind": reg["kind"], "name": reg["name"], "from_um": lo, "to_um": hi, "manual": True}
            st["regions"] = [x for x in st["regions"] if x["id"] != id] + [e]
        self._preview.pop(id, None)
        if self._edit(f"範囲「{reg['name']}」を変更", mutate):
            self.sync()
        else:
            self._selected = id
            self._emit()

    @Slot()
    def cancelPreview(self) -> None:
        """コミットしなかったドラッグの見た目を、保存してある範囲に戻す。"""
        if self._valid and self._preview:
            self._preview.clear()
            self._rebuild_view()
            self._emit()

    @Slot(result=str)
    def addRegion(self) -> str:
        if not self._valid:
            return ""
        raw = self._v["_raw"]
        new = new_custom_region(raw["p"], raw["rules"], raw["regions"])
        entry = {"id": new.id, "kind": "custom", "name": new.name, "from_um": new.from_um, "to_um": new.to_um,
                 "manual": True}

        def mutate(st):
            st["regions"].append(entry)
        if self._edit("範囲を追加", mutate):
            return ""
        self._selected = new.id
        self._emit()
        return new.id

    @Slot(str, result=str)
    def removeRegion(self, id: str) -> str:
        reg = self._region(id)
        if reg is None:
            return "その範囲はありません"
        if not reg["removable"]:
            return "自動で決まる範囲は消せません（「自動に戻す」を使ってください）"

        def mutate(st):
            st["regions"] = [x for x in st["regions"] if x["id"] != id]
            if st["representative"] == id:
                st["representative"] = None
        return self._edit(f"範囲「{reg['name']}」を削除", mutate)

    @Slot(str, result=str)
    def resetRegion(self, id: str) -> str:
        reg = self._region(id)
        if reg is None:
            return "その範囲はありません"
        if not reg["auto"]:
            return "自動で決まる範囲だけ、自動に戻せます"
        if not reg["manual"]:
            return ""

        def mutate(st):
            st["regions"] = [x for x in st["regions"] if x["id"] != id]
        return self._edit(f"範囲「{reg['name']}」を自動に戻す", mutate)

    @Slot(str, result=str)
    def setRepresentative(self, id: str) -> str:
        reg = self._region(id)
        if reg is None:
            return "その範囲はありません"

        def mutate(st):
            st["representative"] = id
        return self._edit(f"代表の範囲を「{reg['name']}」に変更", mutate)

    # ---- きまり ----
    @Slot(str, str, str, result=str)
    def setRule(self, key: str, value_text: str, source_text: str) -> str:
        base = load_rules()
        if key not in base:
            return "このきまりはありません"
        if isinstance(base[key].value, str):
            value = (value_text or "").strip()
        else:
            try:
                value = parse_quantity(value_text)
            except ValueError as e:
                return str(e)
        bad = validate_rule(key, value)
        if bad:
            return bad
        source = (source_text or "").strip()
        prev = (self._state.get("rules") or {}).get(key) if self._valid else None
        dropped = (prev or {}).get("source") or ""          # 値を変えると、前に入れた出典は外れる

        def mutate(st):
            cur = with_overrides(base, st["rules"])
            if not source and value == base[key].value:      # 既定と同じ値で出典も無ければ、既定に戻す
                cur[key] = base[key]
            else:
                cur[key] = replace(base[key], value=value, source=source, provisional=not source)
            st["rules"] = serialize_overrides(cur, base)
        label = base[key].label_ja.split('（')[0]
        reason = self._edit(f"きまり「{label}」を変更", mutate)
        if not reason and dropped and not source and value != prev.get("value"):
            self._b._notify_ok(f"きまり「{label}」の値を変えたので、出典「{dropped}」を外しました。"
                               "同じ出典でよければ付け直してください", "info")
        return reason

    # ---- 照射の計画 ----
    @Slot(str, str, result=str)
    def setPlan(self, key: str, value_text: str) -> str:
        if key not in PLAN_KEYS:
            return "この項目はありません"
        txt = (value_text or "").strip()
        v = None
        if txt:
            try:
                v = parse_quantity(txt)
            except ValueError as e:
                return str(e)
        elif key == "area_cm2":
            return "値を入れてください"
        if key == "charge" and v is not None:      # 空にしたら既定（ビームの価数か 1）に戻す
            if v != int(v):
                return "価数は整数にしてください"
            if v < 1:
                return "価数は 1 以上の整数にしてください"
            v = int(v)

        def mutate(st):
            st["plan"][key] = v
        reason = self._edit("照射の計画を変更", mutate)
        return reason or self._g("planErrors", {}).get(key, "")

    @Slot(str, result=str)
    def setPlanRegion(self, id: str) -> str:
        """目標 dpa の深さの範囲を選ぶ（"" は代表の範囲）。図にもその範囲の帯を出す。"""
        if id and (not self._valid or id not in self._v["regionIds"]):
            return "その範囲はありません"

        def mutate(st):
            st["plan"]["region"] = id or None
        reason = self._edit("目標 dpa の範囲を変更", mutate)
        if not reason:
            self.selectRegion(id or self._v.get("repId") or "")
        return reason

    @Slot(str, result=str)
    def setPlanMode(self, mode: str) -> str:
        if mode not in PLAN_MODES:
            return "モードは「phi」「time」「dpa」のどれかです"

        def mutate(st):
            st["plan"]["mode"] = mode
        return self._edit("照射の計画の決め方を変更", mutate)

    # ---- 書き出し ----
    def _export_job(self):
        """(書き出す関数, 理由)。関数は素のデータだけを持つので、別スレッドで走らせてよい。"""
        if not self._valid:
            return None, "結果を 1 件だけ選んでください"
        raw = self._v["_raw"]
        if not raw["phi"]:
            return None, NO_PHI
        r = self._b._results[self._rid]
        rules, rep = raw["rules"], raw["rep"]
        regs = []
        for x in raw["regions"]:
            s = raw["stats"][x.id]
            regs.append({"id": x.id, "name": x.name, "kind": x.kind, "from_um": float(x.from_um),
                         "to_um": float(x.to_um), "manual": x.manual, "mean_dpa": s["dpa"], "mean_at_pct": s["at_pct"],
                         "representative": rep is not None and x.id == rep.id})
        v = self._v
        js = {"result": r.title, "calc_method": v["header"]["calcLabel"],
              **({"dpa_caution": dpa_caution_en(r.inp.calc)} if dpa_caution_en(r.inp.calc) else {}), "phi": raw["phi"],
              "phi_text": self._state["phi_text"], "at_pct_basis": "母材の原子に対する at.%",
              "representative": rep.name if rep else None,
              "representative_dpa": raw["stats"][rep.id]["dpa"] if rep else None,
              "peak_dpa": float(raw["d"].max()), "peak_depth_um": v["header"]["peakDepthUm"],
              "damage_end_um": v["header"]["damageEndUm"], "truncated": v["header"]["truncated"],
              "plateau_note": v["header"]["plateauNote"],
              "regions": regs,
              "rules": [{"key": k, "label": q.label_ja, "value": q.value, "unit": q.unit, "source": q.source,
                         "provisional": q.provisional} for k, q in rules.items()],
              "indentation": v["indent"], "pillar": v["pillar"],
              "plan": dict(raw["plan"]),
              "plan_outputs": {"phi": raw["plan_out"]["phi"], "flux": raw["plan_out"]["flux"],
                               "time_s": raw["plan_out"]["time_s"], "dpa_rate": raw["plan_out"]["dpa_rate"],
                               "power_W_cm2": raw["plan_out"]["power_W_cm2"], "power_ok": raw["plan_out"]["power_ok"]}}
        t = v["header"]["damageEndUm"]
        ind_r = next((x for x in raw["regions"] if x.kind == "indent"), None)
        limit = float(ind_r.to_um) if ind_r is not None and ind_r.manual else None
        methods = pie_methods_text(t, rules, limit) if t is not None else ""
        if dpa_caution_en(r.inp.calc):
            methods = "\n\n".join(x for x in (methods, dpa_caution_en(r.inp.calc)) if x)
        snap = {"p": raw["p"], "phi": raw["phi"], "d": raw["d"], "c": raw["c"], "at": raw["at"], "regions": regs,
                "json": js, "title": r.title, "calc_label": v["header"]["calcLabel"], "methods": methods}
        parent = Path(r.path)
        return (lambda: write_analysis(parent, snap)), ""

    @Slot(result=str)
    def exportAnalysis(self) -> str:
        job, reason = self._export_job()
        if job is None:
            return reason
        try:
            return str(job())
        except Exception as e:  # noqa: BLE001  QML へは日本語の理由で返す
            return f"書き出せませんでした（{getattr(e, 'strerror', None) or e.__class__.__name__}）"


# ---- 2 件以上の比較 ------------------------------------------------------
class CompareModel(QObject):
    changed = Signal()
    modeChanged = Signal()

    def __init__(self, backend):
        super().__init__(backend)
        self._b = backend
        self._mode = "damage"
        self._valid = False
        self._v: dict = {"series": [], "xMax": 0.0, "yMax": 0.0, "yTicks": [], "table": {}}
        self._snap: dict = {}
        self._error = ""

    def sync(self) -> None:
        b = self._b
        ids = b._sel_ids()
        self._valid = False
        self._error = ""
        self._v = {"series": [], "xMax": 0.0, "yMax": 0.0, "yTicks": [], "table": {}}
        self._snap = {}
        if b._kind == "result" and len(ids) >= 2:
            try:
                self._build(ids)
                self._valid = True
            except Exception as e:  # noqa: BLE001  1 件の不具合で選択全体を壊さない
                self._valid = False
                self._error = f"結果を比べられません（{e.__class__.__name__}）"
        self.changed.emit()

    def _build(self, ids: list[str]) -> None:
        b = self._b
        rs = [b._results[i] for i in ids]
        ps = [b._profiles.get(r) for r in rs]
        titles = [r.title for r in rs]
        labels = []
        for r in rs:
            lab = r.title
            if titles.count(r.title) > 1:
                try:
                    d = datetime.fromisoformat(r.created_at)
                    lab = f"{r.title} ({d.month}/{d.day})"
                except ValueError:
                    pass
            labels.append(lab)
        if len(set(labels)) < len(labels):                       # まだ同じなら、フォルダ名で区別する
            labels = [f"{lab} ({Path(r.path).name})" for lab, r in zip(labels, rs)]
        main = ids[-1]
        series, ymax = [], 0.0
        for r, p, lab in zip(rs, ps, labels):
            y = p.vac if self._mode == "damage" else p.ion
            x = (p.lo_um + p.hi_um) / 2
            k = int(np.argmax(y)) if len(y) else 0
            ymax = max(ymax, float(y.max()) if len(y) else 0.0)
            series.append({"id": r.id, "label": lab, "accent": r.id == main, "x": x.tolist(),
                           "y": np.asarray(y, dtype=float).tolist(), "peakX": float(x[k]),
                           "peakLabel": f"{x[k]:.2f} µm"})
        top, ticks = nice_ticks(ymax)
        xmax = float(max(sum(la.width_A for la in r.inp.layers) / 1e4 for r in rs))
        specs = [("total_vac", "総空孔数 / イオン", "vac/ion", lambda r, p: r.summary.get("total_vac_per_ion"), 4),
                 ("peak_depth", "損傷ピークの深さ", "µm", lambda r, p: r.summary.get("peak_damage_um"), 3),
                 ("mean_range", "平均飛程", "µm", lambda r, p: r.summary.get("mean_range_um"), 3),
                 ("straggle", "飛程のばらつき（σ）", "µm", lambda r, p: r.summary.get("straggle_um"), 3),
                 ("impl_peak", "注入イオンのピーク", "(atoms/cm³)/(atoms/cm²)",
                  lambda r, p: float(p.ion.max()) if len(p.ion) else None, 3)]
        rows, raw_rows = [], []
        for key, label, unit, fn, digits in specs:
            vals = [fn(r, p) for r, p in zip(rs, ps)]
            rows.append({"key": key, "label": label, "unit": unit, "cells": [parts(v, digits) for v in vals]})
            raw_rows.append({"label": label, "unit": unit, "values": vals})
        table = {"columns": [{"id": s["id"], "label": s["label"], "accent": s["accent"]} for s in series],
                 "rows": rows}
        self._v = {"series": series, "xMax": xmax, "yMax": top, "yTicks": ticks, "table": table}
        calc = {CALC_LABELS.get(r.inp.calc, f"計算モード {r.inp.calc}") for r in rs}
        if self._mode == "damage":
            ylabel, what = "Vacancies [Å$^{-1}$ ion$^{-1}$]", "Vacancies"
        else:
            ylabel, what = "Ion distribution [(atoms/cm$^3$)/(atoms/cm$^2$)]", "Ion distribution"
        self._snap = {"series": series, "xMax": xmax, "yMax": top, "ylabel": ylabel, "rows": raw_rows,
                      "png_title": f"{what}  ({', '.join(sorted(calc))})"}

    def _get_mode(self) -> str:
        return self._mode

    def _set_mode(self, v: str) -> None:
        if v in COMPARE_MODES and v != self._mode:
            self._mode = v
            self.sync()
            self.modeChanged.emit()

    mode = Property(str, _get_mode, _set_mode, notify=modeChanged)
    valid = Property(bool, lambda s: s._valid, notify=changed)
    error = Property(str, lambda s: s._error, notify=changed)
    series = Property("QVariantList", lambda s: s._v["series"], notify=changed)
    xMax = Property(float, lambda s: s._v["xMax"], notify=changed)
    yMax = Property(float, lambda s: s._v["yMax"], notify=changed)
    yTicks = Property("QVariantList", lambda s: s._v["yTicks"], notify=changed)
    table = Property("QVariant", lambda s: s._v["table"], notify=changed)

    def _export_job(self):
        if not self._valid:
            return None, "結果を 2 件以上選んでください"
        out = self._b._cfg.out_dir
        if not out:
            return None, "出力先が設定されていません"
        snap, parent = self._snap, Path(out)
        return (lambda: write_compare(parent, snap)), ""

    @Slot(result=str)
    def exportCompare(self) -> str:
        job, reason = self._export_job()
        if job is None:
            return reason
        try:
            return str(job())
        except Exception as e:  # noqa: BLE001  QML へは日本語の理由で返す
            return f"書き出せませんでした（{getattr(e, 'strerror', None) or e.__class__.__name__}）"


# ---- コマンド -------------------------------------------------------------
def _export_async(b, job, reason: str, done_text: str) -> str:
    """重い書き出しを別スレッドで走らせる（GUI は止めない）。すぐ返せない理由があれば返す。"""
    if job is None:
        return reason

    def done(path):
        b._notify_ok(f"{done_text}（{Path(path).name}）", "success", "フォルダを開く", str(path))

    def failed(e):
        b._notify(f"書き出せませんでした（{getattr(e, 'strerror', None) or e}）", "danger")
    b._async.submit(job, on_done=done, on_error=failed)
    return ""


def register_commands(b) -> None:
    R = b.registry.register
    one = lambda s: s._analysis.valid  # noqa: E731
    many = lambda s: s._compare.valid  # noqa: E731
    picked = lambda s: sum(1 for i in s._sel["result"] if s._exists("result", i)) >= 2  # noqa: E731
    any_result = lambda s: s._kind == "result" and bool(s._sel_ids())  # noqa: E731

    def run_export() -> str:
        job, reason = b._analysis._export_job()
        return _export_async(b, job, reason, "分析を書き出しました")

    def show_compare() -> str:
        b.currentKind = "result"          # 結果を 2 件以上選んでいれば、中央が重ね描きになる（何も書き出さない）
        return ""

    def run_compare_export() -> str:
        job, reason = b._compare._export_job()
        return _export_async(b, job, reason, "比較を書き出しました")

    def copy_methods() -> str:
        r = b._results[b._sel_ids()[-1]]
        if not r.methods:
            return "この結果には論文用の文がありません"
        b.copyText(r.methods)
        b._notify("論文用の文をコピーしました", "success")
        return ""

    def open_folder() -> str:
        return b.openFolder(str(b._results[b._sel_ids()[-1]].path))

    R(Command("result.exportAnalysis", "分析を書き出す", "selection", hint="結果の dpa と濃度の CSV・図・きまり"), one, run_export)
    R(Command("result.compare", "選んだ結果を重ねて比べる", "selection", hint="結果の重ね描きを見る"), picked, show_compare,
      label=lambda s: f"選んだ {sum(1 for i in s._sel['result'] if s._exists('result', i))} 件を重ねて比べる")
    R(Command("result.exportCompare", "比べた図と表を書き出す", "selection", hint="結果の比較の PNG・CSV"), many,
      run_compare_export)
    R(Command("result.copyMethods", "論文用の 1 文をコピー", "selection", hint="結果の方法文"), any_result, copy_methods)
    R(Command("result.openFolder", "フォルダを開く", "selection", hint="結果のフォルダ"), any_result, open_folder)
    R(Command("result.exportReferences", "引用リストを書き出す", "selection", hint="SRIM と使った値の出典（references.txt・.bib）"),
      any_result, lambda: b.exportReferences())
