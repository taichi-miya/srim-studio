"""候補の行のおすすめ度のバッジ（R36→R37 の 6 段）。理由はホバー・フォーカスで出し、D・F は常に出す。読み上げの文つき。"""
from PySide6.QtCore import QPoint, QPointF
from PySide6.QtTest import QTest
from test_ui_material import mid_of, settle
from test_ui_shell import app_window, click, find, no_qt_messages, open_app, process  # noqa: F401

from srim_studio.app.qmlcheck import missing_glyphs


def _sio2(app):
    b = app.backend
    b.select("material", mid_of(b, "SiO2"), "single")
    process()
    click(app, find(app, "material.density.0"))         # 密度の欄を押すと、インスペクターに候補が出る
    settle(app)
    return b, b.paramCandidates(mid_of(b, "SiO2"), 0, "density", "")


def test_rows_carry_grade_fields(app_window):
    b, rows = _sio2(app_window)
    assert all(r["grade"] in ("S", "A", "B", "C", "D", "F") and r["gradeReason"] for r in rows)
    d = next(r for r in rows if r["id"] == "density.SiO2.srim-dict")
    assert d["grade"] == "F" and not d["recommended"] and d["gradeAccessible"].startswith("おすすめ度 F（おすすめしない）")
    rec = next(r for r in rows if r["recommended"])
    assert rec["id"] == "density.SiO2.quartz.hom-meas" and rec["grade"] == "B"
    mid = mid_of(b, "SiO2")
    o_rows = b.edCandidates(mid, 0, "O", "", "citations")
    assert o_rows and all(r["grade"] for r in o_rows)


def test_badge_renders_with_reason_and_accessible_name(app_window):
    app = app_window
    b, rows = _sio2(app)
    f = find(app, "paramGrade.density.SiO2.srim-dict")
    assert f.isVisible() and f.property("grade") == "F"
    assert f.property("accessibleText").startswith("おすすめ度 F（おすすめしない）。")
    reason = find(app, "paramGradeReason.density.SiO2.srim-dict")
    assert reason.property("visible") and "α 石英" in reason.property("text")  # F は常に理由を出す
    a = find(app, "paramGrade.density.SiO2.quartz.hom-meas")
    a_reason = find(app, "paramGradeReason.density.SiO2.quartz.hom-meas")
    assert a.property("grade") == "B" and not a_reason.property("visible")
    a.forceActiveFocus()
    process()
    assert a_reason.property("visible")  # フォーカスで理由が出る
    a.setFocus(False)
    process()
    assert not a.property("activeFocus") and not a_reason.property("visible")
    app.win.requestActivate()
    p = a.mapToScene(QPointF(a.width() / 2, a.height() / 2)).toPoint()
    QTest.mouseMove(app.win, QPoint(p.x() - 40, p.y() - 40))
    QTest.mouseMove(app.win, p)
    process(60)
    assert a_reason.property("visible")
    assert missing_glyphs(app.root) == []
