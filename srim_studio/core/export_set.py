"""「書き出す」の形式ごとに、どのファイルを書くかを決めて書く（Qt を触らない。別スレッドで動く）。

保存の窓で選んだ <場所>/<名前> を stem として、形式ごとに：
  excel_png → <名前>.xlsx・<名前>_paper.png・<名前>_slide.png・<名前>_caption.txt
  excel     → <名前>.xlsx
  csv       → merged の表ごとに <名前>_<表名>.csv（生データ。1 行目＝列名、2 行目＝単位、値は丸めない）
  png/jpeg/tif → <名前>_paper.<ext>・<名前>_slide.<ext>・<名前>_caption.txt（300 dpi）
"""
from __future__ import annotations

import csv
from pathlib import Path

from srim_studio import i18n

from .figures import FigureData, write_figures
from .rawtables import RawTable

# (形式の id, 表示名の辞書のキー)。id は設定（export_format）に保存し、比べるのに使う。表示名は format_label で
FORMATS: list[tuple[str, str]] = [(f, f"export.format.{f}") for f in ("excel_png", "excel", "csv", "png", "jpeg", "tif")]
DEFAULT = "excel_png"
_EXT = {"excel_png": ".xlsx", "excel": ".xlsx", "csv": ".csv", "png": ".png", "jpeg": ".jpg", "tif": ".tif"}
_FILTER = {"excel_png": "export.filter.excel", "excel": "export.filter.excel", "csv": "export.filter.csv",
           "png": "export.filter.png", "jpeg": "export.filter.jpeg", "tif": "export.filter.tif"}   # 保存の窓の種類名のキー
_IMAGE_EXT = {"excel_png": "png", "png": "png", "jpeg": "jpg", "tif": "tif"}


def main_ext(fmt: str) -> str:
    return _EXT[fmt]


def format_label(fmt: str) -> str:
    """書き出す形式のプルダウンの表示名。"""
    return i18n.t(dict(FORMATS)[fmt])


def dialog_filter(fmt: str) -> str:
    return i18n.t(_FILTER[fmt])


def stem_of(path: str) -> Path:
    """保存の窓の答えから <場所>/<名前>（拡張子は外す。拡張子が無い・形式と違う物でも名前の部分だけ使う）。"""
    p = Path(path)
    known = {".xlsx", ".csv", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}
    return p.with_suffix("") if p.suffix.lower() in known else p


def planned_files(fmt: str, stem: Path, tables: list[str], has_images: bool = True) -> list[Path]:
    """書く予定のファイル（上書きの確認に使う）。tables は merged の表のファイル名（例 "VACANCY.txt"）。"""
    stem = Path(stem)
    out = []
    if fmt in ("excel_png", "excel"):
        out.append(stem.with_name(stem.name + ".xlsx"))
    if fmt == "csv":
        out += [stem.with_name(f"{stem.name}_{Path(t).stem}.csv") for t in tables]
    if fmt in _IMAGE_EXT and has_images:
        ext = _IMAGE_EXT[fmt]
        out += [stem.with_name(f"{stem.name}_paper.{ext}"), stem.with_name(f"{stem.name}_slide.{ext}"),
                stem.with_name(f"{stem.name}_caption.txt")]
    return out


def _write_csv(path: Path, t: RawTable) -> None:
    from .outputs import _csv_safe
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow([_csv_safe(c) for c in t.columns])
        w.writerow([_csv_safe(u) for u in t.units])
        for row in t.data.tolist():
            w.writerow([repr(float(v)) for v in row])


def write(fmt: str, stem: Path, workbook, figure: FigureData | None, tables: list[RawTable]) -> list[Path]:
    """形式 fmt で書き、書いたファイルを返す。workbook は WorkbookData（Excel を含む形式のときだけ要る）。"""
    if fmt not in _EXT:
        raise ValueError(i18n.t("export.err.unknown", fmt=fmt))
    stem = Path(stem)
    stem.parent.mkdir(parents=True, exist_ok=True)
    out: list[Path] = []
    if fmt in ("excel_png", "excel"):
        from .xlsx_export import write_workbook
        out.append(write_workbook(stem.with_name(stem.name + ".xlsx"), workbook))
    if fmt == "csv":
        for t in tables:
            p = stem.with_name(f"{stem.name}_{Path(t.name).stem}.csv")
            _write_csv(p, t)
            out.append(p)
    if fmt in _IMAGE_EXT and figure is not None:
        cap = stem.with_name(f"{stem.name}_caption.txt")
        cap.unlink(missing_ok=True)          # 上書きのとき、前の説明に書き足さない
        out += write_figures(stem.parent, figure, stem.name, _IMAGE_EXT[fmt])
        out.append(cap)
    return out
