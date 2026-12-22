"""配色（遊び要素）の見本：22 の配色それぞれで材料の段を撮り、1 枚に並べる（offscreen・偽の Runner。SRIM は動かさない）。

使い方: python scripts/shoot_palettes.py 出力フォルダ [light|dark ...]
  各配色の 1440×900 を palette_<テーマ>_<id>.png に書き、縮小して 4 列に並べた 一覧_<テーマ>.png を作る。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "scripts")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_SCALE_FACTOR", "1")

import pytest  # noqa: E402

if __name__ != "__main__":
    from screenshot_ia2 import ia2  # noqa: E402,F401
    from test_ui_shell import open_app, process  # noqa: E402,F401


def _out() -> Path:
    p = Path(os.environ["SRIM_PALETTE_SHOT_DIR"])
    p.mkdir(parents=True, exist_ok=True)
    return p


def test_shoot(ia2):
    from PIL import Image, ImageDraw, ImageFont
    from srim_studio.app.backend import palette_list
    b = ia2.backend
    font = ImageFont.truetype(str(ROOT / "srim_studio" / "qml" / "fonts" / "IBMPlexSansJP" / "IBMPlexSansJP-Medium.ttf"), 22)
    for theme in os.environ.get("SRIM_PALETTE_THEMES", "light").split(","):
        b.themeMode = theme
        b.step = 0
        b.select("material", b.ids["coat"], "single")
        process(400)
        thumbs = []
        for p in palette_list():
            b.setPalette(p["id"])
            process(250)
            ia2.win.setProperty("noticeShown", False)
            process(60)
            img = ia2.win.grabWindow()
            path = _out() / f"palette_{theme}_{p['id']}.png"
            assert img.save(str(path))
            thumbs.append((p, Image.open(path).convert("RGB")))
        cols, w, h, head = 4, 480, 300, 40
        rows = (len(thumbs) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * (w + 12) + 12, rows * (h + head + 12) + 12), (30, 31, 34))
        d = ImageDraw.Draw(sheet)
        for i, (p, im) in enumerate(thumbs):
            x, y = 12 + (i % cols) * (w + 12), 12 + (i // cols) * (h + head + 12)
            for j, c in enumerate(p["colors"]):
                d.ellipse((x + j * 18, y + 8, x + j * 18 + 22, y + 30), fill=c, outline=(255, 255, 255))
            d.text((x + 74, y + 6), p["name"], font=font, fill=(235, 235, 235))
            sheet.paste(im.resize((w, h), Image.LANCZOS), (x, y + head))
        sheet.save(_out() / f"一覧_{theme}.png")
    b.setPalette("cherenkov")


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    os.environ["SRIM_PALETTE_SHOT_DIR"] = str(Path(sys.argv[1]).resolve())
    os.environ["SRIM_PALETTE_THEMES"] = ",".join(sys.argv[2:] or ["light", "dark"])
    os.chdir(ROOT)
    return pytest.main([__file__, "-q", "-p", "conftest", "-p", "no:cacheprovider",
                        "-o", "python_files=shoot_palettes.py", "--rootdir", str(ROOT)])


if __name__ == "__main__":
    raise SystemExit(main())
