"""材料の画面と断面図のスクリーンショット（多層の材料。offscreen・偽の Runner。SRIM は要らない）。

使い方: python scripts/screenshot_layers.py [ファイル名の頭（既定 なし）]
  docs/screenshots/{頭}{light,dark}_material_layers.png（窓全体）と
  {頭}{light,dark}_crosssection.png（断面図だけ切り出し）を書く。直す前は「before_」を付けて撮る。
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
    from test_ui_shell import app_window, find, no_qt_messages, open_app, process  # noqa: E402,F401

THEMES = ["light", "dark"]
LAYERS = [("SiO2", 0.05), ("Al2O3", 1.5), ("Si", 4.0)]


def _out() -> Path:
    p = ROOT / "docs" / "screenshots"
    p.mkdir(parents=True, exist_ok=True)
    return p


def build_stack(b) -> str:
    """表面から SiO₂ 0.05 µm・Al₂O₃ 1.5 µm・Si 4 µm の 3 層の材料を作り、層 2 を選ぶ。"""
    mid = b.create("material")
    b.edit("material", [mid], "name", "多層の試料")
    for i, (f, w) in enumerate(LAYERS):
        if i:
            b.addLayer(mid)
        b.setLayerFormula(mid, i, f)
        b.edit("material", [mid], f"layer{i}.width_um", w)
    b.setFocusPath(["material", mid, 1])
    return mid


@pytest.mark.parametrize("theme", THEMES)
def test_layers(app_window, theme):
    b = app_window.backend
    build_stack(b)
    process(100)
    app_window.win.contentItem().forceActiveFocus()      # 作った直後の名前の欄から外す
    b.themeMode = theme
    process(600)
    prefix = os.environ.get("SRIM_STUDIO_SHOT_PREFIX", "")
    img = app_window.win.grabWindow()
    assert img.save(str(_out() / f"{prefix}{theme}_material_layers.png"))
    stack = find(app_window, "material.stack")
    from PySide6.QtCore import QPointF, QRect
    dpr = img.width() / app_window.win.width()        # 2 倍の画素で撮っている
    p = stack.mapToScene(QPointF(0, 0))
    pad = 8
    r = QRect(int((p.x() - pad) * dpr), int((p.y() - pad) * dpr), int((stack.width() + 2 * pad) * dpr),
              int((stack.height() + 2 * pad) * dpr))
    assert img.copy(r).save(str(_out() / f"{prefix}{theme}_crosssection.png"))


def main() -> int:
    if len(sys.argv) > 1:
        os.environ["SRIM_STUDIO_SHOT_PREFIX"] = sys.argv[1]
    os.chdir(ROOT)
    return pytest.main([__file__, "-q", "-p", "conftest", "-p", "no:cacheprovider",
                        "-o", "python_files=screenshot_layers.py", "--rootdir", str(ROOT)])


if __name__ == "__main__":
    sys.exit(main())
