"""材料ライブラリ（R39）：読み込み・値の解決（出典つきか要入力）・組成の換算・自分の材料への保存・検索。"""
import json
from dataclasses import replace

import pytest

from srim_studio.core.ed.model import load_db
from srim_studio.core.ed.srim_usage import load_srim_usage
from srim_studio.core.grades import RECOMMENDABLE
from srim_studio.core.library import (LIBRARY_PATH, NEEDS_INPUT, NO_RECORD_ED, LibraryContext, LibraryEntry, formula_text,
                                      load_library,
                                      resolve_all, resolve_entry, search, to_material, wt_to_at_pct)
from srim_studio.core.materials import Material, user_presets, user_presets_path
from srim_studio.core.params.model import load_params

MUST_HAVE = ["f82h", "eurofer97", "ma956", "pm2000", "ma957", "k3-ods", "k4-ods", "ss316l", "ss316ln", "a533b",
             "w", "w-3re", "w-5re", "w-5ta", "sic-3c", "sic-sic", "b4c", "zrb2", "tib2", "m23c6", "v", "v-4cr-4ti",
             "zircaloy-2", "zircaloy-4", "cr", "si", "ge", "graphite", "diamond", "al", "ti", "fe", "ni", "cu", "mo",
             "ta", "au", "ag", "pt", "al2o3-sapphire", "sio2-fused", "sio2-quartz", "mgo", "mgal2o4", "zro2-monoclinic",
             "ysz8", "y2o3", "hfo2", "ceo2", "uo2", "tho2", "tio2-rutile", "zno", "gan", "aln", "si3n4-alpha",
             "bn-hexagonal", "tic", "zrc", "lif", "be", "beo", "li2tio3", "li4sio4"]


@pytest.fixture(scope="module")
def ctx(tmp_path_factory):
    nocache = tmp_path_factory.mktemp("c") / "none.json"      # 利用者の引用数キャッシュを重ねない
    recs, srcs = load_db(cache_path=nocache)
    precs, psrcs = load_params(cache_path=nocache)
    return LibraryContext(recs, srcs, precs, psrcs, load_srim_usage())


@pytest.fixture(scope="module")
def lib():
    return load_library()


@pytest.fixture(scope="module")
def resolved(lib, ctx):
    return {r["id"]: r for r in resolve_all(lib[1], ctx, lib[0])}


def test_library_loads_with_categories(lib):
    cats, entries = lib
    ids = [e.id for e in entries]
    assert len(ids) == len(set(ids)) and len(ids) >= 80
    cat_ids = {c.id for c in cats}
    assert {e.category for e in entries} <= cat_ids
    assert all(any(e.category == c for e in entries) for c in cat_ids)
    assert set(MUST_HAVE) <= set(ids)


def test_library_json_holds_no_values():
    """数値（密度・E_d・結合エネルギー）は書かない。組成と相の手がかりだけ。"""
    text = LIBRARY_PATH.read_text(encoding="utf-8")
    for key in ('"e_d"', '"ed"', '"density_value"', '"lattice"', '"surface"', '"value"'):
        assert key not in text
    for e in json.loads(text)["entries"]:
        assert set(e.get("density", {})) <= {"phase", "host", "input"}
        assert e["composition"]["kind"] in ("formula", "density_host", "usage", "nominal", "missing")


def test_every_entry_is_sourced_or_needs_input(resolved, ctx):
    eds = {r.id: r for r in ctx.records}
    pids = {r.id: r for r in ctx.param_records}
    usage_ids = {u.id for u in ctx.usages}
    for r in resolved.values():
        missing = []
        if r["composition"]["status"] != "ok":
            missing.append("組成")
        for a in r["atoms"]:
            ed = a["ed"]
            if ed["status"] == "ok":
                assert ed["source"] and ed["grade"] in RECOMMENDABLE, (r["id"], a["symbol"])
                rid = ed.get("borrowed_from") or ed["record_id"]   # 微量元素は母相の記録（本人決定 2026-12-11）
                assert rid in eds or ed["usage_id"] in usage_ids, (r["id"], a["symbol"])
                if ed["tier"] == "trace_host":
                    assert ed["grade"] == "C" and a["at_pct"] <= ctx.trace_max_at_pct, (r["id"], a["symbol"])
            else:
                assert ed["status"] == NEEDS_INPUT and ed["value"] is None   # 既定の 25 eV で埋めない
                missing.append(f"E_d（{a['symbol']}）")
        d = r["density"]
        if d["status"] == "ok":
            assert d["source"] and (d["record_id"] in pids or d.get("usage_id") in usage_ids), r["id"]
            if d["record_id"]:
                assert pids[d["record_id"]].grade in RECOMMENDABLE
        else:
            assert d["status"] == NEEDS_INPUT and d["value"] is None and d["reason"]
            missing.append("密度")
        assert r["missing"] == missing, r["id"]
        assert r["status"] == ("complete" if not missing else "needs_input")


def test_selectors_point_at_existing_records(lib, ctx):
    from srim_studio.core.params.model import phase_key
    pids = {r.id for r in ctx.param_records}
    uids = {u.id for u in ctx.usages}
    for e in lib[1]:
        c = e.composition
        if c["kind"] == "density_host":
            assert c["record"] in pids, e.id
        if c["kind"] == "usage":
            assert c["usage"] in uids, e.id
        if e.density.get("phase"):
            assert any(phase_key(r).lower() == e.density["phase"].lower() for r in ctx.param_records
                       if r.param == "density"), e.id


def test_phase_selector_picks_that_phase(resolved):
    assert resolved["sio2-quartz"]["density"]["value"] == pytest.approx(2.65)
    assert resolved["sio2-fused"]["density"]["value"] == pytest.approx(2.2)
    assert resolved["sic-tyranno-sa3"]["density"]["value"] == pytest.approx(3.1)   # 使用例の 3.21 より相の指定が先
    assert resolved["graphite-ig110"]["density"]["value"] == pytest.approx(1.7617)
    assert resolved["sic-sic"]["density"]["status"] == NEEDS_INPUT
    assert resolved["ss316l"]["density"]["record_id"].startswith("density.316l.")


def test_usage_tier_first_when_composition_matches(resolved):
    a = {x["symbol"]: x["ed"] for x in resolved["sic-3c"]["atoms"]}
    assert a["Si"]["tier"] == "srim_usage" and a["Si"]["usage_id"]
    assert resolved["sic-3c"]["usage_id"] == a["Si"]["usage_id"]


def test_display_snapshot(resolved):
    """表示用の数のスナップショット（データを直したら合わせて直す）。"""
    snap = {"al2o3-sapphire": (3.987, {"Al": 47.5, "O": 21.0}), "w": (19.258, {"W": 90.0}),
            "y2o3": (5.032, {"Y": 25.0, "O": 28.0})}
    for i, (rho, eds) in snap.items():
        r = resolved[i]
        assert r["density"]["value"] == pytest.approx(rho)
        assert {a["symbol"]: a["ed"]["value"] for a in r["atoms"]} == pytest.approx(eds)


def test_data_updates_flow_through(lib, ctx):
    """値を写さず記録を引くので、データの値を変えるとライブラリの値も変わる。"""
    e = next(x for x in lib[1] if x.id == "sio2-quartz")
    rid = resolve_entry(e, ctx)["density"]["record_id"]
    changed = [replace(r, value=2.7) if r.id == rid else r for r in ctx.param_records]
    assert resolve_entry(e, replace(ctx, param_records=changed))["density"]["value"] == 2.7
    si = next(a for a in resolve_entry(e, ctx)["atoms"] if a["symbol"] == "Si")["ed"]["record_id"]
    recs = [replace(r, value_eV=99.0) if r.id == si else r for r in ctx.records]
    out = resolve_entry(e, replace(ctx, records=recs))
    assert next(a for a in out["atoms"] if a["symbol"] == "Si")["ed"]["value"] == 99.0


def test_composition_conversions(resolved):
    assert wt_to_at_pct({"Al": 52.925, "O": 47.075}, {"Al": 26.982, "O": 15.999}) == pytest.approx(
        {"Al": 40.0, "O": 60.0}, abs=0.01)
    at = wt_to_at_pct({"V": 92, "Cr": 4, "Ti": 4}, {"V": 50.9415, "Cr": 51.9961, "Ti": 47.867})
    assert sum(at.values()) == pytest.approx(100)
    v = resolved["v-4cr-4ti"]
    assert {a["symbol"]: a["at_pct"] for a in v["atoms"]} == pytest.approx(at, abs=0.01)
    assert v["composition"]["given"] == {"V": 92.0, "Cr": 4.0, "Ti": 4.0}
    assert formula_text({"Si": 1.0, "O": 2.0}) == "SiO2"
    # 使用例の組成（wt% から at%）は合計 100、0 の元素は入れない
    for i in ("ss316l", "ss316ln", "ni-ods-ms4"):
        ats = [a["at_pct"] for a in resolved[i]["atoms"]]
        assert sum(ats) == pytest.approx(100, abs=0.01) and min(ats) > 0
    f82h = resolved["f82h"]["composition"]
    assert f82h["formula"].startswith("Fe89.95Cr8.51") and f82h["record_id"] == "density.F82H.jaeri"


MISSING = LibraryEntry("test-missing", "組成なし", "steel", {"kind": "missing", "note": "試料の分析値を入れる。"})
DENSITY_INPUT = LibraryEntry("test-al-input", "Al（密度は試料ごと）", "metal", {"kind": "formula", "formula": "Al"},
                             density={"input": True})


def test_missing_composition_is_needs_input(ctx):
    r = resolve_entry(MISSING, ctx)
    assert r["atoms"] == [] and r["missing"][:1] == ["組成"] and r["composition"]["note"]


def test_gap_study_compositions(resolved):
    """ジルカロイ・A533B・K3・K4 は文献調査（2026-12-11）の wt%。規格・公称と分析値を分け、範囲と出典は notes に残す。"""
    want = {"zircaloy-2": "nominal", "zircaloy-4": "nominal", "a533b": "nominal", "k3-ods": "analysed",
            "k4-ods": "nominal"}
    for i, origin in want.items():
        r = resolved[i]
        assert r["composition"]["status"] == "ok" and r["composition"]["origin"] == origin, i
        assert r["composition"]["basis"] == "wt" and "組成" not in r["missing"], i
        assert sum(a["at_pct"] for a in r["atoms"]) == pytest.approx(100, abs=0.01)
    assert resolved["k3-ods"]["composition"]["source"].startswith("分析値")
    assert "1.20-1.70" in resolved["zircaloy-4"]["notes"] and "R60804" in resolved["zircaloy-4"]["notes"]
    assert resolved["zircaloy-4"]["density"]["record_id"] == "density.zircaloy4.ati2015"
    for i in ("zircaloy-2", "a533b", "k3-ods", "k4-ods"):  # 出典のある密度が無いものは作らない
        assert resolved[i]["density"]["status"] == NEEDS_INPUT, i


def test_search(resolved):
    rs = list(resolved.values())
    steel = search(rs, category="steel")
    assert {r["id"] for r in steel} >= {"f82h", "eurofer97", "ss316l"}
    assert all(r["category"] == "steel" for r in steel)
    w = search(rs, element="W")
    assert {"w", "w-3re", "f82h"} <= {r["id"] for r in w}
    assert {r["id"] for r in search(rs, query="ｓａｐｐｈｉｒｅ")} == {"al2o3-sapphire"}   # 全角・大小を無視
    assert "sic-sic" in {r["id"] for r in search(rs, query="sicf/sic")}
    assert all("ODS" in r["tags"] for r in search(rs, tag="ODS"))
    assert search(rs, category="steel", element="W", query="eurofer")[0]["id"] == "eurofer97"
    assert all(r["status"] == "needs_input" for r in search(rs, status="needs_input"))


def test_to_material(resolved, ctx, atom_mini):
    m = to_material(resolved["al2o3-sapphire"], atom_mini)
    assert m.formula == "Al2O3" and m.density == pytest.approx(3.987) and m.density_source   # 使用例の組
    assert m.library_id == "al2o3-sapphire"
    assert [(a.symbol, a.stoich) for a in m.atoms] == [("Al", 2.0), ("O", 3.0)]
    assert all(a.ed_source for a in m.atoms)
    assert Material.from_dict(m.to_dict()) == m
    al = to_material(resolve_entry(DENSITY_INPUT, ctx), atom_mini)       # 密度が要入力：1.0・出典なし、メモに要入力
    assert al.density == 1.0 and al.density_source == "" and "要入力" in al.note
    zrh2 = to_material(resolved["zrh2"], {**atom_mini, "Zr": atom_mini["Y"]})   # Zr の原子データは仮（E_d の扱いだけ見る）
    h = next(a for a in zrh2.atoms if a.symbol == "H")
    assert (h.e_d, h.ed_source) == (25.0, NO_RECORD_ED) and "E_d（H）" in zrh2.note
    with pytest.raises(ValueError):
        to_material(resolve_entry(MISSING, ctx), atom_mini)
    with pytest.raises(ValueError):
        to_material(resolved["f82h"], atom_mini)      # 原子データに無い元素


def test_old_material_dict_without_library_id():
    d = Material("x", "Al", 2.7, []).to_dict()
    d.pop("library_id")
    assert Material.from_dict(d).library_id == ""


# ---- Backend.library ----

def test_backend_library_api(backend):
    lib = backend.library
    cats = lib.categories()
    assert sum(c["count"] for c in cats) == len(lib.search("", "", "", ""))
    rows = lib.search("", "oxide", "Al", "")
    assert "al2o3-sapphire" in [r["entryId"] for r in rows]
    row = next(r for r in rows if r["entryId"] == "al2o3-sapphire")
    assert row["status"] == "complete" and row["densityText"].startswith("3.98")
    e = lib.entry("al2o3-sapphire")
    assert e["density"]["source"] and e["density"]["usage_id"] == e["usage_id"]   # 論文の値の組（密度も）
    assert all(a["ed"]["source"] for a in e["atoms"])
    assert lib.entry("nope") == {}
    assert "ODS" in lib.tags()


def test_backend_copy_edit_save_to_mine(backend, tmp_path):
    lib = backend.library
    n0 = len(backend.ws.materials)
    mid = lib.createMaterial("al2o3-sapphire")
    assert mid and len(backend.ws.materials) == n0 + 1 and backend.selection == [mid]
    m = backend.ws.materials[mid]
    assert m.layers[0].material.library_id == "al2o3-sapphire"
    backend.undo()
    assert mid not in backend.ws.materials
    backend.redo()
    m = backend.ws.materials[mid]
    # 編集してから自分の材料に保存する
    m.name = "my sapphire"
    m.layers[0].material.density = 3.99
    with_signal = []
    lib.mineChanged.connect(lambda: with_signal.append(1))
    assert lib.saveToMine(mid) == ""
    assert with_signal
    mine = {x["name"]: x for x in lib.mine()}
    assert mine["my sapphire"]["density"] == 3.99 and mine["my sapphire"]["libraryId"] == "al2o3-sapphire"
    assert user_presets()[0].name == "my sapphire"
    assert str(tmp_path) in str(user_presets_path())        # 本物の利用者ファイルには書かない
    mid2 = lib.createFromMine("my sapphire")
    assert backend.ws.materials[mid2].layers[0].material.density == 3.99
    assert lib.deleteMine("my sapphire") == "" and lib.mine() == []
    assert lib.deleteMine("my sapphire") != ""


def test_backend_create_needs_input_and_errors(backend, monkeypatch):
    lib = backend.library
    monkeypatch.setattr(lib, "_entries", list(lib._entries) + [MISSING, DENSITY_INPUT])
    lib._cache = None
    mid = lib.createMaterial("test-al-input")
    assert mid and "要入力" in backend.notice["text"]
    assert backend.ws.materials[mid].layers[0].material.density == 1.0
    assert lib.createMaterial("test-missing") == "" and backend.notice["tone"] == "danger"
    assert lib.createMaterial("nope") == ""
    backend._atomdata = None
    assert lib.createMaterial("al2o3-sapphire") == "" and "SRIM" in backend.notice["text"]
    two = backend.create("material")
    backend.addLayer(two)
    assert lib.saveToMine(two) != ""


def test_doc_is_current(lib, ctx):
    """docs/material_library.md は scripts/build_material_library.py の出力のまま（データを直したら作り直す）。"""
    import importlib.util
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location("build_material_library", root / "scripts" / "build_material_library.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    text = mod.doc_text(lib[0], resolve_all(lib[1], ctx, lib[0]), ctx.policy)
    assert (root / "docs" / "material_library.md").read_text(encoding="utf-8") == text


@pytest.mark.parametrize("entry_id, formula", [("al2o3-sapphire", "Al2O3"), ("sio2-quartz", "SiO2"), ("y2o3", "Y2O3"),
                                               ("mullite", "Al6Si2O13"), ("yag", "Y3Al5O12"), ("si", "Si")])
def test_agrees_with_new_material_path(resolved, ctx, atom_mini, entry_id, formula):
    """化学式から作る材料（material_from_formula、密度は文献のおすすめ）と同じ密度・E_d・出典になる。"""
    from srim_studio.core.materials import material_from_formula
    ref = material_from_formula("x", formula, None, atom_mini, ctx.records, ctx.sources, ctx.policy,
                                ctx.param_records, ctx.param_sources, ctx.usages, ctx.tol_at_pct)
    m = to_material(resolved[entry_id], atom_mini)
    assert (m.density, m.density_source) == (ref.density, ref.density_source)
    assert [(a.symbol, a.e_d, a.ed_source) for a in m.atoms] == [(a.symbol, a.e_d, a.ed_source) for a in ref.atoms]
