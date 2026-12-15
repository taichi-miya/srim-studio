"""1 つの分割（グループ）の 1 セルについて、チャンクごとの値を全チャンクの分布と並べて見る（2026-12-12 の調査）。

使い方: python scripts/inspect_group_cell.py <グループのフォルダ> <ビン（0 始まり）> <列（0 始まり）> <根フォルダ> [<根フォルダ> ...]
  根フォルダの下の全チャンク（同じ入力・同じチャンクの大きさ）を母集団にして、そのグループの各チャンクの z、
  グループの平均の z、種、recipe.json の種と chunks/ の数が合っているかを出す。
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from srim_studio.core.srimtxt import parse_table, read_total_ions  # noqa: E402


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    g, b, c = Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
    pop = []
    for root in map(Path, sys.argv[4:]):
        for f in root.glob("**/chunks/c*/VACANCY.txt"):
            if len(list(f.parent.parent.glob("c*"))) > 1 and f.parents[2].resolve() != g.resolve():
                pop.append(parse_table(f.read_text(encoding="latin-1"))[b, c + 1])
    pop = np.array(pop)
    mu, sd = pop.mean(), pop.std(ddof=1)
    rec = json.loads((g / "recipe.json").read_text(encoding="utf-8"))
    seeds = {ch["index"]: ch["seed"] for ch in rec["chunks"]}
    vals = []
    for d in sorted((g / "chunks").glob("c*")):
        text = (d / "VACANCY.txt").read_text(encoding="latin-1")
        v = parse_table(text)[b, c + 1]
        vals.append(v)
        print(f"{d.name} 種 {seeds.get(int(d.name[1:]))} イオン {read_total_ions(text):.0f} 値 {v:.5g} z {(v - mu) / sd:+.2f}")
    vals = np.array(vals)
    print(f"母集団 {pop.size} チャンク：平均 {mu:.5g} sd {sd:.4g}（歪み {((pop - mu) ** 3).mean() / sd ** 3:.2f}）")
    print(f"このグループの平均の z {(vals.mean() - mu) / (sd / math.sqrt(len(vals))):+.2f}、"
          f"チャンクの z の平均 {((vals - mu) / sd).mean():+.2f}、z > 0 のチャンク {(vals > mu).sum()}/{len(vals)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
