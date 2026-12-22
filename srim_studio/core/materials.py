"""材料プリセット（同梱・利用者）と、化学式から材料を作る処理。"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

from srim_studio import i18n

from .ed.model import EdRecord, Source
from .ed.recommend import recommend, trace_label_suffix
from .elements import Element, parse_formula
from .params.model import ParamRecord, load_params
from .params.recommend import cite_param, recommend_param
from .sources import stored_form
from .trimin import TargetAtom

SOURCE_KEYS = ("ed_source", "lattice_source", "surface_source")
PRESETS_PATH = Path(__file__).parent / "data" / "presets.json"
DEFAULT_ED = 25.0
DEFAULT_LATTICE = 3.0
DEFAULT_SURFACE = 2.0


@dataclass
class Material:
    name: str
    formula: str
    density: float
    atoms: list[TargetAtom]
    note: str = ""
    density_source: str = ""
    library_id: str = ""  # 材料ライブラリから写したときの元の id（R39）

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Material":
        """出典の文字列は途中の形（"manual" など）を保存の形に直して読む（次の保存で旧い版も読める形になる）。"""
        atoms = [TargetAtom(**{**a, **{k: stored_form(a[k]) for k in SOURCE_KEYS if k in a}}) for a in d["atoms"]]
        return Material(d["name"], d["formula"], float(d["density"]), atoms, d.get("note", ""),
                        stored_form(d.get("density_source", "")), d.get("library_id", ""))


def builtin_presets() -> list[Material]:
    """同梱プリセット。E_d・密度とその出典は材料ライブラリの解決結果を写したもの（scripts/gen_presets.py、
    一致は tests/test_presets_library.py で確かめる）。作業場所に写した材料は、写したときの値のまま。
    メモは呼んだ時の言語（辞書 presetdata.material.<名前>.note。写した後は利用者のデータ）。保存の出典は言語に依らない。"""
    out = []
    for d in json.loads(PRESETS_PATH.read_text(encoding="utf-8")):
        key = f"presetdata.material.{d['name']}.note"
        if key in i18n.catalog("ja"):
            d["note"] = i18n.t(key)
        out.append(Material.from_dict(d))
    return out


# 同梱プリセット → 材料ライブラリの項目（名前や化学式だけでは SiO2・SiC などが一つに決まらないので明示する）
PRESET_LIBRARY_IDS = {
    "SiO2": "sio2-quartz", "Al2O3": "al2o3-sapphire", "YAG": "yag", "mullite": "mullite", "8YSZ": "ysz8",
    "F82H": "f82h", "W": "w", "SiC": "sic-3c", "MA956": "ma956", "PM2000": "pm2000", "MA957": "ma957",
    "EUROFER97": "eurofer97", "W-3Re": "w-3re",
}


def preset_library_values(cache_path: Path | None = None) -> dict[str, dict]:
    """同梱プリセットごとの、ライブラリの道筋で引いた {density, density_source, atoms: {元素: {e_d, ed_source}}}。
    同梱データだけで決める（cache_path は存在しないパス＝利用者の引用数キャッシュを使わない）。"""
    from .library import LibraryContext, load_library, resolve_entry
    ctx = LibraryContext.bundled(cache_path=cache_path or Path("nonexistent-citation-cache.json"))
    _, entries = load_library()
    by_id = {e.id: e for e in entries}
    out = {}
    for name, lid in PRESET_LIBRARY_IDS.items():
        r = resolve_entry(by_id[lid], ctx)
        if r["status"] != "complete":
            raise ValueError(i18n.t("cand.mat.library_incomplete", name=name, lid=lid, missing=r["missing"]))
        out[name] = {"density": r["density"]["value"], "density_source": r["density"]["source"],
                     "atoms": {a["symbol"]: {"e_d": a["ed"]["value"], "ed_source": a["ed"]["source"]}
                               for a in r["atoms"]}}
    return out


def user_presets_path() -> Path:
    from .appdata import app_dir
    return app_dir() / "materials.json"


def user_presets() -> list[Material]:
    try:
        data = json.loads(user_presets_path().read_text(encoding="utf-8"))
        return [Material.from_dict(d) for d in data]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def _write_user(ms: list[Material]) -> None:
    p = user_presets_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps([m.to_dict() for m in ms], ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def save_user_preset(m: Material) -> None:
    """同名があれば置き換える。"""
    _write_user([x for x in user_presets() if x.name != m.name] + [m])


def delete_user_preset(name: str) -> None:
    _write_user([x for x in user_presets() if x.name != name])


def _source_label(r: EdRecord, sources: dict[str, Source]) -> str:
    s = sources.get(r.source_id)
    if s is None:
        label = f"{r.source_id} {r.locator}"
    else:
        names = [a.split(",")[0].strip() for a in s.authors.split(";")]
        first = names[0] + (f" & {names[1]}" if len(names) == 2 else "")
        label = f"{first} {s.year} {r.locator}"
    if r.host_kind == "compound" and r.host_formula:
        label += f" ({r.host_formula})"
    if r.borrowed_host:   # 微量元素に母相の値を流用（出典は母相の記録のもの）
        label += trace_label_suffix(r.borrowed_host)
    return label


def material_from_formula(name: str, formula: str, density: float | None, atomdata: dict[str, Element],
                          records: list[EdRecord], sources: dict[str, Source], policy: str,
                          param_records: list[ParamRecord] | None = None,
                          param_sources: dict[str, Source] | None = None, usages: list | None = None,
                          tol_at_pct: float | None = None, trace_max_at_pct: float | None = None) -> Material:
    """density が None のときは、文献のおすすめの密度とその出典を入れる（無ければ ValueError）。
    usages（R37）に組成が合う論文があれば、その論文の E_d と（density が None なら）密度を入れる。"""
    comp = parse_formula(formula)
    density_source = ""
    recs = {r.element: r for r in recommend(comp, records, sources, policy, usages, tol_at_pct, trace_max_at_pct)}
    use = next((r for r in recs.values() if r.tier == "srim_usage"), None)
    u = next((x for x in usages or [] if use and x.id == use.usage_id), None)
    if density is None and u is not None and u.density:
        density, density_source = float(u.density), _source_label(use.record, sources)
    if density is None:
        if param_records is None:
            param_records, param_sources = load_params()
        rec, _ = recommend_param("density", formula=formula, records=param_records, sources=param_sources or {})
        if rec is None:
            raise ValueError(i18n.t("cand.mat.no_density"))
        density, density_source = rec.value, cite_param(rec, param_sources or {})
    unknown = [s for s in comp if s not in atomdata]
    if unknown:
        raise ValueError(i18n.t("material.err.unknown_element", symbols=", ".join(unknown)))
    atoms = []
    for sym, n in comp.items():
        el = atomdata[sym]
        r = recs[sym].record
        if r is not None:
            e_d, src = r.value_eV, _source_label(r, sources)
        else:
            e_d, src = DEFAULT_ED, "SRIM default 25 eV (no record)"
        atoms.append(TargetAtom(sym, el.z, el.natural_weight, float(n), e_d, DEFAULT_LATTICE,
                                el.heat_subl or DEFAULT_SURFACE, src))
    return Material(name, formula, float(density), atoms, density_source=density_source)
