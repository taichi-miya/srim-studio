"""引用つき入力値の型と読み込み。出典は E_d と共通（ed/data/sources.json）。"""
from __future__ import annotations

import json
from dataclasses import dataclass, fields, replace
from pathlib import Path

from srim_studio import i18n
from srim_studio.core.ed.model import Source, _norm_or_none, legacy_keys, lit_code, lit_text, load_sources, override_reason
from srim_studio.core.grades import GradeInput, grade_all
from srim_studio.core.elements import Element

DATA_DIR = Path(__file__).parent / "data"
RECORD_FILES = ("density.json", "binding.json", "mass.json", "literature2026_density.json", "phase2026_density.json")
PARAMS = ("density", "e_lattice", "e_surface", "ion_mass")
SRIM_SOURCE_ID = "ziegler2010"


@dataclass(frozen=True)
class ParamRecord:
    id: str
    param: str  # "density" | "e_lattice" | "e_surface" | "ion_mass"
    element: str | None  # 元素ごとの値（結合エネルギー・質量）
    host_formula: str | None  # 物質の値（密度）
    phase_ja: str | None
    phase_en: str | None
    conditions: str  # 決まった言葉は辞書のキー（litdata.cond.*。表示は conditions_label）、それ以外は論文の書き方の自由文
    value: float
    unit: str
    uncertainty: float | None
    method: str  # "handbook" | "spec" | "evaluated" | "experiment" | "literature_use" | "calculation" | "srim_default"
    source_id: str
    locator: str
    note: str
    added_by: str
    added_on: str
    verification: str = ""  # 確度（原文をどこまで確かめたか）"A"/"B"/"C"
    phase: str = ""  # 相の鍵（一致を比べる単位。例 "alpha-quartz"・"corundum"）。空は phase_en で代用
    temperature_K: float | None = None  # 測定・計算の温度（分かるときだけ。室温から遠い値はおすすめ度 D）
    same_data_as: str = ""  # 同じ格子定数・同じ測定から出た別記録の id（一致の相手に数えない）
    grade_override: str = ""
    grade_override_reason: str = ""
    grade: str = ""  # 読み込み時に core/grades.py の規則で決める
    grade_reason: str = ""
    via_source_id: str = ""  # 孫引きの経路（source_id は原典）
    via_locator: str = ""
    needs_check: str = ""  # 要確認の理由。空でなければおすすめ度 D・札「要確認」
    hidden: bool = False  # 重複などで候補一覧に出さない（記録は残す）


def _from_atomdata(atomdata: dict[str, Element], have: set[tuple[str, str]]) -> list[ParamRecord]:
    out = []
    for sym, el in atomdata.items():
        for param, value, unit, loc in (("e_surface", el.heat_subl, "eV", "Data/ATOMDATA (Heat Subl)"),
                                        ("ion_mass", el.mai_mass, "u", "Data/ATOMDATA (MAI Weight)")):
            if value > 0 and (param, sym) not in have:
                out.append(ParamRecord(f"{param}.{sym}.atomdata", param, sym, None, None, None,
                                       "SRIM-2013 default", value, unit, None, "srim_default",
                                       SRIM_SOURCE_ID, loc, "", "srim-studio", "", verification="A"))
    return out


def load_params(data_dir: Path | None = None, cache_path: Path | None = None,
                atomdata: dict[str, Element] | None = None) -> tuple[list[ParamRecord], dict[str, Source]]:
    """atomdata を渡すと、同梱に無い元素の SRIM 既定値（表面結合エネルギー・イオン質量）を ATOMDATA から足す。"""
    d = Path(data_dir) if data_dir else DATA_DIR
    names = {f.name for f in fields(ParamRecord)}
    records: list[ParamRecord] = []
    for name in RECORD_FILES:
        p = d / name
        if p.exists():
            records += [ParamRecord(**{k: (lit_code(v) if k == "conditions" else v)
                                       for k, v in legacy_keys(r).items() if k in names})
                        for r in json.loads(p.read_text(encoding="utf-8"))]
    if atomdata:
        records += _from_atomdata(atomdata, {(r.param, r.element) for r in records if r.method == "srim_default"})
    return assign_param_grades(records), load_sources(None, cache_path)


def phase_label(r) -> str:
    """相の名前（今の言語）。日本語のほかは phase_en、無ければ phase_ja。保存・照合には使わない（表示だけ）。"""
    ja, en = r.phase_ja or "", r.phase_en or ""
    return ja if i18n.current() == "ja" else (en or ja)


def conditions_label(r) -> str:
    """条件（今の言語）。決まった言葉は辞書から、論文の書き方の自由文はそのまま。"""
    return lit_text(r.conditions)


def phase_key(r: ParamRecord) -> str:
    return r.phase or (r.phase_en or "").strip().lower()


def assign_param_grades(records: list[ParamRecord]) -> list[ParamRecord]:
    """同じ量・同じ物質（元素）・同じ相の値どうしで一致を数え、おすすめ度を付ける。F の自動判定は密度だけ。"""
    by_id = {r.id: r for r in records}

    def source(r: ParamRecord) -> str:
        o = by_id.get(r.same_data_as)
        return o.source_id if o else r.source_id

    items = [GradeInput(group=(r.param, _norm_or_none(r.host_formula) if r.host_formula else r.element, phase_key(r)),
                        source=source(r), value=r.value, verification=r.verification, method=r.method,
                        temperature_K=r.temperature_K if r.param == "density" else None,
                        override=r.grade_override, override_reason=override_reason(r.grade_override_reason),
                        check_wrong=r.param == "density", needs_check=r.needs_check) for r in records]
    return [replace(r, grade=g, grade_reason=why) for r, (g, why) in zip(records, grade_all(items))]
