"""結果 1 件を .xlsx に書き出す：①合算データ ②dpa 計算（式が生きている）③引用文献。

Qt を触らない（別スレッドで動く）。openpyxl は write_workbook の中で読み込む（無ければ日本語で知らせる）。
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .rawtables import RawTable
from .sources import display_ja

SHEET_RAW = "1_合算データ"
SHEET_DPA = "2_dpa計算"
SHEET_REF = "3_引用文献"
SHEET_PIE = "4_範囲とPIE"
OPENPYXL_MISSING_JA = ("Excel の書き出しに使う openpyxl が入っていません。pipx なら「pipx inject srim-studio openpyxl」、"
                       "pip なら「pip install openpyxl」で入れてください")
MODES = ("Fluence", "Time", "Target dpa")
WEIGHTINGS = ("length", "hemisphere")
_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


@dataclass
class LayerRow:
    name: str
    width_um: float
    density: float        # [g/cm³]（SRIM の計算に使った値）
    mean_mass: float      # [amu]（組成で重み付けした平均）
    composition: str      # 例「Si 1 : O 2」


@dataclass
class PlanInputs:
    mode: str                     # "Fluence" | "Time" | "Target dpa"
    current_uA: float | None
    charge: float | None
    area_cm2: float | None
    time_s: float | None
    phi: float | None
    duty: float
    range_from_um: float
    range_to_um: float
    weighting: str                # "length" | "hemisphere"
    target_dpa: float | None


@dataclass
class WorkbookData:
    title: str
    meta: list[tuple[str, str]]   # 題の下の 1 行（イオン・標的・イオン数・版…）
    tables: list[RawTable]        # read_raw_tables の結果（VACANCY が先頭）
    layers: list[LayerRow]
    bin_layer: list[int]          # VACANCY の行ごとの層の番号（1 始まり）
    inputs: PlanInputs
    caution_ja: str
    methods_en: str
    refs: object | None           # references.References
    refs_text: str | None         # refs が無いとき（ディグレーダーの結果）：references.txt の本文
    version: str
    regions_sheet: dict | None = None   # 4 枚目「範囲と PIE」（アプリが計算した値。無ければ 3 枚のまま）
    methods_extra: str = ""             # 3 枚目の英文の箱に足す段落（押し込み深さの上限など）


_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def safe_name(title: str) -> str:
    """Windows で使えるファイル名（使えない文字は「_」、末尾の点と空白は削る、予約名には「_」を足す）。"""
    s = _BAD.sub("_", title or "").strip().strip(".").strip()
    s = s[:100].rstrip(" .")
    if not s:
        return "result"
    head, dot, rest = s.partition(".")
    return f"{head}_{dot}{rest}" if head.upper() in _RESERVED else s


def unique_file(parent: Path, stem: str, ext: str) -> Path:
    """<stem><ext> → あれば <stem>_<日時><ext> → あれば _2, _3…。作らずに名前だけ返す。"""
    parent = Path(parent)
    p = parent / f"{stem}{ext}"
    if not p.exists():
        return p
    base = f"{stem}_{datetime.now().strftime('%Y%m%d_%H%M')}"
    p = parent / f"{base}{ext}"
    n = 2
    while p.exists():
        p = parent / f"{base}_{n}{ext}"
        n += 1
    return p


_SAVE_LOCK = threading.Lock()


def save_unique(parent: Path, stem: str, data: WorkbookData) -> Path:
    """<stem>.xlsx（あれば日時つき）に書く。名前を決めてから書き終えるまで鍵をかける（2 回続けて押しても、
    同じ名前を選んで同じ一時ファイルに書かない）。"""
    parent = Path(parent)
    parent.mkdir(parents=True, exist_ok=True)
    with _SAVE_LOCK:
        return write_workbook(unique_file(parent, stem, ".xlsx"), data)


def write_workbook(path: Path, data: WorkbookData) -> Path:
    try:
        import openpyxl
    except ImportError:
        raise RuntimeError(OPENPYXL_MISSING_JA) from None
    if openpyxl is None:   # sys.modules に None が入っている（テスト・壊れた環境）
        raise RuntimeError(OPENPYXL_MISSING_JA)
    from . import xlsx_style as st
    wb = openpyxl.Workbook()
    raw = wb.active
    raw.title = SHEET_RAW
    dpa = wb.create_sheet(SHEET_DPA)
    ref = wb.create_sheet(SHEET_REF)
    blocks = _raw_sheet(raw, data, st)
    table_area = _dpa_sheet(wb, dpa, data, blocks, st)
    _ref_sheet(ref, data, st)
    sheets = [(raw, st.MUTED), (dpa, st.BLUE), (ref, st.MUTED)]
    if data.regions_sheet:
        pie = wb.create_sheet(SHEET_PIE)
        _pie_sheet(pie, data, st)
        sheets.append((pie, st.MUTED))
    for ws, color in sheets:
        ws.sheet_properties.tabColor = color
        ws.sheet_view.showGridLines = False
    wb.active = wb.index(dpa)
    for ws in wb:
        ws.sheet_view.tabSelected = ws is dpa
    wb.properties.title = st.clean(data.title)
    wb.properties.creator = f"SRIM Studio {data.version}"
    wb.calculation.fullCalcOnLoad = True
    path = Path(path)
    tmp = path.with_name(path.name + ".part")
    try:
        wb.save(tmp)
        _ignore_errors(tmp, f"xl/worksheets/sheet{wb.index(dpa) + 1}.xml", table_area)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return path


_DRAWING_OR_LATER = ("<drawing", "<legacyDrawing", "<picture", "<oleObjects", "<controls", "<webPublishItems",
                     "<tableParts", "<extLst", "</worksheet>")


def _ignore_errors(xlsx: Path, member: str, sqref: str) -> None:
    """表の式の「隣と違う式」の緑の三角を出さない（openpyxl は ignoredErrors を書けないので、保存後に差し込む）。
    決まった順番で drawing より前に入れる。"""
    import zipfile
    with zipfile.ZipFile(xlsx) as z:
        items = [(i, z.read(i.filename)) for i in z.infolist()]
    tag = (f'<ignoredErrors><ignoredError sqref="{sqref}" formula="1" formulaRange="1" unlockedFormula="1"/>'
           '</ignoredErrors>')
    with zipfile.ZipFile(xlsx, "w", zipfile.ZIP_DEFLATED) as z:
        for info, raw in items:
            if info.filename == member:
                xml = raw.decode("utf-8")
                at = min(i for i in (xml.find(t) for t in _DRAWING_OR_LATER) if i >= 0)
                raw = (xml[:at] + tag + xml[at:]).encode("utf-8")
            z.writestr(info, raw)


# ---- ① 合算データ ---------------------------------------------------------
RAW_TOP = 5   # ブロックのファイル名の行


def _raw_sheet(ws, data: WorkbookData, st) -> dict[str, tuple[int, int]]:
    """SRIM の表を横に並べる。返り値：ファイル名 → (最初の列, 最初のデータ行)。"""
    meta = [*data.meta, ("Exported", datetime.now().strftime("%Y-%m-%d %H:%M"))]
    st.title(ws, 1, 1, data.title, "  ·  ".join(f"{k} {v}" for k, v in meta))
    st.put(ws.cell(3, 1), "分けて計算した結果を、イオン数の重みで足し合わせた値（merged/）。単位は SRIM の出力と同じ。",
           size=9, color=st.MUTED)
    blocks: dict[str, tuple[int, int]] = {}
    col = 1
    for t in data.tables:
        ncol = t.data.shape[1]
        st.put(ws.cell(RAW_TOP, col), t.name, size=10, bold=True)
        ws.merge_cells(start_row=RAW_TOP, start_column=col, end_row=RAW_TOP, end_column=col + ncol - 1)
        st.bottom(ws, RAW_TOP, col, col + ncol - 1)
        st.header(ws, RAW_TOP + 1, col, t.columns, t.units)
        first = RAW_TOP + 3
        for i, row in enumerate(t.data.tolist()):
            for j, v in enumerate(row):
                st.put(ws.cell(first + i, col + j), v, st.SCI, num=True)
        blocks[t.name] = (col, first)
        col += ncol + 1
    ws.freeze_panes = ws.cell(RAW_TOP + 3, 1)
    st.fit_columns(ws, min_w=9, skip_rows={1, 2, 3})
    st.page_setup(ws, repeat_rows=f"{RAW_TOP}:{RAW_TOP + 2}", landscape=True)
    return blocks


# ---- ② dpa 計算 -----------------------------------------------------------
N_A = 6.02214076e23
E_CHARGE = 1.602176634e-19
DPA_FMT = "[<0.001]0.000E+00;0.000"
NUM_IN = "0.0###"
T_HEAD = 8          # 深さごとの表の見出しの行（名前・単位の 2 行）。データは T_HEAD + 2 から
T_COL = 6           # 表の最初の列（F）
# 表の列：名前（定義名）, 見出し, 単位, 書式, 幅
T_COLS = [
    ("t_from", "Depth from", "µm", "0.000", 11), ("t_to", "Depth to", "µm", "0.000", 10),
    ("t_mid", "Depth", "µm", "0.000", 9), ("t_layer", "Layer", "", "0", 6),
    ("t_vac", "Vacancies", "1/(Å·ion)", "0.000E+00", 12), ("t_n", "n", "atoms/cm³", "0.000E+00", 12),
    ("t_dpp", "dpa/Φ", "dpa/(ions/cm²)", "0.000E+00", 12), ("t_dpa", "dpa", "", DPA_FMT, 10),
    ("t_ion", "Ion distribution", "(atoms/cm³)/(atoms/cm²)", "0.000E+00", 13),
    ("t_impl", "Implanted", "atoms/cm³", "0.000E+00", 12), ("t_at", "Implanted", "at.%", DPA_FMT, 10),
    ("t_wlen", "Weight (length)", "µm", "0.000", 11), ("t_whemi", "Weight (hemisphere)", "µm³", "0.000E+00", 12),
]


def _define(wb, name: str, ws, ref: str) -> None:
    from openpyxl.utils.cell import absolute_coordinate, quote_sheetname
    from openpyxl.workbook.defined_name import DefinedName
    dn = DefinedName(name, attr_text=f"{quote_sheetname(ws.title)}!{absolute_coordinate(ref)}")
    wb.defined_names[name] = dn


def _raw_ref(col: int, row: int) -> str:
    from openpyxl.utils import get_column_letter
    return f"'{SHEET_RAW}'!{get_column_letter(col)}{row}"


def _vac_formula(vac: RawTable, col: int, row: int, full_cascade: bool) -> str:
    """outputs._vac_column と同じ列を足す。FC：2 列目以降（列 1 の Knock-Ons は足さない）。K-P：列 1＋2。"""
    from openpyxl.utils import get_column_letter
    n = vac.data.shape[1]
    if full_cascade:
        a, b = get_column_letter(col + 2), get_column_letter(col + n - 1)
        return f"=SUM('{SHEET_RAW}'!{a}{row}:{b}{row})"
    if n >= 3:
        return f"={_raw_ref(col + 1, row)}+{_raw_ref(col + 2, row)}"
    return f"={_raw_ref(col + 1, row)}"


NOTE_WIDTH = 140   # A〜D の幅に収まる文字幅（全角は 2）


def split_note(text: str, width: int = NOTE_WIDTH) -> list[str]:
    """注記を幅で区切る（句読点・空白の後ろで切れるならそこで）。"""
    import unicodedata
    out = []
    for para in text.split("\n"):
        line, w, cut = "", 0, -1
        for ch in para:
            line += ch
            w += 2 if unicodedata.east_asian_width(ch) in "WF" else 1
            if ch in "。、）) ":
                cut = len(line)
            if w > width:
                k = cut if cut > len(line) * 0.7 else len(line) - 1
                out.append(line[:k])
                line = line[k:]
                w = sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in line)
                cut = -1
        out.append(line)
    return out


def _merged_note(ws, row: int, text: str, st, color: str) -> int:
    """長い注記は、折り返さずに幅で区切って行を分ける（右の表と行を共有するので、行の高さを変えない）。"""
    for part in split_note(text):
        st.put(ws.cell(row, 1), part, size=9, color=color)
        row += 1
    return row


def _dpa_sheet(wb, ws, data: WorkbookData, blocks: dict[str, tuple[int, int]], st) -> str:
    from openpyxl.formatting.rule import DataBarRule, FormulaRule
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter as L
    F = st.F
    inp = data.inputs
    vac = data.tables[0]
    rng = next((t for t in data.tables if t.name == "RANGE.txt"), None)
    nrow = vac.data.shape[0]
    fc = "Knock-Ons" in vac.columns
    vcol, vfirst = blocks[vac.name]
    t0, t1 = T_HEAD + 2, T_HEAD + 1 + nrow
    col = {name: T_COL + j for j, (name, *_rest) in enumerate(T_COLS)}
    cl = {name: L(c) for name, c in col.items()}

    st.title(ws, 1, 1, "dpa calculator", data.title)
    for c, w in zip("ABCDE", (34, 16, 18, 54, 3)):
        ws.column_dimensions[c].width = w

    # 答えの帯（入力を変えると、まずここが変わる）
    answers = [("Irradiation time", F('=IF(r_time_s="","—",r_time_s/86400)'), st.HMS,
                F('=IF(r_time_s="","",TEXT(r_time_s,"0")&" s")')),
               ("Fluence Φ", F('=IF(r_phi="","—",r_phi)'), st.SCI, "ions/cm²"),
               ("Mean dpa in range", F('=IF(r_mean_dpa="","—",r_mean_dpa)'), DPA_FMT,
                F('=IF(in_weight="hemisphere","hemisphere, R = "&TEXT(r_R,"0.000")&" µm",'
                  'TEXT(MIN(in_from,in_to),"0.000")&"–"&TEXT(MAX(in_from,in_to),"0.000")&" µm")')),
               ("Peak dpa", F('=IF(r_peak_dpa="","—",r_peak_dpa)'), DPA_FMT,
                F('=IF(r_peak_depth="","","at "&TEXT(r_peak_depth,"0.000")&" µm")'))]
    for j, (label, f, fmt, sub) in enumerate(answers):
        st.put(ws.cell(4, 1 + j), label, size=9, color=st.MUTED)
        st.put(ws.cell(5, 1 + j), f, fmt, size=16, bold=True, num=True, align="left")
        st.put(ws.cell(6, 1 + j), sub, size=9, color=st.MUTED, num=False, align="left")
    ws.row_dimensions[5].height = 24
    st.bottom(ws, 6, 1, 4)

    r = T_HEAD

    def row(label, unit, note, name=None, *, value=None, fmt=None, kind="calc", prompt=None, choices=None,
            rule=None):
        nonlocal r
        st.put(ws.cell(r, 1), label)
        ref = f"B{r}"
        if kind == "input":
            st.input_cell(ws, ref, value, fmt, prompt, choices, rule)
        else:
            st.put(ws[ref], value, fmt, color=st.MUTED if kind == "fixed" else st.INK, num=True, align="right")
        st.put(ws.cell(r, 3), unit, size=9, color=st.MUTED)
        if note:
            st.put(ws.cell(r, 4), note, size=9, color=st.MUTED)
        st.bottom(ws, r, 1, 4)
        if name:
            _define(wb, name, ws, ref)
        r += 1

    def sec(num, name):
        nonlocal r
        if r > T_HEAD:
            r += 1
        st.section(ws, r, num, name, 1, 4)
        r += 1

    mode = inp.mode if inp.mode in MODES else "Target dpa"
    weight = inp.weighting if inp.weighting in WEIGHTINGS else "length"
    sec("01", "Beam")
    row("Fluence from", "", "Φ の決め方（下の Φ／照射時間から／目標 dpa から）", "in_mode",
        value=mode, kind="input", choices=list(MODES), prompt="Φ をどう決めるか選びます")
    pos = ("decimal", "greaterThan", "0", None, "0 より大きい数を入れてください")
    depth = ("decimal", "greaterThanOrEqual", "0", None, "0 以上の深さ [µm] を入れてください")
    row("Beam current", "µA", "ディグレーダーではホイールに入る前に測った電流", "in_current", value=inp.current_uA,
        kind="input", fmt=NUM_IN, rule=pos,
        prompt="ビームの電流 [µA]（ディグレーダーではホイールに入る前の電流。duty は下の欄で掛ける）")
    row("Charge state q", "", "", "in_charge", value=inp.charge, kind="input", fmt="0",
        rule=("whole", "greaterThanOrEqual", "1", None, "1 以上の整数（価数）を入れてください"),
        prompt="イオンの価数（例 2 なら 2+）")
    row("Irradiated area", "cm²", "直径 d mm の円なら =PI()*(d/20)^2", "in_area", value=inp.area_cm2, kind="input",
        fmt=NUM_IN, rule=pos, prompt="ビームが当たる面積 [cm²]")
    row("Irradiation time", "s", "Fluence from が Time のときに使う", "in_time", value=inp.time_s, kind="input",
        fmt=NUM_IN, rule=pos, prompt="照射時間 [s]（Time のとき）")
    row("Fluence Φ", "ions/cm²", "Fluence from が Fluence のときに使う", "in_phi", value=inp.phi, kind="input",
        fmt=st.SCI, rule=pos, prompt="照射量 Φ [ions/cm²]（Fluence のとき。1E16 のように入れる）")
    row("Beam-on fraction", "", "ふつうは 1。ディグレーダーでは遮蔽以外のスロットの割合（例 15/18）", "in_duty",
        value=inp.duty, kind="input", fmt="0.000",
        rule=("decimal", "between", "0", "1", "0〜1 の割合を入れてください（83 % なら 0.83）"),
        prompt="ビームが積層に当たる時間の割合（ふつうは 1。百分率ではなく 0〜1）")
    sec("02", "Range and target")
    row("Range from", "µm", "平均する深さの範囲", "in_from", value=inp.range_from_um, kind="input", fmt="0.000",
        rule=depth, prompt="平均する範囲の始まり [µm]")
    row("Range to", "µm", "hemisphere のときは半球の半径 R＝MAX(from, to)", "in_to", value=inp.range_to_um,
        kind="input", fmt="0.000", rule=depth, prompt="平均する範囲の終わり [µm]")
    row("Weighting", "", "length＝長さで平均／hemisphere＝半径 R の半球の体積で平均",
        "in_weight", value=weight, kind="input", choices=list(WEIGHTINGS), prompt="平均の重み付けを選びます")
    row("Target dpa", "dpa", "Fluence from が Target dpa のときに使う", "in_target", value=inp.target_dpa,
        kind="input", fmt=NUM_IN, rule=pos, prompt="範囲の平均で狙う dpa（Target dpa のとき）")

    sec("03", "Material")
    st.header(ws, r, 1, ["Layer", "Density", "Mean atomic mass", "n"], ["", "g/cm³", "amu", "atoms/cm³"], wrap=False)
    r += 2
    m0 = r
    for i, la in enumerate(data.layers, 1):    # 層ごとに 2 行（名前と値／厚さと組成）。n は INDEX(m_n, 2·層−1)
        st.put(ws.cell(r, 1), f"{i}  {la.name}")
        st.put(ws.cell(r, 2), la.density, "0.000", color=st.MUTED, align="right")
        st.put(ws.cell(r, 3), la.mean_mass, "0.000", color=st.MUTED, align="right")
        st.put(ws.cell(r, 4), F(f"=B{r}*c_NA/C{r}"), st.SCI, align="right")
        st.put(ws.cell(r + 1, 1), f"{la.width_um:.3f} µm  ·  {la.composition}", size=9, color=st.MUTED)
        st.bottom(ws, r + 1, 1, 4)
        r += 2
    _define(wb, "m_n", ws, f"D{m0}:D{r - 2}")
    r = _merged_note(ws, r, "密度と質量は SRIM の計算に使った値（灰色）。変えると SRIM の結果と合わなくなる。"
                            "n＝ρ·N_A/M（M は組成で重み付けした平均質量）。", st, st.MUTED)

    sec("04", "Constants")
    row("Avogadro constant N_A", "1/mol", "", "c_NA", value=N_A, fmt="0.00000000E+00", kind="fixed")
    row("Elementary charge e", "C", "", "c_e", value=E_CHARGE, fmt="0.000000000E+00", kind="fixed")

    sec("05", "Results")
    first_result = r
    iferr = lambda s: F(f'=IFERROR({s},"")')  # noqa: E731
    # 入力が数でない・0 以下・一覧の外なら空（エラーも、もっともらしい間違った数も出さない）
    row("Flux φ (beam on)", "ions/(cm²·s)", "φ = I·10⁻⁶ / (q·e·A)", "r_flux", fmt=st.SCI, value=iferr(
        'IF(AND(ISNUMBER(in_current),ISNUMBER(in_charge),ISNUMBER(in_area)),'
        'IF(AND(in_current>0,in_charge>0,in_area>0),in_current*1E-6/(in_charge*c_e*in_area),""),"")'))
    row("Mean flux", "ions/(cm²·s)", "φ × Beam-on fraction", "r_flux_mean", fmt=st.SCI, value=iferr(
        'IF(OR(r_flux="",NOT(ISNUMBER(in_duty))),"",IF(AND(in_duty>0,in_duty<=1),r_flux*in_duty,""))'))
    row("Deepest bin edge", "µm", "", "r_dmax", fmt="0.000", value=iferr("MAX(t_to)"))
    row("Hemisphere radius R", "µm", "MAX(from, to) を 0〜最深のビンに切った値", "r_R", fmt="0.000",
        value=iferr("MAX(0,MIN(MAX(in_from,in_to),r_dmax))"))
    row("Mean dpa/Φ in range", "dpa/(ions/cm²)", "Weighting の重みで平均", "r_per_phi", fmt=st.SCI, value=iferr(
        'IF(AND(ISNUMBER(in_from),ISNUMBER(in_to)),IF(in_weight="hemisphere",SUMPRODUCT(t_whemi,t_dpp)/SUM(t_whemi),'
        'IF(in_weight="length",SUMPRODUCT(t_wlen,t_dpp)/SUM(t_wlen),"")),"")'))
    row("Fluence used Φ", "ions/cm²", "Fluence from で切り替わる", "r_phi", fmt=st.SCI, value=iferr(
        'IF(in_mode="Fluence",IF(ISNUMBER(in_phi),IF(in_phi>0,in_phi,""),""),'
        'IF(in_mode="Time",IF(AND(ISNUMBER(in_time),r_flux_mean<>""),IF(in_time>0,r_flux_mean*in_time,""),""),'
        'IF(in_mode="Target dpa",IF(AND(ISNUMBER(in_target),r_per_phi<>""),'
        'IF(AND(in_target>0,r_per_phi>0),in_target/r_per_phi,""),""),"")))'))
    row("Irradiation time", "s", "Time のときは入力の値、ほかは Φ ÷ 平均フラックス", "r_time_s", fmt="0.0", value=iferr(
        'IF(in_mode="Time",IF(AND(ISNUMBER(in_time),r_flux_mean<>""),IF(in_time>0,in_time,""),""),'
        'IF(AND(r_phi<>"",r_flux_mean<>""),r_phi/r_flux_mean,""))'))
    row("", "min", "", "r_time_min", fmt="0.00", value=iferr('IF(r_time_s="","",r_time_s/60)'))
    row("", "h", "", "r_time_h", fmt="0.000", value=iferr('IF(r_time_s="","",r_time_s/3600)'))
    row("", "h:mm:ss", "", "r_time_hms", fmt=st.HMS, value=iferr('IF(r_time_s="","",r_time_s/86400)'))
    row("Peak dpa", "dpa", "", "r_peak_dpa", fmt=DPA_FMT, value=iferr('IF(r_phi="","",MAX(t_dpa))'))
    row("Peak depth", "µm", "ビンの中心", "r_peak_depth", fmt="0.000",
        value=iferr('IF(MAX(t_dpp)>0,INDEX(t_mid,MATCH(MAX(t_dpp),t_dpp,0)),"")'))
    row("Mean dpa in range", "dpa", "", "r_mean_dpa", fmt=DPA_FMT,
        value=iferr('IF(OR(r_phi="",r_per_phi=""),"",r_per_phi*r_phi)'))
    rng_ok = rng is not None and rng.data.shape[0] == nrow
    row("Mean implanted in range", "at.%", "深さの長さで平均（アプリと同じ）" if rng_ok else "RANGE.txt が無いので出せない",
        "r_mean_at", fmt=DPA_FMT,
        value=iferr('IF(AND(r_phi<>"",ISNUMBER(in_from),ISNUMBER(in_to)),SUMPRODUCT(t_wlen,t_at)/SUM(t_wlen),"")')
        if rng_ok else None)
    row("dpa rate", "dpa/s", "平均 dpa/Φ × 平均フラックス", "r_dpa_rate", fmt=st.SCI,
        value=iferr('IF(OR(r_per_phi="",r_flux_mean=""),"",r_per_phi*r_flux_mean)'))
    st.top(ws, first_result, 1, 4)

    r += 1
    if data.caution_ja:
        r = _merged_note(ws, r, data.caution_ja, st, st.DANGER)
    r = _merged_note(ws, r, "dpa = 空孔数 [1/(Å·ion)] ×10⁸ ÷ 原子数密度 n × Φ。空孔数は SRIM の VACANCY.txt の値そのまま"
                            "（K-P quick なら SRIM の K-P の空孔数。NRT の式で計算し直してはいない）。"
                            "at.% は母材の原子に対する割合 c/n（濃度が高いと c/(n+c) より大きく出る）。"
                            "式は名前付きセル（in_…・r_…・t_…）で書いてある。", st, st.MUTED)
    chart_row = r + 1

    # 深さごとの表
    st.header(ws, T_HEAD, T_COL, [h for _, h, *_ in T_COLS], [u for _, _, u, *_ in T_COLS])
    ws.row_dimensions[T_HEAD].height = 30
    rng_ok = rng is not None and rng.data.shape[0] == nrow
    rcol, rfirst = blocks.get("RANGE.txt", (0, 0))
    c = cl
    for i in range(nrow):
        x = t0 + i
        cells = {
            "t_from": 0 if i == 0 else F(f"={c['t_to']}{x - 1}"),
            "t_to": F(f"={_raw_ref(vcol, vfirst + i)}/1E4"),
            "t_mid": F(f"=({c['t_from']}{x}+{c['t_to']}{x})/2"),
            "t_layer": int(data.bin_layer[i]) if i < len(data.bin_layer) else 1,
            "t_vac": F(_vac_formula(vac, vcol, vfirst + i, fc)),
            "t_n": F(f"=INDEX(m_n,2*{c['t_layer']}{x}-1)"),
            "t_dpp": F(f'=IFERROR({c["t_vac"]}{x}*1E8/{c["t_n"]}{x},"")'),
            "t_dpa": F(f'=IF(OR(r_phi="",{c["t_dpp"]}{x}=""),"",{c["t_dpp"]}{x}*r_phi)'),
            "t_ion": F(f"={_raw_ref(rcol + 1, rfirst + i)}") if rng_ok else None,
            "t_impl": F(f'=IF(OR(r_phi="",{c["t_ion"]}{x}=""),"",{c["t_ion"]}{x}*r_phi)'),
            "t_at": F(f'=IF({c["t_impl"]}{x}="","",{c["t_impl"]}{x}/{c["t_n"]}{x}*100)'),
            "t_wlen": F(f"=MAX(0,MIN({c['t_to']}{x},MIN(MAX(in_from,in_to),r_dmax))"
                        f"-MAX({c['t_from']}{x},MIN(in_from,in_to)))"),
            "t_whemi": F("=IFERROR(r_R^2*(MEDIAN(0,{b},r_R)-MEDIAN(0,{a},r_R))-(MEDIAN(0,{b},r_R)^3-MEDIAN(0,{a},r_R)^3)/3,0)"
                         .format(a=f"{c['t_from']}{x}", b=f"{c['t_to']}{x}")),
        }
        for name, _h, _u, fmt, _w in T_COLS:
            muted = name in ("t_wlen", "t_whemi", "t_layer")
            st.put(ws.cell(x, col[name]), cells[name], fmt, color=st.MUTED if muted else st.INK, num=True)
        st.bottom(ws, x, T_COL, T_COL + len(T_COLS) - 1)
    for name, _h, _u, _f, w in T_COLS:
        ws.column_dimensions[cl[name]].width = w
        _define(wb, name, ws, f"{cl[name]}{t0}:{cl[name]}{t1}")
    area = f"{L(T_COL)}{t0}:{L(T_COL + len(T_COLS) - 1)}{t1}"
    mid = f"${c['t_mid']}{t0}"
    ws.conditional_formatting.add(area, FormulaRule(
        formula=[f'IF(in_weight="hemisphere",{mid}<=r_R,AND({mid}>=MIN(in_from,in_to),{mid}<=MAX(in_from,in_to)))'],
        fill=st.fill(st.BLUE_TINT)))
    ws.conditional_formatting.add(area, FormulaRule(formula=[f"AND(MAX(t_dpp)>0,${c['t_dpp']}{t0}=MAX(t_dpp))"],
                                                    font=Font(bold=True)))
    ws.conditional_formatting.add(f"{c['t_dpp']}{t0}:{c['t_dpp']}{t1}",
                                  DataBarRule(start_type="num", start_value=0, end_type="max", color="C9CDD2"))
    ws.freeze_panes = ws.cell(t0, 1)
    _chart(ws, f"A{chart_row}", c["t_mid"], c["t_dpa"], c["t_at"], t0, t1)
    st.page_setup(ws, repeat_rows=f"{T_HEAD}:{T_HEAD + 1}", landscape=True)
    return area


def _chart(ws, anchor: str, xcol: str, dcol: str, acol: str, r0: int, r1: int) -> None:
    """dpa（白抜きの菱形＋黒の線）と注入イオン（右の軸、黒丸）。グリッドなし、題なし。"""
    from openpyxl.chart import Reference, ScatterChart, Series
    from openpyxl.chart.layout import Layout, ManualLayout
    from openpyxl.utils import column_index_from_string as ci

    def series(col: str, symbol: str, face: str, title: str) -> Series:
        s = Series(Reference(ws, min_col=ci(col), min_row=r0, max_row=r1),
                   Reference(ws, min_col=ci(xcol), min_row=r0, max_row=r1), title=title)
        s.marker.symbol = symbol
        s.marker.size = 4
        s.marker.graphicalProperties.solidFill = face
        s.marker.graphicalProperties.line.solidFill = "000000"
        s.graphicalProperties.line.solidFill = "000000"
        s.graphicalProperties.line.width = 12700
        s.smooth = False
        return s

    def tidy(ax, title: str, pos: str) -> None:
        ax.title = title
        ax.title.overlay = False       # 無いと Excel は軸の名前を目盛りに重ねて描く
        ax.axPos = pos
        ax.majorGridlines = None
        ax.delete = False
        ax.majorTickMark = "out"

    left = ScatterChart()
    left.style = 1
    left.series.append(series(dcol, "diamond", "FFFFFF", "dpa"))
    tidy(left.x_axis, "Depth into the surface [µm]", "b")
    tidy(left.y_axis, "Damage [dpa]", "l")
    left.x_axis.number_format = "0.0"
    left.y_axis.number_format = "0.0"
    right = ScatterChart()
    right.series.append(series(acol, "circle", "000000", "Implanted ion"))
    tidy(right.y_axis, "Implanted ion [at.%]", "r")
    right.y_axis.number_format = "0.00"
    right.y_axis.axId = 200
    right.y_axis.crosses = "max"
    left += right
    left.legend.position = "t"
    left.plot_area.layout = Layout(manualLayout=ManualLayout(layoutTarget="inner", xMode="edge", yMode="edge",
                                                             x=0.12, y=0.12, w=0.72, h=0.66))
    left.width, left.height = 17, 9
    ws.add_chart(left, anchor)


# ---- ③ 引用文献 -----------------------------------------------------------
REF_WIDTHS = (6, 62, 36, 52)


def _lines(text: str, width: float) -> int:
    from .xlsx_style import _width
    return sum(max(1, -(-int(_width(p, "")) // max(1, int((width - 2) * 1.25)))) for p in str(text).split("\n"))


def _ref_sheet(ws, data: WorkbookData, st) -> None:
    from openpyxl.styles import Alignment
    from .citeformat import doi_url, format_citation
    st.title(ws, 1, 1, "References", data.title)
    for c, w in zip("ABCD", REF_WIDTHS):
        ws.column_dimensions[c].width = w
    wrap = Alignment(wrap_text=True, vertical="top")
    r = 4
    methods = "\n\n".join(x for x in (data.methods_en, data.methods_extra) if x)
    if methods:
        st.put(ws.cell(r, 1), "論文の Methods に貼れる文（英語）", size=9, color=st.MUTED)
        r += 1
        cell = ws.cell(r, 1)
        st.put(cell, methods, size=10)
        cell.fill = st.fill(st.PANEL)
        cell.alignment = Alignment(wrap_text=True, vertical="top", indent=1)
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=4)
        ws.row_dimensions[r].height = 15 * _lines(methods, sum(REF_WIDTHS) - 4) + 10
        r += 2

    def sec(num: str, name: str) -> None:
        nonlocal r
        st.section(ws, r, num, name, 1, 4)
        r += 1

    def bullet(text: str) -> None:
        nonlocal r
        st.put(ws.cell(r, 2), text, size=10)
        ws.cell(r, 2).alignment = wrap
        ws.row_dimensions[r].height = 15 * _lines(text, REF_WIDTHS[1]) + 3
        r += 1

    refs = data.refs
    if refs is None:
        sec("01", "References (references.txt)")
        for line in (data.refs_text or "").splitlines():
            st.put(ws.cell(r, 1), line, size=10)
            r += 1
        st.page_setup(ws)
        return
    sec("01", "References")
    for j, h in enumerate(("No", "Reference", "DOI / URL", "Used for")):
        st.put(ws.cell(r, 1 + j), h, size=10, bold=True)
    st.bottom(ws, r, 1, 4, st.INK)
    r += 1
    for i, e in enumerate(refs.entries, 1):
        cite = format_citation(e.source)
        link = doi_url(e.source.doi) if e.source.doi else (e.source.url or "")
        uses = "、".join(e.uses)
        st.put(ws.cell(r, 1), i, "0", num=True, align="left")
        st.put(ws.cell(r, 2), cite)
        st.put(ws.cell(r, 4), uses, size=9, color=st.MUTED)
        if link:
            c = ws.cell(r, 3)
            st.put(c, link, size=9, color=st.BLUE)
            c.hyperlink = link
            c.font = st.font(9, color=st.BLUE, underline="single")
        for col in (1, 2, 3, 4):
            ws.cell(r, col).alignment = wrap
        ws.row_dimensions[r].height = 15 * max(_lines(cite, REF_WIDTHS[1]), _lines(uses, REF_WIDTHS[3]),
                                               _lines(link, REF_WIDTHS[2])) + 4
        st.bottom(ws, r, 1, 4)
        r += 1
    if refs.unresolved:
        r += 1
        sec("02", "出典を一覧から特定できなかった値（記録された文字のまま）")
        for what, label in refs.unresolved:
            bullet(f"{what}: {display_ja(label)}")   # 手入力・流用は日本語の形で（references.txt と同じ）
    if refs.rule_sources:
        r += 1
        sec("03", "解析のきまりの根拠（入力された文字のまま）")
        for s in refs.rule_sources:
            bullet(s)
    r += 1
    sec("04", "Software")
    bullet(refs.credit)
    st.page_setup(ws)


# ---- ④ 範囲と PIE（アプリが計算した値。式ではない）---------------------------------
PIE_WIDTHS = (50, 14, 12, 12, 14, 14, 14)


def _pie_sheet(ws, data: WorkbookData, st) -> None:
    from openpyxl.utils import get_column_letter
    rs = data.regions_sheet or {}
    st.title(ws, 1, 1, "Regions and PIE", data.title)
    for i, w in enumerate(PIE_WIDTHS, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    st.put(ws.cell(3, 1), "アプリの分析画面で計算した値（Φ を入れたときの値。式ではない）。Φ が無いと dpa の列は空。",
           size=9, color=st.MUTED)
    r = 5
    st.section(ws, r, "01", "Regions", 1, 7)
    r += 1
    st.put(ws.cell(r, 1), "Fluence used for the means")     # 平均 dpa の元の Φ（照射の計画の Φ とは別のことがある）
    phi = rs.get("regions_phi")
    st.put(ws.cell(r, 2), phi if phi is not None else "—", st.SCI if phi is not None else None, align="right")
    st.put(ws.cell(r, 3), "ions/cm²", size=9, color=st.MUTED)
    r += 2
    st.header(ws, r, 1, ["Region", "Kind", "From", "To", "Mean dpa", "Mean implanted", "Representative"],
              ["", "", "µm", "µm", "dpa", "at.%", ""], wrap=False)
    r += 2
    for x in rs.get("regions", []):
        vals = [x["name"], x["kind"], x["from_um"], x["to_um"], x.get("mean_dpa"), x.get("mean_at_pct"),
                "yes" if x.get("representative") else ""]
        fmts = [None, None, "0.000", "0.000", DPA_FMT, DPA_FMT, None]
        for j, (v, f) in enumerate(zip(vals, fmts), 1):
            if v is not None:
                st.put(ws.cell(r, j), v, f, size=10 if j > 1 else 10, color=st.INK if j != 2 else st.MUTED)
        st.bottom(ws, r, 1, 7)
        r += 1
    for num, name, key in (("02", "PIE (post-irradiation testing)", "pie"), ("03", "Irradiation plan", "plan")):
        rows = rs.get(key) or []
        if not rows:
            continue
        r += 1
        st.section(ws, r, num, name, 1, 7)
        r += 1
        for label, value, unit in rows:
            st.put(ws.cell(r, 1), label)
            if value is not None:
                st.put(ws.cell(r, 2), value, "0.000" if isinstance(value, float) and 1e-3 <= abs(value) < 1e4 else
                       (st.SCI if isinstance(value, float) else None), align="right")
            st.put(ws.cell(r, 3), unit, size=9, color=st.MUTED)
            st.bottom(ws, r, 1, 7)
            r += 1
    rules = rs.get("rules") or []
    if rules:
        r += 1
        st.section(ws, r, "04", "Analysis rules", 1, 7)
        r += 1
        st.header(ws, r, 1, ["Rule", "Value", "Unit", "Source"], ["", "", "", ""], wrap=False)
        r += 2
        for label, value, unit, source, provisional in rules:
            st.put(ws.cell(r, 1), label)
            if value is not None:
                st.put(ws.cell(r, 2), value, None, align="right", num=not isinstance(value, str))
            st.put(ws.cell(r, 3), unit, size=9, color=st.MUTED)
            st.put(ws.cell(r, 4), (source or "") + ("（仮）" if provisional else ""), size=9, color=st.MUTED)
            st.bottom(ws, r, 1, 7)
            r += 1
    st.page_setup(ws, landscape=True)
