"""「計算の流れ」図のデータ：量（ノード）と式（辺）。画面へは仮数と指数を別々に渡す（上付き文字は使わない）。"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .experiment import Plan, format_duration_ja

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
    name_ja: str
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


HIGHLIGHT = {"phi": ["phi", "dpa", "join"], "flux": ["flux", "I-flux"], "time": ["flux-phi"], "dpa_rate": ["dpa", "flux-phi"], "power": ["flux"]}


def calc_flow(*, plan: Plan, flux: float | None, time_s: float | None, phi: float | None, vac_mean_per_A: float,
              region_label: str, density: float, mean_mass: float, n: float, dpa_mean: float | None) -> dict:
    vac_cm = vac_mean_per_A * 1e8
    current = plan.current_uA if flux is not None else None

    def node(id_, name, sym, v, unit, kind, digits=3):
        m, e = sci_parts(v, digits)
        return FlowNode(id_, name, sym, m, e, unit, kind)

    nodes = [
        node("I", "ビーム電流", "I", current, "µA", "input"),
        node("flux", "粒子フラックス", "φ", flux, "ions/(cm²·s)", "derived"),
        node("phi", "照射量", "Φ", phi, "ions/cm²", "input", 2),
        node("vac", "SRIM の空孔数", "—", vac_mean_per_A, "vac/(Å·ion)", "derived"),
        node("vac_cm", "1 cm あたり", "—", vac_cm, "vac/(cm·ion)", "derived"),
        node("rho", "密度", "ρ", density, "g/cm³", "input"),
        node("n", "原子数密度", "n", n, "atoms/cm³", "derived"),
        node("dpa", "dpa", "—", dpa_mean, f"{region_label} 平均", "answer", 2),
    ]
    edges = [
        FlowEdge("I-flux", ["I"], "flux", "÷ q·e·A", note=f"q = {plan.charge}", note2=f"A = {plan.area_cm2:.2f} cm²"),
        FlowEdge("flux-phi", ["flux"], "phi", "× t", note=format_duration_ja(time_s) if time_s is not None else ""),
        FlowEdge("vac-vac_cm", ["vac"], "vac_cm", "× 10", op_exp="8", op_post="Å/cm", note=f"{region_label} の平均"),
        FlowEdge("rho-n", ["rho"], "n", "× N_A ÷ M", note=f"M = {mean_mass:.2f} g/mol（原子 1 個あたりの平均）"),
        FlowEdge("join", ["phi", "vac_cm", "n"], "dpa", "× × ÷"),
    ]
    pm, pe = sci_parts(phi, 2)
    vm, ve = sci_parts(vac_cm, 3)
    nm, ne = sci_parts(n, 3)
    dm, de = sci_parts(dpa_mean, 2)
    equation = [{"text": "dpa ="}, {"m": vm, "e": ve}, {"text": "×"}, {"m": pm, "e": pe}, {"text": "÷"},
                {"m": nm, "e": ne}, {"text": "="}, {"m": dm, "e": de, "answer": True}]
    return {"nodes": nodes, "edges": edges, "equation": equation, "highlight": {k: list(v) for k, v in HIGHLIGHT.items()}}
