"""版ごとのスクリーンショットを、段ごとに横に並べた 1 枚にする（見比べ用）。

使い方: python scripts/compare_side_by_side.py 出力フォルダ 見出し1=フォルダ1 見出し2=フォルダ2 ... [--names 1_material_1440x900 ...]
  各フォルダから同じ名前の PNG を読み、半分の大きさで横に並べ、上に見出しを書く。書体は同梱の IBM Plex Sans JP。
"""
from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FONT = ROOT / "srim_studio" / "qml" / "fonts" / "IBMPlexSansJP" / "IBMPlexSansJP-Medium.ttf"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("versions", nargs="+", help="見出し=フォルダ")
    ap.add_argument("--names", nargs="+", default=["1_material_1440x900", "2_beam_1440x900", "3_calc_1440x900", "4_sequence_1440x900"])
    ap.add_argument("--scale", type=float, default=0.5)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    vers = [v.split("=", 1) for v in a.versions]
    font = ImageFont.truetype(str(FONT), 28)
    for name in a.names:
        ims = [Image.open(Path(d) / f"{name}.png").convert("RGB") for _, d in vers]
        w, h = (int(ims[0].width * a.scale), int(ims[0].height * a.scale))
        gap, head = 16, 52
        sheet = Image.new("RGB", (len(ims) * w + (len(ims) + 1) * gap, h + head + gap), (40, 42, 46))
        d = ImageDraw.Draw(sheet)
        for i, ((label, _), im) in enumerate(zip(vers, ims)):
            x = gap + i * (w + gap)
            d.text((x, 12), label, font=font, fill=(240, 240, 240))
            sheet.paste(im.resize((w, h), Image.LANCZOS), (x, head))
        sheet.save(out / f"並べ_{name}.png")
        print(out / f"並べ_{name}.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
