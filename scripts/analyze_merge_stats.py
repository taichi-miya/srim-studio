"""単独と分割の各ビンの比較（acceptance.per_bin）で外れが期待値より多い理由を、結果のファイルだけで調べる（2026-12-12）。

使い方: python scripts/analyze_merge_stats.py <出力 JSON> <根フォルダ> [<根フォルダ> ...] [--file VACANCY.txt] [--boot 4000]
  scipy が要る（リポジトリの .venv には無いので、scipy の入った Python で動かす。2026-12-12 はシステムの Python 3.13 + scipy 1.18）。
  根フォルダの下の `*/merged/<file>` を全部拾い、chunks/ が 1 つなら「単独」、2 つ以上なら「分割（グループ）」として扱う。
  同じ入力（TRIM.IN）の結果だけを渡すこと（イオン数・種だけが違う）。分割はどれも同じチャンク数・同じチャンクの大きさの前提。
  種がまったく同じ結果（同じ種で測り直したもの）は 1 つだけ数える（recipe.json の種で判定）。

出すもの（JSON。要点は標準出力にも）:
  current     : 今の物差し（per_bin と同じ。σ はそのグループの k チャンクから、t 分布の線）で、
                単独 i とグループ i を 1 対 1 に組んだときの外れ（組どうしが独立）と、全組の外れ。外れたセルの中身。
  per_run     : 各結果（単独・グループ）を「それ以外の全チャンクの平均」と比べた z（σ も残りの全チャンクから）。
                単独とグループで z の広がり（sd）と |z| > 3 の数が同じなら、単独と分割は同じ分布から出ている。
  regroup     : チャンクをでたらめに組み直した 16 本の組と、実際の組（連番の種）で、組の平均の z の裾（外れの数・最大・z²・尖り）を比べる。
  group_pairs_all : 分割どうしの全組（順序つき）を今の物差しにかけた外れの数と、組み直した組での同じ数（300 回）。
  resample    : 全チャンクを母集団にした並べ替え（重複なしで 2k 本を引き、k 本を「分割」、残り k 本の平均を「単独」）。
                今の物差しの 1 セルあたりの外れの率、1 回（数えたセル）あたりの外れの数の分布、
                「95 % 以上合格」「99 % 以上合格」などの判定が偶然で不合格になる率。正規分布なら 1 セル 0.27 %。
  s2_ratio    : グループの k チャンクから出した分散 ÷ 残りの全チャンクから出した分散。正規なら χ²(k−1)/(k−1)。
  kurt_model  : チャンク値の尖り κ から「分散の見積もりの揺れ」を 2/(k−1) + κ/k とし、実効の自由度で外れの率を予測。
  singles     : 単独どうしのばらつき ÷ チャンクから予測した値（1 なら同じ）、単独の平均と全チャンクの平均の差（偏り）。
  totals      : 総空孔数/イオン・平均射影飛程（outputs.summarize）の単独の平均とグループの平均、その差と標準誤差。
  seed_corr   : 同じグループの中で種の差が d のチャンクどうしの相関（d ごと）と、無関係な組の相関。
  rounding    : 書き出しの有効数字 5 桁（相対 5e-5）が差の σ に比べてどれだけか。
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
from scipy import stats as sst

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import acceptance as acc  # noqa: E402
from srim_studio.core.outputs import summarize  # noqa: E402
from srim_studio.core.srimtxt import parse_table, read_total_ions  # noqa: E402


def _read(p: Path) -> tuple[np.ndarray, float]:
    text = p.read_text(encoding="latin-1")
    return parse_table(text), read_total_ions(text)


def collect(roots: list[Path], name: str) -> tuple[list[dict], list[dict], np.ndarray]:
    singles, groups, depth = [], [], None
    seen_dirs, seen_seeds = set(), set()
    for root in roots:
        for f in sorted(root.glob(f"**/merged/{name}")):
            job = f.parent.parent
            if job.resolve() in seen_dirs:
                continue
            seen_dirs.add(job.resolve())
            chunk_dirs = sorted((job / "chunks").glob("c*"))
            seeds = []
            rp = job / "recipe.json"
            if rp.is_file():
                rec = json.loads(rp.read_text(encoding="utf-8"))
                seeds = [c.get("seed") for c in rec.get("chunks", [])]
            if seeds and tuple(seeds) in seen_seeds:
                continue
            seen_seeds.add(tuple(seeds))
            tab, n = _read(f)
            depth = tab[:, 0] if depth is None else depth
            item = {"dir": str(job), "label": f"{job.parents[2].name}/{job.name}" if len(job.parents) > 2 else job.name,
                    "x": tab[:, 1:], "n": n, "seeds": seeds}
            try:
                item["summary"] = summarize(job / "merged")
            except Exception:  # noqa: BLE001
                item["summary"] = None
            if len(chunk_dirs) <= 1:
                singles.append(item)
            else:
                ct = [_read(c / name) for c in chunk_dirs]
                item["t"] = np.stack([c[0][:, 1:] for c in ct])
                item["ions"] = np.array([c[1] for c in ct])
                groups.append(item)
    return singles, groups, depth


def stat_current(xs: np.ndarray, ns: float, t: np.ndarray, ions: np.ndarray, m: np.ndarray):
    """per_bin と同じ：(単独 − 分割) / σ（σ は分割のチャンクの重み平均のまわりのばらつきから）、数えるセル、σ。"""
    k = len(ions)
    w = (ions[:, None, None] * t).sum(axis=0) / ions.sum()
    s2 = (ions[:, None, None] * (t - w[None]) ** 2).sum(axis=0) / (k - 1)
    sd = np.sqrt(s2 * (1 / ns + 1 / ions.sum()))
    z = np.where(sd > 0, (xs - m) / np.where(sd > 0, sd, 1), 0.0)
    use = (t != 0).sum(axis=0) * 2 >= k
    return z, use, sd


def pooled(chunks: np.ndarray, ions: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """チャンクの山（K, bins, cols）から 1 イオンあたりの分散と平均。"""
    mu = (ions[:, None, None] * chunks).sum(axis=0) / ions.sum()
    s2 = (ions[:, None, None] * (chunks - mu[None]) ** 2).sum(axis=0) / (len(ions) - 1)
    return s2, mu


def moments(chunks: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    mu = chunks.mean(axis=0)
    d = chunks - mu[None]
    v = (d ** 2).mean(axis=0)
    with np.errstate(divide="ignore", invalid="ignore"):
        skew = np.where(v > 0, (d ** 3).mean(axis=0) / v ** 1.5, 0.0)
        kurt = np.where(v > 0, (d ** 4).mean(axis=0) / v ** 2 - 3.0, 0.0)
    return skew, kurt


def _z(x: np.ndarray, n: float, mu: np.ndarray, s2: np.ndarray, n_rest: float) -> np.ndarray:
    sd = np.sqrt(s2 * (1 / n + 1 / n_rest))
    return np.where(sd > 0, (x - mu) / np.where(sd > 0, sd, 1), 0.0)


def _zstats(z: np.ndarray) -> dict:
    z = np.asarray(z, dtype=float)
    return {"n": int(z.size), "mean": float(z.mean()), "sd": float(z.std(ddof=1)), "absmax": float(np.abs(z).max()),
            "out3": int((np.abs(z) > 3).sum()), "expected3": float(z.size * acc.P_3SIGMA),
            "out4": int((np.abs(z) > 4).sum()), "excess_kurt": float(sst.kurtosis(z)),
            "pos_frac_of_out3": float((z[np.abs(z) > 3] > 0).mean()) if (np.abs(z) > 3).any() else None}


def _poisson_sf(c: int, lam: float) -> float:
    """P(X ≥ c)、X ~ Poisson(lam)。"""
    return float(sst.poisson.sf(c - 1, lam))


def analyze(roots: list[Path], name: str = "VACANCY.txt", n_boot: int = 4000, seed: int = 12345) -> dict:
    singles, groups, depth = collect(roots, name)
    if not groups:
        raise SystemExit("分割の結果が見つかりません")
    k = len(groups[0]["ions"])
    crit = acc.t_critical(k - 1)
    ncol = groups[0]["x"].shape[1]
    cols = ["ions", "recoils"] if name == "VACANCY.txt" and ncol == 2 else [f"col{i + 1}" for i in range(ncol)]
    allc = np.concatenate([g["t"] for g in groups])
    alli = np.concatenate([g["ions"] for g in groups])
    owner = np.concatenate([[gi] * len(g["ions"]) for gi, g in enumerate(groups)])
    skew, kurt = moments(allc)
    s2_all, mu_all = pooled(allc, alli)
    usecells = (allc != 0).mean(axis=0) >= 0.5
    out: dict = {"file": name, "singles": len(singles), "groups": len(groups), "chunks_per_group": k,
                 "ions_per_chunk": float(alli[0]), "chunks_total": int(len(alli)), "cells_per_run": int(usecells.sum()),
                 "crit": crit, "p_line": acc.P_3SIGMA}

    # ---- current：今の物差し ----
    def compare(pairs):
        cells = outs = 0
        rows = []
        per_pair = []
        for a, b in pairs:
            xa, na, la = a["x"], a["n"], a["label"]
            z, use, sd = stat_current(xa, na, b["t"], b["ions"], b["x"])
            o = use & (np.abs(z) > crit)
            cells += int(use.sum())
            outs += int(o.sum())
            per_pair.append(int(o.sum()))
            rest = owner != next(i for i, g in enumerate(groups) if g is b)
            s2r, mur = pooled(allc[rest], alli[rest])
            sdp = np.sqrt(s2r * (1 / na + 1 / b["ions"].sum()))
            for bi, c in zip(*np.nonzero(o)):
                rows.append({"a": la, "b": b["label"], "col": cols[c], "bin": int(bi), "depth_A": float(depth[bi]),
                             "z_chunk": float(z[bi, c]),
                             "z_rest": float((xa[bi, c] - b["x"][bi, c]) / sdp[bi, c]) if sdp[bi, c] else None,
                             "sd_chunk_over_rest": float(sd[bi, c] / sdp[bi, c]) if sdp[bi, c] else None,
                             "nonzero_chunks": int((b["t"][:, bi, c] != 0).sum()), "kurt": float(kurt[bi, c])})
        return {"pairs": len(pairs), "cells": cells, "out": outs, "expected": cells * acc.P_3SIGMA,
                "p_poisson": _poisson_sf(outs, cells * acc.P_3SIGMA), "per_pair": per_pair, "rows": rows}

    m = min(len(singles), len(groups))
    out["current"] = {
        "one_to_one": compare([(singles[i], groups[i]) for i in range(m)]),
        "all_single_x_group": compare([(s, g) for s in singles for g in groups]),
        "group_pairs_disjoint": compare([(groups[2 * i], groups[2 * i + 1]) for i in range(len(groups) // 2)]),
    }

    # ---- per_run：それ以外の全チャンクと比べた z ----
    zs, zg = [], []
    zs_rows, zg_rows = [], []
    for s in singles:
        z = _z(s["x"], s["n"], mu_all, s2_all, alli.sum())
        zs.append(z[usecells])
        for bi, c in zip(*np.nonzero(usecells & (np.abs(z) > 3))):
            zs_rows.append({"run": s["label"], "col": cols[c], "bin": int(bi), "z": float(z[bi, c])})
    for gi, g in enumerate(groups):
        rest = owner != gi
        s2r, mur = pooled(allc[rest], alli[rest])
        z = _z(g["x"], g["ions"].sum(), mur, s2r, alli[rest].sum())
        zg.append(z[usecells])
        for bi, c in zip(*np.nonzero(usecells & (np.abs(z) > 3))):
            # そのセルでいちばん外れたチャンクの寄与（1 本の大きな反跳か）
            zc1 = (g["t"][:, bi, c] - mur[bi, c]) / math.sqrt(s2r[bi, c] / g["ions"].mean())
            zg_rows.append({"run": g["label"], "col": cols[c], "bin": int(bi), "z": float(z[bi, c]),
                            "max_chunk_z": float(zc1[np.argmax(np.abs(zc1))]),
                            "z_without_that_chunk": float((np.delete(g["t"][:, bi, c], np.argmax(np.abs(zc1))).mean() - mur[bi, c])
                                                          / math.sqrt(s2r[bi, c] / (g["ions"].mean() * (len(g["ions"]) - 1))))})
    out["per_run"] = {"singles": _zstats(np.concatenate(zs)) if zs else None,
                      "groups": _zstats(np.concatenate(zg)),
                      "singles_out3_rows": zs_rows, "groups_out3_rows": zg_rows}
    if zs:
        a, b = np.concatenate(zs), np.concatenate(zg)
        out["per_run"]["levene_p"] = float(sst.levene(a, b).pvalue)
        out["per_run"]["ks_p"] = float(sst.ks_2samp(a, b).pvalue)
        # 単独の z の分散の 95 % 区間（各単独のセル平均の z² を 1 標本として。セルどうしの相関を含めた区間）
        per_single = np.array([np.mean(v ** 2) for v in zs])
        out["per_run"]["singles_mean_z2"] = float(per_single.mean())
        out["per_run"]["singles_mean_z2_se"] = float(per_single.std(ddof=1) / math.sqrt(len(per_single))) if len(per_single) > 1 else None
        per_group = np.array([np.mean(v ** 2) for v in zg])
        out["per_run"]["groups_mean_z2"] = float(per_group.mean())
        out["per_run"]["groups_mean_z2_se"] = float(per_group.std(ddof=1) / math.sqrt(len(per_group)))

    # ---- regroup：チャンクをグループに入れ直した（種の並びを壊した）ときの、グループの z の裾 ----
    # 実際のグループ（連番の種 16 本）が、でたらめに組んだ 16 本より外れやすいかを見る（グループの中の相関の検定）。
    # z は全チャンクの平均・分散を使う簡略版（実際の値も同じ式で出して比べる）
    K = len(alli)
    if all(len(g["ions"]) == k for g in groups):
        zsd = np.sqrt(np.where(s2_all > 0, s2_all, np.inf) / (k * alli.mean()))

        def gstats(idx):
            gm = allc[idx.reshape(-1, k)].mean(axis=1)           # (groups, bins, cols)
            z = ((gm - mu_all[None]) / zsd[None])[:, usecells]
            return int((np.abs(z) > 3).sum()), float(np.abs(z).max()), float((z ** 2).mean()), float(sst.kurtosis(z.ravel()))
        obs = gstats(np.arange(K))
        rng3 = np.random.default_rng(seed + 2)
        perm = np.array([gstats(rng3.permutation(K)) for _ in range(2000)])
        # 分割どうしの全組（順序つき）を今の物差しにかけた外れの数。実際の組と、チャンクを組み直した組で比べる
        def pair_out(idx):
            T = allc[idx.reshape(-1, k)]                          # (G, k, bins, cols)
            M = T.mean(axis=1)
            s2g = alli.mean() * ((T - M[:, None]) ** 2).sum(axis=1) / (k - 1)
            useg = (T != 0).sum(axis=1) * 2 >= k
            N = k * alli.mean()
            sdb = np.sqrt(s2g * (2 / N))                          # 比べる相手 b のチャンクから
            with np.errstate(divide="ignore", invalid="ignore"):
                z = (M[:, None] - M[None, :]) / sdb[None, :]
            o = (np.abs(z) > crit) & useg[None, :] & (sdb[None, :] > 0)
            G = len(M)
            o[np.arange(G), np.arange(G)] = False
            cells = useg.sum(axis=(1, 2)).sum() * (G - 1)
            return int(o.sum()), int(cells)
        po, pc = pair_out(np.arange(K))
        pp = np.array([pair_out(rng3.permutation(K))[0] for _ in range(300)])
        out["group_pairs_all"] = {"ordered_pairs": len(groups) * (len(groups) - 1), "cells": pc, "out": po,
                                  "rate_over_normal": po / pc / acc.P_3SIGMA,
                                  "perm_mean_out": float(pp.mean()), "perm_rate_over_normal": float(pp.mean() / pc / acc.P_3SIGMA),
                                  "perm_p_ge": float((pp >= po).mean()), "perm_sd": float(pp.std())}
        out["regroup"] = {"observed": {"out3": obs[0], "max": obs[1], "mean_z2": obs[2], "kurt": obs[3]},
                          "perm_mean": {"out3": float(perm[:, 0].mean()), "max": float(perm[:, 1].mean()),
                                        "mean_z2": float(perm[:, 2].mean()), "kurt": float(perm[:, 3].mean())},
                          "p_ge": {"out3": float((perm[:, 0] >= obs[0]).mean()), "max": float((perm[:, 1] >= obs[1]).mean()),
                                   "mean_z2": float((perm[:, 2] >= obs[2]).mean()), "kurt": float((perm[:, 3] >= obs[3]).mean())}}

    # ---- resample：並べ替え ----
    rng = np.random.default_rng(seed)
    K = len(alli)
    cnt = np.zeros(allc.shape[1:])
    used = np.zeros(allc.shape[1:])
    pos = np.zeros(allc.shape[1:])
    per_draw = []
    per_draw_cells = []
    per_draw_lam = []

    def lam_fast(t, use):   # acc.expected_outliers と同じ式（scipy で速く）
        kap = np.clip(acc.sample_excess_kurtosis(t), 0.0, None)
        df = 2.0 / (2.0 / (k - 1) + kap / k)
        return float((2 * sst.t.sf(crit, df))[use].sum())
    for _ in range(n_boot):
        idx = rng.permutation(K)[: 2 * k]
        a, b = idx[:k], idx[k:]
        t, io = allc[a], alli[a]
        mm = (io[:, None, None] * t).sum(axis=0) / io.sum()
        xs = (alli[b][:, None, None] * allc[b]).sum(axis=0) / alli[b].sum()
        z, use, _ = stat_current(xs, alli[b].sum(), t, io, mm)
        o = use & (np.abs(z) > crit)
        cnt += o
        pos += o & (z > 0)
        used += use
        per_draw.append(int(o.sum()))
        per_draw_cells.append(int(use.sum()))
        per_draw_lam.append(lam_fast(t, use))
    per_draw = np.array(per_draw)
    per_draw_cells = np.array(per_draw_cells)
    per_draw_lam = np.array(per_draw_lam)
    p_adj = np.array([acc.poisson_tail(int(c), float(lm)) for c, lm in zip(per_draw, per_draw_lam)])
    p_nom = np.array([acc.poisson_tail(int(c), float(n) * acc.P_3SIGMA) for c, n in zip(per_draw, per_draw_cells)])
    new_rule = {"lam_pred_mean": float(per_draw_lam.mean()), "lam_pred_sd": float(per_draw_lam.std()),
                "false_fail_adj": {str(a): float((p_adj < a).mean()) for a in (0.0001, 0.001, 0.01)},
                "false_fail_nominal_poisson": {str(a): float((p_nom < a).mean()) for a in (0.0001, 0.001, 0.01)}}
    frac_pass = 1 - per_draw / per_draw_cells
    hist = np.bincount(per_draw)
    rate = float(cnt.sum() / used.sum())
    lam = float(np.mean(per_draw))
    # 3 回の合計（独立な 3 組を足した数）が c 以上になる確率
    triple = np.convolve(np.convolve(hist / hist.sum(), hist / hist.sum()), hist / hist.sum())
    out["resample"] = {
        "draws": n_boot, "rate": rate, "rate_normal": acc.P_3SIGMA, "rate_over_normal": rate / acc.P_3SIGMA,
        "mean_out_per_run": lam, "cells_per_run_mean": float(per_draw_cells.mean()),
        "hist_out_per_run": hist.tolist(),
        "p_ge": {str(c): float((per_draw >= c).mean()) for c in range(1, 7)},
        "p_ge_3runs": {str(c): float(triple[c:].sum()) for c in range(3, 10)},
        "false_fail": {f"frac>={th}": float((frac_pass < th).mean()) for th in (0.99, 0.98, 0.95)},
        "new_rule": new_rule,
        "frac_single_high": float(pos.sum() / cnt.sum()) if cnt.sum() else None,
        "by_col": {cols[c]: float(cnt[:, c].sum() / used[:, c].sum()) if used[:, c].sum() else None for c in range(ncol)},
    }
    # 尖りの帯ごとの外れの率
    out["resample"]["by_kurt"] = []
    for lo, hi in [(-np.inf, 0.5), (0.5, 2), (2, 5), (5, np.inf)]:
        sel = (kurt > lo) & (kurt <= hi) & (used > 0)
        out["resample"]["by_kurt"].append({"kurt": [lo, hi], "cells": int(sel.sum()),
                                           "rate": float(cnt[sel].sum() / used[sel].sum()) if used[sel].sum() else None})

    # ---- s2_ratio：k チャンクの分散 ÷ 残り全部の分散 ----
    ratios = []
    for gi, g in enumerate(groups):
        rest = owner != gi
        s2r, _ = pooled(allc[rest], alli[rest])
        s2g = (g["ions"][:, None, None] * (g["t"] - g["x"][None]) ** 2).sum(axis=0) / (k - 1)
        ok = usecells & (s2r > 0)
        ratios.append((s2g / np.where(s2r > 0, s2r, 1))[ok])
    ratios = np.concatenate(ratios)
    chi = sst.chi2(k - 1)
    out["s2_ratio"] = {"n": int(ratios.size), "mean": float(ratios.mean()), "var": float(ratios.var(ddof=1)),
                       "var_normal": 2 / (k - 1),
                       "frac_below_0.3": float((ratios < 0.3).mean()), "normal_below_0.3": float(chi.cdf(0.3 * (k - 1))),
                       "frac_below_0.4": float((ratios < 0.4).mean()), "normal_below_0.4": float(chi.cdf(0.4 * (k - 1)))}

    # ---- kurt_model：尖りから実効の自由度 → 予測の外れの率 ----
    kc = np.clip(kurt[usecells], 0, None)
    df_eff = 2 / (2 / (k - 1) + kc / k)
    pred = 2 * sst.t.sf(crit, df_eff)
    out["kurt_model"] = {"kurt_median": float(np.median(kurt[usecells])), "kurt_mean": float(np.mean(kurt[usecells])),
                         "kurt_p90": float(np.quantile(kurt[usecells], 0.9)), "kurt_max": float(kurt[usecells].max()),
                         "skew_median": float(np.median(skew[usecells])),
                         "df_eff_median": float(np.median(df_eff)), "pred_rate": float(pred.mean()),
                         "pred_over_normal": float(pred.mean() / acc.P_3SIGMA),
                         "by_col": {cols[c]: {"kurt_median": float(np.median(kurt[usecells[:, c], c])),
                                              "kurt_mean": float(np.mean(kurt[usecells[:, c], c])),
                                              "skew_median": float(np.median(skew[usecells[:, c], c]))}
                                    for c in range(ncol)}}

    # ---- lambda_pred：各グループの k チャンクだけから尖りを出して予測した外れの数（acceptance.per_bin の新しい期待値）----
    lp = []
    for g in groups:
        _, use_g, _ = stat_current(g["x"], g["n"], g["t"], g["ions"], g["x"])
        lp.append(acc.expected_outliers(g["t"], use_g, crit))
    out["lambda_pred"] = {"per_group": [round(v, 3) for v in lp], "mean": float(np.mean(lp)),
                          "resample_mean_out_per_run": lam, "nominal": float(usecells.sum() * acc.P_3SIGMA)}

    # ---- singles：単独どうしのばらつきと偏り ----
    if len(singles) >= 3:
        xs = np.stack([s["x"] for s in singles])
        ns = np.array([s["n"] for s in singles])
        var_s = xs.var(axis=0, ddof=1)
        pred_v = s2_all / ns[0]
        ok = usecells & (pred_v > 0)
        ratio = var_s[ok] / pred_v[ok]
        mean_s = xs.mean(axis=0)
        zb = (mean_s - mu_all) / np.sqrt(np.where(s2_all > 0, s2_all, np.inf) * (1 / ns.sum() + 1 / alli.sum()))
        n_s = len(singles)
        out["singles"] = {
            "n_singles": n_s, "ions_each": float(ns[0]),
            "var_ratio_mean": float(ratio.mean()), "var_ratio_median": float(np.median(ratio)),
            # 正規なら 1 セルの比は χ²(n−1)/(n−1)。セル平均の区間はセルの相関を無視した目安
            "var_ratio_mean_se_indep": float(math.sqrt(2 / (n_s - 1) / ratio.size)),
            "var_ratio_by_col": {cols[c]: float(np.mean(var_s[ok[:, c], c] / pred_v[ok[:, c], c])) for c in range(ncol)},
            "bias_z": _zstats(zb[ok]),
        }

    # ---- totals：総空孔数/イオンと平均射影飛程 ----
    def _tot(items, q):
        v = np.array([it["summary"][q] for it in items if it.get("summary")])
        return v
    out["totals"] = {}
    chunk_sum = []
    for g in groups:
        for c in sorted((Path(g["dir"]) / "chunks").glob("c*")):
            try:
                chunk_sum.append(summarize(c))
            except Exception:  # noqa: BLE001
                pass
    for q in ("total_vac_per_ion", "mean_range_um"):
        a, b = _tot(singles, q), _tot(groups, q)
        cv = np.array([cs[q] for cs in chunk_sum if cs and cs.get(q) is not None])
        if len(a) >= 2 and len(b) >= 2:
            d = a.mean() - b.mean()
            se = math.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
            # チャンクのばらつきから予測した 1 回（k チャンクぶん）の sd と、単独・グループの sd の比（χ² の両側 p）
            pred = float(cv.std(ddof=1) / math.sqrt(k)) if cv.size > 2 else None
            chi = {}
            for nm, v in (("singles", a), ("groups", b)):
                if pred:
                    x = (len(v) - 1) * v.var(ddof=1) / pred ** 2
                    p = 2 * min(sst.chi2.cdf(x, len(v) - 1), sst.chi2.sf(x, len(v) - 1))
                    chi[nm] = {"sd_over_pred": float(v.std(ddof=1) / pred), "p_two_sided": float(p)}
            out["totals"][q] = {"singles_mean": float(a.mean()), "singles_sd": float(a.std(ddof=1)), "n_s": int(len(a)),
                                "groups_mean": float(b.mean()), "groups_sd": float(b.std(ddof=1)), "n_g": int(len(b)),
                                "diff": float(d), "diff_pct": float(d / b.mean() * 100), "se": float(se),
                                "z": float(d / se) if se else None,
                                "sd_ratio": float(a.std(ddof=1) / b.std(ddof=1)) if b.std(ddof=1) else None,
                                "chunks_mean": float(cv.mean()) if cv.size else None, "pred_sd_per_run": pred, "sd_vs_pred": chi}

    # ---- seed_corr：同じグループの中で種の差が d のチャンクどうしの相関 ----
    zc = (allc - mu_all[None]) / np.sqrt(np.where(s2_all > 0, s2_all / alli[:, None, None], 1))
    by_d: dict[int, list[float]] = {}
    for gi, g in enumerate(groups):
        sd = g["seeds"]
        if len(sd) != len(g["ions"]):
            continue
        idx = np.nonzero(owner == gi)[0]
        for i in range(len(sd)):
            for j in range(i + 1, len(sd)):
                d = abs(sd[j] - sd[i])
                by_d.setdefault(d, []).append(float((zc[idx[i]] * zc[idx[j]])[usecells].mean()))
    rng2 = np.random.default_rng(seed + 1)
    far = []
    for _ in range(2000):
        i, j = rng2.choice(K, 2, replace=False)
        if owner[i] != owner[j]:
            far.append(float((zc[i] * zc[j])[usecells].mean()))
    far = np.array(far)
    out["seed_corr"] = {"unrelated": {"pairs": int(far.size), "mean": float(far.mean()), "sd": float(far.std(ddof=1))},
                        "by_seed_diff": {str(d): {"pairs": len(v), "mean": float(np.mean(v)),
                                                  "z_vs_unrelated": float((np.mean(v) - far.mean()) / (far.std(ddof=1) / math.sqrt(len(v))))}
                                         for d, v in sorted(by_d.items()) if d <= 15}}
    lag_all = [x for d, v in by_d.items() if d <= 15 for x in v]
    if lag_all:
        out["seed_corr"]["all_within_group"] = {"pairs": len(lag_all), "mean": float(np.mean(lag_all)),
                                                "z_vs_unrelated": float((np.mean(lag_all) - far.mean())
                                                                        / (far.std(ddof=1) / math.sqrt(len(lag_all))))}

    # 全チャンクの組を種の差で分けた相関（グループをまたぐ組も。種が近いだけで似るかを見る）
    seeds_all = np.concatenate([np.array(g["seeds"] if len(g["seeds"]) == len(g["ions"]) else [-1] * len(g["ions"]))
                                for g in groups])
    Z = zc[:, usecells]
    C = Z @ Z.T / Z.shape[1]
    iu = np.triu_indices(K, 1)
    ok_pair = (seeds_all[iu[0]] > 0) & (seeds_all[iu[1]] > 0)
    dd = np.abs(seeds_all[iu[0]] - seeds_all[iu[1]])
    cc = C[iu]
    bands = [(1, 1), (2, 3), (4, 15), (16, 255), (256, 9999), (10000, 10 ** 6)]
    out["seed_corr"]["by_seed_band_all_pairs"] = {
        f"{lo}-{hi}": {"pairs": int((ok_pair & (dd >= lo) & (dd <= hi)).sum()),
                       "mean": float(cc[ok_pair & (dd >= lo) & (dd <= hi)].mean()) if (ok_pair & (dd >= lo) & (dd <= hi)).any() else None,
                       "sd": float(cc[ok_pair & (dd >= lo) & (dd <= hi)].std()) if (ok_pair & (dd >= lo) & (dd <= hi)).any() else None}
        for lo, hi in bands}
    out["seed_corr"]["expected_baseline"] = -1.0 / (K - 1)
    out["seed_corr"]["identical_chunk_pairs"] = int((cc > 0.999).sum())

    # ---- rounding ----
    sd_diff = np.sqrt(np.where(s2_all > 0, s2_all, np.inf) * (2 / (alli[0] * k)))
    out["rounding_over_sigma_max"] = float((5e-5 * np.abs(mu_all) / sd_diff)[usecells].max())
    out["depth_of_counted"] = [float(depth[usecells.any(axis=1)].min()), float(depth[usecells.any(axis=1)].max())]
    return out


def main() -> int:
    args = sys.argv[1:]
    name, n_boot = "VACANCY.txt", 4000
    if "--file" in args:
        i = args.index("--file")
        name = args[i + 1]
        del args[i:i + 2]
    if "--boot" in args:
        i = args.index("--boot")
        n_boot = int(args[i + 1])
        del args[i:i + 2]
    if len(args) < 2:
        print(__doc__)
        return 2
    sys.stdout.reconfigure(encoding="utf-8")
    res = analyze([Path(a) for a in args[1:]], name, n_boot)
    Path(args[0]).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")

    def strip(v):
        if isinstance(v, dict):
            return {k: strip(x) for k, x in v.items() if k not in ("rows", "singles_out3_rows", "groups_out3_rows", "per_pair", "hist_out_per_run")}
        return v
    print(json.dumps(strip(res), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
