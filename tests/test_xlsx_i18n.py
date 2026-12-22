"""Excel のブックは書き出した時の画面の言語（シート名・注記・入力の案内・dpa の注記）。日本語のブックは 6 冊目の前と同じ。

固定の写し fixtures/i18n_p6/xlsx_ja_cells.json は、ブックを辞書に移す前のコードで作った（scripts/srim_i18n_p6_xlsx_golden.py が
このファイルの dump_all を使う。だから、上の import は前のコードにもある名前だけ）。"""
import json
import re
from pathlib import Path

import openpyxl
import pytest

from i18n_residue_scan import has_fullwidth_punct, has_japanese
from srim_studio import i18n
from srim_studio.core import analysis, xlsx_export
from srim_studio.core.references import RefEntry, References
from srim_studio.core.xlsx_export import split_note, write_workbook
from test_app_analysis import a, backend_with_result  # noqa: F401
from test_xlsx_export import SRC1, SRC2, _data

FIX = Path(__file__).parent / "fixtures" / "i18n_p6"
OLD_PIE, NEW_PIE = "PIE (post-irradiation testing)", "PIE (post-irradiation examination)"
UNRESOLVED = ["My notebook p.3", "手入力", "X 2000 Table 1（母相 Fe の値を流用）",
              "混合則（vol% SiC 60・Al2O3 40・各相の密度から、気孔なし）"]      # 保存の形（表示はブックの言語）
VARIANTS = ("full", "kp_no_range", "refs_text")


def _regions(name="Damaged layer"):
    return {"regions": [{"name": name, "kind": "damage_layer", "from_um": 0.0, "to_um": 1.8, "mean_dpa": 0.9,
                         "mean_at_pct": 0.01, "representative": True},
                        {"name": "Plateau", "kind": "plateau", "from_um": 0.0, "to_um": 1.0, "mean_dpa": None,
                         "mean_at_pct": None, "representative": False}],
            "regions_phi": 1e16,
            "pie": [("Damage layer thickness t", 1.8, "µm"), ("Indentation limit t/5", 0.36, "µm")],
            "plan": [("Flux φ", 5.3e11, "ions/(cm²·s)")],
            "rules": [("Edge of the damaged layer", 0.1, "", "Someone 2020", False), ("Aspect ratio", 2.5, "", "", True),
                      ("Plateau factor", 1.2, "", "Someone 2021", True)]}


def _refs(lang):
    return References([RefEntry(SRC1, [i18n.t_in(lang, "refs.use.srim"), "lattice: Si"]), RefEntry(SRC2, ["E_d: Si", "E_d: O"])],
                      [(f"E_d: X{i}", s) for i, s in enumerate(UNRESOLVED)], ["Edge: Someone 2020"],
                      "SRIM Studio, https://example.org", lang)


def book_data(tmp_path, lang, variant="full", caution_field="caution", *, title="SiO2 / Ar 200 keV", layer_name="SiO2",
              region="Damaged layer"):
    d = _data(tmp_path, title=title, layer_name=layer_name, fc=variant == "full", current_uA=0.5, charge=2, target_dpa=1.0,
              refs=None if variant == "refs_text" else _refs(lang), refs_text="[1] A\n    Used for: x\n")
    for t in d.tables:                      # 表は 6 行で足りる（固定の写しを小さく）
        t.data = t.data[:6]
    d.bin_layer = d.bin_layer[:6]
    if variant == "full":
        setattr(d, caution_field, i18n.t_in(lang, "cautions.fc_dpa"))
        d.regions_sheet = _regions(region)
        d.methods_extra = analysis.pie_methods_text(1.8, analysis.load_rules())
    if variant == "kp_no_range":
        d.tables = [t for t in d.tables if t.name != "RANGE.txt"]
    d.lang = lang
    return d


def _dump(wb) -> dict:
    """シート名、全セルの値（式は式の文字列）、入力の検証の題と文、名前付きセルの行き先。書き出した日時は伏せる。"""
    out = {"sheets": list(wb.sheetnames), "names": {k: dn.attr_text for k, dn in wb.defined_names.items()},
           "cells": {}, "validations": {}}
    for i, ws in enumerate(wb):
        out["cells"][str(i)] = {c.coordinate: re.sub(r"\d{4}-\d\d-\d\d \d\d:\d\d", "<time>", c.value)
                                if isinstance(c.value, str) else c.value
                                for row in ws.iter_rows() for c in row if c.value is not None}
        out["validations"][str(i)] = {str(v.sqref): [v.promptTitle, v.prompt, v.errorTitle, v.error, v.formula1]
                                      for v in ws.data_validations.dataValidation}
    return out


def _book(tmp_path, lang, variant="full", caution_field="caution", **kw):
    tmp_path.mkdir(parents=True, exist_ok=True)
    return openpyxl.load_workbook(write_workbook(tmp_path / f"{lang}_{variant}.xlsx",
                                                 book_data(tmp_path, lang, variant, caution_field, **kw)))


def dump_all(tmp_path, lang, caution_field="caution") -> dict:
    return {v: _dump(_book(tmp_path / v, lang, v, caution_field)) for v in VARIANTS}


def _all_strings(node) -> list[str]:
    if isinstance(node, dict):
        return [s for v in node.values() for s in _all_strings(v)]
    if isinstance(node, list):
        return [s for v in node for s in _all_strings(v)]
    return [node] if isinstance(node, str) else []


def _by_column(d: dict, pick) -> dict:
    """(シート, 列) → 上から順の値。英語の注記は行数が違い、2 枚目の左の列は行がずれるので、行番号では比べない。"""
    out: dict = {}
    for i, cells in d["cells"].items():
        for at, v in sorted(cells.items(), key=lambda x: int(re.sub(r"\D", "", x[0]))):
            if pick(v):
                out.setdefault((i, re.sub(r"\d", "", at)), []).append(v)
    return out


def _formulas(d: dict) -> dict:
    return _by_column(d, lambda v: isinstance(v, str) and v[:1] == "=")


def _at_names(wb) -> dict:
    """名前付きセル・範囲 → 先頭のセルの値と、範囲の行数。"""
    out = {}
    for k, dn in wb.defined_names.items():
        (sheet, ref), = dn.destinations
        cells = wb[sheet][ref]
        out[k] = (cells[0][0].value, len(cells)) if isinstance(cells, tuple) else (cells.value, 1)
    return out


def _keys(prefix: str) -> list[str]:
    keys = [k for k in i18n.catalog("ja") if k.startswith(prefix)]
    assert keys, prefix
    return keys


def test_ja_workbook_unchanged(tmp_path):
    want = json.loads((FIX / "xlsx_ja_cells.json").read_text(encoding="utf-8"))
    hits = [at for at, v in want["full"]["cells"]["3"].items() if OLD_PIE in str(v)]
    assert len(hits) == 1
    want["full"]["cells"]["3"][hits[0]] = want["full"]["cells"]["3"][hits[0]].replace(OLD_PIE, NEW_PIE)   # 例外は PIE の正式名と、
    head = " (as entered):"                                                   # 論文用の英文の出典の見出しから取った括弧だけ
    assert want["full"]["cells"]["2"]["A5"].count(head) == 1
    want["full"]["cells"]["2"]["A5"] = want["full"]["cells"]["2"]["A5"].replace(head, ":")
    assert dump_all(tmp_path, "ja") == want


@pytest.mark.parametrize("variant", VARIANTS)
def test_en_workbook_has_no_japanese(tmp_path, variant):
    d = _dump(_book(tmp_path, "en", variant))
    assert not [s for s in _all_strings(d) if has_japanese(s) or has_fullwidth_punct(s)]


def test_en_workbook_same_cells_as_ja(tmp_path):
    """言語で変わるのは文だけ：1・3・4 枚目は同じセルに同じ種類の値、数と英語のラベルは同じ。"""
    ja, en = _dump(_book(tmp_path / "ja", "ja")), _dump(_book(tmp_path / "en", "en"))
    for i in "023":
        assert set(ja["cells"][i]) == set(en["cells"][i]), i
    number = lambda v: not isinstance(v, str)  # noqa: E731
    assert _by_column(ja, number) == _by_column(en, number)
    assert [v[4] for v in ja["validations"]["1"].values()] == [v[4] for v in en["validations"]["1"].values()]
    assert set(ja["validations"]["1"]) == set(en["validations"]["1"])


def test_user_data_kept_in_en(tmp_path):
    d = _dump(_book(tmp_path, "en", title="照射 A", layer_name="石英", region="自分の範囲"))
    s = _all_strings(d)
    assert "照射 A" in s and any("石英" in x for x in s) and "自分の範囲" in s


def test_en_formulas_reference_existing_sheets(tmp_path):
    wb, wj = _book(tmp_path, "en"), _book(tmp_path / "ja", "ja")
    assert all(dest in wb.sheetnames for dn in wb.defined_names.values() for dest, _ in dn.destinations)
    en, ja = _dump(wb), _dump(wj)
    f = _formulas(en)
    used = {name for vs in f.values() for v in vs for name in re.findall(r"'([^']+)'!", v)}
    assert used and used <= set(wb.sheetnames)
    raw = {lang: xlsx_export.sheet_name("raw", lang) for lang in ("ja", "en")}
    assert sum(map(len, f.values())) > 80
    assert f == {k: [v.replace(raw["ja"], raw["en"]) for v in vs] for k, vs in _formulas(ja).items()}
    names = lambda w: {k: (v.replace(raw["ja"], raw["en"]) if isinstance(v, str) else v, n)  # noqa: E731
                       for k, (v, n) in _at_names(w).items()}
    assert names(wb) == names(wj) and len(names(wb)) > 35      # 名前は、どの言語でも同じ中身のセルを指す


def test_sheet_names_valid():
    for lang in i18n.LANGUAGES:
        names = [xlsx_export.sheet_name(k, lang) for k in ("raw", "dpa", "ref", "pie")]
        assert len(set(names)) == 4 and all(len(n) <= 31 and not re.search(r"[\[\]:*?/\\']", n) for n in names)
    assert [xlsx_export.sheet_name(k, "ja") for k in ("raw", "dpa", "ref", "pie")] == \
        ["1_合算データ", "2_dpa計算", "3_引用文献", "4_範囲とPIE"]
    assert [xlsx_export.sheet_name(k, "en") for k in ("raw", "dpa", "ref", "pie")] == \
        ["1_Merged data", "2_dpa calculation", "3_References", "4_Regions and PIE"]


def test_input_messages_fit_excel_limits():
    for lang in i18n.LANGUAGES:
        assert all(len(i18n.t_in(lang, k)) <= 255 for k in _keys("excel.dpa.prompt."))
        assert all(len(i18n.t_in(lang, k)) <= 225 for k in [*_keys("excel.dpa.error."), "excel.input.pick"])
        assert len(i18n.t_in(lang, "excel.input.title")) <= 32


def test_en_column_notes_fit_beside_the_table():
    """D 列の注記は折り返さず、右の表（F 列）で切れる。英語は 66 字まで。"""
    long = {k: len(s) for k in [*_keys("excel.dpa.note."), *_keys("excel.dpa.mean_at.")]
            if len(s := i18n.t_in("en", k)) > 66}
    assert not long


def test_error_messages_match_the_rules(tmp_path):
    """断る理由の英語が、入力規則の境目（より大きい・以上・0〜1）と合っている。"""
    wb = _book(tmp_path, "en")
    ws = wb[xlsx_export.sheet_name("dpa", "en")]
    want = {"greaterThan": "greater than 0", "greaterThanOrEqual": "or more", "between": "from 0 to 1"}
    seen = set()
    for v in ws.data_validations.dataValidation:
        if v.type != "list":
            assert want[v.operator] in v.error, (v.operator, v.error)
            seen.add(v.operator)
    assert seen == set(want)


def test_split_note_english_breaks_between_words():
    for k in ("excel.dpa.formula_note", "excel.dpa.material_note", "cautions.fc_dpa"):
        text = i18n.t_in("en", k)
        parts = split_note(text)
        assert len(parts) >= 2 and "".join(parts) == text
        assert all(p.endswith(" ") for p in parts[:-1]) and all(len(p) <= xlsx_export.NOTE_WIDTH + 1 for p in parts)


def test_dpa_note_english_keeps_the_numbers():
    s = i18n.t_in("en", "excel.dpa.formula_note")
    assert "10⁸" in s and "c/n" in s and "c/(n+c)" in s and "K-P" in s and "NRT" in s and "VACANCY.txt" in s


def test_lang_defaults_to_current(tmp_path, en):
    d = book_data(tmp_path, "en")
    d.lang = ""
    wb = openpyxl.load_workbook(write_workbook(tmp_path / "x.xlsx", d))
    assert wb.sheetnames[0] == "1_Merged data"


def test_missing_openpyxl_message_english(en, monkeypatch, tmp_path):
    import sys
    d = book_data(tmp_path, "en")
    monkeypatch.setitem(sys.modules, "openpyxl", None)
    with pytest.raises(RuntimeError, match="pipx inject srim-studio openpyxl") as e:
        write_workbook(tmp_path / "a.xlsx", d)
    assert not has_japanese(str(e.value)) and "pip install openpyxl" in str(e.value)


# ---- 分析の画面から書き出す（アプリの _workbook_data）----

def _exported(a, path):
    a.setExportFormat(1)       # Excel
    a.exportTo(str(path))
    return _dump(openpyxl.load_workbook(path))


def test_rules_and_caution_follow_export_language(a, backend_with_result, tmp_path):
    """4 枚目のきまりの出典（どちらの言語で打った既定の文でも）と Full cascade の注意が、書き出した時の画面の言語。"""
    from srim_studio.core.cautions import FC_DPA_KEY
    r = next(iter(backend_with_result._results.values()))
    r.inp.calc = 2
    a.setPhi("1e16")
    key = "indent_plastic_factor"
    src = {lang: i18n.t_in(lang, f"analysis.ruledata.{key}.source") for lang in ("ja", "en")}
    note = {lang: i18n.t_in(lang, FC_DPA_KEY) for lang in ("ja", "en")}
    for typed, book in (("en", "ja"), ("ja", "en")):
        i18n.set_language("ja")
        assert a.setRule(key, "4", src[typed]) == ""
        i18n.set_language(book)
        try:
            d = _exported(a, tmp_path / f"{book}.xlsx")
        finally:
            i18n.set_language("ja")
        pie, dpa = _all_strings(d["cells"]["3"]), "".join(_all_strings(d["cells"]["1"]))
        assert src[book] in pie and src[typed] not in pie
        assert "".join(split_note(note[book])) in dpa and note[typed] not in dpa
        assert d["sheets"] == [xlsx_export.sheet_name(k, book) for k in ("raw", "dpa", "ref", "pie")]
