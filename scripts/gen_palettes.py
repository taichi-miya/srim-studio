"""配色（3 色ずつ）から、明るい・暗いテーマの色の役割を作り、srim_studio/qml/Theme/palettes.js に書く。

使い方: python scripts/gen_palettes.py
  元の 3 色はそのまま塗らず、役割に当てはめて読めるように濃さを調整する：
  地＝いちばん明るい色の色味（くすませて明るさをそろえる）・カード＝地をほぼ白に・文字＝いちばん暗い色をさらに暗く・
  主ボタン＝いちばん暗い色・「いま」の印（signal）＝指定した色（ふつうは 3 色目のアクセント）。暗いテーマは同じ色味から作る。
  本文 4.5 : 1・部品と線 3 : 1（WCAG 2）を、重ねた色（選択・ホバー）の上まで確かめ、届かなければ止まる。
配色の出典：2026-12 に本人が共有した Instagram のリール 5 本（配色の紹介。名前と色の値はリールの表示から、値の無いものはコマの画素から）。
"""
from __future__ import annotations

import colorsys
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "srim_studio" / "qml" / "Theme" / "palettes.js"

# (id, 名前, 由来, [3 色], signal にする色の番号)
SOURCES = [
    ("potting-soil", "ポッティングソイル", "配色でつくる 5 つのデザイン 01", ["#83A290", "#543828", "#FF3500"], 2),
    ("cannoli-cream", "カノーリクリーム", "配色でつくる 5 つのデザイン 02", ["#EEEFE2", "#004629", "#F95278"], 2),
    ("acid-lime", "ピジョン×アシッドライム", "配色でつくる 5 つのデザイン 03", ["#90938D", "#FFCAC9", "#CBE300"], 2),
    ("pumpkin-puree", "パンプキンピューレ", "配色でつくる 5 つのデザイン 04", ["#002835", "#4AA5D1", "#DD5319"], 2),
    ("butter-cream", "バタークリーム", "配色でつくる 5 つのデザイン 05", ["#58272D", "#A07A02", "#F2E3D3"], 1),
    ("showa-pop", "昭和ポップ", "レトロ配色 01", ["#767946", "#E9DA8D", "#D47335"], 2),
    ("kissaten", "純喫茶", "レトロ配色 02", ["#668A89", "#B48754", "#793A42"], 2),
    ("retro-american", "レトロアメリカン", "レトロ配色 03", ["#9AA172", "#344457", "#EA5318"], 2),
    ("vintage", "ヴィンテージ", "レトロ配色 04", ["#344457", "#C59F3A", "#D19C8B"], 1),
    ("kusumi-girly", "くすみガーリー", "レトロ配色 05", ["#B7A3BC", "#C48B8F", "#727865"], 1),
    ("seventies", "70年代", "レトロ配色 06", ["#64453C", "#BA6144", "#C49F4C"], 1),
    ("retro-modern", "レトロモダン", "レトロ配色 07", ["#8BAFB6", "#006466", "#C5170F"], 2),
    ("acid-cobalt", "ミッドナイト×アシッドライム", "アクセント 1 色 A", ["#030407", "#1558C9", "#D4FF24"], 2),
    ("orchid-signal", "オーキッド×シグナルオレンジ", "アクセント 1 色 B", ["#E7B0DE", "#400849", "#FF5A0A"], 2),
    ("sage-burgundy", "セージ×バーガンディ", "アクセント 1 色 C", ["#A5A79B", "#E8D2B5", "#590907"], 2),
    ("forest-crimson", "フォレスト×クリムゾン", "記憶に残るアクセント A", ["#171717", "#06110C", "#A31C1B"], 2),
    ("lemon-lavender", "レモン×エレクトリックラベンダー", "記憶に残るアクセント B", ["#FFF21A", "#171717", "#A66BFF"], 2),
    ("mocha-amber", "モカ×バーントアンバー", "記憶に残るアクセント C", ["#5B4632", "#F4D9A0", "#C8792C"], 2),
    ("cerulean-rose", "セルリアン×ネオンローズ", "忘れられないアクセント A", ["#0A0A0A", "#007BA7", "#FF2D95"], 2),
    ("aubergine-marigold", "オーベルジーヌ×マリーゴールド", "忘れられないアクセント B", ["#DDE3E8", "#3A0F34", "#EAAA00"], 2),
    ("mocha-lavender", "モカ×ペールラベンダー", "忘れられないアクセント C", ["#6F4E37", "#E5E4E2", "#E6E0F0"], 0),
]
GRADES = {"gradeS": "#F85997", "gradeA": "#E415CC", "gradeB": "#E11944", "gradeC": "#E2810E", "gradeD": "#C0BD00", "gradeF": "#1593E0"}
SEL = {"light": 0.12, "dark": 0.20}           # Theme.qml の selection の透明度（signal を重ねる）
HOVER = {"light": 0.045, "dark": 0.05}


def rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def hexc(c):
    return "#" + "".join(f"{round(max(0, min(1, v)) * 255):02X}" for v in c)


def mix(a, b, t):            # t=0 で a、t=1 で b
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def lum(c):
    def ch(v):
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(v) for v in c)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


WHITE, BLACK = (1.0, 1.0, 1.0), (0.0, 0.0, 0.0)


def set_lum(c, target):
    """色味を保って相対輝度を target にする（白か黒を混ぜる）。"""
    to = WHITE if lum(c) < target else BLACK
    lo, hi = 0.0, 1.0
    for _ in range(40):
        m = (lo + hi) / 2
        if (lum(mix(c, to, m)) < target) == (to is WHITE):
            lo = m
        else:
            hi = m
    return mix(c, to, (lo + hi) / 2)


def desat(c, keep):
    h, l, s = colorsys.rgb_to_hls(*c)
    return colorsys.hls_to_rgb(h, l, s * keep)


def push(c, against, need, to):
    """c を to（白か黒）へ寄せて、against に対して need 以上の比にする。"""
    t = 0.0
    while ratio(mix(c, to, t), against) < need and t < 1:
        t += 0.01
    return mix(c, to, min(t, 1))


def worst(fg, bgs):
    return min(ratio(fg, b) for b in bgs)


def derive(cols, si, mode):
    cs = [rgb(x) for x in cols]
    d, l = min(cs, key=lum), max(cs, key=lum)
    sig0 = cs[si]
    out = {}
    if mode == "light":
        bg = set_lum(desat(l, 0.55), 0.78)
        surface = mix(bg, WHITE, 0.9)
        raised = mix(bg, WHITE, 0.55)
        text = push(set_lum(desat(d, 0.8), 0.02), surface, 13, BLACK)
        accent = push(d, WHITE, 7, BLACK)
        accent_text = WHITE
    else:
        bg = set_lum(desat(d, 0.6), 0.007)
        surface = set_lum(desat(d, 0.6), 0.014)
        raised = set_lum(desat(d, 0.6), 0.026)
        text = push(mix(l, WHITE, 0.75), surface, 13, WHITE)
        accent = push(mix(l, WHITE, 0.85), bg, 12, WHITE)
        accent_text = bg
    out.update(bg=bg, surface=surface, surfaceRaised=raised, text=text, accent=accent, accentText=accent_text)
    # signal（いま）：塗りとして使う。文字（signalText）は黒か白のよく読める方。届かなければ signal の濃さを動かす
    sig = sig0 if mode == "light" else push(sig0, surface, 3.2, WHITE)
    for _ in range(100):
        cand = [text if mode == "light" else bg, WHITE if mode == "light" else text]
        st = max(cand, key=lambda c: ratio(c, sig))
        if ratio(st, sig) >= 4.6:
            break
        sig = mix(sig, BLACK if st is cand[1] or lum(st) > 0.5 else WHITE, 0.03)
    out["signal"], out["signalText"] = sig, st
    # 線に使う signal（札の縁・印）：面に対して 3 : 1
    out["signalLine"] = push(sig, surface, 3.05, BLACK if mode == "light" else WHITE) if ratio(sig, surface) < 3.05 else sig
    sel_s = mix(surface, sig, SEL[mode])
    sel_b = mix(bg, sig, SEL[mode])
    hov_b = mix(bg, text, HOVER[mode])
    # 弱い文字：本文の色と面の色の間で、いちばん面寄りでも 4.6 : 1 を保つところ
    t = 0.0
    while t < 0.9 and worst(mix(text, surface, t + 0.01), [surface, bg, raised, sel_s, sel_b, hov_b]) >= 4.6:
        t += 0.01
    out["textMuted"] = mix(text, surface, t)
    out["line"] = mix(text, surface, 0.86 if mode == "light" else 0.82)
    fb = 0.9
    while fb > 0 and worst(mix(text, surface, fb), [surface, bg]) < 3.1:
        fb -= 0.01
    out["fieldBorder"] = mix(text, surface, fb)
    out["focus"] = out["signalLine"] if worst(out["signalLine"], [surface, bg, sel_b]) >= 3.0 else text
    base_danger, base_success = (rgb("#B3361F"), rgb("#286B43")) if mode == "light" else (rgb("#F07A63"), rgb("#6CCB8F"))
    to = BLACK if mode == "light" else WHITE
    out["danger"] = push(base_danger, bg, 4.6, to) if worst(base_danger, [bg, surface]) < 4.6 else base_danger
    out["success"] = push(base_success, bg, 4.6, to) if worst(base_success, [bg, surface]) < 4.6 else base_success
    # 確かめ
    checks = [("text", [surface, bg, raised, sel_s, sel_b, hov_b], 4.5), ("textMuted", [surface, bg, raised, sel_s, sel_b], 4.5),
              ("accentText", [accent], 4.5), ("signalText", [sig], 4.5), ("signalLine", [surface], 3.0),
              ("fieldBorder", [surface, bg], 3.0), ("focus", [surface, bg], 3.0), ("danger", [surface, bg], 4.5),
              ("success", [surface, bg], 4.5)]
    for key, bgs, need in checks:
        r = worst(out[key], bgs)
        if r < need - 1e-6:
            raise SystemExit(f"{cols} {mode}: {key} が {r:.2f} : 1（基準 {need}）")
    res = {k: hexc(v) for k, v in out.items()}
    res.update(GRADES)
    return res


def main() -> int:
    sets, items = {}, []
    for pid, name, src, cols, si in SOURCES:
        sets[pid] = {"light": derive(cols, si, "light"), "dark": derive(cols, si, "dark")}
        items.append({"id": pid, "name": name, "source": src, "colors": cols})
    body = ("// scripts/gen_palettes.py が書く。手で直さない（元の配色を直して作り直す）。\n.pragma library\n\n"
            "var sets = " + json.dumps(sets, ensure_ascii=False, indent=1) + ";\n\n"
            "var list = " + json.dumps(items, ensure_ascii=False, indent=1) + ";\n")
    OUT.write_text(body, encoding="utf-8")
    print(f"{len(items)} 個の配色を書きました：{OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
