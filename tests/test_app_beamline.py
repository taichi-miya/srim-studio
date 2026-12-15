"""ビームの 1 行入力（Backend.parseBeamLine・applyBeamLine）と価数の欄。原子データは ATOMDATA_mini（H・O・Al・Si・Y）。"""
import json

import pytest

from srim_studio.core.workspace import Workspace


@pytest.fixture
def bid(backend):
    b = backend.ws.beams[next(iter(backend.ws.beams))]
    assert (b.ion, b.energy_keV, b.angle_deg, b.charge) == ("Si", 3000.0, 0.0, None)
    return b.id


def state(b, bid):
    x = b.ws.beams[bid]
    return (x.ion, x.mass, x.mass_source, x.energy_keV, x.charge, x.angle_deg)


def test_apply_fills_every_field_in_one_undo_step(backend, bid):
    backend.edit("beam", [bid], "mass", "28.5")
    backend.edit("beam", [bid], "angle_deg", "7")
    before = state(backend, bid)
    assert backend.applyBeamLine(bid, "Al 1.5 MeV 2+ 45°") == ""
    assert state(backend, bid) == ("Al", None, "", 1500.0, 2, 45.0)       # 質量は既定（最多同位体）に戻る
    backend.undo()
    assert state(backend, bid) == before                                   # 1 回の元に戻すで全部戻る
    backend.redo()
    assert state(backend, bid) == ("Al", None, "", 1500.0, 2, 45.0)


def test_same_ion_keeps_chosen_mass_unless_mass_number_written(backend, bid):
    backend.ws.beams[bid].mass, backend.ws.beams[bid].mass_source = 27.98, "Audi 2003"
    p = backend.parseBeamLine(bid, "Si 5 MeV")
    assert "質量" not in p["text"]
    assert backend.applyBeamLine(bid, "Si 5 MeV") == ""
    assert state(backend, bid)[:4] == ("Si", 27.98, "Audi 2003", 5000.0)   # イオンの欄と同じ：同じイオンなら質量はそのまま
    assert "質量は既定に戻す" in backend.parseBeamLine(bid, "28Si 5 MeV")["text"]
    assert backend.applyBeamLine(bid, "28Si 5 MeV") == ""                  # 質量数を書けば既定（最多同位体）に
    assert state(backend, bid)[:3] == ("Si", None, "")


def test_apply_keeps_angle_and_same_ion_charge_when_not_written(backend, bid):
    backend.applyBeamLine(bid, "Si 3 MeV 3+ 10°")
    assert backend.applyBeamLine(bid, "Si 5 MeV") == ""
    assert state(backend, bid)[3:] == (5000.0, 3, 10.0)                    # 同じイオンなら価数・入射角は今のまま
    assert backend.applyBeamLine(bid, "Al 5 MeV") == ""
    assert state(backend, bid)[3:] == (5000.0, None, 10.0)                 # イオンが替われば価数は空に（角度は残す）


def test_apply_rejects_and_changes_nothing(backend, bid):
    before = state(backend, bid)
    n = len(backend._undo._undo)
    assert "単位がありません" in backend.applyBeamLine(bid, "Si 3")
    assert "Au はイオンに使えません" in backend.applyBeamLine(bid, "Au 10 MeV")   # この PC の原子データに無い
    assert "90° 未満" in backend.applyBeamLine(bid, "Si 3 MeV 95°")
    assert "質量数 29 の Si" in backend.applyBeamLine(bid, "29Si 3 MeV")
    assert "ビームが見つかりません" in backend.applyBeamLine("nope", "Si 3 MeV")
    assert state(backend, bid) == before
    assert len(backend._undo._undo) == n
    assert backend.applyBeamLine(bid, "Si 3 MeV") == ""                    # いまと同じなら元に戻す単位も増えない
    assert len(backend._undo._undo) == n


def test_default_isotope_mass_number_is_accepted(backend, bid):
    assert backend.applyBeamLine(bid, "28Si 2 MeV") == ""
    assert state(backend, bid)[:2] == ("Si", None)
    assert backend.applyBeamLine(bid, "H-1 1 MeV") == ""
    assert state(backend, bid)[:2] == ("H", None)


def test_preview_states(backend, bid):
    p = backend.parseBeamLine(bid, "")
    assert p["state"] == "empty" and "Si 3 MeV" in p["text"]
    p = backend.parseBeamLine(bid, "Si")
    assert p["state"] == "error" and "エネルギーがありません" in p["text"]
    p = backend.parseBeamLine(bid, "Al 1.5MeV 2+")
    assert p["state"] == "ok"
    assert p["text"] == "1.5 MeV Al・価数 2+・入射角 0°（今のまま）　Enter で入れる"
    assert (p["ion"], p["energyKeV"], p["charge"], p["angle"]) == ("Al", 1500.0, 2, 0.0)
    p = backend.parseBeamLine(bid, "Si 3 MeV")
    assert p["state"] == "same" and p["text"].endswith("いまと同じです")
    assert state(backend, bid) == ("Si", None, "", 3000.0, None, 0.0)      # プレビューは何も変えない


def test_preview_mentions_what_is_reset(backend, bid):
    backend.edit("beam", [bid], "mass", "28.5")
    backend.edit("beam", [bid], "charge", "3")
    p = backend.parseBeamLine(bid, "Al 2 MeV")
    assert "価数は空に" in p["text"] and "質量は既定に戻す" in p["text"]
    p = backend.parseBeamLine(bid, "Si 2 MeV")
    assert "価数 3+（今のまま）" in p["text"] and "質量" not in p["text"]


def test_charge_field_edit_and_validation(backend, bid):
    assert backend.edit("beam", [bid], "charge", "3+") == ""
    assert backend.ws.beams[bid].charge == 3
    assert backend.edit("beam", [bid], "charge", "２") == ""
    assert backend.ws.beams[bid].charge == 2
    backend.select("beam", bid, "single")
    assert backend.inspector["charge"] == 2
    assert "1 以上" in backend.edit("beam", [bid], "charge", "0")
    assert "1 以上" in backend.edit("beam", [bid], "charge", "1.5")
    assert backend.edit("beam", [bid], "charge", "") == ""
    assert backend.ws.beams[bid].charge is None


def test_charge_survives_save_duplicate_and_undo(backend, bid, tmp_path):
    backend.applyBeamLine(bid, "Si 3 MeV 3+")
    new = backend.duplicate("beam", [bid])
    assert backend.ws.beams[new[0]].charge == 3
    backend.ws.save()
    raw = json.loads(backend.ws.path.read_text(encoding="utf-8"))
    assert raw["beams"][bid]["charge"] == 3
    ws2 = Workspace(backend.ws.path)
    ws2.load()
    assert ws2.beams[bid].charge == 3


def test_old_workspace_without_charge_loads(backend, bid):
    backend.ws.save()
    raw = json.loads(backend.ws.path.read_text(encoding="utf-8"))
    for d in raw["beams"].values():
        d.pop("charge", None)
    backend.ws.path.write_text(json.dumps(raw), encoding="utf-8")
    ws2 = Workspace(backend.ws.path)
    ws2.load()
    assert ws2.beams[bid].charge is None


# ---- ビームの価数 → 分析の「照射の計画」の q の既定 ----------------------------------

@pytest.fixture
def linked(backend, bid, tmp_path, make_result_dir, qtbot):
    """合成の結果 1 件と、それを作ったことにした計算（ビーム bid）。"""
    from srim_studio.core.workspace import CalcObj, new_id
    b = backend
    d = make_result_dir(tmp_path / "out", "20240928_SiO2_Si_3MeV")
    with qtbot.waitSignal(b.resultsRefreshed, timeout=10_000):
        b.refreshResults()
    mid = next(m.id for m in b.ws.materials.values() if m.name == "SiO2")
    c = CalcObj(new_id("c"), mid, bid, state="done", result_dir=str(d))
    b.ws.calcs[c.id] = c
    rid = b.results.ids()[0]
    return b, rid


def plan_of(b, rid):
    b.select("result", rid, "single")
    a = b.analysis
    assert a.valid
    return a


def test_plan_charge_defaults_to_beam_charge(linked, bid):
    b, rid = linked
    a = plan_of(b, rid)
    assert a.plan["charge"] == "1" and a.plan["chargeNote"] == ""          # ビームに価数が無ければ今までどおり 1
    b.edit("beam", [bid], "charge", "3")
    a = plan_of(b, rid)
    assert a.plan["charge"] == "3" and a.plan["chargeNote"] == "ビームの価数（3+）"
    a.setPhi("1e16")
    a.setPlan("current_uA", "0.30")
    a.setPlan("area_cm2", "1")
    assert a.plan["charge"] == "3"                                         # ほかの欄を保存しても、既定のまま（ビームに付いていく）
    flux3 = a.planOut["flux"]
    assert flux3 and flux3.get("m")
    b.edit("beam", [bid], "charge", "4")
    a = plan_of(b, rid)
    assert a.plan["charge"] == "4" and a.plan["chargeNote"] == "ビームの価数（4+）"
    assert any(e["note"] == "q = 4" for e in a.flow["edges"])               # 計算の流れの q も同じ値
    assert a.planOut["flux"] != flux3                                      # 粒子束 I/(q·e·A) も q=4 で出し直す
    assert b.ws.analyses[rid]["plan"]["charge"] is None                    # 保存は「既定」のまま（値を写さない）


def test_plan_charge_override_and_back_to_default(linked, bid):
    b, rid = linked
    b.edit("beam", [bid], "charge", "3")
    a = plan_of(b, rid)
    assert a.setPlan("charge", "2") == ""
    assert a.plan["charge"] == "2" and a.plan["chargeNote"] == ""          # 自分で入れた値が優先
    b.edit("beam", [bid], "charge", "5")
    a = plan_of(b, rid)
    assert a.plan["charge"] == "2"
    assert a.setPlan("charge", "") == ""                                   # 空にすると既定（ビームの価数）へ
    assert a.plan["charge"] == "5" and a.plan["chargeNote"] == "ビームの価数（5+）"
    assert "1 以上" in a.setPlan("charge", "0")
    assert a.plan["charge"] == "5"


def test_plan_charge_ignores_beam_with_other_ion(linked, bid):
    b, rid = linked
    b.applyBeamLine(bid, "Al 3 MeV 3+")                                    # 計算のあとでイオンを替えたビーム
    a = plan_of(b, rid)
    assert a.plan["charge"] == "1" and a.plan["chargeNote"] == ""


def test_old_saved_plan_charge_is_kept(linked, bid):
    b, rid = linked
    b.edit("beam", [bid], "charge", "3")
    b.ws.analyses[rid] = {"plan": {"charge": 2, "area_cm2": 1.0}}           # 前の版で保存した q
    a = plan_of(b, rid)
    assert a.plan["charge"] == "2" and a.plan["chargeNote"] == ""
