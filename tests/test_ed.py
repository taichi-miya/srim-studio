import os
from pathlib import Path

import pytest

from srim_studio.core.ed import (
    classify, load_db, normalize_formula, recommend, search,
)
from srim_studio.core.elements import parse_formula

# 元 CSV（Konobeyev 2017 Table 4 の書き起こし）の場所。リポジトリには入れない
CSV = Path(os.environ.get("SRIM_STUDIO_ED_CSV", ""))


def test_konobeyev_matches_csv():
    recs, _ = load_db()
    k = {r.element: r for r in recs if r.source_id == "konobeyev2017"}
    assert len(k) == 81 and k["Al"].value_eV == 27 and k["Si"].value_eV == 37
    assert k["W"].value_eV == 90 and k["C"].uncertainty_eV == 14
    if not os.environ.get("SRIM_STUDIO_ED_CSV") or not CSV.is_file():
        pytest.skip("CSV not available")
    import csv
    rows = list(csv.DictReader(CSV.open(encoding="utf-8-sig")))
    assert len(rows) == 81
    for row in rows:
        r = k[row["element"]]
        assert r.value_eV == float(row["Ed_eV"]) and r.uncertainty_eV == float(row["uncertainty_eV"])
        want = "adopted from experiment" if row["adopted_exp"] == "A" else "estimated from correlation"
        assert r.method_detail == want


def test_zinkle_known_values():
    recs, _ = load_db()
    z = {(r.host_formula, r.element): r.value_eV for r in recs if r.source_id == "zinkle1997"}
    assert z[("Al2O3", "O")] == 50 and z[("Al2O3", "Al")] == 20
    assert z[("MgO", "O")] == 55 and z[("ZnO", "O")] == 55
    assert z[("MgAl2O4", "O")] == 60 and z[("UO2", "O")] == 20


def test_zinkle_notes_keep_uncertainty_marks():
    recs, _ = load_db()
    z = {(r.host_formula, r.element): r for r in recs if r.source_id == "zinkle1997"}
    assert "~" in z[("Al2O3", "Al")].note
    assert "?" in z[("BeO", "O")].note and "~" in z[("BeO", "O")].note
    assert "~" in z[("SiC", "Si")].note and "?" in z[("SiC", "Si")].note


def test_all_records_have_source():
    recs, sources = load_db()
    assert recs
    for r in recs:
        assert r.source_id in sources
        assert sources[r.source_id].doi or sources[r.source_id].doc_id  # 規格（ASTM）は規格番号
        assert r.locator
    assert len({r.id for r in recs}) == len(recs)


@pytest.mark.parametrize("f,kind,family", [
    ("SiO2", "compound", "oxide"), ("Al2O3", "compound", "oxide"), ("Fe9Cr1", "alloy", None),
    ("W", "element", None), ("SiC", "compound", "carbide"), ("Fe99C1", "alloy", None),
    ("Si3N4", "compound", "nitride"),
])
def test_classify(f, kind, family):
    c = classify(parse_formula(f))
    assert (c.kind, c.family) == (kind, family)


def test_classify_priority_and_labels():
    assert classify(parse_formula("W")).label_ja == "単体"
    assert classify(parse_formula("Fe9Cr1")).label_ja == "合金"
    assert classify(parse_formula("SiO2")).label_ja == "化合物（酸化物）"
    assert classify(parse_formula("TiOF")).family == "fluoride"   # F > O


def test_normalize():
    assert normalize_formula("O6Al4") == "Al2O3"
    assert normalize_formula("O3Al2") == "Al2O3"
    assert normalize_formula("Al4O6") == "Al2O3"


def test_recommend_al2o3():
    r = {x.element: x for x in recommend(parse_formula("Al2O3"), *load_db())}
    assert r["O"].tier == "material" and r["O"].record.value_eV == 50 and r["Al"].tier == "material"
    assert "Al2O3" in r["O"].reason_ja and "Zinkle & Kinoshita 1997" in r["O"].reason_ja


def test_recommend_sio2():
    r = {x.element: x for x in recommend(parse_formula("SiO2"), *load_db())}
    assert r["O"].tier == "family" and r["Si"].tier == "element" and r["Si"].record.value_eV == 37
    assert r["O"].reason_ja == "この物質の値が無いため、ほかの酸化物での値"
    assert "Konobeyev 2017" in r["Si"].reason_ja


def test_recommend_alloy_and_element():
    assert all(x.tier == "element" for x in recommend(parse_formula("Fe9Cr1"), *load_db()))
    assert recommend(parse_formula("W"), *load_db())[0].record.value_eV == 90


def test_recommend_sic():
    r = {x.element: x for x in recommend(parse_formula("SiC"), *load_db())}
    assert r["C"].tier == "material" and r["C"].record.value_eV == 20
    assert r["Si"].tier == "material" and r["Si"].record.value_eV == 40


def test_element_only_policy():
    r = {x.element: x for x in recommend(parse_formula("Al2O3"), *load_db(), policy="element_only")}
    assert r["Al"].record.value_eV == 27 and r["Al"].tier == "element" and r["O"].tier == "family"


def test_none_tier():
    r = recommend({"Xe": 1}, *load_db())
    assert r[0].tier == "none" and r[0].record is None
    assert r[0].reason_ja == "登録された値がありません。手で入力してください"


def test_tiebreak_prefers_evaluated_then_citations_then_year():
    from dataclasses import replace
    recs, sources = load_db()
    base = next(r for r in recs if r.source_id == "zinkle1997" and r.element == "O" and r.host_formula == "Al2O3")
    calc = replace(base, id="x1", value_eV=99, method="calculation")
    cited = replace(base, id="x2", value_eV=88, source_id="konobeyev2017")
    from srim_studio.core.ed import Source
    srcs = dict(sources)
    srcs["konobeyev2017"] = replace(sources["konobeyev2017"], citations=sources["zinkle1997"].citations + 500)
    out = recommend({"Al": 2, "O": 3}, [calc, cited, base], srcs)
    assert {x.element: x for x in out}["O"].record.id == "x2"
    out = recommend({"Al": 2, "O": 3}, [calc, base], sources)
    assert {x.element: x for x in out}["O"].record.id == base.id


def test_tiebreak_shared_elements_then_file_order():
    recs, sources = load_db()
    # 標的 MgO にも ZnO/Al2O3 の O があるが、family 段では MgO 自身を除いた同族で Mg を共有する MgAl2O4 が先に選ばれる
    r = {x.element: x for x in recommend(parse_formula("MgSiO3"), recs, sources)}
    assert r["O"].tier == "family"
    assert r["O"].record.host_formula in ("MgO", "MgAl2O4")  # Mg 共有の 2 件
    assert r["O"].record.host_formula == "MgO"                # 表順で先


def _base_db():
    """Konobeyev 2017・Zinkle 1997 だけ（文献調査 2026-12 の記録は test_literature_2026.py で検証する）。"""
    recs, sources = load_db()
    return [r for r in recs if r.source_id in ("konobeyev2017", "zinkle1997")], sources


def test_search_filters():
    recs, sources = _base_db()
    out = search(recs, sources, element="O", method="evaluated")
    assert out and all(r.element == "O" and r.source_id == "zinkle1997" for r in out)
    assert {r.host_formula for r in out} >= {"Al2O3", "MgO", "ZnO", "UO2", "BeO", "MgAl2O4"}
    assert [r.host_formula for r in search(recs, sources, element="O", host="O3Al2")] == ["Al2O3"]
    assert all(r.method == "evaluated" for r in search(recs, sources, method="evaluated"))
    assert search(recs, sources, method="calculation") == []
    top = max(s.citations or 0 for s in sources.values())  # 同梱の引用数より多い条件では何も残らない
    assert search(recs, sources, min_citations=top + 1) == []
    assert search(recs, sources, min_citations=1)  # 同梱の引用数で絞れる


def test_search_sort_citations_desc():
    from dataclasses import replace
    recs, sources = _base_db()
    srcs = dict(sources)
    srcs["zinkle1997"] = replace(sources["zinkle1997"], citations=900)
    srcs["konobeyev2017"] = replace(sources["konobeyev2017"], citations=10)
    out = search(recs, srcs, element="C")
    assert out[0].source_id == "zinkle1997" and out[-1].source_id == "konobeyev2017"
    assert [r.source_id for r in search(recs, srcs, element="C", min_citations=100)] == ["zinkle1997"] * len(
        [r for r in recs if r.element == "C" and r.source_id == "zinkle1997"])


def test_allotropes_are_compound_host_c_and_searchable():
    recs, sources = load_db()
    z = {r.note.split(" ")[0]: r for r in recs if r.source_id == "zinkle1997" and r.host_formula == "C"}
    assert set(z) == {"Graphite", "Diamond"}
    assert z["Graphite"].value_eV == 30 and z["Diamond"].value_eV == 40
    assert all(r.host_kind == "compound" for r in z.values())
    hits = [r for r in search(recs, sources, element="C", host="C") if r.source_id == "zinkle1997"]  # 文献調査の C 単体も host=C
    assert {r.note.split(" ")[0] for r in hits} == {"Graphite", "Diamond"}


def test_carbon_recommendation_independent_of_citations():
    from dataclasses import replace
    recs, sources = load_db()
    srcs = dict(sources)
    srcs["zinkle1997"] = replace(sources["zinkle1997"], citations=300)
    srcs["konobeyev2017"] = replace(sources["konobeyev2017"], citations=20)
    for f in ("C", "Fe99C1", "CaCO3"):
        a = {x.element: x for x in recommend(parse_formula(f), recs, sources)}["C"]
        b = {x.element: x for x in recommend(parse_formula(f), recs, srcs)}["C"]
        assert a.record.id == b.record.id and a.tier == b.tier
        assert b.record.source_id == "konobeyev2017" and b.record.value_eV == 69 and b.tier == "element"
    for f in ("SiC", "TiC"):
        r = {x.element: x for x in recommend(parse_formula(f), recs, srcs)}["C"]
        assert r.record.value_eV == 20 and r.tier in ("material", "family")
    assert {x.element: x for x in recommend(parse_formula("TiC"), recs, srcs)}["C"].tier == "family"
