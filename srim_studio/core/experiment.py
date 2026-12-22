"""照射実験の設計：ビーム電流・価数・面積から、フラックス・照射時間・dpa 速度・ビームの出力密度を出す（Qt 非依存）。

単位：電流 [µA]、面積 [cm²]、フラックス φ [ions/(cm²·s)]、fluence Φ [ions/cm²]、時間 [s]、エネルギー [keV]。
"""
from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass

from srim_studio import i18n

E_CHARGE = 1.602176634e-19   # [C]（= [J/eV]）

_SUP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")
_NUM = r"[+-]?(?:\d+\.?\d*|\.\d+)"
_RE_E = re.compile(rf"^({_NUM})(?:e([+-]?\d+))?$")
_RE_X10 = re.compile(rf"^({_NUM})[x*]10\^?([+-]?\d+)$")       # 「1.0×10^16」（係数の無い「×10^16」は書き損じかもしれないので読まない）
_RE_POW = re.compile(r"^([+-]?)10\^([+-]?\d+)$")                # 「10^16」


def parse_quantity(text: str) -> float:
    """「1」「0.5」「1e16」「1.0E+16」「1.0×10^16」「10^16」「1.0 × 10¹⁶」（上付き）「１．０ｅ１６」（全角）を
    float にする。整数もそのまま読む。読めなければ ValueError（空なら「数値を入れてください」）。"""
    s = text or ""
    # 上付き数字は NFKC で普通の数字に潰れて 10 と区別できなくなるので、先に「^指数」にする
    s = re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+", lambda m: "^" + m.group().translate(_SUP), s)
    s = unicodedata.normalize("NFKC", s)
    s = s.replace("−", "-").replace("×", "x").replace("✕", "x").lower()
    s = re.sub(r"\s+", "", s)
    if not s:
        raise ValueError(i18n.t("beamtext.qty.empty"))
    try:       # 係数と指数を 1 つの文字列にしてから float にする（丸めは 1 回だけ：「1.85」は float("1.85") と同じ値）
        if _RE_E.match(s):
            v = float(s)
        elif (m := _RE_X10.match(s)):
            v = float(f"{m.group(1)}e{m.group(2)}")
        elif (m := _RE_POW.match(s)):
            v = float(f"{m.group(1)}1e{m.group(2)}")
        else:
            raise ValueError(i18n.t("beamtext.qty.bad"))
    except (OverflowError, ValueError):     # 指数が大きすぎる場合も同じエラーにする（極小は 0.0 になる）
        raise ValueError(i18n.t("beamtext.qty.bad")) from None
    if not math.isfinite(v):
        raise ValueError(i18n.t("beamtext.qty.bad"))
    return v


def particle_flux(current_uA: float, charge: int, area_cm2: float) -> float:
    """φ = I / (q·e·A) [ions/(cm²·s)]。I は µA（1e-6 A）。"""
    return current_uA * 1e-6 / (charge * E_CHARGE * area_cm2)


def time_for_fluence(phi: float, flux: float) -> float:
    """t = Φ / φ [s]"""
    return phi / flux


def fluence_for_time(flux: float, seconds: float) -> float:
    """Φ = φ·t [ions/cm²]"""
    return flux * seconds


def fluence_for_dpa(target_dpa: float, dpa_per_fluence_mean: float) -> float:
    """Φ = 目標 dpa ÷ 代表範囲の平均 dpa/Φ [ions/cm²]"""
    return target_dpa / dpa_per_fluence_mean


def power_density(energy_keV: float, flux: float) -> float:
    """ビームの出力密度 E·φ [W/cm²]（E [eV] × e [J/eV] × φ）。"""
    return energy_keV * 1e3 * E_CHARGE * flux


def format_duration(seconds: float) -> str:
    """分に丸めて「4 時間 27 分」「27 分」「2 日 3 時間」（English は「4 h 27 min」）。1 分未満は「45 秒」。「:」は使わない。"""
    if not math.isfinite(seconds) or seconds < 0:
        return "—"
    if seconds < 59.5:
        return i18n.t("progress.time.s", s=max(int(round(seconds)), 0))
    minutes = int(round(seconds / 60))
    days, rem = divmod(minutes, 1440)
    hours, mins = divmod(rem, 60)
    if days:
        return i18n.t("progress.time.d_h", d=days, h=hours)
    if hours:
        return i18n.t("progress.time.h_m", h=hours, m=mins)
    return i18n.t("progress.time.m", m=mins)


@dataclass
class Plan:
    current_uA: float | None = None
    charge: int = 1
    area_cm2: float = 1.0
    mode: str = "phi"            # "phi" | "time" | "dpa"
    time_s: float | None = None
    target_dpa: float | None = None


def _bad(v) -> bool:
    return v is not None and not (math.isfinite(v) and v > 0)


def plan_errors(plan: Plan) -> dict[str, str]:
    err: dict[str, str] = {}
    if _bad(plan.current_uA):
        err["current_uA"] = i18n.t("beamtext.plan.current_uA")
    if plan.charge is None or plan.charge < 1:
        err["charge"] = i18n.t("beamtext.plan.charge")
    if plan.area_cm2 is None or not (math.isfinite(plan.area_cm2) and plan.area_cm2 > 0):
        err["area_cm2"] = i18n.t("beamtext.plan.area_cm2")
    if plan.mode == "time" and _bad(plan.time_s):
        err["time_s"] = i18n.t("beamtext.plan.time_s")
    if plan.mode == "dpa" and _bad(plan.target_dpa):
        err["target_dpa"] = i18n.t("beamtext.plan.target_dpa")
    return err


def plan_outputs(plan: Plan, phi: float | None, energy_keV: float, rep_dpa_per_fluence: float, rules,
                 duty: float = 1.0) -> dict:
    """mode="phi" は引数 phi、"time" は φ·t、"dpa" は 目標 dpa ÷ 代表範囲の平均 dpa/Φ を Φ とする。足りない値は None。
    duty（ディグレーダーのビームが試料に当たる時間の割合、例 15/18）が 1 でなければ、時間と dpa 速度は
    平均のフラックス φ·duty で出す（出力密度は当たっている間の値 E·φ のまま）。"""
    err = plan_errors(plan)
    flux = None
    if plan.current_uA is not None and not {"current_uA", "charge", "area_cm2"} & err.keys():
        flux = particle_flux(plan.current_uA, plan.charge, plan.area_cm2)
    mean = flux * duty if flux is not None else None
    if plan.mode == "time":
        phi = fluence_for_time(mean, plan.time_s) if mean is not None and plan.time_s is not None             and "time_s" not in err else None
    elif plan.mode == "dpa":
        phi = fluence_for_dpa(plan.target_dpa, rep_dpa_per_fluence)             if plan.target_dpa is not None and "target_dpa" not in err and rep_dpa_per_fluence > 0 else None
    if plan.mode == "time" and mean is not None and "time_s" not in err and plan.time_s is not None:
        time_s = plan.time_s
    else:
        time_s = time_for_fluence(phi, mean) if phi is not None and mean is not None else None
    power = power_density(energy_keV, flux) if flux is not None else None
    warn = rules["beam_power_warn_W_cm2"].value if "beam_power_warn_W_cm2" in rules else None
    out = {"phi": phi, "flux": flux, "time_s": time_s,
           "time_text": format_duration(time_s) if time_s is not None else None,
           "dpa_rate": rep_dpa_per_fluence * mean if mean is not None else None,
           "power_W_cm2": power,
           "power_ok": (power <= float(warn)) if power is not None and warn is not None else None}
    if duty != 1.0:
        out.update(duty=duty, flux_mean=mean)
    return out
