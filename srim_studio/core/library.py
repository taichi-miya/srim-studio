"""材料ライブラリ（R39）：分類つきの既製の材料。

library.json は組成と「密度を選ぶ手がかり（相・物質名）」だけを持ち、数値は持たない。密度・E_d・結合エネルギーは
読み込むたびに文献データ（ed/data・params/data・srim_usage）から、ふだんのおすすめの道筋で引く
（E_d は recommend()：組成の合う SRIM 使用例が先、密度は相の指定 → 使用例の密度 → recommend_param の順）。
データを直せばライブラリの値も変わる。出典のある値が無いものは「要入力」として残す（値を作らない）。
"""
from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from .ed.model import EdRecord, Source
from .ed.recommend import TRACE_MAX_AT_PCT, recommend
from .ed.srim_usage import SrimUsage, first_eligible, match_usage, usage_ed_records
from .elements import Element, FormulaError, parse_formula
from .grades import RECOMMENDABLE
from .params.model import ParamRecord, phase_key
from .params.recommend import candidates as param_candidates, cite_param, recommend_param

LIBRARY_PATH = Path(__file__).parent / "data" / "library.json"
NEEDS_INPUT = "needs_input"      # 状態のコード（表示の文は NEEDS_INPUT_LABEL）
NEEDS_INPUT_LABEL = "要入力"
NO_RECORD_ED = "SRIM default 25 eV (no record)"  # 写した材料で E_d が要入力の元素の出典欄（material_from_formula と同じ）
COMPOSITION_KINDS = ("formula", "density_host", "usage", "nominal", "missing")


@dataclass(frozen=True)
class Category:
    id: str
    label_ja: str


@dataclass(frozen=True)
class LibraryEntry:
    id: str
    name: str
    category: str
    composition: dict
    phase_ja: str = ""
    tags: tuple = ()
    aliases: tuple = ()
    density: dict = field(default_factory=dict)  # {"phase": 相の鍵, "host": 物質名, "input": True}
    notes: str = ""
    title: str = ""     # 札の 1 行目（短い名前）。name を「（」で分けず、データに持つ
    subtitle: str = ""  # 札の 2 行目


def load_library(path: Path | None = None) -> tuple[list[Category], list[LibraryEntry]]:
    d = json.loads(Path(path or LIBRARY_PATH).read_text(encoding="utf-8"))
    cats = [Category(c["id"], c["label_ja"]) for c in d["categories"]]
    entries = [LibraryEntry(e["id"], e["name"], e["category"], e["composition"], e.get("phase_ja", ""),
                            tuple(e.get("tags", ())), tuple(e.get("aliases", ())), e.get("density", {}),
                            e.get("notes", ""), e.get("title", e["name"]), e.get("subtitle", ""))
               for e in d["entries"]]
    return cats, entries


def wt_to_at_pct(values: dict, weights: dict) -> dict[str, float]:
    """wt% を at%（合計 100）にする。n_i = w_i / M_i（app/composition.to_atomic と同じ式）。"""
    n = {k: float(v) / float(weights[k]) for k, v in values.items()}
    s = sum(n.values())
    return {k: 100.0 * x / s for k, x in n.items()}


def formula_text(comp: dict[str, float]) -> str:
    """{元素: 比} を化学式の文字にする（整数比ならそのまま、そうでなければ 4 桁）。"""
    def num(v: float) -> str:
        return "" if abs(v - 1) < 1e-9 else (f"{v:g}" if abs(v - round(v)) < 1e-9 else f"{v:.4g}")
    return "".join(f"{k}{num(v)}" for k, v in comp.items())


@dataclass
class LibraryContext:
    """解決に使う文献データ一式（Backend が持っているものを渡す）。"""
    records: list[EdRecord]
    sources: dict[str, Source]
    param_records: list[ParamRecord]
    param_sources: dict[str, Source]
    usages: list[SrimUsage]
    policy: str = "element_only"
    tol_at_pct: float = 0.5
    trace_max_at_pct: float = TRACE_MAX_AT_PCT   # 合金の微量元素に母相の E_d を流用する at% の上限

    @staticmethod
    def bundled(atomdata: dict[str, Element] | None = None, cache_path: Path | None = None,
                policy: str | None = None, tol_at_pct: float | None = None) -> "LibraryContext":
        """同梱データだけで作る（cache_path を渡さなければ利用者の引用数キャッシュも重ねる）。"""
        from .config import Config
        from .ed.model import load_db
        from .ed.srim_usage import load_srim_usage
        from .params.model import load_params
        recs, srcs = load_db(cache_path=cache_path)
        precs, psrcs = load_params(atomdata=atomdata, cache_path=cache_path)
        cfg = Config()
        return LibraryContext(recs, srcs, precs, psrcs, load_srim_usage(),
                              policy or cfg.ed_policy, cfg.srim_usage_tol_at_pct if tol_at_pct is None else tol_at_pct,
                              cfg.ed_trace_max_at_pct)

    @property
    def all_sources(self) -> dict[str, Source]:
        return {**self.param_sources, **self.sources}


def _usage_cite(u: SrimUsage, sources: dict[str, Source]) -> str:
    s = sources.get(u.source_id)
    if s is None:
        return f"{u.source_id} {u.locator}".strip()
    first = s.authors.split(";")[0].split(",")[0].strip()
    return f"{first} {s.year} {u.locator}（SRIM 使用例: {u.target_name}）".strip()


def _composition(e: LibraryEntry, ctx: LibraryContext) -> dict:
    """{"status", "comp"（{元素: 比}）, "formula", "source", "basis", "note"}。"""
    c = e.composition
    kind = c.get("kind")
    out = {"status": "ok", "comp": {}, "formula": "", "source": "", "basis": "formula", "note": c.get("note", ""),
           "kind": kind}
    if kind == "formula":
        out["comp"] = parse_formula(c["formula"])
        out["formula"] = c["formula"]
        out["source"] = "化学式"
    elif kind == "density_host":
        r = next((x for x in ctx.param_records if x.id == c["record"]), None)
        if r is None or not r.host_formula:
            return {**out, "status": NEEDS_INPUT, "note": f"組成の元の記録 {c['record']} が見つかりません"}
        out["comp"] = parse_formula(r.host_formula)
        out["formula"] = r.host_formula
        out["basis"] = "at"
        out["source"] = cite_param(r, ctx.all_sources)
        out["record_id"] = r.id
    elif kind == "usage":
        u = next((x for x in ctx.usages if x.id == c["usage"]), None)
        comp = {k: v for k, v in (u.composition_at_pct if u else {}).items() if v > 0}
        if not comp:
            return {**out, "status": NEEDS_INPUT, "note": f"組成の元の SRIM 使用例 {c['usage']} に組成がありません"}
        out["comp"] = comp
        out["formula"] = formula_text({k: round(v, 4) for k, v in comp.items()})
        out["basis"] = "at"
        out["source"] = _usage_cite(u, ctx.sources) + (f"（{u.composition_basis} から at%）"
                                                     if u.composition_basis not in ("", "formula", "at") else "")
        out["usage_id"] = u.id
    elif kind == "nominal":
        at = c.get("at_pct") or {}
        if not at:
            return {**out, "status": NEEDS_INPUT, "note": "公称組成の at% がまだ入っていません（scripts/build_material_library.py）"}
        out["comp"] = {k: float(v) for k, v in at.items()}
        out["formula"] = formula_text({k: round(float(v), 4) for k, v in at.items()})
        out["basis"] = c.get("basis", "at")
        label = "分析値" if c.get("origin") == "analysed" else "公称組成"  # origin: nominal（規格・公称）/ analysed（論文の分析値）
        out["source"] = f"{label} {c.get('text', '')}".strip()
        out["origin"] = c.get("origin", "nominal")
        out["given"] = dict(c.get("values") or {})
    else:
        out["status"] = NEEDS_INPUT
    return out


def _density(e: LibraryEntry, comp: dict, ctx: LibraryContext, usage: SrimUsage | None, usage_label: str) -> dict:
    sel = dict(e.density)
    if comp.get("kind") == "density_host" and not sel and comp.get("record_id"):
        r0 = next(x for x in ctx.param_records if x.id == comp["record_id"])
        sel = {"host": r0.host_formula, "phase": phase_key(r0)}
    none = {"status": NEEDS_INPUT, "value": None, "record_id": "", "source": "", "grade": "", "phase": "",
            "temperature_K": None, "conditions": "", "reason": ""}
    if sel.get("input"):
        return {**none, "reason": "試料ごとに違うので、使う試料の値を入れてください"}
    host = sel.get("host") or comp["formula"]
    want = (sel.get("phase") or "").lower()
    usage_row = None
    if usage is not None and usage.density:
        usage_row = {**none, "status": "ok", "value": float(usage.density), "source": usage_label, "grade": "",
                     "usage_id": usage.id, "phase": "", "conditions": "SRIM 使用例の入力値",
                     "reason": f"同じ組成で SRIM 計算した論文の密度（{usage_label}）"}
    default, why0 = recommend_param("density", formula=host, records=ctx.param_records, sources=ctx.param_sources)
    if want or sel.get("host"):
        cands = param_candidates("density", formula=host, records=ctx.param_records, sources=ctx.param_sources)
        if want:
            cands = [r for r in cands if phase_key(r).lower() == want]
        ok = [r for r in cands if r.grade in RECOMMENDABLE]
        if not ok:
            why = (f"この相（{sel.get('phase')}）の候補 {len(cands)} 件はどれもおすすめ度 D・F です" if cands
                   else f"この相（{sel.get('phase') or host}）の密度は登録されていません")
            return {**none, "reason": why}
        r = ok[0]
        if usage_row is not None and default is not None and default.id == r.id:
            return usage_row     # 相の指定がふだんのおすすめと同じ相なら、論文の値の組（密度も）を先にする（R37）
        more = f"。ほかに {len(cands) - 1} 件の候補があります" if len(cands) > 1 else ""
        return _density_row(r, ctx, f"指定の相の値のうち、おすすめ度 {r.grade} のもの（{cite_param(r, ctx.all_sources)}）{more}")
    if usage_row is not None:
        return usage_row
    if default is None:
        return {**none, "reason": why0}
    return _density_row(default, ctx, why0)


def _density_row(r: ParamRecord, ctx: LibraryContext, reason: str) -> dict:
    return {"status": "ok", "value": r.value, "record_id": r.id, "source": cite_param(r, ctx.all_sources),
            "grade": r.grade, "phase": r.phase_ja or r.phase_en or "", "temperature_K": r.temperature_K,
            "conditions": r.conditions, "reason": reason}


def _binding(sym: str, param: str, ctx: LibraryContext, usage: SrimUsage | None, usage_label: str) -> dict:
    key = "lattice_eV" if param == "e_lattice" else "surface_eV"
    if usage is not None and sym in getattr(usage, key):
        return {"status": "ok", "value": float(getattr(usage, key)[sym]), "record_id": "", "source": usage_label,
                "grade": "", "reason": "同じ組成で SRIM 計算した論文の値"}
    r, why = recommend_param(param, element=sym, records=ctx.param_records, sources=ctx.param_sources)
    if r is None:
        what = ("SRIM の既定値（3 eV）" if param == "e_lattice"
                else "SRIM の既定値（原子データ ATOMDATA の昇華熱）。SRIM の場所を設定すると入ります")
        return {"status": "default", "value": None, "record_id": "", "source": "", "grade": "", "reason": what}
    return {"status": "ok", "value": r.value, "record_id": r.id, "source": cite_param(r, ctx.all_sources),
            "grade": r.grade, "reason": why}


def resolve_entry(e: LibraryEntry, ctx: LibraryContext, categories: dict[str, str] | None = None) -> dict:
    """1 件をいまの文献データで解決する。数値は毎回データから引く（記録の id も返す）。"""
    from .materials import _source_label
    try:
        comp = _composition(e, ctx)
    except (FormulaError, ValueError) as ex:
        comp = {"status": NEEDS_INPUT, "comp": {}, "formula": "", "source": "", "basis": "", "note": str(ex),
                "kind": e.composition.get("kind")}
    missing: list[str] = []
    atoms: list[dict] = []
    usage, usage_label = None, ""
    if comp["status"] != "ok":
        missing.append("組成")
        density = {"status": NEEDS_INPUT, "value": None, "record_id": "", "source": "", "grade": "", "phase": "",
                   "temperature_K": None, "conditions": "", "reason": "組成が決まっていません"}
    else:
        c = comp["comp"]
        total = sum(c.values())
        recs = {r.element: r for r in recommend(c, ctx.records, ctx.sources, ctx.policy, ctx.usages, ctx.tol_at_pct,
                                                ctx.trace_max_at_pct)}
        use = next((r for r in recs.values() if r.tier == "srim_usage"), None)
        if use is not None:
            usage = next((u for u in ctx.usages if u.id == use.usage_id), None)
            usage_label = _source_label(use.record, ctx.sources)
        density = _density(e, comp, ctx, usage, usage_label)
        for sym, n in c.items():
            rec = recs[sym]
            r = rec.record
            ed = ({"status": "ok", "value": r.value_eV, "record_id": r.id, "usage_id": rec.usage_id,
                   "source": _source_label(r, ctx.sources), "grade": r.grade, "tier": rec.tier, "reason": rec.reason_ja,
                   "borrowed_from": r.borrowed_from}
                  if r is not None else
                  {"status": NEEDS_INPUT, "value": None, "record_id": "", "usage_id": "", "source": "", "grade": "",
                   "tier": "none", "reason": rec.reason_ja})
            if r is None:
                missing.append(f"E_d（{sym}）")
            atoms.append({"symbol": sym, "stoich": float(n), "at_pct": 100.0 * n / total if total else 0.0, "ed": ed,
                          "lattice": _binding(sym, "e_lattice", ctx, usage, usage_label),
                          "surface": _binding(sym, "e_surface", ctx, usage, usage_label)})
    if density["status"] != "ok":
        missing.append("密度")
    cats = categories or {}
    return {"id": e.id, "name": e.name, "title": e.title or e.name, "subtitle": e.subtitle, "category": e.category, "categoryLabel": cats.get(e.category, e.category),
            "phase": e.phase_ja, "tags": list(e.tags), "aliases": list(e.aliases), "notes": e.notes,
            "composition": {k: v for k, v in comp.items() if k != "comp"}, "atoms": atoms, "density": density,
            "usage_id": usage.id if usage else "", "missing": missing,
            "status": "complete" if not missing else "needs_input"}


def resolve_all(entries: list[LibraryEntry], ctx: LibraryContext, categories: list[Category] | None = None) -> list[dict]:
    cats = {c.id: c.label_ja for c in categories or []}
    return [resolve_entry(e, ctx, cats) for e in entries]


def _norm(s: str) -> str:
    return unicodedata.normalize("NFKC", str(s)).casefold().replace(" ", "")


def search(resolved: list[dict], query: str = "", category: str = "", element: str = "", tag: str = "",
           status: str = "") -> list[dict]:
    """分類・元素・札・状態（complete / needs_input）で絞り、query は名前・化学式・札・別名の部分一致（全角半角・大小を無視）。"""
    q = _norm(query)
    el = unicodedata.normalize("NFKC", element).strip()
    out = []
    for r in resolved:
        if category and r["category"] != category:
            continue
        if el and el not in {a["symbol"] for a in r["atoms"]}:
            continue
        if tag and tag not in r["tags"]:
            continue
        if status and r["status"] != status:
            continue
        if q:
            hay = [r["name"], r["composition"].get("formula", ""), r["phase"], *r["tags"], *r["aliases"]]
            if not any(q in _norm(h) for h in hay):
                continue
        out.append(r)
    return out


def to_material(resolved: dict, atomdata: dict[str, Element]):
    """解決済みの 1 件を、作業用の材料（Material）にする。要入力の値は空のまま（密度 1.0・出典なし、E_d は 25 eV・NO_RECORD_ED）
    にして、メモに何が要入力かを書く。組成が無いものは ValueError。"""
    from .materials import DEFAULT_ED, DEFAULT_LATTICE, DEFAULT_SURFACE, Material
    from .trimin import TargetAtom
    if not resolved["atoms"]:
        raise ValueError(f"{resolved['name']} は組成が要入力です。組成を入れてから使ってください")
    unknown = [a["symbol"] for a in resolved["atoms"] if a["symbol"] not in atomdata]
    if unknown:
        raise ValueError(f"SRIM の原子データに無い元素です: {', '.join(unknown)}")
    atoms = []
    for a in resolved["atoms"]:
        el = atomdata[a["symbol"]]
        ed, lat, sur = a["ed"], a["lattice"], a["surface"]
        atoms.append(TargetAtom(a["symbol"], el.z, el.natural_weight, a["stoich"],
                                ed["value"] if ed["status"] == "ok" else DEFAULT_ED,
                                lat["value"] if lat["value"] is not None else DEFAULT_LATTICE,
                                sur["value"] if sur["value"] is not None else (el.heat_subl or DEFAULT_SURFACE),
                                ed["source"] or NO_RECORD_ED, lat["source"] or None, sur["source"] or None))
    d = resolved["density"]
    note = resolved["notes"]
    if resolved["missing"]:
        note = (note + " " if note else "") + f"{NEEDS_INPUT_LABEL}: " + "・".join(resolved["missing"])
    return Material(resolved["name"], resolved["composition"]["formula"], d["value"] if d["status"] == "ok" else 1.0,
                    atoms, note, d["source"] if d["status"] == "ok" else "", library_id=resolved["id"])
