"""文献データの locator の英語化と、旧い日本語の locator を含む保存済みの出典（core/locator_alias.py）。"""
import json
from pathlib import Path

import pytest

from i18n_residue_scan import has_fullwidth_punct, has_japanese
from srim_studio.app.sourcetext import source_display
from srim_studio.core.locator_alias import LOCATOR_EN, english_locator, legacy_label_map, modern_label, same_cited
from srim_studio.core.materials import PRESETS_PATH, Material
from srim_studio.core.references import collect, default_db, label_index, resolve
from srim_studio.core.sources import split_trace
from srim_studio.core.workspace import _inp_from_dict

ROOT = Path(__file__).resolve().parent.parent
DATA = ["params/data/binding.json", "params/data/density.json", "params/data/literature2026_density.json",
        "params/data/phase2026_density.json", "ed/data/literature2026_ed.json", "ed/data/srim_usage.json"]
OLD_SI = "Ziegler 2010 SRIM 同梱デモ Trim.d10 (Si: 15/2/4.7)"
NEW_SI = "Ziegler 2010 SRIM bundled demo Trim.d10 (Si: 15/2/4.7)"
OLD_F82H = "芝 清之 1997 4.2.1 節 密度 (p. 29)"
NEW_F82H = "芝 清之 1997 Sec. 4.2.1, density (p. 29)"
OLD_FE = "ASTM International 1994 原典未確認"
# 英語にする前の版（main 38e6fd5）が実際に材料に書いた文字列 → 出典 id（別名の表と同じ関数で作らない、書き写した正解）
WRITTEN_BEFORE = {
    OLD_SI: "ziegler2010",
    "Ziegler 2010 SRIM 同梱デモ Trim.d09 (Ni: 25/3/4.46)": "ziegler2010",
    "Anthony 2001 Vol. II, Quartz, 格子定数 + CIAAW 原子量": "hom2001",
    "Anthony 2001 Vol. III, Corundum, D(meas.) 3.98-4.10 の下限": "hom2001",
    "Anthony 2001 Vol. II, Mullite, セル + 3:2 組成": "hom2001",
    "Anthony 2001 Vol. III, Baddeleyite, 格子定数": "hom2001",
    OLD_FE: "astm_e693_94",
    "Plansee 原典未確認": "plansee_pm2000",
    "Regle 1994 原典未確認": "regle1994",
    "Tavassoli 2004 原典未確認": "tavassoli_disdc2004",
    "Hauck 2024 原典未確認 (GaN)": "hauck2024",
    "Hauck 2024 原典未確認": "hauck2024",
    "Wright & Lehmann 1981 原典未確認（温度は原典の題名から）": "wright1981",
    "Gomes de Mesquita 1967 Table 1 p.610（4H の行なし）": "gomesdemesquita1967",
    "Wyckoff 1963 Vol.1（COD の書誌では p.7＝章頭の可能性）・原典未確認": "wyckoff1963",
    "Wyckoff 1963 Vol.1（COD 書誌 p.7）・原典未確認": "wyckoff1963",
    "Wyckoff 1963 Vol.1（COD 書誌 p.85）・原典未確認": "wyckoff1963",
    "Urban & Yoshida 1981 原典の抄録に 19 eV なし（本文未確認）": "urban1981",
}


def _records(files):
    for f in files:
        for r in json.loads((ROOT / "srim_studio" / "core" / f).read_text(encoding="utf-8")):
            yield f, r


@pytest.fixture(scope="module")
def db():
    return default_db()


@pytest.fixture(scope="module")
def idx(db):
    return label_index(*db)


# ---- データと表 ----

def test_no_japanese_locator_in_data():
    """かな・漢字・全角の記号が無い（en ダッシュは可）。"""
    assert not [(f, r["id"], r["locator"]) for f, r in _records(DATA)
                if has_japanese(r["locator"]) or has_fullwidth_punct(r["locator"])]


def test_alias_table_covers_49_records():
    hits = [r for _, r in _records(DATA) if r["locator"] in LOCATOR_EN.values()]
    # 原典を確かめて locator（「original not checked」など）を本当のページに直すと、この数は減る（正しい変更なので数を直す。
    # その記録の旧いラベルは別名の表から作れなくなるので、WRITTEN_BEFORE の行も見直す）
    assert len(hits) == 49
    assert len([k for k in LOCATOR_EN if has_japanese(k)]) == 17        # 英訳を直した時の前の英語の行は数えない
    assert not [v for v in LOCATOR_EN.values() if has_japanese(v) or has_fullwidth_punct(v)]


def test_english_locator_for_scripts():
    assert english_locator("原典未確認") == "original not checked"
    assert english_locator("Table 2 p.170") == "Table 2 p.170"


def test_presets_sources_are_current_labels(idx):
    """presets.json の出典（流用の末尾を外した本体）は、同梱の記録から今のアプリが作る文字列のどれか。"""
    bad = []
    for p in json.loads(PRESETS_PATH.read_text(encoding="utf-8")):
        srcs = [p["density_source"]] + [a.get(k) for a in p["atoms"] for k in ("ed_source", "lattice_source", "surface_source")]
        bad += [(p["name"], s) for s in srcs if s and split_trace(s)[0] not in idx]
    assert not bad


# ---- 旧い出典の文字列 ----

def test_labels_written_by_old_versions_are_in_the_map(db, idx):
    m = legacy_label_map()
    for old, sid in WRITTEN_BEFORE.items():
        assert m[old] in idx, old
        assert resolve(old, idx, db[2]) == idx[m[old]], old
        assert idx[m[old]] == sid, old


def test_old_label_resolves_to_same_source(db, idx):
    m = legacy_label_map()
    assert m
    for old, new in m.items():
        assert resolve(old, idx, db[2]) == resolve(new, idx, db[2]) is not None, old


def test_modern_label_and_same_cited():
    assert modern_label(OLD_SI) == NEW_SI and modern_label(NEW_SI) == NEW_SI
    trace = "（母相 Fe の値を流用）"
    assert modern_label(OLD_FE + trace) == modern_label(OLD_FE + " (host Fe value)") == "ASTM International 1994 original not checked" + trace
    # 表に無い文字列は 1 文字も変えない（利用者が打った出典・手入力・空）
    for s in ("手入力", "manual", "", " 自分のノート 原典未確認 ", "Konobeyev 2017 Table 4 (host Fe value)"):
        assert modern_label(s) == s
    assert modern_label(None) == ""
    assert same_cited(OLD_SI, NEW_SI) and same_cited(NEW_SI, OLD_SI) and same_cited("manual", "手入力")
    assert not same_cited(OLD_SI, "Ziegler 2010 SRIM bundled demo Trim.d09 (Ni: 25/3/4.46)")
    assert not same_cited(None, NEW_SI) and not same_cited("", NEW_SI)


def test_unreadable_database_does_not_stick(monkeypatch):
    """データが読めない時は旧い文字列のまま（例外にしない）。読めるようになれば引ける。"""
    from srim_studio.core import references

    def broken():
        raise OSError("x")
    legacy_label_map.cache_clear()
    with monkeypatch.context() as mp:
        mp.setattr(references, "default_db", broken)
        assert modern_label(OLD_SI) == OLD_SI
    assert modern_label(OLD_SI) == NEW_SI


def test_old_label_displayed_as_current():
    assert source_display(OLD_SI) == source_display(modern_label(OLD_SI)) == NEW_SI
    assert source_display(OLD_FE + " (host Fe value)") == "ASTM International 1994 original not checked（母相 Fe の値を流用）"
    assert source_display(" 自分のノート ") == " 自分のノート "


# ---- 画面（候補の「適用中」・既定値の札・結果） ----

def _put(b, mat: Material) -> str:
    mid = b.create("material")
    b.ws.materials[mid].layers[0].material = mat
    return mid


def _preset(name: str) -> Material:
    return Material.from_dict(next(p for p in json.loads(PRESETS_PATH.read_text(encoding="utf-8")) if p["name"] == name))


def _applied(rows):
    return [r for r in rows if r["applied"]]


def _with_old_sources(b) -> tuple[str, str]:
    """(SiC、F82H)。どちらも旧い locator の出典を持つ。"""
    sic = b.create("material")
    assert b.setLayerFormula(sic, 0, "Si") == ""
    si = b.ws.materials[sic].layers[0].material.atoms[0]
    si.lattice, si.lattice_source = 2.0, OLD_SI
    f82h = _preset("F82H")
    f82h.density_source = OLD_F82H
    fe = next(a for a in f82h.atoms if a.symbol == "Fe")
    rec = next(r for r in b._records if r.id == "lit.fe.Fe.nordlund2006.averaged")
    fe.e_d, fe.ed_source = rec.value_eV, OLD_FE
    return sic, _put(b, f82h)


def test_old_label_still_applied(backend):
    sic, f82h = _with_old_sources(backend)
    for rows, cite in ((backend.paramCandidates(sic, 0, "e_lattice", "Si"), NEW_SI),
                       (backend.paramCandidates(f82h, 0, "density", ""), NEW_F82H),
                       (backend.edCandidates(f82h, 0, "Fe", "", "citations"), "ASTM International 1994 original not checked")):
        hit = _applied(rows)
        assert len(hit) == 1 and hit[0]["citation"] == cite


def test_old_binding_is_still_the_srim_default(backend):
    sic, _ = _with_old_sources(backend)
    ly = backend.ws.materials[sic].layers[0]
    a = backend._layer_info(sic, 0, ly)["atoms"][0]
    assert a["latticeDefault"] and a["latticeSource"] == NEW_SI          # 画面は候補の札と同じ今の文
    assert ly.material.atoms[0].lattice_source == OLD_SI                 # 保存した文字列はそのまま


def test_result_inspector_merges_old_and_new(backend):
    from types import SimpleNamespace

    from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput
    atoms = [TargetAtom("Fe", 26, 55.85, 0.5, 40.0, 1.2, 4.3, ed_source=s) for s in (OLD_FE, modern_label(OLD_FE))]
    inp = TrimInput(Beam("He", 2, 4.0, 3000.0), [Layer("Fe", 10000.0, 7.87, atoms)], 100)
    backend._results["r1"] = SimpleNamespace(id="r1", title="t", created_at="", n_ions=100, summary={}, path=Path("."),
                                             methods="", inp=inp, spec=None)
    backend._result_details = lambda r: {}
    assert [e["source"] for e in backend._result_inspector("r1")["ed"]] == [modern_label(OLD_FE)]


def test_old_snapshot_is_the_same_material():
    """実行した条件（旧い locator）と、候補を入れ直した今の材料（英語の locator）は同じ材料とみなす。"""
    from srim_studio.core.workspace import _material_key
    old, new = _preset("F82H"), _preset("F82H")
    old.density_source, new.density_source = OLD_F82H, NEW_F82H
    assert _material_key(old) == _material_key(new)


def test_old_label_kept_on_load_and_save(backend):
    """旧い locator の出典を持つ workspace.json を読んで保存し直しても、出典の文字列は 1 文字も変わらない。"""
    from srim_studio.core.workspace import Workspace
    sic, f82h = _with_old_sources(backend)
    assert backend._save()
    path = backend.ws.path

    def sources():
        ms = json.loads(path.read_text(encoding="utf-8"))["materials"]
        return [[(m["density_source"], [(a["ed_source"], a["lattice_source"], a["surface_source"]) for a in m["atoms"]])
                 for m in (ms[i]["layers"][0]["material"],)] for i in (sic, f82h)]
    before = sources()
    assert before[0][0][1][0][1] == OLD_SI and before[1][0][0] == OLD_F82H
    ws = Workspace(path)
    assert ws.load() is None
    ws.save()
    assert sources() == before


# ---- 同梱の例題（旧い locator の出典を持つ recipe.json） ----

def test_tutorial_example_sources_resolve(db):
    recipes = sorted((ROOT / "srim_studio" / "tutorial" / "examples").rglob("recipe.json"))
    assert len(recipes) >= 7
    texts = ""
    for p in recipes:
        text = p.read_text(encoding="utf-8")
        texts += text
        assert collect(_inp_from_dict(json.loads(text)["trim_input"]), *db).unresolved == [], p
    assert OLD_SI in texts and OLD_F82H in texts        # 旧い文字列を持つ例題で確かめている
