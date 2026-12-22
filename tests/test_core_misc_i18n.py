"""ディグレーダーと分析の判定、Tips の取り込み、書き出す形式、作業ファイルの文が辞書を通る（3 冊目の最後）。

保存する文（計算の失敗の理由・結果フォルダの degrader.json の注意）はコードで残し、旧い欄は日本語のまま。
"""
import json
from pathlib import Path

import numpy as np
import pytest

from srim_studio import i18n
from srim_studio.core import analysis, export_set
from srim_studio.core import degrader as dg
from srim_studio.core import tips as core_tips
from srim_studio.core.degrader import Degrader, DegraderEntry, DegraderError
from srim_studio.core.messages import error_value, render, to_saved
from srim_studio.core.workspace import BeamObj, Workspace, delete_degrader

from i18n_residue_scan import has_japanese
from test_analysis import RULES, synth, synth_flat_then_peak, synth_narrow_plateau, synth_ratio3
from test_degrader import _fake_run, al, kasada, sample_job, ta


# ---- Tips の取り込み ----------------------------------------------------------
def test_tips_reads_japanese_cite_in_english(en):
    res = core_tips.parse_pasted("## 1. 見出し\n本文\n出典: Was 2007")
    assert res["cards"][0]["title"] == "見出し"
    assert res["cards"][0]["citation"] == "Was 2007" and res["cards"][0]["warnings"] == []


def test_tips_import_warnings_and_reasons_english(en):
    res = core_tips.parse_pasted("## " + "x" * 31 + "\n" + "y" * 121 + "\n出典: Was\n\n## 題\n本文だけ\n\n## 1.\n本文\n出典: a")
    assert res["cards"][0]["warnings"] == ["The title is longer than 30 characters (31)",
                                           "The text is longer than about 120 characters (121)"]
    assert [r["reason"] for r in res["rejected"]] == ["No source line (“Source: …”)", "No title"]
    assert res["rejected"][1]["title"] == "(no title)"
    j = core_tips.parse_pasted('{"tips": [1, {"title": "a", "body": "b"}, {"citation": "c"}]}')
    assert [(r["title"], r["reason"]) for r in j["rejected"]] == [
        ("Card 1", "Wrong format"), ("a", "No source"), ("Card 3", "No title or text")]
    assert core_tips.parse_pasted("{x")["rejected"][0]["reason"].startswith("Cannot read the JSON (")


def test_tips_load_problems_english(en, tmp_path):
    f = tmp_path / "t.json"
    f.write_text(json.dumps({"version": 1, "tips": [1, {"title": "a"}, {"title": "a", "body": "b", "citation": "c", "image": "x.gif"}]}),
                 encoding="utf-8")
    _, problems = core_tips.load_tips(f)
    assert problems == ["Card 1: wrong format", "Card 2: missing body, citation",
                        "Card 3: the image format of x.gif is not supported (.png, .jpg, .jpeg, .svg)"]
    assert not any(has_japanese(p) for p in problems)


def test_tips_japanese_unchanged(tmp_path):
    res = core_tips.parse_pasted("## " + "x" * 31 + "\n" + "y" * 121 + "\n出典: Was\n\n## 題\n本文だけ\n\n## 1.\n本文\n出典: a")
    assert res["cards"][0]["warnings"] == ["見出しが 30 字を超えています（31 字）", "本文が 120 字くらいを超えています（121 字）"]
    assert [r["reason"] for r in res["rejected"]] == ["出典の行（「出典: …」）がありません", "見出しがありません"]
    assert res["rejected"][1]["title"] == "（見出しなし）"
    f = tmp_path / "t.json"
    f.write_text(json.dumps({"version": 1, "tips": [1, {"title": "a"}]}), encoding="utf-8")
    assert core_tips.load_tips(f)[1] == ["1 枚目：形が違います", "2 枚目：body・citation がありません"]


# ---- 書き出す形式 ---------------------------------------------------------------
def test_export_format_labels_english(en):
    assert [export_set.format_label(f) for f, _ in export_set.FORMATS] == [
        "Excel + images (PNG)", "Excel", "CSV (raw data)", "PNG", "JPEG", "TIF"]
    assert export_set.dialog_filter("excel") == "Excel workbook (*.xlsx)"
    assert export_set.dialog_filter("tif") == "TIFF image (*.tif *.tiff)"
    with pytest.raises(ValueError, match="Unknown format: x"):
        export_set.write("x", Path("a"), None, None, [])


def test_export_format_labels_japanese_unchanged():
    assert [export_set.format_label(f) for f, _ in export_set.FORMATS] == [
        "Excel ＋ 画像（PNG）", "Excel", "CSV（生データ）", "PNG", "JPEG", "TIF"]
    assert export_set.dialog_filter("excel_png") == "Excel ブック (*.xlsx)"


def test_export_format_ids_unchanged():
    assert [f for f, _ in export_set.FORMATS] == ["excel_png", "excel", "csv", "png", "jpeg", "tif"]


# ---- 分析の判定 -----------------------------------------------------------------
def test_analysis_rule_names_english(en):
    assert [analysis.region_name(k) for k in ("damage_layer", "plateau", "peak")] == [
        "Whole damaged layer", "Plateau", "Peak"]                    # 用語集どおり
    p = synth_flat_then_peak()
    assert [r.name for r in analysis.default_regions(p, RULES, 1.2)][:3] == ["Whole damaged layer", "Plateau", "Peak"]
    assert analysis.new_custom_region(p, RULES, []).name == "Custom 1"


def test_analysis_rule_names_japanese_unchanged():
    p = synth_flat_then_peak()
    assert [r.name for r in analysis.default_regions(p, RULES, 1.2)] == [
        "損傷層の全体", "プラトー", "ピーク", "押し込みの塑性域", "マイクロピラー"]
    assert analysis.new_custom_region(p, RULES, []).name == "任意 1"


def test_analysis_tables_follow_language_after_import(en):
    assert analysis.region_name("indent") == "Indentation plastic zone" and analysis.region_name("pillar") == "Micropillar"
    i18n.set_language("ja")
    assert analysis.region_name("indent") == "押し込みの塑性域"


def test_plateau_reasons_english(en):
    a = analysis.auto_regions(synth_narrow_plateau(), RULES, 5.0)
    assert a.plateau_reason == "No plateau: its width is 8% of the damaged layer, below the minimum of 20%"
    from test_analysis import _surface_peak
    b = analysis.auto_regions(_surface_peak([1, 0.3, 0.05, 0.005]), RULES, 0.05)
    assert b.plateau_reason == "No plateau: the peak is close to the surface (the plateau would overlap the peak band)"
    z = analysis.auto_regions(synth(np.round(0.1 * np.arange(1, 11), 10), np.zeros(10), np.zeros(10)), RULES, 1.0)
    assert z.plateau_reason == "No vacancies"


def test_pillar_warnings_english(en):
    w = analysis.pillar(synth_ratio3(), 0.6, RULES)["warnings"]
    assert w[0] == "The diameter (300 nm) is below 400 nm. Consider a cross-sectional pillar or indentation"
    assert w[1].startswith("Within the pillar height, the max/min dpa ratio is 3.0, above 2 (damage is uniform only from "
                           "the surface to ") and w[1].endswith(" nm). Consider a cross-sectional pillar")


def test_pillar_and_rule_texts_japanese_unchanged():
    w = analysis.pillar(synth_ratio3(), 0.6, RULES)["warnings"]
    assert w[0] == "直径 300 nm が 400 nm 未満です。断面ピラーか押し込みを検討してください"
    assert w[1].startswith("ピラーの高さ内で dpa の最大÷最小が 3.0 で、2 を超えています（損傷量が一様なのは表面から ")
    assert analysis.validate_rule("damage_edge_mode", "x") == "次のどれかにしてください：「fraction」、「peak」"
    assert analysis.validate_rule("damage_smooth_bins", 2) == "奇数にしてください（前後を対称にならすため）"
    assert analysis.short_cite(RULES["indent_plastic_factor"].source) == "Kiener 2012・Kareer 2018"


def test_validate_rule_english(en):
    assert analysis.validate_rule("no_such_rule", 1) == "That rule does not exist"
    assert analysis.validate_rule("damage_edge_mode", "x") == "Use one of: “fraction”, “peak”"
    assert analysis.validate_rule("indent_plastic_factor", "5") == "Enter a number"
    assert analysis.validate_rule("indent_plastic_factor", -1) == "Use a value greater than 0"
    assert analysis.validate_rule("damage_smooth_bins", 2.5) == "Use an integer"
    assert analysis.validate_rule("damage_smooth_bins", 2) == "Use an odd number (so the smoothing is symmetric)"
    assert analysis.validate_rule("damage_edge_fraction", 1.0) == "Use a value less than 1"
    assert analysis.validate_rule("peak_fraction", 1.5) == "Use a value of 1 or less"
    assert analysis.validate_rule("plateau_factor", 0.9) == "Use a value of 1 or more"
    assert analysis.short_cite(RULES["indent_plastic_factor"].source) == "Kiener 2012, Kareer 2018"


# ---- ディグレーダーの名前・検証・判定 ------------------------------------------------
def test_degrader_entry_names_english(en):
    d = kasada()
    assert [e.name() for e in d.entries[:4]] == ["Open", "Al 5 µm", "Al 5.5 µm", "Al 6 µm"]
    assert DegraderEntry("foil").name() == "Foil"
    assert DegraderEntry("shield", ta(), 50.0).name() == "Ta 50 µm shield"
    assert dg.kind_label("open") == "Open (pass-through)"


def test_degrader_entry_names_japanese_unchanged():
    assert [e.name() for e in kasada().entries[:4]] == ["穴", "Al 5 µm", "Al 5.5 µm", "Al 6 µm"]
    assert DegraderEntry("shield", ta()).name() == "Ta 遮蔽" and DegraderEntry("foil").name() == "箔" and dg.kind_label("open") == "穴（素通し）"


def test_degrader_validation_english(en):
    d = kasada(100.0)
    d.slot_map[0] = None
    d.entries[1].thickness_um = 0
    errs, _ = dg.validate(d)
    assert "Type 2 (Al): the foil thickness must be greater than 0" in errs
    assert "1 slot is not assigned (1)" in errs
    only_shield = Degrader("x", "s", "slots", 2, [DegraderEntry("shield", ta(), 50.0)], [0, 0])
    assert dg.validate(only_shield)[0] == [
        "There is no open or foil type (with shields only, the beam never reaches the sample)"]
    f = Degrader("f", "f", "fractions", 0, [DegraderEntry("open", percent=10.0), DegraderEntry("foil", al(), 5.0, percent=30.0),
                                           DegraderEntry("shield", ta(), 50.0, percent=0.0)])
    warns = dg.validate(f)[1]
    assert warns == ["The fractions add up to 40 %. They are scaled to a total of 100 % before use",
                     "Some types are not used: Ta 50 µm shield"]
    assert not any(has_japanese(x) for x in errs + warns)


def test_degrader_to_slots_warnings_english(en):
    d = Degrader("f", "f", "fractions", 0, [DegraderEntry("open", percent=20.0), DegraderEntry("foil", al(), 5.0, percent=78.0),
                                           DegraderEntry("shield", ta(), 50.0, percent=2.0)])
    _, _, warns = dg.to_slots(d, 18)
    assert "“Ta 50 µm shield” is 2 %, which rounds to 0 of 18 slots" in warns
    assert any(w.startswith("The rounding deviation is at most ") and w.endswith(" percentage points (18 slots)") for w in warns)


def test_shield_and_foil_judgements_english(en):
    class T:
        def __init__(self, rp, sd, e_out):
            self.v = {"range_um": rp, "long_strag_um": sd}
            self.e_out = e_out

        def at(self, e, k):
            return self.v[k]

        def residual_energy(self, e, t):
            return self.e_out
    d = Degrader("d", "d", "slots", 3, [DegraderEntry("foil", al(), 5.0), DegraderEntry("shield", ta(), 50.0),
                                        DegraderEntry("shield")], [0, 1, 2])
    beam = sample_job().inp.beam
    rows = dg.check_shields(d, beam, lambda m: T(10.0, 1.0, 0.0))
    assert rows[0]["text"] == "Stops the beam (projected range 10 µm + 3σ = 13 µm ≤ thickness 50 µm)"
    assert rows[1]["text"] == "Treated as stopping the beam because it is a shield (its material or thickness is not set, so it is not compared with the range)"
    rows = dg.check_shields(d, beam, lambda m: T(60.0, 1.0, 0.0))
    assert rows[0]["text"] == ("May not stop the beam (projected range 60 µm + 3σ = 63 µm > thickness 50 µm). "
                               "Make the shield thicker")
    assert dg.foil_estimates(d, beam, lambda m: T(1.0, 0.1, 0.0))[0]["text"] == "The ions are almost completely stopped in this foil"
    assert dg.foil_estimates(d, beam, lambda m: T(1.0, 0.1, 1234.0))[0]["text"] == "Exits at about 1.23 MeV (CSDA estimate)"


def test_shield_and_foil_judgements_japanese_unchanged():
    class T:
        def at(self, e, k):
            return {"range_um": 10.0, "long_strag_um": 1.0}[k]

        def residual_energy(self, e, t):
            return 1234.0
    d = Degrader("d", "d", "slots", 2, [DegraderEntry("foil", al(), 5.0), DegraderEntry("shield", ta(), 50.0)], [0, 1])
    beam = sample_job().inp.beam
    assert dg.check_shields(d, beam, lambda m: T())[0]["text"] == "止まります（射影飛程 10 µm + 3σ = 13 µm ≤ 厚さ 50 µm）"
    assert dg.foil_estimates(d, beam, lambda m: T())[0]["text"] == "抜けたあと約 1.23 MeV（CSDA の見積もり）"


def test_degrader_error_carries_code_old_field_japanese(en):
    """DegraderError はコードを運ぶ：c.error に入れると旧い欄は日本語、新しい欄はコード、画面は今の言語。"""
    only_shield = Degrader("x", "s", "slots", 2, [DegraderEntry("shield", ta(), 50.0)], [0, 0])
    with pytest.raises(DegraderError) as ei:
        dg.plan_jobs(only_shield, sample_job())
    v = error_value(ei.value)
    assert isinstance(v, dict)
    old, new = to_saved(v)
    assert old == "穴か箔が 1 つもありません（遮蔽だけではビームが試料に当たりません）" and new == v
    assert render(v) == "There is no open or foil type (with shields only, the beam never reaches the sample)"


def test_run_plan_failure_is_coded_with_nested_job_errors(en):
    class R:
        def start(self, jobs):
            pass

        def wait(self):
            pass

        def status(self):
            return {"state": "failed", "error": None,
                    "jobs": [{"id": "a", "name": "A", "state": "failed", "error": {"code": "run.sched.worker_prep",
                                                                                   "params": {"slot": 2, "error": "boom"}}},
                             {"id": "b", "name": "B", "state": "cancelled", "error": None}]}
    plan = dg.plan_jobs(kasada(100.0), sample_job())
    with pytest.raises(DegraderError) as ei:
        dg.run_plan(R(), plan)
    v = error_value(ei.value)
    assert str(ei.value) == ("The degrader calculation did not finish (A: Could not prepare worker 2: boom; B: cancelled)")
    assert to_saved(v)[0] == "ディグレーダーの計算が終わりませんでした（A: ワーカー 2 を準備できませんでした: boom; B: cancelled）"
    assert ei.value.cancelled is True          # 画面は文でなくこの印で中止と失敗を分ける


class _Table:
    """SR Module の代わり：射影飛程 10 µm・ばらつき 1 µm・抜けたあと 1.234 MeV。"""
    def at(self, e, k):
        return {"range_um": 10.0, "long_strag_um": 1.0}[k]

    def residual_energy(self, e, t):
        return 1234.0


def test_saved_entry_names_in_errors_do_not_depend_on_language(en):
    """自動の名前（穴・箔・遮蔽）は保存する失敗の理由の中でもコード：English で保存しても旧い欄は日本語の名前。"""
    d = Degrader("d", "d", "slots", 3, [DegraderEntry("open"), DegraderEntry("foil", None, 5.0), DegraderEntry("shield")],
                 [0, 1, 2])
    with pytest.raises(DegraderError) as ei:
        dg.plan_jobs(d, sample_job())
    v = error_value(ei.value)
    assert to_saved(v)[0] == "種類 2（5 µm）：箔の材料を選んでください"
    d.entries[1].thickness_um = None
    with pytest.raises(DegraderError) as ei:
        dg.plan_jobs(d, sample_job())
    v = error_value(ei.value)
    assert to_saved(v)[0].splitlines()[0] == "種類 2（箔）：箔の材料を選んでください"
    assert render(v).splitlines()[0] == "Type 2 (Foil): choose a material for the foil"
    assert DegraderEntry("shield").name() == "Shield"


def _write_bundle(tmp_path, name):
    from srim_studio.core.materials import material_from_formula
    lang = i18n.current()
    i18n.set_language("ja")        # プリセットから作った名前は作った時の言語の利用者のデータ。比べる入力はそろえる
    try:
        d = kasada(100.0)
    finally:
        i18n.set_language(lang)
    d.entries.insert(1, DegraderEntry("foil", al(), 0.02))          # 境界をそろえられない箔（按分の注意を出す）
    d.slot_map = [0, 1, 2, 2, 3, 4, 5]
    d.n_slots = len(d.slot_map)
    plan, stack, trans = _fake_run(tmp_path / name, d)
    d2 = Degrader("s", "s", "slots", 2, [DegraderEntry("shield", ta(), 50.0), DegraderEntry("shield")], [0, 1])
    checks = dg.check_shields(d2, sample_job().inp.beam, lambda m: _Table())
    summary = dg.finish(plan, stack, trans, tmp_path / name / "bundle", {"srim-studio": "9.9"}, checks)
    return tmp_path / name / "bundle", summary


def test_degrader_results_do_not_depend_on_language(tmp_path):
    """同じ入力で、ja と en の書き出し（methods.txt・CSV・degrader.json の旧い欄）が 1 バイトも違わない。"""
    b_ja, s_ja = _write_bundle(tmp_path, "ja")
    i18n.set_language("en")
    try:
        b_en, s_en = _write_bundle(tmp_path, "en")
    finally:
        i18n.set_language("ja")
    for rel in ("combined/methods.txt", "type_open/methods.txt", "type_foil1/methods.txt", "degrader_summary.csv"):
        assert (b_ja / rel).read_bytes() == (b_en / rel).read_bytes(), rel
    for folder in sorted(p.name for p in b_ja.iterdir() if p.is_dir()):
        assert (b_ja / folder / "recipe.json").read_bytes() == (b_en / folder / "recipe.json").read_bytes(), folder
    j_ja = json.loads((b_ja / "degrader.json").read_text(encoding="utf-8"))
    j_en = json.loads((b_en / "degrader.json").read_text(encoding="utf-8"))
    j_ja.pop("folders"), j_en.pop("folders")
    assert j_ja == j_en
    assert [c["label"] for c in j_ja["shield_checks"]] == ["Ta 50 µm 遮蔽", "遮蔽"]
    assert j_ja["shield_checks"][0]["text"] == "止まります（射影飛程 10 µm + 3σ = 13 µm ≤ 厚さ 50 µm）"
    assert [t["label"] for t in j_ja["types"]] == [t["label"] for t in j_en["types"]]
    assert j_ja["adjustments"] and j_ja["warnings"] and all(has_japanese(x) for x in j_ja["adjustments"] + j_ja["warnings"])
    i18n.set_language("en")
    assert [render(m) for m in j_en["warning_msgs"]][0].endswith(
        ": the boundary bin was apportioned by length, so the bin nearest the sample surface contains a little of the foil")


# ---- 作業ファイル ---------------------------------------------------------------
def test_workspace_load_errors_english(en, tmp_path):
    p = tmp_path / "workspace.json"
    p.write_text("{x", encoding="utf-8")
    ws = Workspace(p)
    msg = ws.load()
    assert msg.startswith("Could not read the workspace file. It was moved to ") and msg.endswith(
        " and the app starts from a fresh state.")
    p.write_text(json.dumps({"version": 10 ** 6}), encoding="utf-8")
    assert Workspace(p).load().startswith("The workspace file was saved by a newer version of this app.")


def test_workspace_delete_refusals_english(en, tmp_path):
    from test_degrader import kasada as _k
    ws = Workspace(tmp_path / "w.json")
    d = _k()
    ws.degraders[d.id] = d
    ws.beams["b1"] = BeamObj("b1", "Si", None, 3000.0, degrader_id=d.id)
    assert delete_degrader(ws, d.id) == "1 beam uses this degrader. Detach it from the beam first."


def test_workspace_scan_problems_english(en, tmp_path):
    from srim_studio.core.workspace import scan_result_dir
    (tmp_path / "r").mkdir()
    (tmp_path / "r" / "recipe.json").write_text("{x", encoding="utf-8")
    _, problems = scan_result_dir(tmp_path / "r", None)
    assert problems == ["r: cannot read recipe.json"]


def test_refused_degrader_start_saves_code_old_field_japanese(en, backend_fake):
    """English で、ディグレーダー付きの計算の開始が断られたとき（ディグレーダーの検証のエラー）、旧い欄は日本語・新しい欄はコード。"""
    from test_app_sequence import make
    b = backend_fake
    ids = make(b, [1000])
    did = b.degraders.createFromPreset("kasada-18")
    bid = b.ws.calcs[ids[0]].beam_id
    assert b.degraders.attach(bid, did) == ""
    b.ws.degraders[did].name = ""                  # 検証で落ちる
    b.seq.addToSequence(ids)
    b.seq.runAll()
    c = b.ws.calcs[ids[0]]
    assert isinstance(c.error, dict), c.error
    old, new = to_saved(c.error)
    assert old == "ディグレーダーの名前が空です" and new == c.error
    assert render(c.error) == "The degrader name is empty"


def test_degrader_ctl_not_found_is_coded(en, backend_fake):
    from srim_studio.core.messages import CodedStr
    b = backend_fake
    mid, bid = next(iter(b.ws.materials)), next(iter(b.ws.beams))
    cid = b.createCalcs([mid], [bid])[0]
    msg = b.degraders.start(cid)                   # ビームにディグレーダーが無い
    assert isinstance(msg, CodedStr) and not has_japanese(msg)
    assert to_saved(msg.coded)[0] == i18n.t_in("ja", "degrader.err.no_degrader_on_beam")
