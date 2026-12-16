"""結果の画面（ResultView・AnalysisView・CompareView と各インスペクター）。Backend は FakeRunner につないだもの、結果は合成データ。"""
import pytest
from PySide6.QtCore import QMetaObject, QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from test_ui_calc import scroll_to, texts
from test_ui_material import click_segment, settle
from test_ui_shell import app_window, click, find, find_all, key, no_qt_messages, open_app, process, set_text, text_of, theme  # noqa: F401

from srim_studio.app.qmlcheck import missing_glyphs, walk

NAMES = ["20240928_SiO2_Si_3MeV", "20240929_SiO2_Si_3MeV"]


def _load(app, tmp_path, make_result_dir, qtbot, names):
    b = app.backend
    for n in names:
        make_result_dir(tmp_path / "out", n)
    with qtbot.waitSignal(b.resultsRefreshed, timeout=10_000):
        b.refreshResults()
    b.currentKind = "result"
    ids = b.results.ids()
    b.select("result", ids[0], "single")
    for i in ids[1:]:
        b.select("result", i, "toggle")
    process(100)
    return ids


@pytest.fixture
def one_result(app_window, tmp_path, make_result_dir, qtbot):
    _load(app_window, tmp_path, make_result_dir, qtbot, NAMES[:1])
    assert app_window.backend.analysis.valid
    return app_window


@pytest.fixture
def one_result_phi(one_result):
    one_result.backend.analysis.setPhi("1e16")
    process(100)
    return one_result


@pytest.fixture
def one_result_plan(one_result_phi):
    a = one_result_phi.backend.analysis
    a.setPlan("current_uA", "0.20")
    a.setPlan("charge", "2")
    a.setPlan("area_cm2", "1")
    process(100)
    return one_result_phi


@pytest.fixture
def two_results(app_window, tmp_path, make_result_dir, qtbot):
    ids = _load(app_window, tmp_path, make_result_dir, qtbot, NAMES)
    assert app_window.backend.compare.valid
    app_window.ids = ids
    return app_window


def sci_of(item):
    return (item.property("mantissa"), item.property("exponent"))


def hint_of(item):
    return item.property("hint")


def region_row(app, id_):
    return next(r for r in app.backend.analysis.regions if r["id"] == id_)


def hover(app, item):
    p = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
    QTest.mouseMove(app.win, QPoint(p.x() - 30, p.y() - 30))
    process(30)
    QTest.mouseMove(app.win, p)
    process(60)


def plot_point(plot, um):
    x = plot.property("leftPad") + plot.property("plotW") * um / plot.property("xMax")
    y = plot.property("topPad") + plot.property("plotH") / 2
    return plot.mapToScene(QPointF(x, y)).toPoint()


def drag(app, start, end, release=True):
    QTest.mousePress(app.win, Qt.LeftButton, Qt.NoModifier, start)
    for i in range(1, 7):
        QTest.mouseMove(app.win, QPoint(start.x() + (end.x() - start.x()) * i // 6, start.y()))
        process(5)
    if release:
        QTest.mouseRelease(app.win, Qt.LeftButton, Qt.NoModifier, end)
        process(30)


def view_text(app):
    return texts(find(app, "resultView"))


def inspector_text(app):
    return texts(find(app, "inspector"))


# ---- 分析 ----
def test_analysis_phi_and_header(one_result):
    app = one_result
    assert sci_of(find(app, "analysis.repDpa")) == ("—", "")
    assert "照射量を入れてください" in view_text(app)
    set_text(app, find(app, "analysis.phi"), "1e16")
    assert sci_of(find(app, "analysis.repDpa")) != ("—", "")
    assert find(app, "analysis.calcLabel").property("text") == "K-P quick" and find(app, "analysis.calcLabel").isVisible()
    set_text(app, find(app, "analysis.phi"), "0")
    assert "0 より大きい" in hint_of(find(app, "analysis.phi"))
    # 直前の有効な Φ は残る
    assert sci_of(find(app, "analysis.repDpa")) != ("—", "")


def test_two_stacked_plots_share_x_axis(one_result_phi):
    app = one_result_phi
    dpa, at = find(app, "analysis.dpaPlot"), find(app, "analysis.atPlot")
    assert dpa.property("showXLabels") is False and at.property("showXLabels") is True
    assert dpa.mapToScene(QPointF(0, 0)).x() == at.mapToScene(QPointF(0, 0)).x() and dpa.width() == at.width()
    assert dpa.mapToScene(QPointF(0, 0)).y() < at.mapToScene(QPointF(0, 0)).y()
    assert "母材の原子に対する at.%" in view_text(app)


def test_drag_band_updates_list_and_undo(one_result_phi):
    app = one_result_phi
    a = app.backend.analysis
    plot = find(app, "analysis.dpaPlot")
    assert a.selectedRegion == "plateau" and not region_row(app, "plateau")["manual"]
    assert not find(app, "region.plateau.reset").isVisible()
    to0 = region_row(app, "plateau")["toUm"]
    drag(app, plot_point(plot, to0), plot_point(plot, 0.5))
    row = region_row(app, "plateau")
    assert row["manual"] and row["toUm"] == pytest.approx(0.5, abs=0.06)
    assert find(app, "region.plateau.reset").isVisible()
    key(app, "Ctrl+Z")
    assert not region_row(app, "plateau")["manual"]
    assert not find(app, "region.plateau.reset").isVisible()


def test_drag_shows_live_multiplier_and_esc_cancels(one_result_phi):
    app = one_result_phi
    a = app.backend.analysis
    plot = find(app, "analysis.dpaPlot")
    saved = region_row(app, "plateau")
    start = plot_point(plot, saved["toUm"])
    mult = find(app, "analysis.edgeRatio")
    assert mult.isVisible() and "表面の" in text_of(mult) and "倍" in text_of(mult)
    shown0 = text_of(mult)
    drag(app, start, plot_point(plot, 2.0), release=False)       # 途中（まだ離さない）
    live = region_row(app, "plateau")
    assert live["manual"] and live["toUm"] > saved["toUm"]      # 見た目だけ動いている
    assert live["edgeRatio"] != pytest.approx(saved["edgeRatio"])
    assert text_of(mult) != shown0 and f"{live['edgeRatio']:.2f}" in text_of(mult)
    assert f"{live['edgeRatio']:.2f}" in text_of(find(app, "region.plateau.ratio"))
    assert app.backend.ws.analyses[a.resultId]["regions"] == []       # まだ保存していない
    key(app, Qt.Key_Escape)
    QTest.mouseRelease(app.win, Qt.LeftButton, Qt.NoModifier, plot_point(plot, 2.0))
    process(60)
    back = region_row(app, "plateau")
    assert not back["manual"] and back["toUm"] == pytest.approx(saved["toUm"])
    assert text_of(mult) == shown0
    assert "最初の" in view_text(app) + inspector_text(app)          # 「表面」の意味の注


def test_row_click_selects_and_representative(one_result_phi):
    app = one_result_phi
    a = app.backend.analysis
    click(app, find(app, "region.damage_layer"))
    assert a.selectedRegion == "damage_layer"
    click(app, find(app, "region.damage_layer.rep"))
    assert region_row(app, "damage_layer")["representative"]
    assert not region_row(app, "plateau")["representative"]


def test_add_and_remove_custom_region(one_result_phi):
    app = one_result_phi
    scroll_to(app, find(app, "analysis.addRegion"))        # 照射の計画が上にあるので、範囲の節まで送る
    click(app, find(app, "analysis.addRegion"))
    ids = [r["id"] for r in app.backend.analysis.regions]
    cid = next(i for i in ids if i.startswith("custom"))
    assert find(app, f"region.{cid}.remove").isVisible()
    assert not find_all(app, "region.plateau.remove") or not find(app, "region.plateau.remove").isVisible()
    scroll_to(app, find(app, f"region.{cid}.remove"))
    click(app, find(app, f"region.{cid}.remove"))
    assert cid not in [r["id"] for r in app.backend.analysis.regions]


def test_how_link_opens_flow(one_result_phi):
    app = one_result_phi
    assert not find(app, "analysis.flowSection").property("expanded")
    click(app, find(app, "analysis.howLink"))
    assert find(app, "analysis.flowSection").property("expanded")
    settle(app)
    assert find(app, "flow.dpa").isVisible()


def test_flow_nodes_and_equation(one_result_plan):
    app = one_result_plan
    open_flow(app)
    flow = app.backend.analysis.flow
    for n in flow["nodes"]:
        node = find(app, f"flow.{n['id']}")
        assert node.property("mantissa") == (n["mantissa"] if n["exponent"] else "")
    assert find(app, "flow.dpa").property("kind") == "result"
    assert find(app, "flow.phi").property("kind") == "input"
    eq = find(app, "flow.equation")
    assert eq.isVisible() and eq.property("partCount") == len(flow["equation"])


def open_flow(app):
    sec = find(app, "analysis.flowSection")
    if not sec.property("expanded"):
        QMetaObject.invokeMethod(sec, "_toggle")
    settle(app)


def test_hover_output_highlights_node(one_result_plan):
    app = one_result_plan
    a = app.backend.analysis
    scroll_to(app, find(app, "planOut.flux"))
    hover(app, find(app, "planOut.flux"))
    assert a.hoverOutput == "flux"
    assert find(app, "flow.flux").property("highlighted")
    hover(app, find(app, "plan.mode"))
    assert a.hoverOutput == "" and not find(app, "flow.flux").property("highlighted")


def test_plan_outputs_and_power_tone(one_result_plan):
    app = one_result_plan
    assert not find(app, "planOut.power.verdict").isVisible()        # 既定：目安は無し（値だけ出して、比べない）
    assert app.backend.setSetting("power_warn", "-1") != []
    assert app.backend.setSetting("power_warn", "1") == []            # 設定で目安を入れたときだけ比べる
    process(100)
    assert "目安 1 未満" in text_of(find(app, "planOut.power.verdict"))
    app.backend.analysis.setPlan("current_uA", "50")
    process(100)
    v = find(app, "planOut.power.verdict")
    assert "目安 1 W/cm² を超えています" in text_of(v)
    assert v.property("color") == theme(app).property("danger")
    assert app.backend.setSetting("power_warn", "") == []             # 空に戻すと、また比べない
    process(100)
    assert not find(app, "planOut.power.verdict").isVisible()
    from srim_studio.core.config import load_config
    assert load_config().power_warn_W_cm2 is None


def test_plan_mode_time_and_fields(one_result_plan):
    app = one_result_plan
    seg = find(app, "plan.mode")
    scroll_to(app, seg)
    click_segment(app, seg, "時間から")
    assert app.backend.analysis.plan["mode"] == "time"
    set_text(app, find(app, "plan.current_uA"), "0.5")
    assert app.backend.analysis.plan["current_uA"] == "0.5"
    set_text(app, find(app, "plan.charge"), "3")
    assert app.backend.analysis.plan["charge"] == "3"
    click_segment(app, seg, "Φ から")
    assert app.backend.analysis.plan["mode"] == "phi"


def test_provisional_tags(one_result):   # 調査で出典のある k は「仮」なし、根拠のない 1 % は「仮」
    app = one_result
    assert find(app, "rule.damage_edge_fraction.tag").isVisible()
    assert not find(app, "rule.indent_plastic_factor.tag").isVisible()
    assert find(app, "rule.damage_edge_fraction.tag").property("text") == "仮の既定値"
    set_text(app, find(app, "rule.damage_edge_fraction"), "0.02")
    assert any(r["key"] == "damage_edge_fraction" and r["value"] == 0.02 for r in app.backend.analysis.rules)


def test_rule_edit_with_bad_value_shows_reason(one_result):
    app = one_result
    set_text(app, find(app, "rule.damage_edge_fraction"), "5")
    assert "1 より小さい" in hint_of(find(app, "rule.damage_edge_fraction"))


def test_nanoindentation_shows_t_definition_and_hmax(one_result_phi):
    app = one_result_phi
    ind = app.backend.analysis.indent
    sec = find(app, "analysis.indentSection")
    assert sec.property("expanded")
    t = text_of(find(app, "indent.tLabel"))
    assert t == ind["tLabel"] and "ピーク" in t
    assert find(app, "indent.hMax").property("value") == f"{ind['hMaxNm']:.0f}"
    assert "100" in inspector_text(app) and "表示だけ" in inspector_text(app)
    assert find(app, "indent.plasticDpa").isVisible() and "単純平均" in inspector_text(app)
    # t の決め方を変えると h_max が変わることが、並びでわかる
    before = ind["hMaxNm"]
    scroll_to(app, find(app, "rule.damage_edge_mode"))
    click_segment(app, find(app, "rule.damage_edge_mode"), "ピークの深さ")
    assert app.backend.analysis.indent["hMaxNm"] != pytest.approx(before)
    assert text_of(find(app, "indent.tLabel")) == app.backend.analysis.indent["tLabel"]


def _nm_text(v):
    return f"{v:.0f}" if v >= 100 else f"{v:.1f}"


def test_pie_two_limit_lines_with_sources(one_result_phi, qml_env):
    """本人の決定（2026-12-15・案 C）：押し込みの塑性域を選ぶと、図に上限の線が 2 本（既定の t/5 は実線、Geng 2024 の
    R ＝ 3a の換算 t/8.4 は破線）。名前に式・値・短い出典、ⓘ で出典の全文。ほかの範囲では出さない。"""
    app = one_result_phi
    a = app.backend.analysis
    lim = find(app, "analysis.indentLimits")
    assert not lim.isVisible()
    a.selectRegion("indent")
    process(150)
    assert lim.isVisible()
    plot, ind = find(app, "analysis.dpaPlot"), a.indent
    prim, strict = find(app, "analysis.limit.primary"), find(app, "analysis.limit.strict")
    for item, nm in ((prim, ind["hMaxNm"]), (strict, ind["strictNm"])):
        x = plot.property("leftPad") + round(plot.property("plotW") * nm / 1000 / plot.property("xMax"))
        assert item.isVisible() and abs(item.mapToScene(QPointF(0, 0)).x() - plot.mapToScene(QPointF(x, 0)).x()) <= 1
        assert item.height() == pytest.approx(plot.property("plotH"))
    segs = lambda it: [c for c in it.childItems() if c.inherits("QQuickRectangle")]  # noqa: E731
    assert len(segs(prim)) == 1 and len(segs(strict)) > 5                 # 実線と破線（Theme の基準線の役割）
    th = theme(app)
    assert segs(prim)[0].property("color") == th.property("refLinePrimary").toVariant()["color"]
    assert segs(strict)[0].property("color") == th.property("refLineCompare").toVariant()["color"]
    t = texts(find(app, "analysis.limitLabels")).replace(" ", "")      # MixedText は数字のかたまりごとに分かれる
    assert "h≦t/5" in t and "Kiener2012・Kareer2018" in t and "h≦t/8.4" in t and "Geng2024" in t
    assert text_of(find(app, "analysis.limitValue.primary")) == _nm_text(ind["hMaxNm"]) + " nm"
    assert text_of(find(app, "analysis.limitValue.strict")) == _nm_text(ind["strictNm"]) + " nm"
    # ⓘ：出典の全文をその場で
    card = find(app, "analysis.limitCard")
    assert not card.isVisible()
    click(app, find(app, "analysis.limitInfo.strict"))
    assert card.isVisible() and "Geng et al. 2024" in text_of(find(app, "analysis.limitCard.source"))
    click(app, find(app, "analysis.limitInfo.primary"))
    assert "Kareer et al. 2018" in text_of(find(app, "analysis.limitCard.source"))
    for th_ in ("light", "dark"):
        app.backend.themeMode = th_
        process(150)
        assert missing_glyphs(app.root) == [] and qml_env.messages == []
    # インスペクター：厳しい側の値と、きまり（出典つき）
    assert find(app, "indent.strict").property("value") == _nm_text(ind["strictNm"])
    assert find(app, "indent.hMax").property("value") == _nm_text(ind["hMaxNm"])
    assert "厳しい側の線t/8.4" in inspector_text(app).replace(" ", "") and find(app, "rule.indent_strict_factor").property("value") == "8.4"
    assert not find(app, "rule.indent_strict_factor.tag").isVisible()     # 出典があるので「仮」ではない
    # ほかの範囲に移ると線も札も消える
    a.selectRegion("damage_layer")
    process(100)
    assert not lim.isVisible() and not card.isVisible()


def test_pillar_section_collapsed_has_summary_and_warning_color(one_result_phi):
    app = one_result_phi
    sec = find(app, "analysis.pillarSection")
    assert not sec.property("expanded") and "直径" in sec.property("note")
    QMetaObject.invokeMethod(sec, "_toggle")
    settle(app)
    assert find(app, "pillar.ratio").isVisible()
    w = find(app, "pillar.warning.0")                          # 合成データは上端と下端の dpa が約 9 倍違う
    assert w.property("color") == theme(app).property("danger")
    assert w.property("text").endswith("検討してください") and w.property("text") == app.backend.analysis.pillar["warnings"][0]


def test_export_button_opens_save_dialog(one_result_phi, qtbot, monkeypatch, tmp_path):
    from srim_studio.app import backend as bmod
    app = one_result_phi
    monkeypatch.setattr(bmod, "_dialog_save", lambda title, f, start="": str(tmp_path / "r.xlsx"))
    b = find(app, "analysis.export")
    assert b.property("text") == "書き出す"
    click(app, b)
    qtbot.waitUntil(lambda: (tmp_path / "r.xlsx").is_file() and (tmp_path / "r_paper.png").is_file(), timeout=20_000)


def test_export_enabled_without_phi(one_result):
    app = one_result
    assert find(app, "analysis.export").property("enabled")


def test_methods_sentence_as_is(one_result):
    app = one_result
    r = next(iter(app.backend._results.values()))
    assert find(app, "result.methods").property("text") == r.methods


def test_result_duplicate_goes_to_calc(one_result):
    app = one_result
    key(app, "Ctrl+D")
    assert app.backend.currentKind == "calc"


def test_duplicate_button(one_result):
    app = one_result
    click(app, find(app, "result.duplicate"))
    assert app.backend.currentKind == "calc"


def test_analysis_has_one_primary_button(one_result_phi):
    """強調するボタンは 1 画面に 1 つ（中央の「分析を書き出す」）。インスペクターの複製は枠だけのボタン。"""
    prim = [it for it in walk(one_result_phi.root)
            if it.property("kind") == "primary" and it.property("text") is not None and it.isVisible()]
    assert [it.objectName() for it in prim] == ["analysis.export"]


# ---- 比較 ----
def test_compare_two(two_results, qtbot, tmp_path):
    app = two_results
    assert find(app, "compare.mode").isVisible()
    click(app, find(app, "compare.export"))
    qtbot.waitUntil(lambda: bool(list((tmp_path / "out").glob("compare_*/compare.csv"))), timeout=15_000)


def test_compare_accent_is_last_selected_and_inspector_item(two_results):
    app = two_results
    b = app.backend
    last = app.ids[-1]
    acc = [s["id"] for s in b.compare.series if s["accent"]]
    assert acc == [last] == [b.inspector["id"]]


def test_compare_mode_switch_and_table(two_results):
    app = two_results
    b = app.backend
    click_segment(app, find(app, "compare.mode"), "注入イオン")
    assert b.compare.mode == "implant"
    click_segment(app, find(app, "compare.mode"), "損傷")
    assert b.compare.mode == "damage"
    t = find(app, "compare.table")
    assert t.isVisible() and "総空孔数" in view_text(app) and "飛程のばらつき" in view_text(app)
    assert "損傷ピークの深さ" in view_text(app)


def test_compare_plot_single_axis_and_no_legend_box(two_results):
    app = two_results
    plot = find(app, "compare.plot")
    assert len(plot.property("series").toVariant()) == 2
    ticks = [f"{t:.{plot.property('yDecimals')}f}" for t in plot.property("yTicks").toVariant()]
    shown = [it.property("text") for it in walk(plot) if it.inherits("QQuickText") and it.property("text") in ticks]
    assert sorted(shown) == sorted(ticks)                       # 縦軸は左の 1 本だけ（右に 2 本目の目盛りが無い）
    names = [s["label"] for s in plot.property("series").toVariant()]
    for it in walk(plot):                                       # 凡例の箱：矩形が系列の名前を抱えていない
        if it.inherits("QQuickRectangle"):
            assert not [c for c in walk(it) if c.inherits("QQuickText") and c.property("text") in names]


def test_compare_plot_labels_stay_inside_plot(two_results):
    app = two_results
    plot = find(app, "compare.plot")
    right = plot.width() - plot.property("rightPad") + 2
    names = [s["label"] for s in plot.property("series").toVariant()]
    runs = [it for it in walk(plot) if it.inherits("QQuickText") and it.isVisible() and it.property("text")
            and (it.parentItem().parentItem() is not None) and it.mapToItem(plot, QPointF(0, 0)).y() < plot.height() - plot.property("bottomPad") - 4]
    assert runs
    for it in runs:
        assert it.mapToItem(plot, QPointF(it.width(), 0)).x() <= right + 20 or it.property("text") in [str(i) for i in range(10)], it.property("text")


def test_compare_subline_has_beam_calc_ions_date(two_results):
    app = two_results
    t = find(app, "compare.sub").property("text")
    assert t.startswith("3 MeV Si") and "K-P quick" in t and "30,000 個" in t


def test_glyphs_analysis_both_themes(one_result_plan, qml_env):
    app = one_result_plan
    open_flow(app)
    for t in ("light", "dark"):
        app.backend.themeMode = t
        process(150)
        assert missing_glyphs(app.root) == [] and qml_env.messages == []


def test_glyphs_compare_both_themes(two_results, qml_env):
    app = two_results
    for t in ("light", "dark"):
        app.backend.themeMode = t
        process(150)
        assert missing_glyphs(app.root) == [] and qml_env.messages == []
    click_segment(app, find(app, "compare.mode"), "注入イオン")
    assert missing_glyphs(app.root) == []


def test_nothing_selected_message(app_window, tmp_path, make_result_dir, qtbot):
    """何も選んでいない分析：結果が無ければ「まだ結果がありません」と読み込み方、あれば選び方（指摘 1-9）。"""
    app_window.backend.currentKind = "result"
    process(100)
    assert "まだ結果がありません" in view_text(app_window) and "フォルダから結果を読み込む" in view_text(app_window)
    make_result_dir(tmp_path / "out", NAMES[0])
    with qtbot.waitSignal(app_window.backend.resultsRefreshed, timeout=10_000):
        app_window.backend.refreshResults()
    process(100)
    assert "「実行の履歴」でバッチを" in view_text(app_window) and "最新の結果を開く" in view_text(app_window)


def test_y_tick_decimals_hold_quarter_steps(two_results):
    app = two_results
    plot = find(app, "compare.plot")
    ticks = list(plot.property("yTicks").toVariant())
    d = plot.property("yDecimals")
    assert all(abs(t * 10 ** d - round(t * 10 ** d)) < 1e-6 for t in ticks)


# ---- MixedText の「_」：データは文字どおり、固定の記号だけ下付き ----
def _runs(src):
    import qt_helpers
    item = qt_helpers.load_inline("import QtQuick\nimport components\n" + src, size=(400, 60))
    return [(it.property("text"), it.property("font").pixelSize()) for it in walk(item)
            if it.inherits("QQuickText") and it.property("text")]


def test_underscore_is_literal_for_data(qml_env):
    for s in ("mullite_regres", "20260928_YSZ_Si_3MeV", "20240928_SiO2_Si_3MeV"):
        runs = _runs(f'MixedText {{ text: "{s}"; formulas: false }}')
        assert "".join(t for t, _ in runs) == s and len({px for _, px in runs}) == 1, runs   # 1 つも小さくならない


def test_underscore_subscript_only_when_opted_in(qml_env):
    runs = _runs('MixedText { text: "E_d"; underscores: true }')
    assert [t for t, _ in runs] == ["E", "d"] and runs[1][1] < runs[0][1]
    runs = _runs('MixedText { text: "E_d" }')
    assert "".join(t for t, _ in runs) == "E_d" and len({px for _, px in runs}) == 1


def test_fixed_labels_keep_subscripts_in_ui(one_result):
    app = one_result
    sec = find(app, "result.edSection")
    heads = [it for it in walk(sec) if it.inherits("QQuickText") and it.property("text") == "d"]
    assert heads, "使った E_d の d が下付きで描かれていない"


# ---- 修正 1 回目 ----
def test_result_details_section_seeds_and_versions(one_result):
    app = one_result
    d = app.backend.inspector["details"]
    assert d["seeds"] == [1] and d["srim"] == "—"
    sec = find(app, "result.detailSection")
    assert not sec.property("expanded") and "シード" in sec.property("note")
    QMetaObject.invokeMethod(sec, "_toggle")
    settle(app)
    assert find(app, "result.seeds").property("text") == d["seedText"] and "1" in d["seedText"]
    assert find(app, "result.srimVersion").property("text") == "—"


def test_result_details_in_compare_inspector(two_results):
    app = two_results
    assert find(app, "result.detailSection").isVisible()


def test_result_details_recorded_versions(one_result):
    import json
    b = one_result.backend
    r = next(iter(b._results.values()))
    rec = json.loads((r.path / "recipe.json").read_text(encoding="utf-8"))
    rec["versions"] = {"srim-studio": "0.9", "SRIM": "SRIM-2013"}
    (r.path / "recipe.json").write_text(json.dumps(rec), encoding="utf-8")
    d = b._result_details(r)
    assert d["srim"] == "SRIM-2013" and d["studio"] == "0.9"


def test_rule_source_field_clears_provisional_tag(one_result):
    app = one_result
    tag = find(app, "rule.damage_edge_fraction.tag")
    assert tag.isVisible()
    set_text(app, find(app, "rule.damage_edge_fraction.sourceField"), "Song 2020 の方式に合わせた")
    r = next(x for x in app.backend.analysis.rules if x["key"] == "damage_edge_fraction")
    assert not r["provisional"] and r["source"] == "Song 2020 の方式に合わせた"
    assert not find(app, "rule.damage_edge_fraction.tag").isVisible()
    f = find(app, "rule.damage_edge_fraction.sourceField")                     # 消せば仮に戻る
    f.forceActiveFocus()
    process()
    QTest.keyClick(app.win, Qt.Key_A, Qt.ControlModifier)
    QTest.keyClick(app.win, Qt.Key_Backspace)
    QTest.keyClick(app.win, Qt.Key_Return)
    process()
    assert find(app, "rule.damage_edge_fraction.tag").isVisible()


def test_rule_value_edit_drops_old_source(one_result):
    app = one_result
    k = find(app, "rule.indent_plastic_factor")
    assert not find(app, "rule.indent_plastic_factor.tag").isVisible()
    set_text(app, k, "6")
    assert find(app, "rule.indent_plastic_factor.tag").isVisible()


def test_closed_sections_summarise_values(one_result_plan):
    app = one_result_plan
    rules_note = find(app, "analysis.rulesSection").property("note")
    assert "1.2" in rules_note and "1 %" in rules_note
    assert not find(app, "analysis.rulesSection").property("expanded")
    plan_note = find(app, "analysis.planSection").property("note")
    assert "Φ から" in plan_note and "4 時間 27 分" in plan_note
    set_text(app, find(app, "rule.damage_edge_fraction"), "0.05")
    assert "5 %" in find(app, "analysis.rulesSection").property("note")


def test_plan_field_errors_are_shown(one_result_plan):
    app = one_result_plan
    scroll_to(app, find(app, "plan.charge"))
    set_text(app, find(app, "plan.charge"), "2.5")
    assert "整数" in hint_of(find(app, "plan.charge"))
    set_text(app, find(app, "plan.charge"), "3")
    assert hint_of(find(app, "plan.charge")) == ""
    set_text(app, find(app, "plan.area_cm2"), "abc")
    assert hint_of(find(app, "plan.area_cm2")) != ""


def test_safe_divisor_label_follows_rule(one_result_phi):
    app = one_result_phi
    set_text(app, find(app, "rule.indent_safe_divisor"), "8")
    import re
    assert re.search(r"t/\s?8", inspector_text(app)) and not re.search(r"t/\s?10", inspector_text(app))


def test_region_names_fit_and_depth_on_second_line(one_result_phi):
    app = one_result_phi
    row = find(app, "region.indent")
    name = next(it for it in walk(row) if it.inherits("QQuickText") and it.property("text") == "押し込みの塑性域")
    assert name.isVisible()                                      # 省かれずに全部出る
    d = find(app, "region.indent.depth")
    assert d.mapToItem(row, QPointF(0, 0)).y() > name.mapToItem(row, QPointF(0, 0)).y()


def test_export_format_dropdown(one_result, qtbot, monkeypatch, tmp_path):
    from srim_studio.app import backend as bmod
    app = one_result
    dd = find(app, "analysis.exportFormat")
    assert list(dd.property("model"))[:3] == ["Excel ＋ 画像（PNG）", "Excel", "CSV（生データ）"]
    assert dd.property("currentIndex") == 0
    click(app, dd)                                                # 一覧を開いて TIF の行を押す（QML → setExportFormat）
    process()
    click(app, find(app, "analysis.exportFormat.opt.TIF"))
    process()
    assert dd.property("currentIndex") == 5 and app.backend.analysis.exportFormat == "tif"
    monkeypatch.setattr(bmod, "_dialog_save", lambda title, f, start="": str(tmp_path / "t"))
    click(app, find(app, "analysis.export"))
    qtbot.waitUntil(lambda: (tmp_path / "t_slide.tif").is_file(), timeout=20_000)
