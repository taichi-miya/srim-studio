from pathlib import Path

import pytest

from srim_studio.core.elements import load_atomdata
from srim_studio.core.trimin import (
    Beam, Layer, TargetAtom, TrimInput, read_trim_in, write_trim_in,
)

FIX = Path(__file__).parent / "fixtures"
FIX_TEXT = (FIX / "TRIM_sio2.IN").read_text(encoding="utf-8")
ATOM = load_atomdata(FIX / "ATOMDATA_mini")


def two_layer_input():
    si = lambda s: TargetAtom("Si", 14, 28.0855, s, 15.0, 2.0, 4.7)
    o = TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
    return TrimInput(
        beam=Beam("Si", 14, 27.977, 3000.0),
        layers=[
            Layer("Si layer", 1000.0, 2.33, [si(1.0)]),
            Layer("SiO2", 30000.0, 2.65, [si(1 / 3), o]),
        ],
        n_ions=100,
    )


def test_read_fixture():
    inp = read_trim_in(FIX_TEXT, ATOM)
    assert inp.beam.z == 14 and inp.beam.energy_keV == 3000.0 and inp.n_ions == 30000
    assert inp.calc == 1 and inp.seed == 30616
    a = inp.layers[0].atoms
    assert [x.symbol for x in a] == ["Si", "O"] and [x.e_d for x in a] == [37.0, 50.0]
    assert a[1].stoich == pytest.approx(2 / 3) and inp.layers[0].width_A == 30000.0


def test_roundtrip():
    inp = read_trim_in(FIX_TEXT, ATOM)
    assert read_trim_in(write_trim_in(inp), ATOM) == inp


def test_roundtrip_two_layers():
    inp = two_layer_input()
    back = read_trim_in(write_trim_in(inp), ATOM)
    assert back == inp


def test_two_layers_same_element_gets_separate_columns():
    text = write_trim_in(two_layer_input())
    assert '" 3 2' in text.splitlines()[8]


def test_seed_and_ions_written():
    inp = read_trim_in(FIX_TEXT, ATOM)
    inp.seed = 123
    inp.n_ions = 77
    lines = write_trim_in(inp).splitlines()
    assert lines[2].split()[4] == "77" and lines[4].split()[1] == "123"


def test_crlf():
    assert "\r\n" in write_trim_in(read_trim_in(FIX_TEXT, ATOM))


def test_stoich_normalized():
    inp = two_layer_input()
    inp.layers[1].atoms[0].stoich = 1.0
    inp.layers[1].atoms[1].stoich = 2.0
    back = read_trim_in(write_trim_in(inp), ATOM)
    assert back.layers[1].atoms[1].stoich == pytest.approx(2 / 3)


def _tok(line):
    out = []
    for t in line.split():
        try:
            out.append(float(t))
        except ValueError:
            out.append(t)
    return out


def test_golden_layout_matches_fixture():
    got = write_trim_in(read_trim_in(FIX_TEXT, ATOM)).splitlines()
    exp = FIX_TEXT.splitlines()
    assert len(got) == len(exp)
    for i, (g, e) in enumerate(zip(got, exp)):
        if i == 0:  # generator banner only
            continue
        assert _tok(g) == _tok(e), f"line {i + 1}: {g!r} != {e!r}"


def test_two_layer_layout():
    lines = write_trim_in(two_layer_input()).splitlines()
    rows = {l.split()[0]: l.split() for l in lines if l[:2] in ("1 ", "2 ") and '"' in l}
    assert [float(v) for v in rows["1"][-3:]] == [1.0, 0.0, 0.0]
    assert [float(v) for v in rows["2"][-3:]] == [0.0, pytest.approx(1 / 3), pytest.approx(2 / 3)]
    i = next(k for k, l in enumerate(lines) if "Target layer phases" in l)
    assert lines[i].split()[0] == "0"
    assert lines[i + 1].split() == ["0", "0"]
    j = next(k for k, l in enumerate(lines) if "Compound Corrections" in l)
    assert len(lines[j + 1].split()) == 2
    k = next(k for k, l in enumerate(lines) if "displacement energies" in l)
    assert [float(v) for v in lines[k + 1].split()] == [15.0, 15.0, 50.0]


def test_crlf_only():
    t = write_trim_in(read_trim_in(FIX_TEXT, ATOM))
    assert "\r\n" in t and t.count("\n") == t.count("\r\n")


def test_truncated_raises_valueerror():
    short = "\r\n".join(FIX_TEXT.splitlines()[:15])
    with pytest.raises(ValueError, match="invalid TRIM.IN"):
        read_trim_in(short, ATOM)
    with pytest.raises(ValueError, match="invalid TRIM.IN"):
        read_trim_in("", ATOM)
