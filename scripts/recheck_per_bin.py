"""記録済みの測定（acceptance.jsonl のある回のフォルダ）を、per_bin の前の判定と新しい判定で並べて見直す（2026-12-12）。

使い方: python scripts/recheck_per_bin.py <回のフォルダ> [<回のフォルダ> ...]
  各フォルダの単独（kp_single / fc_single）と分割（*_fixed16・*_auto）を VACANCY.txt と RANGE.txt（下限つき）で比べ、
  前の判定（99 % 以上のセルが合格）と新しい判定（外れの数が補正した期待値で 1e-4 より起きにくいときだけ不合格）を出す。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import acceptance as acc  # noqa: E402


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    print("| 回 | 比べる分割 | 表 | 外れ/セル | 単独>合算 | 最大σ | 期待値（正規 → 補正） | P(これ以上) | 前の判定 | 新しい判定 | 合算÷重み平均の最大相対差 |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for d in map(Path, sys.argv[1:]):
        rows = acc.load_rows(d)
        for pre in ("kp", "fc"):
            s = rows.get(pre + "_single")
            for st in (pre + "_fixed16", pre + "_auto"):
                f = rows.get(st)
                if not (s and f and s.get("state") == "done" and f.get("state") == "done"):
                    continue
                for name, floor in (("VACANCY.txt", False), ("RANGE.txt", True)):
                    pb = acc.per_bin(Path(s["job_dir"]), Path(f["job_dir"]), name, floor)
                    old = "合格" if pb["fraction"] >= 0.99 else "不合格"
                    new = "合格" if pb["ok"] else "不合格"
                    print(f"| {d.parent.name}/{d.name} | {st} | {name}{'（下限）' if floor else ''} | {pb['out']}/{pb['cells']} | "
                          f"{pb['out_single_high']} | {pb['worst_sigma']:.2f} | {pb['expected_out']:.2f} → {pb['expected_out_adj']:.2f} | "
                          f"{pb['p_count']:.2g} | {old} | {new} | {pb['merge_vs_weighted']:.1e} |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
