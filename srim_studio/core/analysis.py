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

from srim_studio import i18n

from .trimin import Layer, TargetAtom

N_A = 6.02214076e23
KINDS = ("damage_layer", "plateau", "peak", "custom", "indent", "pillar")
KIND_KEY = {k: f"analysis.rule.region.{k}" for k in KINDS}   # 深さの範囲の種類の名前の辞書のキー
RULES_PATH = Path(__file__).parent / "data" / "analysis_rules.json"


def region_name(kind: str) -> str:
    """深さの範囲の種類の名前（損傷層の全体・プラトー・ピーク・任意・押し込みの塑性域・マイクロピラー）。"""
    return i18n.t(KIND_KEY[kind]) if kind in KIND_KEY else kind


# ---- きまり（既定値） ----------------------------------------------------
@dataclass(frozen=True)
class Rule:
    key: str
    value: float | str
    unit: str
    label: str
    source: str
    provisional: bool


def load_rules(path: Path | None = None) -> dict[str, Rule]:
    """きまりの既定値。名前・単位の語・出典は今の言語の辞書（analysis.ruledata.<key>.*）から。
    読んだ結果はファイルの更新時刻と言語ごとに覚えておき、呼ぶたびに新しい dict で返す（Rule は不変）。"""
    p = Path(path or RULES_PATH).resolve()
    return dict(_load_rules(str(p), p.stat().st_mtime_ns, i18n.current()))


def _rule_text(key: str, part: str, default: str) -> str:
    k = f"analysis.ruledata.{key}.{part}"
    return i18n.t(k) if k in i18n.catalog("ja") else default


@lru_cache(maxsize=8)
def _load_rules(path: str, _mtime_ns: int, _lang: str) -> dict[str, Rule]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {k: Rule(k, v["value"], _rule_text(k, "unit", v.get("unit", "")), _rule_text(k, "label", k),
                    _rule_text(k, "source", ""), bool(v["provisional"]))
            for k, v in data.items()}


# 前の版の既定の出典（決めた人・日付・調査の番号が入っていた。ja は 0.1.0〜0.1.7 の文）。この文を保存した作業も既定として読む
OLD_DEFAULT_SOURCES: dict[str, tuple[str, ...]] = {
    "damage_edge_fraction": (
        "文献に根拠なし。「分布の終わり」を数値にしたツールの約束（調査 CS01 §0）",   # i18n: keep 旧い保存データの既定の出典
        "No basis in the literature. A tool convention that turns “the end of the distribution” into a number (investigation CS01 §0)",
        "문헌 근거 없음. ‘분포의 끝’을 수치로 나타내기 위해 이 도구에서 정한 규칙(문헌 검토 CS01 §0)",
        "无文献依据。这是将“分布的末端”数值化的本应用约定（调查 CS01 §0）"),   # i18n: keep 旧い保存データの既定の出典
    "beam_power_warn_W_cm2": (
        "研究室ではほとんど考えないので既定は無し（本人 2026-12-12）。値は設定の「ビームの出力密度の目安」で入れる",   # i18n: keep 旧い保存データの既定の出典
        "None by default, because the app author’s lab hardly considers it (decided 2026-12-12). "
        "Enter the value in Settings under “Beam power density guideline (optional)”",
        "제작자의 연구실에서는 거의 고려하지 않으므로 기본값은 없음(제작자 본인 결정, 2026-12-12). "
        "값은 설정의 ‘빔 출력 밀도의 기준값’에서 입력",
        "开发者所在课题组几乎不考虑该值，因此默认不设（开发者本人决定，2026-12-12）。值在设置的“束流功率密度的参考值”中填写"),   # i18n: keep 旧い保存データの既定の出典
}


def is_default_source(key: str, source: str) -> bool:
    """出典が同梱の既定の文か（どの言語の文でも、前の版の文でも。作業ファイルを別の言語で開いても判定が変わらない）。"""
    k = f"analysis.ruledata.{key}.source"
    return bool(source) and (source in OLD_DEFAULT_SOURCES.get(key, ())
                             or any(i18n.catalog(lang).get(k) == source for lang in i18n.LANGUAGES))


def rule_source_text(rule: Rule, lang: str) -> str:
    """書き出す出典。同梱の既定の文（どの言語の文でも）は lang の既定の文、利用者が入れた出典はそのまま。"""
    if is_default_source(rule.key, rule.source):
        return i18n.t_in(lang, f"analysis.ruledata.{rule.key}.source")
    return rule.source


def rule_source_lines(rules: dict[str, Rule], lang: str) -> list[str]:
    """引用リストに書く「きまりの名前: 出典」の行（lang の言語）。出典があり、仮の既定値でないきまりだけ。"""
    names = i18n.catalog(lang)
    return [f"{names.get(f'analysis.ruledata.{r.key}.label', r.label)}: {rule_source_text(r, lang)}"
            for r in rules.values() if r.source and not r.provisional]


def with_overrides(rules: dict[str, Rule], overrides: dict[str, dict]) -> dict[str, Rule]:
    """保存した変更を重ねる。出典が前の版の既定の文なら今の既定の文にし、値も既定のままなら既定のきまりに戻す。"""
    out = dict(rules)
    for k, o in overrides.items():
        if k not in rules:
            raise KeyError(k)
        src = o.get("source") or ""
        if src in OLD_DEFAULT_SOURCES.get(k, ()):
            if o["value"] == rules[k].value:
                continue
            src = rules[k].source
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
        return i18n.t("analysis.err.no_rule")
    if value is None and base[key].value is None:      # 既定で無しのきまり（出力密度の目安）は、無しのままでよい
        return None
    if key in ENUM_RULES:
        if not isinstance(value, str) or value not in ENUM_RULES[key]:
            items = i18n.t("analysis.rule.err.enum_sep").join(i18n.t("analysis.rule.err.enum_item", value=v)
                                                               for v in ENUM_RULES[key])
            return i18n.t("analysis.rule.err.enum", values=items)
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return i18n.t("analysis.rule.err.number")
    if not value > 0:
        return i18n.t("analysis.rule.err.positive")
    if key in _ODD_BINS + _INT_BINS:
        if value != int(value):
            return i18n.t("analysis.rule.err.integer")
        if key in _ODD_BINS and int(value) % 2 == 0:
            return i18n.t("analysis.rule.err.odd")
    if key == "damage_edge_fraction" and value >= 1:
        return i18n.t("analysis.rule.err.below_one")
    if key in _AT_MOST_ONE and value > 1:
        return i18n.t("analysis.rule.err.at_most_one")
    if key == "plateau_factor" and value < 1:
        return i18n.t("analysis.rule.err.at_least_one")
    if key == "pillar_uniform_ratio_max" and value < 1:
        return i18n.t("analysis.rule.err.at_least_one")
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
        return AutoRegions(None, False, None, i18n.t("analysis.rule.no_vacancy"), None)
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
        plateau, reason = None, i18n.t("analysis.rule.plateau.near_surface")
    elif e < minw * t:
        plateau, reason = None, i18n.t("analysis.rule.plateau.too_narrow", width=f"{e / t:.0%}", min=f"{minw:.0%}")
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
    return i18n.t("analysis.rule.cite_sep").join(f"{a} {y}" for a, y in parts) if parts else (source or "").strip()


def _is_default_value(rule: Rule) -> bool:
    return rule.value == load_rules()[rule.key].value


def _cite_en(rule: Rule) -> str:
    """本文の括弧に入れる短い出典。出典が無ければ、既定のままか利用者が入れた値かを書き分ける。"""
    source = _methods_source(rule)
    parts = cite_parts(source)
    if parts:
        return "; ".join(f"{a} et al. {y}" for a, y in parts)
    return source.strip() or ("provisional value without a source" if _is_default_value(rule) else f"value {USER_RULE_EN}")


NO_RULE_SOURCE_EN = "no source (provisional default)"      # methods.txt（どの言語でも英語）。値が同梱の既定のとき
USER_RULE_EN = "entered by the user, no source given"      # 同。利用者が値を変えて、出典を入れていないとき
_GRADE_EN = re.compile(r" \(verification [ABC]\)|, verification [ABC](?=\))")      # こちらの確度の印


def _methods_source(rule: Rule) -> str:
    """methods.txt に書く出典。同梱の既定の文は画面の言語に関係なく英語で、確度の印（論文の読者に通じない）は外す。
    利用者が入れた出典はそのまま。"""
    text = rule_source_text(rule, "en")
    return _GRADE_EN.sub("", text) if is_default_source(rule.key, rule.source) else text


def _methods_source_line(rule: Rule) -> str:
    """出典の欄の 1 行分。出典が無ければ、値が同梱の既定のままか利用者が入れたものかを書き分ける。"""
    return _methods_source(rule) or (NO_RULE_SOURCE_EN if _is_default_value(rule) else USER_RULE_EN)


def pie_methods_text(damage_end_um: float, rules: dict[str, Rule], limit_um: float | None = None) -> str:
    """分析の書き出しの methods.txt：損傷層の端 t と、押し込み深さの上限 2 本（論文用の英文）＋その出典。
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
             f"plastic zone taken as {kv:g}h stays within {within} ({_cite_en(k)}).")
    if is_default_source("indent_strict_factor", ks.source):
        text += (f" A stricter limit, h ≤ {sym}/{ksv:g} = {lim / ksv:.2f} µm, follows from the hemispherical plastic zone of "
                 f"radius R = 3a used by Geng et al. (2024), with a = h/tan 19.7° for a Berkovich indenter "
                 f"(R ≈ {ksv:g}h; conversion by SRIM Studio).")
    else:
        text += (f" A stricter limit, h ≤ {sym}/{ksv:g} = {lim / ksv:.2f} µm, assumes a plastic zone of {ksv:g}h "
                 f"({_cite_en(ks)}).")
    srcs = [f"- h ≤ {sym}/{kv:g}: {_methods_source_line(k)}",
            f"- h ≤ {sym}/{ksv:g}: {_methods_source_line(ks)}"]
    return text + "\n\nSources of the indentation limits:\n" + "\n".join(srcs)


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
        warnings.append(i18n.t("analysis.rule.pillar.too_thin", d=f"{diameter * 1000:.0f}", min=f"{dmin * 1000:.0f}"))
    warn_ratio = float(rules["pillar_uniform_ratio_max"].value)
    if ratio > warn_ratio:
        label = i18n.t("analysis.pillar.infinite") if math.isinf(ratio) else f"{ratio:.1f}"
        warnings.append(i18n.t("analysis.rule.pillar.non_uniform", ratio=label, max=f"{warn_ratio:g}",
                               uniform=f"{uniform * 1000:.0f}"))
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
    return [Region(k, k, region_name(k), s[0], s[1]) for k, s in spans if s is not None]


def new_custom_region(p: Profile, rules: dict[str, Rule], existing: list[Region]) -> Region:
    a = auto_regions(p, rules, float(p.hi_um[-1]))
    t = a.damage_end_um if a.damage_end_um is not None else float(p.hi_um[-1])
    used = {r.id for r in existing}
    n = 1
    while f"custom-{n}" in used:
        n += 1
    # 名前は分析の状態に保存される（足した時の言語の名前。シーケンスの「グループ N」と同じ扱い）
    return Region(f"custom-{n}", "custom", i18n.t("analysis.rule.custom_n", n=n), t / 4, t / 2, manual=True)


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
