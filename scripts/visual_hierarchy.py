"""画面の「どこが目立つか」を 3 つの見方で出す（スクリーンショットの PNG から。アプリは動かさない）。

使い方: python scripts/visual_hierarchy.py 出力フォルダ 画像.png [画像.png ...] [--regions metrics.json] [--accent #RRGGBB ...]
  1. ぼかし（目を細めて見る）：細部を消して、面の明暗と色の塊だけを残す → *_blur.png
  2. 目が向く場所の予測：spectral residual（Hou & Zhang 2007）の顕著性マップを重ねる → *_saliency.png
     領域ごとの顕著性の取り分（%）も出す（1440×900 の骨格：左の履歴・上端・段の案内・上の帯・編集・下端の帯・右・ステータスバー）
  3. 強調色（明るいテーマの accent #2B3F86）の画素がどの領域にどれだけあるか
  結果は visual.json と画像。顕著性は写真向けの手法で、UI では「最初に目が行きやすい場所」の目安にとどまる。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ACCENT = np.array([0x2B, 0x3F, 0x86], dtype=float)


def regions(w: int, h: int, inspector: bool) -> dict:
    """Main.qml・SetupFrame.qml の寸法（論理 px）。画像の倍率に合わせて広げる。"""
    s = w / 1440
    cx1 = (1440 - 369) if inspector else 1440
    r = {"左の履歴": (0, 40, 272, 868), "上端（タブ）": (0, 0, 1440, 40), "段の案内": (273, 40, cx1, 84),
         "上の帯（模式図と棚）": (273, 84, cx1, 313), "編集（中身）": (273, 313, cx1, 812), "下端の帯（主ボタン）": (273, 812, cx1, 868),
         "ステータスバー": (0, 868, 1440, 900)}
    if inspector:
        r["右のインスペクター"] = (cx1, 40, 1440, 868)
    return {k: tuple(int(round(v * s)) for v in box) for k, box in r.items()}


def spectral_residual(gray: np.ndarray) -> np.ndarray:
    small = np.asarray(Image.fromarray(gray).resize((160, 100), Image.BILINEAR), dtype=float)
    f = np.fft.fft2(small)
    amp, phase = np.log(np.abs(f) + 1e-9), np.angle(f)
    k = np.ones((3, 3)) / 9
    pad = np.pad(amp, 1, mode="edge")
    avg = sum(pad[i:i + amp.shape[0], j:j + amp.shape[1]] * k[i, j] for i in range(3) for j in range(3))
    sal = np.abs(np.fft.ifft2(np.exp(amp - avg + 1j * phase))) ** 2
    img = Image.fromarray((sal / sal.max() * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2.5))
    img = img.resize((gray.shape[1], gray.shape[0]), Image.BILINEAR)
    out = np.asarray(img, dtype=float)
    return out / (out.max() or 1)


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("images", nargs="+")
    ap.add_argument("--regions", help="measure_ui_metrics.py の metrics.json（領域を部品の名前から取る）")
    ap.add_argument("--accent", action="append", help="強調色（#RRGGBB、何度でも）。既定は今の版の #2B3F86")
    a = ap.parse_args()
    out = Path(a.out)
    accents = [np.array([int(h.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)], dtype=float) for h in (a.accent or ["#2B3F86"])]
    known = json.loads(Path(a.regions).read_text(encoding="utf-8")) if a.regions else {}
    out.mkdir(parents=True, exist_ok=True)
    result = {}
    for p in map(Path, a.images):
        im = Image.open(p).convert("RGB")
        w, h = im.size
        rgb = np.asarray(im, dtype=float)
        xl = int(round(w * 1071 / 1440))                      # インスペクターの左の縦線（Theme.line）があるか
        col = rgb[int(h * 0.15):int(h * 0.9), xl - 1:xl + 2].reshape(-1, 3)
        inspector = bool((np.linalg.norm(col - np.array([0xDF, 0xDC, 0xD6]), axis=1) < 12).mean() > 0.3)
        blur = im.filter(ImageFilter.GaussianBlur(w / 160))
        blur.save(out / f"{p.stem}_blur.png")
        bl = np.asarray(blur.convert("L"), dtype=float)
        edge = float(np.abs(np.diff(bl, axis=0)).mean() + np.abs(np.diff(bl, axis=1)).mean())   # ぼかしても残る境目の強さ
        sal = spectral_residual(np.asarray(im.convert("L")))
        heat = np.zeros_like(rgb)
        heat[..., 0] = 255 * sal
        heat[..., 2] = 255 * (1 - sal) * 0.3
        Image.fromarray(np.clip(rgb * 0.45 + heat * 0.55, 0, 255).astype(np.uint8)).save(out / f"{p.stem}_saliency.png")
        acc = np.zeros(rgb.shape[:2], dtype=bool)
        for c in accents:
            acc |= np.linalg.norm(rgb - c, axis=2) < 40
        key = p.stem.rsplit("_", 1)[0] + "@" + p.stem.rsplit("_", 1)[1]
        regs = {k: tuple(v) for k, v in known[key]["regions"].items()} if key in known and "regions" in known[key] else regions(w, h, inspector)
        tot_sal, tot_acc = sal.sum(), max(acc.sum(), 1)
        rows = {}
        for name, (x0, y0, x1, y1) in regs.items():
            area = (x1 - x0) * (y1 - y0) / (w * h)
            share = sal[y0:y1, x0:x1].sum() / tot_sal
            rows[name] = {"面積%": round(100 * area, 1), "顕著性%": round(100 * share, 1),
                          "面積あたり": round(share / area, 2) if area else None,
                          "強調色%": round(100 * acc[y0:y1, x0:x1].sum() / tot_acc, 1)}
        dens = [r["面積あたり"] for r in rows.values() if r["面積あたり"]]
        result[p.name] = {"inspector": bool(inspector), "accent_px": int(acc.sum()), "blur_edge": round(edge, 3),
                          "saliency_spread": round(float(np.std(dens)), 2), "regions": rows}
    (out / "visual.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    for name, v in result.items():
        print(f"\n== {name}（強調色 {v['accent_px']} px・ぼかしの境目 {v['blur_edge']}・顕著性のばらつき {v['saliency_spread']}）")
        print("領域 | 面積% | 顕著性% | 面積あたり | 強調色%")
        for k, r in sorted(v["regions"].items(), key=lambda kv: -kv[1]["顕著性%"]):
            print(f"{k} | {r['面積%']} | {r['顕著性%']} | {r['面積あたり']} | {r['強調色%']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
