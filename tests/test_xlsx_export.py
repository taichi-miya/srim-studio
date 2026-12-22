import shutil
import sys
from pathlib import Path

import numpy as np
import openpyxl
import pytest

from srim_studio.core import xlsx_export
from srim_studio.core.rawtables import read_raw_tables
from srim_studio.core.xlsx_export import (LayerRow, PlanInputs, WorkbookData, safe_name, sheet_name, unique_file,
                                          write_workbook)

SHEET_RAW, SHEET_DPA, SHEET_REF, SHEET_PIE = (sheet_name(k, "ja") for k in ("raw", "dpa", "ref", "pie"))
FIX = Path(__file__).parent / "fixtures"
FC_HEAD = (FIX / "vacancy_fc" / "VACANCY_c1.txt").read_text(encoding="latin-1")


def _depths():
    return [40.01 + 40.0 * i for i in range(100)]


def _merged(tmp_path: Path, fc: bool) -> Path:
    """100 ビンの合算データ（深さは VACANCY と RANGE でそろえる）。FC は実出力の見出しのまま。"""
    d = tmp_path / ("fc" if fc else "kp")
    d.mkdir(exist_ok=True)
    if fc:
        shutil.copy(FIX / "vacancy_fc" / "VACANCY_c1.txt", d / "VACANCY.txt")
    else:
        rows = "\n".join(f"{x:.2f}E+00  {0.002 + 0.0001 * i:.4E}  {0.03 + 0.001 * (i % 37):.4E}"
                         for i, x in enumerate(_depths()))
        (d / "VACANCY.txt").write_text("Total Ions calculated =1000.00\n   DEPTH   by IONS  by RECOILS\n"
                                       "-----------  -----------  ------------\n" + rows + "\n", encoding="utf-8")
    rows = "\n".join(f"{x:.2f}E+00  {1e3 * np.exp(-((i - 60) / 12) ** 2):.4E}  0.0E+00  0.0E+00"
                     for i, x in enumerate(_depths()))
    (d / "RANGE.txt").write_text("Total Ions calculated =1000.00\n   DEPTH   IONS  Si  O\n"
                                 "-----------  -----------  ------------  ----\n" + rows + "\n", encoding="utf-8")
    return d


def _data(tmp_path, *, title="SiO2 / Ar 200 keV", layer_name="SiO2", fc=False, mode="Target dpa",
          current_uA=None, charge=None, area_cm2=1.0, time_s=None, phi=None, duty=1.0, range_from_um=0.4,
          range_to_um=2.4, weighting="length", target_dpa=None, refs=None, refs_text=None) -> WorkbookData:
    tables = read_raw_tables(_merged(tmp_path, fc), ["Si", "O"])
    return WorkbookData(
        title=title, meta=[("Ion", "Ar 200 keV"), ("Target", f"{layer_name} 4.0 µm"), ("Ions", "1000")],
        tables=tables,
        layers=[LayerRow(layer_name, 4.0, 2.32, 20.0283, "Si 1 : O 2")],
        bin_layer=[1] * 100,
        inputs=PlanInputs(mode, current_uA, charge, area_cm2, time_s, phi, duty, range_from_um, range_to_um,
                          weighting, target_dpa),
        caution="", methods_en="Damage was calculated with SRIM-2013 [1].", refs=refs, refs_text=refs_text,
        version="0.1.3")


def _find(ws, text):
    for row in ws.iter_rows():
        for c in row:
            if c.value == text:
                return c
    raise AssertionError(f"{text} が見つかりません")


def test_three_sheets_open_on_dpa(tmp_path):
    wb = openpyxl.load_workbook(write_workbook(tmp_path / "a.xlsx", _data(tmp_path)))
    assert wb.sheetnames == [SHEET_RAW, SHEET_DPA, SHEET_REF]
    assert wb.active.title == SHEET_DPA
    assert wb.properties.creator == "SRIM Studio 0.1.3"
    assert wb.calculation.fullCalcOnLoad is True


def test_raw_sheet_keeps_values(tmp_path):
    d = _data(tmp_path)
    ws = openpyxl.load_workbook(write_workbook(tmp_path / "a.xlsx", d))[SHEET_RAW]
    assert ws.sheet_view.showGridLines is False and ws.freeze_panes is not None
    for t in d.tables:
        top = _find(ws, t.name)
        names = [ws.cell(top.row + 1, top.column + j).value for j in range(len(t.columns))]
        units = [ws.cell(top.row + 2, top.column + j).value or "" for j in range(len(t.columns))]
        assert names == t.columns and units == t.units
        vals = [[ws.cell(top.row + 3 + i, top.column + j).value for j in range(t.data.shape[1])]
                for i in range(t.data.shape[0])]
        assert vals == t.data.tolist()                       # 丸めずに一致
        assert ws.cell(top.row + 3 + t.data.shape[0], top.column).value is None


def test_text_never_becomes_formula(tmp_path):
    d = _data(tmp_path, title='=HYPERLINK("x")', layer_name="+SiO2")
    wb = openpyxl.load_workbook(write_workbook(tmp_path / "a.xlsx", d))
    texts = [c for ws in wb for row in ws.iter_rows() for c in row
             if isinstance(c.value, str) and c.value[:1] in "=+" and ("HYPERLINK" in c.value or "+SiO2" in c.value)]
    assert texts and all(c.data_type == "s" for c in texts)


def test_safe_name():
    assert safe_name('a/b:c*?"<>|d') == "a_b_c______d"
    assert safe_name("  . ") == "result" and safe_name("") == "result"
    assert len(safe_name("x" * 300)) == 100
    assert safe_name("SiO2 / Ar") == "SiO2 _ Ar"


def test_unique_file_never_overwrites(tmp_path):
    a = unique_file(tmp_path, "r", ".xlsx")
    a.write_bytes(b"x")
    b = unique_file(tmp_path, "r", ".xlsx")
    b.write_bytes(b"x")
    c = unique_file(tmp_path, "r", ".xlsx")
    assert len({a, b, c}) == 3 and a.name == "r.xlsx" and not c.exists()


def test_missing_openpyxl_message(monkeypatch, tmp_path):
    d = _data(tmp_path)
    monkeypatch.setitem(sys.modules, "openpyxl", None)
    with pytest.raises(RuntimeError, match="openpyxl が入っていません"):
        write_workbook(tmp_path / "a.xlsx", d)


# ---- ② dpa 計算 -----------------------------------------------------------
def _ref(wb, name):
    """名前付きセル・範囲 → セルのリスト。"""
    dn = wb.defined_names[name]
    out = []
    for title, coord in dn.destinations:
        rng = wb[title][coord]
        out += [c for row in rng for c in row] if isinstance(rng, tuple) else [rng]
    return out


def _named(wb, name):
    return _ref(wb, name)[0]


def _wb(tmp_path, **kw):
    return openpyxl.load_workbook(write_workbook(tmp_path / "a.xlsx", _data(tmp_path, **kw)))


def test_named_inputs_carry_initial_values(tmp_path):
    wb = _wb(tmp_path, mode="Target dpa", current_uA=0.5, charge=2, target_dpa=1.0)
    assert _named(wb, "in_mode").value == "Target dpa"
    assert (_named(wb, "in_current").value, _named(wb, "in_charge").value) == (0.5, 2)
    assert _named(wb, "in_target").value == 1.0 and _named(wb, "in_area").value == 1.0
    assert _named(wb, "in_phi").value is None and _named(wb, "in_time").value is None
    assert (_named(wb, "in_from").value, _named(wb, "in_to").value) == (0.4, 2.4)
    assert _named(wb, "in_weight").value == "length" and _named(wb, "in_duty").value == 1.0
    assert _named(wb, "c_NA").value == 6.02214076e23 and _named(wb, "c_e").value == 1.602176634e-19


def test_every_name_defined(tmp_path):
    wb = _wb(tmp_path)
    names = ["in_mode", "in_current", "in_charge", "in_area", "in_time", "in_phi", "in_duty", "in_from", "in_to",
             "in_weight", "in_target", "c_NA", "c_e", "r_flux", "r_flux_mean", "r_per_phi", "r_phi", "r_time_s",
             "r_peak_dpa", "r_peak_depth", "r_mean_dpa", "r_mean_at", "r_dpa_rate", "t_from", "t_to", "t_mid",
             "t_layer", "t_vac", "t_n", "t_dpp", "t_dpa", "t_ion", "t_impl", "t_at", "t_wlen", "t_whemi"]
    for n in names:
        assert n in wb.defined_names, n
    for n in names:
        if n.startswith("t_"):
            assert len(_ref(wb, n)) == 100, n


def test_vacancy_formula_columns(tmp_path):
    kp = _wb(tmp_path)
    fc = openpyxl.load_workbook(write_workbook(tmp_path / "f.xlsx", _data(tmp_path, fc=True)))
    f_kp, f_fc = _ref(kp, "t_vac")[0].value, _ref(fc, "t_vac")[0].value
    assert f_kp.count(SHEET_RAW) == 2                      # ions＋recoils
    assert "SUM(" in f_fc and "B8" not in f_fc             # 2 列目以降の和（B 列の Knock-Ons を足さない）
    assert "C8" in f_fc and "D8" in f_fc


def test_two_column_vacancy_uses_one_column(tmp_path):
    d = _data(tmp_path)
    d.tables[0].data = d.tables[0].data[:, :2]
    d.tables[0].columns, d.tables[0].units = d.tables[0].columns[:2], d.tables[0].units[:2]
    wb = openpyxl.load_workbook(write_workbook(tmp_path / "b.xlsx", d))
    assert _ref(wb, "t_vac")[0].value.count(SHEET_RAW) == 1


def test_results_wrapped_in_iferror(tmp_path):
    wb = _wb(tmp_path, phi=None, current_uA=None)
    for n in ("r_flux", "r_flux_mean", "r_per_phi", "r_phi", "r_time_s", "r_mean_dpa", "r_mean_at", "r_dpa_rate",
              "r_peak_dpa", "r_peak_depth"):
        assert _named(wb, n).value.startswith("=IFERROR("), n


def test_weight_formulas_swap_and_clip(tmp_path):
    wb = _wb(tmp_path, range_from_um=2.0, range_to_um=0.5)
    w = _ref(wb, "t_wlen")[0].value
    assert "MIN(in_from,in_to)" in w and "MAX(in_from,in_to)" in w
    assert "MEDIAN(0," in _ref(wb, "t_whemi")[0].value


def test_depth_columns_reference_raw_sheet(tmp_path):
    wb = _wb(tmp_path)
    assert _ref(wb, "t_from")[0].value == 0
    assert SHEET_RAW in _ref(wb, "t_to")[0].value and "/1E4" in _ref(wb, "t_to")[0].value
    assert SHEET_RAW in _ref(wb, "t_ion")[0].value


def test_layer_column_is_values(tmp_path):
    d = _data(tmp_path)
    d.bin_layer = [1] * 50 + [2] * 50
    d.layers.append(LayerRow("Si", 10.0, 2.33, 28.0855, "Si 1"))
    wb = openpyxl.load_workbook(write_workbook(tmp_path / "c.xlsx", d))
    assert [c.value for c in _ref(wb, "t_layer")] == d.bin_layer
    assert "INDEX(" in _ref(wb, "t_n")[0].value


def test_dropdowns_tab_colour_and_freeze(tmp_path):
    ws = _wb(tmp_path)[SHEET_DPA]
    lists = [v.formula1 for v in ws.data_validations.dataValidation]
    assert '"Fluence,Time,Target dpa"' in lists and '"length,hemisphere"' in lists
    assert ws.sheet_properties.tabColor.rgb.endswith("2860EA")
    assert ws.freeze_panes is not None and ws.conditional_formatting
    assert ws._charts


def test_input_cells_are_blue_and_others_are_not(tmp_path):
    wb = _wb(tmp_path, current_uA=0.5)
    assert _named(wb, "in_current").font.color.rgb.endswith("2860EA")
    assert not _named(wb, "r_flux").font.color.rgb.endswith("2860EA")


def test_caution_written_in_danger_colour(tmp_path):
    d = _data(tmp_path, fc=True)
    d.caution = "Full cascade の空孔数は K-P より多く出ます"
    ws = openpyxl.load_workbook(write_workbook(tmp_path / "d.xlsx", d))[SHEET_DPA]
    c = _find(ws, d.caution)
    assert c.font.color.rgb.endswith("B3361F")


def test_long_notes_split_into_rows_without_changing_heights(tmp_path):
    d = _data(tmp_path, fc=True)
    d.caution = "この dpa は Full cascade の VACANCY.txt の空孔数から出しています。" * 3
    ws = openpyxl.load_workbook(write_workbook(tmp_path / "e.xlsx", d))[SHEET_DPA]
    a = [ws.cell(r, 1) for r in range(1, ws.max_row + 1)]
    parts = [c for c in a if isinstance(c.value, str) and c.font.color is not None
             and str(c.font.color.rgb).endswith("B3361F")]
    assert len(parts) >= 2 and "".join(c.value for c in parts) == d.caution
    custom = {r for r, dim in ws.row_dimensions.items() if dim.height and r > 9}
    assert not custom                                   # 表と同じ行の高さを変えない
    assert not ws.merged_cells.ranges
    assert all(not (ws.cell(r, 4).alignment.wrap_text) for r in range(10, ws.max_row + 1))


# ---- ③ 引用文献 -----------------------------------------------------------
from srim_studio.core.citeformat import doi_url, format_citation  # noqa: E402
from srim_studio.core.ed.model import Source  # noqa: E402
from srim_studio.core.references import References, RefEntry  # noqa: E402

SRC1 = Source("ziegler2010", "Ziegler, J. F.; Ziegler, M. D.; Biersack, J. P.", 2010, "SRIM", "NIMB 268 (2010) 1818",
              "10.1016/j.nimb.2010.02.091")
SRC2 = Source("book1", "Someone, A.", 1999, "A book", "Publisher", "", url="https://example.org/book")


def _refs(unresolved=()):
    return References([RefEntry(SRC1, ["SRIM-2013 による計算"]), RefEntry(SRC2, ["E_d: Si", "E_d: O"])],
                      list(unresolved), ["損傷層の端: Someone 2020"], "SRIM Studio, https://github.com/x/y")


def _ref_rows(ws):
    head = _find(ws, "No")
    rows, r = [], head.row + 1
    while isinstance(ws.cell(r, head.column).value, int):
        rows.append([ws.cell(r, head.column + j).value for j in range(4)])
        r += 1
    return rows, head


def test_reference_rows_match_entries(tmp_path):
    d = _data(tmp_path, refs=_refs())
    ws = openpyxl.load_workbook(write_workbook(tmp_path / "a.xlsx", d))[SHEET_REF]
    rows, head = _ref_rows(ws)
    assert [x[0] for x in rows] == [1, 2]
    assert rows[0][1] == format_citation(SRC1) and rows[1][3] == "E_d: Si、E_d: O"
    link = ws.cell(head.row + 1, head.column + 2)
    assert link.value == doi_url(SRC1.doi) and link.hyperlink.target == doi_url(SRC1.doi)
    assert ws.cell(head.row + 2, head.column + 2).hyperlink.target == "https://example.org/book"


def test_methods_box_and_sections(tmp_path):
    d = _data(tmp_path, refs=_refs([("E_d: Si", "謎の出典")]))
    ws = openpyxl.load_workbook(write_workbook(tmp_path / "a.xlsx", d))[SHEET_REF]
    texts = " | ".join(c.value for row in ws.iter_rows() for c in row if isinstance(c.value, str))
    for s in (d.methods_en, "謎の出典", "損傷層の端: Someone 2020", "SRIM Studio, https://github.com/x/y"):
        assert s in texts
    assert _find(ws, d.methods_en).fill.start_color.rgb.endswith("F1F3F5")


def test_unresolved_trace_source_shown_in_japanese(tmp_path):   # 保存の形（新旧）に依らず、前と同じ日本語で書く
    for label in ("X 2000 Table 1 (host Fe value)", "X 2000 Table 1（母相 Fe の値を流用）"):
        d = _data(tmp_path, refs=_refs([("E_d: N", label)]))
        ws = openpyxl.load_workbook(write_workbook(tmp_path / "a.xlsx", d))[SHEET_REF]
        texts = " | ".join(c.value for row in ws.iter_rows() for c in row if isinstance(c.value, str))
        assert "E_d: N: X 2000 Table 1（母相 Fe の値を流用）" in texts and "host Fe" not in texts


def test_text_only_references(tmp_path):      # ディグレーダーの結果：references.txt の本文を行ごとに
    d = _data(tmp_path, refs=None, refs_text="[1] A\n    使った値: x\n")
    ws = openpyxl.load_workbook(write_workbook(tmp_path / "a.xlsx", d))[SHEET_REF]
    texts = [c.value for row in ws.iter_rows() for c in row if isinstance(c.value, str)]
    assert "[1] A" in texts and "    使った値: x" in texts


# ---- 見本を見たあとの直し ------------------------------------------------------
def test_table_has_no_green_triangles(tmp_path):
    import zipfile
    p = write_workbook(tmp_path / "a.xlsx", _data(tmp_path))
    with zipfile.ZipFile(p) as z:
        xml = z.read("xl/worksheets/sheet2.xml").decode("utf-8")
    assert '<ignoredErrors><ignoredError sqref="F10:R109" formula="1"' in xml
    assert xml.index("<ignoredErrors>") < xml.index("<drawing")      # 決まった順番（drawing より前）
    assert openpyxl.load_workbook(p)[SHEET_DPA]["F10"].value == 0      # 壊れていない


def test_layer_detail_on_its_own_row(tmp_path):
    ws = _wb(tmp_path)[SHEET_DPA]
    name = _find(ws, "1  SiO2")
    assert ws.cell(name.row + 1, 1).value == "4.000 µm  ·  Si 1 : O 2"


def test_input_number_format_is_short(tmp_path):
    wb = _wb(tmp_path, current_uA=0.05)
    assert _named(wb, "in_area").number_format == "0.0###"
    assert _named(wb, "in_current").number_format == "0.0###"


# ---- 最後の点検の直し ------------------------------------------------------------
def test_input_cells_reject_bad_values(tmp_path):
    ws = _wb(tmp_path)[SHEET_DPA]
    dv = {str(c): v for v in ws.data_validations.dataValidation for c in v.sqref.ranges}
    wb = _wb(tmp_path)
    def rule(name):
        coord = _named(wb, name).coordinate
        return next(v for k, v in dv.items() if coord in k or k == coord)
    for n in ("in_current", "in_area", "in_time", "in_phi", "in_target"):
        r = rule(n)
        assert (r.type, r.operator, r.formula1) == ("decimal", "greaterThan", "0") and r.showErrorMessage, n
    assert (rule("in_charge").type, rule("in_charge").operator) == ("whole", "greaterThanOrEqual")
    d = rule("in_duty")
    assert (d.type, d.operator, d.formula1, d.formula2) == ("decimal", "between", "0", "1")
    for n in ("in_from", "in_to"):
        assert rule(n).type == "decimal", n
    assert rule("in_mode").allow_blank is False and rule("in_weight").allow_blank is False


def test_formulas_guard_non_numbers_and_non_positive(tmp_path):
    wb = _wb(tmp_path)
    f = {n: _named(wb, n).value for n in ("r_flux", "r_flux_mean", "r_phi", "r_time_s", "r_per_phi", "r_R",
                                          "r_peak_depth", "r_mean_at")}
    assert "ISNUMBER(in_current)" in f["r_flux"]
    assert "in_duty<=1" in f["r_flux_mean"] and 'IF(in_duty="",1' not in f["r_flux_mean"]
    for n in ("in_phi", "in_time", "in_target"):
        assert f"ISNUMBER({n})" in f["r_phi"] and f"{n}>0" in f["r_phi"]
    assert 'in_mode="Target dpa"' in f["r_phi"]                    # リストの外の文字は空（黙って別のモードにしない）
    assert 'in_weight="length"' in f["r_per_phi"] and "ISNUMBER(in_from)" in f["r_per_phi"]
    assert f["r_R"].startswith("=IFERROR(MAX(0,")
    assert "MAX(t_dpp)>0" in f["r_peak_depth"]
    assert "ISNUMBER(in_from)" in f["r_mean_at"]


def test_mean_at_blank_without_range_table(tmp_path):
    d = _data(tmp_path)
    d.tables = [t for t in d.tables if t.name != "RANGE.txt"]
    wb = openpyxl.load_workbook(write_workbook(tmp_path / "n.xlsx", d))
    assert _named(wb, "r_mean_at").value in (None, "")


def test_control_characters_do_not_break_the_file(tmp_path):
    d = _data(tmp_path, title="SiO2\x0b test\x01", layer_name="Si\x02O2")
    p = write_workbook(tmp_path / "c.xlsx", d)
    wb = openpyxl.load_workbook(p)                                   # 開ける
    assert wb[SHEET_RAW]["A1"].value == "SiO2 test" and wb.properties.title == "SiO2 test"


def test_safe_name_windows_reserved_and_trailing():
    assert safe_name("CON") == "CON_" and safe_name("nul") == "nul_" and safe_name("COM1.backup") == "COM1_.backup"
    assert safe_name("x" * 99 + " .y") == "x" * 99


def test_save_unique_concurrent_saves_get_distinct_files(tmp_path):
    import threading
    from srim_studio.core.xlsx_export import save_unique
    d = _data(tmp_path)
    out = []
    ts = [threading.Thread(target=lambda: out.append(save_unique(tmp_path / "o", "same", d))) for _ in range(3)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(set(out)) == 3 and all(openpyxl.load_workbook(p) for p in out)
    assert not list((tmp_path / "o").glob("*.part*"))


def test_missing_openpyxl_message_follows_spec(monkeypatch, tmp_path):
    d = _data(tmp_path)
    monkeypatch.setitem(sys.modules, "openpyxl", None)
    with pytest.raises(RuntimeError, match="pipx inject srim-studio openpyxl"):
        write_workbook(tmp_path / "a.xlsx", d)


def test_degrader_wording_and_dpa_note(tmp_path):
    ws = _wb(tmp_path)[SHEET_DPA]
    texts = " ".join(str(c.value) for row in ws.iter_rows() for c in row if isinstance(c.value, str))
    assert "ホイールに入る前" in texts                      # ディグレーダーの電流の基準
    assert "×10⁸" in texts or "× 10⁸" in texts               # dpa の換算を省かない


def test_meta_has_export_date_and_srim(tmp_path):
    ws = _wb(tmp_path)[SHEET_RAW]
    assert "Exported" in ws["A2"].value


# ---- 4 枚目（範囲と PIE）と論文用の文の足し（書き出しボタンの作り直し）--------------------
REGIONS = {"regions": [{"name": "損傷層の全体", "kind": "damage_layer", "from_um": 0.0, "to_um": 1.8, "mean_dpa": 0.9,
                        "mean_at_pct": 0.01, "representative": False},
                       {"name": "プラトー", "kind": "plateau", "from_um": 0.0, "to_um": 1.0, "mean_dpa": None,
                        "mean_at_pct": None, "representative": True}],
           "pie": [("Damage layer thickness t", 1.8, "µm"), ("Indentation limit t/5", 0.36, "µm")],
           "plan": [("Flux φ", 5.3e11, "ions/(cm²·s)")],
           "rules": [("損傷層の端", 0.1, "", "Someone 2020", False)]}


def test_fourth_sheet_regions_and_pie(tmp_path):
    d = _data(tmp_path)
    d.regions_sheet = REGIONS
    wb = openpyxl.load_workbook(write_workbook(tmp_path / "p.xlsx", d))
    assert wb.sheetnames == [SHEET_RAW, SHEET_DPA, SHEET_REF, SHEET_PIE] and SHEET_PIE == "4_範囲とPIE"
    ws = wb[SHEET_PIE]
    head = _find(ws, "Region")
    names = [ws.cell(head.row + 2 + i, head.column).value for i in range(2)]
    assert names == ["損傷層の全体", "プラトー"]
    texts = [c.value for row in ws.iter_rows() for c in row if c.value is not None]
    assert "Indentation limit t/5" in texts and 0.36 in texts and "Someone 2020" in texts
    assert ws.sheet_view.showGridLines is False
    assert openpyxl.load_workbook(write_workbook(tmp_path / "q.xlsx", _data(tmp_path))).sheetnames[-1] == SHEET_REF


def test_methods_extra_in_reference_box(tmp_path):
    d = _data(tmp_path)
    d.methods_extra = "Indentation depth was limited to h <= t/5."
    ws = openpyxl.load_workbook(write_workbook(tmp_path / "m.xlsx", d))[SHEET_REF]
    box = _find(ws, d.methods_en + "\n\n" + d.methods_extra)
    assert box.alignment.wrap_text
