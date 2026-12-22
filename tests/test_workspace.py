import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import pytest

from srim_studio.core import config
from srim_studio.core.batch import validate_batch
from srim_studio.core.materials import Material
from srim_studio.core.scheduler import speed_key
from srim_studio.core.workspace import (
    WS_VERSION, BeamObj, CalcObj, LayerSpec, MaterialObj, Workspace, calc_title, date_group, delete_beam,
    delete_material, display_state, duplicate_calc, duplicate_from_result, energy_text, matches, new_id,
    references, scan_results, sort_rows, state_code, to_jobspec, unique_job_names)

NOW = datetime(2026, 12, 10, 14, 19)  # 木曜


@pytest.mark.parametrize("d,g", [(datetime(2026, 12, 10, 9), "今日"), (datetime(2026, 12, 9, 23), "昨日"),
                                 (datetime(2026, 12, 8), "今週"), (datetime(2026, 12, 7), "今週"),
                                 (datetime(2026, 12, 6), "2026年12月"), (datetime(2026, 9, 28), "2026年9月"),
                                 (datetime(2026, 12, 11), "今日")])
def test_date_group(d, g):
    assert date_group(d, NOW) == g


def test_seed_and_roundtrip(tmp_path):
    ws = Workspace(tmp_path / "w.json")
    ws.seed()
    ws.save()
    assert {m.name for m in ws.materials.values()} >= {"SiO2", "Al2O3"} and len(ws.beams) == 1
    ws2 = Workspace(tmp_path / "w.json")
    assert ws2.load() is None and ws2.materials == ws.materials and ws2.beams == ws.beams


def test_seed_only_when_empty(tmp_path):
    ws = Workspace(tmp_path / "w.json")
    ws.seed()
    n = len(ws.materials)
    ws.seed()
    assert len(ws.materials) == n and len(ws.beams) == 1


def test_default_path_uses_config_dir():
    assert Workspace().path == config.config_dir() / "workspace.json"


def test_corrupt_workspace_backed_up(tmp_path):
    p = tmp_path / "w.json"
    p.write_text("{broken", encoding="utf-8")
    ws = Workspace(p)
    msg = ws.load()
    assert msg and list(tmp_path.glob("w.json.bad-*")) and not p.exists() and ws.materials == {}


def test_newer_version_backed_up(tmp_path):
    p = tmp_path / "w.json"
    p.write_text(json.dumps({"version": 99}), encoding="utf-8")
    msg = Workspace(p).load()
    assert msg and list(tmp_path.glob("w.json.bad-*"))


def test_missing_file_is_fresh_start(tmp_path):
    assert Workspace(tmp_path / "none.json").load() is None


def test_wrong_shape_backed_up(tmp_path):
    p = tmp_path / "w.json"
    p.write_text(json.dumps({"version": WS_VERSION, "materials": {"m1": {"id": "m1"}}}), encoding="utf-8")
    assert Workspace(p).load() and list(tmp_path.glob("w.json.bad-*"))


def test_energy_text_and_title():
    assert [energy_text(x) for x in (3000, 500, 1500)] == ["3 MeV", "500 keV", "1.5 MeV"]


@pytest.fixture
def ws(tmp_path):
    w = Workspace(tmp_path / "w.json")
    w.seed()
    sio2 = next(m for m in w.materials.values() if m.name == "SiO2")
    w.materials = {"m1": MaterialObj("m1", "SiO2", sio2.layers)}
    w.beams = {"b1": BeamObj("b1", "Si", None, 3000.0)}
    w.calcs = {"c1": CalcObj("c1", "m1", "b1", created_at="2026-12-08T10:00:00")}
    return w


@pytest.fixture
def ws_two_same_calcs(ws):
    ws.calcs["c2"] = CalcObj("c2", "m1", "b1", created_at="2026-12-09T10:00:00")
    return ws, list(ws.calcs.values())


def test_calc_title(ws):
    assert calc_title(ws.materials["m1"], ws.beams["b1"]) == "3 MeV Si → SiO2"
    two = MaterialObj("m9", "x", [ws.materials["m1"].layers[0], LayerSpec(ws.materials["m1"].layers[0].material, 1.0)])
    assert calc_title(two, ws.beams["b1"]) == "3 MeV Si → SiO2/SiO2"


def test_unique_job_names(ws_two_same_calcs):
    ws, calcs = ws_two_same_calcs
    assert unique_job_names(calcs, ws) == ["SiO2_Si_3MeV", "SiO2_Si_3MeV_2"]


def test_jobspecs_pass_validate_batch(ws_two_same_calcs, atom_mini):
    ws, calcs = ws_two_same_calcs
    specs = [to_jobspec(c, ws, n) for c, n in zip(calcs, unique_job_names(calcs, ws))]
    assert validate_batch(specs, atom_mini) == []
    assert specs[0].layers[0]["width_A"] == 30000.0 and specs[0].energy_keV == 3000.0


def test_duplicate_draft_keeps_refs(ws):
    d = duplicate_calc(ws, "c1", NOW)
    assert (d.material_id, d.beam_id, d.state, d.parent_id) == ("m1", "b1", "draft", "c1")
    assert d.created_at == NOW.isoformat(timespec="seconds") and d.origin_label == "12/8 の計算"
    assert d.id in ws.calcs and d.id != "c1" and d.snapshot is None


def test_duplicate_done_after_material_edit_creates_snapshot_material(ws):
    c = ws.calcs["c1"]
    c.state = "done"
    c.snapshot = asdict(to_jobspec(c, ws, "SiO2_Si_3MeV"))
    ws.materials["m1"].layers[0].material.density = 9.99
    d = duplicate_calc(ws, "c1", NOW)
    assert d.material_id != "m1" and d.beam_id == "b1"
    m = ws.materials[d.material_id]
    assert m.name == "SiO2（12/8 の条件）" and m.layers[0].material.density == 2.65
    assert ws.materials["m1"].layers[0].material.density == 9.99


def test_duplicate_done_unchanged_keeps_refs(ws):
    c = ws.calcs["c1"]
    c.state = "done"
    c.snapshot = asdict(to_jobspec(c, ws, "x"))
    d = duplicate_calc(ws, "c1", NOW)
    assert (d.material_id, d.beam_id) == ("m1", "b1") and d.snapshot is None


def test_duplicate_from_result(ws, tmp_path, make_result_dir, atom_mini):
    make_result_dir(tmp_path / "r", "20261208_SiO2_Si_3MeV")
    r = scan_results([tmp_path / "r"], atom_mini)[0][0]
    ws.materials["m1"].layers[0] = LayerSpec(Material.from_dict(r.spec.layers[0]["material"]), 3.0)
    ws.beams["b1"].mass = None
    d = duplicate_from_result(ws, r, NOW, atom_mini)
    assert d.state == "draft" and d.parent_id is None and d.origin_label.endswith("の結果")
    assert (d.material_id, d.beam_id) == ("m1", "b1") and d.n_ions == 30000
    ws.materials["m1"].layers[0].material.density = 9.99
    d2 = duplicate_from_result(ws, r, NOW, atom_mini)
    assert d2.material_id != "m1" and ws.materials[d2.material_id].name.startswith("SiO2（")


def test_display_state(ws, atom_mini):
    c = ws.calcs["c1"]
    assert display_state(c, {}, ws, atom_mini) == "未見積もり"
    key = speed_key(_to_inp(c, ws, atom_mini))
    speeds = {key: {"sec_per_ion": 0.01, "overhead_sec": 1.0}}
    assert display_state(c, speeds, ws, atom_mini) == "見積もり済み"
    assert display_state(c, speeds, ws, None) == "未見積もり"
    for st, jp in (("running", "実行中"), ("done", "完了"), ("failed", "失敗"), ("cancelled", "中止")):
        c.state = st
        assert display_state(c, speeds, ws, atom_mini) == jp


def test_state_code(ws, atom_mini):
    c = ws.calcs["c1"]
    assert state_code(c, {}, ws, atom_mini) == "not_estimated"
    speeds = {speed_key(_to_inp(c, ws, atom_mini)): {"sec_per_ion": 0.01, "overhead_sec": 1.0}}
    assert state_code(c, speeds, ws, atom_mini) == "estimated"
    assert state_code(c, speeds, ws, None) == "not_estimated"
    for s in ("running", "done", "failed", "cancelled"):
        c.state = s
        assert state_code(c, speeds, ws, atom_mini) == s


def _to_inp(c, ws, atom):
    from srim_studio.core.batch import to_job
    return to_job(to_jobspec(c, ws, "x"), atom).inp


def test_references_and_delete_refused(ws):
    assert [c.id for c in references(ws, "m1")] == ["c1"]
    reason = delete_material(ws, "m1")
    assert reason and "m1" in ws.materials
    assert delete_beam(ws, "b1") and "b1" in ws.beams
    ws.calcs.clear()
    assert delete_material(ws, "m1") is None and "m1" not in ws.materials
    assert delete_beam(ws, "b1") is None


def test_raw_roundtrip_and_recent(ws):
    raw = ws.get_raw("material", "m1")
    ws.put_raw("material", "m1", None)
    assert "m1" not in ws.materials
    ws.put_raw("material", "m1", raw)
    assert ws.materials["m1"].name == "SiO2" and ws.get_raw("material", "zz") is None
    ws.put_raw("analysis", "r", {"x": 1})
    assert ws.get_raw("analysis", "r") == {"x": 1}
    for i in range(25):
        ws.touch("calc", f"c{i}")
    ws.touch("material", "m1")
    assert ws.recent[0] == ["material", "m1"] and len(ws.recent) == 20 and ws.materials["m1"].used_at
    ws.touch("calc", "c24")
    assert ws.recent[0] == ["calc", "c24"] and ws.recent.count(["calc", "c24"]) == 1


def test_save_preserves_everything(ws, tmp_path):
    ws.analyses["r"] = {"overrides": {"a": 1}}
    ws.trials["k"] = "2026-12-10T00:00:00"
    ws.hidden_results, ws.result_dirs = ["x"], ["y"]
    ws.touch("material", "m1")
    c = ws.calcs["c1"]
    c.snapshot = asdict(to_jobspec(c, ws, "n"))
    ws.save()
    w2 = Workspace(ws.path)
    assert w2.load() is None
    assert (w2.analyses, w2.trials, w2.hidden_results, w2.result_dirs, w2.recent) == \
        (ws.analyses, ws.trials, ws.hidden_results, ws.result_dirs, ws.recent)
    assert w2.calcs == ws.calcs and not list(ws.path.parent.glob("*.tmp"))


def test_matches():
    assert matches(["3 MeV Si → SiO2", "9/28", "9月", "2026-09-28"], "９月") and matches(["SiO2"], "sio2")
    assert matches(["SiO2"], "") and not matches(["SiO2"], "Al")


ROWS = [
    {"id": "a", "name": "Zr", "created_at": "2026-09-28T10:00:00", "state": "完了", "energy_keV": 500.0,
     "used_at": "", "material": "ZrO2"},
    {"id": "b", "name": "Al", "created_at": "2026-12-10T09:00:00", "state": "実行中", "energy_keV": 3000.0,
     "used_at": "2026-12-10T09:00:00", "material": "Al2O3"},
    {"id": "c", "name": "Si", "created_at": "2026-12-09T09:00:00", "state": "未見積もり", "energy_keV": 1500.0,
     "used_at": "2026-12-01T09:00:00", "material": "SiO2"},
]


def test_sort_calc_new_has_groups():
    rows = sort_rows("calc", ROWS, "new", now=NOW)
    assert [r["id"] for r in rows] == ["b", "c", "a"]
    assert rows[0]["group"] == "今日" and rows[1]["group"] == "昨日" and rows[-1]["group"] == "2026年9月"


def test_sort_state_drops_groups():
    rows = sort_rows("calc", ROWS, "state", now=NOW)
    assert all(r["group"] == "" for r in rows) and [r["id"] for r in rows] == ["b", "c", "a"]


def test_sort_other_kinds():
    assert [r["id"] for r in sort_rows("material", ROWS, "recent")] == ["b", "c", "a"]
    assert [r["id"] for r in sort_rows("material", ROWS, "name")] == ["b", "c", "a"]
    assert [r["id"] for r in sort_rows("beam", ROWS, "energy")] == ["a", "c", "b"]
    assert [r["id"] for r in sort_rows("result", ROWS, "material")] == ["b", "c", "a"]
    assert all(r["group"] == "" for r in sort_rows("beam", ROWS, "recent"))


def test_scan_results_layouts(tmp_path, make_result_dir, atom_mini):
    ok = make_result_dir(tmp_path, "20261210_SiO2_Si_3MeV")
    (ok / "chunks").mkdir()
    bad = tmp_path / "20261210_bad"
    (bad / "merged").mkdir(parents=True)
    (bad / "recipe.json").write_text("{", encoding="utf-8")
    run = tmp_path / "20261210_running"
    (run / "chunks" / "c001").mkdir(parents=True)
    (tmp_path / "20261210_empty").mkdir()
    rs, problems = scan_results([tmp_path], atom_mini)
    assert [r.path.name for r in rs] == [ok.name]
    assert any("20261210_bad" in p and "recipe.json" in p for p in problems)
    assert any("20261210_running" in p for p in problems) and len(problems) == 2
    r = rs[0]
    assert r.title == "3 MeV Si → SiO2" and r.summary["total_vac_per_ion"] > 0
    assert not r.legacy and r.n_ions == 30000 and r.methods.startswith("合成") and r.created_at
    import os
    assert r.id == os.path.normcase(str(ok.resolve())) or r.id == os.path.normcase(str(ok.absolute()))
    assert r.spec.layers[0]["width_A"] == 30000.0 and r.inp.beam.energy_keV == 3000.0


def test_scan_missing_merged_files(tmp_path, make_result_dir, atom_mini):
    d = make_result_dir(tmp_path, "20261210_a")
    (d / "merged" / "RANGE.txt").unlink()
    rs, problems = scan_results([tmp_path, tmp_path / "nope"], atom_mini)
    assert rs == [] and len(problems) == 1


def test_scan_legacy_real(real_srim_dir, atom_mini):
    rs, _ = scan_results([real_srim_dir], atom_mini)
    r = next(r for r in rs if r.path.name == "20260928_SiO2_Si_3MeV")
    assert r.legacy and r.n_ions == 30000
    assert scan_results([real_srim_dir], None)[0] == []


def test_config_theme_and_left_collapsed(tmp_path):
    c = config.Config()
    assert c.theme == "system" and c.left_collapsed is False
    c.theme, c.left_collapsed = "dark", True
    config.save_config(c)
    c2 = config.load_config()
    assert c2.theme == "dark" and c2.left_collapsed is True
    config.config_path().write_text(json.dumps({"theme": "pink", "left_collapsed": 1, "workers": True}), encoding="utf-8")
    c3 = config.load_config()
    assert c3.theme == "system" and c3.left_collapsed is False


def _legacy_dir(tmp_path, make_result_dir, name, trim_text=None):
    import shutil
    from pathlib import Path
    src = make_result_dir(tmp_path / "src", name)
    d = tmp_path / "leg" / name
    d.mkdir(parents=True)
    for f in ("VACANCY.txt", "RANGE.txt"):
        shutil.copy(src / "merged" / f, d / f)
    text = trim_text or (Path(__file__).parent / "fixtures" / "TRIM_sio2.IN").read_text(encoding="utf-8")
    (d / "TRIM.IN").write_text(text, encoding="cp932")
    return tmp_path / "leg"


@pytest.mark.parametrize("folder,mat", [("20260928_SiO2_Si_3MeV", "SiO2"),
                                        ("20260715_mullite_regression_Si_3MeV", "mullite_regression"),
                                        ("oddname", "SiO2")])
def test_legacy_layer_name_none_replaced(tmp_path, make_result_dir, atom_mini, folder, mat):
    base = _legacy_dir(tmp_path, make_result_dir, folder)
    rs, problems = scan_results([base], atom_mini)
    assert problems == [] and rs[0].legacy
    r = rs[0]
    assert r.title == f"3 MeV Si → {mat}" and r.inp.layers[0].name == mat
    assert Material.from_dict(r.spec.layers[0]["material"]).name == mat


def test_legacy_missing_element_reason(tmp_path, make_result_dir, atom_mini):
    from pathlib import Path
    text = (Path(__file__).parent / "fixtures" / "TRIM_sio2.IN").read_text(encoding="utf-8").replace(
        "Atom 2 = O =     8", "Atom 2 = Zr =     40")
    assert "Zr" not in atom_mini
    base = _legacy_dir(tmp_path, make_result_dir, "20260928_x_Si_3MeV", text)
    rs, problems = scan_results([base], atom_mini)
    assert rs == [] and problems == ["20260928_x_Si_3MeV：元素データにない元素（Zr）"]


def test_legacy_real_no_none_in_titles(real_srim_dir, atom_mini):
    rs, _ = scan_results([real_srim_dir], atom_mini)
    legacy = [r for r in rs if r.legacy]
    assert legacy and all("None" not in r.title and all(ly.name != "None" for ly in r.inp.layers) for r in legacy)


def test_save_failure_leaves_no_tmp(tmp_path, monkeypatch):
    """os.replace が失敗しても .tmp を残さず、例外は呼び出し側へ（deferred: Task 14）。"""
    import os
    ws = Workspace(tmp_path / "workspace.json")
    ws.seed()

    def boom(a, b):
        raise PermissionError("locked")
    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(PermissionError):
        ws.save()
    assert not (tmp_path / "workspace.json.tmp").exists()


def test_scan_duty(tmp_path):
    """ビームが当たる時間の割合は、試料の入力と同じ読み取りで覚える。ディグレーダーの欄があるのに割合が読めない結果は、
    1 とみなさず「recipe.json を読めない」の扱い。"""
    import shutil

    from srim_studio.core.workspace import scan_result_dir
    src = Path(__file__).resolve().parents[1] / "srim_studio" / "tutorial" / "examples"
    d = tmp_path / "r"
    shutil.copytree(src / "B_he3000_kasada18_f82h" / "type_foil1", d)
    assert scan_result_dir(d, None)[0].duty == pytest.approx(4 / 18)          # 種類ごとはそのスロットの割合
    assert scan_result_dir(src / "A_si3000_sic2um" / "kp", None)[0].duty == 1.0
    raw = json.loads((d / "recipe.json").read_text(encoding="utf-8"))
    for bad in (None, "x", 0, 1.5, float("nan"), True):
        raw["degrader"]["duty"] = bad
        (d / "recipe.json").write_text(json.dumps(raw), encoding="utf-8")
        r, problems = scan_result_dir(d, None)
        assert r is None and len(problems) == 1, bad
    del raw["degrader"]["duty"]
    (d / "recipe.json").write_text(json.dumps(raw), encoding="utf-8")
    assert scan_result_dir(d, None)[0] is None
