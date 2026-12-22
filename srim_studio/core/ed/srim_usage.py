"""同じ組成で SRIM を計算した論文の値の組（R37、「SRIM 使用例」）。

1 件 = 1 本の論文が 1 つの標的（1 つの組成）で SRIM を走らせたときの入力：イオン・エネルギー・組成（at%）・密度・元素ごとの E_d・
lattice／surface・計算モード・dpa の定義・論文の場所。材料の組成（at% にそろえたもの）が、元素ごとに許容差
（既定 0.5 at%、Config.srim_usage_tol_at_pct）以内で一致すれば、その論文の値の組を最初におすすめする。
おすすめにするのは論文に書かれた値だけ（E_d のある元素と、書かれていれば密度）。書かれていない元素は従来の選び方に戻る。
標的の元素の E_d が 1 つも無い使用例は「SRIM 使用例」として候補に並べるだけで、おすすめにも適用にも使わない。
データは ed/data/srim_usage.json（scripts/convert_srim_usage.py が調査ファイルから作る）。
「記載なし」「未確認」の値は空のまま、status にその決まった言葉のキー（litdata.*。表示は status_text）を残す（値を作らない）。
組成の status（status["composition"]）は論文の読み取りメモで訳さない。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, fields, replace
from pathlib import Path

from srim_studio import i18n
from srim_studio.core.ed.model import DATA_DIR, EdRecord, Source, lit_code, lit_text
from srim_studio.core.grades import GradeInput, grade_all
from srim_studio.core.messages import coded

USAGE_FILE = "srim_usage.json"
DEFAULT_TOL_AT_PCT = 0.5


@dataclass(frozen=True)
class SrimUsage:
    id: str
    source_id: str
    ion: str
    energy_MeV: float | None  # None = 論文に記載なし（status["energy"]）
    target_name: str  # 論文での標的の呼び名（例「SiO2 glass」「F82H」）
    composition_at_pct: dict  # {"Si": 33.33, "O": 66.67}（合計 100 にそろえて読む）。空 = at% にできない（組成一致の対象外）
    density: float | None  # g/cm³
    ed_eV: dict  # {"Si": 15.0, "O": 28.0}（標的の元素のうち論文に値があるものだけ）
    locator: str  # 論文の場所（Table 1、Sec. 2 など）
    srim_mode: str = ""  # "K-P" | "full cascade" | …
    dpa_definition: str = ""  # 例「NRT（vacancy.txt の空孔数）」
    lattice_eV: dict = field(default_factory=dict)
    surface_eV: dict = field(default_factory=dict)
    srim_version: str = ""
    note: str = ""
    verification: str = "A"  # 確度（A 原文・B 引用経由・C 抜粋）
    added_by: str = ""
    added_on: str = ""
    composition_text: str = ""  # 論文の組成の書き方（単位も原文のまま）
    composition_basis: str = ""  # at% にした元の単位: formula / at / wt / oxide_wt。空 = at% にしていない
    ed_all_eV: float | None = None  # 論文が化合物で 1 値だけ書いた E_d（元素には割り当てない。ⓘ の札にだけ出す）
    ed_other_eV: dict = field(default_factory=dict)  # 標的に無い元素の E_d（イオンなど）。おすすめには使わない
    srim_mode_text: str = ""  # 調査ファイルの書き方（quick_KP など）
    status: dict = field(default_factory=dict)  # 値が空の理由 {"density": "litdata.not_stated", "ed": "litdata.unverified", ...}
    composition_kind: str = ""  # 組成の素性のコード: "nominal"（公称組成）/ ""。データに書く（旧いデータは status["composition"] から決める）


def normalize_at_pct(comp: dict) -> dict[str, float]:
    """原子比・at% のどちらでも、合計 100 の at% にする。"""
    total = sum(float(v) for v in comp.values())
    if total <= 0:
        return {}
    return {k: float(v) * 100.0 / total for k, v in comp.items()}


def _composition_kind(kind: str, status: dict) -> str:
    """組成の素性のコード。データの composition_kind が正。無い旧いデータだけ status["composition"] の書き方から決める。"""
    if kind:
        return kind
    return "nominal" if str(status.get("composition", "")).startswith("公称組成") else ""   # i18n: keep 旧いデータの決まった言葉を読む別名


def load_srim_usage(data_dir: Path | None = None) -> list[SrimUsage]:
    p = Path(data_dir or DATA_DIR) / USAGE_FILE
    if not p.exists():
        return []
    names = {f.name for f in fields(SrimUsage)}
    out = []
    for r in json.loads(p.read_text(encoding="utf-8")):
        u = SrimUsage(**{k: v for k, v in r.items() if k in names})
        status = {k: lit_code(v) for k, v in (u.status or {}).items()}
        out.append(replace(u, composition_at_pct=normalize_at_pct(u.composition_at_pct), status=status,
                           composition_kind=_composition_kind(u.composition_kind, status)))
    return out


def composition_gap(a: dict, b: dict) -> float | None:
    """元素の組が同じなら、元素ごとの at% の差の最大。違えば None。"""
    na, nb = normalize_at_pct(a), normalize_at_pct(b)
    if not na or set(na) != set(nb):
        return None
    return max(abs(na[k] - nb[k]) for k in na)


def match_usage(composition: dict, usages: list[SrimUsage], sources: dict[str, Source] | None = None,
                tol_at_pct: float = DEFAULT_TOL_AT_PCT) -> list[SrimUsage]:
    """組成が許容差以内の SRIM 使用例。差の小さい順 → 新しい論文 → ファイル順。"""
    hits = []
    for i, u in enumerate(usages):
        g = composition_gap(composition, u.composition_at_pct)
        if g is not None and g <= tol_at_pct + 1e-9:
            s = (sources or {}).get(u.source_id)
            hits.append((round(g, 6), -(s.year if s else 0), i, u))
    hits.sort(key=lambda t: t[:3])
    return [t[3] for t in hits]


def tier_eligible(u: SrimUsage) -> bool:
    """おすすめの段（srim_usage）に入れるか：標的の元素の E_d が論文に 1 つ以上あること。"""
    return bool(set(u.ed_eV) & set(u.composition_at_pct))


def first_eligible(hits: list[SrimUsage]) -> SrimUsage | None:
    return next((u for u in hits if tier_eligible(u)), None)


def status_text(u: SrimUsage, key: str, default: str | None = None) -> str:
    """値が空の理由（今の言語）。決まった言葉はキーから訳し、自由文はそのまま。無ければ default（省略で「記載なし」）。"""
    v = u.status.get(key)
    if v is None:
        return i18n.t("material.usage.not_stated") if default is None else default
    return lit_text(v)


def energy_text(u: SrimUsage) -> str:
    if u.energy_MeV is None:
        return i18n.t("cand.usage.energy_unknown", ion=u.ion, status=status_text(u, "energy"))
    return f"{u.ion} {u.energy_MeV:g} MeV"


def paper_values_text(u: SrimUsage, composition: dict | None = None) -> str:
    """論文に書かれていて、おすすめ・適用に使う値の説明（頭に「論文にある値: 」を付けた版。表示だけ）。"""
    return i18n.t("cand.usage.paper_values", body=paper_values_body(u, composition))


def paper_values_body(u: SrimUsage, composition: dict | None = None) -> str:
    """paper_values_text の頭を付けない版（UI の理由に出す）。"""
    els = [e for e in (composition or u.composition_at_pct) if e in u.ed_eV]
    el_sep = i18n.t("cand.usage.el_sep")
    parts = [i18n.t("cand.usage.part_ed", elements=el_sep.join(els))] if els else []
    parts.append(i18n.t("cand.usage.part_density", value=f"{u.density:g}") if u.density else
                 i18n.t("cand.usage.part_density_status", status=status_text(u, "density")))
    if u.lattice_eV:
        parts.append(i18n.t("cand.usage.part_lattice", elements=el_sep.join(u.lattice_eV)))
    if u.surface_eV:
        parts.append(i18n.t("cand.usage.part_surface", elements=el_sep.join(u.surface_eV)))
    rest = [e for e in (composition or u.composition_at_pct) if e not in u.ed_eV]
    text = i18n.t("cand.usage.sep").join(parts)
    if u.composition_at_pct and u.composition_kind == "nominal":
        text += i18n.t("cand.usage.nominal")
    if rest:
        text += i18n.t("cand.usage.rest", elements=el_sep.join(rest))
    return text


def usage_ed_records(u: SrimUsage) -> list[EdRecord]:
    """使用例の E_d を、候補一覧・おすすめ・出典の解決で使える EdRecord にする（host_kind は compound）。"""
    mode = f"SRIM {u.srim_mode}".strip()
    detail = f"{mode}, {energy_text(u)}"
    recs = [EdRecord(id=f"{u.id}.{el}", element=el, value_eV=float(v), uncertainty_eV=None, host_kind="compound",
                     host_formula=u.target_name, method="srim_usage", method_detail=detail, orientation="unknown",
                     temperature_K=None, source_id=u.source_id, locator=u.locator, note=u.note,
                     added_by=u.added_by, added_on=u.added_on, verification=u.verification)
            for el, v in u.ed_eV.items()]
    graded = grade_all([GradeInput(group=("srim_usage", r.id), source=r.source_id, value=r.value_eV,
                                   verification=r.verification, method=r.method) for r in recs])
    return [replace(r, grade=g, grade_reason=coded("cand.usage.input_reason", why=why))
            for r, (g, why) in zip(recs, graded)]


def usage_reason(u: SrimUsage, cite: str, composition: dict | None = None) -> str:
    return i18n.t("material.usage.set_reason", full=cite, text=paper_values_text(u, composition))


def fallback_note(u: SrimUsage, cite: str) -> str:
    """使用例が E_d を書いていない元素の理由に添える一言。"""
    return i18n.t("cand.usage.fallback", cite=cite)
