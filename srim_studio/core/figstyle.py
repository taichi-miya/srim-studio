"""研究の図の流儀（黒一色・マーカーで系列を分ける・グリッドなし・目盛り外向き・枠 4 辺・凡例は枠なし・題なし）。

論文用（3.5 in 幅・9 pt）とスライド用（6.4×4.8 in・20 pt）。300 dpi。
"""
from __future__ import annotations

PAPER = (3.5, 2.6, 9)      # 幅 in, 高さ in, 字 pt
SLIDE = (6.4, 4.8, 20)
SIZES = {"paper": PAPER, "slide": SLIDE}
DPI = 300
FONTS = ["Arial", "Yu Gothic", "Meiryo", "DejaVu Sans"]    # 凡例に日本語の材料名が入っても豆腐にしない
XLABEL = "Depth into the surface [µm]"
DPA = dict(marker="D", mfc="white", mec="black", color="black")
ION = dict(marker="o", mfc="black", mec="black", color="black")
SERIES = [("D", "white"), ("o", "black"), ("s", "white"), ("^", "black"),
          ("v", "white"), ("s", "black"), ("o", "white"), ("D", "black")]
HEADROOM = 1.35      # 縦軸の上の余白（凡例を山に重ねない）


def rc(kind: str) -> dict:
    _w, _h, pt = SIZES[kind]
    return {
        "font.family": FONTS, "font.size": pt,      # 一覧で渡すと、Arial に無い字だけ游ゴシックで描く
        "axes.labelsize": pt, "xtick.labelsize": pt, "ytick.labelsize": pt, "legend.fontsize": pt,
        "mathtext.default": "regular",
        "axes.grid": False, "axes.edgecolor": "black", "axes.labelcolor": "black", "axes.linewidth": 1,
        "xtick.direction": "out", "ytick.direction": "out", "xtick.color": "black", "ytick.color": "black",
        "lines.linewidth": 1, "lines.markersize": 3.5 if kind == "paper" else 7,
        "legend.frameon": False, "savefig.dpi": DPI, "figure.dpi": 100,
    }


def style_axes(ax) -> None:
    ax.grid(False)
    ax.tick_params(direction="out", colors="black")
    for s in ax.spines.values():
        s.set_visible(True)
        s.set_color("black")


def markevery(n: int) -> int:
    return max(1, n // 20)
