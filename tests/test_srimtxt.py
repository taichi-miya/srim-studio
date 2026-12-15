from pathlib import Path

from srim_studio.core.srimtxt import (
    fmt_display,
    fmt_sci,
    is_table_row,
    parse_table,
    read_total_ions,
)

FIX = Path(__file__).parent / "fixtures" / "chunkA"


def test_fmt_sci():
    assert fmt_sci(0.00353589) == "3.5359E-03"
    assert fmt_sci(600.01) == "6.0001E+02"
    assert fmt_sci(0.0) == "0.0000E+00"
    assert fmt_sci(-1.5) == "-1.5000E+00"


def test_fmt_display():
    assert fmt_display(0.00310) == "3.10 × 10⁻³"
    assert fmt_display(20435.0) == "2.04 × 10⁴"
    assert fmt_display(0.0) == "0"
    assert fmt_display(204.3) == "204"
    assert fmt_display(1620.0) == "1,620"


def test_is_table_row():
    assert is_table_row("300010.E-03  3099.33E-06  1355.15E-05  ") is True
    assert is_table_row(" Total Ions calculated =100.00") is False
    assert is_table_row("42") is False
    assert is_table_row("") is False


def test_parse_table_vacancy():
    text = (FIX / "VACANCY.txt").read_text()
    arr = parse_table(text)
    assert arr.shape == (6, 3)
    assert arr[0, 0] == 0.300010 * 1000


def test_parse_table_range():
    assert parse_table((FIX / "RANGE.txt").read_text()).shape == (5, 4)


def test_read_total_ions():
    assert read_total_ions((FIX / "VACANCY.txt").read_text()) == 100.0
    assert read_total_ions((FIX / "RANGE.txt").read_text()) == 100.0
