"""出典つきの注意書き（Qt 非依存）。Full cascade の空孔数から出す dpa と、文献の値に幅がある E_d。

指導教員のコメント（2026-12-15）：dpa を比べる目的なら K-P quick、W などの E_d には議論がある、を出典つきで書く。
"""
from __future__ import annotations

from .ed.model import EdRecord, Source

FULL_CASCADE_CODES = (2, 5, 7)     # TRIM.IN の計算モードのうち、反跳原子まで追うもの

REFS_JA = ("Stoller ら, Nucl. Instrum. Methods Phys. Res. B 310 (2013) 75；"
           "Agarwal ら, 同 503 (2021) 11；"
           "Lin ら, Curr. Opin. Solid State Mater. Sci. 27 (2023) 101120")

# 計算を作るとき（モードを選んだところ）
FC_MODE_JA = ("dpa を比べたり照射量を決めたりするのが目的なら、K-P quick を勧めます（Stoller ら 2013）。"
              "Full cascade の VACANCY.txt は、空孔数が多めに出ます（Agarwal ら 2021、Lin ら 2023）。")

# Full cascade の結果から dpa を出すとき（分析）
FC_DPA_JA = ("この dpa は Full cascade の VACANCY.txt の空孔数から出しています。この空孔数は多めに出ることが"
             "知られています（Agarwal ら 2021、Lin ら 2023）。dpa を比べたり照射量を決めたりするなら、"
             "K-P quick を勧めます（Stoller ら 2013）。")

FC_DPA_EN = ("Caution: the damage was calculated with the full-cascade option of SRIM, and the dpa values derived "
             "from its vacancy output (VACANCY.txt) are known to overestimate vacancy production "
             "(Agarwal et al., Nucl. Instrum. Methods Phys. Res. B 503 (2021) 11-29; Lin et al., Curr. Opin. "
             "Solid State Mater. Sci. 27 (2023) 101120). For dpa comparisons, the quick Kinchin-Pease option is "
             "recommended (Stoller et al., Nucl. Instrum. Methods Phys. Res. B 310 (2013) 75-80).")

ED_SPREAD_RATIO = 1.5    # 元素の平均値の最大÷最小がこれ以上なら「幅がある」と書く（2026-12-15 で W と Fe）


def is_full_cascade(calc: int) -> bool:
    return int(calc) in FULL_CASCADE_CODES


def dpa_caution_ja(calc: int) -> str:
    return FC_DPA_JA if is_full_cascade(calc) else ""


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
        out.append(f"{name}{' ら' if many else ''} {src.year}".strip() if src.year else name)
    return "、".join(out)


def _g(x: float) -> str:
    return f"{x:g}"


def ed_spread_ja(element: str, records: list[EdRecord], sources: dict[str, Source],
                 ratio: float = ED_SPREAD_RATIO) -> str:
    """元素そのものの E_d の平均値（向きで平均した計算・評価値・実験）の幅が ratio 倍以上なら、出典つきの注意。"""
    mine = [r for r in records if r.element == element and r.host_kind == "element" and not r.hidden
            and not r.borrowed_from]
    avg = [r for r in mine if r.orientation == "averaged" and r.value_eV]
    if len(avg) < 2:
        return ""
    lo, hi = min(r.value_eV for r in avg), max(r.value_eV for r in avg)
    if hi / lo < ratio:
        return ""
    text = (f"{element} の E_d は、文献によって {_g(lo)}〜{_g(hi)} eV と幅があり、まだ議論があります"
            f"（{_cites(avg, sources)}）。")
    low = [r for r in mine if r.method == "experiment" and r.orientation in ("resolved", "minimum") and r.value_eV]
    if low:
        a, b = min(r.value_eV for r in low), max(r.value_eV for r in low)
        span = _g(a) if a == b else f"{_g(a)}〜{_g(b)}"
        text += f"実験で測った結晶の向きごとのしきい値（{span} eV、{_cites(low, sources)}）とも違います。"
    return text + "論文には、使った値と出典を書いてください。"
