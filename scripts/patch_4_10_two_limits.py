"""チュートリアル 4-10 を、図の上限の 2 本の線（実線 t/5・破線 t/8.4）を指す文に直す（本人の決定 2026-12-15・案 C）。
chapters.json の該当の文字列だけを置き換える（書式・並びはそのまま）。2 回目は何もしない。"""
from __future__ import annotations

from pathlib import Path

P = Path(__file__).resolve().parents[1] / "srim_studio" / "tutorial" / "chapters.json"

REPL = [
    ('"title": "範囲「押し込みの塑性域」で、押し込みの上限を見ましょう"',
     '"title": "範囲「押し込みの塑性域」で、上限の 2 本の線を見ましょう"'),
    ('"body": "このアプリは塑性域を押し込み深さの 5 倍とし、塑性域が損傷層の端 t を越えない深さ（h ≦ t/5）を上限として出します*。'
     'この結果では t ＝ {damage_end_um:.2f} µm なので、上限は {h_max_um:.2f} µm、安全側（t/10）は {safe_um:.2f} µm です。"',
     '"body": "図に、押し込み深さの上限の線が 2 本出ます。実線はこのアプリの既定で、塑性域を押し込み深さの 5 倍とし、'
     '塑性域が損傷層の端 t を越えない深さ h ≦ t/5 です*。破線は、前の段の Geng らの塑性域 R ＝ 3a***を同じ考え方で h に直した、'
     '厳しい側の h ≦ t/8.4 です（換算はこちらで計算）。この結果では t ＝ {damage_end_um:.2f} µm なので、上限は '
     '{h_max_um:.2f} µm（実線）と {strict_um:.2f} µm（破線）、安全側（t/10）は {safe_um:.2f} µm です。"'),
    ('"look": ["右の「押し込み」の節の、上限と安全側の値"]',
     '"look": ["図の実線（t/5）と破線（t/8.4）と、右の「ナノインデンテーション」の節の値"]'),
    ('"more": "前の段の Kasada らの h_c／t（0.17〜0.22）は、t/5 ＝ 0.20 とほぼ同じです。一方、前の段の Geng らの R ＝ 3a（約 8.4h）で'
     '数えると、上限は t/8.4 になり、安全側の t/10 に近づきます（こちらで計算）。',
     '"more": "前の段の Kasada らの h_c／t（0.17〜0.22）は、実線の t/5 ＝ 0.20 とほぼ同じです。破線の t/8.4（R ＝ 3a は約 8.4h）は、'
     '安全側の t/10 に近い値です。線の名前の横の i の印を押すと、それぞれの出典が開きます。論文には、どちらの上限を使ったかと'
     'その出典を書きます（「分析を書き出す」の methods.txt に、2 本の上限の文と出典が入ります）。'),
    ('"Geng D, Yu H, Ando M, Tanigawa H, ほか. J. Nucl. Mater. 593 (2024) 155013（Sec. 1、Sec. 3.3、Sec. 5.1.2、Sec. 5.2.1・Fig. 10、'
     'Sec. 5.3・Table 2）."',
     '"Geng D, Yu H, Ando M, Tanigawa H, ほか. J. Nucl. Mater. 593 (2024) 155013（Sec. 1、Sec. 2・式 14・Fig. 1、Sec. 3.3、Sec. 5.1.2、'
     'Sec. 5.2.1・Fig. 10、Sec. 5.3・Table 2）."'),
]


def main() -> int:
    s = P.read_text(encoding="utf-8")
    n = 0
    for old, new in REPL:
        if new in s:
            continue
        assert s.count(old) == 1, old[:40]
        s = s.replace(old, new)
        n += 1
    P.write_text(s, encoding="utf-8")
    print(f"{n} 箇所を置き換えました")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
