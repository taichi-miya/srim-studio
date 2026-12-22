"""引用つき入力値の候補一覧とおすすめ。"""
from __future__ import annotations

from srim_studio import i18n
from srim_studio.core.ed.model import Source, _norm_or_none
from srim_studio.core.grades import GRADE_RANK, RECOMMENDABLE
from srim_studio.core.params.model import ParamRecord, phase_label

METHOD_RANK = {"handbook": 0, "evaluated": 0, "spec": 0, "experiment": 1, "literature_use": 2, "calculation": 2,
               "xray_calc": 2, "derived": 2, "srim_default": 3}
# 方法の名前の辞書のキー（表示は method_label()。import の時には t() しない）
METHOD_KEY = {"handbook": "cand.method.handbook", "evaluated": "cand.kind.evaluated", "experiment": "cand.kind.experiment",
              "calculation": "cand.kind.calculation", "srim_default": "material.source.srim_default", "spec": "cand.kind.spec",
              "literature_use": "cand.kind.literature_use", "xray_calc": "cand.method.xray_calc", "derived": "cand.kind.derived"}
NO_VALUE_KEY = "cand.param.no_value"


def method_label(method: str) -> str:
    """方法の名前（今の言語）。知らない方法はコードのまま。"""
    return i18n.t(METHOD_KEY[method]) if method in METHOD_KEY else method
DEFAULT_PHASE = "default_phase"


def cite_param(r: ParamRecord, sources: dict[str, Source]) -> str:
    """例: 'Anthony 2001 Vol. II, Quartz, D(meas.)'"""
    s = sources.get(r.source_id)
    if s is None:
        return f"{r.source_id} {r.locator}"
    names = [a.split(",")[0].strip() for a in s.authors.split(";")]
    first = names[0] + (f" & {names[1]}" if len(names) == 2 else "")
    return " ".join(x for x in (first, str(s.year) if s.year else "", r.locator) if x)  # 年の分からない資料は年を書かない


def _rank(i: int, r: ParamRecord, sources: dict[str, Source]):
    """標準の相 → おすすめ度（S>A>B>C>D>F）→ method → 引用数（多い）→ 年（新しい）→ ファイル順。
    相を先に見るのは、別の相の値（例 SiO2 のクリストバライト）を、おすすめ度が高いだけで選ばないため。"""
    s = sources.get(r.source_id)
    return (DEFAULT_PHASE not in r.note, GRADE_RANK.get(r.grade, 9), METHOD_RANK.get(r.method, 9),
            -((s.citations or 0) if s else 0), -(s.year if s else 0), i)


def candidates(param: str, *, formula: str | None = None, element: str | None = None,
               records: list[ParamRecord], sources: dict[str, Source]) -> list[ParamRecord]:
    host = _norm_or_none(formula) if formula else None
    hits = [(i, r) for i, r in enumerate(records)
            if r.param == param and not r.hidden
            and (host is None or _norm_or_none(r.host_formula) == host)
            and (element is None or r.element == element)]
    hits.sort(key=lambda t: _rank(*t, sources))
    return [r for _, r in hits]


def recommend_param(param: str, *, formula: str | None = None, element: str | None = None,
                    records: list[ParamRecord], sources: dict[str, Source]) -> tuple[ParamRecord | None, str]:
    allc = candidates(param, formula=formula, element=element, records=records, sources=sources)
    c = [r for r in allc if r.grade in RECOMMENDABLE]  # おすすめ度 D・F は候補に出すが、おすすめにしない
    if not c:
        return None, i18n.t(NO_VALUE_KEY) if not allc else i18n.tn("cand.param.no_value_df", len(allc))
    r = c[0]
    ph = phase_label(r)
    key = "cand.param.chose" + ("_std" if DEFAULT_PHASE in r.note else "") + ("_phase" if ph else "")
    more = i18n.tn("cand.param.more", len(allc) - 1) if len(allc) > 1 else ""
    kw = {"phase": ph} if ph else {}
    return r, i18n.t(key, grade=r.grade, method=method_label(r.method), cite=cite_param(r, sources), **kw) + more
