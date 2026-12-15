"""文献調査 2 本（Ed 拡充・入力値の出典 拡充）の data-ready 行を、引用つきデータベースの JSON に変換する。

    python scripts/convert_literature_studies.py --ed-md <Ed文献_拡充調査.md> --params-md <入力値の出典_拡充調査.md> \
        --atomdata <SRIM-2013/Data/ATOMDATA> [--write]

--write なしは件数の報告だけ。--write で次を（再）生成する。何度実行しても同じ結果になる。
  core/ed/data/literature2026_ed.json          E_d 記録（確度 A・B のみ）
  core/params/data/literature2026_density.json 密度記録（確度 A・B のみ）
  core/ed/data/sources.json                    出典を追記（DOI が同じ出典は足さない）
  core/data/presets.json                       組成と密度の両方に A/B の出典がある合金の材料プリセットを追記

方針（テストの test_literature_2026.py が固定している）
  * 選択肢に載せるのは確度 A・B だけ。確度 C と check_only は JSON に入れない（スキップして理由を数える）。
    （R36 以後の相別調査 convert_density_phase_study.py は確度 C も入れる。この 2 本の C 行は入れないまま）
  * 確度は "verification" に書く（旧名 confidence）。書き出す前に migrate_grades.annotate_* を通す。
  * 研究用の記録は recommendable=false。E_d の自動推薦（recommend）は従来どおり Konobeyev 2017・Zinkle 1997 の
    元素ごとの評価値のまま（element_only が既定）。候補一覧（search）だけが増える。
  * YSZ の Costantini 2007「O 約 120／Zr 約 80」は 1 つのしきい値の 2 通りの読み方。O の 1 件だけ入れ、注に書く。
  * orientation: 方位別・入射方位＝resolved（方位は note）、方位平均・中央値＝averaged（中央値は note に明記）、最小＝minimum。
  * 組成と密度の両方に A/B の出典がある合金だけプリセットにする（MA956・PM2000・MA957・EUROFER97・W-3Re）。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_JSON = Path(__file__).resolve().parent / "data" / "literature_sources.json"
ED_OUT = ROOT / "srim_studio/core/ed/data/literature2026_ed.json"
DENSITY_OUT = ROOT / "srim_studio/core/params/data/literature2026_density.json"
SOURCES_JSON = ROOT / "srim_studio/core/ed/data/sources.json"
PRESETS_JSON = ROOT / "srim_studio/core/data/presets.json"
ADDED_BY = "literature study TM00_CS01"
ADDED_ON = "2026-12-11"
DOI_RE = re.compile(r"10\.\d{4,9}/\S+")

# E_d の host_formula（YSZ は 9.5 mol% Y2O3 を元素比にしたもの）
ED_HOST = {"ZrO2-9.5Y2O3": "Zr0.905Y0.19O2.095"}
ED_FLAVOR = {"aimd": "AIMD", "md": "classical MD", "ml-md": "ML-potential MD"}
ED_METHOD = {"experiment": "experiment", "evaluated": "evaluated", "md": "calculation", "aimd": "calculation",
             "ml-md": "calculation"}
# 出典の欄に DOI が無い行（本文で値を読んだ論文の DOI に付け替える。元の表記は note に残す）
ED_VIA_NORDLUND2006 = "10.1016/j.nimb.2006.01.003"
ED_VIA_VAJDA2004 = "10.48550/arXiv.cond-mat/0403275"

# 密度: 出典の自由記述 → 出典 id（DOI の見つかる行は DOI で引く）
PARAM_SRC_RULES = [
    (r"KNS 2015", "chun2015kns"), (r"SMC-008", "specialmetals2004"), (r"INNUMAT", "gaganidze2023innumat"),
    (r"Nanmac", "nanmac2009"), (r"CoorsTek", "coorstek2024"), (r"Pds/Scdscs", "nist_scdscs"),
    (r"ISBN 978-92-0-109321-9", "iaea2022zr"), (r"PDG 2024", "pdg2024"), (r"Handbook of Mineralogy", "hom2001"),
    (r"Compound\.dat", "ziegler2010"),
]
PARAM_METHOD = {"handbook": "handbook", "spec": "spec", "evaluated": "evaluated", "experiment?": "experiment",
                "literature use": "literature_use", "-": "srim_default"}
DEFAULT_PHASE_ELEMENTS = {"Si", "Ge", "Ni", "Ti", "Be"}  # 単相の元素は PDG 2024 値を標準の相にする
# 合金名（データ行の host 欄）→ 密度記録の host_formula を作る stoich_at の鍵
ALLOY_STOICH = {"MA956": "MA956", "MA957": "MA957", "PM2000": "PM2000", "W-3Re": "W-3Re", "W-5Re": "W-5Re",
                "W-25Re": "W-25Re"}
# 前回調査（入力値の出典_文献調査 §2.1。Gaganidze et al. 2018 Table 1 の仕様組成＋V 0.20 の仮定）。この調査の data-ready に無い
EUROFER_AT = "Fe88.74Cr9.63C0.510Mn0.405W0.333V0.219N0.119Ta0.037"
EUROFER_WT = "C 0.11, Cr 9.0, W 1.1, Mn 0.40, V 0.20 (assumed mid-range; target not given), Ta 0.12, N 0.030, Fe bal"
PRESET_SPECS = [  # 組成の出典 A/B と密度の出典 A/B がそろう合金
    {"name": "MA956", "stoich": "MA956",
     "note": "composition: Special Metals SMC-008 Table 1 limiting range, mid-range (Cr 20, Al 4.75, Ti 0.4, Y2O3 0.5 wt%), at% calculated / "
             "density 7.25 (Special Metals SMC-008). Al-rich: ideal mixing underestimates density by about 3%."},
    {"name": "PM2000", "stoich": "PM2000",
     "note": "composition: Walker et al. 2009 Table 1 nominal (Cr 19.0, Al 5.5, Ti 0.5, Y2O3 0.5 wt%; doi:10.1002/adem.200800407) / "
             "density 7.18 (Plansee specification quoted in the same paper). Bhadeshia 1997 lists Cr 20.0 instead."},
    {"name": "MA957", "stoich": "MA957",
     "note": "composition: Bhadeshia 1997 nominal (C 0.01, Cr 14.0, Mo 0.3, Ti 1.0, N 0.012, Y2O3 0.27 wt%; doi:10.1016/S0921-5093(96)10507-4) / "
             "density 7.62 (Regle 1994 thesis, quoted in Bhadeshia 1997)."},
    {"name": "EUROFER97", "formula": EUROFER_AT, "composition_grade": "D",
     "composition_grade_reason_ja": "V は仮定（仕様 0.15–0.25 wt% の中央 0.20 wt%、目標値なし）",
     "note": "組成のおすすめ度 D：V は仮定（調達仕様の V は 0.15–0.25 wt% で目標値なし。中央の 0.20 wt% を仮に入れた）。実際のヒート分析（EUROFER97-2 ヒート 993402、V 0.20 wt%、Tan et al. 2016 Table 1）とは別のもの。 " f"composition: Gaganidze et al. 2018 Table 1 procurement specification (doi:10.1016/j.fusengdes.2018.06.027), {EUROFER_WT}; "
             "at% calculated in the earlier study (literature study TM00_CS01, section 2.1) / density 7.75 (design-data value, original "
             "Tavassoli DISDC 2004 not read; 1.5% below F82H)."},
    {"name": "W-3Re", "stoich": "W-3Re",
     "note": "composition: Re 3 wt% (A.L.M.T. W-3%Re, Nogami et al. 2026 Table 1, doi:10.1585/pfr.21.1405047) / "
             "density 19.4 (Nanmac data sheet Rev. 10-19-09)."},
]


# ---- パース ---------------------------------------------------------------------------------
def _block_after(text: str, heading: str) -> list[str]:
    i = text.index(heading)
    j = text.index("```", i)
    k = text.index("```", j + 3)
    return [ln for ln in text[j + 3:k].splitlines() if ln.strip()]


def _fields(line: str, n: int) -> list[str]:
    parts = [p.strip() for p in line.split("|")]
    return (parts + [""] * n)[:n]


def parse_ed_rows(text: str) -> list[dict]:
    keys = ["element", "host", "phase", "value", "unc", "method", "detail", "orientation", "temp", "source",
            "locator", "conf", "note"]
    return [dict(zip(keys, _fields(ln, 13))) for ln in _block_after(text, "## 8. data-ready")]


def parse_param_rows(text: str) -> list[dict]:
    keys = ["param", "host", "phase_ja", "phase_en", "conditions", "value", "unit", "unc", "method", "source",
            "locator", "conf", "note"]
    return [dict(zip(keys, _fields(ln, 13))) for ln in _block_after(text, "## 10. data-ready")]


def conf_letter(raw: str) -> str:
    m = re.match(r"[ABC]", raw.strip())
    return m.group(0) if m else raw.strip()


def doi_of(text: str) -> str | None:
    m = DOI_RE.search(text)
    if not m:
        return None
    d = m.group(0)
    while d.endswith((")", ";", ",")) and d.count(")") > d.count("("):
        d = d[:-1]
    return d.rstrip(";,")


def to_float(s: str) -> float | None:
    try:
        return float(s)
    except ValueError:
        return None


# ---- E_d --------------------------------------------------------------------------------------
def ed_source_doi(row: dict) -> tuple[str | None, str]:
    """(DOI, 付け替えの注)。"""
    src = row["source"]
    d = doi_of(src)
    if d:
        return d, ""
    if src.startswith("ASTM E693"):
        return ED_VIA_NORDLUND2006, f"value quoted as {src} in Nordlund et al. 2006 (the standard itself was not read)"
    if "Radiat. Eff. 22" in src or "Phys. Status Solidi A 76" in src:
        return ED_VIA_VAJDA2004, f"original {src.replace('(DOI unverified) ', '')} (DOI unverified); value as quoted in Vajda 2004 comment"
    return None, ""


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def convert_ed(rows: list[dict], doi_to_id: dict[str, str]) -> tuple[list[dict], dict[str, list]]:
    from srim_studio.core.elements import parse_formula
    out, skipped = [], {"confidence C": [], "alternative reading of one YSZ threshold": [], "no source identifier": []}
    used: dict[str, int] = {}
    for i, r in enumerate(rows):
        conf = conf_letter(r["conf"])
        label = f"{r['element']} {r['host']} {r['value']} ({r['source'][:40]})"
        if conf not in ("A", "B"):
            skipped["confidence C"].append(label)
            continue
        if r["host"] == "ZrO2-9.5Y2O3" and r["element"] == "Zr":
            skipped["alternative reading of one YSZ threshold"].append(label)
            continue
        doi, via_note = ed_source_doi(r)
        if not doi or doi.lower() not in doi_to_id:
            skipped["no source identifier"].append(label)
            continue
        host = ED_HOST.get(r["host"], r["host"])
        kind = "element" if len(parse_formula(host)) == 1 else "compound"
        raw_o = r["orientation"]
        low = raw_o.lower()
        if low.startswith("direction-resolved") or "incidence" in low:
            orient = "resolved"
            direction = raw_o.replace("direction-resolved", "").strip() if low.startswith("direction-resolved") else raw_o
        elif low.startswith("averaged"):
            orient, direction = "averaged", ""
        elif low.startswith("median"):
            orient, direction = "averaged", ""
        elif low.startswith("minimum"):
            orient, direction = "minimum", ""
        else:
            raise ValueError(f"orientation {raw_o!r}")
        notes = [f"[{conf}] phase {r['phase']}"]
        if direction:
            notes.append(f"direction {direction}")
        if low.startswith("median"):
            notes.append("MEDIAN (probability 0.5), not a mean: " + raw_o)
        elif orient != "resolved" and raw_o.split("(", 1)[-1] != raw_o:
            notes.append(raw_o)
        if r["note"] and r["host"] != "ZrO2-9.5Y2O3":  # YSZ は下の注で書く
            notes.append(r["note"])
        if via_note:
            notes.append(via_note)
        if r["host"] == "ZrO2-9.5Y2O3":
            notes[0] = "[B] phase cubic YSZ (9.5 mol% Y2O3)"
            notes.append("ONE threshold (about 1.0 MeV electrons) read two ways: O about 120 eV OR Zr/Y about 80 eV; "
                         "not two independent measurements. Only the O reading is entered; the Zr/Y reading is not a separate value")
        if r["host"] == "SiC" and r["value"] == "35":
            notes.append("origin of Si 35 as the community-recommended value is unconfirmed in the study")
        flavor = ED_FLAVOR.get(r["method"], "")
        detail = f"{flavor}: {r['detail']}" if flavor else r["detail"]
        tag = _slug(direction or raw_o)[:24] or "x"
        base = f"lit.{_slug(host)}.{r['element']}.{doi_to_id[doi.lower()]}.{tag}"
        used[base] = used.get(base, 0) + 1
        rid = base if used[base] == 1 else f"{base}.{used[base]}"
        out.append({
            "id": rid, "element": r["element"], "value_eV": float(r["value"]),
            "uncertainty_eV": to_float(r["unc"]), "host_kind": kind, "host_formula": host,
            "method": ED_METHOD[r["method"]], "method_detail": detail, "orientation": orient,
            "temperature_K": to_float(r["temp"]), "source_id": doi_to_id[doi.lower()], "locator": r["locator"],
            "note": "; ".join(notes), "added_by": ADDED_BY, "added_on": ADDED_ON,
            "verification": conf, "recommendable": False})
    return out, skipped


# ---- 密度・組成 -----------------------------------------------------------------------------------
def stoich_formulas(rows: list[dict]) -> dict[str, str]:
    out = {}
    for r in rows:
        if r["param"] == "stoich_at" and r["host"] in ALLOY_STOICH:
            parts = [p.split("=") for p in r["value"].split(";")]
            out[r["host"]] = "".join(f"{el}{v}" for el, v in parts)
    return out


def param_source_id(src: str, doi_to_id: dict[str, str]) -> str | None:
    for pat, sid in PARAM_SRC_RULES:
        if re.search(pat, src):
            return sid
    d = doi_of(src)
    return doi_to_id.get(d.lower()) if d else None


def _unc(s: str, value: float) -> tuple[float | None, str]:
    s = s.strip()
    if s in ("", "-"):
        return None, ""
    if s.endswith("%"):
        return round(value * float(s[:-1]) / 100, 5), ""
    s2 = s.lstrip("±")
    f = to_float(s2)
    if f is not None:
        return f, ""
    return None, f"uncertainty column: {s}"


def convert_density(rows: list[dict], doi_to_id: dict[str, str], existing: list[dict]) -> tuple[list[dict], dict[str, list]]:
    from srim_studio.core.ed.model import normalize_formula
    stoich = stoich_formulas(rows)
    stoich["EUROFER97"] = EUROFER_AT
    seen = {(normalize_formula(e["host_formula"]), e["source_id"], round(e["value"], 6)) for e in existing
            if e["param"] == "density" and e.get("host_formula")}
    out, skipped = [], {"confidence C": [], "check_only": [], "duplicate of existing record": [], "no source identifier": []}
    used: dict[str, int] = {}
    for r in rows:
        if r["param"] == "check_only":
            skipped["check_only"].append(f"{r['host']} {r['value']}")
            continue
        if r["param"] != "density":
            continue
        conf = conf_letter(r["conf"])
        label = f"{r['host']} {r['value']}"
        if conf not in ("A", "B"):
            skipped["confidence C"].append(label)
            continue
        sid = param_source_id(r["source"], doi_to_id)
        if sid is None:
            skipped["no source identifier"].append(label)
            continue
        name = r["host"]
        key = next((k for k in ALLOY_STOICH if name.startswith(k)), None) or ("EUROFER97" if name == "EUROFER97" else None)
        if name.startswith("W (ITER"):
            key = None
        formula = stoich[key] if key in stoich else _plain_host(name)
        # 値の分解
        vals = _split_values(r)
        for conds, value, extra in vals:
            unc, unc_note = _unc(r["unc"], value)
            notes = [f"[{conf}]"]
            if name != formula and key:
                notes.append(f"alloy {name}, composition at% {formula}")
            if extra:
                notes.append(extra)
            if unc_note:
                notes.append(unc_note)
            if r["unc"] in ("min", "range") or r["unc"].startswith("3.05"):
                notes.append(f"uncertainty column: {r['unc']}")
            if r["note"]:
                notes.append(r["note"])
            if r["host"] in DEFAULT_PHASE_ELEMENTS and r["method"] == "evaluated":
                notes.insert(0, "default_phase")
            tag = _slug(conds)[:20]
            base = ".".join(x for x in ("density", _slug(formula)[:28], tag, "lit2026") if x)
            used[base] = used.get(base, 0) + 1
            rid = base if used[base] == 1 else f"{base}.{used[base]}"
            method = PARAM_METHOD[r["method"]]
            dk = (normalize_formula(formula), sid, round(value, 6))
            if dk in seen:
                skipped["duplicate of existing record"].append(label)
                continue
            pj, pe = r["phase_ja"], r["phase_en"]
            if key and name != formula:
                pj, pe = f"{name} {pj}", f"{name}: {pe}"
            out.append({"id": rid, "param": "density", "element": None, "host_formula": formula,
                        "phase_ja": pj, "phase_en": pe, "conditions": conds or "-", "value": value,
                        "unit": "g/cm3", "uncertainty": unc, "method": method, "source_id": sid,
                        "locator": r["locator"], "note": "; ".join(notes), "added_by": ADDED_BY,
                        "added_on": ADDED_ON, "verification": conf})
    return out, skipped


def _plain_host(name: str) -> str:
    """材料名（括弧つきの説明を含む）から化学式を取り出す。"""
    table = {"W (ITER grade, W MPH baseline)": "W", "SiC (CVD, CoorsTek PureSiC)": "SiC", "SiC (sintered, CoorsTek)": "SiC",
             "SiC (sintered alpha, NIST)": "SiC", "SiC 6H (Cree)": "SiC", "SiC fiber Tyranno SA3": "SiC",
             "SiC fiber Hi-Nicalon Type S": "SiC", "C IG-110": "C"}
    return table.get(name, name)


def _split_values(r: dict) -> list[tuple[str, float, str]]:
    v, c = r["value"], r["conditions"]
    if v.startswith(">="):
        return [(c, float(v[2:]), "lower bound (specification minimum)")]
    if v.startswith("3.10-3.15"):
        return [("direct sintered", 3.10, "range 3.10-3.15 (lower end entered)"),
                ("reaction sintered", 2.90, ""), ("liquid-phase sintered", 3.24, "")]
    m = re.match(r"([\d.]+) \(meas ([\d.\-]+)\)", v)
    if m:
        return [(c, float(m.group(1)), f"measured {m.group(2)}")]
    return [(c, float(v), "")]


# ---- 出力 ---------------------------------------------------------------------------------------
def dump(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def load_sources_spec() -> list[dict]:
    return json.loads(SRC_JSON.read_text(encoding="utf-8"))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--ed-md", required=True)
    ap.add_argument("--params-md", required=True)
    ap.add_argument("--atomdata", required=True)
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    sys.path.insert(0, str(ROOT))
    ed_rows = parse_ed_rows(Path(a.ed_md).read_text(encoding="utf-8"))
    p_rows = parse_param_rows(Path(a.params_md).read_text(encoding="utf-8"))

    existing_sources = json.loads(SOURCES_JSON.read_text(encoding="utf-8"))
    have_id = {s["id"] for s in existing_sources}
    doi_to_id = {s["doi"].lower(): s["id"] for s in existing_sources if s.get("doi")}
    new_sources = []
    for s in load_sources_spec():
        if s["id"] in have_id:
            continue
        if s.get("doi") and s["doi"].lower() in doi_to_id:
            continue  # 同じ DOI の出典は既存を使う
        new_sources.append(s)
        have_id.add(s["id"])
        if s.get("doi"):
            doi_to_id[s["doi"].lower()] = s["id"]

    ed, ed_skip = convert_ed(ed_rows, doi_to_id)
    existing_params = []
    for n in ("density", "binding", "mass"):
        existing_params += json.loads((ROOT / f"srim_studio/core/params/data/{n}.json").read_text(encoding="utf-8"))
    dens, d_skip = convert_density(p_rows, doi_to_id, existing_params)

    used_src = {r["source_id"] for r in ed} | {r["source_id"] for r in dens}
    unused = [s["id"] for s in new_sources if s["id"] not in used_src]
    new_sources = [s for s in new_sources if s["id"] in used_src]
    print(f"E_d: {len(ed_rows)} lines -> {len(ed)} entered; skipped " + ", ".join(f"{k}={len(v)}" for k, v in ed_skip.items()))
    print(f"density: entered {len(dens)}; skipped " + ", ".join(f"{k}={len(v)}" for k, v in d_skip.items()))
    print(f"new sources {len(new_sources)}; unused source specs dropped: {unused}")
    for k, v in {**{f"ed {k}": v for k, v in ed_skip.items()}, **{f"density {k}": v for k, v in d_skip.items()}}.items():
        for x in v:
            print(f"  skip [{k}] {x}")
    if not a.write:
        return 0
    import migrate_grades as G  # 確度の改名・相の鍵・温度（R36）
    dump(ED_OUT, [G.annotate_ed(r) for r in ed])
    dump(DENSITY_OUT, [G.annotate_density(r) for r in dens])
    dump(SOURCES_JSON, existing_sources + [{k: v for k, v in s.items()} for s in new_sources])
    build_presets(Path(a.atomdata), p_rows)
    return 0


def build_presets(atomdata_path: Path, p_rows: list[dict]) -> None:
    from srim_studio.core.ed.model import load_db
    from srim_studio.core.elements import load_atomdata
    from srim_studio.core.materials import material_from_formula
    from srim_studio.core.params import load_params, recommend_param
    from srim_studio.core.params.recommend import cite_param
    atomdata = load_atomdata(atomdata_path)
    nocache = Path("nonexistent")
    recs, srcs = load_db(cache_path=nocache)
    precs, psrcs = load_params(cache_path=nocache)
    stoich = stoich_formulas(p_rows)
    presets = json.loads(PRESETS_JSON.read_text(encoding="utf-8"))
    for spec in PRESET_SPECS:
        formula = spec.get("formula") or stoich[spec["stoich"]]
        rec, _ = recommend_param("density", formula=formula, records=precs, sources=psrcs)
        assert rec is not None, spec["name"]
        m = material_from_formula(spec["name"], formula, None, atomdata, recs, srcs, "element_only", precs, psrcs)
        d = m.to_dict()
        d["note"] = spec["note"]
        for k in ("composition_grade", "composition_grade_reason_ja"):  # 仮定を含む組成（R36）
            if k in spec:
                d[k] = spec[k]
        d["density_source"] = cite_param(rec, psrcs)
        presets = [p for p in presets if p["name"] != spec["name"]] + [d]
    dump(PRESETS_JSON, presets)


if __name__ == "__main__":
    raise SystemExit(main())
