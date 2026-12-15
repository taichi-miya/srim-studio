"""小さな UI の残り（ビームの 1 行入力・元素表の E_d の出典）のスクリーンショット（offscreen、偽の Runner。SRIM は動かさない）。

使い方: python scripts/screenshot_leftovers.py [出力フォルダ（既定 docs/screenshots）]
  明るいテーマ × 1440×900 と 1280×800 で leftovers_light_{幅}x{高さ}_{名前}.png を書く（1 倍の画素）：
  1_beam_entry（「Fe 6.4 MeV 3+ 45°」を打ったところのプレビュー）・1b_beam_error（「Si 3」：単位がない）・
  1c_beam_applied（Enter で入れた後：見出し・価数・入射角の欄）・2_element_table（2 層目まで出典が 2 行に折り返す元素表）・
  2b_element_tooltip（2 行でも切れる出典にホバーして全文を浮かせたところ。長い出典は撮影用に 1 件だけ書き換え）。
  状態は screenshot_ia2.py の ia2（見本と同じ並び）。元素のデータは同じ ATOMDATA を読むだけ。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "scripts")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QT_SCALE_FACTOR"] = "1"

import pytest  # noqa: E402

if __name__ != "__main__":
    from screenshot_ia2 import ia2  # noqa: E402,F401
    from test_ui_shell import open_app, process  # noqa: E402,F401

from screenshot_ia2 import _out  # noqa: E402

SIZES = [(1440, 900), (1280, 800)]
# 撮影用の長い出典（2 行でも切れる例）。実在の出典の書き方に、確認の経緯を足しただけの見本
LONG = ("Zinkle & Kinoshita 1997 Table 3 (Al2O3)・SiO2 の O の値が無いので似た物質から借用。"
        "Konobeyev 2017 Table 4 の推奨値とも比べて確認")


def _size(app, w, h):
    app.win.setWidth(w)
    app.win.setHeight(h)
    process(300)


def _shot(app, size, name):
    app.backend.themeMode = "light"
    process(300)
    app.win.setProperty("noticeShown", False)
    process(100)
    w, h = size
    assert app.win.grabWindow().save(str(_out() / f"leftovers_light_{w}x{h}_{name}.png"))


def _scroll_to(app, name, margin=16):
    from PySide6.QtCore import QPointF
    from test_ui_shell import find
    it = find(app, name)
    p = it.parentItem()
    while p is not None and p.property("contentY") is None:
        p = p.parentItem()
    y = it.mapToItem(p.property("contentItem"), QPointF(0, 0)).y()
    p.setProperty("contentY", max(0.0, min(y - margin, p.property("contentHeight") - p.height())))
    process(200)


def _type(app, field, text):
    from srim_studio.app.qmlcheck import walk
    field.forceActiveFocus()
    process()
    next(it for it in walk(field) if it.inherits("QQuickTextInput")).setProperty("text", text)
    process(150)


@pytest.mark.parametrize("size", SIZES, ids=["1440", "1280"])
def test_leftovers(ia2, size, qml_env):
    from PySide6.QtCore import QPoint, QPointF
    from PySide6.QtTest import QTest
    from test_ui_shell import find, key
    app, b = ia2, ia2.backend
    _size(app, *size)
    b.step = 0
    b.select("material", b.ids["coat"], "single")
    b.goToBeams()
    b.select("beam", b.ids["si3"], "single")
    process(300)
    field = find(app, "beam.quick")
    _type(app, field, "Fe 6.4 MeV 3+ 45°")
    _shot(app, size, "1_beam_entry")
    _type(app, field, "Si 3")
    _shot(app, size, "1b_beam_error")
    _type(app, field, "Fe 6.4 MeV 3+ 45°")
    key(app, "Return")
    _scroll_to(app, "beam.charge", margin=260)
    _shot(app, size, "1c_beam_applied")
    b.undo()
    process()

    b.step = 0
    b.select("material", b.ids["coat"], "single")
    process(300)
    _scroll_to(app, "atom.0.O", margin=120)
    _shot(app, size, "2_element_table")
    m = b.ws.materials[b.ids["coat"]]
    atom = next(a for a in m.layers[0].material.atoms if a.symbol == "O")
    old, atom.ed_source = atom.ed_source, LONG
    b._refresh()
    process(300)
    _scroll_to(app, "atom.0.O", margin=120)
    src = find(app, "atom.0.O.source")
    p = src.mapToScene(QPointF(40, src.height() / 2)).toPoint()
    QTest.mouseMove(app.win, QPoint(p.x(), p.y() - 40))
    process(50)
    QTest.mouseMove(app.win, p)
    process(150)
    assert find(app, "material.sourceTip").isVisible()
    _shot(app, size, "2b_element_tooltip")
    QTest.mouseMove(app.win, QPoint(5, 5))
    atom.ed_source = old
    b._refresh()
    process()
    assert qml_env.messages == []


def main() -> int:
    if len(sys.argv) > 1:
        os.environ["SRIM_STUDIO_SHOT_DIR"] = str(Path(sys.argv[1]).resolve())
    os.chdir(ROOT)
    return pytest.main([__file__, "-q", "-p", "conftest", "-p", "no:cacheprovider",
                        "-o", "python_files=screenshot_leftovers.py", "--rootdir", str(ROOT), *sys.argv[2:]])


if __name__ == "__main__":
    sys.exit(main())
