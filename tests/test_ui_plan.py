"""照射の計画：既定は「目標 dpa から」、目標の深さの範囲を選ぶ、必要な時間、計算の画面からの入口。"""
import math

import pytest
from test_ui_calc import scroll_to, three_estimated, three_calcs_selected, runners, primary  # noqa: F401
from test_ui_result import one_result  # noqa: F401
from test_ui_shell import app_window, click, find, no_qt_messages, open_app, process, set_text, text_of  # noqa: F401

from srim_studio.core.experiment import Plan, format_duration_ja, plan_outputs


def test_default_mode_is_target_dpa_and_section_on_top(one_result):
    app = one_result
    a = app.backend.analysis
    assert a.plan["mode"] == "dpa"
    seg = find(app, "plan.mode")
    assert list(seg.property("model").toVariant())[0] == "目標 dpa から" and seg.property("currentIndex") == 0
    sec = find(app, "analysis.planSection")
    assert sec.property("expanded") and sec.y() < find(app, "analysis.regionsSection").y()
    assert find(app, "plan.target_dpa").isVisible()
    assert a.planOut["regionId"] == next(
        r["id"] for r in a.regions if r["representative"])                     # 既定は代表の範囲


def test_choose_region_shows_on_plot(one_result):
    app = one_result
    a = app.backend.analysis
    click(app, find(app, "plan.region.peak"))
    assert a.planOut["regionId"] == "peak" and a.selectedRegion == "peak" and a.plan["region"] == "peak"
    assert a.planOut["regionName"] != ""
    app.backend.undo()
    assert a.plan["region"] == ""


def test_target_dpa_gives_time_like_phi_mode(one_result):
    """Φ = 1e16 のときのプラトーの平均 dpa を目標にすると、Φ から決めたときと同じ 4 時間 27 分になる。"""
    app = one_result
    a = app.backend.analysis
    for k, v in (("current_uA", "0.20"), ("charge", "2"), ("area_cm2", "1")):
        set_text(app, find(app, f"plan.{k}"), v)
    a.setPhi("1e16")
    a.setPlanMode("dpa")
    raw = a._v["_raw"]
    rid = a.planOut["regionId"]
    target = raw["stats"][rid]["dpa"]
    set_text(app, find(app, "plan.target_dpa"), repr(target))
    assert a.planOut["timeText"] == "4 時間 27 分"
    assert text_of(find(app, "planOut.time.value")) == "4 時間 27 分"
    assert a.phiParts == {"m": "1.0", "e": "16"}
    # core の plan_outputs と同じ値
    per = raw["stats"][rid]["dpa"] / 1e16
    out = plan_outputs(Plan(0.20, 2, 1.0, "dpa", None, target), None, 3000.0, per, raw["rules"])
    assert out["time_text"] == "4 時間 27 分" and math.isclose(out["phi"], 1e16, rel_tol=1e-9)
    assert format_duration_ja(out["time_s"]) == a.planOut["timeText"]
    assert "目標 dpa" in text_of(find(app, "planOut.phi.how"))


def test_region_changes_required_phi(one_result):
    a = one_result.backend.analysis
    a.setPlan("current_uA", "0.2")
    a.setPlan("target_dpa", "0.5")
    phi_plateau = a.planOut["phi"]
    a.setPlanRegion("peak")
    assert a.planOut["phi"] != phi_plateau                 # ピークの平均 dpa は大きいので、必要な Φ は小さい
    assert a.setPlanRegion("nope") != ""


def test_show_flow_link_opens_flow(one_result):
    app = one_result
    scroll_to(app, find(app, "plan.showFlow"))
    click(app, find(app, "plan.showFlow"))
    process(400)
    assert find(app, "analysis.flowSection").property("expanded")


def test_calc_screen_opens_irradiation_plan(three_estimated, qtbot):
    app = three_estimated
    b = app.backend
    click(app, find(app, "calc.primary"))
    qtbot.waitUntil(lambda: primary(app) == "結果を見る", timeout=10_000)
    btn = find(app, "calc.planIrradiation")
    assert btn.isVisible() and btn.property("text") == "照射時間を見積もる"
    click(app, btn)
    assert b.currentKind == "result" and b.analysis.plan["mode"] == "dpa"
    assert find(app, "analysis.planSection").property("expanded")
