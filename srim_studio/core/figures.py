"""深さ分布の図を研究の流儀で書く（論文用・スライド用）。説明は図に書かず caption.txt へ。"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import figstyle as fs


@dataclass
class FigureData:
    depth_um: np.ndarray            # ビンの中心
    vac: np.ndarray                 # [1/(Å·ion)]
    ion: np.ndarray                 # [(atoms/cm³)/(atoms/cm²)]
    dpa: np.ndarray | None          # Φ があるとき
    at_pct: np.ndarray | None
    caption_en: str


def _canvas(fig) -> None:
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    FigureCanvasAgg(fig)


def draw_profile(data: FigureData, kind: str):
    """dpa（白抜きの菱形）と注入イオン（黒丸、右の軸）。Φ が無ければ空孔数とイオン分布。"""
    import matplotlib
    from matplotlib.figure import Figure
    from .outputs import PLOT_LOCK
    w, h, _pt = fs.SIZES[kind]
    x = np.asarray(data.depth_um, dtype=float)
    every = fs.markevery(len(x))
    with PLOT_LOCK, matplotlib.rc_context(fs.rc(kind)):    # rcParams はプロセス全体なので、描く間は鍵をかける
        fig = Figure(figsize=(w, h))
        _canvas(fig)
        ax = fig.subplots()
        ax2 = ax.twinx()
        if data.dpa is not None:
            y1, y2 = data.dpa, data.at_pct
            l1, l2 = "dpa", "Implanted ion"
            ax.set_ylabel("Damage [dpa]")
            ax2.set_ylabel("Implanted ion [at.%]")
        else:
            y1, y2 = data.vac, data.ion
            l1, l2 = "Vacancies", "Ion distribution"
            ax.set_ylabel("Vacancies [Å$^{-1}$ ion$^{-1}$]")
            ax2.set_ylabel("Ion distribution [cm$^{-1}$]")
        a = ax.plot(x, y1, markevery=every, label=l1, **fs.DPA)
        b = ax2.plot(x, y2, markevery=every, label=l2, **fs.ION)
        ax.set_xlabel(fs.XLABEL)
        for axis, y in ((ax, y1), (ax2, y2)):
            fs.style_axes(axis)
            top = float(np.nanmax(y)) if len(y) and np.isfinite(np.nanmax(y)) else 0.0
            axis.set_ylim(0, top * fs.HEADROOM if top > 0 else 1)     # 上に凡例の場所をあける
        ax.set_xlim(left=0)
        ax.legend(a + b, [l1, l2], loc="upper left")
        fig.tight_layout()
    return fig


def draw_analysis(x, dpa, at_pct, rep: tuple[float, float] | None):
    """分析の書き出しの 2 段の図（上 dpa、下 at.%）。代表の範囲は点線。論文用の幅。"""
    import matplotlib
    from matplotlib.figure import Figure
    from .outputs import PLOT_LOCK
    x = np.asarray(x, dtype=float)
    with PLOT_LOCK, matplotlib.rc_context(fs.rc("paper")):
        fig = Figure(figsize=(fs.PAPER[0], 4.6))
        _canvas(fig)
        top, bot = fig.subplots(2, 1, sharex=True)
        top.plot(x, dpa, markevery=fs.markevery(len(x)), **fs.DPA)
        bot.plot(x, at_pct, markevery=fs.markevery(len(x)), **fs.ION)
        top.set_ylabel("Damage [dpa]")
        bot.set_ylabel("Implanted ion [at.%]")
        bot.set_xlabel(fs.XLABEL)
        for ax in (top, bot):
            fs.style_axes(ax)
            ax.set_ylim(bottom=0)
            if rep is not None:
                for e in rep:
                    ax.axvline(e, color="black", linestyle=":", linewidth=0.8)
        top.set_xlim(left=0)
        fig.tight_layout()
    return fig


def draw_compare(series: list[dict], ylabel: str, x_max: float, y_max: float, kind: str = "paper"):
    """結果の重ね描き。系列はマーカーの形と塗りで分け（線はすべて黒の実線）、凡例は枠なし。"""
    import matplotlib
    from matplotlib.figure import Figure
    from .outputs import PLOT_LOCK
    w, h, _pt = fs.SIZES[kind]
    with PLOT_LOCK, matplotlib.rc_context(fs.rc(kind)):
        fig = Figure(figsize=(w, h))
        _canvas(fig)
        ax = fig.subplots()
        for i, s in enumerate(series):
            marker, face = fs.SERIES[i % len(fs.SERIES)]
            ax.plot(s["x"], s["y"], color="black", linestyle="-", marker=marker, mfc=face, mec="black",
                    markevery=fs.markevery(len(s["x"])), label=s["label"],
                    linewidth=1.5 if s.get("accent") else 1)
        ax.set_xlabel(fs.XLABEL)
        ax.set_ylabel(ylabel)
        ax.set_xlim(0, x_max)
        ax.set_ylim(0, y_max * fs.HEADROOM if y_max > 0 else 1)
        fs.style_axes(ax)
        ax.legend(loc="upper left")
        fig.tight_layout()
    return fig


def save(fig, path: Path, kind: str) -> None:
    """拡張子で形式を決める。JPEG は品質 95・白地、TIF は LZW 圧縮（画質を落とさない）。どれも 300 dpi。"""
    import matplotlib
    from .outputs import PLOT_LOCK
    ext = Path(path).suffix.lower()
    extra: dict = {}
    if ext in (".jpg", ".jpeg"):
        extra = {"pil_kwargs": {"quality": 95}, "facecolor": "white"}
    elif ext in (".tif", ".tiff"):
        extra = {"pil_kwargs": {"compression": "tiff_lzw"}}
    with PLOT_LOCK, matplotlib.rc_context(fs.rc(kind)):
        fig.savefig(path, dpi=fs.DPI, **extra)


def add_caption(folder: Path, name: str, text: str, file: str = "caption.txt") -> Path:
    p = Path(folder) / file
    with open(p, "a", encoding="utf-8") as f:
        f.write(f"{name}: {text}\n")
    return p


def write_figures(folder: Path, data: FigureData, stem: str | None = None, ext: str = "png") -> list[Path]:
    """論文用とスライド用。stem を渡すと <stem>_paper.<ext>・<stem>_slide.<ext>・<stem>_caption.txt
    （渡さなければ dpa_profile_*.png か vacancy_profile_*.png と caption.txt）。"""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    base = stem or ("dpa_profile" if data.dpa is not None else "vacancy_profile")
    cap = f"{stem}_caption.txt" if stem else "caption.txt"
    out = []
    for kind in ("paper", "slide"):
        p = folder / f"{base}_{kind}.{ext}"
        save(draw_profile(data, kind), p, kind)
        add_caption(folder, p.name, data.caption_en, cap)
        out.append(p)
    return out
