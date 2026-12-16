import json
import os
import re
import time
from dataclasses import replace

import pytest

from srim_studio.core.config import load_config
from srim_studio.core.ed import citations, load_db
from srim_studio.core.trimin import write_trim_in


def ids_of(model):
    return model.ids()


def mid_by_name(b, name):
    return next(m.id for m in b.ws.materials.values() if m.name == name)


@pytest.fixture
def sio2_id(backend):
    return mid_by_name(backend, "SiO2")


@pytest.fixture
def beam_id(backend):
    return next(iter(backend.ws.beams))


def make_calcs(b, n_ions):
    out = []
    mid, bid = mid_by_name(b, "SiO2"), next(iter(b.ws.beams))
    for n in n_ions:
        cid = b.createCalcs([mid], [bid])[0]
        assert b.edit("calc", [cid], "n_ions", n) == ""
        out.append(cid)
    return out


def o_ed(b, mid=None):
    mid = mid or mid_by_name(b, "SiO2")
    return next(a.e_d for a in b.ws.materials[mid].layers[0].material.atoms if a.symbol == "O")


def calc_n(b, ids):
    return [b.ws.calcs[i].n_ions for i in ids]


@pytest.fixture
def backend_with_result(backend, tmp_path, make_result_dir, qtbot):
    make_result_dir(tmp_path / "out", "20240928_SiO2_Si_3MeV")
    with qtbot.waitSignal(backend.resultsRefreshed, timeout=10_000):
        backend.refreshResults()
    return backend


def test_formula_error_inline(backend):
    mid = backend.create("material")
    assert "大文字" in backend.setLayerFormula(mid, 0, "al2o3")
    assert backend.ws.materials[mid].layers[0].material.atoms == []


def test_formula_expands_and_recommends(backend):
    mid = backend.create("material")
    assert backend.setLayerFormula(mid, 0, "Al2O3") == ""
    backend.edit("material", [mid], "layer0.density", 3.98)
    atoms = {a["symbol"]: a for a in backend.inspector["layers"][0]["atoms"]}
    # Al2O3 は同じ組成で SRIM を使った論文（宮岸 2025 のアルミナ層：Al 47.5・O 21 eV）の組が先に来る（R37）
    assert atoms["Al"]["e_d"] == 47.5 and atoms["Al"]["tierLabel"] == "同じ組成で SRIM を使った論文の値"
    assert atoms["O"]["e_d"] == 21 and "Miyagishi 2025" in atoms["O"]["source"]
    backend._usages = []           # 使用例が無ければ従来どおり（元素の値・似た物質の値）
    mid = backend.create("material")
    assert backend.setLayerFormula(mid, 0, "Al2O3") == ""
    backend.edit("material", [mid], "layer0.density", 3.98)
    atoms = {a["symbol"]: a for a in backend.inspector["layers"][0]["atoms"]}
    assert atoms["Al"]["e_d"] == 27 and atoms["Al"]["tierLabel"] == "元素の値"
    assert atoms["O"]["e_d"] == 50 and atoms["O"]["tierLabel"].startswith("似た物質の値")
    assert "Zinkle" in atoms["O"]["source"]


def test_formula_without_atomdata_says_so(backend):
    backend._atomdata = None
    mid = backend.create("material")
    assert "SRIM の場所を設定すると" in backend.setLayerFormula(mid, 0, "Al2O3")


def test_manual_edit_drops_stale_sources(backend):
    mid = backend.create("material")
    backend.setLayerFormula(mid, 0, "Al2O3")
    backend.edit("material", [mid], "layer0.density", 3.9)
    assert backend.ws.materials[mid].layers[0].material.density_source == ""
    assert backend.setAtom(mid, 0, "O", "e_d", 48) == ""
    o = next(a for a in backend.ws.materials[mid].layers[0].material.atoms if a.symbol == "O")
    assert o.e_d == 48 and o.ed_source == "手入力"   # 保存は手入力の印（旧い版と同じ形。画面は source_display を通す）
    assert backend.setAtom(mid, 0, "O", "e_d", 0) != ""


def test_ed_candidates_lists_all(backend, sio2_id):
    c = backend.edCandidates(sio2_id, 0, "O", "", "citations")
    recs, _ = load_db()
    assert len(c) == len([r for r in recs if r.element == "O"])
    assert sum(x["recommended"] for x in c) == 1 and sum(x["applied"] for x in c) == 1
    # 実験値は文献調査 2026-12 の記録だけ（Konobeyev・Zinkle の評価値は含まない）
    assert {x["id"] for x in backend.edCandidates(sio2_id, 0, "O", "experiment", "year")} <= {
        x["id"] for x in c if x["id"].startswith("lit.")}


def test_apply_record_and_undo(backend, sio2_id):
    mgo = next(x for x in backend.edCandidates(sio2_id, 0, "O", "", "citations") if x["host"] == "MgO" and not x["id"].startswith("lit."))
    backend.applyEdRecord(sio2_id, 0, "O", mgo["id"])
    assert o_ed(backend) == 55
    zno = next(x for x in backend.edCandidates(sio2_id, 0, "O", "", "citations") if x["host"] == "ZnO" and not x["id"].startswith("lit."))
    assert [x["applied"] for x in backend.edCandidates(sio2_id, 0, "O", "", "citations") if x["value"] == 55
            ] .count(True) == 1 and zno["value"] == 55
    backend.undo()
    assert o_ed(backend) == 50 and backend.canRedo
    backend.redo()
    assert o_ed(backend) == 55


def test_apply_recommendations(backend, sio2_id):
    mgo = next(x for x in backend.edCandidates(sio2_id, 0, "O", "", "citations") if x["host"] == "MgO" and not x["id"].startswith("lit."))
    backend.applyEdRecord(sio2_id, 0, "O", mgo["id"])
    backend.applyRecommendations(sio2_id)
    assert o_ed(backend) == 50


def test_mixed_edit_one_undo(backend):
    ids = make_calcs(backend, n_ions=[100, 200, 300])
    backend.select("calc", ids[0], "single")
    backend.select("calc", ids[2], "range")
    assert sorted(backend.selection) == sorted(ids)
    assert backend.inspector["n_ions"] == {"value": None, "mixed": True}
    assert backend.edit("calc", ids, "n_ions", 50000) == ""
    assert calc_n(backend, ids) == [50000] * 3
    assert backend.inspector["n_ions"] == {"value": 50000, "mixed": False}
    backend.undo()
    assert calc_n(backend, ids) == [100, 200, 300]


def test_edit_validation_messages(backend, beam_id):
    ids = make_calcs(backend, [100])
    assert "1 以上" in backend.edit("calc", ids, "n_ions", 0)
    assert "0 より大きく" in backend.edit("beam", [beam_id], "energy_keV", 0)
    assert "0 より大きく" in backend.edit("material", [mid_by_name(backend, "SiO2")], "layer0.density", -1)
    assert "0 より大きく" in backend.edit("material", [mid_by_name(backend, "SiO2")], "layer0.width_um", "0")
    assert calc_n(backend, ids) == [100]
    assert backend.edit("calc", ids, "n_ions", "2500") == ""
    assert calc_n(backend, ids) == [2500]


def test_create_calcs_sweep(backend):
    m1, m2 = mid_by_name(backend, "SiO2"), mid_by_name(backend, "YAG")
    b1 = next(iter(backend.ws.beams))
    b2 = backend.create("beam")
    out = backend.createCalcs([m1, m2], [b1, b2])
    assert len(out) == 4 and backend.currentKind == "calc" and backend.selection == out
    assert backend.calcs.count == 4
    backend.undo()
    assert backend.calcs.count == 0


def test_create_calcs_with_empty_material_survives(backend, beam_id):
    mid = backend.create("material")
    out = backend.createCalcs([mid], [beam_id])
    assert len(out) == 1 and backend.calcs.count == 1
    assert backend.inspector["kind"] == "calc"


def test_remove_referenced_material_blocked(backend, sio2_id, beam_id):
    backend.createCalcs([sio2_id], [beam_id])
    assert "1 件" in backend.remove("material", [sio2_id])
    assert sio2_id in ids_of(backend.materials)


def test_remove_and_undo_material(backend):
    mid = backend.create("material")
    assert backend.remove("material", [mid]) == ""
    assert mid not in ids_of(backend.materials)
    backend.undo()
    assert mid in ids_of(backend.materials)


def test_remove_running_calc_blocked(backend):
    ids = make_calcs(backend, [100])
    backend.ws.calcs[ids[0]].state = "running"
    assert "実行中" in backend.remove("calc", ids)
    assert backend.ws.calcs[ids[0]].id in backend.ws.calcs


def test_running_calc_locked(backend):
    ids = make_calcs(backend, [100])
    backend.ws.calcs[ids[0]].state = "running"
    backend.select("calc", ids[0], "single")
    assert backend.inspector["editable"] is False and backend.inspector["lockReason"] == "実行中は変えられません"
    assert backend.edit("calc", ids, "n_ions", 5) == "実行中は変えられません"
    assert calc_n(backend, ids) == [100]
    backend.ws.calcs[ids[0]].state = "done"
    assert "複製して新しく作って" in backend.edit("calc", ids, "n_ions", 5)


def test_duplicate_from_result_switches_to_calc(backend_with_result):
    b = backend_with_result
    rid = b.results.ids()[0]
    new = b.duplicate("result", [rid])
    assert len(new) == 1 and b.currentKind == "calc" and b.selection == new
    assert "から複製しました" in b.notice["text"]
    assert b.ws.calcs[new[0]].state == "draft"
    b.undo()
    assert new[0] not in b.ws.calcs


def test_remove_result_only_hides(backend_with_result):
    b = backend_with_result
    rid = b.results.ids()[0]
    assert b.remove("result", [rid]) == ""
    assert b.results.count == 0 and rid in b.ws.hidden_results
    b.undo()
    assert b.results.count == 1


def test_duplicate_calc_with_bad_snapshot_does_not_crash(backend):
    ids = make_calcs(backend, [100])
    c = backend.ws.calcs[ids[0]]
    c.state, c.snapshot = "done", {"unexpected": 1}
    assert backend.duplicate("calc", ids) == []
    assert backend.notice["tone"] == "danger"


def test_duplicate_done_calc_adopts_snapshot_in_one_undo(backend):
    from srim_studio.core.workspace import to_jobspec
    ids = make_calcs(backend, [100])
    c = backend.ws.calcs[ids[0]]
    c.state = "done"
    c.snapshot = to_jobspec(c, backend.ws, "x").__dict__
    backend.edit("material", [c.material_id], "layer0.density", 9.9)   # 実行後に材料を変えた
    n_m = len(backend.ws.materials)
    new = backend.duplicate("calc", ids)
    assert len(backend.ws.materials) == n_m + 1 and len(new) == 1
    backend.undo()
    assert len(backend.ws.materials) == n_m and new[0] not in backend.ws.calcs


def test_duplicate_material_and_beam(backend, sio2_id, beam_id):
    new = backend.duplicate("material", [sio2_id])
    assert backend.ws.materials[new[0]].name == "SiO2 のコピー" and backend.selection == new
    nb = backend.duplicate("beam", [beam_id])
    assert backend.ws.beams[nb[0]].energy_keV == backend.ws.beams[beam_id].energy_keV


def test_selection_modes_and_memory(backend):
    ids = backend.materials.ids()
    backend.select("material", ids[0], "single")
    backend.select("material", ids[2], "toggle")
    assert backend.selection == [ids[0], ids[2]]
    backend.select("material", ids[3], "range")           # 起点は最後に足した ids[2]
    assert backend.selection == ids[2:4]
    backend.select("material", ids[1], "single")
    backend.select("material", ids[3], "range")
    assert backend.selection == ids[1:4]
    backend.select("material", ids[2], "toggle")
    assert backend.selection == [ids[1], ids[3]]
    backend.select("material", "", "all")
    assert backend.selection == ids
    backend.currentKind = "beam"
    assert backend.selection == []
    backend.currentKind = "material"
    assert backend.selection == ids


def test_search_and_sort(backend):
    backend.setSearch("material", "al2o3")
    assert [backend.materials.row(i)["title"] for i in range(backend.materials.count)] == ["Al2O3"]
    backend.setSearch("material", "")
    backend.setSort("material", "name")
    titles = [backend.materials.row(i)["title"] for i in range(backend.materials.count)]
    assert titles == sorted(titles, key=str.casefold)


def test_focus_path_and_breadcrumb(backend, sio2_id):
    backend.select("material", sio2_id, "single")
    assert backend.focusPath == ["material", sio2_id]
    backend.setFocusPath(["material", sio2_id, 0.0, "O"])
    assert backend.focusPath == ["material", sio2_id, 0, "O"]
    assert backend.inspector["focus"] == {"layer": 0, "symbol": "O"}


def test_theme_and_pane_persist(backend):
    backend.themeMode = "dark"
    backend.leftCollapsed = True
    backend.workers = 3
    cfg = load_config()
    assert cfg.theme == "dark" and cfg.left_collapsed and cfg.workers == 3
    backend.themeMode = "nonsense"
    assert backend.themeMode == "dark"


def test_open_folder_rules(backend, tmp_path):
    assert backend.openFolder(r"C:\Windows") != ""
    (tmp_path / "out").mkdir()
    (tmp_path / "out-evil").mkdir()
    assert backend.openFolder(str(tmp_path / "out-evil")) != ""
    assert backend.openFolder(str(tmp_path / "out")) == "" and backend.opened == [os.path.realpath(tmp_path / "out")]
    assert backend.openFolder(str(tmp_path / "out" / "nothing")) != ""


def test_settings_problems(backend, tmp_path):
    assert any("TRIM.exe" in m for m in backend.setSetting("srim_dir", str(tmp_path)))
    assert backend.settings["srim_dir"]["value"] == ""
    assert backend.setSetting("work_dir", str(tmp_path / "w2")) == []
    assert load_config().work_dir == str(tmp_path / "w2")
    assert backend.setSetting("theme", "light") == [] and backend.themeMode == "light"
    assert backend.setSetting("ed_policy", "bogus") != []
    assert backend.setSetting("ed_policy", "auto") == []


def test_settings_property_shape(backend):
    assert set(backend.settings) == {"srim_dir", "work_dir", "out_dir", "theme", "ed_policy", "no_draw", "motion", "power_warn", "language"}
    assert backend.settings["power_warn"] == {"value": "", "problems": []}          # 出力密度の目安：既定は無し
    assert backend.settings["no_draw"] == {"value": True, "problems": []}
    assert backend.settings["theme"]["problems"] == []


def test_inspector_has_no_superscripts(backend, sio2_id):
    backend.select("material", sio2_id, "single")
    assert not re.search(r"[⁰⁴-⁹⁻₀-₉]", json.dumps(backend.inspector, ensure_ascii=False))
    assert backend.inspector["nAtoms"]["m"] != "—"


def test_save_failure_is_a_notice_not_a_crash(backend, monkeypatch):
    def boom():
        raise OSError("disk full")
    monkeypatch.setattr(backend.ws, "save", boom)
    mid = backend.create("material")
    assert mid in backend.ws.materials
    assert backend.notice["tone"] == "danger" and "保存" in backend.notice["text"]


def test_layer_operations(backend, sio2_id):
    backend.addLayer(sio2_id)
    assert len(backend.ws.materials[sio2_id].layers) == 2
    backend.moveLayer(sio2_id, 1, 0)
    assert backend.ws.materials[sio2_id].layers[1].material.name == "SiO2"
    assert backend.removeLayer(sio2_id, 0) == ""
    assert backend.removeLayer(sio2_id, 0) != ""   # 最後の 1 層は消せない
    backend.undo()
    assert len(backend.ws.materials[sio2_id].layers) == 2


def test_import_trim_in_and_export_batch(backend, sio2_input, tmp_path):
    text = write_trim_in(sio2_input(1000, 1))
    p = tmp_path / "TRIM.IN"
    p.write_bytes(text.encode("ascii"))
    n_m, n_b = len(backend.ws.materials), len(backend.ws.beams)
    assert backend.importTrimIn(str(p)) == ""
    assert (len(backend.ws.materials), len(backend.ws.beams), backend.calcs.count) == (n_m + 1, n_b + 1, 1)
    assert backend.currentKind == "calc" and len(backend.selection) == 1
    out = tmp_path / "batch.json"
    assert backend.exportBatch(str(out), backend.selection) == ""
    assert json.loads(out.read_text(encoding="utf-8"))["jobs"][0]["n_ions"] == 1000
    backend.undo()
    assert (len(backend.ws.materials), len(backend.ws.beams), backend.calcs.count) == (n_m, n_b, 0)
    assert backend.importTrimIn(str(tmp_path / "missing.in")) != ""


def test_notice_shape(backend):
    assert set(backend.notice) == {"text", "tone", "action", "actionLabel", "anchor"}


def test_refresh_citations_off_thread(backend, qtbot, monkeypatch):
    monkeypatch.setattr(citations, "fetch_citations", lambda doi, **k: (time.sleep(0.02), 7)[1])  # 出典が約 100 件あるので 1 件 20 ms
    t0 = time.perf_counter()
    backend.refreshCitations()
    assert time.perf_counter() - t0 < 0.1
    with qtbot.waitSignal(backend.citationsRefreshed, timeout=10_000) as s:
        pass
    assert s.args[0] >= 1
    assert backend.notice["text"] == f"文献 {s.args[0]} 件の引用数を更新しました"


def test_beam_ion_is_nfkc_normalized(backend, beam_id):
    assert backend.edit("beam", [beam_id], "ion", "Ｈ") == ""
    assert backend.ws.beams[beam_id].ion == "H"


def test_inline_qml_smoke(backend, qml_env, sio2_id):
    from PySide6.QtCore import Q_ARG, Q_RETURN_ARG, QMetaObject, Qt, QUrl
    from PySide6.QtQml import QQmlComponent, QQmlEngine
    engine = QQmlEngine()
    engine.rootContext().setContextProperty("backend", backend)
    comp = QQmlComponent(engine)
    comp.setData(b'import QtQuick\nQtObject { function go(id) { backend.select("material", id, "single");'
                 b' var r = backend.edit("material", [id], "layer0.density", "2.7");'
                 b' return r + "|" + backend.inspector.layers[0].density } }', QUrl())
    obj = comp.create()
    assert obj is not None, [e.toString() for e in comp.errors()]
    res = QMetaObject.invokeMethod(obj, "go", Qt.ConnectionType.DirectConnection, Q_RETURN_ARG("QVariant"),
                                   Q_ARG("QVariant", sio2_id))
    assert str(res).endswith("|2.7") and backend.ws.materials[sio2_id].layers[0].material.density == 2.7


def test_shutdown_saves_workspace(backend):
    mid = backend.create("material")
    backend.ws.path.unlink()
    backend.shutdown()
    assert backend.ws.path.exists() and mid in json.loads(backend.ws.path.read_text(encoding="utf-8"))["materials"]


def test_calc_search_by_date_and_state(backend):
    ids = make_calcs(backend, [100])
    c = backend.ws.calcs[ids[0]]
    from datetime import datetime
    c.created_at = datetime(2026, 9, 28, 10, 0).isoformat(timespec="seconds")
    backend.setSearch("calc", "9/28")
    assert backend.calcs.count == 1
    backend.setSearch("calc", "完了")
    assert backend.calcs.count == 0


def test_undo_state_is_current_inside_the_change_signal(backend):
    mid = backend.create("material")
    seen = []
    backend.undoStateChanged.connect(lambda: seen.append((backend.canUndo, backend.canRedo)))
    backend.undo()
    assert seen and seen[-1][1] is True
    seen.clear()
    backend.redo()
    assert seen and seen[-1] == (True, False)
    assert mid in backend.ws.materials


def test_save_failure_notice_wins_over_success_message(backend, monkeypatch):
    mid = backend.create("material")

    def boom():
        raise OSError("disk full")
    monkeypatch.setattr(backend.ws, "save", boom)
    backend.remove("material", [mid])
    assert backend.notice["tone"] == "danger" and "保存" in backend.notice["text"]
    backend.undo()
    assert backend.notice["tone"] == "danger" and "保存" in backend.notice["text"]
    backend.redo()
    assert backend.notice["tone"] == "danger"


def test_formula_with_element_missing_from_atomdata(backend):
    mid = backend.create("material")
    msg = backend.setLayerFormula(mid, 0, "ZrO2")      # ATOMDATA_mini に Zr は無い
    assert msg != "" and "Zr" in msg


def test_layer_errors_cleared_on_undo(backend, sio2_id):
    mid = backend.create("material")
    backend.setLayerFormula(mid, 0, "al2o3")
    assert backend.inspector["layers"][0]["error"] != ""
    backend.edit("material", [mid], "note", "x")
    assert backend.inspector["layers"][0]["error"] == ""


def test_free_text_names_are_not_normalized(backend, sio2_id):
    assert backend.edit("material", [sio2_id], "name", "SiO₂ ａ") == ""
    assert backend.ws.materials[sio2_id].name == "SiO₂ ａ"


def test_open_folder_allows_drive_root_and_other_drive_is_outside(backend):
    from srim_studio.app.backend import Backend
    assert Backend._inside("C:\\x\\y", "C:\\") and not Backend._inside("D:\\x", "C:\\x")
    assert not Backend._inside("C:\\xy", "C:\\x")


def test_refresh_citations_covers_every_source_with_doi(backend, qtbot, monkeypatch):
    calls = []
    monkeypatch.setattr(citations, "fetch_citations", lambda doi, **k: (calls.append(doi), 3)[1])
    with qtbot.waitSignal(backend.citationsRefreshed, timeout=10_000):
        backend.refreshCitations()
    assert len(calls) == len([s for s in backend._sources.values() if s.doi]) > 2


def test_srim_usage_reference_rows_and_partial_set(backend):
    """E_d の無い使用例は参考に並べるだけ。E_d のある論文の組は書かれた値だけ入り、ほかの元素はふだんのおすすめ（R37）。"""
    mid = backend.create("material")
    assert backend.setLayerFormula(mid, 0, "Al2O3") == ""
    rows = backend.srimUsageSets(mid, 0)
    ref = [r for r in rows if r["referenceOnly"]]
    assert ref and all(r["applyText"] == "" and not r["recommended"] for r in ref)   # Yu 2021・2025・2026 のアルミナ
    assert ref[0]["label"] == "SRIM 使用例（参考）" and "E_d 記載なし" in ref[0]["valueText"]
    assert "SRIM 使用例" in [t["text"] for t in ref[0]["tags"]] and ref[0]["info"]["rows"][0]["label"] == "E_d"
    assert "参考に並べるだけ" in backend.applySrimUsageSet(mid, 0, ref[0]["id"])
    top = [r for r in rows if r["recommended"]]
    assert [r["id"] for r in top] == ["usage.miyagishi2025.alumina-layer.si5100kev"] and not top[0]["referenceOnly"]

    # 論文が Al の E_d だけを書いた場合：Al は論文の値、O はふだんのおすすめ、密度は書かれていないので入れない
    miya = next(x for x in backend._usages if x.id == top[0]["id"])
    backend._usages = [replace(miya, id="usage.test.al-only", ed_eV={"Al": 47.5}, density=None,
                               status={"density": "記載なし"})]
    mid = backend.create("material")
    assert backend.setLayerFormula(mid, 0, "Al2O3") == ""
    backend.edit("material", [mid], "layer0.density", 3.95)
    row = backend.srimUsageSets(mid, 0)[0]
    assert row["recommended"] and [v["symbol"] for v in row["values"]] == ["Al"]
    assert "論文にある値: E_d（Al）・密度は記載なし。O の E_d は論文に無いので、ふだんの選び方" in row["reason"]
    for a in backend.ws.materials[mid].layers[0].material.atoms:
        a.e_d, a.ed_source = 1.0, "手入力"
    assert backend.applyRecommendations(mid) == ""
    m = backend.ws.materials[mid].layers[0].material
    by = {a.symbol: a for a in m.atoms}
    assert by["Al"].e_d == 47.5 and by["Al"].ed_source.startswith("Miyagishi 2025")
    assert by["O"].e_d == 50 and "Zinkle" in by["O"].ed_source                 # 論文に無い元素もおすすめが入る
    assert m.density == 3.95
