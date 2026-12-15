"""analyze_merge_stats.py の JSON から、調査メモ（01_設計/2026-12-12_統計のずれ_調査）に写す数字を短く並べる。

使い方: python scripts/summarize_merge_stats.py <名前>=<JSON> [<名前>=<JSON> ...]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def f(v, nd=3):
    return "–" if v is None else (f"{v:.{nd}f}" if isinstance(v, float) else str(v))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    for arg in [a for a in sys.argv[1:] if not a.startswith("--")]:
        name, path = arg.split("=", 1)
        r = json.loads(Path(path).read_text(encoding="utf-8"))
        rs, km = r["resample"], r["kurt_model"]
        print(f"## {name}: 単独 {r['singles']['n_singles'] if r.get('singles') else len([])}本・グループ {r['groups']}・"
              f"チャンク {r['chunks_total']}（{r['ions_per_chunk']:.0f} イオン）・数えるセル/回 {r['cells_per_run']}")
        for key, v in r["current"].items():
            print(f"  current {key}: 外れ {v['out']}/{v['cells']}  期待 {v['expected']:.2f}  P(≥)={v['p_poisson']:.3g}  組ごと {v['per_pair'][:20]}")
        pr = r["per_run"]
        for kind in ("singles", "groups"):
            z = pr.get(kind)
            if z:
                print(f"  per_run {kind}: n={z['n']} mean={z['mean']:.3f} sd={z['sd']:.3f} |z|>3: {z['out3']}（期待 {z['expected3']:.1f}）"
                      f" |z|>4: {z['out4']} max={z['absmax']:.2f} 尖り={z['excess_kurt']:.2f}")
        if "singles_mean_z2" in pr:
            print(f"  per_run mean z²: 単独 {pr['singles_mean_z2']:.3f}±{f(pr['singles_mean_z2_se'])}  "
                  f"グループ {pr['groups_mean_z2']:.3f}±{pr['groups_mean_z2_se']:.3f}  Levene p={pr['levene_p']:.3g} KS p={pr['ks_p']:.3g}")
        print(f"  resample: 1 セルの率 {rs['rate'] * 100:.3f} %（正規の {rs['rate_over_normal']:.2f} 倍）  1 回の平均 {rs['mean_out_per_run']:.2f} 個"
              f"  P(≥k): {rs['p_ge']}  3 回で P(≥k): { {k: round(v, 4) for k, v in rs['p_ge_3runs'].items()} }")
        print(f"  resample: 前の判定の不合格率 {rs['false_fail']}  単独>合算の割合 {f(rs['frac_single_high'], 2)}  列ごと {rs['by_col']}")
        print(f"  resample: 新しい判定 {rs['new_rule']}")
        print(f"  resample 尖りの帯: {[(b['kurt'], b['cells'], None if b['rate'] is None else round(b['rate'] * 100, 3)) for b in rs['by_kurt']]}")
        s2 = r["s2_ratio"]
        print(f"  s²比: 分散 {s2['var']:.3f}（正規 {s2['var_normal']:.3f}） <0.3: {s2['frac_below_0.3']:.4f}（正規 {s2['normal_below_0.3']:.4f}）"
              f" <0.4: {s2['frac_below_0.4']:.4f}（正規 {s2['normal_below_0.4']:.4f}）")
        print(f"  尖り: 中央 {km['kurt_median']:.2f} 平均 {km['kurt_mean']:.2f} 90% {km['kurt_p90']:.2f} 最大 {km['kurt_max']:.2f} 歪み中央 {km['skew_median']:.2f}"
              f"  予測 {km['pred_over_normal']:.2f} 倍  列ごと {km['by_col']}")
        lp = r["lambda_pred"]
        print(f"  λ（グループ自身の尖りから） 平均 {lp['mean']:.3f}  並べ替えの実際 {lp['resample_mean_out_per_run']:.3f}  正規 {lp['nominal']:.3f}")
        if r.get("singles"):
            s = r["singles"]
            print(f"  単独のばらつき÷予測: 平均 {s['var_ratio_mean']:.3f}（目安 ±{s['var_ratio_mean_se_indep']:.3f}） 列ごと {s['var_ratio_by_col']}")
            b = s["bias_z"]
            print(f"  偏り z（単独の平均 − 全チャンクの平均）: mean {b['mean']:.3f} sd {b['sd']:.3f} max {b['absmax']:.2f} |z|>3 {b['out3']}（期待 {b['expected3']:.2f}）")
        for q, t in r["totals"].items():
            print(f"  {q}: 単独 {t['singles_mean']:.5g}±{t['singles_sd']:.3g}（{t['n_s']}） グループ {t['groups_mean']:.5g}±{t['groups_sd']:.3g}（{t['n_g']}）"
                  f" 差 {t['diff_pct']:+.4f} % z={f(t['z'], 2)} sd比 {f(t['sd_ratio'], 2)}")
        sc = r["seed_corr"]
        print(f"  種: 無関係な組 {sc['unrelated']['mean']:.4f}±{sc['unrelated']['sd']:.3f}（{sc['unrelated']['pairs']}）  基準 {f(sc.get('expected_baseline'), 4)}"
              f"  同じグループ全体 {sc.get('all_within_group')}  ほぼ同じチャンクの組 {sc.get('identical_chunk_pairs')}")
        print(f"  種の差ごと（同じグループ）: { {d: (v['pairs'], round(v['mean'], 4), round(v['z_vs_unrelated'], 2)) for d, v in sc['by_seed_diff'].items()} }")
        if "by_seed_band_all_pairs" in sc:
            print(f"  種の差の帯（全部の組）: { {b: (v['pairs'], None if v['mean'] is None else round(v['mean'], 4)) for b, v in sc['by_seed_band_all_pairs'].items()} }")
        print(f"  丸め/σ 最大 {r['rounding_over_sigma_max']:.4f}  数えたセルの深さ {r['depth_of_counted']}")
        if "--rows" in sys.argv:
            for key in ("one_to_one", "group_pairs_disjoint"):
                for x in r["current"][key]["rows"]:
                    print(f"    {key}: {x['a']} vs {x['b']} {x['col']} ビン {x['bin']}（{x['depth_A']:.0f} Å） z_chunk {x['z_chunk']:+.2f}"
                          f" z_rest {f(x['z_rest'], 2)} σ比 {f(x['sd_chunk_over_rest'], 2)} 尖り {x['kurt']:.2f}")
            for key in ("singles_out3_rows", "groups_out3_rows"):
                for x in r["per_run"].get(key, []):
                    extra = (f" 最大のチャンク z {x['max_chunk_z']:+.2f}、それを除くと {x['z_without_that_chunk']:+.2f}"
                             if "max_chunk_z" in x else "")
                    print(f"    {key}: {x['run']} {x['col']} ビン {x['bin']} z {x['z']:+.2f}{extra}")
        rows = r["current"]["all_single_x_group"]["rows"]
        print(f"  外れたセル（単独×グループ全組、{len(rows)} 個）の σ_chunk/σ_rest の中央 "
              f"{sorted(x['sd_chunk_over_rest'] for x in rows if x['sd_chunk_over_rest'])[len(rows) // 2] if rows else '–'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
