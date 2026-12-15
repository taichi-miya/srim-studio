"""小さな UI の残り（2026-12-12）：ビームの 1 行入力、元素表の E_d の出典の全文、計算の流れへの送り（待ち時間なし）。"""
import pytest
from PySide6.QtCore import QPoint, QPointF
from PySide6.QtTest import QTest
from test_ui_material import beam_selected, mid_of, sio2_selected  # noqa: F401
from test_ui_result import one_result, one_result_phi  # noqa: F401
from test_ui_shell import (app_window, click, find, key, no_qt_messages, open_app, process, text_of, theme,  # noqa: F401
                           type_into)

from srim_studio.app.qmlcheck import walk


# ---- ビームの 1 行入力 -------------------------------------------------------------

def typed(field):
    return next(it for it in walk(field) if it.inherits("QQuickTextInput")).property("text")


def beam(app):
    b = app.backend
    x = b.ws.beams[next(iter(b.ws.beams))]
    return (x.ion, x.mass, x.energy_keV, x.charge, x.angle_deg)


def test_quick_entry_previews_then_applies_on_enter(beam_selected):
    app = beam_selected
    before = beam(app)
    field, preview = find(app, "beam.quick"), find(app, "beam.quick.preview")
    assert field.isVisible() and "Si 3 MeV" in text_of(preview)            # 空のときは例
    type_into(app, field, "Al 1.5MeV 2+ 45°")
    assert text_of(preview) == "1.5 MeV Al・価数 2+・入射角 45°　Enter で入れる"
    assert preview.property("color") == theme(app).property("text")
    assert beam(app) == before                                             # 打っている間は何も変えない
    key(app, "Return")
    assert beam(app) == ("Al", None, 1500.0, 2, 45.0)
    assert typed(field) == ""                  # 入れたら欄を空に（続けて打てる）
    assert "Si 3 MeV" in text_of(preview)
    assert find(app, "beam.charge").property("value") == "2"
    assert find(app, "beam.angle").property("value") == "45"
    unit = find(app, "beam.energyUnit")
    assert find(app, "beam.energy").property("value") == "1.5" and unit.property("currentIndex") == 2     # eV・keV・MeV・GeV
    app.backend.undo()
    process()
    assert beam(app) == before                                             # 1 回で全部戻る
    assert find(app, "beam.charge").property("value") == ""


def test_quick_entry_error_is_shown_and_nothing_changes(beam_selected):
    app = beam_selected
    before = beam(app)
    field, preview = find(app, "beam.quick"), find(app, "beam.quick.preview")
    type_into(app, field, "Si 3")
    assert "「3」の単位がありません" in text_of(preview)
    assert preview.property("color") == theme(app).property("danger")
    key(app, "Return")
    assert beam(app) == before
    assert typed(field) == "Si 3"              # 直せるように残す


def test_quick_entry_full_width_and_japanese_name(beam_selected):
    app = beam_selected
    type_into(app, find(app, "beam.quick"), "ケイ素　５ＭｅＶ　３＋")
    assert text_of(find(app, "beam.quick.preview")).startswith("5 MeV Si・価数 3+")
    key(app, "Return")
    assert beam(app) == ("Si", None, 5000.0, 3, 0.0)


def test_quick_entry_not_carried_to_another_beam(beam_selected):
    app = beam_selected
    b = app.backend
    type_into(app, find(app, "beam.quick"), "Al 2 MeV")
    other = b.create("beam")
    b.select("beam", other, "single")
    process()
    assert typed(find(app, "beam.quick")) == ""


def test_quick_entry_keeps_layout_below(beam_selected):
    """見出しの行の中に置くので、値の欄の位置は 1 行入力の中身で変わらない。"""
    app = beam_selected
    ion = find(app, "beam.ion")
    y0 = ion.mapToScene(QPointF(0, 0)).y()
    type_into(app, find(app, "beam.quick"), "Si 3 MeV 3+ 10° と長いまちがい " * 4)
    assert ion.mapToScene(QPointF(0, 0)).y() == y0


def test_charge_field_edits_beam(beam_selected):
    from test_ui_shell import set_text
    app = beam_selected
    set_text(app, find(app, "beam.charge"), "4")
    assert beam(app)[3] == 4
    set_text(app, find(app, "beam.charge"), "0")
    assert "1 以上" in find(app, "beam.charge").property("hint")
    assert beam(app)[3] == 4


# ---- 元素表の E_d の出典 -----------------------------------------------------------

LONG = ("Zinkle & Kinoshita 1997 Table 3（Al2O3 の O の値を借用、SiO2 の文献値が見つからないための代わり）、"
        "さらに Konobeyev 2017 Table 4 の推奨値と比べて確認した長い出典の書き方")
MID = "Zinkle & Kinoshita 1997 Table 3（Al2O3 の O の値を借用）"


def set_source(app, sym, text):
    b = app.backend
    m = b.ws.materials[mid_of(b, "SiO2")]
    next(a for a in m.layers[0].material.atoms if a.symbol == sym).ed_source = text
    b._refresh()
    process(100)


def hover_at(app, item):
    p = item.mapToScene(QPointF(min(40, item.width() / 2), item.height() / 2)).toPoint()
    QTest.mouseMove(app.win, QPoint(p.x(), p.y() - 40))
    process(30)
    QTest.mouseMove(app.win, p)
    process(60)


def test_long_source_two_lines_and_tooltip_on_hover(sio2_selected):
    app = sio2_selected
    set_source(app, "O", LONG)
    row, nxt = find(app, "atom.0.O"), find(app, "atom.0.Si")
    src, tip = find(app, "atom.0.O.source"), find(app, "material.sourceTip")
    assert row.height() == 60 + theme(app).property("lineCaption")        # 2 行目を使う
    assert src.property("truncated") and not tip.isVisible()
    h, ny = row.height(), nxt.y()
    hover_at(app, src)
    assert tip.isVisible()
    shown = text_of(find(app, "material.sourceTip.text"))
    assert shown == src.property("fullText") and shown.startswith(LONG + "　")   # 出典の全文（＋おすすめの区分）
    assert row.height() == h and nxt.y() == ny                             # ホバーで行は動かない
    t = tip.mapToItem(src, QPointF(0, 0))
    # 出典の下に浮く。下端の帯にかかるときは行の上（出典の文字もその行の値の欄も覆わない）
    assert t.y() >= src.height() or t.y() + tip.height() <= -src.y()
    bar_y = find(app, "material.pickBeam").mapToItem(tip.parentItem(), QPointF(0, 0)).y()
    assert tip.y() + tip.height() <= bar_y
    QTest.mouseMove(app.win, QPoint(5, 5))
    process(60)
    assert not tip.isVisible()


def test_tooltip_on_focus_of_ed_field(sio2_selected):
    app = sio2_selected
    set_source(app, "O", LONG)
    tip = find(app, "material.sourceTip")
    QTest.mouseMove(app.win, QPoint(5, 5))
    find(app, "atom.0.O.ed").forceActiveFocus()
    process()
    assert tip.isVisible() and LONG in text_of(find(app, "material.sourceTip.text"))
    key(app, "Escape")
    assert not tip.isVisible()


def test_medium_source_fits_in_two_lines_without_tooltip(sio2_selected):
    app = sio2_selected
    set_source(app, "O", MID)
    src = find(app, "atom.0.O.source")
    assert find(app, "atom.0.O").height() == 60 + theme(app).property("lineCaption")
    assert not src.property("truncated")
    hover_at(app, src)
    assert not find(app, "material.sourceTip").isVisible()                # 全部見えているので出さない


def test_short_source_keeps_one_line_row(sio2_selected):
    app = sio2_selected
    set_source(app, "O", "Konobeyev 2017")
    assert find(app, "atom.0.O").height() == 60
    assert not find(app, "atom.0.O.source").property("truncated")


# ---- 計算の流れへ送る（待ち時間なし）-----------------------------------------------

def flow_target(app):
    flick, sec = find(app, "analysis.scroll"), find(app, "analysis.flowSection")
    y = sec.mapToItem(flick.property("contentItem"), QPointF(0, 0)).y() - theme(app).property("space4")
    return max(0.0, min(y, flick.property("contentHeight") - flick.height()))


def test_show_flow_scrolls_at_once_and_stays(one_result_phi):
    app = one_result_phi
    flick, sec = find(app, "analysis.scroll"), find(app, "analysis.flowSection")
    assert not sec.property("expanded")
    flick.setProperty("contentY", 0)
    process()
    click(app, find(app, "analysis.howLink"))                              # click は 30 ms しか待たない（開くアニメは 220 ms）
    target = flow_target(app)
    assert target > 0                                                      # 送らないと見えない高さ
    assert sec.property("expanded") and sec.height() < sec.property("fullHeight")   # まだ開いている途中
    assert flick.property("contentY") == pytest.approx(target)
    process(400)                                                           # 開き終わっても位置は動かない
    assert sec.height() == pytest.approx(sec.property("fullHeight"))
    assert flick.property("contentY") == pytest.approx(target)
    top = sec.mapToItem(flick, QPointF(0, 0)).y()
    space4 = theme(app).property("space4")
    # 節の頭が上端（space4 下）に来るか、いちばん下まで回して節が丸ごと見えている
    assert top == pytest.approx(space4) or (top >= space4 and top + sec.height() <= flick.height())
    assert find(app, "flow.dpa").isVisible()


def test_show_flow_when_already_open(one_result_phi):
    app = one_result_phi
    flick = find(app, "analysis.scroll")
    app.backend.analysis.showFlow()
    process(400)
    flick.setProperty("contentY", 0)
    process()
    app.backend.analysis.showFlow()
    process()
    assert flick.property("contentY") == pytest.approx(flow_target(app)) and flick.property("contentY") > 0


def test_later_changes_do_not_pull_the_view(one_result_phi):
    app = one_result_phi
    flick = find(app, "analysis.scroll")
    app.backend.analysis.showFlow()
    process(400)
    flick.setProperty("contentY", 0)                                       # 自分で上に戻したあと
    app.backend.analysis.setPhi("2e16")                                    # 中身が変わっても引き戻さない
    process(400)
    assert flick.property("contentY") == 0


# ---- 明暗どちらでも警告・欠けた字なし ---------------------------------------------

@pytest.mark.parametrize("mode", ["light", "dark"])
def test_glyphs_and_messages_both_themes(app_window, qml_env, mode):
    from srim_studio.app.qmlcheck import missing_glyphs
    app = app_window
    b = app.backend
    b.themeMode = mode
    b.select("material", mid_of(b, "SiO2"), "single")
    process()
    set_source(app, "O", LONG)
    find(app, "atom.0.O.ed").forceActiveFocus()
    process()
    assert find(app, "material.sourceTip").isVisible()
    assert missing_glyphs(app.root) == []
    key(app, "Escape")
    b.select("beam", next(iter(b.ws.beams)), "single")
    process()
    for text in ("Fe 6.4 MeV 3+ 45°", "Au 10 MeV/u", ""):
        field = find(app, "beam.quick")
        field.forceActiveFocus()
        process()
        next(it for it in walk(field) if it.inherits("QQuickTextInput")).setProperty("text", text)
        process()
        assert missing_glyphs(app.root) == []
    assert qml_env.messages == []


@pytest.mark.parametrize("size, inspector", [((1440, 900), True), ((1280, 800), False)], ids=["1440_inspector", "1280"])
def test_quick_preview_not_cut_with_inspector(beam_selected, size, inspector):
    """右の欄を横に開いた 1440（中央がいちばん狭い）でも、1280 でも、プレビュー・読めないときの一言は省略されない。"""
    app = beam_selected
    app.win.setWidth(size[0])
    app.win.setHeight(size[1])
    process(200)
    app.backend.setInspectorShown(inspector)
    process(300)
    field, preview = find(app, "beam.quick"), find(app, "beam.quick.preview")
    for text in ("", "Si 3", "29Si 3 MeV", "Si 10 MeV/u", "Si 3 MeV @", "Al 1.5MeV 2+", "p 3 MeV"):
        field.forceActiveFocus()
        process()
        next(it for it in walk(field) if it.inherits("QQuickTextInput")).setProperty("text", text)
        process()
        assert preview.property("shown") == text_of(preview), (text, text_of(preview))
    values = find(app, "beam.values")
    assert preview.mapToScene(QPointF(0, preview.height())).y() <= values.mapToScene(QPointF(0, 0)).y()   # 1 行に収まり、下の値の欄に重ならない


def test_tooltip_hidden_when_row_scrolled_away(sio2_selected):
    app = sio2_selected
    app.win.setHeight(640)                                                 # 元素表の下まで回せる高さ
    process(200)
    set_source(app, "O", LONG)
    tip = find(app, "material.sourceTip")
    QTest.mouseMove(app.win, QPoint(5, 5))
    ed, row = find(app, "atom.0.O.ed"), find(app, "atom.0.O")
    flick = ed.parentItem()
    while flick.property("contentY") is None:
        flick = flick.parentItem()
    row_y = row.mapToItem(flick.property("contentItem"), QPointF(0, 0)).y()
    flick.setProperty("contentY", row_y - 40)                              # 行を見えるところへ
    process()
    ed.forceActiveFocus()
    process()
    assert tip.isVisible()
    flick.setProperty("contentY", row_y + row.height() + 40)               # 入力中のまま、行が上に隠れるまで回す
    process()
    assert flick.property("contentY") > row_y + row.height()
    assert ed.property("inputFocused") and not tip.isVisible()
    flick.setProperty("contentY", row_y - 40)                              # 戻せばまた出る
    process()
    assert tip.isVisible()


def test_plan_charge_field_shows_beam_default(one_result):
    """結果を作ったビームに価数があれば、照射の計画の q はその値で、欄の下に出どころを弱い色で出す。"""
    from pathlib import Path

    from srim_studio.core.workspace import CalcObj, new_id
    from test_ui_calc import scroll_to
    app = one_result
    b = app.backend
    rid = b.results.ids()[0]
    bid = next(iter(b.ws.beams))
    b.edit("beam", [bid], "charge", "3")
    mid = next(iter(b.ws.materials))
    c = CalcObj(new_id("c"), mid, bid, state="done", result_dir=str(Path(b._results[rid].path)))
    b.ws.calcs[c.id] = c
    b.select("result", rid, "single")
    b.setInspectorShown(True)
    process(300)
    field = find(app, "plan.charge")
    scroll_to(app, field)
    assert field.property("value") == "3"
    assert field.property("hint") == "ビームの価数（3+）" and not field.property("hintDanger")
    from test_ui_shell import set_text
    set_text(app, field, "2")
    assert field.property("value") == "2" and field.property("hint") == ""
