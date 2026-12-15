"""Theme.qml の色からコントラスト比の表を作る（docs/design_system.md に貼る）。

    python mockups/contrast_table.py

Theme.qml の palettes と、透明度違い（hover・selection）の値を読み、重ねた色で WCAG 2 のコントラスト比を出す。
"""
import re
from pathlib import Path

THEME = Path(__file__).resolve().parents[1] / "srim_studio" / "qml" / "Theme" / "Theme.qml"

# Theme.qml の hover / selection と同じ透明度（明るい, 暗い）
ALPHA = {"hover": (0.045, 0.05), "selection": (0.10, 0.20)}   # design/reel：選択は signal（青）を重ねる

PAIRS = [
    # (前景, 背景, 基準, 用途)
    ("text", "surface", 4.5, "本文（中央）"),
    ("fieldBorder", "surface", 3.0, "入力欄の枠（中央）"),
    ("fieldBorder", "bg", 3.0, "入力欄の枠（左右・地の上）"),
    ("signalText", "signal", 4.5, "いまの段の札の文字（青の上）"),
    ("signal", "surface", 4.5, "青の文字・線（中央）"),
    ("signal", "bg", 3.0, "青の印（地の上）"),
    ("text", "surface+selection", 4.5, "選んだ札の文字（淡いライムの上）"),
    ("text", "bg", 4.5, "本文（左右のペイン）"),
    ("textMuted", "surface", 4.5, "弱い文字（中央）"),
    ("textMuted", "bg", 4.5, "弱い文字（左右のペイン）"),
    ("textMuted", "surfaceRaised", 4.5, "弱い文字（表の見出し・入力欄）"),
    ("text", "bg+selection", 4.5, "選んだ行の文字"),
    ("textMuted", "bg+selection", 4.5, "選んだ行の弱い文字"),
    ("text", "surface+selection", 4.5, "選んだ行の文字（中央の表）"),
    ("textMuted", "surface+selection", 4.5, "選んだ行の弱い文字（中央の表）"),
    ("accent", "surface+selection", 4.5, "選んだ行の強調色の文字（中央）"),
    ("accent", "bg+selection", 4.5, "選んだ行の強調色の文字（左右）"),
    ("text", "bg+hover", 4.5, "ホバー中の行の文字"),
    ("textMuted", "bg+hover", 4.5, "ホバー中の行の弱い文字"),
    ("accent", "surface", 4.5, "強調色の文字（中央）"),
    ("accent", "bg", 4.5, "強調色の文字（左右）"),
    ("accentText", "accent", 4.5, "主ボタンの文字"),
    ("danger", "surface", 4.5, "危険の文字"),
    ("danger", "bg", 4.5, "危険の文字（左右）"),
    ("success", "surface", 4.5, "成功の文字"),
    ("success", "bg", 4.5, "成功の文字（左右）"),
    ("focus", "surface", 3.0, "フォーカスリング（中央）"),
    ("focus", "bg", 3.0, "フォーカスリング（左右）"),
    ("focus", "bg+selection", 3.0, "選んだ行の上のフォーカスリング"),
    ("accent", "bg", 3.0, "スライダーのつまみ・図の線（左右）"),
    ("text", "surface", 3.0, "図の 2 本目の線"),
]


def palettes():
    src = THEME.read_text(encoding="utf-8")
    out = {}
    for name in ("light", "dark"):
        block = re.search(r'"%s":\s*\{(.*?)\}' % name, src, re.S).group(1)
        out[name] = dict(re.findall(r'"(\w+)":\s*"(#[0-9A-Fa-f]{6})"', block))
    return out


def rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def over(fg, a, bg):
    return tuple(a * f + (1 - a) * b for f, b in zip(fg, bg))


def lum(c):
    def ch(v):
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(v) for v in c)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def color(p, key, dark):
    if "+" in key:
        base, layer = key.split("+")
        src = "text" if layer == "hover" else ("signal" if "signal" in p else "accent")
        return over(rgb(p[src]), ALPHA[layer][1 if dark else 0], rgb(p[base]))
    return rgb(p[key])


def main():
    pals = palettes()
    print("| 前景 | 背景 | 用途 | 基準 | 明るい | 暗い |")
    print("|---|---|---|---|---|---|")
    worst = []
    for fg, bg, need, use in PAIRS:
        cells = []
        for name in ("light", "dark"):
            r = ratio(color(pals[name], fg, name == "dark"), color(pals[name], bg, name == "dark"))
            cells.append(f"{r:.2f}" + ("" if r >= need else " ✗"))
            if r < need:
                worst.append((name, fg, bg, r, need))
        print(f"| {fg} | {bg} | {use} | {need:.1f} | {cells[0]} | {cells[1]} |")
    if worst:
        print("\n基準に届かない組:", worst)


if __name__ == "__main__":
    main()
