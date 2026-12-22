import csv
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from srim_studio.core import export_set
from srim_studio.core.export_set import DEFAULT, FORMATS, dialog_filter, format_label, main_ext, stem_of, write
from srim_studio.core.figures import FigureData
from test_xlsx_export import _data


def _fig(dpa=True):
    x = np.linspace(0.01, 1.99, 100)
    vac = np.exp(-((x - 1.4) / 0.2) ** 2) * 0.3 + 0.03
    ion = np.exp(-((x - 1.45) / 0.1) ** 2) * 1e4
    return FigureData(x, vac, ion, vac * 3 if dpa else None, ion * 1e-5 if dpa else None, "caption text")


@pytest.fixture
def parts(tmp_path):
    d = _data(tmp_path)
    return d, _fig(), d.tables


def test_format_list_and_default():
    assert [f for f, _ in FORMATS] == ["excel_png", "excel", "csv", "png", "jpeg", "tif"]
    assert format_label("excel_png") == "Excel ＋ 画像（PNG）" and format_label("csv") == "CSV（生データ）"
    assert DEFAULT == "excel_png"
    assert [main_ext(f) for f, _ in FORMATS] == [".xlsx", ".xlsx", ".csv", ".png", ".jpg", ".tif"]
    assert "*.xlsx" in dialog_filter("excel") and "*.jpg" in dialog_filter("jpeg") and "*.tif" in dialog_filter("tif")


def test_files_per_format(tmp_path, parts):
    wb, fig, tables = parts
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    stem = out_dir / "SiO2"
    expect = {"excel_png": {"SiO2.xlsx", "SiO2_paper.png", "SiO2_slide.png", "SiO2_caption.txt"},
              "excel": {"SiO2.xlsx"},
              "csv": {"SiO2_VACANCY.csv", "SiO2_RANGE.csv"},
              "png": {"SiO2_paper.png", "SiO2_slide.png", "SiO2_caption.txt"},
              "jpeg": {"SiO2_paper.jpg", "SiO2_slide.jpg", "SiO2_caption.txt"},
              "tif": {"SiO2_paper.tif", "SiO2_slide.tif", "SiO2_caption.txt"}}
    for fmt, names in expect.items():
        for f in out_dir.iterdir():
            f.unlink()
        out = write(fmt, stem, wb, fig, tables)
        assert {p.name for p in out} == names == {p.name for p in out_dir.iterdir()}, fmt


def test_stem_from_dialog_path():
    assert stem_of("C:/a/report").name == "report" and stem_of("C:/a/report.png").name == "report"
    assert stem_of("C:/a/re.port.xlsx").name == "re.port" and stem_of("C:/a/b/x.tif").parent == Path("C:/a/b")


def test_csv_raw_values_and_units(tmp_path, parts):
    wb, fig, tables = parts
    write("csv", tmp_path / "r", wb, fig, tables)
    with open(tmp_path / "r_VACANCY.csv", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    vac = tables[0]
    assert rows[0] == vac.columns and rows[1] == vac.units
    assert [[float(x) for x in r] for r in rows[2:]] == vac.data.tolist()


def test_image_formats_dpi_and_compression(tmp_path, parts):
    wb, fig, tables = parts
    for fmt, ext in (("jpeg", "jpg"), ("tif", "tif"), ("png", "png")):
        write(fmt, tmp_path / fmt, None, fig, tables)
        with Image.open(tmp_path / f"{fmt}_paper.{ext}") as im:
            assert abs(im.info["dpi"][0] - 300) < 1 and abs(im.size[0] - 1050) <= 2, fmt
            if fmt == "jpeg":
                assert im.mode == "RGB"
            if fmt == "tif":
                assert im.info.get("compression") == "tiff_lzw"


def test_images_without_phi(tmp_path, parts):
    out = write("png", tmp_path / "x", None, _fig(dpa=False), parts[2])
    assert {p.name for p in out} == {"x_paper.png", "x_slide.png", "x_caption.txt"}


def test_unknown_format_rejected(tmp_path, parts):
    with pytest.raises(ValueError):
        write("bmp", tmp_path / "x", *parts)


def test_planned_files_match_written(tmp_path, parts):
    from srim_studio.core.export_set import planned_files
    wb, fig, tables = parts
    for fmt, _t in FORMATS:
        d = tmp_path / fmt
        out = write(fmt, d / "n", wb, fig, tables)
        assert set(planned_files(fmt, d / "n", [t.name for t in tables])) == set(out), fmt


def test_write_with_nothing_to_write_returns_empty(tmp_path):
    assert write("csv", tmp_path / "n", None, None, []) == []
