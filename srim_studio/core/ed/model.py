"""E_d 文献データベースの型・読み込み・検索。"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, fields, replace
from functools import reduce
from math import gcd
from pathlib import Path

from srim_studio.core.elements import parse_formula

DATA_DIR = Path(__file__).parent / "data"
RECORD_FILES = ("konobeyev2017_table4.json", "zinkle1997_table3.json", "literature2026_ed.json")


@dataclass(frozen=True)
class Source:
    id: str
    authors: str
    year: int
    title: str
    journal: str
    doi: str
    citations: int | None = None
    citations_date: str | None = None
    url: str = ""
    isbn: str = ""  # 書籍。DOI が無い出典は isbn か doc_id（製品資料・予稿の番号）で特定する
    doc_id: str = ""


@dataclass(frozen=True)
class EdRecord:
    id: str
    element: str
    value_eV: float
    uncertainty_eV: float | None
    host_kind: str  # "element" | "compound" | "generic"
    host_formula: str | None
    method: str  # "experiment" | "calculation" | "evaluated"
    method_detail: str
    orientation: str  # "resolved" | "averaged" | "minimum" | "unknown"
    temperature_K: float | None
    source_id: str
    locator: str
    note: str
    added_by: str
    added_on: str
    # 確度（原文をどこまで確かめたか）"A"/"B"/"C"。recommendable=False は候補一覧にだけ出し、自動推薦に使わない
    verification: str = ""
    recommendable: bool = True
    grade_override: str = ""  # 手でおすすめ度を決めるとき（理由は grade_override_reason）
    grade_override_reason: str = ""
    grade: str = ""  # 読み込み時に core/grades.py の規則で決める
    grade_reason_ja: str = ""
    # 孫引きの経路（source_id は原典。値を最初に見つけた二次文献とその場所をここに残す）
    via_source_id: str = ""
    via_locator: str = ""
    needs_check: str = ""  # 要確認の理由（原典と食い違うなど）。空でなければおすすめ度 D・札「要確認」
    same_data_as: str = ""  # 同じ計算・測定から出た別記録の id（一致の相手に数えない）
    hidden: bool = False  # 重複などで候補一覧に出さない（記録は残す）
    # 合金の微量元素に母相の値を流用した派生の値（recommend.py の規則で選ぶときに作る。データには書かない）
    borrowed_from: str = ""  # 母相の元素の記録の id
    borrowed_host: str = ""  # 母相の元素記号


def default_cache_path() -> Path:
    from ..appdata import app_dir
    return app_dir() / "citations.json"


CITATIONS_FILE = "citations.json"  # 同梱の引用数 {doi（小文字）: {"count": n, "retrieved": "YYYY-MM-DD"}}


def _is_count(n) -> bool:
    return isinstance(n, int) and not isinstance(n, bool)


def _apply_bundle(sources: dict[str, Source], path: Path) -> None:
    """リリース時に scripts/update_citation_counts.py で取った引用数を DOI で重ねる。無ければ何もしない。"""
    try:
        bundle = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(bundle, dict):
        return
    for sid, s in sources.items():
        c = bundle.get((s.doi or "").strip().lower())
        if isinstance(c, dict) and _is_count(c.get("count")):
            sources[sid] = replace(s, citations=c["count"], citations_date=c.get("retrieved"))


def _apply_cache(sources: dict[str, Source], cache_path: Path) -> None:
    """アプリ内の「引用数を更新」の結果。同梱の値より古い取得日のものは使わない。"""
    try:
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(cache, dict):
        return
    for sid, c in cache.items():
        if sid in sources and isinstance(c, dict) and _is_count(c.get("citations")):
            cur = sources[sid].citations_date
            new = c.get("citations_date")
            if cur and (not isinstance(new, str) or new < cur):
                continue
            sources[sid] = replace(sources[sid], citations=c["citations"], citations_date=new)


def load_sources(data_dir: Path | None = None, cache_path: Path | None = None) -> dict[str, Source]:
    d = Path(data_dir) if data_dir else DATA_DIR
    src_fields = {f.name for f in fields(Source)}
    sources = {}
    for s in json.loads((d / "sources.json").read_text(encoding="utf-8")):
        sources[s["id"]] = Source(**{k: v for k, v in s.items() if k in src_fields})
    _apply_bundle(sources, d / CITATIONS_FILE)
    if cache_path:
        _apply_cache(sources, Path(cache_path))
    elif data_dir is None:  # 同梱データのときだけ利用者キャッシュを既定で重ねる
        _apply_cache(sources, default_cache_path())
    return sources


def load_db(data_dir: Path | None = None,
            cache_path: Path | None = None) -> tuple[list[EdRecord], dict[str, Source]]:
    d = Path(data_dir) if data_dir else DATA_DIR
    rec_fields = {f.name for f in fields(EdRecord)}
    sources = load_sources(data_dir, cache_path)
    records: list[EdRecord] = []
    for name in RECORD_FILES:
        p = d / name
        if p.exists():
            records += [EdRecord(**{k: v for k, v in legacy_keys(r).items() if k in rec_fields})
                        for r in json.loads(p.read_text(encoding="utf-8"))]
    return assign_ed_grades(records), sources


def legacy_keys(r: dict) -> dict:
    """旧版の "confidence"（確度）を "verification" に読み替える。"""
    if "confidence" in r and "verification" not in r:
        r = {**{k: v for k, v in r.items() if k != "confidence"}, "verification": r["confidence"]}
    return r


def assign_ed_grades(records: list[EdRecord]) -> list[EdRecord]:
    """同じ元素・同じ母材・同じ方位の扱いの値どうしで一致を数え、おすすめ度を付ける。"""
    from srim_studio.core.grades import GradeInput, grade_all
    by_id = {r.id: r for r in records}
    items = [GradeInput(group=(r.element, _norm_or_none(r.host_formula) if r.host_kind == "compound" else "element",
                               r.orientation),
                        source=by_id[r.same_data_as].source_id if r.same_data_as in by_id else r.source_id, value=r.value_eV, verification=r.verification, method=r.method,
                        override=r.grade_override, override_reason=r.grade_override_reason,
                        needs_check=r.needs_check) for r in records]
    return [replace(r, grade=g, grade_reason_ja=why) for r, (g, why) in zip(records, grade_all(items))]


def normalize_formula(formula: str) -> str:
    """最小整数比にして元素記号のアルファベット順に並べる。"""
    comp = parse_formula(formula)
    scaled = {k: round(v * 1000) for k, v in comp.items()}
    g = reduce(gcd, scaled.values())
    parts = []
    for el in sorted(scaled):
        n = scaled[el] // g
        parts.append(el if n == 1 else f"{el}{n}")
    return "".join(parts)


METHOD_RANK = {"evaluated": 0, "experiment": 1, "calculation": 2}


def _norm_or_none(formula: str | None) -> str | None:
    if not formula:
        return None
    try:
        return normalize_formula(formula)
    except ValueError:
        return formula


def rank_key(r: EdRecord, sources: dict[str, Source]):
    """小さいほど優先: おすすめ度（S>A>B>C）→ method → 引用数（多い）→ 年（新しい）。"""
    from srim_studio.core.grades import GRADE_RANK
    s = sources.get(r.source_id)
    return (GRADE_RANK.get(r.grade, 9), METHOD_RANK.get(r.method, 9), -((s.citations or 0) if s else 0), -(s.year if s else 0))


def search(records: list[EdRecord], sources: dict[str, Source], *, element: str | None = None,
           host: str | None = None, method: str | None = None, orientation: str | None = None,
           min_citations: int | None = None, sort: str = "citations") -> list[EdRecord]:
    host_n = _norm_or_none(host) if host else None
    out = []
    for r in records:
        if r.hidden:
            continue
        if element and r.element != element:
            continue
        if host_n and _norm_or_none(r.host_formula) != host_n:
            continue
        if method and r.method != method:
            continue
        if orientation and r.orientation != orientation:
            continue
        if min_citations is not None:
            s = sources.get(r.source_id)
            if ((s.citations or 0) if s else 0) < min_citations:
                continue
        out.append(r)
    if sort == "citations":
        out.sort(key=lambda r: (-((sources[r.source_id].citations or 0) if r.source_id in sources else 0),
                                -(sources[r.source_id].year if r.source_id in sources else 0)))
    elif sort == "year":
        out.sort(key=lambda r: -(sources[r.source_id].year if r.source_id in sources else 0))
    elif sort == "value":
        out.sort(key=lambda r: r.value_eV)
    return out
