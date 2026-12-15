from pathlib import Path

import pytest

from srim_studio.core.elements import FormulaError, load_atomdata, parse_formula

FIX = Path(__file__).parent / "fixtures"


def test_load_atomdata():
    el = load_atomdata(FIX / "ATOMDATA_mini")
    assert el["O"].z == 8 and el["O"].mai_mass == 15.995 and el["O"].heat_subl == 0.0
    assert el["Si"].z == 14


@pytest.mark.parametrize("s,exp", [
    ("Al2O3", {"Al": 2, "O": 3}),
    (" Y3Al5O12 ", {"Y": 3, "Al": 5, "O": 12}),
    ("Ca(OH)2", {"Ca": 1, "O": 2, "H": 2}),
    ("Zr0.92Y0.08O1.96", {"Zr": 0.92, "Y": 0.08, "O": 1.96}),
    ("Ａｌ２Ｏ３", {"Al": 2, "O": 3}),
    ("W", {"W": 1}),
])
def test_parse_formula(s, exp):
    assert parse_formula(s) == pytest.approx(exp)


@pytest.mark.parametrize("s", ["", "al2o3", "Al2O)", "Xx2", "2Al"])
def test_parse_formula_errors(s):
    with pytest.raises(FormulaError):
        parse_formula(s)
