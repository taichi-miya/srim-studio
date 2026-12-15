"""画面のスクリーンショットを撮る（offscreen、偽の Runner と合成の結果。SRIM は要らない）。

使い方: python scripts/screenshot_app.py [出力フォルダ（既定 docs/screenshots）]
  両テーマ × 材料・見積もり・比較・比較（左を閉じた状態）・分析・パレットを
  {light,dark}_{material,estimate,compare,compare_rail,analysis,palette}.png に書く（docs/mockups/ と同じ名前）。
  中身は tests/ の画面テストの土台（fixture）をそのまま使うので、pytest で走らせる。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_SCALE_FACTOR", "2")   # 見本（docs/mockups）と同じ 2 倍の画素で撮る

import pytest  # noqa: E402

if __name__ != "__main__":   # pytest が読み込んだとき（テストの土台を借りる）
    from test_ui_calc import estimate_all, make_calcs, runners  # noqa: E402,F401
    from test_ui_material import click_atom, mid_of, settle  # noqa: E402
    from test_ui_result import open_flow, one_result, one_result_phi, one_result_plan, two_results  # noqa: E402,F401
    from test_ui_shell import app_window, click, find, key, no_qt_messages, open_app, process  # noqa: E402,F401

THEMES = ["light", "dark"]


def _out() -> Path:
    p = Path(os.environ.get("SRIM_STUDIO_SHOT_DIR") or ROOT / "docs" / "screenshots")
    p.mkdir(parents=True, exist_ok=True)
    return p


def _shot(app, theme: str, name: str) -> None:
    app.backend.themeMode = theme
    process(500)
    assert app.win.grabWindow().save(str(_out() / f"{theme}_{name}.png"))


@pytest.mark.parametrize("theme", THEMES)
def test_material(app_window, theme):
    b = app_window.backend
    b.select("material", mid_of(b, "SiO2"), "single")
    process()
    click_atom(app_window, "O")
    settle(app_window)
    _shot(app_window, theme, "material")


@pytest.mark.parametrize("theme", THEMES)
def test_estimate(app_window, runners, qtbot, theme):
    make_calcs(app_window.backend, ["SiO2", "Al2O3", "YAG"], [30000, 30000, 10000])
    process()
    estimate_all(app_window, qtbot)
    _shot(app_window, theme, "estimate")


@pytest.mark.parametrize("theme", THEMES)
def test_compare(two_results, theme):
    _shot(two_results, theme, "compare")
    key(two_results, "Ctrl+B")
    _shot(two_results, theme, "compare_rail")
    key(two_results, "Ctrl+B")


@pytest.mark.parametrize("theme", THEMES)
def test_analysis(one_result_plan, theme):
    open_flow(one_result_plan)
    _shot(one_result_plan, theme, "analysis")


@pytest.mark.parametrize("theme", THEMES)
def test_palette(app_window, theme):
    b = app_window.backend          # 見本と同じく、SiO₂ の O を選んだ状態で開く（選んだ物への操作が並ぶ）
    b.select("material", mid_of(b, "SiO2"), "single")
    process()
    click_atom(app_window, "O")
    settle(app_window)
    key(app_window, "Ctrl+K")
    _shot(app_window, theme, "palette")
    key(app_window, "Escape")


def main() -> int:
    if len(sys.argv) > 1:
        os.environ["SRIM_STUDIO_SHOT_DIR"] = str(Path(sys.argv[1]).resolve())
    os.chdir(ROOT)
    return pytest.main([__file__, "-q", "-p", "conftest", "-p", "no:cacheprovider",
                        "-o", "python_files=screenshot_app.py", "--rootdir", str(ROOT)])


if __name__ == "__main__":
    sys.exit(main())
