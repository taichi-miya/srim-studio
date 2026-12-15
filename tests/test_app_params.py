"""入力値の文献候補（密度・lattice・surface・イオン質量）を選ぶ Slot と、出典の保存・出力。"""
import json

from srim_studio.core.batch import to_job
from srim_studio.core.workspace import Workspace, to_jobspec


def mid_by_name(b, name):
    return next(m.id for m in b.ws.materials.values() if m.name == name)


def layer_mat(b, name="SiO2"):
    return b.ws.materials[mid_by_name(b, name)].layers[0].material


def test_density_candidates_and_apply(backend):
    mid = mid_by_name(backend, "SiO2")
    rows = backend.paramCandidates(mid, 0, "density", "")
    assert len(rows) >= 2 and sum(r["recommended"] for r in rows) == 1
    assert {"phase", "conditions", "value", "methodLabel", "citation", "year", "citations", "locator"} <= set(rows[0])
    fused = next(r for r in rows if "溶融" in r["phase"])
    assert backend.applyParamRecord(mid, 0, "density", "", fused["id"]) == ""
    m = layer_mat(backend)
    assert m.density == fused["value"] and m.density_source == fused["citation"]
    assert [r["applied"] for r in backend.paramCandidates(mid, 0, "density", "") if r["id"] == fused["id"]] == [True]
    backend.undo()
    assert layer_mat(backend).density != fused["value"] or layer_mat(backend).density_source != fused["citation"]


def test_manual_density_clears_source(backend):
    mid = mid_by_name(backend, "SiO2")
    rows = backend.paramCandidates(mid, 0, "density", "")
    backend.applyParamRecord(mid, 0, "density", "", rows[0]["id"])
    assert layer_mat(backend).density_source
    assert backend.edit("material", [mid], "layer0.density", 2.2) == ""
    assert layer_mat(backend).density_source == ""


def test_binding_candidates_apply_and_manual(backend):
    mid = mid_by_name(backend, "SiO2")
    rows = backend.paramCandidates(mid, 0, "e_surface", "Si")
    assert rows, "ATOMDATA の SRIM 既定値が候補に出る"
    assert backend.applyParamRecord(mid, 0, "e_surface", "Si", rows[0]["id"]) == ""
    si = next(a for a in layer_mat(backend).atoms if a.symbol == "Si")
    assert si.surface == rows[0]["value"] and si.surface_source == rows[0]["citation"]
    assert backend.setAtom(mid, 0, "Si", "surface", 2.5) == ""
    assert next(a for a in layer_mat(backend).atoms if a.symbol == "Si").surface_source is None
    assert backend.applyParamRecord(mid, 0, "e_surface", "O", rows[0]["id"]) != ""
    assert backend.paramCandidates(mid, 0, "bogus", "Si") == []


def test_new_formula_stamps_surface_source(backend):
    mid = backend.create("material")
    assert backend.setLayerFormula(mid, 0, "SiO2") == ""
    atoms = {a.symbol: a for a in backend.ws.materials[mid].layers[0].material.atoms}
    assert atoms["Si"].surface_source and "ATOMDATA" in atoms["Si"].surface_source
    assert atoms["O"].surface_source is None        # 同梱データに無い既定値は出典なし


def test_mass_candidates_apply_undo_and_persist(backend, tmp_path):
    bid = next(iter(backend.ws.beams))
    rows = backend.massCandidates(bid)
    assert rows and rows[0]["recommended"]
    assert backend.applyMassRecord(bid, rows[0]["id"]) == ""
    b = backend.ws.beams[bid]
    assert b.mass == rows[0]["value"] and b.mass_source == rows[0]["citation"]
    backend.select("beam", bid, "single")
    assert backend.inspector["massSource"] == rows[0]["citation"]
    assert backend.massCandidates(bid)[0]["applied"]
    ws2 = Workspace(backend.ws.path)
    ws2.load()
    assert ws2.beams[bid].mass_source == b.mass_source
    spec = to_jobspec(next(iter([_calc(backend, bid)])), backend.ws, "x")
    job = to_job(spec, backend._atomdata)
    assert job.inp.beam.mass_source == b.mass_source
    assert backend.edit("beam", [bid], "mass", 28.5) == ""
    assert backend.ws.beams[bid].mass_source == ""
    backend.undo()
    assert backend.ws.beams[bid].mass_source == rows[0]["citation"]
    assert backend.edit("beam", [bid], "ion", "Al") == ""
    assert backend.ws.beams[bid].mass is None and backend.ws.beams[bid].mass_source == ""


def _calc(backend, bid):
    cid = backend.createCalcs([mid_by_name(backend, "SiO2")], [bid])[0]
    return backend.ws.calcs[cid]


def test_mass_source_reaches_methods_text(backend):
    from srim_studio.core.outputs import input_sources_text
    bid = next(iter(backend.ws.beams))
    backend.applyMassRecord(bid, backend.massCandidates(bid)[0]["id"])
    job = to_job(to_jobspec(_calc(backend, bid), backend.ws, "x"), backend._atomdata)
    assert "Ion mass" in input_sources_text(job.inp)
    assert json.dumps(backend.inspector)


def test_density_unit_displayed_with_superscript(backend):
    rows = backend.paramCandidates(mid_by_name(backend, "SiO2"), 0, "density", "")
    assert {r["unit"] for r in rows} == {"g/cm³"}


def test_same_beam_considers_mass_source(backend):
    from srim_studio.core.workspace import BeamObj, _same_beam
    spec = to_jobspec(_calc(backend, next(iter(backend.ws.beams))), backend.ws, "x")
    b = BeamObj("bx", spec.ion, spec.ion_mass, spec.energy_keV, spec.angle_deg, mass_source="Ziegler 2010")
    assert not _same_beam(b, spec)
    b.mass_source = ""
    assert _same_beam(b, spec)
