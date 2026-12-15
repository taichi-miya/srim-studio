"""lattice・surface の SRIM の既定値（本人決定 2026-12-12）：「出典なし」ではなく「SRIM の既定値」と書く。
出典の文字列（引用リスト・方法の文に使う）は変えず、画面のための印と ⓘ の札だけを足す。候補の SRIM 既定値にはおすすめ度の文字を出さない。"""
from test_ui_shell import app_window, click, find, no_qt_messages, open_app, process  # noqa: F401

from srim_studio.app.qmlcheck import walk
from srim_studio.core.materials import DEFAULT_LATTICE


def _mid(b, name="SiO2"):
    return next(m.id for m in b.ws.materials.values() if m.name == name)


def _atoms(b, mid):
    b.select("material", mid, "single")
    return {a["symbol"]: a for a in b.inspector["layers"][0]["atoms"]}


def test_formula_material_binding_marked_as_srim_default(backend):
    mid = backend.create("material")
    assert backend.setLayerFormula(mid, 0, "Al2O3") == ""
    atoms = _atoms(backend, mid)
    for sym in ("Al", "O"):
        a = atoms[sym]
        assert a["lattice"] == DEFAULT_LATTICE and a["latticeDefault"], sym       # 記録の無い lattice は 3 eV の既定値
        assert a["surfaceDefault"], sym                                            # 昇華熱（記録があればその出典のまま）
        card = a["latticeDefault"]
        assert card["grade"] == "" and "付けない" in card["gradeNote"]
        texts = " ".join(r["text"] for r in card["rows"])
        assert "SRIM" in texts and "誤りではない" in texts
        assert "Ziegler" in card["citation"]
    mat = backend.ws.materials[mid].layers[0].material
    assert all(a.lattice_source is None for a in mat.atoms)                       # 出典の文字列は書き換えない


def test_changed_binding_is_not_called_default(backend):
    mid = _mid(backend)
    assert backend.setAtom(mid, 0, "O", "lattice", 1.5) == ""
    atoms = _atoms(backend, mid)
    assert atoms["O"]["latticeDefault"] == {}                                     # 既定と違う値は今までどおり「出典なし」
    assert backend.setAtom(mid, 0, "O", "lattice", DEFAULT_LATTICE) == ""
    assert _atoms(backend, mid)["O"]["latticeDefault"]                             # 既定と同じ値に戻せば既定値


def test_srim_default_candidates_have_no_grade_letter(backend):
    mid = _mid(backend)
    rows = backend.paramCandidates(mid, 0, "e_surface", "Si")
    srim = [r for r in rows if r["method"] == "srim_default"]
    assert srim, "ATOMDATA の SRIM 既定値が候補に出る"
    for r in srim:
        assert r["grade"] == "" and r["info"]["grade"] == "" and "付けない" in r["info"]["gradeNote"]
        assert any(t["text"] == "SRIM の既定値" for t in r["tags"])
        assert any(x["label"] == "何の値か" for x in r["info"]["rows"])
    dens = backend.paramCandidates(mid, 0, "density", "")
    assert any(r["grade"] for r in dens)                                          # 文献の値のおすすめ度はそのまま


def test_inspector_shows_srim_default_tag_not_missing_source(app_window):
    b = app_window.backend
    mid = _mid(b)
    b.select("material", mid, "single")
    b.setFocusField(["material", mid, 0, "O"], "lattice")
    process(200)
    assert find(app_window, "bindingSection").isVisible()
    assert find(app_window, "inspector.bindingSourceTag").isVisible()
    assert not find(app_window, "inspector.bindingSource").isVisible()        # 「出典：出典なし」は出さない
    shown = [t.property("text") or "" for t in walk(find(app_window, "inspector")) if t.inherits("QQuickText") and t.isVisible()]
    assert not [s for s in shown if "出典なし" in s or "手で入力してください" in s]
    assert any("SRIM の既定値のまま使えます" in s for s in shown)
    click(app_window, find(app_window, "inspector.bindingSourceInfo"))
    card = find(app_window, "inspector.bindingSourceCard")
    assert card.isVisible()
    texts = " ".join(t.property("text") or "" for t in walk(card) if t.inherits("QQuickText"))
    assert "誤りではない" in texts and "付けない" in texts and "Ziegler" in texts
    assert b.setAtom(mid, 0, "O", "lattice", 1.5) == ""                         # 既定と違う値にすると、今までどおり「出典なし」
    process(100)
    assert find(app_window, "inspector.bindingSource").isVisible()
    assert find(app_window, "inspector.bindingSource").property("text") == "出典：出典なし"
