"""配色（遊び要素）：22 の配色を設定・Ctrl+K から替えられ、保存され、どれでも画面が警告なく描ける。"""
import json
import re
from pathlib import Path

import pytest
from test_ui_shell import app_window, click, find, open_app, process  # noqa: F401

from srim_studio.app.backend import PALETTE_IDS, PALETTES
from srim_studio.app.qmlcheck import missing_glyphs
from srim_studio.core.config import load_config

PAL_JS = Path(__file__).resolve().parents[1] / "srim_studio" / "qml" / "Theme" / "palettes.js"


def _ratio(a, b):
    def lum(h):
        def ch(v):
            v /= 255
            return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
        r, g, b_ = (ch(int(h[i:i + 2], 16)) for i in (1, 3, 5))
        return 0.2126 * r + 0.7152 * g + 0.0722 * b_
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_generated_palettes_keep_contrast():
    sets = json.loads(re.search(r"var sets = (\{.*?\n\});", PAL_JS.read_text(encoding="utf-8"), re.S).group(1))
    assert len(sets) == 21 and len(PALETTES) == 22 and PALETTE_IDS[0] == "cherenkov"
    for pid, s in sets.items():
        for mode in ("light", "dark"):
            p = s[mode]
            assert _ratio(p["text"], p["surface"]) >= 4.5 and _ratio(p["text"], p["bg"]) >= 4.5, (pid, mode)
            assert _ratio(p["textMuted"], p["surface"]) >= 4.5 and _ratio(p["textMuted"], p["bg"]) >= 4.5, (pid, mode)
            assert _ratio(p["accentText"], p["accent"]) >= 4.5 and _ratio(p["signalText"], p["signal"]) >= 4.5, (pid, mode)
            assert _ratio(p["signalLine"], p["surface"]) >= 3.0 and _ratio(p["fieldBorder"], p["bg"]) >= 3.0, (pid, mode)


def test_pick_palette_in_settings_and_command(app_window):
    b = app_window.backend
    assert b.palette == "cherenkov"
    b.settingsRequested.emit()
    process(150)
    from test_ui_calc import scroll_to
    scroll_to(app_window, find(app_window, "settings.palette.kissaten"))
    click(app_window, find(app_window, "settings.palette.kissaten"))
    assert b.palette == "kissaten" and load_config().palette == "kissaten"
    theme = app_window.engine.singletonInstance("Theme", "Theme")
    assert theme.property("paletteId") == "kissaten"
    assert b.runCommand("view.nextPalette") == ""
    assert b.palette == PALETTE_IDS[PALETTE_IDS.index("kissaten") + 1]
    assert b.runCommand("view.palette.cherenkov") == "" and b.palette == "cherenkov"


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_every_palette_draws_clean(app_window, qml_env, theme):
    b = app_window.backend
    b.themeMode = theme
    for pid in PALETTE_IDS:
        b.setPalette(pid)
        process(30)
        assert qml_env.messages == [] and missing_glyphs(app_window.root) == [], pid
    b.setPalette("cherenkov")
