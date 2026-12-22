"""「計算の流れ」図のデータ：量（ノード）と式（辺）。画面へは仮数と指数を別々に渡す（上付き文字は使わない）。"""
from __future__ import annotations

import math
from dataclasses import dataclass

from srim_studio import i18n

from .analysis import region_name
from .experiment import Plan, format_duration

MINUS = "−"   # U+2212


def sci_parts(value: float | None, digits: int = 3) -> tuple[str, str]:
    """(仮数, 指数)。指数が −2〜3 のときは指数なし（有効数字 digits、3 桁区切り）。None は「—」。"""
    if value is None or not math.isfinite(value):
        return "—", ""
    if value == 0:
        return "0", ""
    sign = MINUS if value < 0 else ""
    a = abs(value)
    e = math.floor(math.log10(a))
    if float(f"{a / 10 ** e:.{digits - 1}f}") >= 10:      # 9.999 → 10.0 の繰り上がり
        e += 1
    if -2 <= e <= 3:
        return sign + f"{a:,.{max(digits - 1 - e, 0)}f}", ""
    exp = str(abs(e))
    return sign + f"{a / 10 ** e:.{digits - 1}f}", (MINUS + exp) if e < 0 else exp


@dataclass
class FlowNode:
    id: str
    name: str
    symbol: str
    mantissa: str
    exponent: str
    unit: str
    kind: str      # "input" | "derived" | "answer" | "blank"（blank は P3 用）


@dataclass
class FlowEdge:
    id: str
    src: list[str]
    dst: str
    op: str
    op_exp: str = ""
    op_post: str = ""
    note: str = ""
    note2: str = ""


# 箱の id → 名前の辞書のキー（表示する時に t() する。import の時には呼ばない）
STAGE_KEY = {i: f"beamtext.flow.{i}" for i in ("I", "flux", "phi", "vac", "vac_cm", "rho", "n")}

SHORT_REGIONS = ("damage_layer", "indent")      # dpa の箱に入りきらない範囲の名前（日本語は元の名前と同じ）

HIGHLIGHT = {"phi": ["phi", "dpa", "join"], "flux": ["flux", "I-flux"], "time": ["flux-phi"], "dpa_rate": ["dpa", "flux-phi"], "power": ["flux"]}


def short_region(name: str) -> str:
    """dpa の箱に出す範囲の名前。自動の範囲で長いものだけ短くする（元の名前は矢印の下に出る）。"""
    kind = next((k for k in SHORT_REGIONS if region_name(k) == name), None)
    return i18n.t(f"beamtext.flow.region_short.{kind}") if kind else name


def calc_flow(*, plan: Plan, flux: float | None, time_s: float | None, phi: float | None, vac_mean_per_A: float,
              region_label: str, density: float, mean_mass: float, n: float, dpa_mean: float | None) -> dict:
    vac_cm = vac_mean_per_A * 1e8
    current = plan.current_uA if flux is not None else None

    def node(id_, name, sym, v, unit, kind, digits=3):
        m, e = sci_parts(v, digits)
        return FlowNode(id_, i18n.t(STAGE_KEY[name]) if name in STAGE_KEY else name, sym, m, e, unit, kind)

    nodes = [
        node("I", "I", "I", current, "µA", "input"),
        node("flux", "flux", "φ", flux, "ions/(cm²·s)", "derived"),
        node("phi", "phi", "Φ", phi, "ions/cm²", "input", 2),
        node("vac", "vac", "—", vac_mean_per_A, "vac/(Å·ion)", "derived"),
        node("vac_cm", "vac_cm", "—", vac_cm, "vac/(cm·ion)", "derived"),
        node("rho", "rho", "ρ", density, "g/cm³", "input"),
        node("n", "n", "n", n, "atoms/cm³", "derived"),
        node("dpa", i18n.t("beamtext.flow.dpa"), "—", dpa_mean, i18n.t("beamtext.flow.region_avg", region=short_region(region_label)), "answer", 2),
    ]
    edges = [
        FlowEdge("I-flux", ["I"], "flux", "÷ q·e·A", note=f"q = {plan.charge}", note2=f"A = {plan.area_cm2:.2f} cm²"),
        FlowEdge("flux-phi", ["flux"], "phi", "× t", note=format_duration(time_s) if time_s is not None else ""),
        FlowEdge("vac-vac_cm", ["vac"], "vac_cm", "× 10", op_exp="8", op_post="Å/cm", note=i18n.t("beamtext.flow.region_note", region=region_label)),
        FlowEdge("rho-n", ["rho"], "n", "× N_A ÷ M", note=i18n.t("beamtext.flow.mean_mass", m=f"{mean_mass:.2f}")),
        FlowEdge("join", ["phi", "vac_cm", "n"], "dpa", "× × ÷"),
    ]
    pm, pe = sci_parts(phi, 2)
    vm, ve = sci_parts(vac_cm, 3)
    nm, ne = sci_parts(n, 3)
    dm, de = sci_parts(dpa_mean, 2)
    equation = [{"text": "dpa ="}, {"m": vm, "e": ve}, {"text": "×"}, {"m": pm, "e": pe}, {"text": "÷"},
                {"m": nm, "e": ne}, {"text": "="}, {"m": dm, "e": de, "answer": True}]
    return {"nodes": nodes, "edges": edges, "equation": equation, "highlight": {k: list(v) for k, v in HIGHLIGHT.items()}}
