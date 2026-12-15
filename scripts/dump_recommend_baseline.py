"""recommend() / recommend_param() の現在の結果を tests/fixtures/recommend_baseline.json に保存する。
文献データを足したあとも既定の推薦が変わらないことを test_literature_2026.py で確かめるための基準。"""
import json
from pathlib import Path

from srim_studio.core.ed import load_db, recommend
from srim_studio.core.elements import parse_formula
from srim_studio.core.materials import builtin_presets
from srim_studio.core.params import load_params, recommend_param

NO_CACHE = Path("nonexistent")
EXTRA = ["SiO2", "Al2O3", "SiC", "W", "Fe", "Fe9Cr1", "C", "TiC", "CaCO3", "MgO", "UO2", "ZrO2", "Si", "Cu", "V",
         "Cr", "Zr", "B4C", "Y3Al5O12", "MgAl2O4", "ZnO", "BeO", "GaN"]


def build() -> dict:
    ed_recs, ed_src = load_db(cache_path=NO_CACHE)
    p_recs, p_src = load_params(cache_path=NO_CACHE)
    forms = [m.formula for m in builtin_presets()] + EXTRA
    out = {"ed": {}, "density": {}}
    for f in forms:
        for pol in ("element_only", "auto"):
            r = recommend(parse_formula(f), ed_recs, ed_src, pol)
            out["ed"][f"{f}|{pol}"] = {x.element: [x.record.id if x.record else None, x.tier] for x in r}
        rec, _ = recommend_param("density", formula=f, records=p_recs, sources=p_src)
        out["density"][f] = rec.id if rec else None
    return out


if __name__ == "__main__":
    p = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "recommend_baseline.json"
    p.write_text(json.dumps(build(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(p)
