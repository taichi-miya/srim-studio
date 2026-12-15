"""ディグレーダーの画面（R34）：2 ビームの名前の横の「ディグレーダー」・編集の表・リング（実際の並び）・割合の帯・模式図・結果の重ね描き。"""
import math

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from test_app_degrader import DegFakeRunner
from test_ui_shell import app_window, click, find, find_all, key, no_qt_messages, open_app, process, set_text  # noqa: F401

from srim_studio.app.qmlcheck import missing_glyphs


def beam_with_kasada(b):
    bid = next(iter(b.ws.beams))
    did = b.degraders.createFromPreset("kasada-18")
    assert b.degraders.attach(bid, did) == ""
    b.goToBeams()
    b.select("beam", bid, "single")
    process(120)
    return bid, did


def jsv(x):
    return x.toVariant() if hasattr(x, "toVariant") else x


def shown(app, name):
    return [it for it in find_all(app, name) if it.isVisible()]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_beam_step_with_degrader_loads_clean(app_window, qml_env, theme):
    b = app_window.backend
    b.themeMode = theme
    bid, did = beam_with_kasada(b)
    assert find(app_window, "beam.useDegrader").property("checked") is True
    assert find(app_window, "beam.degraderEditor").isVisible()
    assert len(shown(app_window, "degrader.row.4")) == 1
    assert find(app_window, "fractionBar.duty").property("text") == "5/6"
    # 割合で定義したとき・遮蔽に厚さを入れたとき（判定の文に書体に無い字が出ないこと）
    b.degraders.setEntry(did, 4, "thickness_um", 50)
    process(80)
    assert qml_env.messages == [] and missing_glyphs(app_window.root) == []
    b.degraders.setMode(did, "fractions")
    process(80)
    assert qml_env.messages == [] and missing_glyphs(app_window.root) == []


def tall(app, h=2300):
    app.win.resize(1440, h)
    process(150)


def ring_point(app, slot0, frac=0.5):
    """リングのスロット slot0（0 始まり）の真ん中の、窓の中の位置。"""
    ring = find(app, "degrader.ring")
    n = len(jsv(ring.property("ring")))
    cx, cy = ring.width() / 2, ring.height() / 2
    r_out = ring.property("rOut")
    r_in = ring.property("rIn")
    rr = r_in + (r_out - r_in) * frac
    a = -math.pi / 2 + slot0 * 2 * math.pi / n
    return ring.mapToScene(QPointF(cx + rr * math.cos(a), cy + rr * math.sin(a))).toPoint()


def test_ring_is_clockwise_from_twelve_and_paints_slots(app_window):
    b = app_window.backend
    tall(app_window)
    bid, did = beam_with_kasada(b)
    # 12 時 ＝ スロット 1（Al 5 µm）、80° 時計回り ＝ スロット 5（Ta 遮蔽）、260° ＝ スロット 14（Ta）、280° ＝ 15（穴）
    for slot0, name in ((0, "Al 5 µm"), (4, "厚い Ta 遮蔽"), (13, "厚い Ta 遮蔽"), (14, "穴"), (17, "厚い Ta 遮蔽")):
        QTest.mouseMove(app_window.win, ring_point(app_window, slot0))
        process(40)
        assert find(app_window, "degraderRingHover").property("text") == b.degraders.detail(did)["ring"][slot0]["name"]
        assert b.degraders.detail(did)["ring"][slot0]["name"] == name or name.endswith("遮蔽")
    # 穴（表の 1 行目、既定で選ばれている）をスロット 5 に置く：押すだけ
    QTest.mouseClick(app_window.win, Qt.LeftButton, Qt.NoModifier, ring_point(app_window, 4))
    process()
    assert b.ws.degraders[did].slot_map[4] == 0
    # Al 6 µm（行 3）を選んで、スロット 1〜3 を引きずって置く
    click(app_window, find(app_window, "degrader.paint.3"))
    p0, p2 = ring_point(app_window, 0), ring_point(app_window, 2)
    QTest.mousePress(app_window.win, Qt.LeftButton, Qt.NoModifier, p0)
    for k in (0.3, 0.6, 1.0):
        QTest.mouseMove(app_window.win, QPointF(p0.x() + (p2.x() - p0.x()) * k, p0.y() + (p2.y() - p0.y()) * k).toPoint())
        process(20)
    QTest.mouseRelease(app_window.win, Qt.LeftButton, Qt.NoModifier, p2)
    process()
    assert b.ws.degraders[did].slot_map[:3] == [3, 3, 3]
    b.undo()
    assert b.ws.degraders[did].slot_map[:3] == [1, 1, 1]          # 1 回の引きずり ＝ 1 回の元に戻す
    # 未割り当てに戻す
    click(app_window, find(app_window, "degrader.paint.-1"))
    QTest.mouseClick(app_window.win, Qt.LeftButton, Qt.NoModifier, ring_point(app_window, 9))
    process()
    assert b.ws.degraders[did].slot_map[9] is None
    assert "未割り当て 1 個" in find(app_window, "degrader.slotCounts").property("text")
    assert shown(app_window, "degrader.error")


def test_edit_table_in_slot_mode(app_window):
    b = app_window.backend
    tall(app_window)
    bid, did = beam_with_kasada(b)
    set_text(app_window, find(app_window, "degrader.thickness.1"), "4.5")
    assert b.ws.degraders[did].entries[1].thickness_um == 4.5
    set_text(app_window, find(app_window, "degrader.nSlots"), "20")
    assert b.ws.degraders[did].n_slots == 20 and b.ws.degraders[did].slot_map[18:] == [None, None]
    click(app_window, find(app_window, "degrader.addFoil"))
    assert len(b.ws.degraders[did].entries) == 6
    # 材料を選ぶ：化学式で
    click(app_window, find(app_window, "degrader.material.5"))
    assert find(app_window, "degrader.picker").isVisible()
    set_text(app_window, find(app_window, "degrader.formula"), "SiO2")
    assert b.ws.degraders[did].entries[5].material.formula == "SiO2" and not find(app_window, "degrader.picker").isVisible()
    # 材料の一覧から（この作業の材料）
    click(app_window, find(app_window, "degrader.material.5"))
    mid = next(m.id for m in b.ws.materials.values() if m.name == "Al2O3")
    click(app_window, find(app_window, "degrader.choice." + mid))
    assert b.ws.degraders[did].entries[5].material.name == "Al2O3"
    set_text(app_window, find(app_window, "degrader.thickness.5"), "2")
    # 数で置き直す（種類の順にまとめる）
    set_text(app_window, find(app_window, "degrader.amount.5"), "2")
    assert b.ws.degraders[did].counts()[5] == 2
    assert "並べ直しました" in find(app_window, "degrader.lastError").property("text")
    # 遮蔽はビームを止める物（「十分厚い（本人確認）」のトグルは無い。厚さが無くても注意を出さない）
    assert find_all(app_window, "degrader.declared.4") == []
    assert find(app_window, "degrader.check.4").property("text") == "ビームを止める"
    assert not any("遮蔽" in w for w in b.degraders.detail(did)["warnings"])
    # 行を消す（その欄にフォーカスがあっても警告を出さない）
    find(app_window, "degrader.thickness.5").forceActiveFocus()
    click(app_window, find(app_window, "degrader.remove.5"))
    assert len(b.ws.degraders[did].entries) == 5
    # 種別を変える
    from test_ui_material import click_segment
    click_segment(app_window, find(app_window, "degrader.kind.0"), "遮蔽")
    assert b.ws.degraders[did].entries[0].kind == "shield"


def test_edit_in_fraction_mode_and_convert_back(app_window):
    b = app_window.backend
    tall(app_window)
    bid, did = beam_with_kasada(b)
    from test_ui_material import click_segment
    click_segment(app_window, find(app_window, "degrader.mode"), "割合で")
    assert b.ws.degraders[did].mode == "fractions"
    assert not shown(app_window, "degrader.ring") and find(app_window, "degrader.bar").isVisible()
    set_text(app_window, find(app_window, "degrader.amount.0"), "30")
    assert b.ws.degraders[did].entries[0].percent == 30
    assert shown(app_window, "degrader.notices")
    click_segment(app_window, find(app_window, "degrader.mode"), "スロットで")
    assert find(app_window, "degrader.convert").isVisible() and b.ws.degraders[did].mode == "fractions"
    set_text(app_window, find(app_window, "degrader.convN"), "10")
    assert find(app_window, "degrader.convTable").isVisible()
    click(app_window, find(app_window, "degrader.convApply"))
    d = b.ws.degraders[did]
    assert d.mode == "slots" and d.n_slots == 10 and find(app_window, "degrader.ring").isVisible()


def test_toggle_attach_detach_and_schematic_wheel(app_window):
    b = app_window.backend
    tall(app_window)
    bid = next(iter(b.ws.beams))
    b.select("material", next(iter(b.ws.materials)), "single")
    b.goToBeams()
    b.select("beam", bid, "single")
    process(100)
    assert not find(app_window, "beam.degraderEditor").isVisible()
    assert len(jsv(find(app_window, "schematicScene").property("wheel"))) == 0
    click(app_window, find(app_window, "beam.useDegrader"))      # 1 つも無ければ笠田研のプリセットから作って付ける
    did = b.ws.beams[bid].degrader_id
    assert did and b.ws.degraders[did].preset_id == "kasada-18"
    assert find(app_window, "beam.degraderEditor").isVisible()
    assert len(jsv(find(app_window, "schematicScene").property("wheel"))) == 18
    assert "ホイール" in find(app_window, "schematicCaption").property("text")
    click(app_window, find(app_window, "beam.degraderNewFractions"))
    assert b.ws.beams[bid].degrader_id != did and len(b.ws.degraders) == 2
    click(app_window, find(app_window, "beam.degrader." + did))
    assert b.ws.beams[bid].degrader_id == did
    click(app_window, find(app_window, "beam.useDegrader"))
    assert b.ws.beams[bid].degrader_id == "" and not find(app_window, "beam.degraderEditor").isVisible()


def test_calc_step_shows_plan_and_runs_through_degraders(app_window, qtbot):
    b = app_window.backend
    b._runner_factory = DegFakeRunner
    bid, did = beam_with_kasada(b)
    cid = b.createCalcs([next(iter(b.ws.materials))], [bid])[0]
    b.step = 2
    b.select("calc", cid, "single")
    process(150)
    assert find(app_window, "degraderPlan").isVisible()
    assert len(jsv(find(app_window, "degraderPlan.table").property("rows"))) == 4
    prim = find(app_window, "calc.primary")
    assert prim.property("text") == "ディグレーダーの計算を実行"
    with qtbot.waitSignal(b.degraders.runFinished, timeout=20000):
        click(app_window, prim)
    assert b.ws.calcs[cid].state == "done"


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_analysis_shows_types_with_combined(app_window, qtbot, qml_env, theme):
    b = app_window.backend
    b.themeMode = theme
    b._runner_factory = DegFakeRunner
    tall(app_window, 1800)
    bid, did = beam_with_kasada(b)
    cid = b.createCalcs([next(iter(b.ws.materials))], [bid])[0]
    with qtbot.waitSignal(b.degraders.runFinished, timeout=20000):
        b.degraders.start(cid)
    from pathlib import Path
    rid = {Path(r.path).name: r.id for r in b._results.values()}
    b.mode = "analysis"
    b.openResult(rid["combined"], 0)
    b.analysis.setPhi("1e16")
    process(200)
    panel = find(app_window, "analysis.degrader")
    assert panel.isVisible()
    assert len(jsv(find(app_window, "analysis.degrader.dpa").property("series"))) == 5
    assert len(jsv(find(app_window, "analysis.degrader.at").property("series"))) == 5
    assert len(jsv(find(app_window, "analysis.degrader.table").property("rows"))) == 4
    assert "5/6" in find(app_window, "planOut.duty").property("text")
    assert not [x for x in b.seq.looseResults if "type_" in x["id"]]        # 種類ごとは合成の画面から開く
    click(app_window, find(app_window, "analysis.degrader.open.foil1"))
    assert list(b.selection) == [rid["type_foil1"]]
    assert qml_env.messages == [] and missing_glyphs(app_window.root) == []


def test_texts_from_checks_plans_and_unset_phi_have_glyphs(app_window, qtbot, qml_env):
    """画面に出るまで描かれない文言（SR Module の判定・失敗・深さの範囲の注意・Φ 未入力の図）も書体にある字だけ。"""
    import json
    from pathlib import Path
    b = app_window.backend
    tall(app_window)
    b._runner_factory = DegFakeRunner
    bid, did = beam_with_kasada(b)
    b.degraders.setEntry(did, 4, "thickness_um", 2)
    names = [e["name"] for e in b.degraders.detail(did)["entries"]]
    dg = b.degraders
    dg._checks[bid] = {"state": "done", "error": "", "foils": [
        {"label": names[1], "thickness_um": 5.0, "energy_out_keV": 1774.0, "range_um": 11.0},
        {"label": names[2], "thickness_um": 5.5, "energy_out_keV": 0.0, "range_um": 11.0}],
        "shields": [{"label": names[4], "thickness_um": 2.0, "range_um": 5.0, "straggle_um": 0.3, "stops": False}]}
    dg.checksChanged.emit()
    process(100)
    assert find(app_window, "degrader.check.4").property("text").startswith("止まらない恐れ（飛程＋3σ")
    assert find(app_window, "degrader.check.1").property("text") == "抜けて約 1.77 MeV"
    assert missing_glyphs(app_window.root) == []
    dg._checks[bid]["shields"][0].update(stops=True, thickness_um=50.0)
    dg.checksChanged.emit()
    process(80)
    assert find(app_window, "degrader.check.4").property("text").startswith("止まる（飛程＋3σ")
    dg._checks[bid] = {"state": "failed", "error": "SR Module が見つかりません", "foils": [], "shields": []}
    dg.checksChanged.emit()
    process(80)
    assert "確かめられませんでした" in find(app_window, "degrader.checkState").property("text")
    assert missing_glyphs(app_window.root) == []
    # 3 計算：深さの範囲の注意（「0〜17.24 µm」など）
    cid = b.createCalcs([next(iter(b.ws.materials))], [bid])[0]
    b.step = 2
    b.select("calc", cid, "single")
    process(150)
    assert find(app_window, "degraderPlan").isVisible()
    assert missing_glyphs(app_window.root) == []
    # 分析：Φ 未入力（× 10 の冪の軸）と、計算した遮蔽の判定の 1 行
    with qtbot.waitSignal(b.degraders.runFinished, timeout=20000):
        b.degraders.start(cid)
    rid = {Path(r.path).name: r.id for r in b._results.values()}
    bundle = Path(b._results[rid["combined"]].path).parent
    summ = json.loads((bundle / "degrader.json").read_text(encoding="utf-8"))
    summ["shield_checks"] = [{"label": names[4], "thickness_um": 2.0, "range_um": 5.0, "straggle_um": 0.3, "stops": False}]
    (bundle / "degrader.json").write_text(json.dumps(summ, ensure_ascii=False), encoding="utf-8")
    b.mode = "analysis"
    b.openResult(rid["combined"], 0)
    process(250)
    assert find(app_window, "analysis.degrader").isVisible()
    assert not b.degraders.breakdown(rid["combined"])["hasPhi"]
    assert "止まらない恐れ" in b.degraders.breakdown(rid["combined"])["shields"][0]["text"]
    assert missing_glyphs(app_window.root) == []
    assert qml_env.messages == []


def test_ring_keyboard_and_detach_from_beam(app_window):
    b = app_window.backend
    tall(app_window)
    bid, did = beam_with_kasada(b)
    ring = find(app_window, "degrader.ring")
    ring.forceActiveFocus()
    process()
    for _ in range(4):                                   # スロット 1 → 5（時計回りに 4 つ）
        key(app_window, Qt.Key_Right)
    assert ring.property("cursor") == 4
    assert find(app_window, "degraderRingHover").property("text") == b.degraders.detail(did)["ring"][4]["name"]
    key(app_window, Qt.Key_Return)                       # 選んでいる種類（穴）を置く
    assert b.ws.degraders[did].slot_map[4] == 0
    key(app_window, Qt.Key_Left)
    key(app_window, Qt.Key_Left)
    key(app_window, Qt.Key_Space)
    assert ring.property("cursor") == 2 and b.ws.degraders[did].slot_map[2] == 0
    click(app_window, find(app_window, "degrader.detach"))
    assert b.ws.beams[bid].degrader_id == "" and did in b.ws.degraders
    assert not find(app_window, "beam.degraderEditor").isVisible()
    assert find(app_window, "beam.useDegrader").property("checked") is False
    b.undo()
    process()
    assert b.ws.beams[bid].degrader_id == did and find(app_window, "beam.degraderEditor").isVisible()
