"""導線（材料 → ビーム → 計算）、押した欄に合わせるインスペクター、元素と比、層に材料を入れる（画面ごと）。"""
import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from test_ui_material import click_atom, inspector_text, mid_of, settle, texts
from test_ui_shell import app_window, click, find, key, no_qt_messages, open_app, process  # noqa: F401

from srim_studio.app.qmlcheck import missing_glyphs


def visible(app, name):
    return find(app, name).isVisible()


@pytest.fixture
def sio2(app_window):
    b = app_window.backend
    b.select("material", mid_of(b, "SiO2"), "single")
    process()
    return app_window


# ---- 導線 ----

def test_flow_material_beam_calc(sio2):
    app, b = sio2, sio2.backend
    steps = find(app, "flowSteps")
    assert steps.property("current") == 0
    click(app, find(app, "material.pickBeam"))
    assert b.currentKind == "beam" and steps.property("current") == 1
    assert find(app, "flowStep.0.done").isVisible()                    # 材料 ✓
    assert "SiO" in texts(find(app, "actionBar"))                      # どの材料に撃つか（下端の帯の一文。材料は 1 材料で選ぶ）
    other = b.create("beam")
    process()
    first = next(i for i in b.ws.beams if i != other)
    click(app, find(app, "beamChoice." + first))                       # 2 つ目を足す（複数選べる）
    assert set(b.selection) == {first, other}
    btn = find(app, "beam.makeCalc")
    assert "2 件" in btn.property("text")
    click(app, btn)
    assert b.currentKind == "calc" and len(b.selection) == 2
    assert {b.ws.calcs[i].beam_id for i in b.selection} == {first, other}
    click(app, find(app, "flowStep.0"))                               # 案内から戻れる
    assert b.currentKind == "material" and b.selection == [mid_of(b, "SiO2")]


def test_beam_screen_without_material_cannot_make_calc(app_window):
    b = app_window.backend
    b._sel["material"] = []
    b.currentKind = "beam"
    b.select("beam", next(iter(b.ws.beams)), "single")
    process()
    assert not find(app_window, "beam.makeCalc").property("enabled")
    assert find(app_window, "actionBar.note").property("text") == "撃つ材料がまだありません。1 材料で選んでください"   # 行き止まりにしない：戻る先を言う
    click(app_window, find(app_window, "flowStep.0"))                 # 「材料を変える」は無い。段の案内で戻る
    assert b.currentKind == "material"


# ---- インスペクターは押した欄に合わせる ----

def test_inspector_follows_density_ed_density(sio2):
    app, b = sio2, sio2.backend
    click(app, find(app, "material.density.0"))
    settle(app)
    assert b.focusField == "density" and visible(app, "densitySection") and not visible(app, "edSection")
    rows = b.paramCandidates(mid_of(b, "SiO2"), 0, "density", "")
    target = next(r for r in rows if not r["applied"])
    click(app, find(app, f"paramApply.{target['id']}"))
    assert b.ws.materials[mid_of(b, "SiO2")].layers[0].material.density == target["value"]             # 密度を適用してから
    click(app, find(app, "atom.0.O.ed"))                                # E_d へ
    settle(app)
    assert b.focusField == "e_d" and visible(app, "edSection") and not visible(app, "densitySection")
    click(app, find(app, "material.density.0"))                       # もう一度密度：前はここで替わらなかった
    settle(app)
    assert b.focusField == "density" and visible(app, "densitySection") and not visible(app, "edSection")


def test_inspector_follows_keyboard_focus(sio2):
    app, b = sio2, sio2.backend
    click(app, find(app, "atom.0.O.ed"))
    key(app, "Tab")                                                     # E_d → lattice（キーボードでも）
    settle(app)
    assert b.focusField == "lattice" and visible(app, "bindingSection") and b.focusPath[-1] == "O"
    key(app, "Tab")
    assert b.focusField == "surface"


def test_inspector_binding_candidates(sio2):
    app, b = sio2, sio2.backend
    mid = mid_of(b, "SiO2")
    click(app, find(app, "atom.0.Si.surface"))
    settle(app)
    assert visible(app, "bindingSection") and not visible(app, "detailSection")
    rows = b.paramCandidates(mid, 0, "e_surface", "Si")
    click(app, find(app, f"paramApply.{rows[0]['id']}"))
    si = next(a for a in b.ws.materials[mid].layers[0].material.atoms if a.symbol == "Si")
    assert si.surface_source == rows[0]["citation"]
    click(app, find(app, "atom.0.Si.lattice"))
    settle(app)
    assert "lattice の文献" in inspector_text(app)


def test_inspector_follows_mass(app_window):
    b = app_window.backend
    b.select("beam", next(iter(b.ws.beams)), "single")
    process()
    click(app_window, find(app_window, "beam.mass"))
    settle(app_window)
    assert b.focusField == "mass" and visible(app_window, "massSection")
    assert "質量の欄" in inspector_text(app_window)


def test_layer_click_shows_layer_properties(sio2):
    app, b = sio2, sio2.backend
    click_atom(app, "O")
    stack = find(app, "material.stack")
    band = find(app, "stack.layer.0")
    click(app, band)
    settle(app)
    assert len(b.focusPath) == 3 and b.focusField == "layer"
    assert visible(app, "densitySection") and "密度の出典" in inspector_text(app)
    assert stack.property("selectedLayer") == 0


# ---- 元素と比 ----

def test_ratio_mode_periodic_table_and_wt(app_window):
    app, b = app_window, app_window.backend
    click(app, find(app, "createButton"))
    key(app, "Escape")
    mid = b.selection[0]
    seg = find(app, "material.compMode")
    p = seg.mapToScene(QPointF(seg.width() * 0.75, seg.height() / 2)).toPoint()
    QTest.mouseClick(app.win, Qt.LeftButton, Qt.NoModifier, p)          # 「元素と比」（空の層なので周期表が開く）
    process()
    assert visible(app, "material.periodicTable")
    assert not find(app, "pt.Fe").property("opacity") == 1               # SRIM の原子データに無い元素は押せない
    click(app, find(app, "pt.Al"))
    click(app, find(app, "pt.O"))
    click(app, find(app, "material.confirmElements"))
    ly = b.ws.materials[mid].layers[0].material
    assert [a.symbol for a in ly.atoms] == ["Al", "O"] and all(a.stoich == 1 for a in ly.atoms)
    from test_ui_shell import set_text
    set_text(app, find(app, "atom.0.Al.ratio"), "2")
    set_text(app, find(app, "atom.0.O.ratio"), "3")
    assert b.ws.materials[mid].layers[0].material.formula == "Al2O3"
    # 化学式で作ったときと同じ密度が入る。Al2O3 は同じ組成で SRIM を使った論文（宮岸 2025 のアルミナ層）の密度（R37）
    m = b.ws.materials[mid].layers[0].material
    assert m.density == b._usage_density("Al2O3")[0] == 3.987 and m.density_source.startswith("Miyagishi 2025")
    bs = find(app, "material.basis")
    p = bs.mapToScene(QPointF(bs.width() * 1.5 / len(bs.property("model").toVariant()), bs.height() / 2)).toPoint()   # 2 番目「wt%」
    QTest.mouseClick(app.win, Qt.LeftButton, Qt.NoModifier, p)          # wt% で表示（値は変わらない）
    process()
    assert b.ws.materials[mid].layers[0].material.formula == "Al2O3"
    shown = float(find(app, "atom.0.Al.ratio").property("value"))
    assert shown == pytest.approx(52.93, abs=0.05)                     # Al2O3 の Al は 52.9 wt%
    p = seg.mapToScene(QPointF(seg.width() * 0.25, seg.height() / 2)).toPoint()
    QTest.mouseClick(app.win, Qt.LeftButton, Qt.NoModifier, p)          # 化学式に戻しても同じ組成
    process()
    assert find(app, "material.formula.0").property("value") == "Al2O3"


# ---- 層に材料を入れる ----

def _two_layer(app):
    b = app.backend
    mid = b.create("material")
    b.setLayerFormula(mid, 0, "SiO2")
    b.addLayer(mid)
    b.setFocusPath(["material", mid, 1])
    process(100)
    return mid


def test_click_empty_layer_to_pick(app_window):
    app, b = app_window, app_window.backend
    mid = _two_layer(app)
    click(app, find(app, "stack.layer.1"))
    assert b.layerPick["mid"] == mid and visible(app, "pickBanner")
    titles = [b.materials.row(i)["title"] for i in range(b.materials.rowCount())]
    assert "SiO2" in titles and "多層" not in titles and b.ws.materials[mid].name not in titles
    src = mid_of(b, "Al2O3")
    b.setSearch("material", "Al2O3")                  # 部品棚の 1 段目に出す
    process()
    click(app, find(app, "row." + src))
    ly = b.ws.materials[mid].layers[1].material
    assert ly.formula == "Al2O3" and b.layerPick == {} and b.selection == [mid]
    key(app, "Ctrl+Z")
    assert not b.ws.materials[mid].layers[1].material.atoms


def test_pick_mode_escape(app_window):
    app, b = app_window, app_window.backend
    _two_layer(app)
    click(app, find(app, "stack.layer.1"))
    key(app, "Escape")
    assert b.layerPick == {}


def test_drag_material_onto_layer(app_window):
    app, b = app_window, app_window.backend
    mid = _two_layer(app)
    src = mid_of(b, "Al2O3")
    b.setSearch("material", "Al2O3")
    process()
    row = find(app, "row." + src)
    band = find(app, "stack.layer.1")
    a = row.mapToScene(QPointF(40, row.height() / 2)).toPoint()
    z = band.mapToScene(QPointF(band.width() / 2, band.height() / 2)).toPoint()
    QTest.mousePress(app.win, Qt.LeftButton, Qt.NoModifier, a)
    for i in range(1, 21):
        QTest.mouseMove(app.win, a + (z - a) * (i / 20), 10)
    process()
    assert find(app, "dragProxy").isVisible()
    QTest.mouseRelease(app.win, Qt.LeftButton, Qt.NoModifier, z)
    process()
    ly = b.ws.materials[mid].layers[1].material
    assert ly.formula == "Al2O3" and b.selection == [mid]
    assert not find(app, "dragProxy").isVisible()
    key(app, "Ctrl+Z")
    assert not b.ws.materials[mid].layers[1].material.atoms


# ---- 両テーマで警告なし・字の抜けなし ----

@pytest.mark.parametrize("mode", ["light", "dark"])
def test_screens_clean_in_both_themes(app_window, qml_env, mode):
    app, b = app_window, app_window.backend
    b.themeMode = mode
    mid = _two_layer(app)
    b.setFocusField(["material", mid, 0, "O"], "lattice")
    process(300)
    assert missing_glyphs(app.root) == []
    b.goToBeams()
    process(300)
    assert missing_glyphs(app.root) == []
    b.createFlowCalcs()
    process(300)
    assert missing_glyphs(app.root) == [] and qml_env.messages == []


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_new_parts_have_glyphs(app_window, qml_env, mode):
    """周期表・層を選ぶ帯・照射の計画（目標 dpa から）・計算モードの一覧も、字が抜けない。"""
    app, b = app_window, app_window.backend
    b.themeMode = mode
    mid = _two_layer(app)
    seg = find(app, "material.compMode")
    p = seg.mapToScene(QPointF(seg.width() * 0.75, seg.height() / 2)).toPoint()
    QTest.mouseClick(app.win, Qt.LeftButton, Qt.NoModifier, p)          # 空の層 2 を選んでいるので周期表が開く
    process(200)
    assert visible(app, "material.periodicTable") and missing_glyphs(app.root) == []
    b.startLayerPick(mid, 1)
    process(200)
    assert visible(app, "pickBanner") and missing_glyphs(app.root) == []
    b.cancelLayerPick()
    b.goToBeams()
    b.createFlowCalcs()
    b.setInspectorShown(True)                         # 3 計算では既定で閉じている
    process(300)
    assert visible(app, "calc.modeList") and missing_glyphs(app.root) == [] and qml_env.messages == []
