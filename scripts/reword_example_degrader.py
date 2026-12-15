"""同梱の例題 B（ディグレーダー）の結果の JSON の文言だけを今の言葉に直す（数値は作り直さない。改行 CRLF はそのまま）。

2026-12-15：「フォイル」→「箔」、遮蔽の「十分厚い（本人確認）」→「遮蔽なのでビームを止める扱い」。
使い方: python scripts/reword_example_degrader.py   （何度実行しても同じ結果）
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "srim_studio" / "tutorial" / "examples" / "B_he3000_kasada18_f82h"
PAIRS = [
    ("十分厚い（本人確認）。厚さが不明のため飛程とは比べていません",
     "遮蔽なのでビームを止める扱い（材料か厚さが無いので飛程とは比べていません）"),
    ("Ta の厚さは不明だが、ビームを止めるのに十分厚い（本人確認）。", "Ta の厚さは不明（遮蔽なのでビームを止める扱い）。"),
    ("フォイル", "箔"),
]


def main() -> int:
    n = 0
    for p in sorted(EXAMPLE.rglob("*.json")):
        raw = p.read_bytes()
        new = raw
        for a, b in PAIRS:
            new = new.replace(a.encode("utf-8"), b.encode("utf-8"))
        if new != raw:
            p.write_bytes(new)
            n += 1
            print(p.relative_to(ROOT))
    print(f"{n} 件を書き換えました")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
