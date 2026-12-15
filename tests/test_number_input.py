"""数値の欄に打った数の読み方（指摘 1-12「答えが 1 なのに整数は受け付けないと言われた」）。

原因：クイズの欄に日本語入力（IME）で「1」を打つと、変換を確定するまで欄の文字は空で、そのまま「答える」を押すと空の文字が
採点に届いて「数値として読めません。「1e16」や…」と出ていた（整数を拒んだように読める）。直したこと：
- 答える前に IME の変換中の文字を確定し、確定できなくても変換中の文字を答えに入れる。空のときは「数値を入れてください」。
- 整数・小数・指数（1e16、1.0E+16、1.0×10^16、上付き、10^16）・全角をどの欄でも読む（core の parse_quantity に 1 つ）。
- 数値の欄（NumberField）は打った文字を半角の数の書き方にそろえてから渡す（JS の Number が全角を読めないため）。
"""
from __future__ import annotations

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtGui import QInputMethodEvent
from qt_helpers import load_inline, wait
from test_ui_shell import click, find, no_qt_messages, open_app, process  # noqa: F401
from tutorial_helpers import atom_tutorial

from srim_studio.app.qmlcheck import walk
from srim_studio.core.experiment import parse_quantity
from srim_studio.tutorial import content as tc

ACCEPT = [("1", 1.0), ("１", 1.0), ("0", 0.0), ("42", 42.0), ("-3", -3.0), ("1.0", 1.0), ("1.", 1.0), (".5", 0.5),
          ("１．５", 1.5), ("1.85", 1.85), ("1e16", 1e16), ("1E16", 1e16), ("1.0E+16", 1e16), ("1.0e-3", 1e-3),
          ("1.0×10^16", 1e16), ("1.0 × 10^16", 1e16), ("1.0x10^16", 1e16), ("1.0*10^16", 1e16), ("1.0×10¹⁶", 1e16),
          ("2.5×10⁻³", 2.5e-3), ("10^16", 1e16), ("１０＾１６", 1e16), ("１．０ｅ１６", 1e16), ("  7  ", 7.0),
          ("3.3e-5", 3.3e-5), ("6.02214076e23", 6.02214076e23)]


@pytest.mark.parametrize("text,want", ACCEPT)
def test_parse_quantity_reads_integers_decimals_exponents(text, want):
    assert parse_quantity(text) == want          # 丸めは 1 回だけ（float(文字) と同じ値）


def test_parse_quantity_empty_and_bad_messages():
    with pytest.raises(ValueError, match="数値を入れてください"):
        parse_quantity("")
    with pytest.raises(ValueError, match="数値を入れてください"):
        parse_quantity("　")
    with pytest.raises(ValueError, match="例 1、"):        # 整数も読むことが例でわかる
        parse_quantity("abc")


@pytest.mark.parametrize("text", ["4", "４", "4 倍", "4倍", "4.0", "4e0", " 4 ", "４．０"])
def test_quiz_integer_answer_is_accepted(text):
    """確認問題 Q3-3（イオン数を何倍に）：答えは 4。整数の「4」も全角・単位つき・小数・指数も正解（指摘 17）。"""
    c = tc.load()
    from srim_studio.tutorial.answers import compute
    part = c.quizzes["Q3-3"]["parts"][0]
    r = tc.check_part(part, text, compute())
    assert r == {"ok": True, "feedback": "", "error": ""}


def test_quiz_empty_number_says_enter_a_number():
    c = tc.load()
    from srim_studio.tutorial.answers import compute
    r = tc.check_part(c.quizzes["Q3-3"]["parts"][0], "", compute())
    assert r["error"].startswith("数値を入れてください")


@pytest.mark.parametrize("text,want", [("1", 1.0), ("１", 1.0), ("２．６５", 2.65), ("1e1", 10.0), ("1.0×10^1", 10.0)])
def test_backend_float_reads_like_parse_quantity(text, want):
    from srim_studio.app.backend import _float
    assert _float(text, "x") == want


def test_backend_density_field_accepts_full_width(backend):
    mid = backend.create("material")
    assert backend.setLayerFormula(mid, 0, "SiO2") == ""
    assert backend.edit("material", [mid], "layer0.density", "３") == ""
    assert backend.ws.materials[mid].layers[0].material.density == 3.0
    assert backend.edit("material", [mid], "layer0.density", "3.21") == ""
    assert backend.ws.materials[mid].layers[0].material.density == 3.21


NORMALIZE = [("1", "1"), ("１", "1"), ("１．５", "1.5"), ("1.0E+16", "1.0e+16"), ("1.0×10^16", "1.0e16"),
             ("1.0 × 10¹⁶", "1.0e16"), ("2.5×10⁻³", "2.5e-3"), ("10^16", "1e16"), ("−2", "-2"), (" 7 ", "7"),
             ("３０，０００", "30,000"), ("abc", "abc"), ("", ""),
             ("3×10^1", "30"), ("1e3", "1000"), ("１．２×１０^３", "1200"), ("2.5e2", "250")]   # 整数は数字だけ（parseInt の欄）


def test_number_field_normalizes_what_was_typed(qml_env):
    src = "import QtQuick\nimport components\nItem { width: 200; height: 40\n  NumberField { id: f }\n" \
          f"  readonly property var outs: {[t for t, _ in NORMALIZE]!r}.map(function (t) {{ return f.normalize(t) }}) }}"
    item = load_inline(src.replace("'", '"'))
    outs = item.property("outs").toVariant()
    assert outs == [w for _, w in NORMALIZE]
    assert qml_env.messages == []


def test_number_field_emits_normalized_text(qml_env):
    item = load_inline("import QtQuick\nimport components\n"
                       "NumberField { width: 160; property string got: \"\"; value: \"2\"; onEdited: (t) => got = t }")
    inp = next(it for it in walk(item) if it.inherits("QQuickTextInput"))
    inp.forceActiveFocus()
    wait(50)
    inp.setProperty("text", "１．２×１０^３")
    inp.setFocus(False)
    item.setFocus(False)
    wait(50)
    assert item.property("got") == "1200"
    assert qml_env.messages == []


@pytest.fixture
def quiz_app(open_app, tmp_path, monkeypatch):
    """第 4 章の確認問題の組で、Q4-5（押し込み深さの上限：答えは 0.34 µm）まで進めた画面。"""
    import conftest
    from tutorial_helpers import quiz_answers
    b = conftest._build_backend(tmp_path, monkeypatch, atom_tutorial(), "")
    app = open_app(b)
    assert b.tour.start("4") == ""
    b.tour.begin()
    b.tour._go(next(i for i, s in enumerate(b.tour._steps) if s["id"] == "4-q"))
    b.tour.quizBegin()
    for qid in ("Q4-3", "Q4-4"):
        b.tour.answer(qid, quiz_answers(b, qid))
        b.tour.quizNext()
    process(300)
    assert b.tour.quiz["qid"] == "Q4-5"
    yield app
    b.tour.suspend()
    b.run.shutdown(timeout=3)


def _text_input(app, name):
    return next(it for it in walk(find(app, name)) if it.inherits("QQuickTextInput"))


def test_quiz_ime_preedit_is_graded(quiz_app):
    """IME で打った「０．３４」を確定しないまま「答える」を押しても、0.34 として採点する（前は空の文字が届いて読めないと出た）。"""
    app, b = quiz_app, quiz_app.backend
    click(app, find(app, "quiz.Q4-5.x.field"))
    QCoreApplication.sendEvent(app.win.activeFocusItem(), QInputMethodEvent("０．３４", []))
    process(50)
    assert _text_input(app, "quiz.Q4-5.x.field").property("preeditText") == "０．３４"
    click(app, find(app, "quiz.Q4-5.submit"))
    process(200)
    q = b.tour.quiz
    assert q["locked"] and q["ok"], q


def test_quiz_unreadable_answer_keeps_the_text_and_does_not_lock(quiz_app):
    """読めない数（abc）は固めず、欄の文字も残す。直して答えれば採点される。"""
    app, b = quiz_app, quiz_app.backend
    inp = _text_input(app, "quiz.Q4-5.x.field")
    inp.forceActiveFocus()
    process(30)
    inp.setProperty("text", "abc")
    click(app, find(app, "quiz.Q4-5.submit"))
    process(200)
    assert not b.tour.quiz["locked"]
    assert _text_input(app, "quiz.Q4-5.x.field").property("text") == "abc"
    fb = find(app, "quiz.Q4-5.x.feedback")
    assert fb.isVisible() and "数値として読めません" in fb.property("text")
    inp = _text_input(app, "quiz.Q4-5.x.field")
    inp.forceActiveFocus()
    inp.setProperty("text", ".34")
    click(app, find(app, "quiz.Q4-5.submit"))
    process(200)
    assert b.tour.quiz["locked"] and b.tour.quiz["ok"]
