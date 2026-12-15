"""導線（材料 → ビーム → 計算）・押した欄・層に材料を入れる・元素と比（Backend だけ）。"""
import pytest


def mid(b, name):
    return next(m.id for m in b.ws.materials.values() if m.name == name)


def atoms(b, m, layer=0):
    return {a.symbol: a for a in b.ws.materials[m].layers[layer].material.atoms}


def test_flow_carries_material_and_creates_pairs(backend):
    b = backend
    b.select("material", mid(b, "SiO2"), "single")
    b.goToBeams()
    assert b.currentKind == "beam" and len(b.selection) == 1
    assert [x["name"] for x in b.flow["materials"]] == ["SiO2"]
    first = b.selection[0]
    b.create("beam")                                       # 新しいビームを作ると、それだけが選ばれる
    b.select("beam", first, "toggle")
    assert b.flow["pairs"] == 2
    ids = b.createFlowCalcs()
    assert len(ids) == 2 and b.currentKind == "calc"
    assert {b.ws.calcs[i].material_id for i in ids} == {mid(b, "SiO2")}
    b.undo()
    assert all(i not in b.ws.calcs for i in ids)


def test_flow_needs_material(backend):
    b = backend
    b.currentKind = "beam"
    b.select("beam", next(iter(b.ws.beams)), "single")
    b._sel["material"] = []
    assert b.createFlowCalcs() == [] and "材料" in b.notice["text"]


def test_focus_field_sticky_and_switches(backend):
    b = backend
    m = mid(b, "SiO2")
    b.select("material", m, "single")
    b.setFocusField(["material", m, 0], "density")
    assert b.focusField == "density" and b.focusPath == ["material", m, 0]
    b.setFocusField(["material", m, 0, "O"], "e_d")
    assert b.focusField == "e_d" and b.focusPath[-1] == "O"
    b.setFocusField(["material", m, 0], "density")          # 前は戻らなかった
    assert b.focusField == "density" and b.focusPath == ["material", m, 0]
    b.edit("material", [m], "layer0.density", "2.2")      # 値を変えても押した欄は残る
    assert b.focusField == "density"
    b.setFocusPath(["material", m])
    assert b.focusField == ""


def test_composition_ratio_equals_formula(backend):
    b = backend
    a = b.create("material")
    assert b.setLayerComposition(a, 0, ["Al", "O"], [2, 3], "at") == ""
    c = b.create("material")
    b.setLayerFormula(c, 0, "Al2O3")
    la, lc = b.ws.materials[a].layers[0].material, b.ws.materials[c].layers[0].material
    assert la.formula == "Al2O3" == lc.formula
    assert [(x.symbol, x.stoich, x.e_d, x.ed_source) for x in la.atoms] == \
           [(x.symbol, x.stoich, x.e_d, x.ed_source) for x in lc.atoms]
    assert la.density == lc.density


def test_composition_wt_percent_to_atomic(backend, atom_mini):
    b = backend
    a = b.create("material")
    mal, mo = atom_mini["Al"].natural_weight, atom_mini["O"].natural_weight
    wal = 100 * 2 * mal / (2 * mal + 3 * mo)                # Al2O3 のwt%
    assert b.setLayerComposition(a, 0, ["Al", "O"], [wal, 100 - wal], "wt") == ""
    at = atoms(b, a)
    assert at["O"].stoich / at["Al"].stoich == pytest.approx(1.5, rel=1e-9)
    assert b.ws.materials[a].layers[0].material.formula == "Al2O3"
    info = b.inspector["layers"][0]["atoms"]
    assert next(x["wt"] for x in info if x["symbol"] == "Al") == pytest.approx(wal)


def test_composition_keeps_existing_atom_values(backend):
    b = backend
    m = mid(b, "SiO2")
    b.setAtom(m, 0, "Si", "e_d", 41)
    assert b.setLayerComposition(m, 0, ["Si", "O", "Al"], [1, 2, 0.5], "at") == ""
    at = atoms(b, m)
    assert at["Si"].e_d == 41 and at["Al"].stoich == 0.5
    assert b.setLayerComposition(m, 0, ["Si", "Si"], [1, 1], "at") != ""
    assert b.setLayerComposition(m, 0, ["Si", "O"], [1, 0], "at") != ""
    b.undo()
    assert "Al" not in atoms(b, m)


def test_fill_layer_and_pick_mode(backend):
    b = backend
    m = b.create("material")
    b.setLayerFormula(m, 0, "SiO2")
    b.addLayer(m)
    b.startLayerPick(m, 1)
    rows = [b.materials.row(i) for i in range(b.materials.rowCount())]
    assert rows and all(r["pickable"] for r in rows) and m not in [r["id"] for r in rows]
    src = mid(b, "Al2O3")
    w = b.ws.materials[m].layers[1].width_um
    assert b.fillLayer(m, 1, src) == ""
    ly = b.ws.materials[m].layers[1]
    s = b.ws.materials[src].layers[0].material
    assert ly.material.formula == "Al2O3" and ly.width_um == w and ly.material.density == s.density
    assert [(a.e_d, a.ed_source) for a in ly.material.atoms] == [(a.e_d, a.ed_source) for a in s.atoms]
    assert ly.material.atoms[0] is not s.atoms[0]
    assert b.layerPick == {}
    b.undo()
    assert not b.ws.materials[m].layers[1].material.atoms
    assert b.fillLayer(m, 1, m) != ""
