"""同梱プリセットの E_d・密度は、材料ライブラリの道筋で引いた値と一致する（古い写しが残らない）。"""
import json

from srim_studio.core.materials import PRESET_LIBRARY_IDS, PRESETS_PATH, Material, builtin_presets, preset_library_values
from srim_studio.core.sources import split_trace
from srim_studio.core.workspace import Workspace


def test_every_builtin_preset_maps_to_a_library_entry():
    names = [m.name for m in builtin_presets()]
    assert sorted(names) == sorted(PRESET_LIBRARY_IDS)
    assert all(m.library_id == PRESET_LIBRARY_IDS[m.name] for m in builtin_presets())


def test_builtin_presets_agree_with_library():
    want = preset_library_values()
    for m in builtin_presets():
        w = want[m.name]
        assert (m.density, m.density_source) == (w["density"], w["density_source"]), m.name
        assert {a.symbol for a in m.atoms} == set(w["atoms"]), m.name
        for a in m.atoms:
            assert (a.e_d, a.ed_source) == (w["atoms"][a.symbol]["e_d"], w["atoms"][a.symbol]["ed_source"]), \
                (m.name, a.symbol)


def test_trace_oxygen_in_ods_uses_host_value_not_srim_default():
    ma = next(m for m in builtin_presets() if m.name == "MA956")
    o = next(a for a in ma.atoms if a.symbol == "O")
    assert o.e_d == 40.0 and split_trace(o.ed_source)[1] == "Fe" and "25 eV" not in o.ed_source


def test_materials_already_in_a_workspace_keep_their_stored_values(tmp_path):
    raw = json.loads(PRESETS_PATH.read_text(encoding="utf-8"))
    old = next(d for d in raw if d["name"] == "MA956")
    for a in old["atoms"]:
        if a["symbol"] == "O":
            a["e_d"], a["ed_source"] = 25.0, "SRIM default 25 eV (no record)"
    old.pop("library_id")
    ws = Workspace(tmp_path / "workspace.json")
    ws.seed()
    mid = next(k for k, v in ws.materials.items() if v.name == "MA956")
    ws.materials[mid].layers[0].material = Material.from_dict(old)
    ws.save()
    again = Workspace(tmp_path / "workspace.json")
    assert again.load() is None
    m = again.materials[mid].layers[0].material
    assert next(a for a in m.atoms if a.symbol == "O").e_d == 25.0 and m.library_id == ""
