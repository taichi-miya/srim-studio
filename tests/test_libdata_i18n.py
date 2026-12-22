"""材料ライブラリの分類・名前・短い名前・副題・相・タグ・説明が辞書（libdata）を通る（4 冊目 Task 2）。

library.json は id と言語に依らない値だけを持つ。作業へ足した物の名前とメモは足した時の言語で作り、以後は利用者のデータ（設計書 §6.6）。
"""
import importlib.util
import json
from pathlib import Path

import pytest

from srim_studio import i18n
from srim_studio.core import library
from srim_studio.core.elements import SYMBOLS, Element
from srim_studio.core.library import LIBRARY_PATH, LibraryContext, load_library, resolve_all, search

from i18n_residue_scan import has_japanese

ROOT = Path(__file__).resolve().parent.parent
LOCALES = ROOT / "srim_studio" / "i18n" / "locales"
RAW = json.loads(LIBRARY_PATH.read_text(encoding="utf-8"))
ENTRY_IDS = [e["id"] for e in RAW["entries"]]
CATEGORY_IDS = [c["id"] for c in RAW["categories"]]
TAG_IDS = sorted({t for e in RAW["entries"] for t in e["tags"]})
REQUIRED = ("name", "title", "phase")
OPTIONAL = ("subtitle", "notes", "text", "composition_note")


def _catalog(lang):
    return json.loads((LOCALES / lang / "libdata.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def ctx(tmp_path_factory):
    return LibraryContext.bundled(cache_path=tmp_path_factory.mktemp("c") / "none.json")


def _resolved(ctx):
    cats, entries = load_library()
    return resolve_all(entries, ctx, cats)


def test_library_json_has_no_display_text():
    data = {k: v for k, v in RAW.items() if k != "about"}
    assert not has_japanese(json.dumps(data, ensure_ascii=False))
    for c in RAW["categories"]:
        assert set(c) == {"id"}, c
    for e in RAW["entries"]:
        assert not {"name", "title", "subtitle", "phase_ja", "notes"} & set(e), e["id"]
        assert not {"text", "note"} & set(e["composition"]), e["id"]


def test_libdata_keys_match_data():
    ja, en_ = _catalog("ja"), _catalog("en")
    assert set(ja) == set(en_)
    assert all(t.isascii() for t in TAG_IDS)
    assert {k for k in ja if k.startswith("libdata.category.")} == {f"libdata.category.{c}" for c in CATEGORY_IDS}
    assert {k for k in ja if k.startswith("libdata.tag.")} == {f"libdata.tag.{t}" for t in TAG_IDS}
    rest = [k for k in ja if not k.startswith(("libdata.category.", "libdata.tag."))]
    for k in rest:
        _, eid, field = k.split(".")
        assert eid in ENTRY_IDS and field in REQUIRED + OPTIONAL, k
    assert {f"libdata.{e}.{f}" for e in ENTRY_IDS for f in REQUIRED} <= set(rest)
    for e in RAW["entries"]:      # 組成の文（text）は公称組成の材料に要る
        if e["composition"]["kind"] == "nominal":
            assert f"libdata.{e['id']}.text" in ja, e["id"]
    for k, v in en_.items():
        assert not has_japanese(v), (k, v)


def test_japanese_values_unchanged(ctx):
    rs = {r["id"]: r for r in _resolved(ctx)}
    r = rs["al2o3-sapphire"]
    assert (r["name"], r["title"], r["subtitle"], r["phase"], r["categoryLabel"]) == (
        "Al2O3（サファイア・α-アルミナ）", "Al2O3", "サファイア・α-アルミナ", "コランダム（α）", "酸化物・セラミックス")
    assert r["tags"] == ["アルミナ", "単結晶"] and r["notes"] == ""
    assert rs["sic-sic"]["subtitle"] == "" and rs["sic-sic"]["name"] == "SiC/SiC 複合材"
    assert rs["k3-ods"]["composition"]["source"].startswith("分析値 K3 分析値 C0.08")


def test_library_names_english(en, ctx):
    assert library.display("al2o3-sapphire", "name") == "Al2O3 (sapphire, α-alumina)"
    assert library.display("al2o3-sapphire", "subtitle") == "Sapphire, α-alumina"
    assert library.display("sic-sic", "subtitle") == ""
    assert library.display("nope", "name") == ""
    bad = []
    for r in _resolved(ctx):
        shown = [r[k] for k in ("name", "title", "subtitle", "phase", "notes", "categoryLabel")] + r["tags"]
        shown += [r["composition"].get("source", ""), r["composition"].get("note", "")]
        if r["composition"].get("kind") in ("usage", "density_host"):    # 出典の文献名（保存の形・文献データ）は訳さない
            shown.remove(r["composition"]["source"])
        bad += [(r["id"], x) for x in shown if has_japanese(x)]
    assert not bad, bad[:10]


def test_library_search_both_languages(en, ctx):
    def ids(q, **kw):
        return {r["id"] for r in search(_resolved(ctx), q, **kw)}

    for lang in ("en", "ja"):
        i18n.set_language(lang)
        assert "al2o3-sapphire" in ids("アルミナ")
        assert "al2o3-sapphire" in ids("sapphire")
        assert "sio2-fused" in ids("溶融石英") and "sio2-fused" in ids("fused silica")
        assert "w-1re" in ids("W 合金") and "w-1re" in ids("W alloy")
        assert ids("", tag="ODS") and ids("", tag="ods") == ids("", tag="ODS")


@pytest.fixture
def full_atoms(backend, atom_mini, monkeypatch):
    """原子データに全元素がある Backend（atom_mini に無い元素は仮の値）。"""
    p = next(iter(atom_mini.values()))
    out = dict(atom_mini)
    for i, s in enumerate(sorted(SYMBOLS)):
        out.setdefault(s, Element(i + 1, s, s, p.mai_mass, p.natural_weight, p.density, p.heat_subl))
    monkeypatch.setattr(backend, "_atomdata", out)


def _backend_ids(b, q):
    return {r["entryId"] for r in b.library.search(q, "", "", "")}


def test_backend_texts_follow_language(backend):
    lib = backend.library
    ja_cats = [c["label"] for c in lib.categories()]
    assert ja_cats[0] == "酸化物・セラミックス" and "単結晶" in lib.tags()
    i18n.set_language("en")
    try:
        assert not any(has_japanese(c["label"]) for c in lib.categories())
        assert not any(has_japanese(t) for t in lib.tags())
        assert lib.entry("al2o3-sapphire")["name"] == "Al2O3 (sapphire, α-alumina)"
        assert "al2o3-sapphire" in _backend_ids(backend, "アルミナ")
    finally:
        i18n.set_language("ja")
    assert [c["label"] for c in lib.categories()] == ja_cats


@pytest.mark.parametrize("entry_id", ["sic-sic", "k3-ods", "ysz3"])
def test_added_material_named_in_current_language(backend, full_atoms, en, entry_id):
    mid = backend.library.createMaterial(entry_id)
    assert mid
    mo = backend.ws.materials[mid]
    m = mo.layers[0].material
    for text in (mo.name, m.name, mo.note, m.note):
        assert not has_japanese(text), text
    assert m.library_id == entry_id
    if entry_id != "ysz3":
        assert "Input required: " in m.note
    i18n.set_language("ja")      # 足した後は利用者のデータ。言語を変えても訳し直さない
    assert backend.ws.materials[mid].name == mo.name and not has_japanese(mo.layers[0].material.note)


def test_added_material_japanese_unchanged(backend, full_atoms):
    mid = backend.library.createMaterial("sic-sic")
    m = backend.ws.materials[mid].layers[0].material
    assert m.name == "SiC/SiC 複合材"
    assert m.note == "密度は気孔率と繊維・界面相で変わるので、試料の値を入れる（要入力）。 要入力: 密度"


def test_old_library_material_opens_in_english(backend, tmp_path):
    """旧い版で足した材料（日本語の名前・メモ・library_id）を English で開く。"""
    from srim_studio.core.workspace import Workspace
    mid = backend.library.createMaterial("al2o3-sapphire")
    backend.ws.materials[mid].layers[0].material.note = "要入力: 密度"
    backend.ws.save()
    i18n.set_language("en")
    try:
        ws = Workspace(backend.ws.path)
        assert ws.load() is None
        m = ws.materials[mid]
        assert m.name == "Al2O3（サファイア・α-アルミナ）" and m.layers[0].material.note == "要入力: 密度"
        lid = m.layers[0].material.library_id
        assert lid == "al2o3-sapphire"
        assert backend.library.entry(lid)["name"] == "Al2O3 (sapphire, α-alumina)"
    finally:
        i18n.set_language("ja")


def test_applied_candidate_same_in_both_languages(backend, full_atoms):
    """MgO は密度・E_d の記録から、Al2O3（サファイア）は SRIM 使用例の組から値が入る。どちらの印も言語で変わらない。"""
    def applied(mid):
        symbols = [a.symbol for a in backend.ws.materials[mid].layers[0].material.atoms]
        rows = {"density": backend.paramCandidates(mid, 0, "density", ""),
                "usage": backend.srimUsageSets(mid, 0)}
        for sym in symbols:
            rows[sym] = backend.edCandidates(mid, 0, sym, "", "")
        return {k: [r["id"] for r in v if r["applied"]] for k, v in rows.items()}

    got = {}
    for lang in ("ja", "en"):
        i18n.set_language(lang)
        try:
            got[lang] = [applied(backend.library.createMaterial(e)) for e in ("mgo", "al2o3-sapphire")]
        finally:
            i18n.set_language("ja")
    assert got["ja"] == got["en"]
    mgo, sapphire = got["ja"]
    assert mgo["density"] and mgo["Mg"] and mgo["O"], mgo
    assert sapphire["usage"], sapphire


def test_build_script_keeps_display_text_out(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("build_material_library", ROOT / "scripts" / "build_material_library.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out, doc = tmp_path / "library.json", tmp_path / "material_library.md"
    out.write_text(json.dumps(RAW, ensure_ascii=False, indent=2), encoding="utf-8")   # 別の書式 → 必ず書き直す
    monkeypatch.setattr(mod, "LIBRARY_PATH", out)
    monkeypatch.setattr(mod, "DOC", doc)
    monkeypatch.setattr(mod, "ROOT", tmp_path)
    monkeypatch.setattr("sys.argv", ["build", "--atomdata", str(tmp_path / "none")])
    monkeypatch.setattr("sys.stdout.reconfigure", lambda **kw: None, raising=False)
    i18n.set_language("en")      # 画面の言語に関係なく、表は日本語・データに表示の文は無い
    try:
        assert mod.main() == 0
    finally:
        i18n.set_language("ja")
    assert out.read_text(encoding="utf-8") == LIBRARY_PATH.read_text(encoding="utf-8")   # 書き直した中身が同じ
    data = json.loads(out.read_text(encoding="utf-8"))
    data.pop("about")
    assert not has_japanese(json.dumps(data, ensure_ascii=False))
    assert doc.read_text(encoding="utf-8") == (ROOT / "docs" / "material_library.md").read_text(encoding="utf-8")


def test_import_script_keeps_display_text_out():
    spec = importlib.util.spec_from_file_location("import_library_gap_study",
                                                  ROOT / "scripts" / "import_library_gap_study.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    entry = {"id": "a533b", "composition": {}}
    mod.library_entry(entry, {"composition": {"basis": "wt", "values": {"Fe": 1}, "text": "日本語", "at_pct": {}},
                              "notes": "日本語のメモ"})
    assert not has_japanese(json.dumps(entry, ensure_ascii=False))


def test_library_search_american_spelling_still_hits(en, ctx):
    """表示は英国式（aluminium・fibre。用語集 §4）。米国式の綴りは別名で当たる。"""
    rs = _resolved(ctx)

    def ids(q):
        return {r["id"] for r in search(rs, q)}

    assert not any("aluminum" in r["name"].lower() or "fiber" in r["name"].lower() for r in rs)
    assert {"al", "aln"} <= ids("aluminum") and {"al", "aln"} <= ids("aluminium")
    fibres = {"sic-tyranno-sa3", "sic-hi-nicalon-s"}
    assert fibres <= ids("fiber") and fibres <= ids("fibre")
