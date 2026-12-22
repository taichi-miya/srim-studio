"""Excel の書き出しの見た目（SRIM Studio の画面と同じ考え方）。

青は「変えてよい入力」だけ。ほかは黒と灰色。塗りではなく余白と線で区切る。
openpyxl を import するので、xlsx_export.write_workbook の中から読み込む。
"""
from __future__ import annotations

import unicodedata
from copy import copy

from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from srim_studio import i18n

INK = "15171A"
MUTED = "595E66"
HAIR = "E0E3E7"
BLUE = "2860EA"
BLUE_TINT = "EEF3FE"
PANEL = "F1F3F5"
DANGER = "B3361F"

FONT_TEXT = "Aptos"
FONT_NUM = "Consolas"
FONT_LANG = {"ko": "Malgun Gothic", "zh": "Microsoft YaHei"}   # Aptos に無い字の書体。決めないと、日本語の Windows で字ごとに書体が混ざる

SCI = "0.000E+00"
DEPTH = "0.000"
DPA = "0.000"
HMS = "[h]:mm:ss"
INT = "0"


def font(size: float = 10, bold: bool = False, color: str = INK, num: bool = False, underline=None) -> Font:
    return Font(name=FONT_NUM if num else FONT_TEXT, size=size, bold=bold, color=color, underline=underline)


def fill(color: str) -> PatternFill:
    return PatternFill("solid", start_color=color, end_color=color)


def side(color: str = INK, style: str = "thin") -> Side:
    return Side(style=style, color=color)


class F(str):
    """式の印：F("=A1*2")。"""


def clean(s) -> str:
    """XML に書けない制御文字を除く（貼り付けた題や出典に混じると、開けないブックになる）。"""
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    return ILLEGAL_CHARACTERS_RE.sub("", "" if s is None else str(s))


def put_text(cell, s) -> None:
    """必ず文字列として入れる（「=」「+」で始まる名前を式にしない）。"""
    s = clean(s)
    cell.value = "x"
    cell._value = s
    cell.data_type = "s"


def put(cell, v, fmt: str | None = None, *, size: float = 10, bold: bool = False, color: str = INK,
        num: bool | None = None, align: str | None = None) -> None:
    """数・式・文字を入れて書式を付ける。式は F("=…") で渡す（ただの文字列は = で始まっても文字）。"""
    is_text = isinstance(v, str) and not isinstance(v, F)
    if is_text:
        put_text(cell, v)
    else:
        cell.value = str(v) if isinstance(v, F) else v
    is_num = num if num is not None else not is_text
    cell.font = font(size, bold, color, is_num)
    if fmt:
        cell.number_format = fmt
    if align:
        cell.alignment = Alignment(horizontal=align, vertical="center")


def use_language_font(wb, lang: str) -> None:
    """その言語の字を含むセルだけ、書体を替える（数・英語の見出しは Aptos のまま）。"""
    name = FONT_LANG.get(lang)
    if not name:
        return
    for ws in wb:
        for row in ws.iter_rows():
            for c in row:
                if c.data_type == "s" and any(unicodedata.east_asian_width(ch) in "WF" for ch in str(c.value)):
                    f = copy(c.font)
                    f.name = name
                    c.font = f


def bottom(ws, row: int, c1: int, c2: int, color: str = HAIR, style: str = "thin") -> None:
    for c in range(c1, c2 + 1):
        cell = ws.cell(row, c)
        b = cell.border
        cell.border = Border(left=b.left, right=b.right, top=b.top, bottom=side(color, style))


def top(ws, row: int, c1: int, c2: int, color: str = INK, style: str = "thin") -> None:
    for c in range(c1, c2 + 1):
        cell = ws.cell(row, c)
        b = cell.border
        cell.border = Border(left=b.left, right=b.right, top=side(color, style), bottom=b.bottom)


def title(ws, row: int, col: int, text: str, sub: str) -> None:
    put(ws.cell(row, col), text, size=18, bold=True)
    ws.row_dimensions[row].height = 28
    put(ws.cell(row + 1, col), sub, size=10, color=MUTED)


def section(ws, row: int, num: str, name: str, first_col: int, last_col: int) -> None:
    """「01  Beam」：番号は灰色、名前は黒の太字。下に黒の細い線。"""
    from openpyxl.cell.rich_text import CellRichText, TextBlock
    from openpyxl.cell.text import InlineFont
    cell = ws.cell(row, first_col)
    cell.value = CellRichText(TextBlock(InlineFont(rFont=FONT_NUM, sz=11, color=MUTED), f"{num}  "),
                              TextBlock(InlineFont(rFont=FONT_TEXT, sz=11, b=True, color=INK), name))
    bottom(ws, row, first_col, last_col, INK)


def header(ws, row: int, col: int, names: list[str], units: list[str], wrap: bool = True) -> None:
    """2 行の見出し：名前（太字）と単位（灰色）。単位の行の下に黒の線。"""
    for j, (n, u) in enumerate(zip(names, units)):
        put(ws.cell(row, col + j), n, size=10, bold=True, align="right" if j else "left")
        put(ws.cell(row + 1, col + j), u, size=9, color=MUTED, align="right" if j else "left")
        ws.cell(row, col + j).alignment = Alignment(horizontal="right" if j else "left", vertical="bottom",
                                                    wrap_text=wrap)
    bottom(ws, row + 1, col, col + len(names) - 1, INK)


def input_cell(ws, ref: str, value, fmt: str | None = None, prompt: str | None = None,
               choices: list[str] | None = None, rule: tuple | None = None, *, lang: str) -> None:
    """変えてよい入力：青の字、ごく淡い青の地、下に青の線。選ぶと lang の説明が出る。
    rule＝(種類, 演算, 値1, 値2, 断る理由)。範囲の外の値は Excel が受け付けない（もっともらしい誤値を出さない）。"""
    cell = ws[ref]
    title = i18n.t_in(lang, "excel.input.title")
    if value is None:
        cell.value = None
    elif isinstance(value, str):
        put_text(cell, value)
    else:
        cell.value = value
    cell.font = font(10, True, BLUE, not isinstance(value, str) and not choices)
    cell.fill = fill(BLUE_TINT)
    cell.border = Border(bottom=side(BLUE))
    cell.alignment = Alignment(horizontal="right", vertical="center")
    if fmt:
        cell.number_format = fmt
    if choices:
        dv = DataValidation(type="list", formula1='"' + ",".join(choices) + '"', allow_blank=False,
                            showErrorMessage=True, errorTitle=title, error=i18n.t_in(lang, "excel.input.pick"))
    elif rule:
        kind, op, f1, f2, why = rule
        dv = DataValidation(type=kind, operator=op, formula1=f1, formula2=f2, allow_blank=True,
                            showErrorMessage=True, errorTitle=title, error=why[:225])
    else:
        dv = DataValidation(allow_blank=True)
    if prompt:
        dv.promptTitle = title
        dv.prompt = prompt[:255]
        dv.showInputMessage = True
    ws.add_data_validation(dv)
    dv.add(cell)


def _width(v, fmt: str) -> float:
    if v is None:
        return 0
    if isinstance(v, float) or isinstance(v, int):
        return 11 if "E" in (fmt or "") else len(f"{v:.3f}") + 1
    if isinstance(v, F):
        return 11
    s = str(v)
    line = max(s.split("\n"), key=len)
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in line) * 1.05


def fit_columns(ws, min_w: float = 4, max_w: float = 48, skip_rows: set[int] | None = None) -> None:
    """中身から列の幅を決める（結合したセルと、横に流す行は数えない）。"""
    merged = {c for rng in ws.merged_cells.ranges for row in ws.iter_rows(
        min_row=rng.min_row, max_row=rng.max_row, min_col=rng.min_col, max_col=rng.max_col) for c in row}
    widths: dict[int, float] = {}
    for row in ws.iter_rows():
        for c in row:
            if c in merged or (skip_rows and c.row in skip_rows) or c.value is None:
                continue
            widths[c.column] = max(widths.get(c.column, 0), _width(c.value, c.number_format))
    for col, w in widths.items():
        ws.column_dimensions[get_column_letter(col)].width = max(min_w, min(max_w, w + 2))


def page_setup(ws, repeat_rows: str | None = None, landscape: bool = False) -> None:
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.orientation = "landscape" if landscape else "portrait"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    if repeat_rows:
        ws.print_title_rows = repeat_rows
    ws.oddFooter.left.text = "&F"
    ws.oddFooter.right.text = "&P / &N"
    ws.page_margins.left = ws.page_margins.right = 0.5
