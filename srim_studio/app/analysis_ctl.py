"""`backend.analysis`（結果 1 件の分析）と `backend.compare`（結果 2 件以上の重ね描き）。

計算は Qt 非依存の `build_view` に集め、QObject は選択・保存（`ws.analyses`）・元に戻す・書き出しだけを受け持つ。
画面へ渡す値はすべて素の Python（dict・list・float・str）。指数は仮数と指数の組（上付き文字は使わない）。"""
from __future__ import annotations

import copy
import csv
import math
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path

import numpy as np
from PySide6.QtCore import Property, QObject, Signal, Slot

from srim_studio import i18n
from srim_studio.core import export_set, figures, outputs
from srim_studio.core.analysis import (Profile, Region, auto_regions, default_regions, dpa, dpa_per_fluence,
                                       implanted, indentation, is_default_source, layer_index, load_rules, make_profile,
                                       new_custom_region, nice_ticks,
                                       pie_methods_text, pillar, region_name, region_stats, rule_source_text,
                                       serialize_overrides, short_cite, validate_rule, with_overrides)
from srim_studio.core.experiment import Plan, plan_errors, plan_outputs, parse_quantity
from srim_studio.core.cautions import dpa_caution
from srim_studio.core.flow import HIGHLIGHT, calc_flow, sci_parts
from srim_studio.core.rawtables import read_raw_tables
from srim_studio.core.xlsx_export import LayerRow, PlanInputs, WorkbookData, safe_name

from .commands import Command
from .runctl import mode_label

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


def _app_version() -> str:
    try:
        from importlib.metadata import version
        return version("srim-studio")
    except Exception:  # noqa: BLE001
        return "unknown"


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
        rules[pk] = replace(rules[pk], value=float(power_warn), source=i18n.t("analysis.rule.power_source"), provisional=False)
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
    note = i18n.t("analysis.plateau_note", reason=auto.plateau_reason) if auto.damage_end_um is not None and auto.plateau is None else ""
    header = {
        "prompt": "" if phi else i18n.t("analysis.no_phi"),
        "repName": rep.name if rep else "",
        "repDpa": parts(stats[rep.id]["dpa"] if rep and stats[rep.id] else None),
        "plateauNote": note,
        "peakDpa": parts(float(d_arr.max()) if d_arr is not None and k_vac is not None else None),
        "peakDepthUm": float(centre[k_vac]) if k_vac is not None else None,
        "damageEndUm": auto.damage_end_um, "truncated": bool(auto.truncated),
        "implPeakAtPct": at_text(float(at_arr.max())) if at_arr is not None and k_ion is not None else "—",
        "implPeakDepthUm": float(centre[k_ion]) if k_ion is not None else None,
        "calcLabel": mode_label(r.inp.calc),
        "dpaCaution": dpa_caution(r.inp.calc)}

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
        at_series = series(at_arr, i18n.t("analysis.at_label"), f"{pk_a} at.%")

    # きまり
    rules_out = [{"key": k, "label": v.label, "value": v.value, "unit": v.unit, "source": v.source,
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
        t_label = (i18n.t("analysis.indent.t_peak") if rules["damage_edge_mode"].value == "peak"
                   else i18n.t("analysis.indent.t_fraction", pct=f"{frac * 100:g}"))
        s_ind = stats.get(ind_r.id) if ind_r else None
        # 図の 2 本の線（本人の決定 2026-12-15・案 C）：既定の t/k を主に、Geng 2024 の R ＝ 3a の換算 t/8.4 を厳しい側に並べる
        def cite(id_, r_):   # 既定の Geng の出典なら、引いたのは R ＝ 3a だと添える（8.4 への換算はこちら）
            c = short_cite(r_.source)
            r3a = id_ == "strict" and is_default_source("indent_strict_factor", r_.source)
            return i18n.t("analysis.indent.cite_r3a", cite=c) if r3a else c
        limits = [{"id": id_, "um": um, "nm": um * 1000, "expr": f"t/{kk:g}", "cite": cite(id_, r_),
                   "source": r_.source, "rule": r_.label, "provisional": r_.provisional}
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
               "dpaRatioText": i18n.t("analysis.pillar.infinite") if math.isinf(ratio) else f"{ratio:.1f}",
               "dpaRatioInfinite": bool(math.isinf(ratio)),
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
    duty = r.duty     # ディグレーダーの結果なら、ビームが試料に当たる時間の割合（R34）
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
                 "chargeNote": i18n.t("analysis.q_from_beam", charge=charge) if q_from_beam else ""}

    return {"title": r.title, "xMax": thickness, "header": header, "dpaSeries": dpa_series, "atSeries": at_series,
            "regions": reg_out, "rules": rules_out, "indent": indent, "pillar": pil, "plan": plan_text,
            "planErrors": errs, "planOut": plan_out, "flow": flow, "repId": rep_id, "regionIds": ids,
            "phiOut": out["phi"],
            "_raw": {"p": p, "phi": phi, "d": d_arr, "c": c_arr, "at": at_arr, "regions": regions, "stats": stats,
                     "rep": rep, "rules": rules, "plan": pl, "plan_out": out}}


# ---- 書き出し（Qt を触らない。別スレッドでも動く）----------------------------
def _finite(v):
    """数なら float、nan・無限大・None なら None（Excel の 4 枚目に nan を書かない）。"""
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def _phi_text(phi: float) -> str:
    return f"{phi:.2e} ions/cm2"


def write_compare(parent: Path, snap: dict) -> Path:
    d = unique_dir(parent, f"compare_{_stamp()}")
    fig = figures.draw_compare(snap["series"], snap["ylabel"], snap["xMax"], snap["yMax"], "paper")
    figures.save(fig, d / "compare.png", "paper")
    figures.add_caption(d, "compare.png", snap["png_title"])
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
                self._error = i18n.t("analysis.err.cannot_analyse", cls=e.__class__.__name__)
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
            return i18n.t("analysis.err.select_one")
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
            self._phi_error = i18n.t("analysis.err.phi_positive")
            self._emit()
            return self._phi_error
        self._phi_error = ""

        def mutate(st):
            st["phi"], st["phi_text"] = v, (text or "").strip()
            st["plan"]["mode"] = "phi"          # 直接入れたら、Φ から決めるモードに戻す
        reason = self._edit(i18n.t("analysis.undo.phi"), mutate)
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
        if self._edit(i18n.t("analysis.undo.region_change", name=reg["name"]), mutate):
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
        if self._edit(i18n.t("analysis.undo.region_add"), mutate):
            return ""
        self._selected = new.id
        self._emit()
        return new.id

    @Slot(str, result=str)
    def removeRegion(self, id: str) -> str:
        reg = self._region(id)
        if reg is None:
            return i18n.t("analysis.err.no_region")
        if not reg["removable"]:
            return i18n.t("analysis.err.auto_not_removable")

        def mutate(st):
            st["regions"] = [x for x in st["regions"] if x["id"] != id]
            if st["representative"] == id:
                st["representative"] = None
        return self._edit(i18n.t("analysis.undo.region_remove", name=reg["name"]), mutate)

    @Slot(str, result=str)
    def resetRegion(self, id: str) -> str:
        reg = self._region(id)
        if reg is None:
            return i18n.t("analysis.err.no_region")
        if not reg["auto"]:
            return i18n.t("analysis.err.only_auto_reset")
        if not reg["manual"]:
            return ""

        def mutate(st):
            st["regions"] = [x for x in st["regions"] if x["id"] != id]
        return self._edit(i18n.t("analysis.undo.region_reset", name=reg["name"]), mutate)

    @Slot(str, result=str)
    def setRepresentative(self, id: str) -> str:
        reg = self._region(id)
        if reg is None:
            return i18n.t("analysis.err.no_region")

        def mutate(st):
            st["representative"] = id
        return self._edit(i18n.t("analysis.undo.representative", name=reg["name"]), mutate)

    # ---- きまり ----
    @Slot(str, str, str, result=str)
    def setRule(self, key: str, value_text: str, source_text: str) -> str:
        base = load_rules()
        if key not in base:
            return i18n.t("analysis.err.no_rule")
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
        if is_default_source(key, dropped):                 # 既定の文は「入れた出典」ではない
            dropped = ""

        def mutate(st):
            cur = with_overrides(base, st["rules"])
            # 既定と同じ値で、出典が無いか同梱の文（どの言語でも）のままなら、既定に戻す
            as_shipped = not base[key].provisional and is_default_source(key, source)
            if value == base[key].value and (not source or as_shipped):
                cur[key] = base[key]
            else:
                cur[key] = replace(base[key], value=value, source=source, provisional=not source)
            st["rules"] = serialize_overrides(cur, base)
        label = i18n.t(f"analysis.ruledata.{key}.short")
        reason = self._edit(i18n.t("analysis.undo.rule", label=label), mutate)
        if not reason and dropped and not source and value != prev.get("value"):
            self._b._notify_ok(i18n.t("analysis.rule.source_dropped", label=label, source=dropped), "info")
        return reason

    # ---- 照射の計画 ----
    @Slot(str, str, result=str)
    def setPlan(self, key: str, value_text: str) -> str:
        if key not in PLAN_KEYS:
            return i18n.t("analysis.err.no_field")
        txt = (value_text or "").strip()
        v = None
        if txt:
            try:
                v = parse_quantity(txt)
            except ValueError as e:
                return str(e)
        elif key == "area_cm2":
            return i18n.t("analysis.err.enter_value")
        if key == "charge" and v is not None:      # 空にしたら既定（ビームの価数か 1）に戻す
            if v != int(v):
                return i18n.t("analysis.err.charge_int")
            if v < 1:
                return i18n.t("analysis.err.charge_min")
            v = int(v)

        def mutate(st):
            st["plan"][key] = v
        reason = self._edit(i18n.t("analysis.undo.plan"), mutate)
        return reason or self._g("planErrors", {}).get(key, "")

    @Slot(str, result=str)
    def setPlanRegion(self, id: str) -> str:
        """目標 dpa の深さの範囲を選ぶ（"" は代表の範囲）。図にもその範囲の帯を出す。"""
        if id and (not self._valid or id not in self._v["regionIds"]):
            return i18n.t("analysis.err.no_region")

        def mutate(st):
            st["plan"]["region"] = id or None
        reason = self._edit(i18n.t("analysis.undo.plan_region"), mutate)
        if not reason:
            self.selectRegion(id or self._v.get("repId") or "")
        return reason

    @Slot(str, result=str)
    def setPlanMode(self, mode: str) -> str:
        if mode not in PLAN_MODES:
            return i18n.t("analysis.err.plan_mode")

        def mutate(st):
            st["plan"]["mode"] = mode
        return self._edit(i18n.t("analysis.undo.plan_mode"), mutate)

    # ---- 書き出し ----
    # ---- 書き出す（形式のプルダウン＋保存の窓。Φ が無くても書ける）----
    def _plan_region(self, raw) -> Region | None:
        """照射計画の範囲（build_view と同じ：目標 dpa のときは選んだ範囲、ほかは代表）。"""
        pl = raw["plan"]
        reg = next((x for x in raw["regions"] if x.id == pl.get("region")), None) if pl["mode"] == "dpa" else None
        return reg or raw["rep"]

    def _regions_sheet(self) -> dict:
        """Excel の 4 枚目：範囲ごとの平均・PIE・照射の計画・解析のきまり（アプリが計算した値）。"""
        raw, v = self._v["_raw"], self._v
        lang = i18n.current()
        rep = raw["rep"]
        regions = []
        for x in raw["regions"]:
            s = raw["stats"].get(x.id)
            regions.append({"name": x.name, "kind": region_name(x.kind), "from_um": float(x.from_um),
                            "to_um": float(x.to_um), "mean_dpa": _finite(s["dpa"]) if s else None,
                            "mean_at_pct": _finite(s["at_pct"]) if s else None,
                            "representative": rep is not None and x.id == rep.id})
        pie = []
        t = v["header"]["damageEndUm"]
        if t is not None:
            pie.append(("Damage layer end t", float(t), "µm"))
        ind, pil = v["indent"] or {}, v["pillar"] or {}
        if v["header"].get("truncated"):
            pie.append(("Note", "the target is thinner than the ion range (profile truncated)", ""))
        if v["header"].get("plateauNote"):
            pie.append(("Plateau note", v["header"]["plateauNote"], ""))
        ind, pil = v["indent"] or {}, v["pillar"] or {}
        if ind:
            pie.append(("Plastic zone (indent band end)", float(ind["plasticUm"]), "µm"))
            pie += [(f"Indentation limit {lim['expr']}", float(lim["um"]), "µm") for lim in ind["limits"]]
            pie += [("Conservative limit t/10", float(ind["safeNm"]) / 1000, "µm"),
                    ("Minimum indentation depth", float(ind["minNm"]) / 1000, "µm")]
        if pil:
            ratio = pil["dpaRatio"] if pil["dpaRatio"] is not None else ("∞" if pil["dpaRatioInfinite"] else None)
            pie += [("Pillar height", pil["heightUm"], "µm"), ("Pillar diameter", pil["diameterUm"], "µm"),
                    ("Pillar dpa ratio (max/min within height)", ratio, ""),
                    ("Pillar uniform height", pil["uniformHeightUm"], "µm")]
            pie += [("Pillar warning", w, "") for w in pil.get("warnings", [])]
        out = raw["plan_out"]
        plan = [("Calculation mode", v["header"]["calcLabel"], ""),
                ("Fluence Φ (plan)", _finite(out["phi"] if out["phi"] is not None else raw["phi"]), "ions/cm²"),
                ("Flux φ (beam on)", _finite(out["flux"]), "ions/(cm²·s)"),
                ("Irradiation time", _finite(out["time_s"]), "s"),
                ("dpa rate", _finite(out["dpa_rate"]), "dpa/s"),
                ("Beam power density", _finite(out["power_W_cm2"]), "W/cm²")]
        rules = [(q.label, q.value, q.unit, rule_source_text(q, lang), q.provisional) for q in raw["rules"].values()]
        return {"regions": regions, "regions_phi": _finite(raw["phi"]), "pie": pie, "plan": plan, "rules": rules}

    def _methods_extra(self) -> str:
        """3 枚目の論文用の文の箱に足す段落：損傷層の端と押し込み深さの上限 2 本の英文と出典。"""
        raw, v = self._v["_raw"], self._v
        t = v["header"]["damageEndUm"]
        if t is None:
            return ""
        ind_r = next((x for x in raw["regions"] if x.kind == "indent"), None)
        limit = float(ind_r.to_um) if ind_r is not None and ind_r.manual else None
        return pie_methods_text(t, raw["rules"], limit)

    def _workbook_data(self) -> WorkbookData | None:
        if not self._valid:
            return None
        r = self._b._results[self._rid]
        raw, v = self._v["_raw"], self._v
        p, pl = raw["p"], raw["plan"]
        merged = Path(r.path) / "merged"
        layers = r.inp.layers
        elements = [a.symbol for la in layers for a in la.atoms]     # SRIM は層ごとに別の列（同じ元素でもまとめない）
        reg = self._plan_region(raw)
        if reg is not None:
            a, b_ = float(reg.from_um), float(reg.to_um)
            hemi = reg.kind == "indent" and raw["rules"]["plastic_mean_method"].value == "hemisphere"
        else:
            a, b_, hemi = 0.0, float(p.hi_um[-1]), False
        mode = {"phi": "Fluence", "time": "Time", "dpa": "Target dpa"}.get(pl["mode"], "Target dpa")
        inputs = PlanInputs(mode, pl["current_uA"], pl["charge"], pl["area_cm2"],
                            pl["time_s"] if mode == "Time" else None,
                            self._state["phi"] if mode == "Fluence" else None,
                            float(r.duty), a, b_, "hemisphere" if hemi else "length", pl["target_dpa"])
        rows = [LayerRow(la.name, la.width_A / 1e4, la.density,
                         sum(x.stoich * x.mass for x in la.atoms) / sum(x.stoich for x in la.atoms),
                         " : ".join(f"{x.symbol} {x.stoich:g}" for x in la.atoms)) for la in layers]
        meta = [("Ion", f"{r.inp.beam.symbol} {r.inp.beam.energy_keV:g} keV"),
                ("Target", " / ".join(f"{la.name} {la.width_A / 1e4:.3f} µm" for la in layers)),
                ("Ions", f"{r.inp.n_ions}"), ("Damage", v["header"]["calcLabel"]),
                ("SRIM", "SRIM-2013"), ("SRIM Studio", _app_version())]
        refs, refs_text = self._b._references_for(r)
        return WorkbookData(r.title, meta, read_raw_tables(merged if merged.is_dir() else Path(r.path), elements),
                            rows, (layer_index(p.lo_um, p.hi_um, layers) + 1).tolist(), inputs,
                            dpa_caution(r.inp.calc), r.methods or "", refs, refs_text, _app_version(),
                            regions_sheet=self._regions_sheet(), methods_extra=self._methods_extra(),
                            lang=i18n.current())

    def _figure_data(self):
        if not self._valid:
            return None
        r = self._b._results[self._rid]
        raw = self._v["_raw"]
        p, phi = raw["p"], raw["phi"]
        what = f"{r.title}; {self._v['header']['calcLabel']}"
        return figures.FigureData((p.lo_um + p.hi_um) / 2, p.vac, p.ion, raw["d"] if phi else None,
                                  raw["at"] if phi else None,
                                  f"{what}; fluence = {_phi_text(phi)}" if phi else f"{what}; per incident ion")

    def _get_export_format(self) -> str:
        f = getattr(self._b._cfg, "export_format", export_set.DEFAULT)
        return f if f in dict(export_set.FORMATS) else export_set.DEFAULT

    exportFormat = Property(str, _get_export_format, notify=changed)
    exportFormatLabels = Property("QVariantList", lambda s: [export_set.format_label(f) for f, _ in export_set.FORMATS], constant=True)
    exportFormatIndex = Property(int, lambda s: [f for f, _ in export_set.FORMATS].index(s._get_export_format()),
                                 notify=changed)

    @Slot(int)
    def setExportFormat(self, i: int) -> None:
        ids = [f for f, _ in export_set.FORMATS]
        if 0 <= i < len(ids) and ids[i] != self._get_export_format():
            self._b._cfg.export_format = ids[i]
            self._b._save_config()
            self.changed.emit()

    def _export_parts(self):
        """書き出す中身（形式・WorkbookData・FigureData・表）を、保存の窓を開く前に固める
        （窓が開いている間に選択や Φ が変わっても、窓の名前と中身が別の結果にならない）。"""
        if not self._valid:
            return None
        fmt = self._get_export_format()
        book = self._workbook_data() if fmt in ("excel_png", "excel") else None
        fig = self._figure_data() if fmt not in ("csv", "excel") else None
        tables = book.tables if book is not None else []
        if fmt == "csv":
            r = self._b._results[self._rid]
            merged = Path(r.path) / "merged"
            tables = read_raw_tables(merged if merged.is_dir() else Path(r.path),
                                     [a.symbol for la in r.inp.layers for a in la.atoms])
        return fmt, book, fig, tables

    @staticmethod
    def _job(parts, path: str):
        fmt, book, fig, tables = parts
        stem = export_set.stem_of(path)

        def run():
            out = export_set.write(fmt, stem, book, fig, tables)
            return out[0] if out else stem.parent
        return run

    @staticmethod
    def overwrites(parts, path: str) -> list[Path]:
        """窓が確かめた名前のほかに、上書きになる既存のファイル。"""
        fmt, _book, fig, tables = parts
        planned = export_set.planned_files(fmt, export_set.stem_of(path), [t.name for t in tables], fig is not None)
        return [p for p in planned if p.exists() and p != Path(path)]

    def _export_job_to(self, path: str):
        """(書き出す関数, 理由)。関数は素のデータだけを持つので、別スレッドで走らせてよい。返すのは最初のファイル。"""
        parts = self._export_parts()
        if parts is None:
            return None, i18n.t("analysis.err.select_one")
        return self._job(parts, path), ""

    @Slot(str, result=str)
    def exportTo(self, path: str) -> str:
        """その場で書く（テスト・スクリプト用。上書きの確認はしない）。書いたフォルダか、日本語の理由を返す。"""
        job, reason = self._export_job_to(path)
        if job is None:
            return reason
        try:
            job()
        except Exception as e:  # noqa: BLE001  QML へは日本語の理由で返す
            return i18n.t("analysis.err.export_failed", reason=getattr(e, "strerror", None) or e)
        return str(export_set.stem_of(path).parent)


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
                self._error = i18n.t("analysis.err.cannot_compare", cls=e.__class__.__name__)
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
        specs = [("total_vac", i18n.t("analysis.compare.row.total_vac"), "vac/ion", lambda r, p: r.summary.get("total_vac_per_ion"), 4),
                 ("peak_depth", i18n.t("analysis.compare.row.peak_depth"), "µm", lambda r, p: r.summary.get("peak_damage_um"), 3),
                 ("mean_range", i18n.t("analysis.compare.row.mean_range"), "µm", lambda r, p: r.summary.get("mean_range_um"), 3),
                 ("straggle", i18n.t("analysis.compare.row.straggle"), "µm", lambda r, p: r.summary.get("straggle_um"), 3),
                 ("impl_peak", i18n.t("analysis.compare.row.impl_peak"), "(atoms/cm³)/(atoms/cm²)",
                  lambda r, p: float(p.ion.max()) if len(p.ion) else None, 3)]
        rows, raw_rows = [], []
        for key, label, unit, fn, digits in specs:
            vals = [fn(r, p) for r, p in zip(rs, ps)]
            rows.append({"key": key, "label": label, "unit": unit, "cells": [parts(v, digits) for v in vals]})
            raw_rows.append({"label": label, "unit": unit, "values": vals})
        table = {"columns": [{"id": s["id"], "label": s["label"], "accent": s["accent"]} for s in series],
                 "rows": rows}
        self._v = {"series": series, "xMax": xmax, "yMax": top, "yTicks": ticks, "table": table}
        calc = {mode_label(r.inp.calc) for r in rs}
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
            return None, i18n.t("analysis.err.select_two")
        out = self._b._cfg.out_dir
        if not out:
            return None, i18n.t("analysis.err.no_out_dir")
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
            return i18n.t("analysis.err.export_failed", reason=getattr(e, "strerror", None) or e.__class__.__name__)


# ---- コマンド -------------------------------------------------------------
def _export_async(b, job, reason: str, done_text: str) -> str:
    """重い書き出しを別スレッドで走らせる（GUI は止めない）。すぐ返せない理由があれば返す。"""
    if job is None:
        return reason

    def done(path):
        folder = Path(path) if Path(path).is_dir() else Path(path).parent     # ファイルを書いたときは、その親を開く
        b._notify_ok(i18n.t("analysis.export.done_note", text=done_text, name=Path(path).name), "success", "open_folder", str(folder))

    def failed(e):
        b._notify(i18n.t("analysis.err.export_failed", reason=getattr(e, "strerror", None) or e), "danger")
    b._async.submit(job, on_done=done, on_error=failed)
    return ""


def register_commands(b) -> None:
    R = b.registry.register
    one = lambda s: s._analysis.valid  # noqa: E731
    many = lambda s: s._compare.valid  # noqa: E731
    picked = lambda s: sum(1 for i in s._sel["result"] if s._exists("result", i)) >= 2  # noqa: E731
    any_result = lambda s: s._kind == "result" and bool(s._sel_ids())  # noqa: E731

    def run_export() -> str:
        a = b._analysis
        if not a.valid:
            return i18n.t("analysis.err.select_one")
        r = b._results[a._rid]
        parts = a._export_parts()                  # 窓を開く前に中身を固める
        path = b._ask_save(i18n.t("analysis.export"), export_set.dialog_filter(parts[0]), str(Path(r.path) / safe_name(r.title)))
        if not path:
            return ""          # キャンセル
        more = a.overwrites(parts, path)           # 窓が聞いたのは選んだ名前だけ。一緒に書くファイルの上書きはここで聞く
        if more:
            names = more[0].name + (i18n.t("analysis.export.more", n=len(more) - 1) if len(more) > 1 else "")
            if not b._ask_confirm(i18n.t("analysis.export.confirm_title"), i18n.t("analysis.export.confirm_text", names=names)):
                return ""
        return _export_async(b, a._job(parts, path), "", i18n.t("analysis.export.done"))

    def show_compare() -> str:
        b.currentKind = "result"          # 結果を 2 件以上選んでいれば、中央が重ね描きになる（何も書き出さない）
        return ""

    def run_compare_export() -> str:
        job, reason = b._compare._export_job()
        return _export_async(b, job, reason, i18n.t("analysis.export.done_compare"))

    def copy_methods() -> str:
        r = b._results[b._sel_ids()[-1]]
        if not r.methods:
            return i18n.t("analysis.export.no_methods")
        b.copyText(r.methods)
        b._notify(i18n.t("analysis.export.copied"), "success")
        return ""

    def open_folder() -> str:
        return b.openFolder(str(b._results[b._sel_ids()[-1]].path))

    R(Command("result.export", i18n.t("analysis.cmd.export"), "selection", hint=i18n.t("analysis.cmd.export.hint")),
      one, run_export)
    R(Command("result.compare", i18n.t("analysis.cmd.compare"), "selection", hint=i18n.t("analysis.cmd.compare.hint")), picked, show_compare,
      label=lambda s: i18n.tn("analysis.cmd.compare_n", sum(1 for i in s._sel['result'] if s._exists('result', i))))
    R(Command("result.exportCompare", i18n.t("analysis.cmd.export_compare"), "selection", hint=i18n.t("analysis.cmd.export_compare.hint")), many,
      run_compare_export)
    R(Command("result.copyMethods", i18n.t("analysis.cmd.copy_methods"), "selection", hint=i18n.t("analysis.cmd.copy_methods.hint")), any_result, copy_methods)
    R(Command("result.openFolder", i18n.t("analysis.cmd.open_folder"), "selection", hint=i18n.t("analysis.cmd.open_folder.hint")), any_result, open_folder)
    R(Command("result.exportReferences", i18n.t("analysis.cmd.export_refs"), "selection", hint=i18n.t("analysis.cmd.export_refs.hint")),
      any_result, lambda: b.exportReferences())
