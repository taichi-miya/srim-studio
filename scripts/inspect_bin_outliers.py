"""単独と分割の比較で 3σ を超えた VACANCY.txt のセルを 1 つずつ出す（remeasure_speedup.py の記録を読む）。

使い方: python scripts/inspect_bin_outliers.py <remeasure の作業フォルダ> [ファイル=VACANCY.txt]
  セルごとに：組・回・分割・ビン（深さ Å）・列・単独の値・合算の値・σ・何σ・値が 0 でないチャンクの数。
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import acceptance as acc  # noqa: E402
from srim_studio.core.srimtxt import parse_table, read_total_ions  # noqa: E402


def cells(single_dir: Path, split_dir: Path, name: str):
    single = parse_table((single_dir / "merged" / name).read_text(encoding="latin-1"))
    merged = parse_table((split_dir / "merged" / name).read_text(encoding="latin-1"))
    cds = sorted((split_dir / "chunks").glob("c*"))
    t = np.stack([parse_table((c / name).read_text(encoding="latin-1"))[:, 1:] for c in cds])
    ions = np.array([read_total_ions((c / name).read_text(encoding="latin-1")) for c in cds])
    n_s = read_total_ions((single_dir / "merged" / name).read_text(encoding="latin-1"))
    m = merged[:, 1:]
    s2 = (ions[:, None, None] * (t - m[None]) ** 2).sum(axis=0) / (len(cds) - 1)
    sd = np.sqrt(s2 * (1 / n_s + 1 / ions.sum()))
    d = single[:, 1:] - m
    for b, c in zip(*np.nonzero(np.abs(d) > 3 * sd)):
        yield (float(merged[b, 0]), int(c), float(single[b, c + 1]), float(m[b, c]), float(sd[b, c]),
               float(d[b, c] / sd[b, c]) if sd[b, c] > 0 else float("inf"), int((t[:, b, c] != 0).sum()), len(cds),
               float(m[:, c].max()))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    base = Path(sys.argv[1])
    name = sys.argv[2] if len(sys.argv) > 2 else "VACANCY.txt"
    print("組 回 分割 | 深さÅ 列 | 単独 合算 σ | 何σ | 0 でないチャンク | 列の最大値")
    for kind in ("kp10", "kp40", "fc"):
        for d in sorted((base / kind).glob("r*")):
            rows = acc.load_rows(d)
            s = rows.get(("fc" if kind == "fc" else "kp") + "_single")
            for st in ("fc_fixed16", "fc_auto") if kind == "fc" else ("kp_fixed16", "kp_auto"):
                f = rows.get(st)
                if not (s and f and s.get("state") == "done" and f.get("state") == "done"):
                    continue
                for z, c, a, b, sd, k, nz, nc, cmax in cells(Path(s["job_dir"]), Path(f["job_dir"]), name):
                    print(f"{kind} {d.name} {st} | {z:.0f} {c} | {a:.4g} {b:.4g} {sd:.3g} | {k:+.2f} | {nz}/{nc} | {cmax:.4g}")
    return 0


if __name__ == "__main__" and not (len(sys.argv) > 2 and sys.argv[2] == "null"):
    sys.exit(main())


def null_and_merge_check(base: Path) -> None:
    """(1) 分割どうし（自動 vs 16 本固定、種は別）を同じ検定にかけ、単独 vs 分割と同じ率で外れるかを見る。
    (2) 合算した表が、チャンクの表のイオン数重み平均と一致するか（合算そのものの確かめ）。"""
    tot = {}
    for kind in ("kp10", "kp40", "fc"):
        for d in sorted((base / kind).glob("r*")):
            rows = acc.load_rows(d)
            pre = "fc" if kind == "fc" else "kp"
            a, f = rows.get(pre + "_auto"), rows.get(pre + "_fixed16")
            if not (a and f):
                continue
            pv = acc.per_bin(Path(a["job_dir"]), Path(f["job_dir"]), "VACANCY.txt")
            t = tot.setdefault(kind, [0, 0, 0])
            t[0] += pv["cells"] - pv["pass"]
            t[1] += pv["cells"]
            for x in (a, f):
                jd = Path(x["job_dir"])
                cds = sorted((jd / "chunks").glob("c*"))
                tabs = np.stack([parse_table((c / "VACANCY.txt").read_text(encoding="latin-1"))[:, 1:] for c in cds])
                ions = np.array([read_total_ions((c / "VACANCY.txt").read_text(encoding="latin-1")) for c in cds])
                m = parse_table((jd / "merged" / "VACANCY.txt").read_text(encoding="latin-1"))[:, 1:]
                w = (ions[:, None, None] * tabs).sum(0) / ions.sum()
                rel = np.abs(m - w) / np.maximum(np.abs(w), 1e-12)
                t[2] = max(t[2], float(np.max(np.where(np.abs(w) > 1e-9, rel, 0))))
    print("\n分割どうし（自動 vs 16 本固定）の VACANCY 外のセル / 全セル、合算と重み平均の最大相対差")
    for k, (o, c, r) in tot.items():
        print(f"{k}: {o}/{c}  合算の最大相対差 {r:.2e}")


if __name__ == "__main__" and len(sys.argv) > 2 and sys.argv[2] == "null":
    sys.stdout.reconfigure(encoding="utf-8")
    null_and_merge_check(Path(sys.argv[1]))
