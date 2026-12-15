"""スクロールできる所にはバーを出す（feedback 40 行目）。AppScrollBar を全部の Flickable・ListView・GridView に付け、
中身があふれたときだけ見え、ふだんは細く、ホバーで太くなる。色は Theme だけ、明るい・暗いテーマで警告なし。"""
from __future__ import annotations

import re

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from qt_helpers import load_inline, wait
from test_ui_shell import app_window, find, no_qt_messages, open_app, process, theme  # noqa: F401

from srim_studio.app.qmlcheck import QML_DIR, walk

_OPEN = re.compile(r"^\s*(Flickable|ListView|GridView)\s*\{")


def _blocks(text: str):
    lines = text.splitlines()
    for i, ln in enumerate(lines):
        if not _OPEN.match(ln):
            continue
        depth = 0
        for j in range(i, len(lines)):
            depth += lines[j].count("{") - lines[j].count("}")
            if depth == 0:
                yield i + 1, lines[i:j + 1]
                break


def test_every_scrollable_has_a_scrollbar():
    """新しくスクロールの場所を作ったら、AppScrollBar を付ける（scripts/add_scrollbars.py の SITES にも足す）。"""
    missing = []
    for p in sorted(QML_DIR.rglob("*.qml")):
        text = p.read_text(encoding="utf-8")
        for line, body in _blocks(text):
            if not any("AppScrollBar" in ln for ln in body):
                missing.append(f"{p.relative_to(QML_DIR)}:{line}")
        if "AppScrollBar" in text and "import QtQuick.Templates as T" not in text and p.name != "AppScrollBar.qml":
            missing.append(f"{p.relative_to(QML_DIR)}: import QtQuick.Templates as T")
    assert missing == []


def _flick(h_content, theme_dark=False):
    return load_inline("import QtQuick\nimport QtQuick.Templates as T\nimport components\nimport Theme\n"
                       "Item { width: 300; height: 200\n"
                       f"  Component.onCompleted: {{ Theme.followSystem = false; Theme.manualDark = {str(theme_dark).lower()} }}\n"
                       "  Component.onDestruction: { Theme.followSystem = true; Theme.manualDark = false }\n"
                       f"  Flickable {{ objectName: 'f'; anchors.fill: parent; contentHeight: {h_content}; clip: true\n"
                       "    T.ScrollBar.vertical: AppScrollBar { objectName: 'bar' }\n"
                       f"    Rectangle {{ width: 280; height: {h_content}; color: 'transparent' }} }} }}", (300, 200))


def _named(root, name):
    return next(it for it in walk(root) if it.objectName() == name)


@pytest.mark.parametrize("dark", [False, True])
def test_bar_only_when_content_overflows(qml_env, dark):
    tall = _flick(600, dark)
    bar = _named(tall, "bar")
    assert bar.isVisible() and bar.property("size") == pytest.approx(200 / 600)
    assert bar.x() + bar.width() == pytest.approx(300) and bar.height() == pytest.approx(200)   # 右の縁に沿う
    short = _flick(150, dark)
    assert not _named(short, "bar").isVisible()
    assert qml_env.messages == []


def test_bar_widens_on_hover_and_drags(qml_env):
    root = _flick(800)
    bar, flick = _named(root, "bar"), _named(root, "f")
    thumb = _named(bar, "scrollThumb")
    assert thumb.width() == 4
    win = root.window()
    p = bar.mapToScene(QPointF(bar.width() - 4, 10)).toPoint()
    QTest.mouseMove(win, p)
    wait(250)
    assert bar.property("hovered") and thumb.width() == 8
    QTest.mousePress(win, Qt.LeftButton, Qt.NoModifier, p)
    QTest.mouseMove(win, p + type(p)(0, 100))
    QTest.mouseRelease(win, Qt.LeftButton, Qt.NoModifier, p + type(p)(0, 100))
    wait(100)
    assert flick.property("contentY") > 0
    assert qml_env.messages == []


def test_history_list_shows_bar_when_long(app_window, tmp_path, make_result_dir, qtbot):
    app = app_window
    b = app.backend
    for i in range(24):
        make_result_dir(tmp_path / "out", f"2024092{i % 9}_SiO2_Si_{i}MeV")
    with qtbot.waitSignal(b.resultsRefreshed, timeout=10_000):
        b.refreshResults()
    b.mode = "analysis"
    process(300)
    hist = find(app, "history")
    bars = [it for it in walk(hist) if it.inherits("QQuickScrollBar")]
    assert bars and bars[0].isVisible()


def test_material_view_bar_in_both_themes(app_window, qml_env):
    app = app_window
    b = app.backend
    b.select("material", next(m.id for m in b.ws.materials.values() if m.name == "SiO2"), "single")
    process(300)
    view = find(app, "materialView")
    bars = [it for it in walk(view) if it.inherits("QQuickScrollBar")]
    assert bars and bars[0].isVisible()
    for dark in (True, False):
        theme(app).setProperty("followSystem", False)
        theme(app).setProperty("manualDark", dark)
        process(100)
    theme(app).setProperty("followSystem", True)
    assert qml_env.messages == []
