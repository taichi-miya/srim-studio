"""材料とビームの画面（MaterialView・MaterialInspector・BeamView・BeamInspector）。"""
import pytest
from PySide6.QtCore import QMetaObject, QPointF, Qt
from PySide6.QtTest import QTest
from qt_helpers import wait
from test_ui_shell import app_window, click, find, find_all, key, no_qt_messages, open_app, process, set_text, text_of  # noqa: F401

from srim_studio.app.qmlcheck import missing_glyphs, walk


def focused_name(app):
    it = app.win.activeFocusItem()
    while it is not None and not it.objectName():   # 欄の中の TextInput は名前を持たないので、名前のある親まで上る
        it = it.parentItem()
    return it.objectName() if it is not None else ""


def texts(item):
    return " ".join(str(it.property("text")) for it in walk(item) if it.inherits("QQuickText") and it.isVisible())


def inspector_text(app):
    return texts(find(app, "inspector"))


def settle(app, ms=350):
    """インスペクターの節の開閉アニメーション（220 ms）が終わるまで待つ。"""
    process(ms)


def click_segment(app, seg, label):
    i = list(seg.property("model").toVariant()).index(label)
    n = len(seg.property("model").toVariant())
    p = seg.mapToScene(QPointF(seg.width() * (i + 0.5) / n, seg.height() / 2)).toPoint()
    QTest.mouseClick(app.win, Qt.LeftButton, Qt.NoModifier, p)
    process()


def click_atom(app, sym, layer=0):
    """元素表の行の左端（元素記号のところ）を押す。行の中ほどは値の欄なので、そこを押すと欄に入る。"""
    row = find(app, f"atom.{layer}.{sym}")
    p = row.mapToScene(QPointF(20, row.height() / 2)).toPoint()
    QTest.mouseClick(app.win, Qt.LeftButton, Qt.NoModifier, p)
    process()


def mid_of(b, name):
    return next(m.id for m in b.ws.materials.values() if m.name == name)


def o_ed(b):
    m = b.ws.materials[mid_of(b, "SiO2")]
    return next(a.e_d for a in m.layers[0].material.atoms if a.symbol == "O")


@pytest.fixture
def sio2_selected(app_window):
    b = app_window.backend
    b.select("material", mid_of(b, "SiO2"), "single")
    process()
    return app_window


@pytest.fixture
def beam_selected(app_window):
    b = app_window.backend
    b.select("beam", next(iter(b.ws.beams)), "single")
    process()
    return app_window


def test_new_material_inline(app_window):
    click(app_window, find(app_window, "createButton"))
    assert focused_name(app_window).startswith("material.name")
    set_text(app_window, find(app_window, "material.formula.0"), "al2o3")
    assert "大文字" in text_of(find(app_window, "material.formula.0.hint"))
    set_text(app_window, find(app_window, "material.formula.0"), "Al2O3")
    set_text(app_window, find(app_window, "material.density.0"), "3.98")
    assert find(app_window, "atom.0.Al") and find(app_window, "atom.0.O")
    m = next(m for m in app_window.backend.ws.materials.values() if m.layers[0].material.formula == "Al2O3"
             and m.name != "Al2O3")        # 新しく作った方（同梱の Al2O3 ではない）
    assert m.layers[0].material.density == 3.98


def test_name_enter_moves_to_formula(app_window):
    click(app_window, find(app_window, "createButton"))
    set_text(app_window, find(app_window, "material.name"), "試料A")
    assert focused_name(app_window) == "material.formula.0"
    b = app_window.backend
    assert any(m.name == "試料A" for m in b.ws.materials.values())


def test_element_inspector_candidates_and_undo(sio2_selected):
    app = sio2_selected
    b = app.backend
    mgo = next(x for x in b.edCandidates(mid_of(b, "SiO2"), 0, "O", "", "citations") if x["host"] == "MgO" and not x["id"].startswith("lit."))
    click_atom(app, "O")
    settle(app)
    assert "似た物質の値" in inspector_text(app)
    from test_ui_calc import scroll_to
    scroll_to(app, find(app, f"edApply.{mgo['id']}"))  # 候補が増えたので画面外にあることがある
    settle(app)
    click(app, find(app, f"edApply.{mgo['id']}"))
    assert o_ed(b) == 55
    key(app, "Ctrl+Z")
    assert o_ed(b) == 50
    assert "適用中" in inspector_text(app) and "おすすめ" in inspector_text(app)


def visible_rows(app, prefix):
    return [it.objectName().split(".", 1)[1] for it in walk(app.root)
            if it.objectName().startswith(prefix + "Candidate.") and it.isVisible()]


def test_ed_filter_and_sort(sio2_selected):
    app = sio2_selected
    b = app.backend
    mid = mid_of(b, "SiO2")
    click_atom(app, "O")
    settle(app)
    all_ids = [r["id"] for r in b.edCandidates(mid, 0, "O", "", "citations")]
    assert visible_rows(app, "ed") == all_ids and len(all_ids) > 1
    click_segment(app, find(app, "ed.filter"), "評価値")
    ev = [r["id"] for r in b.edCandidates(mid, 0, "O", "evaluated", "citations")]
    assert 0 < len(ev) and visible_rows(app, "ed") == ev
    click_segment(app, find(app, "ed.filter"), "実験")
    assert visible_rows(app, "ed") == [r["id"] for r in b.edCandidates(mid, 0, "O", "experiment", "citations")]
    click_segment(app, find(app, "ed.filter"), "すべて")
    click_segment(app, find(app, "ed.sort"), "値")
    vals = [float(it.property("row")["value"]) for it in walk(app.root) if it.objectName().startswith("edCandidate.")]
    assert vals == sorted(vals) and len(vals) == len(all_ids)


def test_breadcrumb_and_escape(sio2_selected):
    app = sio2_selected
    click_atom(app, "O")
    assert app.backend.focusPath[-1] == "O"
    key(app, "Escape")
    assert len(app.backend.focusPath) == 3
    click(app, find(app, "crumb.0"))
    assert len(app.backend.focusPath) == 2


def test_density_candidates_and_source_label(sio2_selected):
    app = sio2_selected
    b = app.backend
    click(app, find(app, "material.density.0"))          # 密度の欄を押すと、閉じていたインスペクターに候補が出る
    settle(app)
    rows = b.paramCandidates(mid_of(b, "SiO2"), 0, "density", "")
    fused = next(r for r in rows if "溶融" in r["phase"])
    from test_ui_calc import scroll_to  # 相別の候補が増えたので、溶融石英の行まで送る
    scroll_to(app, find(app, f"paramApply.{fused['id']}"))
    click(app, find(app, f"paramApply.{fused['id']}"))
    assert b.ws.materials[mid_of(b, "SiO2")].layers[0].material.density == fused["value"]
    assert fused["citationFull"] in texts(find(app, "inspector"))   # 行はふつうの書式の出典（R37）
    set_text(app, find(app, "inspector.density"), "2.1")
    assert text_of(find(app, "inspector.densitySource")) == "出典なし"


def test_surface_and_lattice_candidates_in_details(sio2_selected):
    app = sio2_selected
    b = app.backend
    mid = mid_of(b, "SiO2")
    click_atom(app, "Si")
    settle(app)
    QMetaObject.invokeMethod(find(app, "edSection"), "_toggle")       # 長い E_d の一覧を閉じ、詳細を開く
    QMetaObject.invokeMethod(find(app, "detailSection"), "_toggle")
    settle(app)
    rows = b.paramCandidates(mid, 0, "e_surface", "Si")
    assert rows and "出典" in text_of(find(app, "inspector.surfaceSource"))
    click(app, find(app, f"paramApply.{rows[0]['id']}"))
    si = next(a for a in b.ws.materials[mid].layers[0].material.atoms if a.symbol == "Si")
    assert si.surface == rows[0]["value"] and si.surface_source == rows[0]["citation"]
    assert rows[0]["citation"] in text_of(find(app, "inspector.surfaceSource"))
    key(app, "Ctrl+Z")
    assert next(a for a in b.ws.materials[mid].layers[0].material.atoms if a.symbol == "Si").surface_source != rows[0]["citation"]
    lrows = b.paramCandidates(mid, 0, "e_lattice", "Si")           # 同梱データに Si の lattice がある
    assert lrows
    click(app, find(app, f"paramApply.{lrows[0]['id']}"))
    si = next(a for a in b.ws.materials[mid].layers[0].material.atoms if a.symbol == "Si")
    assert si.lattice == lrows[0]["value"] and si.lattice_source == lrows[0]["citation"]
    assert lrows[0]["citation"] in text_of(find(app, "inspector.latticeSource"))


def test_delete_used_material_reason(sio2_selected):
    app = sio2_selected
    b = app.backend
    b.createCalcs([mid_of(b, "SiO2")], [next(iter(b.ws.beams))])
    b.select("material", mid_of(b, "SiO2"), "single")
    process()
    key(app, "Delete")
    assert "使っています" in texts(find(app, "notice"))
    assert mid_of(b, "SiO2") in b.ws.materials


def test_material_primary_goes_to_beams(sio2_selected):
    click(sio2_selected, find(sio2_selected, "material.pickBeam"))
    assert sio2_selected.backend.currentKind == "beam"


def pick_unit(app, label):
    """エネルギーの単位のプルダウンを開いて、その単位の行を押す。"""
    click(app, find(app, "beam.energyUnit"))
    click(app, find(app, "beam.energyUnit.opt." + label))


def test_beam_energy_unit(beam_selected):
    app = beam_selected
    pick_unit(app, "MeV")
    set_text(app, find(app, "beam.energy"), "1.5")
    b = app.backend
    assert next(iter(b.ws.beams.values())).energy_keV == 1500
    pick_unit(app, "keV")
    assert find(app, "beam.energy").property("shownText") == "1500"
    set_text(app, find(app, "beam.energy"), "800")
    assert next(iter(b.ws.beams.values())).energy_keV == 800


def test_beam_mass_candidates_and_manual(beam_selected):
    app = beam_selected
    click(app, find(app, "beam.mass"))                   # 質量の欄を押すと、閉じていたインスペクターに候補が出る
    settle(app)
    b = app.backend
    bid = next(iter(b.ws.beams))
    row = b.massCandidates(bid)[0]
    click(app, find(app, f"massApply.{row['id']}"))
    assert b.ws.beams[bid].mass == row["value"]
    assert row["citation"] in text_of(find(app, "beam.massSource"))
    set_text(app, find(app, "beam.mass"), "27.9")
    assert text_of(find(app, "beam.massSource")) == "出典なし"
    key(app, "Ctrl+Z")
    assert b.ws.beams[bid].mass == row["value"]


def test_beam_invalid_ion_inline(beam_selected):
    app = beam_selected
    set_text(app, find(app, "beam.ion"), "Xx")
    assert "未知" in text_of(find(app, "beam.ion.hint"))


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_glyphs_material_and_beam(app_window, qml_env, mode):
    app = app_window
    b = app.backend
    b.themeMode = mode
    process()
    b.select("material", mid_of(b, "SiO2"), "single")
    process()
    assert missing_glyphs(app.root) == []
    click_atom(app, "O")
    assert missing_glyphs(app.root) == []
    b.select("beam", next(iter(b.ws.beams)), "single")
    process()
    assert missing_glyphs(app.root) == []
    assert qml_env.messages == []


def test_beam_default_mass_shown_without_nan(beam_selected):
    app = beam_selected
    settle(app)
    assert "NaN" not in texts(app.root)
    assert "既定" in text_of(find(app, "beam.massSource"))
    assert text_of(find(app, "inspector.massSource")).startswith("既定")
