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


def test_export_analysis(a):
    a.setPhi("1e16")
    d = Path(a.exportAnalysis())
    assert {p.name for p in d.iterdir()} == {"dpa_profile.csv", "regions.csv", "analysis.json", "analysis.png", "methods.txt"}
    assert d.name.startswith("analysis_")
    assert open(d / "dpa_profile.csv", encoding="utf-8-sig").readline().strip() == \
        "depth_lo_um,depth_hi_um,dpa,implanted_atoms_cm3,implanted_at_pct"
    assert open(d / "regions.csv", encoding="utf-8-sig").readline().strip() == \
        "name,kind,from_um,to_um,mean_dpa,mean_at_pct,representative"
    js = json.loads((d / "analysis.json").read_text(encoding="utf-8"))
    assert js["calc_method"] == "K-P quick" and js["phi"] == 1e16
    assert any(r["key"] == "indent_plastic_factor" and "provisional" in r for r in js["rules"])
    assert (d / "analysis.png").read_bytes()[:4] == b"\x89PNG"
    ind = js["indentation"]                                   # 押し込み深さの上限 2 本（PIE）も analysis.json に
    assert ind["strictK"] == 8.4 and [x["id"] for x in ind["limits"]] == ["primary", "strict"]
    m = (d / "methods.txt").read_text(encoding="utf-8")
    assert "h ≤ t/5" in m and "Kiener et al. 2012; Kareer et al. 2018" in m and "h ≤ t/8.4" in m and "Geng et al. (2024)" in m
    assert Path(a.exportAnalysis()) != d                      # 同じ分に 2 回書いても上書きしない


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
    m = (Path(a.exportAnalysis()) / "methods.txt").read_text(encoding="utf-8")
    assert "L = 1.50 µm" in m and "h ≤ L/5 = 0.30 µm" in m and "h ≤ L/8.4 = 0.18 µm" in m


def test_export_analysis_needs_phi(a):
    out = a.exportAnalysis()
    assert out == "照射量を入れてください" and not Path(out).exists()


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
    assert {p.name for p in d.iterdir()} == {"compare.png", "compare.csv"} and d.name.startswith("compare_")


def test_commands_registered(backend_two_results):
    b = backend_two_results
    texts = [i["text"] for g in b.commands("重ねて") for i in g["items"]]
    assert "選んだ 2 件を重ねて比べる" in texts
    b.select("result", b.results.ids()[0], "single")
    shown = {i["id"] for g in b.commands("") for i in g["items"]}
    assert {"result.exportAnalysis", "result.copyMethods", "result.openFolder"} <= shown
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


def test_command_export_analysis_runs_off_thread(a, backend_with_result, qtbot):
    b = backend_with_result
    assert b.runCommand("result.exportAnalysis") == NO_PHI_TEXT      # Φ が無ければ理由を返す
    a.setPhi("1e16")
    with qtbot.waitSignal(b.noticeChanged, timeout=15_000, check_params_cb=lambda *x: "書き出しました" in b.notice["text"]):
        assert b.runCommand("result.exportAnalysis") == ""
    assert b.notice["tone"] == "success" and b.notice["anchor"]
    assert (Path(b.notice["anchor"]) / "analysis.png").is_file()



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
    r = SimpleNamespace(title="t", inp=SimpleNamespace(layers=layers, calc=1, beam=SimpleNamespace(energy_keV=3000.0)),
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
        d = Path(backend.analysis.exportAnalysis())
    assert (d / "analysis.png").is_file()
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
    r = SimpleNamespace(title="t", inp=SimpleNamespace(layers=layers, calc=1, beam=SimpleNamespace(energy_keV=3000.0)),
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
    monkeypatch.setattr(analysis_ctl, "write_analysis", boom)
    assert a.exportAnalysis().startswith("書き出せませんでした")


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
