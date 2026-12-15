"""導線の画面（ビームと計算）のスクリーンショット（offscreen・偽の Runner。SRIM は要らない）。

使い方: python scripts/screenshot_flow.py [ファイル名の頭（既定 なし）]
  docs/screenshots/{頭}{light,dark}_beam_flow.png（SiO₂ に 3 MeV Si・入射角 7°）と
  {頭}{light,dark}_calc_lanes.png（その計算を見積もったあと。同時に走る列とチャンク）を書く。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_SCALE_FACTOR", "2")

import pytest  # noqa: E402

if __name__ != "__main__":
    from test_ui_calc import estimate_all, runners  # noqa: E402,F401
    from test_ui_material import mid_of  # noqa: E402
    from test_ui_shell import app_window, no_qt_messages, open_app, process  # noqa: E402,F401

THEMES = ["light", "dark"]


def _shot(app, theme: str, name: str) -> None:
    out = ROOT / "docs" / "screenshots"
    out.mkdir(parents=True, exist_ok=True)
    app.backend.themeMode = theme
    process(600)
    prefix = os.environ.get("SRIM_STUDIO_SHOT_PREFIX", "")
    assert app.win.grabWindow().save(str(out / f"{prefix}{theme}_{name}.png"))


@pytest.mark.parametrize("theme", THEMES)
def test_beam_and_calc(app_window, runners, qtbot, theme):
    b = app_window.backend
    b.select("material", mid_of(b, "SiO2"), "single")
    bid = next(iter(b.ws.beams))
    b.select("beam", bid, "single")
    b.edit("beam", [bid], "angle_deg", "7")
    process()
    _shot(app_window, theme, "beam_flow")
    b.select("material", mid_of(b, "SiO2"), "single")
    b.select("beam", bid, "single")
    b.createCalcs([mid_of(b, "SiO2")], [bid])
    b.edit("calc", b.selection, "n_ions", "30000")
    process()
    estimate_all(app_window, qtbot)
    _shot(app_window, theme, "calc_lanes")


@pytest.mark.parametrize("theme", THEMES)
def test_narrow_ratio_and_pick(app_window, theme):
    """いちばん狭い窓（1280 × 800）で、2 層目を「元素と比」で選んでいるところと、層に材料を入れる帯。"""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest
    from test_ui_shell import find
    app, b = app_window, app_window.backend
    app.win.setWidth(1280)
    app.win.setHeight(800)
    mid = b.create("material")
    b.setLayerFormula(mid, 0, "SiO2")
    b.addLayer(mid)
    b.setLayerComposition(mid, 1, ["Al", "O"], [2, 3], "at")
    b.addLayer(mid)
    b.setFocusPath(["material", mid, 2])
    process(200)
    app.win.contentItem().forceActiveFocus()
    seg = find(app, "material.compMode")
    p = seg.mapToScene(QPointF(seg.width() * 0.75, seg.height() / 2)).toPoint()
    QTest.mouseClick(app.win, Qt.LeftButton, Qt.NoModifier, p)
    process(200)
    _shot(app, theme, "narrow_ratio")
    b.setFocusPath(["material", mid, 1])
    b.startLayerPick(mid, 2)
    process(200)
    _shot(app, theme, "narrow_pick")


def main() -> int:
    if len(sys.argv) > 1:
        os.environ["SRIM_STUDIO_SHOT_PREFIX"] = sys.argv[1]
    os.chdir(ROOT)
    return pytest.main([__file__, "-q", "-p", "conftest", "-p", "no:cacheprovider",
                        "-o", "python_files=screenshot_flow.py", "--rootdir", str(ROOT)])


if __name__ == "__main__":
    sys.exit(main())
