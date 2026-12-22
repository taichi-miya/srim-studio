"""出典つきの注意書き（Qt 非依存）。Full cascade の空孔数から出す dpa と、文献の値に幅がある E_d。

指導教員のコメント（2026-12-15）：dpa を比べる目的なら K-P quick、W などの E_d には議論がある、を出典つきで書く。
画面の文は辞書（cautions.*）から今の言語で作る。論文用の英文（FC_DPA_EN。methods.txt は画面の言語に関係なく英語）は
そのまま残し、画面の英文はこれと同じ意味にそろえる。
"""
from __future__ import annotations

from srim_studio import i18n

from .ed.model import EdRecord, Source

FULL_CASCADE_CODES = (2, 5, 7)     # TRIM.IN の計算モードのうち、反跳原子まで追うもの

FC_MODE_KEY = "cautions.fc_mode"   # 計算を作るとき（モードを選んだところ）
FC_DPA_KEY = "cautions.fc_dpa"     # Full cascade の結果から dpa を出すとき（分析）

FC_DPA_EN = ("Caution: the damage was calculated with the full-cascade option of SRIM, and the dpa values derived "
             "from its vacancy output (VACANCY.txt) are known to overestimate vacancy production "
             "(Agarwal et al., Nucl. Instrum. Methods Phys. Res. B 503 (2021) 11-29; Lin et al., Curr. Opin. "
             "Solid State Mater. Sci. 27 (2023) 101120). For dpa comparisons, the quick Kinchin-Pease option is "
             "recommended (Stoller et al., Nucl. Instrum. Methods Phys. Res. B 310 (2013) 75-80).")

ED_SPREAD_RATIO = 1.5    # 元素の平均値の最大÷最小がこれ以上なら「幅がある」と書く（2026-12-15 で W と Fe）


def is_full_cascade(calc: int) -> bool:
    return int(calc) in FULL_CASCADE_CODES


def fc_mode_text() -> str:
    """Full cascade を選んだときの出典つきの注意（今の言語）。"""
    return i18n.t(FC_MODE_KEY)


def dpa_caution(calc: int) -> str:
    """Full cascade の dpa の注意（画面と Excel のブックの注記。今の言語）。"""
    return i18n.t(FC_DPA_KEY) if is_full_cascade(calc) else ""


def dpa_caution_ja(calc: int) -> str:
    """同じ注意の日本語の文。"""
    return i18n.t_in("ja", FC_DPA_KEY) if is_full_cascade(calc) else ""


def dpa_caution_en(calc: int) -> str:
    return FC_DPA_EN if is_full_cascade(calc) else ""


def _first_author(src: Source | None) -> str:
    if src is None or not src.authors:
        return ""
    return src.authors.split(";")[0].split(",")[0].strip()


def _cites(recs: list[EdRecord], sources: dict[str, Source]) -> str:
    seen, out = set(), []
    for r in sorted(recs, key=lambda r: (sources[r.source_id].year if r.source_id in sources else 0, r.source_id)):
        src = sources.get(r.source_id)
        name = _first_author(src)
        if not name or r.source_id in seen:
            continue
        seen.add(r.source_id)
        many = "," in src.authors or ";" in src.authors     # 団体名（ASTM International など）には「ら」を付けない
        if not src.year:
            out.append(name)
        else:
            out.append(i18n.t("cautions.et_al", name=name, year=src.year) if many else f"{name} {src.year}")
    return i18n.t("cautions.cite_sep").join(out)


def _g(x: float) -> str:
    return f"{x:g}"


def ed_spread(element: str, records: list[EdRecord], sources: dict[str, Source],
              ratio: float = ED_SPREAD_RATIO) -> str:
    """元素そのものの E_d の平均値（向きで平均した計算・評価値・実験）の幅が ratio 倍以上なら、出典つきの注意（今の言語）。"""
    mine = [r for r in records if r.element == element and r.host_kind == "element" and not r.hidden
            and not r.borrowed_from]
    avg = [r for r in mine if r.orientation == "averaged" and r.value_eV]
    if len(avg) < 2:
        return ""
    lo, hi = min(r.value_eV for r in avg), max(r.value_eV for r in avg)
    if hi / lo < ratio:
        return ""
    kw = {"element": element, "lo": _g(lo), "hi": _g(hi), "cites": _cites(avg, sources)}
    low = [r for r in mine if r.method == "experiment" and r.orientation in ("resolved", "minimum") and r.value_eV]
    if not low:
        return i18n.t("cautions.ed_spread", **kw)
    a, b = min(r.value_eV for r in low), max(r.value_eV for r in low)
    span = _g(a) if a == b else i18n.t("cautions.range", lo=_g(a), hi=_g(b))
    return i18n.t("cautions.ed_spread_low", span=span, low_cites=_cites(low, sources), **kw)
