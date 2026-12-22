"""組成から E_d の既定値を元素ごとに推薦する。"""
from __future__ import annotations

from dataclasses import dataclass, replace

from srim_studio import i18n

from srim_studio.core.ed.model import EdRecord, Source, _norm_or_none, rank_key
from srim_studio.core.elements import parse_formula
from srim_studio.core.grades import GRADE_RANK, RECOMMENDABLE
from srim_studio.core.messages import coded
from srim_studio.core.sources import trace_suffix

# 合金の微量元素（本人決定 2026-12-11）：その元素の E_d の記録が無く、at% がこれ以下なら、母相（いちばん多い元素）の
# おすすめの値を流用する。おすすめ度は C まで。主成分には使わない。0 にすると使わない（Config.ed_trace_max_at_pct）
TRACE_MAX_AT_PCT = 1.0
TRACE_GRADE_CAP = "C"
TRACE_TAG_KEY = "cand.trace.tag"
TRACE_NOTE_KEY = "cand.trace.note"


def trace_tag() -> str:
    """派生の値の札（今の言語）。"""
    return i18n.t(TRACE_TAG_KEY)


def trace_note() -> str:
    """流用のきまりの一言（今の言語）。"""
    return i18n.t(TRACE_NOTE_KEY)


def trace_label_suffix(host: str) -> str:
    """材料に書く出典の文字列の末尾（保存の印。旧い版と同じ形。途中の形も sources.split_trace で読む）。"""
    return trace_suffix(host)


def borrow_host_record(el: str, host_rec: EdRecord, at_pct: float, threshold: float) -> EdRecord:
    """母相の記録から、微量元素 el の派生の値を作る（数値は写さず、選ぶたびに母相の記録から作る）。"""
    grade = host_rec.grade if GRADE_RANK.get(host_rec.grade, 9) >= GRADE_RANK[TRACE_GRADE_CAP] else TRACE_GRADE_CAP
    return replace(host_rec, id=f"trace.{el}.from.{host_rec.id}", element=el, recommendable=True, hidden=False,
                   note=i18n.t("cand.trace.record_note", note=trace_note(), el=el, at=f"{at_pct:.3g}",
                               threshold=f"{threshold:g}", host=host_rec.element, record=host_rec.id),
                   grade=grade,
                   grade_reason=coded("cand.trace.grade_reason", note=coded(TRACE_NOTE_KEY), host=host_rec.element,
                                      grade=host_rec.grade, el=el, cap=TRACE_GRADE_CAP),
                   grade_override="", grade_override_reason="", same_data_as="",
                   borrowed_from=host_rec.id, borrowed_host=host_rec.element)

ANIONS = frozenset("H B C N O F P S Cl Se Br I".split())
# 優先順（先頭ほど強い）
_FAMILY_ORDER = [("F", "fluoride"), ("O", "oxide"), ("Cl", "chloride"), ("N", "nitride"), ("Br", "bromide"),
                 ("S", "sulfide"), ("I", "iodide"), ("C", "carbide"), ("Se", "selenide"),
                 ("P", "phosphide"), ("B", "boride"), ("H", "hydride")]
FAMILY_KEY = {name: f"cand.family.{name}" for _, name in _FAMILY_ORDER}   # 表示は family_label()


def family_label(family: str) -> str:
    return i18n.t(FAMILY_KEY[family]) if family in FAMILY_KEY else family


@dataclass
class Classification:
    kind: str  # "element" | "alloy" | "compound"
    family: str | None

    @property
    def label(self) -> str:
        """分類の名前（今の言語）。"""
        if self.kind == "compound":
            return i18n.t("cand.class.compound", family=family_label(self.family or ""))
        return i18n.t(f"cand.class.{self.kind}")


def classify(composition: dict[str, float]) -> Classification:
    if len(composition) == 1:
        return Classification("element", None)
    total = sum(composition.values())
    anion = sum(v for k, v in composition.items() if k in ANIONS)
    if total <= 0 or anion / total < 0.2:
        return Classification("alloy", None)
    family = next(name for sym, name in _FAMILY_ORDER if sym in composition)
    return Classification("compound", family)


@dataclass
class Recommendation:
    element: str
    record: EdRecord | None
    tier: str  # "srim_usage" | "material" | "family" | "element" | "none"
    reason: str  # 今の言語の文（表示だけ。保存しない）
    usage_id: str = ""  # tier が srim_usage のとき、値の組（SrimUsage）の id


_CITE_KINDS = ("evaluated", "experiment", "calculation", "srim_usage")


def _cite_who(r: EdRecord, sources: dict[str, Source]) -> str:
    """理由に書く短い出典（例「Zinkle & Kinoshita 1997」）。"""
    s = sources.get(r.source_id)
    first = s.authors.split(";")[0].split(",")[0].strip() if s else r.source_id
    if s and ";" in s.authors:
        if s.authors.count(";") == 1:
            first += " & " + s.authors.split(";")[1].split(",")[0].strip()
    return f"{first} {s.year if s else ''}"


def _cite(r: EdRecord, sources: dict[str, Source]) -> str:
    who, _, year = _cite_who(r, sources).rpartition(" ")
    kind = i18n.t(f"cand.kind.{r.method}") if r.method in _CITE_KINDS else r.method
    return i18n.t("cand.rec.cite", who=who, year=year, locator=r.locator, kind=kind)


def _family_of(r: EdRecord) -> str | None:
    if r.host_kind != "compound" or not r.host_formula:
        return None
    try:
        c = classify(parse_formula(r.host_formula))
    except ValueError:
        return None
    return c.family if c.kind == "compound" else None


def _pick(cands: list[EdRecord], sources: dict[str, Source], target_elems: set[str]) -> EdRecord | None:
    """method → 引用数 → 年 → ホストとの共通元素数（多い）→ ファイル順。"""
    if not cands:
        return None

    def shared(r: EdRecord) -> int:
        if not r.host_formula:
            return 0
        try:
            return len(set(parse_formula(r.host_formula)) & target_elems)
        except ValueError:
            return 0

    # min は先頭優先なので、同点はファイル順になる
    return min(cands, key=lambda r: rank_key(r, sources) + (-shared(r),))


def recommend(composition: dict[str, float], records: list[EdRecord], sources: dict[str, Source],
              policy: str = "auto", usages: list | None = None,
              tol_at_pct: float | None = None, trace_max_at_pct: float | None = None) -> list[Recommendation]:
    """usages（SRIM 使用例、R37）に組成が合うものがあれば、その論文の値の組を最初におすすめする（policy に関係なく）。
    合金の微量元素で値が無いものは、最後に母相のおすすめの値を流用する（_borrow_for_trace）。"""
    from srim_studio.core.ed.srim_usage import (DEFAULT_TOL_AT_PCT, fallback_note, first_eligible, match_usage,
                                                usage_ed_records, usage_reason)
    used, note = {}, ""
    hits = match_usage(composition, usages or [], sources, DEFAULT_TOL_AT_PCT if tol_at_pct is None else tol_at_pct)
    u = first_eligible(hits)    # 標的の元素の E_d を書いた論文だけ（書いていない使用例は候補に並べるだけ）
    if u is not None:
        recs = {r.element: r for r in usage_ed_records(u) if r.grade in RECOMMENDABLE and r.element in composition}
        if recs:
            used = {el: Recommendation(el, r, "srim_usage", usage_reason(u, _cite(r, sources), composition), u.id)
                    for el, r in recs.items()}
            note = fallback_note(u, _cite_who(next(iter(recs.values())), sources))
    cls = classify(composition)
    target_norm = _norm_or_none("".join(f"{k}{v:g}" for k, v in composition.items()))
    target_elems = set(composition)
    out: list[Recommendation] = []
    for el in composition:
        if el in used:
            out.append(used[el])
            continue
        # 候補専用の記録と、おすすめ度 D・F の記録は推薦に使わない
        mine = [r for r in records if r.element == el and r.recommendable and not r.hidden and r.grade in RECOMMENDABLE]
        elemental = [r for r in mine if r.host_kind in ("element", "generic")]
        material = [r for r in mine if r.host_kind == "compound" and _norm_or_none(r.host_formula) == target_norm]
        family = [r for r in mine if cls.family and _family_of(r) == cls.family]

        def mk(r, tier, reason):
            return Recommendation(el, r, tier, reason)

        if cls.kind != "compound":
            steps = [("element", elemental)]
        elif policy == "element_only":
            steps = [("element", elemental), ("family", family)]
        else:
            steps = [("material", material), ("family", family), ("element", elemental)]
        rec = None
        for tier, cands in steps:
            r = _pick(cands, sources, target_elems)
            if r is None:
                continue
            if tier == "material":
                reason = i18n.t("cand.rec.material", host=r.host_formula, cite=_cite(r, sources))
            elif tier == "family":
                reason = i18n.t("cand.rec.family", family=family_label(cls.family))
            else:
                reason = i18n.t("cand.rec.element", cite=_cite(r, sources))
            rec = mk(r, tier, reason + note)
            break
        out.append(rec or mk(None, "none", i18n.t("cand.rec.none") + note))
    if cls.kind == "alloy":
        _borrow_for_trace(composition, out, sources, TRACE_MAX_AT_PCT if trace_max_at_pct is None else trace_max_at_pct)
    return out


def _borrow_for_trace(composition: dict[str, float], out: list[Recommendation], sources: dict[str, Source],
                      threshold: float) -> None:
    """値の無い微量元素（at% <= threshold）に、母相（いちばん多い元素。同点なら決めない）のおすすめの値を流用する。"""
    total = sum(composition.values())
    if threshold <= 0 or total <= 0:
        return
    top = max(composition.values())
    hosts = [k for k, v in composition.items() if v == top]
    if len(hosts) != 1:
        return
    host = hosts[0]
    host_rec = next((r for r in out if r.element == host), None)
    if host_rec is None or host_rec.record is None or host_rec.record.borrowed_from:
        return
    for i, r in enumerate(out):
        at = 100.0 * composition[r.element] / total
        if r.record is not None or r.element == host or at > threshold:
            continue
        d = borrow_host_record(r.element, host_rec.record, at, threshold)
        why = i18n.t("cand.trace.reason", note=trace_note(), el=r.element, at=f"{at:.3g}", host=host,
                     cite=_cite(host_rec.record, sources))
        out[i] = Recommendation(r.element, d, "trace_host", why, host_rec.usage_id)
