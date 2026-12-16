"""合算した SRIM 結果と fluence から、dpa・注入濃度・深さの範囲・PIE（照射後試験）の目安を計算する（Qt 非依存）。

深さの約束：SRIM の深さの列はビンの上端。範囲の端はビンの端に合わせ、平均はビンとの重なりの長さで重み付けし、
ピークなどの「位置」はビンの中心で報告する（outputs.summarize と同じ）。
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

import numpy as np

from .trimin import Layer, TargetAtom

N_A = 6.02214076e23
KINDS = ("damage_layer", "plateau", "peak", "custom", "indent", "pillar")
KIND_JA = {"damage_layer": "損傷層の全体", "plateau": "プラトー", "peak": "ピーク", "custom": "任意",
           "indent": "押し込みの塑性域", "pillar": "マイクロピラー"}
RULES_PATH = Path(__file__).parent / "data" / "analysis_rules.json"
NO_VACANCY_JA = "空孔がありません"


# ---- きまり（既定値） ----------------------------------------------------
@dataclass(frozen=True)
class Rule:
    key: str
    value: float | str
    unit: str
    label_ja: str
    source: str
    provisional: bool


def load_rules(path: Path | None = None) -> dict[str, Rule]:
    """きまりの既定値。読んだ結果はファイルの更新時刻ごとに覚えておき、呼ぶたびに新しい dict で返す（Rule は不変）。"""
    p = Path(path or RULES_PATH).resolve()
    return dict(_load_rules(str(p), p.stat().st_mtime_ns))


@lru_cache(maxsize=8)
def _load_rules(path: str, _mtime_ns: int) -> dict[str, Rule]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {k: Rule(k, v["value"], v.get("unit", ""), v["label_ja"], v.get("source", ""), bool(v["provisional"]))
            for k, v in data.items()}


def with_overrides(rules: dict[str, Rule], overrides: dict[str, dict]) -> dict[str, Rule]:
    out = dict(rules)
    for k, o in overrides.items():
        if k not in rules:
            raise KeyError(k)
        src = o.get("source") or ""
        out[k] = replace(rules[k], value=o["value"], source=src, provisional=bool(o.get("provisional", not src)))
    return out


ENUM_RULES = {"damage_edge_mode": ("fraction", "peak"), "plastic_mean_method": ("hemisphere", "simple")}
_ODD_BINS = ("damage_smooth_bins",)
_INT_BINS = ("plateau_surface_bins",)
_AT_MOST_ONE = ("damage_edge_fraction", "peak_fraction", "plateau_min_width")   # 1 未満（damage_edge_fraction は未満）


def validate_rule(key: str, value) -> str | None:
    """きまりの値として使えなければ日本語の理由、使えれば None。数値は有限で 0 より大きいこと。"""
    base = load_rules()
    if key not in base:
        return "このきまりはありません"
    if value is None and base[key].value is None:      # 既定で無しのきまり（出力密度の目安）は、無しのままでよい
        return None
    if key in ENUM_RULES:
        if not isinstance(value, str) or value not in ENUM_RULES[key]:
            return "次のどれかにしてください：" + "、".join(f"「{v}」" for v in ENUM_RULES[key])
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return "数値を入れてください"
    if not value > 0:
        return "0 より大きい値にしてください"
    if key in _ODD_BINS + _INT_BINS:
        if value != int(value):
            return "整数にしてください"
        if key in _ODD_BINS and int(value) % 2 == 0:
            return "奇数にしてください（前後を対称にならすため）"
    if key == "damage_edge_fraction" and value >= 1:
        return "1 より小さい値にしてください"
    if key in _AT_MOST_ONE and value > 1:
        return "1 以下にしてください"
    if key == "plateau_factor" and value < 1:
        return "1 以上にしてください"
    if key == "pillar_uniform_ratio_max" and value < 1:
        return "1 以上にしてください"
    return None


def serialize_overrides(rules: dict[str, Rule], base: dict[str, Rule] | None = None) -> dict[str, dict]:
    """既定（base、省略時は同梱ファイル）と違う値のきまりを、with_overrides に渡せる形で返す。provisional も明示する。"""
    base = base if base is not None else load_rules()
    return {k: {"value": r.value, "source": r.source, "provisional": r.provisional}
            for k, r in rules.items()
            if (r.value, r.source, r.provisional) != (base[k].value, base[k].source, base[k].provisional)}


# ---- プロファイル --------------------------------------------------------
def atomic_density(density_g_cm3: float, atoms: list[TargetAtom]) -> float:
    """原子数密度 [atoms/cm³] = ρ·N_A / M。M は原子 1 個あたりの平均質量（stoich は正規化不要）。"""
    tot = sum(a.stoich for a in atoms)
    m = sum(a.stoich * a.mass for a in atoms) / tot
    return density_g_cm3 * N_A / m


@dataclass
class Profile:
    lo_um: np.ndarray
    hi_um: np.ndarray
    vac: np.ndarray    # [1/(Å·ion)]
    ion: np.ndarray    # [(atoms/cm³)/(atoms/cm²)]
    n: np.ndarray      # [atoms/cm³]


def layer_index(lo_um, hi_um, layers: list[Layer]) -> np.ndarray:
    """ビンごとの層の番号（0 始まり）。ビンの中心が層の境界のどちら側にあるかで決める。"""
    centre = (np.asarray(lo_um, dtype=float) + np.asarray(hi_um, dtype=float)) / 2
    edges = np.cumsum([la.width_A for la in layers]) / 1e4
    return np.minimum(np.searchsorted(edges, centre, side="right"), len(layers) - 1)


def make_profile(depth_um, vac_per_A_ion, ion_dist, layers: list[Layer]) -> Profile:
    hi = np.asarray(depth_um, dtype=float)
    lo = np.concatenate(([0.0], hi[:-1]))
    idx = layer_index(lo, hi, layers)
    dens = np.array([atomic_density(la.density, la.atoms) for la in layers])
    return Profile(lo, hi, np.asarray(vac_per_A_ion, dtype=float), np.asarray(ion_dist, dtype=float), dens[idx])


def dpa_per_fluence(p: Profile) -> np.ndarray:
    return p.vac * 1e8 / p.n


def dpa(p: Profile, phi: float) -> np.ndarray:
    return dpa_per_fluence(p) * phi


def implanted(p: Profile, phi: float) -> tuple[np.ndarray, np.ndarray]:
    c = p.ion * phi
    return c, c / p.n * 100


def region_mean(p: Profile, y: np.ndarray, a_um: float, b_um: float) -> float:
    """[a,b] とビンの重なりの長さで重み付けした平均。重なりが 0 なら nan。"""
    if a_um > b_um:
        a_um, b_um = b_um, a_um
    a, b = max(a_um, 0.0), min(b_um, float(p.hi_um[-1]))
    w = np.clip(np.minimum(p.hi_um, b) - np.maximum(p.lo_um, a), 0.0, None)
    s = float(w.sum())
    return float((w * np.asarray(y, dtype=float)).sum() / s) if s > 0 else float("nan")


def hemisphere_mean(p: Profile, y: np.ndarray, r_um: float) -> float:
    """半径 R の半球の体積重み平均 3/(2R³)·∫₀ᴿ y(z)(R²−z²)dz（ビンごとに y 一定）。"""
    if not r_um > 0:
        return float("nan")
    a = np.clip(p.lo_um, 0.0, r_um)
    b = np.clip(p.hi_um, 0.0, r_um)
    w = r_um ** 2 * (b - a) - (b ** 3 - a ** 3) / 3
    s = float(w.sum())
    return float((w * np.asarray(y, dtype=float)).sum() / s) if s > 0 else float("nan")


# ---- 範囲 ----------------------------------------------------------------
@dataclass
class Region:
    id: str
    kind: str
    name: str
    from_um: float
    to_um: float
    manual: bool = False


@dataclass
class AutoRegions:
    damage_end_um: float | None
    truncated: bool
    plateau: tuple[float, float] | None
    plateau_reason: str
    peak: tuple[float, float] | None


def _smooth(y: np.ndarray, width: int) -> np.ndarray:
    half = max(int(width), 1) // 2
    out = np.empty_like(y, dtype=float)
    for i in range(len(y)):
        seg = y[max(0, i - half): i + half + 1]
        out[i] = seg.mean()
    return out


def auto_regions(p: Profile, rules: dict[str, Rule], mean_range_um: float) -> AutoRegions:
    y = dpa_per_fluence(p)
    if not (y.size and y.max() > 0):
        return AutoRegions(None, False, None, NO_VACANCY_JA, None)
    m = int(np.argmax(y))
    # 損傷層の端
    s = _smooth(y, int(rules["damage_smooth_bins"].value))
    k = int(np.argmax(s))
    thr = float(rules["damage_edge_fraction"].value) * s[k]
    kend = k
    while kend + 1 < len(s) and s[kend + 1] >= thr:
        kend += 1
    truncated = kend == len(s) - 1          # どのモードでも、平滑した裾が標的の端まで続くか
    if rules["damage_edge_mode"].value == "peak":
        t = float((p.lo_um[m] + p.hi_um[m]) / 2)
    else:
        t = float(p.hi_um[kend])
    # ピーク帯
    pf = float(rules["peak_fraction"].value) * y[m]
    a = b = m
    while a - 1 >= 0 and y[a - 1] >= pf:
        a -= 1
    while b + 1 < len(y) and y[b + 1] >= pf:
        b += 1
    peak = (float(p.lo_um[a]), float(p.hi_um[b]))
    # プラトー
    r = float(np.mean(y[: int(rules["plateau_surface_bins"].value)]))
    j = 0
    fac = float(rules["plateau_factor"].value)
    while j + 1 < m and y[j + 1] <= fac * r:
        j += 1
    e = min(float(p.hi_um[j]), float(rules["plateau_rp_cap"].value) * mean_range_um)
    minw = float(rules["plateau_min_width"].value)
    if e > peak[0]:
        plateau, reason = None, "ピークが表面に近い（プラトーがピーク帯と重なる）ため、プラトーなし"
    elif e < minw * t:
        plateau, reason = None, f"幅が損傷層の {e / t:.0%} で、{minw:.0%} 未満のため、プラトーなし"
    else:
        plateau, reason = (0.0, e), ""
    return AutoRegions(t, truncated, plateau, reason, peak)


def indentation(damage_end_um: float, rules: dict[str, Rule]) -> dict:
    """押し込み深さの上限 2 本：既定の h ≦ t/k（Kiener 2012・Kareer 2018）と、厳しい側の h ≦ t/k'（Geng 2024 の R ＝ 3a の換算）。"""
    k = float(rules["indent_plastic_factor"].value)
    h = damage_end_um / k
    return {"h_max_um": h, "strict_um": damage_end_um / float(rules["indent_strict_factor"].value),
            "safe_um": damage_end_um / float(rules["indent_safe_divisor"].value),
            "plastic_um": k * h, "min_um": float(rules["indent_min_um"].value)}


_CITE = re.compile(r"\b([A-Z][A-Za-zÀ-ɏ'\-]+)(?: et al\.)?,? ((?:19|20)\d\d)\b")


def cite_parts(source: str) -> list[tuple[str, str]]:
    """出典の文字列の中の（著者, 年）。「Kiener et al. 2012, J. Mater. Res. …／Kareer et al. 2018, …」→ 2 件。"""
    out: list[tuple[str, str]] = []
    for m in _CITE.finditer(source or ""):
        if (m.group(1), m.group(2)) not in out:
            out.append((m.group(1), m.group(2)))
    return out


def short_cite(source: str) -> str:
    """画面の線の名前に添える短い出典（「Kiener 2012・Kareer 2018」）。著者と年が読めなければ文字列のまま。"""
    parts = cite_parts(source)
    return "・".join(f"{a} {y}" for a, y in parts) if parts else (source or "").strip()


def _cite_en(source: str) -> str:
    parts = cite_parts(source)
    if parts:
        return "; ".join(f"{a} et al. {y}" for a, y in parts)
    return source.strip() if (source or "").strip() else "provisional value without a source"


def pie_methods_text(damage_end_um: float, rules: dict[str, Rule], limit_um: float | None = None) -> str:
    """分析の書き出しの methods.txt：損傷層の端 t と、押し込み深さの上限 2 本（論文用の英文）＋その出典（入れた文字のまま）。
    limit_um は押し込みの塑性域の帯を手で動かしたときの端（無ければ t）。"""
    k, ks = rules["indent_plastic_factor"], rules["indent_strict_factor"]
    kv, ksv = float(k.value), float(ks.value)
    lim = damage_end_um if limit_um is None else float(limit_um)
    sym = "t" if limit_um is None else "L"
    if rules["damage_edge_mode"].value == "peak":
        edge = "taken at the depth of the damage peak"
    else:
        edge = f"where the SRIM vacancy profile falls to {float(rules['damage_edge_fraction'].value) * 100:g} % of its peak"
    text = f"The damaged layer was taken to end at t = {damage_end_um:.2f} µm ({edge})."
    if limit_um is not None:
        text += f" The plastic zone of the indents was limited to L = {lim:.2f} µm (set by the user)."
    within = "the damaged layer" if limit_um is None else "L"
    text += (f" For nanoindentation, the indentation depth was limited to h ≤ {sym}/{kv:g} = {lim / kv:.2f} µm, so that a "
             f"plastic zone taken as {kv:g}h stays within {within} ({_cite_en(k.source)}).")
    if ks.source == load_rules()["indent_strict_factor"].source and ks.source:
        text += (f" A stricter limit, h ≤ {sym}/{ksv:g} = {lim / ksv:.2f} µm, follows from the hemispherical plastic zone of "
                 f"radius R = 3a used by Geng et al. (2024), with a = h/tan 19.7° for a Berkovich indenter "
                 f"(R ≈ {ksv:g}h; conversion by SRIM Studio).")
    else:
        text += (f" A stricter limit, h ≤ {sym}/{ksv:g} = {lim / ksv:.2f} µm, assumes a plastic zone of {ksv:g}h "
                 f"({_cite_en(ks.source)}).")
    srcs = [f"- h ≤ {sym}/{kv:g}: {k.source or '出典なし（仮の既定値）'}",
            f"- h ≤ {sym}/{ksv:g}: {ks.source or '出典なし（仮の既定値）'}"]
    return text + "\n\nSources of the indentation limits (as entered):\n" + "\n".join(srcs)


def pillar(p: Profile, damage_end_um: float, rules: dict[str, Rule]) -> dict:
    # 高さはプロファイルの深さまで（default_regions の範囲と同じ clamp。直径・比もこの高さから）
    height = min(damage_end_um * float(rules["pillar_height_fraction"].value), float(p.hi_um[-1]))
    diameter = height / float(rules["pillar_aspect"].value)
    y = dpa_per_fluence(p)
    # 高さ内のビン（0〜高さ）の dpa の最大÷最小
    inside = p.lo_um < height - 1e-9
    inside[0] = True
    ratio = _ratio(float(y[inside].max()), float(y[inside].min()))
    uniform = _uniform_height(p, y, float(rules["pillar_uniform_ratio_max"].value))
    warnings = []
    dmin = float(rules["pillar_min_diameter_um"].value)
    if diameter < dmin:
        warnings.append(f"直径 {diameter * 1000:.0f} nm が {dmin * 1000:.0f} nm 未満です。断面ピラーか押し込みを検討してください")
    warn_ratio = float(rules["pillar_uniform_ratio_max"].value)
    if ratio > warn_ratio:
        label = "無限大" if math.isinf(ratio) else f"{ratio:.1f}"
        warnings.append(f"ピラーの高さ内で dpa の最大÷最小が {label} で、{warn_ratio:g} を超えています"
                        f"（損傷量が一様なのは表面から {uniform * 1000:.0f} nm まで）。断面ピラーを検討してください")
    return {"height_um": height, "diameter_um": diameter, "dpa_ratio": ratio, "uniform_height_um": uniform,
            "warnings": warnings}


def _ratio(big: float, small: float) -> float:
    if small == 0:
        return 1.0 if big == 0 else math.inf
    return big / small


def _uniform_height(p: Profile, y: np.ndarray, thr: float) -> float:
    """表面から数えて、最大÷最小が thr 以下に収まる最大の高さ（ビンの上端）。先頭のビンで超えれば 0。"""
    best = 0.0
    for i in range(len(y)):
        if _ratio(float(y[: i + 1].max()), float(y[: i + 1].min())) > thr:
            break
        best = float(p.hi_um[i])
    return best


def default_regions(p: Profile, rules: dict[str, Rule], mean_range_um: float) -> list[Region]:
    a = auto_regions(p, rules, mean_range_um)
    if a.damage_end_um is None:
        return []
    t, end = a.damage_end_um, float(p.hi_um[-1])
    spans = [("damage_layer", (0.0, t)), ("plateau", a.plateau), ("peak", a.peak),
             ("indent", (0.0, min(indentation(t, rules)["plastic_um"], end))),
             ("pillar", (0.0, min(pillar(p, t, rules)["height_um"], end)))]
    return [Region(k, k, KIND_JA[k], s[0], s[1]) for k, s in spans if s is not None]


def new_custom_region(p: Profile, rules: dict[str, Rule], existing: list[Region]) -> Region:
    a = auto_regions(p, rules, float(p.hi_um[-1]))
    t = a.damage_end_um if a.damage_end_um is not None else float(p.hi_um[-1])
    used = {r.id for r in existing}
    n = 1
    while f"custom-{n}" in used:
        n += 1
    return Region(f"custom-{n}", "custom", f"{KIND_JA['custom']} {n}", t / 4, t / 2, manual=True)


def region_stats(p: Profile, phi: float, r: Region, rules: dict[str, Rule]) -> dict:
    d = dpa(p, phi)
    c, at = implanted(p, phi)
    out = {"dpa": region_mean(p, d, r.from_um, r.to_um),
           "atoms_cm3": region_mean(p, c, r.from_um, r.to_um),
           "at_pct": region_mean(p, at, r.from_um, r.to_um)}
    if r.kind == "indent":
        k = float(rules["indent_plastic_factor"].value)
        rad = float(np.clip(max(r.from_um, r.to_um), 0.0, p.hi_um[-1]))   # region_mean と同じく入れ替え・clamp
        out["dpa_simple"] = region_mean(p, d, 0.0, rad / k)
        if rules["plastic_mean_method"].value == "hemisphere":
            out["dpa"] = hemisphere_mean(p, d, rad)
    return out


def nice_ticks(vmax: float) -> tuple[float, list[float]]:
    """(軸の上端, 目盛り)。目盛りは 0 から等間隔で 2〜5 個、上端 ≥ vmax。"""
    if not (vmax > 0) or not math.isfinite(vmax):
        return 1.0, [0.0, 0.5, 1.0]
    best = None
    e0 = math.floor(math.log10(vmax))
    for e in range(e0 - 2, e0 + 2):
        for m in (1, 2, 2.5, 5):
            step = m * 10.0 ** e
            n = math.ceil(vmax / step - 1e-9)
            if n * step < vmax:
                n += 1
            if not 1 <= n <= 4:
                continue
            key = (round(n * step / vmax, 9), step)
            if best is None or key < best[0]:
                best = (key, step, n)
    _, step, n = best
    ticks = [float(f"{i * step:.12g}") for i in range(n + 1)]
    return ticks[-1], ticks
