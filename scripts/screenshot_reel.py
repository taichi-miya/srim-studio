"""design/reel の全部の段のスクリーンショット（offscreen、偽の Runner。SRIM は動かさない）。

使い方: python scripts/screenshot_reel.py [出力フォルダ（既定 docs/screenshots）]
  両テーマ × 1440×900 と 1280×800 で、準備の 4 段・材料の値の候補（密度の欄を押したところ）・結合エネルギーの SRIM の既定値・
  分析（右の欄を開いたところも）・設定・ペインの幅の両端・ディグレーダー（ビーム・リングの強調・計算・分析）を reel_{light,dark}_{幅}x{高さ}_{番号}_{名前}.png に書く（1 倍の画素）。
  1280×800 では右の欄が中央に重なる（1440 未満の決まり）。元素のデータは screenshot_ia2.py と同じ ATOMDATA を読むだけ。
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
    from screenshot_degrader import deg  # noqa: E402,F401
    from screenshot_ia2 import ia2  # noqa: E402,F401
    from test_ui_shell import open_app, process  # noqa: E402,F401

from screenshot_ia2 import _out  # noqa: E402

THEMES = ["light", "dark"]
SIZES = [(1440, 900), (1280, 800)]


def _size(app, w, h):
    app.win.setWidth(w)
    app.win.setHeight(h)
    process(300)


def _shot(app, theme, size, name):
    app.backend.themeMode = theme
    process(400)
    app.win.setProperty("noticeShown", False)      # 途中の一言（見積もりが終わりました など）は写さない
    process(100)
    w, h = size
    assert app.win.grabWindow().save(str(_out() / f"reel_{theme}_{w}x{h}_{name}.png"))


def _scroll_to(app, name, margin=16):
    from PySide6.QtCore import QPointF
    from test_ui_shell import find
    it = find(app, name)
    p = it.parentItem()
    while p is not None and p.property("contentY") is None:
        p = p.parentItem()
    if p is not None:
        y = it.mapToItem(p.property("contentItem"), QPointF(0, 0)).y()
        p.setProperty("contentY", max(0.0, y - margin))
    process(200)


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("size", SIZES, ids=["1440", "1280"])
def test_steps(ia2, theme, size, qml_env):
    from test_ui_shell import click, find
    app, b = ia2, ia2.backend
    _size(app, *size)
    b.step = 0
    b.select("material", b.ids["coat"], "single")
    _shot(app, theme, size, "1_material")
    click(app, find(app, "material.density.0"))     # 密度の欄を押す：右に文献の値（1280 では中央に重ねる）
    process(300)
    _shot(app, theme, size, "1b_material_values")
    b.select("material", b.ids["coat"], "single")
    b.setFocusField(["material", b.ids["coat"], 1, "O"], "lattice")    # 結合エネルギー：SRIM の既定値の札と ⓘ
    process(300)
    find(app, "inspector.bindingSourceNote").setProperty("infoOpen", True)
    process(200)
    _shot(app, theme, size, "1c_material_binding_default")
    b.select("material", b.ids["coat"], "single")
    b.goToBeams()
    b.select("beam", b.ids["si3"], "single")
    _shot(app, theme, size, "2_beam")
    b.step = 2
    b.select("calc", b.ids["ids1"][1], "single")
    process(300)
    _shot(app, theme, size, "3_calc")
    b.step = 3
    b.select("calc", b.ids["ids1"][1], "single")
    _shot(app, theme, size, "4_sequence")
    b.step = 0
    h = b.seq.history
    b.openResult(h[0]["batches"][0]["resultId"], 0)
    b.analysis.setPhi("1e16")
    process(400)
    _shot(app, theme, size, "5_analysis")
    b.setInspectorShown(True)                       # 照射の計画（右の欄）を開いたところ。1280 では見出しの下に重ねる
    process(200)
    _shot(app, theme, size, "5b_analysis_panel")
    b.mode = "setup"
    b.settingsRequested.emit()
    process(200)
    _scroll_to(app, "settings.runSection", 170)     # 上の SRIM・作業フォルダの欄はテストの一時フォルダ（利用者名を含む）なので写さない
    _shot(app, theme, size, "6_settings")
    app.win.setProperty("settingsOpen", False)
    # ペインの幅の両端（つまみで変える。左 220〜440・右 320〜640、中央は 640 より狭くしない）
    b.step = 0
    b.select("material", b.ids["coat"], "single")
    b.setFocusField(["material", b.ids["coat"], 0], "density")
    for name, lw, rw in (("10_panes_min", 220, 320), ("10b_panes_max", 440, 640)):
        b.setPaneWidth("left", lw)
        b.setPaneWidth("right", rw)
        process(300)
        _shot(app, theme, size, name)
    b.resetPaneWidth("left")
    b.resetPaneWidth("right")
    assert qml_env.messages == []


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("size", SIZES, ids=["1440", "1280"])
def test_degrader(deg, theme, size, qml_env):
    from pathlib import Path as P
    app, b = deg, deg.backend
    _size(app, *size)
    b.goToBeams()
    b.select("beam", b.ids["he"], "single")
    process(300)
    _scroll_to(app, "beam.degraderSection")
    _shot(app, theme, size, "7_degrader_editor")
    from test_ui_shell import find
    find(app, "beam.degraderEditor").setProperty("sel", 1)      # 表で Al 5 µm を選ぶ：リングと帯の強調（青）
    _scroll_to(app, "degrader.addFoil")
    _shot(app, theme, size, "7b_degrader_ring")
    b.step = 2
    b.select("calc", b.ids["cid2"], "single")
    process(400)
    _shot(app, theme, size, "8_degrader_calc")
    b.mode = "analysis"
    rid = next(r.id for r in b._results.values() if P(r.path).name == "combined")
    b.openResult(rid, 0)
    b.analysis.setPhi("1e16")
    process(400)
    _scroll_to(app, "analysis.degrader")
    _shot(app, theme, size, "9_degrader_analysis")
    b.mode = "setup"
    assert qml_env.messages == []


def main() -> int:
    if len(sys.argv) > 1:
        os.environ["SRIM_STUDIO_SHOT_DIR"] = str(Path(sys.argv[1]).resolve())
    os.chdir(ROOT)
    return pytest.main([__file__, "-q", "-p", "conftest", "-p", "no:cacheprovider",
                        "-o", "python_files=screenshot_reel.py", "--rootdir", str(ROOT), *sys.argv[2:]])


if __name__ == "__main__":
    sys.exit(main())
