"""ビームの画面の作り直し（2026-12-15）のスクリーンショット（offscreen、偽の Runner。SRIM は動かさない）。

使い方: python scripts/screenshot_beam.py [出力フォルダ（既定 docs/screenshots）]
  明るい・暗いテーマ × 1440×900 と 1280×800 で beam_{テーマ}_{幅}x{高さ}_{名前}.png を書く（1 倍の画素）：
  1_default（名前の直下に値・イオン数）・2_typing（名前の欄に「Fe 6.4 MeV 3+ 45°」を打ったところ）・
  3_periodic（周期表を開き、矢印キーで Xe へ）・4_unit（エネルギーの単位の一覧を開いたところ）・
  5_degrader（「ディグレーダー」を入れて節まで回ったところ）。
  状態は screenshot_ia2.py の ia2（見本と同じ並び）。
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


def _shot(app, theme, size, name):
    from srim_studio.app.qmlcheck import missing_glyphs
    w, h = size
    process(350)
    assert missing_glyphs(app.root) == []
    assert app.win.grabWindow().save(str(_out() / f"beam_{theme}_{w}x{h}_{name}.png"))


def _type(app, field, text):
    from srim_studio.app.qmlcheck import walk
    field.forceActiveFocus()
    process()
    next(it for it in walk(field) if it.inherits("QQuickTextInput")).setProperty("text", text)
    process(150)


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("size", SIZES, ids=["1440", "1280"])
def test_beam_page(ia2, size, theme, qml_env):
    from PySide6.QtCore import Qt
    from test_ui_shell import click, find, key
    app, b = ia2, ia2.backend
    b.themeMode = theme
    app.win.setWidth(size[0])
    app.win.setHeight(size[1])
    process(300)
    app.win.setProperty("noticeShown", False)
    b.step = 0
    b.select("material", b.ids["coat"], "single")
    b.goToBeams()
    b.select("beam", b.ids["si3"], "single")
    process(300)
    _shot(app, theme, size, "1_default")

    field = find(app, "beam.quick")
    _type(app, field, "Fe 6.4 MeV 3+ 45°")
    _shot(app, theme, size, "2_typing")
    _type(app, field, "")
    find(app, "beam.ion").forceActiveFocus()
    process()

    click(app, find(app, "beam.periodicButton"))
    for k in (Qt.Key_Down, Qt.Key_Down, Qt.Key_Right, Qt.Key_Right, Qt.Key_Right, Qt.Key_Right, Qt.Key_Right, Qt.Key_Right):
        key(app, k)
    _shot(app, theme, size, "3_periodic")
    key(app, Qt.Key_Escape)
    assert not find(app, "beam.ionPopup").property("open")

    click(app, find(app, "beam.energyUnit"))
    _shot(app, theme, size, "4_unit")
    key(app, Qt.Key_Escape)

    click(app, find(app, "beam.useDegrader"))
    process(500)
    _shot(app, theme, size, "5_degrader")
    b.undo()
    process()
    assert qml_env.messages == []


def main() -> int:
    if len(sys.argv) > 1:
        os.environ["SRIM_STUDIO_SHOT_DIR"] = str(Path(sys.argv[1]).resolve())
    os.chdir(ROOT)
    return pytest.main([__file__, "-q", "-p", "conftest", "-p", "no:cacheprovider",
                        "-o", "python_files=screenshot_beam.py", "--rootdir", str(ROOT), *sys.argv[2:]])


if __name__ == "__main__":
    sys.exit(main())
