"""層の組成の入れ方：原子比・wt%・at%・vol%（feedback 41 行目）。保存はいつも原子比。

換算はどちら向きも厳密（丸めの誤差だけ）に戻ること、at% と原子比が別物であること、vol% は純物質の密度
（文献のおすすめ・相と出典つき、無ければ本人に聞く）で直すことを、core の関数・Backend・画面で確かめる。
"""
from __future__ import annotations

import random

import pytest
from test_ui_material import click_segment, mid_of
from test_ui_shell import app_window, click, find, no_qt_messages, open_app, process, set_text  # noqa: F401
from tutorial_helpers import atom_tutorial

from srim_studio.app.composition import (atomic_percent, atomic_to_phases, formula_mass, from_atomic, mixture_density,
                                         phases_to_atomic, to_atomic, weight_percent)

M = {"Al": 26.98154, "O": 15.9994, "Zr": 91.224, "W": 183.85, "Cu": 63.546, "Si": 28.0855, "C": 12.011}


# ---- core ----

@pytest.mark.parametrize("basis", ["atpct", "wt", "vol"])
def test_round_trip_every_basis(basis):
    rng = random.Random(7)
    for _ in range(200):
        k = rng.randint(1, 5)
        stoich = [rng.uniform(0.01, 5) for _ in range(k)]
        masses = [rng.uniform(1, 240) for _ in range(k)]
        dens = [rng.uniform(0.5, 22) for _ in range(k)]
        shown = from_atomic(stoich, masses, basis, dens)
        assert sum(shown) == pytest.approx(100, rel=1e-12)
        back = to_atomic(shown, masses, basis, dens)
        s = sum(stoich)
        assert back == pytest.approx([x / s for x in stoich], rel=1e-12)
        assert from_atomic(back, masses, basis, dens) == pytest.approx(shown, rel=1e-12)


def test_at_percent_is_not_the_raw_ratio():
    assert to_atomic([2, 3], [M["Al"], M["O"]], "at") == [2.0, 3.0]          # 原子比はそのまま
    assert to_atomic([40, 60], [M["Al"], M["O"]], "atpct") == pytest.approx([0.4, 0.6])
    assert atomic_percent([2, 3]) == pytest.approx([40, 60])


def test_weight_percent_of_alumina():
    w = weight_percent([2, 3], [M["Al"], M["O"]])
    assert w[0] == pytest.approx(100 * 2 * M["Al"] / (2 * M["Al"] + 3 * M["O"]))      # 52.93 %
    assert w[0] == pytest.approx(52.925, abs=1e-3)


def test_volume_percent_of_tungsten_copper():
    """W-Cu 70/30 vol%：原子の数 ∝ φ·ρ / M（ρ W 19.3・Cu 8.96 g/cm³）。"""
    n = to_atomic([70, 30], [M["W"], M["Cu"]], "vol", [19.3, 8.96])
    nw, nc = 70 * 19.3 / M["W"], 30 * 8.96 / M["Cu"]
    assert n == pytest.approx([nw / (nw + nc), nc / (nw + nc)])
    assert n[0] == pytest.approx(0.6346, abs=1e-4)
    assert from_atomic(n, [M["W"], M["Cu"]], "vol", [19.3, 8.96]) == pytest.approx([70, 30])
    with pytest.raises(ValueError):
        to_atomic([70, 30], [M["W"], M["Cu"]], "vol")


def test_compound_phases_both_ways():
    """ZTA：Al2O3 85 vol%（3.987 g/cm³）＋ ZrO2 15 vol%（5.68 g/cm³）。"""
    phases = [{"Al": 2, "O": 3}, {"Zr": 1, "O": 2}]
    molar = [formula_mass(p, M) for p in phases]
    frac = phases_to_atomic(phases, molar, [85, 15], [3.987, 5.68])
    ua, uz = 85 * 3.987 / molar[0], 15 * 5.68 / molar[1]
    tot = 2 * ua + 3 * ua + 2 * uz + uz
    assert frac == pytest.approx({"Al": 2 * ua / tot, "O": (3 * ua + 2 * uz) / tot, "Zr": uz / tot})
    assert sum(frac.values()) == pytest.approx(1)
    assert atomic_to_phases(frac, phases, molar, [3.987, 5.68]) == pytest.approx([85, 15], rel=1e-12)
    assert mixture_density([85, 15], [3.987, 5.68]) == pytest.approx(0.85 * 3.987 + 0.15 * 5.68)
    # 相の組み合わせで作れない組成（Al が O に対して多すぎる・知らない元素）は分けられない
    assert atomic_to_phases({"Al": 0.9, "O": 0.1}, phases, molar, [3.987, 5.68]) is None
    assert atomic_to_phases({"Al": 0.4, "O": 0.5, "Si": 0.1}, phases, molar, [3.987, 5.68]) is None


# ---- Backend ----

def atoms(b, mid):
    return {a.symbol: a for a in b.ws.materials[mid].layers[0].material.atoms}


def info_atoms(b):
    return {a["symbol"]: a for a in b.inspector["layers"][0]["atoms"]}


def test_backend_at_percent_and_wt_round_trip(backend, atom_mini):
    b = backend
    m = b.create("material")
    assert b.setLayerComposition(m, 0, ["Al", "O"], [40, 60], "atpct") == ""
    at = atoms(b, m)
    assert at["O"].stoich / at["Al"].stoich == pytest.approx(1.5, rel=1e-12)
    assert b.ws.materials[m].layers[0].material.formula == "Al2O3"
    shown = info_atoms(b)
    assert shown["Al"]["atpct"] == pytest.approx(40, rel=1e-12) and shown["O"]["atpct"] == pytest.approx(60, rel=1e-12)
    # wt% で入れ直しても（画面の値をそのまま戻しても）原子比は変わらない
    w = {s: shown[s]["wt"] for s in ("Al", "O")}
    assert b.setLayerComposition(m, 0, ["Al", "O"], [w["Al"], w["O"]], "wt") == ""
    at2 = atoms(b, m)
    assert at2["O"].stoich / at2["Al"].stoich == pytest.approx(1.5, rel=1e-12)
    assert "at%" in b.setLayerComposition(m, 0, ["Al", "O"], [40, 0], "atpct")


@pytest.fixture
def tb(qapp, tmp_path, monkeypatch):
    import conftest
    b = conftest._build_backend(tmp_path, monkeypatch, atom_tutorial(), "")
    yield b
    b.run.shutdown(timeout=3)


def test_phase_density_from_literature_or_ask(tb):
    d = tb.phaseDensity("W")
    assert d["found"] and d["value"] > 19 and d["source"] != "" and d["error"] == ""
    c = tb.phaseDensity("C")                   # 炭素は相が多い：どの相の値かを出す
    assert c["found"] and c["phase"] != ""
    o = tb.phaseDensity("O")                   # 気体の元素は純物質の密度が無い → 聞く
    assert not o["found"] and o["value"] is None
    assert tb.phaseDensity("Xx2")["error"] != ""


def test_set_layer_volume_compound_phases(tb):
    b = tb
    m = b.create("material")
    assert b.setLayerVolume(m, 0, ["SiO2", "W"], ["80", "20"], ["2.65", "19.3"]) == ""
    mat = b.ws.materials[m].layers[0].material
    masses = {el: b._atomdata[el].natural_weight for el in ("Si", "O", "W")}
    phases = [{"Si": 1, "O": 2}, {"W": 1}]
    want = phases_to_atomic(phases, [formula_mass(p, masses) for p in phases], [80, 20], [2.65, 19.3])
    got = {a.symbol: a.stoich for a in mat.atoms}
    assert got == pytest.approx(want, rel=1e-12)
    assert mat.density == pytest.approx(0.8 * 2.65 + 0.2 * 19.3)
    assert "混合則" in mat.density_source
    assert atomic_to_phases(got, phases, [formula_mass(p, masses) for p in phases], [2.65, 19.3]) == \
        pytest.approx([80, 20], rel=1e-12)
    seed = b.volumeSeed(m, 0)                  # 開き直すと、入れた相とvol% に戻る（原子比 → vol% の逆の換算）
    assert [r["formula"] for r in seed] == ["SiO2", "W"]
    assert [r["vol"] for r in seed] == pytest.approx([80, 20], rel=1e-12)
    assert seed[0]["source"] == "手入力" or seed[0]["value"] == 2.65
    b.undo()
    assert b.ws.materials[m].layers[0].material.atoms == []


def test_set_layer_volume_remembers_asked_density(tb):
    b = tb
    m = b.create("material")
    assert not b.phaseDensity("WO3")["found"]           # 文献に無い相は聞く
    assert "密度" in b.setLayerVolume(m, 0, ["W", "WO3"], ["90", "10"], ["19.3", ""])
    assert b.setLayerVolume(m, 0, ["W", "WO3"], ["90", "10"], ["19.3", "7.16"]) == ""
    d2 = b.phaseDensity("WO3")                           # 入れた値を覚えて、次からは聞かない
    assert d2["found"] and d2["value"] == 7.16 and d2["source"] == "手入力"
    assert b.phaseDensity("W")["source"] != "手入力"     # 文献のある相は文献の値のまま
    assert b.setLayerVolume(m, 0, ["W", "W"], ["50", "50"], ["19.3", "19.3"]) != ""
    assert b.setLayerVolume(m, 0, ["W"], ["0"], ["19.3"]) != ""


def test_volume_seed_round_trips_alloy(tb):
    """純物質の密度がそろう元素の層（Fe-Cr）：最初の行は元素ごとのvol%。そのまま入れ直しても原子比は変わらない。"""
    b = tb
    m = b.create("material")
    assert b.setLayerComposition(m, 0, ["Fe", "Cr"], [0.8, 0.2], "at") == ""
    seed = b.volumeSeed(m, 0)
    assert [r["formula"] for r in seed] == ["Fe", "Cr"] and sum(r["vol"] for r in seed) == pytest.approx(100)
    before = {a.symbol: a.stoich for a in atoms(b, m).values()}
    assert b.setLayerVolume(m, 0, [r["formula"] for r in seed], [r["vol"] for r in seed], [r["value"] for r in seed]) == ""
    after = {a.symbol: a.stoich for a in atoms(b, m).values()}
    s = sum(before.values())
    assert after == pytest.approx({k: v / s for k, v in before.items()}, rel=1e-12)


def test_volume_seed_oxide_is_one_phase(tb):
    b = tb
    m = b.create("material")
    assert b.setLayerFormula(m, 0, "SiO2") == ""
    seed = b.volumeSeed(m, 0)
    assert len(seed) == 1 and seed[0]["formula"] == "SiO2" and seed[0]["vol"] == 100
    assert seed[0]["value"] == b.ws.materials[m].layers[0].material.density
    s2 = b.create("material")                 # SiC は Si と黒鉛の混ぜ物ではなく 1 つの相（文献に密度のある物質）
    assert b.setLayerFormula(s2, 0, "SiC") == ""
    assert [r["formula"] for r in b.volumeSeed(s2, 0)] == ["SiC"]


# ---- 画面 ----

def test_basis_segment_has_four_modes_and_at_percent_column(app_window):
    app = app_window
    b = app.backend
    b.select("material", mid_of(b, "SiO2"), "single")
    process()
    click_segment(app, find(app, "material.compMode"), "元素と比")
    seg = find(app, "material.basis")
    assert list(seg.property("model").toVariant()) == ["原子比", "wt%", "at%", "vol%"]
    click_segment(app, seg, "at%")
    process()
    assert find(app, "material.ratioHeader").property("text") == "at%"
    o = find(app, "atom.0.O.ratio")
    assert float(o.property("value")) == pytest.approx(66.67, abs=0.01)
    set_text(app, find(app, "atom.0.O.ratio"), "75")
    at = atoms(b, mid_of(b, "SiO2"))
    assert at["O"].stoich / at["Si"].stoich == pytest.approx(75 / 33.333333333333336, rel=1e-6)
    assert "原子の数の割合" in find(app, "material.basisNote").property("text")


def test_volume_mode_shows_phases_and_applies(app_window):
    app = app_window
    b = app.backend
    m = mid_of(b, "SiO2")
    b.select("material", m, "single")
    process()
    click_segment(app, find(app, "material.compMode"), "元素と比")
    click_segment(app, find(app, "material.basis"), "vol%")
    process(200)
    vm = find(app, "material.volume")
    assert vm.isVisible()
    assert find(app, "material.volume.row.0.formula").property("value") == "SiO2"
    assert find(app, "atom.0.Si.ratio").property("readOnly") is True
    click(app, find(app, "material.volume.add"))
    set_text(app, find(app, "material.volume.row.1.formula"), "Al2O3")
    process(100)
    src = find(app, "material.volume.row.1.source").property("text")
    assert "密度の出典" in src
    set_text(app, find(app, "material.volume.row.0.vol"), "70")
    set_text(app, find(app, "material.volume.row.1.vol"), "30")
    click(app, find(app, "material.volume.apply"))
    process(200)
    assert find(app, "material.volume.hint").property("text") == ""
    assert set(atoms(b, m)) == {"Si", "O", "Al"}
