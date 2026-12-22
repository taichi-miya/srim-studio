"""合金の微量元素に母相の E_d を流用する規則（本人決定 2026-12-11、core/ed/recommend.py）。

E_d の記録が無い元素で、at% がしきい（既定 1 at%）以下なら、母相（いちばん多い元素）のおすすめの記録から派生の値を作る。
数値はデータに写さない。おすすめ度は C まで・札「母相の値を流用」・出典は母相の記録のもの。主成分・化合物には使わない。
"""
from dataclasses import replace
from pathlib import Path

import pytest

from srim_studio.core.candinfo import ed_info, ed_tags
from srim_studio.core.ed import load_db, recommend
from srim_studio.core.ed.recommend import TRACE_MAX_AT_PCT, trace_note, trace_tag
from srim_studio.core.ed.srim_usage import load_srim_usage
from srim_studio.core.elements import parse_formula
from srim_studio.core.materials import _source_label
from srim_studio.core.references import label_index, resolve

NO_CACHE = Path("nonexistent")
F82H = "Fe89.95Cr8.51W0.607C0.42V0.209Si0.16Mn0.102N0.024Ni0.019Ta0.006"


@pytest.fixture(scope="module")
def db():
    return load_db(cache_path=NO_CACHE)


def _rec(formula, db, el, **kw):
    recs, srcs = db
    return next(r for r in recommend(parse_formula(formula), recs, srcs, "element_only", **kw) if r.element == el)


def test_trace_n_in_steel_uses_host_record(db):
    n, fe = _rec(F82H, db, "N"), _rec(F82H, db, "Fe")
    assert TRACE_MAX_AT_PCT == 1.0
    assert n.tier == "trace_host" and fe.tier == "element"
    d = n.record
    assert d.value_eV == fe.record.value_eV and d.source_id == fe.record.source_id and d.locator == fe.record.locator
    assert d.borrowed_from == fe.record.id and d.borrowed_host == "Fe" and d.element == "N"
    assert d.grade == "C" and trace_note() in d.grade_reason and trace_note() in n.reason
    assert d.id not in {r.id for r in db[0]}   # データには無い（規則で作る）


def test_host_change_flows_through(db):
    """数値を写していない：母相の記録の値を変えれば、派生の値も変わる。"""
    recs, srcs = db
    fe_id = _rec(F82H, db, "Fe").record.id
    recs2 = [replace(r, value_eV=44.0) if r.id == fe_id else r for r in recs]
    n = _rec(F82H, (recs2, srcs), "N")
    assert n.tier == "trace_host" and n.record.value_eV == 44.0


def test_threshold_and_disable(db):
    assert _rec("Fe97Cr1N2", db, "N").record is None                       # 2 at% は微量ではない
    assert _rec("Fe98.5Cr1N0.5", db, "N").tier == "trace_host"
    assert _rec("Fe98.5Cr1N0.5", db, "N", trace_max_at_pct=0).record is None   # 0 で使わない
    assert _rec("Fe97Cr1N2", db, "N", trace_max_at_pct=3).tier == "trace_host"


def test_never_for_major_constituents_or_ties(db):
    assert _rec("Fe60Xe40", db, "Xe").record is None          # 主成分には使わない
    assert _rec("Fe49.5Cr49.5N1", db, "N").record is None     # 母相が決まらない（同点）


def test_compounds_are_untouched(db):
    for f in ("TiN", "Si3N4", "GaN", "AlN", "BN", "ZrH2", "LiF"):
        for r in recommend(parse_formula(f), *db, "element_only"):
            assert r.tier != "trace_host", (f, r.element)


def test_elements_with_records_keep_their_own(db):
    for el in ("C", "B", "P", "S"):
        r = _rec(f"Fe98Cr1.5{el}0.5", db, el)
        assert r.tier == "element" and not r.record.borrowed_from, el


def test_ms4_oxygen_above_threshold(db):
    recs, srcs = db
    ms4 = ("C0.0497Cr2.355Fe0.1284Mo0.2491W1.612Co3.031Ta2.618Al12.18Nb0.0643Zr0.0917B0.0608Y0.5376Hf0.1607"
           "O1.382N0.0162Ni75.47")
    out = {r.element: r for r in recommend(parse_formula(ms4), recs, srcs, "element_only")}
    assert out["O"].record is None                                     # 1.38 at% > 1 at%
    assert out["N"].tier == "trace_host" and out["N"].record.borrowed_host == "Ni"


def test_tags_and_info_card(db):
    recs, srcs = db
    d = _rec(F82H, db, "N").record
    tags = ed_tags(d, srcs.get(d.source_id))
    assert any(t["text"] == trace_tag() for t in tags)
    info = ed_info(d, srcs.get(d.source_id))
    rows = {r["label"]: r["text"] for r in info["rows"]}
    assert trace_note() in rows["きまり"] and d.borrowed_from in rows["流用元"]
    assert info["grade"] == "C" and info["doi"] == srcs[d.source_id].doi


def test_references_cite_host_source(db):
    recs, srcs = db
    idx = label_index(recs, [], srcs)
    d = _rec(F82H, db, "N").record
    label = _source_label(d, srcs)
    assert label.endswith("（母相 Fe の値を流用）")
    assert resolve(label, idx, srcs) == d.source_id


def test_references_cite_usage_host_for_316ln(db):
    """316LN は Fe の値が SRIM 使用例（Feng 2025）から来る。N もその出典に戻る。"""
    recs, srcs = db
    usages = load_srim_usage()
    f = "Cr17.58Ni12.84C0.0648Mn1.406Si0.6926Mo1.35S0.0017P0.0144N0.6269Fe65.42"
    out = {r.element: r for r in recommend(parse_formula(f), recs, srcs, "element_only", usages)}
    assert out["Fe"].tier == "srim_usage" and out["N"].tier == "trace_host"
    n = out["N"].record
    assert n.source_id == out["Fe"].record.source_id and out["N"].usage_id == out["Fe"].usage_id
    label = _source_label(n, srcs)
    from srim_studio.core.ed.srim_usage import usage_ed_records
    all_recs = recs + [r for u in usages for r in usage_ed_records(u)]
    assert resolve(label, label_index(all_recs, [], srcs), srcs) == n.source_id


def test_config_threshold(tmp_path, monkeypatch):
    import json

    from srim_studio.core import config as cmod
    p = tmp_path / "config.json"
    monkeypatch.setattr(cmod, "config_path", lambda: p)
    assert cmod.load_config().ed_trace_max_at_pct == 1.0
    p.write_text(json.dumps({"ed_trace_max_at_pct": 0.5}), encoding="utf-8")
    assert cmod.load_config().ed_trace_max_at_pct == 0.5
    p.write_text(json.dumps({"ed_trace_max_at_pct": 50}), encoding="utf-8")
    assert cmod.load_config().ed_trace_max_at_pct == 1.0   # 範囲外は既定に戻す


def test_backend_lists_and_applies_borrowed_value(backend):
    mid = backend.create("material")
    assert backend.setLayerFormula(mid, 0, "Al98.5Y1O0.5") == ""
    c = backend.edCandidates(mid, 0, "O", "", "citations")
    top = c[0]
    assert top["id"].startswith("trace.O.from.") and top["recommended"] and top["grade"] == "C"
    assert top["label"] == "母相 Al の値を流用" and any(t["text"] == trace_tag() for t in top["tags"])
    o = next(a for a in backend.ws.materials[mid].layers[0].material.atoms if a.symbol == "O")
    al = next(a for a in backend.ws.materials[mid].layers[0].material.atoms if a.symbol == "Al")
    assert o.e_d == al.e_d and o.ed_source.endswith("（母相 Al の値を流用）") and top["applied"]
    other = next(x for x in c if not x["id"].startswith("trace."))
    assert backend.applyEdRecord(mid, 0, "O", other["id"]) == ""
    assert backend.applyEdRecord(mid, 0, "O", top["id"]) == ""
    o = next(a for a in backend.ws.materials[mid].layers[0].material.atoms if a.symbol == "O")
    assert o.e_d == al.e_d and o.ed_source.endswith("（母相 Al の値を流用）")
