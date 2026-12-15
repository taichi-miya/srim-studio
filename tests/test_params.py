import json
import re
import shutil
from pathlib import Path

import pytest

from srim_studio.core.elements import Element, load_atomdata
from srim_studio.core.materials import builtin_presets, material_from_formula
from srim_studio.core.outputs import finalize_job
from srim_studio.core.params import candidates, load_params, recommend_param
from srim_studio.core.scheduler import Chunk, Job
from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput
from srim_studio.core.ed.model import load_db

FIX = Path(__file__).parent / "fixtures"
ATOMDATA = load_atomdata(FIX / "ATOMDATA_mini")
NO_CACHE = Path("nonexistent")
# 孫引き確認（2026-12-11）で付け替えた原典のうち、版・年が特定できないもの（資料番号 doc_id で特定）
UNDATED_ORIGINALS = {"plansee_pm2000", "inco_ma956", "aries_vprop"}  # aries_vprop: ARIES の材料ページ（年の記載なし）
# 報告書・便覧など DOI が無い出典（url・ISBN・資料番号（doc_id）で特定する。文献調査 2026-12 の製品資料・予稿・書籍を含む）
NO_DOI_OK = {"hom2001", "pdg2012", "pdg2024", "jaerit97038", "chun2015kns", "specialmetals2004",
             "gaganidze2023innumat", "nanmac2009", "coorstek2024", "iaea2022zr"}


def db():
    recs, srcs = load_params(cache_path=NO_CACHE)
    return {"records": recs, "sources": srcs}


def test_density_candidates_sio2_has_phases():
    c = candidates("density", formula="SiO2", **db())
    names = {r.phase_ja for r in c}
    assert {"α 石英", "溶融石英"} <= names and all(r.source_id in db()["sources"] for r in c)


def test_density_recommend_sio2_is_alpha_quartz():
    r, why = recommend_param("density", formula="SiO2", **db())
    assert r.phase_ja == "α 石英" and abs(r.value - 2.65) < 0.02 and why


def test_density_recommend_al2o3_matches_preset():
    r, _ = recommend_param("density", formula="Al2O3", **db())
    # 2026-12-12 に原典で X 線密度を確かめて A（おすすめ度 S）にしたので、HoM の実測下限 3.98 から 3.989 に変わった
    assert r.value == 3.989 and r.phase == "corundum" and r.grade == "S"


def test_srim_default_ranks_last_and_standard_phase_first():
    c = candidates("density", formula="SiO2", **db())
    assert c[0].note.find("default_phase") >= 0
    assert c[-1].method == "srim_default"
    ranks = [r.method for r in c if r.note.find("default_phase") >= 0]
    assert ranks == sorted(ranks, key=["handbook", "evaluated", "experiment", "calculation", "xray_calc", "srim_default"].index)  # 標準の相はどれもおすすめ度 A


def test_density_normalizes_formula():
    assert candidates("density", formula="O2Si", **db()) == candidates("density", formula="SiO2", **db())
    assert candidates("density", formula="O2Si", **db())


def test_unknown_formula_has_no_candidates():
    r, why = recommend_param("density", formula="Xe1", **db())
    assert r is None and "出典なし" in why
    assert candidates("density", formula="not a formula", **db()) == []


def test_srim_default_present_for_binding_and_mass():
    for p in ("e_surface", "e_lattice", "ion_mass"):
        assert any(r.method == "srim_default" for r in candidates(p, element="Si", **db()))


def test_binding_and_mass_values_match_srim_atomdata():
    for sym in ("Si", "Al", "Y"):
        r, _ = recommend_param("e_surface", element=sym, **db())
        assert r.value == ATOMDATA[sym].heat_subl and r.unit == "eV"
    for sym in ("Si", "Al", "Y", "O"):
        r, _ = recommend_param("ion_mass", element=sym, **db())
        assert r.value == ATOMDATA[sym].mai_mass and r.unit == "u"
    assert recommend_param("e_lattice", element="Si", **db())[0].value == 2.0


def test_srim_default_cites_ziegler_2010():
    srcs = db()["sources"]
    assert srcs["ziegler2010"].doi == "10.1016/j.nimb.2010.02.091" and srcs["ziegler2010"].year == 2010
    for r in db()["records"]:
        if r.method == "srim_default":
            assert r.source_id == "ziegler2010"


def test_atomdata_fills_missing_elements_only():
    ge = Element(z=32, symbol="Ge", name="Germanium", mai_mass=73.921, natural_weight=72.61,
                 density=5.323, heat_subl=3.88)
    recs, srcs = load_params(cache_path=NO_CACHE, atomdata={**ATOMDATA, "Ge": ge})
    kw = {"records": recs, "sources": srcs}
    assert recommend_param("e_surface", element="Ge", **kw)[0].value == 3.88
    assert recommend_param("ion_mass", element="Ge", **kw)[0].value == 73.921
    # 同梱の値があれば重複させない。heat_subl が 0 の元素は表面結合エネルギーを作らない
    assert len(candidates("e_surface", element="Si", **kw)) == 1
    assert candidates("e_surface", element="H", **kw) == []


def test_no_candidates_message():
    r, why = recommend_param("e_surface", element="Xx", **db())
    assert r is None and why == "登録された値がありません。手で入力してください（出典なし）"


def test_all_records_have_valid_source_and_doi():
    d = db()
    ids = [r.id for r in d["records"]]
    assert len(ids) == len(set(ids))
    for r in d["records"]:
        s = d["sources"][r.source_id]
        assert r.param in ("density", "e_lattice", "e_surface", "ion_mass")
        assert r.method in ("handbook", "spec", "evaluated", "experiment", "literature_use", "calculation", "xray_calc", "derived", "srim_default")
        assert r.value > 0 and r.unit and r.locator and r.conditions
        assert (r.host_formula is not None) == (r.param == "density")
        assert (r.element is not None) == (r.param != "density")
        assert re.fullmatch(r"10\.\d{4,9}/\S+", s.doi) if s.doi else (s.url or s.doc_id or s.isbn or r.source_id in NO_DOI_OK)
        assert s.doi or s.url or s.doc_id or s.isbn or r.source_id in NO_DOI_OK
        assert s.authors and s.journal and (s.year or r.source_id in UNDATED_ORIGINALS)


def test_sources_shared_with_ed_database():
    _, ed_sources = load_db(cache_path=NO_CACHE)
    assert {"konobeyev2017", "zinkle1997", "ziegler2010", "hom2001"} <= set(ed_sources)
    assert set(db()["sources"]) == set(ed_sources)


def test_material_from_formula_uses_density_recommendation():
    d = db()
    m = material_from_formula("q", "SiO2", None, ATOMDATA, [], {}, "auto",
                              param_records=d["records"], param_sources=d["sources"])
    assert m.density == 2.65 and "Anthony" in m.density_source and "Quartz" in m.density_source
    m2 = material_from_formula("q", "SiO2", 2.2, ATOMDATA, [], {}, "auto")
    assert m2.density == 2.2 and m2.density_source == ""
    with pytest.raises(ValueError, match="密度"):
        material_from_formula("x", "HAl", None, ATOMDATA, [], {}, "auto",
                              param_records=d["records"], param_sources=d["sources"])


def test_material_density_source_roundtrips_and_old_dicts_load():
    from srim_studio.core.materials import Material
    m = Material("a", "Si", 2.33, [TargetAtom("Si", 14, 28.0, 1.0, 37.0, 2.0, 4.7)], density_source="x")
    assert Material.from_dict(m.to_dict()) == m
    old = {k: v for k, v in m.to_dict().items() if k != "density_source"}
    assert Material.from_dict(old).density_source == ""


NEW_PRESETS = {"F82H": "jaerit97038", "W": "dubrovinsky1997", "SiC": "snead2017"}  # W は 2026-12-12 に PDG 19.3 → 19.258


def test_new_presets_load_and_match_cited_density():
    ps = {m.name: m for m in builtin_presets()}
    assert [n for n in ps][:5] == ["SiO2", "Al2O3", "YAG", "mullite", "8YSZ"]
    d = db()
    for name, src in NEW_PRESETS.items():
        m = ps[name]
        r, _ = recommend_param("density", formula=m.formula, **d)
        assert r is not None and r.source_id == src and m.density == r.value, name
        assert m.density_source and m.atoms and all(a.mass > 0 and a.e_d > 0 for a in m.atoms)


def test_presets_file_has_no_personal_paths():
    text = (Path(__file__).parents[1] / "srim_studio" / "core" / "data" / "presets.json").read_text(encoding="utf-8")
    assert not re.search(r"[A-Za-z]:[\\/]+Users[\\/]", text) and "C:\\" not in text


def _job_with_sources(n=400):
    atoms = [TargetAtom("Si", 14, 28.08, 1.0, 35.0, 2.0, 4.7, ed_source="Konobeyev",
                        lattice_source="SRIM Trim.d10", surface_source="SRIM ATOMDATA")]
    layer = Layer("L1", 30000.0, 5e22, atoms, density_source="Anthony 2001 Quartz D(meas.)")
    inp = TrimInput(Beam("Si", 14, 27.977, 3000.0, mass_source="SRIM ATOMDATA MAI"), [layer], n)
    return Job("j1", "demo", inp)


def test_recipe_and_methods_cite_density(tmp_path):
    from test_outputs import _merged
    jd = tmp_path / "job"
    shutil.copytree(_merged(tmp_path), jd / "merged")
    finalize_job(_job_with_sources(), [Chunk("j1", 1, 400, 7)], jd, {"srim-studio": "0.1.0"})
    r = json.loads((jd / "recipe.json").read_text(encoding="utf-8"))
    lay = r["trim_input"]["layers"][0]
    assert lay["density_source"] == "Anthony 2001 Quartz D(meas.)"
    assert lay["atoms"][0]["lattice_source"] == "SRIM Trim.d10" and r["trim_input"]["beam"]["mass_source"]
    m = (jd / "methods.txt").read_text(encoding="utf-8")
    assert "Anthony 2001 Quartz D(meas.)" in m
    assert "SRIM Trim.d10" in m and "SRIM ATOMDATA MAI" in m


def test_methods_unchanged_without_sources(tmp_path):
    from srim_studio.core.outputs import methods_text
    assert methods_text(10, 1, "0.1.0") == "10 ions were simulated in a single SRIM-2013 run (SRIM Studio 0.1.0)."


def test_new_presets_label_unsourced_values():
    for m in builtin_presets():
        if m.name in NEW_PRESETS:
            assert "出典のない" in m.note and "格子結合エネルギー" in m.note, m.name
            if any(a.symbol == "N" for a in m.atoms):
                assert "N の表面結合エネルギー 2.0 eV" in m.note


def test_oxygen_surface_energy_not_cited_to_srim():
    assert candidates("e_surface", element="O", **db()) == []


def test_al2o3_recommendation_is_alpha_alumina_lower_bound():
    # 2026-12-12 からは原典で確かめた X 線密度（おすすめ度 S）が先。HoM の実測下限 3.98 は候補に残る
    r, _ = recommend_param("density", formula="Al2O3", **db())
    assert r.id == "density.al2o3.corundum.leszczynski1994"
    ids = [x.id for x in candidates("density", formula="Al2O3", **db())]
    assert "density.Al2O3.alpha.hom-meas" in ids
    assert "下限" in next(x for x in candidates("density", formula="Al2O3", **db()) if x.id == "density.Al2O3.alpha.hom-meas").note


def test_original_presets_densities_carry_sources():
    ps = {m.name: m for m in builtin_presets()}
    d = db()
    expect = {"SiO2": "hom2001", "YAG": "pdg2012", "8YSZ": "ingel1986"}
    for name, src in expect.items():
        m = ps[name]
        r, _ = recommend_param("density", formula=m.formula, **d)
        assert r is not None and r.source_id == src and m.density == r.value, name
        assert m.density_source, name
    # Al2O3・mullite は同じ組成で SRIM を使った論文の値の組（密度も）が先（R37、材料ライブラリと同じ）
    assert (ps["Al2O3"].density, ps["mullite"].density) == (3.987, 3.2)
    assert all("Miyagishi 2025" in ps[n].density_source for n in ("Al2O3", "mullite"))


def test_8ysz_preset_composition():
    m = next(p for p in builtin_presets() if p.name == "8YSZ")
    assert {a.symbol: a.stoich for a in m.atoms} == {"Zr": 29.11, "Y": 5.06, "O": 65.82}
    assert m.density == 5.97 and "Ingel & Lewis 1986" in m.density_source
    assert all(p.name != "YSZ" for p in builtin_presets())
    assert {a.symbol: a.e_d for a in m.atoms} == {"Zr": 40.0, "Y": 36.0, "O": 50.0}
    assert all(a.ed_source for a in m.atoms)
