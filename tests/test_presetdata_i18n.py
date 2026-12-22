"""分析のきまり・材料プリセット・ディグレーダーのプリセット・配色の表示文が辞書を通る（4 冊目 Task 3）。

データのファイルには id と言語に依らない値だけを持つ。日本語（ja）の文は移す前と 1 文字も違わない。
"""
import importlib.util
import json
from pathlib import Path

import pytest

from srim_studio import i18n
from srim_studio.core import analysis, degrader as dg
from srim_studio.core.analysis import load_rules, pie_methods_text, with_overrides
from srim_studio.core.materials import PRESETS_PATH, builtin_presets

from i18n_residue_scan import has_japanese
from test_app_analysis import a, backend_with_result  # noqa: F401
from test_app_analysis import _make  # noqa: F401
from test_degrader import al, ta

ROOT = Path(__file__).resolve().parent.parent
RULES_RAW = json.loads(analysis.RULES_PATH.read_text(encoding="utf-8"))
PRESETS_RAW = json.loads(PRESETS_PATH.read_text(encoding="utf-8"))
DEG_RAW = json.loads(dg.PRESETS_PATH.read_text(encoding="utf-8"))
# 辞書に文を持つ材料プリセット
NOTED = ("F82H", "W", "SiC", "MA956", "PM2000", "MA957", "EUROFER97", "W-3Re")


def _keys(area, prefix=""):
    return {lang: {k for k in i18n.catalog(lang) if k.startswith(f"{area}.{prefix}")} for lang in i18n.LANGUAGES}


# ---- 分析のきまり ----------------------------------------------------------
def test_rule_labels_english(en):
    r = load_rules()
    assert r["plateau_factor"].label == "Plateau: up to this multiple of the surface value"
    assert r["plateau_factor"].source.startswith("The method follows Song et al. 2020, Acta Mater. 201, 535 (verification A)")
    assert r["damage_smooth_bins"].unit == "bins" and r["plateau_rp_cap"].unit == "× Rp"
    assert r["pillar_uniform_ratio_max"].source == ""
    for k, v in r.items():
        assert not has_japanese(v.label + v.unit + v.source), k


def test_rule_texts_japanese_unchanged():
    r = load_rules()
    assert r["plateau_factor"].label == "プラトー：表面値の何倍まで"
    assert r["plateau_factor"].source == "方式は Song et al. 2020, Acta Mater. 201, 535（確度 A）。1.2 倍はツールの約束"
    assert r["damage_smooth_bins"].unit == "ビン"
    assert r["indent_min_um"].label == "押し込みの下限（表示だけ）"
    assert r["pillar_uniform_ratio_max"].source == ""


def test_rule_language_switches_after_first_load():
    """読み込みのキャッシュが最初の言語に固定されない。"""
    ja = load_rules()["peak_fraction"].label
    i18n.set_language("en")
    try:
        assert load_rules()["peak_fraction"].label != ja
    finally:
        i18n.set_language("ja")
    assert load_rules()["peak_fraction"].label == ja


def test_rule_cites_same_in_both_languages():
    got = {}
    for lang in i18n.LANGUAGES:
        i18n.set_language(lang)
        got[lang] = {k: analysis.cite_parts(r.source) for k, r in load_rules().items()}
    i18n.set_language("ja")
    assert got["ja"] == got["en"]


def test_rule_keys_match_data():
    keys = _keys("analysis", "ruledata.")
    want = {f"analysis.ruledata.{k}.label" for k in RULES_RAW}
    want |= {f"analysis.ruledata.{k}.source" for k in RULES_RAW if k != "pillar_uniform_ratio_max"}
    want |= {f"analysis.ruledata.{k}.short" for k in RULES_RAW}
    want |= {f"analysis.ruledata.{k}.unit" for k in ("damage_smooth_bins", "plateau_surface_bins")}
    assert keys["ja"] == keys["en"] == want
    for k, v in RULES_RAW.items():
        assert not {"label_ja", "source"} & set(v), k


def test_default_source_recognised_in_any_language():
    ja = load_rules()["indent_strict_factor"].source
    i18n.set_language("en")
    try:
        en_ = load_rules()["indent_strict_factor"].source
        assert analysis.is_default_source("indent_strict_factor", ja)
        assert analysis.is_default_source("indent_strict_factor", en_)
        assert not analysis.is_default_source("indent_strict_factor", "研究室の決まり")
        assert not analysis.is_default_source("pillar_uniform_ratio_max", "")
    finally:
        i18n.set_language("ja")


def test_methods_text_branch_same_for_japanese_default_in_english():
    """日本語で保存された既定の Geng の出典を English で読んでも、厳しい側の文は Geng の説明になる。"""
    ja_src = load_rules()["indent_strict_factor"].source
    i18n.set_language("en")
    try:
        rules = with_overrides(load_rules(), {"indent_strict_factor": {"value": 8.4, "source": ja_src}})
        assert "used by Geng et al. (2024)" in pie_methods_text(2.0, rules)
    finally:
        i18n.set_language("ja")


def test_user_edited_rule_source_kept(en):
    r = with_overrides(load_rules(), {"indent_plastic_factor": {"value": 4, "source": "研究室の決まり"}})
    assert r["indent_plastic_factor"].source == "研究室の決まり"
    assert r["indent_plastic_factor"].label == "Plastic zone depth k (× indentation depth)"


def test_resubmitting_default_source_saves_nothing(a):
    """日本語の既定の出典を English の画面でそのまま出し直しても、上書きは保存されない。"""
    ja_src = load_rules()["indent_strict_factor"].source
    i18n.set_language("en")
    try:
        assert a.setRule("indent_strict_factor", "8.4", ja_src) == ""
        assert a._state["rules"] == {}
    finally:
        i18n.set_language("ja")


# ---- 材料プリセット ----------------------------------------------------------
def test_material_preset_english(en):
    ps = {m.name: m for m in builtin_presets()}
    assert ps["EUROFER97"].note.startswith("Composition grade D: V content is assumed")
    assert "Shiba" in ps["F82H"].note
    for m in ps.values():
        assert not has_japanese(m.note), m.name
    # 保存の出典は言語に依らない
    i18n.set_language("ja")
    ja = {m.name: m for m in builtin_presets()}
    for name, m in ps.items():
        assert m.density_source == ja[name].density_source
        assert [x.ed_source for x in m.atoms] == [x.ed_source for x in ja[name].atoms]


def test_material_preset_japanese_unchanged():
    ps = {m.name: m for m in builtin_presets()}
    assert ps["EUROFER97"].note.startswith("組成のおすすめ度 D：V は仮定")
    assert ps["SiC"].note == ("density: Snead 2017 Density, porosity, and fiber volume fraction / "
                              "格子結合エネルギー 3.0 eV（C）は出典のない既定値。")
    assert ps["SiO2"].note == ""
    assert i18n.t("presetdata.material.EUROFER97.grade_reason") == "V は仮定（仕様 0.15–0.25 wt% の中央 0.20 wt%、目標値なし）"


def test_material_preset_keys_match_data():
    keys = _keys("presetdata", "material.")
    names = {p["name"] for p in PRESETS_RAW}
    want = {f"presetdata.material.{n}.note" for n in NOTED}
    want |= {f"presetdata.material.{p['name']}.grade_reason" for p in PRESETS_RAW if "composition_grade" in p}
    assert set(NOTED) <= names
    assert keys["ja"] == keys["en"] == want
    for p in PRESETS_RAW:
        assert not {"note", "composition_grade_reason_ja"} & set(p), p["name"]


def test_seeded_workspace_note_in_current_language(tmp_path, en):
    from srim_studio.core.workspace import Workspace
    ws = Workspace(tmp_path / "ws.json")
    ws.seed()
    assert ws.materials
    for m in ws.materials.values():
        assert not has_japanese(m.note + m.layers[0].material.note), m.name


# ---- ディグレーダーのプリセット ------------------------------------------------
def _from_preset():
    return dg.degrader_from_preset(dg.builtin_presets()[0], "d1", resolve=lambda f: {"Al": al(), "Ta": ta()}[f])


def test_degrader_preset_english(en):
    p = dg.builtin_presets()[0]
    assert p["name"] == "Kasada lab 18-hole wheel"
    assert p["groups"][-1]["label"] == "Thick Ta shield"
    d = _from_preset()
    assert d.name == p["name"] and d.entries[-1].name() == "Thick Ta shield"
    assert not has_japanese(d.name + d.note + "".join(e.name() for e in d.entries))
    i18n.set_language("ja")          # 作った物は利用者のデータ。言語を変えても訳し直さない
    assert d.name == "Kasada lab 18-hole wheel" and d.entries[-1].name() == "Thick Ta shield"


def test_degrader_preset_japanese_unchanged():
    d = _from_preset()
    assert d.name == "笠田研 18 穴ホイール" and d.entries[-1].label == "厚い Ta 遮蔽"
    assert d.note == ("穴 3・Al 5.0 µm ×4・Al 5.5 µm ×4・Al 6.0 µm ×4・厚い Ta（遮蔽）×3。スロットは 12 時の位置を 0 番として"
                      "時計回りに 20° ずつ（写真と手描きの図から）。Ta の厚さは不明（遮蔽なのでビームを止める扱い）。")


def test_degrader_preset_keys_match_data():
    keys = _keys("presetdata", "degrader.")
    want = set()
    for p in DEG_RAW:
        want |= {f"presetdata.degrader.{p['id']}.{f}" for f in ("name", "note")}
        want |= {f"presetdata.degrader.{p['id']}.{g['id']}" for g in p["groups"] if "id" in g}
        assert not {"name", "note"} & set(p)
        assert not any("label" in g for g in p["groups"])
    assert keys["ja"] == keys["en"] == want


# ---- 配色 ---------------------------------------------------------------
def test_palette_names_english(en):
    from srim_studio.app.backend import palette_list
    rows = palette_list()
    assert len(rows) == 22
    for p in rows:
        assert p["name"] and p["source"] and not has_japanese(p["name"] + p["source"]), p["id"]
    assert next(p for p in rows if p["id"] == "kissaten")["name"] == "Kissaten"


def test_palette_names_japanese_unchanged():
    from srim_studio.app.backend import palette_list
    rows = {p["id"]: p for p in palette_list()}
    assert (rows["kissaten"]["name"], rows["kissaten"]["source"]) == ("純喫茶", "レトロ配色 02")
    assert rows["cherenkov"]["name"] == "チェレンコフ光の青（標準）"


def test_palette_keys_match_data():
    from srim_studio.app.backend import PALETTE_IDS
    keys = _keys("palette")
    want = {f"palette.{p}.{f}" for p in PALETTE_IDS if p != "cherenkov" for f in ("name", "source")}
    assert keys["ja"] == keys["en"] == want


def test_palettes_js_is_the_generator_output(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("gen_palettes", ROOT / "scripts" / "gen_palettes.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    real = mod.OUT
    out = tmp_path / "palettes.js"
    monkeypatch.setattr(mod, "ROOT", tmp_path)
    monkeypatch.setattr(mod, "OUT", out)
    assert mod.main() == 0
    assert out.read_text(encoding="utf-8") == real.read_text(encoding="utf-8")


def test_user_edited_rule_source_shown_as_stored_in_english(a):
    i18n.set_language("en")
    try:
        assert a.setRule("indent_plastic_factor", "4", "研究室の決まり") == ""
        assert next(r for r in a.rules if r["key"] == "indent_plastic_factor")["source"] == "研究室の決まり"
        line = next(x for x in a.indent["limits"] if x["id"] == "primary")
        assert (line["source"], line["cite"]) == ("研究室の決まり", "研究室の決まり")
    finally:
        i18n.set_language("ja")


# ---- methods.txt と元に戻すの短い名前 ----------------------------------------
BASE_METHODS_SOURCES = (
    "Sources of the indentation limits:\n"
    "- h ≤ t/5: Kiener et al. 2012, J. Mater. Res. 27, 2724 / Kareer et al. 2018, J. Nucl. Mater. 498, 274\n"
    "- h ≤ t/8.4: Geng et al. 2024, J. Nucl. Mater. 593, 155013 (the plastic zone is a hemisphere of radius R = 3a, with a = h/tan 19.7° (the Berkovich equivalent angle): "
    "Sec. 2, Eq. 14, Fig. 1). The factor 8.4 is a conversion made in SRIM Studio, rounding 3/tan 19.7° ≈ 8.38")


def test_methods_rule_sources_independent_of_ui_language():
    """methods.txt の出典の行は画面の言語で変わらない（いつも英語）。"""
    got = {}
    for lang in i18n.LANGUAGES:
        i18n.set_language(lang)
        try:
            got[lang] = pie_methods_text(2.0, load_rules())
        finally:
            i18n.set_language("ja")
    assert got["en"] == got["ja"]
    assert got["en"].endswith("\n\n" + BASE_METHODS_SOURCES)


def test_rule_short_name_in_undo(a):
    assert a.setRule("indent_plastic_factor", "4", "") == ""
    assert "塑性域の深さ k" in a._b.undoText and "押し込み深さの何倍" not in a._b.undoText
    i18n.set_language("en")
    try:
        assert a.setRule("indent_plastic_factor", "6", "") == ""
        assert "Depth of the plastic zone k" in a._b.undoText and not has_japanese(a._b.undoText)
    finally:
        i18n.set_language("ja")
