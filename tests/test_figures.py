from pathlib import Path

import numpy as np
import pytest
from matplotlib import font_manager
from PIL import Image

from srim_studio import i18n
from srim_studio.core import figstyle
from srim_studio.core.figures import FigureData, draw_profile, write_figures


def _fd(dpa: bool) -> FigureData:
    x = np.linspace(0.01, 1.99, 100)
    vac = np.exp(-((x - 1.4) / 0.2) ** 2) * 0.3 + 0.03
    ion = np.exp(-((x - 1.45) / 0.1) ** 2) * 1e4
    return FigureData(x, vac, ion, vac * 3 if dpa else None, ion * 1e-5 if dpa else None,
                      "Si 3 MeV into SiC; K-P; fluence 1e15 ions/cm2.")


def test_paper_and_slide_files(tmp_path):
    out = write_figures(tmp_path, _fd(dpa=True))
    assert {p.name for p in out} == {"dpa_profile_paper.png", "dpa_profile_slide.png"}
    cap = (tmp_path / "caption.txt").read_text(encoding="utf-8")
    assert "dpa_profile_paper.png: Si 3 MeV into SiC" in cap and "dpa_profile_slide.png:" in cap
    with Image.open(tmp_path / "dpa_profile_paper.png") as im:      # 3.5 in × 300 dpi
        assert abs(im.size[0] - 1050) <= 2 and abs(im.info["dpi"][0] - 300) < 1
    with Image.open(tmp_path / "dpa_profile_slide.png") as im:
        assert abs(im.size[0] - 1920) <= 2
    v = write_figures(tmp_path / "v", _fd(dpa=False))
    assert {p.name for p in v} == {"vacancy_profile_paper.png", "vacancy_profile_slide.png"}


def test_style_rules_paper():
    fig = draw_profile(_fd(dpa=True), "paper")
    left, right = fig.axes
    assert left.get_title() == "" and right.get_title() == ""
    assert left.get_xlabel() == figstyle.XLABEL == "Depth into the surface [µm]"
    assert left.get_ylabel() == "Damage [dpa]" and right.get_ylabel() == "Implanted ion [at.%]"
    lines = [ln for ax in fig.axes for ln in ax.get_lines()]
    assert sorted(ln.get_marker() for ln in lines) == ["D", "o"]
    dpa_line = next(ln for ln in lines if ln.get_marker() == "D")
    assert dpa_line.get_markerfacecolor() in ("white", "w") and dpa_line.get_color() == "black"
    assert all(ln.get_linewidth() == 1 for ln in lines)
    for ax in fig.axes:
        assert not any(gl.get_visible() for gl in ax.get_xgridlines() + ax.get_ygridlines())
        assert all(s.get_visible() for s in ax.spines.values())
    leg = left.get_legend()
    assert leg is not None and not leg.get_frame_on()
    assert left.xaxis.label.get_fontsize() == 9


def test_slide_font_is_20():
    fig = draw_profile(_fd(dpa=False), "slide")
    assert fig.axes[0].xaxis.label.get_fontsize() == 20
    assert fig.axes[0].get_ylabel().startswith("Vacancies")


def test_markevery_thins_markers():
    assert figstyle.markevery(100) == 5 and figstyle.markevery(10) == 1


def test_profile_png_in_paper_style(tmp_path):
    from srim_studio.core import outputs
    p = {"depth_um": list(np.linspace(0.02, 2.0, 100)), "vac_per_A_ion": list(np.linspace(0.03, 0.3, 100)),
         "ion_dist": list(np.linspace(0, 1e4, 100))}
    outputs._write_png(tmp_path / "profile.png", p)
    with Image.open(tmp_path / "profile.png") as im:
        assert abs(im.size[0] - 1050) <= 2 and abs(im.info["dpi"][0] - 300) < 1


def test_compare_figure_uses_markers_not_dashes():
    from srim_studio.core.figures import draw_compare
    series = [{"x": [0.1, 0.2, 0.3], "y": [1, 2, 1], "label": "A", "accent": True},
              {"x": [0.1, 0.2, 0.3], "y": [2, 3, 2], "label": "B（日本語）", "accent": False}]
    fig = draw_compare(series, "Damage [dpa]", 0.4, 4.0, "paper")
    ax = fig.axes[0]
    assert [ln.get_marker() for ln in ax.get_lines()] == ["D", "o"]
    assert {ln.get_linestyle() for ln in ax.get_lines()} == {"-"}
    assert ax.get_title() == "" and not ax.get_legend().get_frame_on()
    assert ax.get_xlabel() == figstyle.XLABEL


def test_analysis_figure_two_panels_no_title():
    from srim_studio.core.figures import draw_analysis
    x = np.linspace(0.01, 1.99, 100)
    fig = draw_analysis(x, x * 2, x * 0.1, (0.3, 1.2))
    top, bot = fig.axes
    assert top.get_title() == "" and top.get_ylabel() == "Damage [dpa]"
    assert bot.get_ylabel() == "Implanted ion [at.%]" and bot.get_xlabel() == figstyle.XLABEL
    assert top.get_lines()[0].get_marker() == "D" and bot.get_lines()[0].get_marker() == "o"


def test_concurrent_drawing_keeps_each_figure_size_and_restores_rc():
    import threading
    import matplotlib
    before = dict(matplotlib.rcParams)
    got = {}

    def run(kind, k):
        fig = draw_profile(_fd(dpa=True), kind)
        got[k] = (kind, fig.axes[0].xaxis.label.get_fontsize())
    ts = [threading.Thread(target=run, args=("paper" if i % 2 else "slide", i)) for i in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert all(size == (9 if kind == "paper" else 20) for kind, size in got.values())
    assert matplotlib.rcParams["font.size"] == before["font.size"]
    assert matplotlib.rcParams["lines.markersize"] == before["lines.markersize"]


def test_compare_distinguishes_up_to_eight_series():
    from srim_studio.core.figures import draw_compare
    series = [{"x": [0.1, 0.2], "y": [i, i + 1], "label": f"S{i}", "accent": False} for i in range(8)]
    lines = draw_compare(series, "Damage [dpa]", 0.3, 9, "paper").axes[0].get_lines()
    assert len({(ln.get_marker(), ln.get_markerfacecolor()) for ln in lines}) == 8


@pytest.mark.parametrize("lang", ["ja", "en", "ko"])
def test_font_order_unchanged_except_chinese(lang):
    i18n.set_language(lang)
    assert figstyle.rc("paper")["font.family"] == ["Arial", "Yu Gothic", "Meiryo", "Malgun Gothic", "Microsoft YaHei", "DejaVu Sans"]


@pytest.mark.parametrize("lang, words", [
    ("zh", ["高纯", "单晶硅", "熔融石英", "辐照损伤层", "単結晶シリコン"]),       # 日本語の名前の材料が混ざっても 1 つの書体
    ("ko", ["고순도", "용융", "석영", "조사", "単結晶シリコン"]),
    ("ja", ["高純度", "溶融石英", "照射損傷層"])])
def test_one_font_per_word(lang, words):
    """図の凡例の 1 語が 2 つの書体で描かれない（中国語で游ゴシックと YaHei が混ざっていた）。"""
    i18n.set_language(lang)
    order = figstyle.rc("paper")["font.family"]
    try:
        fonts = [(n, font_manager.get_font(font_manager.findfont(n, fallback_to_default=False))) for n in order]
    except ValueError as e:
        pytest.skip(f"この PC に図の書体が無い: {e}")
    for w in words:
        used = {next(n for n, f in fonts if f.get_char_index(ord(c))) for c in w}
        assert len(used) == 1, (w, used)
