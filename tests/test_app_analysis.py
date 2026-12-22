import json
import re
from pathlib import Path

import numpy as np
import pytest

from srim_studio.core import outputs
from srim_studio.core.analysis import (dpa_per_fluence, default_regions, load_rules, make_profile, region_stats)
from srim_studio.core.flow import sci_parts

NO_PHI_TEXT = "照射量を入れてください"


def parts(v, digits=2):
    m, e = sci_parts(v, digits)
    return {"m": m, "e": e}


def _make(b, tmp_path, make_result_dir, qtbot, names):
    for n in names:
        make_result_dir(tmp_path / "out", n)
    with qtbot.waitSignal(b.resultsRefreshed, timeout=10_000):
        b.refreshResults()
    return b


@pytest.fixture
def backend_with_result(backend, tmp_path, make_result_dir, qtbot):
    return _make(backend, tmp_path, make_result_dir, qtbot, ["20240928_SiO2_Si_3MeV"])


@pytest.fixture
def backend_two_results(backend, tmp_path, make_result_dir, qtbot):
    b = _make(backend, tmp_path, make_result_dir, qtbot, ["20240928_SiO2_Si_3MeV", "20240929_SiO2_Si_3MeV"])
    ids = b.results.ids()
    b.select("result", ids[0], "single")
    b.select("result", ids[1], "toggle")
    return b


@pytest.fixture
def a(backend_with_result):
    b = backend_with_result
    b.select("result", b.results.ids()[0], "single")
    a = b.analysis
    assert a.valid
    a.addRegion()      # custom-1
    return a


def region(a, id_):
    return next(r for r in a.regions if r["id"] == id_)


def rule(a, key):
    return next(r for r in a.rules if r["key"] == key)


def set_sio2_plan(a):
    a.setPhi("1e16")
    a.setPlan("current_uA", "0.20")
    a.setPlan("charge", "2")
    a.setPlan("area_cm2", "1")


def core_profile(b):
    r = next(iter(b._results.values()))
    prof = outputs.profile(r.path / "merged")
    p = make_profile(prof["depth_um"], prof["vac_per_A_ion"], prof["ion_dist"], r.inp.layers)
    return r, p


def expected_rep_dpa(b, phi):
    r, p = core_profile(b)
    rules = load_rules()
    plateau = next(x for x in default_regions(p, rules, r.summary["mean_range_um"]) if x.id == "plateau")
    return region_stats(p, phi, plateau, rules)["dpa"]


def test_invalid_until_one_result_selected(backend_with_result):
    b = backend_with_result
    assert not b.analysis.valid and not b.compare.valid
    b.select("result", b.results.ids()[0], "single")
    assert b.analysis.valid and b.analysis.title and not b.compare.valid
    b.currentKind = "material"
    assert not b.analysis.valid


def test_phi_parse_and_errors(a):
    assert a.setPhi("1e16") == "" and a.phiParts == {"m": "1.0", "e": "16"}
    for bad in ("0", "-1", "abc", ""):
        assert a.setPhi(bad) != "" and a.phiParts == {"m": "1.0", "e": "16"}
    assert a.phiError != ""


def test_header_matches_core(a, backend_with_result):
    a.setPhi("1e16")
    assert a.header["repDpa"] == parts(expected_rep_dpa(backend_with_result, 1e16), 2)
    assert a.header["repName"] == "プラトー" and a.header["prompt"] == ""
    assert a.header["calcLabel"] == "K-P quick" and a.header["plateauNote"] == ""


def test_no_curves_without_phi(a):
    assert a.dpaSeries == {} and a.atSeries == {} and a.header["prompt"] == "照射量を入れてください"
    assert region(a, "plateau")["dpa"]["m"] == "—"
    assert a.regions and a.xMax == pytest.approx(3.0)


def test_series_shape(a):
    a.setPhi("1e16")
    s = a.dpaSeries
    assert s["accent"] is True and len(s["x"]) == len(s["y"]) == 30
    assert s["x"][0] == pytest.approx(0.05)     # ビンの中心
    assert s["yMax"] >= max(s["y"]) and s["yTicks"][0] == 0
    assert s["peakX"] == pytest.approx(s["x"][int(np.argmax(s["y"]))])
    assert a.atSeries["label"] and "母材の原子に対する" in a.atSeries["label"]


def test_drag_preview_then_commit_undo(backend_with_result):
    b = backend_with_result
    b.select("result", b.results.ids()[0], "single")
    a = b.analysis
    a.setPhi("1e16")
    auto = region(a, "plateau")
    u = b.undoText
    a.setRegionBounds("plateau", 0.05, 0.02, commit=False)
    assert b.undoText == u                                   # プレビューは元に戻すを作らない
    assert (region(a, "plateau")["fromUm"], region(a, "plateau")["toUm"]) == (0.02, 0.05)   # 見た目は動く
    assert b.ws.analyses[b.results.ids()[0]].get("regions", []) == []                      # 保存はしない
    a.setRegionBounds("plateau", 0.05, 0.02, commit=True)
    r = region(a, "plateau")
    assert (r["fromUm"], r["toUm"], r["manual"]) == (0.02, 0.05, True)
    assert b.undoText != u
    b.undo()
    r = region(a, "plateau")
    assert r["fromUm"] == auto["fromUm"] and r["toUm"] == auto["toUm"] and not r["manual"]
    b.redo()
    assert region(a, "plateau")["manual"]


def test_region_clamped(a):
    a.setRegionBounds("custom-1", -1, 99, commit=True)
    r = region(a, "custom-1")
    assert r["fromUm"] == 0 and r["toUm"] == a.xMax
    a.setRegionBounds("custom-1", 5, 6, commit=True)       # 幅 0 になる指定は無視
    assert region(a, "custom-1")["toUm"] == a.xMax and region(a, "custom-1")["fromUm"] == 0


def test_indent_inverse(a):
    a.setRegionBounds("indent", 0, 0.5, commit=True)
    assert a.indent["hMaxNm"] == pytest.approx(0.5 / 5 * 1000)
    assert a.indent["plasticUm"] == pytest.approx(0.5)


def test_pillar_inverse_and_warnings(a):
    a.setRegionBounds("pillar", 0, 1.0, commit=True)         # 高さ 1 µm：直径 0.5 µm
    assert a.pillar["heightUm"] == pytest.approx(1.0) and a.pillar["diameterUm"] == pytest.approx(0.5)
    json.dumps(a.pillar, allow_nan=False)
    assert "uniformHeightUm" in a.pillar and "dpaRatio" in a.pillar


def test_pillar_infinite_ratio_is_json_safe(a):
    assert a.pillar["dpaRatio"] is None and a.pillar["dpaRatioText"] == "無限大"
    assert a.pillar["warnings"]
    json.dumps(a.pillar, allow_nan=False)


def test_edge_ratio_default_within_factor_and_live(backend_with_result):
    b = backend_with_result
    b.select("result", b.results.ids()[0], "single")
    a = b.analysis
    p = region(a, "plateau")
    assert p["edgeRatio"] is not None and p["edgeRatio"] <= 1.2 + 1e-9 and p["edgeRatio"] > 1.0 - 1e-9
    assert region(a, "peak")["edgeRatio"] is None
    # 端を深くすると倍率が上がる（ドラッグ中にも更新される）
    a.setRegionBounds("plateau", 0, 1.5, commit=False)
    assert region(a, "plateau")["edgeRatio"] > 1.5
    r, pr = core_profile(b)
    y = dpa_per_fluence(pr)
    assert region(a, "plateau")["edgeRatio"] == pytest.approx(y[14] / np.mean(y[:3]))   # 1.5 µm は 15 番目のビン


def test_rule_override_marks(a):
    assert a.setRule("indent_plastic_factor", "4", "") == ""
    assert rule(a, "indent_plastic_factor")["provisional"] and rule(a, "indent_plastic_factor")["value"] == 4
    assert a.setRule("indent_plastic_factor", "4", "研究室の決まり") == ""
    r = rule(a, "indent_plastic_factor")
    assert not r["provisional"] and r["source"] == "研究室の決まり"
    assert a.indent["k"] == 4


def test_rule_validation_and_reset(a):
    for key, val in (("indent_plastic_factor", "0"), ("indent_plastic_factor", "abc"), ("damage_smooth_bins", "4"),
                     ("damage_edge_mode", "x"), ("pillar_aspect", "-1"), ("nope", "1")):
        assert a.setRule(key, val, "") != "", (key, val)
    assert rule(a, "indent_plastic_factor")["value"] == 5
    assert a.setRule("damage_edge_mode", "peak", "") == "" and rule(a, "damage_edge_mode")["value"] == "peak"
    a.setRule("indent_plastic_factor", "4", "")
    assert a.setRule("indent_plastic_factor", "5", "") == ""        # 既定と同じ値・出典なし → 既定に戻る
    r = rule(a, "indent_plastic_factor")
    assert not r["provisional"] and r["source"].startswith("Kiener")


def test_rule_change_moves_auto_regions(a):
    before = region(a, "damage_layer")["toUm"]
    a.setRule("damage_edge_fraction", "0.9", "")
    assert region(a, "damage_layer")["toUm"] < before


def test_plan_time_mode_writes_phi_one_undo(backend_with_result):
    b = backend_with_result
    b.select("result", b.results.ids()[0], "single")
    a = b.analysis
    a.setPhi("1e16")
    a.setPlan("current_uA", "0.20")
    a.setPlan("charge", "2")
    a.setPlan("area_cm2", "1")
    a.setPlanMode("time")
    assert a.phiParts == {"m": "1.0", "e": "16"}            # 時間が未入力のあいだは Φ を書き換えない
    a.setPlan("time_s", "3600")
    assert a.phiParts == {"m": "2.2", "e": "15"}
    b.undo()
    assert a.phiParts == {"m": "1.0", "e": "16"} and a.plan["time_s"] == ""


def test_plan_dpa_mode_follows_representative(a, backend_with_result):
    set_sio2_plan(a)
    a.setPlanMode("dpa")
    a.setPlan("target_dpa", "0.5")
    r, p = core_profile(backend_with_result)
    per = region_stats(p, 1.0, next(x for x in default_regions(p, load_rules(), r.summary["mean_range_um"])
                                    if x.id == "plateau"), load_rules())["dpa"]
    assert a.phiParts == parts(0.5 / per, 2)
    a.setRepresentative("peak")                                # 代表を変えたら Φ も追従
    assert a.phiParts != parts(0.5 / per, 2)
    assert a.header["repDpa"]["m"] == "0.50" or a.header["repDpa"]["m"] == "0.5"


def test_setphi_in_derived_mode_returns_to_phi_mode(a):
    set_sio2_plan(a)
    a.setPlanMode("time")
    a.setPlan("time_s", "3600")
    assert a.setPhi("3e16") == "" and a.plan["mode"] == "phi" and a.phiParts == {"m": "3.0", "e": "16"}


def test_plan_errors(a):
    assert a.setPlan("current_uA", "abc") != ""
    assert a.setPlan("current_uA", "-1") != "" and "current_uA" in a.planErrors
    assert a.setPlan("charge", "1.5") != ""
    assert a.setPlanMode("bogus") != ""


def test_plan_outputs_text(a):
    set_sio2_plan(a)
    assert a.planOut["timeText"] == "4 時間 27 分" and a.planOut["powerOk"] is None    # 目安は既定で無し（比べない）
    assert a.planOut["powerWcm2"]["m"] not in ("", "—")                                  # 値は出す
    assert a.planOut["flux"]["m"] and a.planOut["dpaRate"]["m"]


def test_hover_highlights_flow(a):
    set_sio2_plan(a)
    a.hoverOutput = "flux"
    assert {n["id"] for n in a.flow["nodes"] if n["highlighted"]} == {"flux"}
    a.hoverOutput = "dpa_rate"
    assert {n["id"] for n in a.flow["nodes"] if n["highlighted"]} == {"dpa"}
    a.hoverOutput = ""
    assert not any(n["highlighted"] for n in a.flow["nodes"])


def test_flow_dpa_matches_header(a):
    set_sio2_plan(a)
    dpa_node = next(n for n in a.flow["nodes"] if n["id"] == "dpa")
    assert {"m": dpa_node["mantissa"], "e": dpa_node["exponent"]} == a.header["repDpa"]


def test_custom_region_add_remove_reset(backend_with_result):
    b = backend_with_result
    b.select("result", b.results.ids()[0], "single")
    a = b.analysis
    assert a.addRegion() == "custom-1" and a.addRegion() == "custom-2"
    assert region(a, "custom-1")["removable"] and not region(a, "plateau")["removable"]
    assert a.selectedRegion == "custom-2"
    assert a.removeRegion("custom-1") == "" and not any(r["id"] == "custom-1" for r in a.regions)
    assert a.removeRegion("plateau") != ""
    b.undo()
    assert any(r["id"] == "custom-1" for r in a.regions)
    a.setRegionBounds("peak", 1.0, 2.0, commit=True)
    assert region(a, "peak")["manual"]
    a.resetRegion("peak")
    assert not region(a, "peak")["manual"]


def test_representative(a):
    assert region(a, "plateau")["representative"]
    a.setRepresentative("damage_layer")
    assert region(a, "damage_layer")["representative"] and not region(a, "plateau")["representative"]
    assert a.header["repName"] == "損傷層の全体"
    assert a.setRepresentative("nope") != ""


def test_at_pct_text(a):
    a.setPhi("1e16")
    texts = {r["id"]: r["atPct"] for r in a.regions}
    assert all(t == "—" or t == "< 0.001" or re.fullmatch(r"\d+\.\d{3}", t) for t in texts.values())
    a.setPhi("1e10")
    assert region(a, "damage_layer")["atPct"] == "< 0.001"


def test_state_persists(backend_with_result, tmp_path, atom_mini, monkeypatch, qtbot):
    from srim_studio.app import backend as bmod
    from srim_studio.core.config import Config
    from srim_studio.core.workspace import Workspace
    b = backend_with_result
    rid = b.results.ids()[0]
    b.select("result", rid, "single")
    a = b.analysis
    a.setPhi("1e16")
    a.setRegionBounds("plateau", 0.05, 0.02, commit=True)
    a.setRule("indent_plastic_factor", "4", "研究室")
    a.setPlan("current_uA", "0.2")
    b.shutdown()
    ws2 = Workspace(b.ws.path)
    ws2.load()
    cfg = Config(srim_dir="", work_dir=str(tmp_path / "work"), out_dir=str(tmp_path / "out"), workers=2)
    b2 = bmod.Backend(ws2, cfg, atom_mini)
    with qtbot.waitSignal(b2.resultsRefreshed, timeout=10_000):
        b2.refreshResults()
    b2.select("result", rid, "single")
    a2 = b2.analysis
    assert a2.phiParts == {"m": "1.0", "e": "16"}
    r = region(a2, "plateau")
    assert (r["fromUm"], r["toUm"], r["manual"]) == (0.02, 0.05, True)
    assert a2.indent["k"] == 4 and a2.plan["current_uA"] == "0.2"
    json.dumps(ws2.analyses)


def test_export_fourth_sheet_matches_analysis(a, tmp_path):
    """今までの analysis.json・regions.csv の中身（範囲ごとの平均・PIE・きまり）は Excel の 4 枚目に入る。"""
    import openpyxl
    from srim_studio.core.xlsx_export import sheet_name
    a.setPhi("1e16")
    a.setExportFormat(1)
    a.exportTo(str(tmp_path / "x.xlsx"))
    ws = openpyxl.load_workbook(tmp_path / "x.xlsx")[sheet_name("pie", "ja")]
    texts = _sheet_texts(ws)
    rs = a._regions_sheet()
    assert len(rs["regions"]) == len(a.regions) and any(r["representative"] for r in rs["regions"])
    assert "Calculation mode" in texts and "K-P quick" in texts
    assert 1e16 in [c.value for row in ws.iter_rows() for c in row]          # Φ
    assert any(lbl.startswith("Indentation limit t/8.4") for lbl, *_ in rs["pie"])
    assert any(src and "（仮）" not in src for _l, _v, _u, src, _p in rs["rules"])


@pytest.fixture
def example_a(backend, tmp_path, qtbot):
    """同梱の例題 A（3 MeV Si → SiC 2 µm、K-P）を結果のフォルダとして読ませ、Φ ＝ 1e16 で開いたところ。"""
    import shutil
    src = Path(__file__).resolve().parents[1] / "srim_studio" / "tutorial" / "examples" / "A_si3000_sic2um" / "kp"
    shutil.copytree(src, tmp_path / "out" / "20261212_SiC_Si_3MeV")
    with qtbot.waitSignal(backend.resultsRefreshed, timeout=10_000):
        backend.refreshResults()
    backend.select("result", backend.results.ids()[0], "single")
    a = backend.analysis
    assert a.valid
    a.setPhi("1e16")
    return a


def test_pie_two_limits_on_example_a(example_a):
    """本人の決定（2026-12-15・案 C）：例題 A（t ＝ 1.70 µm）で、上限 t/5 ＝ 340 nm（Kiener 2012・Kareer 2018）と
    厳しい側 t/8.4 ＝ 202 nm（Geng 2024 の R ＝ 3a をこちらで換算）、安全側 t/10 ＝ 170 nm。"""
    a = example_a
    ind = a.indent
    assert a.header["damageEndUm"] == pytest.approx(1.70, abs=0.005)
    assert ind["hMaxNm"] == pytest.approx(340, abs=1) and ind["strictNm"] == pytest.approx(202.4, abs=0.6)
    assert ind["safeNm"] == pytest.approx(170, abs=1) and ind["strictK"] == 8.4
    prim, strict = ind["limits"]
    assert (prim["id"], prim["expr"], prim["cite"]) == ("primary", "t/5", "Kiener 2012・Kareer 2018")
    assert (strict["id"], strict["expr"], strict["cite"]) == ("strict", "t/8.4", "R ＝ 3a（Geng 2024）")
    assert "こちらの換算" in strict["source"] and "155013" in strict["source"] and not strict["provisional"]
    assert prim["nm"] == pytest.approx(ind["hMaxNm"]) and strict["nm"] == pytest.approx(ind["strictNm"])
    # 厳しい側のきまりを変えると線と出典が追う（出典を消せば仮）
    assert a.setRule("indent_strict_factor", "10", "") == ""
    strict = a.indent["limits"][1]
    assert strict["expr"] == "t/10" and strict["cite"] == "" and strict["provisional"]
    assert a.indent["strictNm"] == pytest.approx(170, abs=1)


def test_pie_limits_follow_manual_indent_band(example_a):
    a = example_a
    a.setRegionBounds("indent", 0.0, 1.5, commit=True)
    ind = a.indent
    assert ind["hMaxNm"] == pytest.approx(300, abs=0.5) and ind["strictNm"] == pytest.approx(1500 / 8.4, abs=0.5)
    m = a._methods_extra()                 # 3 枚目の論文用の文の箱に足す段落
    assert "L = 1.50 µm" in m and "h ≤ L/5 = 0.30 µm" in m and "h ≤ L/8.4 = 0.18 µm" in m


def test_export_needs_one_result(backend_two_results, tmp_path):
    out = backend_two_results.analysis.exportTo(str(tmp_path / "pick" / "x.xlsx"))
    assert out == "結果を 1 件だけ選んでください" and not (tmp_path / "pick").exists()


def test_compare_two(backend_two_results):
    c = backend_two_results.compare
    assert c.valid and len(c.series) == 2 and sum(s["accent"] for s in c.series) == 1
    sel_last = backend_two_results.results.ids()[1]
    assert next(s for s in c.series if s["accent"])["id"] == sel_last
    assert c.xMax > 0 and c.yMax > 0 and c.yTicks[0] == 0
    assert len(c.table["rows"]) >= 4 and len(c.table["columns"]) == 2
    assert not backend_two_results.analysis.valid
    c.mode = "implant"
    assert c.mode == "implant" and c.yMax > 1000      # 注入イオンは (atoms/cm³)/(atoms/cm²)
    c.mode = "bogus"
    assert c.mode == "implant"


def test_compare_export(backend_two_results):
    d = Path(backend_two_results.compare.exportCompare())
    assert {p.name for p in d.iterdir()} == {"compare.png", "compare.csv", "caption.txt"} and d.name.startswith("compare_")
    assert (d / "caption.txt").read_text(encoding="utf-8").startswith("compare.png: ")


def test_commands_registered(backend_two_results):
    b = backend_two_results
    texts = [i["text"] for g in b.commands("重ねて") for i in g["items"]]
    assert "選んだ 2 件を重ねて比べる" in texts
    b.select("result", b.results.ids()[0], "single")
    shown = {i["id"] for g in b.commands("") for i in g["items"]}
    assert {"result.export", "result.copyMethods", "result.openFolder"} <= shown
    assert "result.compare" not in shown               # 1 件では比べられない


def test_command_open_folder_and_copy(backend_with_result):
    b = backend_with_result
    b.select("result", b.results.ids()[0], "single")
    assert b.runCommand("result.openFolder") == "" and len(b.opened) == 1
    assert b.runCommand("result.copyMethods") == ""
    assert b.runCommand("result.compare") != ""       # 1 件では比べられない


def test_no_superscripts(a):
    a.setPhi("1e16")
    set_sio2_plan(a)
    s = json.dumps([a.header, a.regions, a.flow, a.planOut], ensure_ascii=False)
    s = s.replace("cm²", "cm2").replace("cm³", "cm3")     # 単位の文字列（cm²・cm³）は指数ではないので除く
    assert not re.search(r"[¹²³⁰⁴-⁹⁻₀-₉]", s)


def test_values_are_plain_python(a):
    a.setPhi("1e16")
    json.dumps([a.header, a.regions, a.dpaSeries, a.atSeries, a.rules, a.indent, a.pillar, a.flow, a.planOut],
               allow_nan=False)


def test_command_export_runs_off_thread(a, backend_with_result, qtbot, monkeypatch, tmp_path):
    b = backend_with_result
    a.setPhi("1e16")
    _pick(monkeypatch, tmp_path / "o" / "r.xlsx")
    with qtbot.waitSignal(b.noticeChanged, timeout=15_000, check_params_cb=lambda *x: "書き出しました" in b.notice["text"]):
        assert b.runCommand("result.export") == ""
    assert b.notice["tone"] == "success" and b.notice["anchor"]
    assert (Path(b.notice["anchor"]) / "r_paper.png").is_file()



def test_sync_without_change_does_not_emit(a, backend_with_result, qtbot):
    a.setPhi("1e16")
    with qtbot.assertNotEmitted(a.changed):
        backend_with_result._sync_selection()


def test_flow_uses_layer_of_representative_region():
    from types import SimpleNamespace
    from srim_studio.app.analysis_ctl import build_view, empty_state
    from srim_studio.core.analysis import atomic_density
    from srim_studio.core.trimin import Layer, TargetAtom
    si = TargetAtom("Si", 14, 28.0855, 1 / 3, 37.0, 2.0, 4.7)
    o = TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
    al = TargetAtom("Al", 13, 26.98, 0.4, 27.0, 3.0, 3.36)
    o2 = TargetAtom("O", 8, 15.9994, 0.6, 50.0, 3.0, 2.0)
    layers = [Layer("A", 10000.0, 2.65, [si, o]), Layer("B", 20000.0, 3.98, [al, o2])]
    p = make_profile(0.1 * np.arange(1, 31), np.full(30, 0.05), np.zeros(30), layers)
    r = SimpleNamespace(duty=1.0, title="t", inp=SimpleNamespace(layers=layers, calc=1, beam=SimpleNamespace(energy_keV=3000.0)),
                        summary={"mean_range_um": 2.0})
    st = empty_state()
    st["phi"], st["representative"] = 1e16, "custom-1"
    st["regions"] = [{"id": "custom-1", "kind": "custom", "name": "任意 1", "from_um": 1.5, "to_um": 2.5,
                      "manual": True}]
    nodes = {n["id"]: n for n in build_view(r, p, st)["flow"]["nodes"]}
    assert nodes["rho"]["mantissa"] == "3.98"
    m, e = sci_parts(atomic_density(3.98, layers[1].atoms), 3)
    assert (nodes["n"]["mantissa"], nodes["n"]["exponent"]) == (m, e)


def test_phi_error_is_notified_and_cleared(a, qtbot):
    a.setPhi("1e16")
    with qtbot.waitSignal(a.changed, timeout=1000):
        a.setPhi("abc")
    assert a.phiError
    with qtbot.waitSignal(a.changed, timeout=1000):       # 同じ値に戻しても、エラー表示は消える
        a.setPhi("1e16")
    assert a.phiError == ""


def test_switching_between_identical_results_notifies(backend_two_results, qtbot):
    b = backend_two_results
    ids = b.results.ids()
    b.select("result", ids[0], "single")
    assert b.analysis.resultId == ids[0]
    with qtbot.waitSignal(b.analysis.changed, timeout=1000):
        b.select("result", ids[1], "single")
    assert b.analysis.resultId == ids[1]


def test_compare_command_shows_without_writing(backend_two_results, tmp_path):
    b = backend_two_results
    b.currentKind = "material"
    assert not b.compare.valid
    assert b.runCommand("result.compare") == "" and b.currentKind == "result" and b.compare.valid
    assert not list((tmp_path / "out").glob("compare_*"))
    assert b.runCommand("result.exportCompare") == ""


def test_flow_equation_holds_for_indent_representative(a):
    set_sio2_plan(a)
    a.setRepresentative("indent")
    nodes = {n["id"]: n for n in a.flow["nodes"]}
    val = lambda k: float(nodes[k]["mantissa"].replace(",", "") + "e" + (nodes[k]["exponent"] or "0").replace("−", "-"))  # noqa: E731
    assert val("vac_cm") * 1e16 / val("n") == pytest.approx(val("dpa"), rel=0.02)


def test_png_with_japanese_title_has_no_missing_glyphs(backend, tmp_path, sio2_input, qtbot):
    import warnings
    from fakes import write_result
    inp = sio2_input(30000, 1)
    inp.layers[0].name = "石英ガラス"
    write_result(tmp_path / "out", "20240928_quartz_Si_3MeV", inp)
    with qtbot.waitSignal(backend.resultsRefreshed, timeout=10_000):
        backend.refreshResults()
    backend.select("result", backend.results.ids()[0], "single")
    backend.analysis.setPhi("1e16")
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        backend.analysis.setExportFormat(3)
        d = Path(backend.analysis.exportTo(str(tmp_path / "q" / "quartz")))
    assert (d / "quartz_paper.png").is_file()
    assert not [x for x in w if "missing from font" in str(x.message)]


def test_flow_layer_and_n_agree_on_layer_boundary():
    from types import SimpleNamespace
    from srim_studio.app.analysis_ctl import build_view, empty_state
    from srim_studio.core.analysis import atomic_density
    from srim_studio.core.trimin import Layer, TargetAtom
    si = TargetAtom("Si", 14, 28.0855, 1 / 3, 37.0, 2.0, 4.7)
    o = TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
    al = TargetAtom("Al", 13, 26.98, 0.4, 27.0, 3.0, 3.36)
    o2 = TargetAtom("O", 8, 15.9994, 0.6, 50.0, 3.0, 2.0)
    layers = [Layer("A", 10000.0, 2.65, [si, o]), Layer("B", 20000.0, 3.98, [al, o2])]
    p = make_profile(0.1 * np.arange(1, 31), np.full(30, 0.05), np.zeros(30), layers)
    r = SimpleNamespace(duty=1.0, title="t", inp=SimpleNamespace(layers=layers, calc=1, beam=SimpleNamespace(energy_keV=3000.0)),
                        summary={"mean_range_um": 2.0})
    st = empty_state()
    st["phi"], st["representative"] = 1e16, "custom-1"
    st["regions"] = [{"id": "custom-1", "kind": "custom", "name": "任意 1", "from_um": 0.0, "to_um": 2.0,
                      "manual": True}]                       # 中央がちょうど層の境界（1.0 µm）
    nodes = {n["id"]: n for n in build_view(r, p, st)["flow"]["nodes"]}
    la = nodes["rho"]["mantissa"] == "2.65"
    want = layers[0] if la else layers[1]
    m, e = sci_parts(atomic_density(want.density, want.atoms), 3)
    assert (nodes["n"]["mantissa"], nodes["n"]["exponent"]) == (m, e)


def test_cancel_preview_restores_stored_bounds(a):
    before = region(a, "peak")
    a.setRegionBounds("peak", 0.5, 0.7, commit=False)
    assert region(a, "peak")["fromUm"] == 0.5
    a.cancelPreview()
    assert region(a, "peak")["fromUm"] == before["fromUm"] and region(a, "peak")["manual"] == before["manual"]


def test_export_failure_returns_reason(a, monkeypatch):
    from srim_studio.app import analysis_ctl
    a.setPhi("1e16")

    def boom(*args):
        raise RuntimeError("x")
    monkeypatch.setattr(analysis_ctl.export_set, "write", boom)
    assert a.exportTo("C:/nowhere/x.xlsx").startswith("書き出せませんでした")


def test_compare_error_text_when_build_fails(backend_two_results, monkeypatch):
    from srim_studio.app import analysis_ctl
    monkeypatch.setattr(analysis_ctl.CompareModel, "_build", lambda self, ids: 1 / 0)
    backend_two_results.compare.sync()
    assert not backend_two_results.compare.valid and "比べられません" in backend_two_results.compare.error


def test_changing_rule_value_warns_when_typed_source_is_dropped(a):
    """値を変えて出典が外れるときは知らせる（deferred: Task 22）。出典を自分で消すときや既定の出典では知らせない。"""
    b = a._b
    assert a.setRule("indent_plastic_factor", "4", "研究室の決まり") == ""
    b._notice = {}
    assert a.setRule("indent_plastic_factor", "6", "") == ""
    assert "研究室の決まり" in b.notice["text"] and b.notice["tone"] == "info"
    assert rule(a, "indent_plastic_factor")["provisional"]
    b._notice = {}
    assert a.setRule("indent_plastic_factor", "7", "") == ""            # 外す出典がもう無い
    assert "出典" not in (b.notice or {}).get("text", "")
    a.setRule("indent_plastic_factor", "7", "研究室")
    b._notice = {}
    assert a.setRule("indent_plastic_factor", "7", "") == ""            # 同じ値で出典だけ消す
    assert "出典" not in (b.notice or {}).get("text", "")
    b._notice = {}
    assert a.setRule("pillar_aspect", "3", "") == ""                   # 既定の出典は「入れた出典」ではない
    assert "出典" not in (b.notice or {}).get("text", "")


# ---- 書き出す（形式のプルダウン＋保存の窓）--------------------------------------
def _wait_notice(b, qtbot, word):
    return qtbot.waitSignal(b.noticeChanged, timeout=20_000,
                            check_params_cb=lambda *x: word in b.notice["text"])


def _pick(monkeypatch, path, seen=None):
    from srim_studio.app import backend as bmod

    def fake(title, name_filter, start=""):
        if seen is not None:
            seen.append((title, name_filter, start))
        return str(path)
    monkeypatch.setattr(bmod, "_dialog_save", fake)


def _sheet_texts(ws):
    return " | ".join(str(c.value) for row in ws.iter_rows() for c in row if c.value is not None)


def test_export_default_writes_excel_and_png(a, backend_with_result, qtbot, monkeypatch, tmp_path):
    b = backend_with_result
    seen = []
    _pick(monkeypatch, tmp_path / "pick" / "mine.xlsx", seen)
    with _wait_notice(b, qtbot, "書き出しました"):
        assert b.runCommand("result.export") == ""          # Φ が無くても書ける
    assert {p.name for p in (tmp_path / "pick").iterdir()} == {"mine.xlsx", "mine_paper.png", "mine_slide.png",
                                                               "mine_caption.txt"}
    assert Path(b.notice["anchor"]) == tmp_path / "pick"
    from srim_studio.core.xlsx_export import safe_name
    r = next(iter(b._results.values()))
    title, filt, start = seen[0]
    assert "*.xlsx" in filt and Path(start) == r.path / safe_name(r.title)


def test_export_cancel_does_nothing(a, backend_with_result, monkeypatch, tmp_path):
    b = backend_with_result
    _pick(monkeypatch, "")
    before = dict(b.notice) if b.notice else None
    assert b.runCommand("result.export") == ""
    assert (dict(b.notice) if b.notice else None) == before


def test_export_format_saved_and_restored(a, backend_with_result):
    from srim_studio.core.export_set import FORMATS, format_label
    ids = [f for f, _ in FORMATS]
    assert a.exportFormat == "excel_png" and a.exportFormatLabels == [format_label(f) for f, _ in FORMATS]
    a.setExportFormat(ids.index("tif"))
    assert a.exportFormat == "tif" and a.exportFormatIndex == ids.index("tif")
    assert backend_with_result._cfg.export_format == "tif"


def test_unknown_saved_format_falls_back(a, backend_with_result):
    backend_with_result._cfg.export_format = "bmp"
    assert a.exportFormat == "excel_png" and a.exportFormatIndex == 0


def test_export_each_format(a, tmp_path):
    from srim_studio.core.export_set import FORMATS
    a.setPhi("1e16")
    for i, (fmt, _t) in enumerate(FORMATS):
        a.setExportFormat(i)
        d = tmp_path / fmt
        assert Path(a.exportTo(str(d / "r"))) == d
        names = {p.name for p in d.iterdir()}
        if fmt in ("excel_png", "excel"):
            assert "r.xlsx" in names
        if fmt == "csv":
            assert names == {"r_VACANCY.csv", "r_RANGE.csv"}
        if fmt in ("png", "jpeg", "tif"):
            ext = {"png": "png", "jpeg": "jpg", "tif": "tif"}[fmt]
            assert names == {f"r_paper.{ext}", f"r_slide.{ext}", "r_caption.txt"}


def test_export_workbook_has_regions_pie_and_methods(a, tmp_path):
    import openpyxl
    from srim_studio.core.xlsx_export import sheet_name
    a.setPhi("1e16")
    a.setExportFormat(1)       # Excel
    a.exportTo(str(tmp_path / "w.xlsx"))
    wb = openpyxl.load_workbook(tmp_path / "w.xlsx")
    pie = _sheet_texts(wb[sheet_name("pie", "ja")])
    assert all(r["name"] in pie for r in a.regions) and "t/8.4" in pie
    ref = _sheet_texts(wb[sheet_name("ref", "ja")])
    assert "h ≤ t/5" in ref and "Kiener et al. 2012; Kareer et al. 2018" in ref and "Geng et al. (2024)" in ref


def test_export_without_phi_writes_vacancy_figures(a, tmp_path):
    a.setExportFormat(3)       # PNG
    a.exportTo(str(tmp_path / "pick" / "v"))
    assert {p.name for p in (tmp_path / "pick").iterdir()} == {"v_paper.png", "v_slide.png", "v_caption.txt"}
    assert "per incident ion" in (tmp_path / "pick" / "v_caption.txt").read_text(encoding="utf-8")


def test_export_permission_error(a, backend_with_result, qtbot, monkeypatch, tmp_path):
    from srim_studio.core import export_set

    def deny(*_a, **_k):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr(export_set, "write", deny)
    b = backend_with_result
    _pick(monkeypatch, tmp_path / "x.xlsx")
    with _wait_notice(b, qtbot, "書き出せませんでした"):
        b.runCommand("result.export")
    assert b.notice["tone"] == "danger"
    assert a.exportTo(str(tmp_path / "y.xlsx")).startswith("書き出せませんでした")


def test_excel_format_without_openpyxl(a, monkeypatch, tmp_path):
    import sys
    monkeypatch.setitem(sys.modules, "openpyxl", None)
    a.setExportFormat(1)
    assert "pipx inject srim-studio openpyxl" in a.exportTo(str(tmp_path / "e.xlsx"))
    a.setExportFormat(3)
    assert Path(a.exportTo(str(tmp_path / "p"))) == tmp_path and (tmp_path / "p_paper.png").is_file()


def test_old_export_commands_removed(backend_with_result):
    b = backend_with_result
    b.select("result", b.results.ids()[0], "single")
    shown = {i["id"]: i["text"] for g in b.commands("") for i in g["items"]}
    assert shown.get("result.export") == "書き出す…"
    assert not {"result.exportAnalysis", "result.exportExcel", "result.exportFigures"} & set(shown)


def test_workbook_initial_inputs_follow_plan(a):
    a.setPlanMode("time")
    a.setPlan("time_s", "3600")
    a.setPlan("current_uA", "0.5")
    a.setPlan("charge", "2")
    d = a._workbook_data()
    i = d.inputs
    assert (i.mode, i.time_s, i.phi, i.current_uA, i.charge, i.duty) == ("Time", 3600.0, None, 0.5, 2, 1.0)
    assert i.weighting == "length" and i.range_from_um < i.range_to_um
    assert len(d.bin_layer) == len(d.tables[0].data) and d.tables[0].name == "VACANCY.txt"
    assert d.refs is not None and d.refs_text is None and ("SRIM", "SRIM-2013") in d.meta
    a.setPhi("1e16")
    a.setPlanMode("phi")
    assert a._workbook_data().inputs.phi == 1e16 and a._workbook_data().inputs.mode == "Fluence"


def test_workbook_indent_range_uses_hemisphere(a):
    a.setPlanMode("dpa")
    a.setPlanRegion("indent")
    i = a._workbook_data().inputs
    assert i.weighting == "hemisphere" and i.range_from_um == 0.0


# ---- 最後の点検の直し（書き出すボタン）------------------------------------------
def _confirm(monkeypatch, answer, seen):
    from srim_studio.app import backend as bmod

    def fake(title, text):
        seen.append(text)
        return answer
    monkeypatch.setattr(bmod, "_dialog_confirm", fake)


def test_export_asks_before_overwriting_companion_files(a, backend_with_result, qtbot, monkeypatch, tmp_path):
    b = backend_with_result
    pick = tmp_path / "pick"
    pick.mkdir()
    (pick / "mine_paper.png").write_bytes(b"old")
    _pick(monkeypatch, pick / "mine.xlsx")
    seen = []
    _confirm(monkeypatch, False, seen)
    assert b.runCommand("result.export") == ""
    assert seen and "mine_paper.png" in seen[0] and not (pick / "mine.xlsx").exists()     # やめたら何も書かない
    assert (pick / "mine_paper.png").read_bytes() == b"old"
    _confirm(monkeypatch, True, seen)
    with _wait_notice(b, qtbot, "書き出しました"):
        b.runCommand("result.export")
    assert (pick / "mine.xlsx").is_file() and (pick / "mine_paper.png").read_bytes() != b"old"


def test_export_no_confirm_when_nothing_exists(a, backend_with_result, qtbot, monkeypatch, tmp_path):
    b = backend_with_result
    _pick(monkeypatch, tmp_path / "new" / "x.xlsx")          # 確認の窓は出ない（conftest で出たら失敗にしてある）
    with _wait_notice(b, qtbot, "書き出しました"):
        b.runCommand("result.export")
    assert (tmp_path / "new" / "x.xlsx").is_file()


def test_sheet4_names_the_fluence_used_for_means_and_old_values(a):
    a.setPhi("1e16")
    a.setPlanMode("time")
    a.setPlan("time_s", "100")
    a.setPlan("current_uA", "0.1")
    rs = a._regions_sheet()
    plan = {lbl: v for lbl, v, _u in rs["plan"]}
    assert rs["regions_phi"] == pytest.approx(plan["Fluence Φ (plan)"])     # 時間から決めた Φ で平均している（アプリと同じ）
    assert rs["regions_phi"] != 1e16
    pie = {lbl: v for lbl, v, _u in rs["pie"]}
    assert "Conservative limit t/10" in pie and "Minimum indentation depth" in pie and "Pillar uniform height" in pie
    assert "Pillar dpa ratio (max/min within height)" in pie


def test_tutorial_no_longer_mentions_old_export():
    from pathlib import Path
    f = Path(__file__).parents[1] / "srim_studio" / "tutorial" / "locales" / "ja" / "chapters.json"
    assert f.is_file()
    t = f.read_text(encoding="utf-8")
    assert "分析を書き出す" not in t and "methods.txt に" not in t


def test_notice_open_folder_opens_picked_folder(a, backend_with_result, qtbot, monkeypatch, tmp_path):
    """書き出しの知らせの「フォルダを開く」：保存の窓で選んだフォルダ（出力先の外でも）を開く。"""
    b = backend_with_result
    _pick(monkeypatch, tmp_path / "pick" / "mine.xlsx")
    with _wait_notice(b, qtbot, "書き出しました"):
        assert b.runCommand("result.export") == ""
    assert b.notice["action"] == "open_folder"
    b.opened.clear()
    b.runNoticeAction()
    assert [Path(p) for p in b.opened] == [tmp_path / "pick"]


def test_notice_open_folder_missing_folder_says_so(a, backend_with_result):
    b = backend_with_result
    b._notify("書き出しました（x.xlsx）", "success", "open_folder", str(Path(b._cfg.out_dir) / "gone"))
    b.opened.clear()
    b.runNoticeAction()
    assert b.opened == [] and b.notice["tone"] == "danger" and "見つかりません" in b.notice["text"]


def test_notice_action_dispatches_undo_and_open_result(a, backend_with_result, monkeypatch):
    b = backend_with_result
    calls = []
    monkeypatch.setattr(type(b), "undo", lambda self: calls.append("undo"))
    monkeypatch.setattr(type(b), "openLatestResult", lambda self: calls.append("open_result"))
    b._notify("x", "info", "undo")
    b.runNoticeAction()
    b._notify("y", "success", "open_result")
    b.runNoticeAction()
    b._notify("z", "info")
    b.runNoticeAction()
    assert calls == ["undo", "open_result"]


def test_main_qml_notice_uses_backend_dispatch():
    qml = (Path(__file__).parents[1] / "srim_studio" / "qml" / "Main.qml").read_text(encoding="utf-8")
    assert "backend.runNoticeAction()" in qml
