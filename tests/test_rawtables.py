import shutil
from pathlib import Path

import numpy as np

from srim_studio.core.rawtables import RAW_FILES, is_full_cascade, read_raw_tables
from srim_studio.core.srimtxt import parse_table

FIX = Path(__file__).parent / "fixtures"


def _raw(path: Path) -> np.ndarray:
    return parse_table(path.read_text(encoding="utf-8", errors="replace"))


def test_kp_tables_keep_values_and_names():
    ts = read_raw_tables(FIX / "chunkA", ["Si", "O"])
    assert [t.name for t in ts] == [n for n in RAW_FILES if (FIX / "chunkA" / n).exists()]
    vac = ts[0]
    assert np.array_equal(vac.data, _raw(FIX / "chunkA" / "VACANCY.txt"))       # 丸めない
    assert vac.columns == ["Depth", "Vacancies by ions", "Vacancies by recoils"]
    assert vac.units[0] == "Å" and len(vac.units) == vac.data.shape[1]
    assert not is_full_cascade(vac)
    rng = ts[1]
    assert rng.columns == ["Depth", "Ions", "Target atoms Si", "Target atoms O"]
    assert rng.units[1] == "(atoms/cm³)/(atoms/cm²)"


def test_full_cascade_names_knock_ons(tmp_path):
    shutil.copy(FIX / "vacancy_fc" / "VACANCY_c1.txt", tmp_path / "VACANCY.txt")
    vac = read_raw_tables(tmp_path, ["Si", "O"])[0]
    assert vac.columns == ["Depth", "Knock-Ons", "Vacancies Si", "Vacancies O"]
    assert is_full_cascade(vac)


def test_lateral_columns():
    lat = read_raw_tables(FIX / "lateral", ["Si", "O"])[0]
    assert lat.name == "LATERAL.txt"
    assert lat.columns == ["Depth", "Lateral projected range", "Projected straggling", "Lateral radial range",
                           "Radial straggling"]


def test_extra_columns_get_numbered_names(tmp_path):
    shutil.copy(FIX / "chunkA" / "RANGE.txt", tmp_path / "RANGE.txt")
    rng = read_raw_tables(tmp_path, ["Si"])[0]          # 元素名が足りない → 番号の名前
    assert rng.columns == ["Depth", "Ions", "Target atoms Si", "Column 4"] and rng.units[3] == ""


def test_unreadable_file_is_skipped(tmp_path):
    (tmp_path / "IONIZ.txt").write_text("no table here\n", encoding="utf-8")
    assert read_raw_tables(tmp_path, ["Si"]) == []


TUT = Path(__file__).parents[1] / "srim_studio" / "tutorial" / "examples" / "A_si3000_sic2um"


def test_kp_names_follow_srim_headers():
    ts = {t.name: t for t in read_raw_tables(TUT / "kp" / "merged", ["Si", "C"])}
    assert ts["RANGE.txt"].columns == ["Depth", "Ions", "Recoil distribution"]
    assert ts["IONIZ.txt"].columns == ["Depth", "Ions", "Recoils"]
    assert ts["PHONON.txt"].columns == ["Depth", "Ions", "Recoils"]
    assert ts["E2RECOIL.txt"].columns == ["Depth", "Energy from ions", "Energy absorbed by recoils"]
    assert "NOVAC.txt" not in ts                  # K-P では表が無い


def test_fc_names_follow_srim_headers():
    ts = {t.name: t for t in read_raw_tables(TUT / "fc" / "merged", ["Si", "C"])}
    assert ts["VACANCY.txt"].columns == ["Depth", "Knock-Ons", "Vacancies Si", "Vacancies C"]
    assert ts["RANGE.txt"].columns == ["Depth", "Ions", "Target atoms Si", "Target atoms C"]
    assert ts["E2RECOIL.txt"].columns == ["Depth", "Energy from ions", "Energy absorbed by Si", "Energy absorbed by C"]
    assert ts["NOVAC.txt"].columns == ["Depth", "Replacement collisions"]


def test_multilayer_names_follow_layer_atoms(tmp_path):
    shutil.copy(FIX / "vacancy_fc" / "VACANCY_c1.txt", tmp_path / "VACANCY.txt")
    vac = read_raw_tables(tmp_path, ["Si", "Si"])[0]          # 2 層とも Si（SRIM は層ごとに別の列）
    assert vac.columns == ["Depth", "Knock-Ons", "Vacancies Si", "Vacancies Si (2)"]


def test_degrader_synthetic_tables_named_as_total(tmp_path):
    from srim_studio.core.degrader import _synthetic_tables
    v, r = _synthetic_tables(np.array([0.1, 0.2]), np.array([0.3, 0.4]), np.array([1.0, 2.0]), 1000, "combined")
    (tmp_path / "VACANCY.txt").write_text(v, encoding="latin-1")
    (tmp_path / "RANGE.txt").write_text(r, encoding="latin-1")
    ts = read_raw_tables(tmp_path, ["Si", "C"])
    assert ts[0].columns == ["Depth", "Vacancies (total)", "(unused)"]
    assert ts[1].columns == ["Depth", "Ions", "(unused)"]
