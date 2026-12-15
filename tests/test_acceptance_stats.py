"""scripts/acceptance.py の per_bin（単独と分割の各ビンの比較）の物差し：t 分布の線と、ほぼ 0 のセルの除外。"""
import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

_spec = importlib.util.spec_from_file_location("acceptance", Path(__file__).resolve().parents[1] / "scripts" / "acceptance.py")
acc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(acc)


def test_t_distribution_matches_scipy_values():
    # scipy.stats.t（2026-12-11 に確認）：t.isf(0.0013499, df)、2·t.sf(3, 15)
    assert acc.t_critical(15) == pytest.approx(3.5864232263449534, rel=1e-6)
    assert acc.t_critical(7) == pytest.approx(4.529973678733427, rel=1e-6)
    assert acc.t_critical(31) == pytest.approx(3.2609419188943907, rel=1e-6)
    assert acc.t_two_sided(3.0, 15) == pytest.approx(0.008972737477223333, rel=1e-6)
    assert acc.t_two_sided(3.0, 10 ** 6) == pytest.approx(acc.P_3SIGMA, rel=1e-3)   # 自由度が大きければ正規


def _write(d: Path, rows, ions: int):
    d.mkdir(parents=True, exist_ok=True)
    (d / "X.txt").write_text(json.dumps({"rows": rows, "ions": ions}), encoding="latin-1")


@pytest.fixture
def fake_tables(monkeypatch):
    monkeypatch.setattr(acc, "parse_table", lambda text: np.array(json.loads(text)["rows"], dtype=float))
    monkeypatch.setattr(acc, "read_total_ions", lambda text: json.loads(text)["ions"])


def test_per_bin_uses_t_line_and_skips_near_zero_cells(tmp_path, fake_tables):
    rng = np.random.default_rng(1)
    k, per = 16, 100
    # ビン 1：全チャンクに値（ばらつき 1）。ビン 2：飛程より深い裾（1 本だけ値、ほかは 0）
    vals = 10 + rng.normal(0, 1, k)
    tail = np.zeros(k)
    tail[3] = 0.5
    for i in range(k):
        _write(tmp_path / "split" / "chunks" / f"c{i + 1:03d}", [[1, vals[i]], [2, tail[i]]], per)
    m = [float(np.mean(vals)), float(np.mean(tail))]
    _write(tmp_path / "split" / "merged", [[1, m[0]], [2, m[1]]], k * per)
    s_sd = float(np.sqrt(np.sum(per * (vals - m[0]) ** 2) / (k - 1) * (1 / (k * per) + 1 / (k * per))))
    # 単独は、ビン 1 が 3.3σ ずれ（正規の 3σ なら外れ、t 分布の 3.59 なら内）、ビン 2 は 0.2（分割の σ はほぼ 0）
    _write(tmp_path / "single" / "merged", [[1, m[0] + 3.3 * s_sd], [2, 0.2]], k * per)
    pb = acc.per_bin(tmp_path / "single", tmp_path / "split", "X.txt")
    assert pb["crit"] == pytest.approx(3.586, abs=1e-3) and pb["chunks"] == 16
    assert pb["cells"] == 1 and pb["skipped"] == 1 and pb["pass"] == 1
    assert pb["worst_sigma"] == pytest.approx(3.3, rel=1e-6)
    assert pb["expected_out"] == pytest.approx(acc.P_3SIGMA)
    assert pb["out"] == 0 and pb["ok"] and pb["p_count"] == 1.0 and pb["file"] == "X.txt"


# ---- 2026-12-12：外れの数で判定する（チャンクの値の裾の重さで期待値を補正） ----

def test_poisson_tail_matches_scipy_values():
    # scipy.stats.poisson.sf(c − 1, λ)（2026-12-12 に確認）
    assert acc.poisson_tail(0, 3.0) == 1.0
    assert acc.poisson_tail(1, 0.5) == pytest.approx(1 - np.exp(-0.5), rel=1e-12)
    assert acc.poisson_tail(3, 2.0) == pytest.approx(0.32332358381693654, rel=1e-9)
    assert acc.poisson_tail(6, 0.9) == pytest.approx(0.00034349491310907394, rel=1e-6)
    assert acc.poisson_tail(8, 1.2) == pytest.approx(3.6978867906171055e-05, rel=1e-5)
    assert acc.t_two_sided(3.5864232263449525, 10.5) == pytest.approx(0.004591339756153336, rel=1e-6)   # 整数でない自由度


def test_sample_excess_kurtosis_is_unbiased_for_normal_and_large_for_heavy_tails():
    rng = np.random.default_rng(2)
    k = 16
    assert abs(acc.sample_excess_kurtosis(rng.normal(size=(k, 4000))).mean()) < 0.1
    assert acc.sample_excess_kurtosis(rng.gamma(0.5, size=(k, 4000))).mean() > 2.0      # 真の値 12（16 本では小さく出る）
    flat = np.ones((k, 3))
    assert np.all(acc.sample_excess_kurtosis(flat) == 0)                                   # 全部同じ値（多くは 0）のセル
    assert np.all(acc.sample_excess_kurtosis(rng.normal(size=(3, 5))) == 0)               # 4 本未満


def test_expected_outliers_is_nominal_without_heavy_tails_and_larger_with_them():
    k, crit = 16, acc.t_critical(15)
    two_point = np.tile(np.array([1.0, -1.0] * 8)[:, None], (1, 10))                      # 尖り −2 → 0 にそろえる
    use = np.ones(10, dtype=bool)
    assert acc.expected_outliers(two_point, use, crit) == pytest.approx(10 * acc.P_3SIGMA, rel=1e-4)
    use[:4] = False
    assert acc.expected_outliers(two_point, use, crit) == pytest.approx(6 * acc.P_3SIGMA, rel=1e-4)
    heavy = np.random.default_rng(3).gamma(0.5, size=(k, 200))
    assert acc.expected_outliers(heavy, np.ones(200, dtype=bool), crit) > 2 * 200 * acc.P_3SIGMA


def test_floor_only_cells_keep_the_nominal_rate():
    """RANGE のポアソンの下限で数えるだけのセル（ほぼ 0 のチャンクばかり）は尖りが大きく出るが、期待値は正規の率のまま。"""
    rng = np.random.default_rng(6)
    k, per, cells = 16, 100, 50
    depth = np.arange(1, cells + 1, dtype=float) * 100
    tabs = []
    for i in range(k):
        v = np.zeros(cells)
        v[:10] = 10 + rng.normal(0, 1, 10)                    # 全チャンクに値のあるセル 10
        if i == 0:
            v[10:] = 0.5                                       # 残り 40 セルは 1 本だけ値（深い裾）
        tabs.append(np.column_stack([depth, v]))
    merged = np.column_stack([depth, np.mean([tb[:, 1] for tb in tabs], axis=0)])
    single = merged.copy()
    pb = acc.per_bin_arrays(single, k * per, merged, tabs, np.full(k, float(per)), poisson_floor=True)
    assert pb["cells"] == 50 and pb["out"] == 0
    tail = 40 * acc.P_3SIGMA
    assert tail < pb["expected_out_adj"] < tail + 10 * 3 * acc.P_3SIGMA


def _sim(rng, draw, cells=160, k=16, per=100, scale=1.0, shift_bins=0):
    """同じ分布から k 本のチャンクと、独立な単独（k 本ぶんの平均）を作って per_bin_arrays にかける。"""
    depth = np.arange(1, cells + 1, dtype=float)[:, None]
    tabs = [np.hstack([depth, 10 + draw(rng, (cells, 1))]) for _ in range(k)]
    ions = np.full(k, float(per))
    merged = np.hstack([depth, scale * np.mean([tb[:, 1:] for tb in tabs], axis=0)])
    if shift_bins:
        merged[:, 1] = np.roll(merged[:, 1], shift_bins)
    single = np.hstack([depth, 10 + np.mean([draw(rng, (cells, 1)) for _ in range(k)], axis=0)])
    return acc.per_bin_arrays(single, k * per, merged, tabs, ions)


def test_count_rule_rarely_fails_a_correct_merge_even_with_heavy_tails():
    """正しい合算（単独と分割が同じ分布）で、前の判定（99 % 以上のセルが合格）は裾が重いとよく不合格になる。
    新しい判定（外れの数が補正した期待値で 1e-4 より起きにくいときだけ不合格）はまれにしか不合格にならない。"""
    rng = np.random.default_rng(4)
    normal = lambda r, s: r.normal(0, 1, s)                                       # noqa: E731
    heavy = lambda r, s: r.gamma(1.0, 1.0, s) - 1.0                               # noqa: E731  尖り 6・歪み 2
    for draw, old_max in ((normal, 0.15), (heavy, 1.0)):
        res = [_sim(rng, draw) for _ in range(300)]
        new_fail = np.mean([not r["ok"] for r in res])
        old_fail = np.mean([r["fraction"] < 0.99 for r in res])
        assert new_fail <= 0.01
        assert old_fail <= old_max
    # 裾が重いと前の判定は 1 割以上が不合格、外れは「単独 > 合算」に偏る
    res = [_sim(rng, heavy) for _ in range(300)]
    assert np.mean([r["fraction"] < 0.99 for r in res]) > 0.10
    assert sum(r["expected_out_adj"] for r in res) > 1.5 * sum(r["expected_out"] for r in res)
    hi = sum(r["out_single_high"] for r in res)
    assert hi > 0.6 * sum(r["out"] for r in res)


def test_count_rule_catches_merge_errors():
    rng = np.random.default_rng(5)
    small = lambda r, s: r.normal(0, 0.1, s)                                      # noqa: E731  差の σ は 0.035（値 10 の 0.35 %）
    good = _sim(rng, small)
    assert good["ok"] and good["merge_vs_weighted"] < 1e-12 and good["depth_match"]
    bad = _sim(rng, small, scale=1.05)                                            # 合算が 5 % 大きい
    assert not bad["ok"] and bad["merge_vs_weighted"] == pytest.approx(0.05, rel=1e-9)
    trend = lambda r, s: r.normal(0, 0.1, s) + np.linspace(0, 30, s[0])[:, None]  # noqa: E731  深さで変わる表
    assert not _sim(rng, trend, shift_bins=1)["ok"]                               # ビンが 1 つずれた


def test_depth_check_tolerates_five_digit_rounding_but_not_other_bins():
    # 合算の表は深さも有効数字 5 桁（チャンクの 1200.01 が 1.2000E+03）。それは同じビン、別のビンは不一致
    depth = np.array([300.01, 600.01, 900.01, 1200.01])
    chunk = [np.column_stack([depth, np.full(4, 1.0 + 0.01 * i)]) for i in range(16)]
    merged = np.column_stack([[300.01, 600.01, 900.01, 1200.0], np.mean([c[:, 1] for c in chunk], axis=0)])
    pb =acc.per_bin_arrays(merged.copy(), 1600, merged, chunk, np.full(16, 100.0))
    assert pb["depth_match"]
    merged2 = merged.copy()
    merged2[:, 0] = [600.01, 900.01, 1200.0, 1500.0]
    assert not acc.per_bin_arrays(merged2.copy(), 1600, merged2, chunk, np.full(16, 100.0))["depth_match"]
