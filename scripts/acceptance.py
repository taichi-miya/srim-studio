"""Spec §7.9 の受け入れ確認を本物の TRIM で測る（Task 23 Step 3）。

使い方: python scripts/acceptance.py <ASCII の作業フォルダ> [--no-draw] [段 ...]
  --no-draw を付けると、アプリの既定と同じく描画を止めて測る（自己確認は時計の外で 1 回。判定は作業フォルダに保存）。
  描画あり・なしは別の作業フォルダで測ること（記録の段の名前は同じ）。
  環境変数: SRIM_STUDIO_SRIM_DIR（SRIM フォルダ）、SRIM_REAL_DIR（既存の結果 20260928_* の親）。
  段を省くと全部を順に走らせる。終わった段は <作業フォルダ>/acceptance.jsonl に 1 行ずつ追記し、次からは飛ばす。
  `report` 段は測定をせず、jsonl から判定の表を <作業フォルダ>/acceptance_tables.md に書いて標準出力にも出す。

測る段（時間を測る段は同時に他の TRIM を走らせないこと。TRIM はセッション共有の画面ロックを取り合う）:
  kp_auto / al2o3_auto / yag_auto : 既存の結果と同じ TRIM.IN（イオン数だけ N_KP）を、空の speeds から試走・試し撃ち→実行
  kp_single  : 同じ入力を 1 チャンク・同時 1 本で（基準 1 と 2 の「単独」）
  kp_fixed16 : 同じ入力を 16 チャンク・同時 16 本で（基準 1 の「16 分割」、基準 2 の固定 16 本）
  fc_auto / fc_single / fc_fixed16 : Full cascade（calc=2）で同じ比較（N_FC イオン）
  fc_events  : Full cascade・N_EV イオン・8 分割、COLLISON（イオンのみ）・BACKSCAT・TRANSMIT をオン（基準 5、Step 2）
  bt_probe   : He 20 keV → SiO2 0.15 µm・1600 イオン、K-P・4 分割、BACKSCAT・TRANSMIT をオン（データ行のある書式の確認）
"""
from __future__ import annotations

import functools
import json
import os
import sys
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from srim_studio.core import nodraw  # noqa: E402
from srim_studio.core.elements import load_atomdata  # noqa: E402
from srim_studio.core.eta import job_seconds  # noqa: E402
from srim_studio.core.outputs import summarize  # noqa: E402
from srim_studio.core.scheduler import Job, Runner, speed_key  # noqa: E402
from srim_studio.core.srimtxt import parse_table, read_total_ions  # noqa: E402
from srim_studio.core.trimin import Beam, Layer, TargetAtom, read_trim_in  # noqa: E402

CAP = 16            # 自動調整の上限（既定の Config.workers は物理コア − 1。この PC では 15）
N_KP = int(os.environ.get("SRIM_ACCEPT_N_KP", "10000"))   # K-P のイオン数（大きいチャンクで比べるとき変える）
N_FC = 800
N_EV = 2000
REAL = {"kp": "SiO2", "al2o3": "Al2O3", "yag": "YAG"}
SEEDS = {"kp_auto": 3001, "al2o3_auto": 3101, "yag_auto": 3201, "kp_single": 1001, "kp_fixed16": 2001,
         "fc_auto": 4001, "fc_single": 4101, "fc_fixed16": 4201, "fc_events": 5001, "bt_probe": 6001}
ND = False          # --no-draw
ORDER = ["kp_auto", "al2o3_auto", "yag_auto", "kp_single", "kp_fixed16",
         "fc_auto", "fc_single", "fc_fixed16", "fc_events", "bt_probe"]


def real_input(material: str, n: int, seed: int, calc: int = 1, disk=(0, 0, 0, 0, 0, 0)):
    srim = Path(os.environ["SRIM_STUDIO_SRIM_DIR"])
    d = Path(os.environ["SRIM_REAL_DIR"]) / f"20260928_{material}_Si_3MeV"
    inp = read_trim_in((d / "TRIM.IN").read_text(encoding="latin-1"), load_atomdata(srim / "Data" / "ATOMDATA"))
    return replace(inp, n_ions=n, seed=seed, calc=calc, disk=tuple(disk), title="acceptance"), d


def header_vacancies(text: str) -> float | None:
    for ln in text.splitlines():
        if "Total Target Vacancies" in ln:
            return float(ln.split("=")[1].split()[0])
    return None


def load_rows(base: Path) -> dict[str, dict]:
    p = base / "acceptance.jsonl"
    rows = {}
    if p.is_file():
        for ln in p.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                r = json.loads(ln)
                rows[r["stage"]] = r
    return rows


def save_row(base: Path, row: dict) -> None:
    with (base / "acceptance.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def event_check(merged: Path, chunks: Path) -> dict:
    """合算したイベントファイルの確認：イオン番号の欄（COLLISON は集計行 `- For Ion`）が 1..N の範囲で昇順か、
    行数がチャンクの合計と同じか、見出しだけのチャンクがいくつあったか。"""
    import re
    out = {}
    pats = {"COLLISON.txt": re.compile(r"^- For Ion (\d+):"), "TRANSMIT.txt": re.compile(r"^T\s*(\d+)\s"),
            "BACKSCAT.txt": re.compile(r"^B\s*(\d+)\s"), "TRIMOUT.txt": re.compile(r"^[STB]\s*(\d+)\s")}
    for name, rx in pats.items():
        f = merged / name
        if not f.is_file():
            continue

        def nums(p: Path) -> list[int]:
            return [int(m.group(1)) for ln in p.read_bytes().decode("latin-1").splitlines() if (m := rx.match(ln))]
        got = nums(f)
        per = [nums(c / name) for c in sorted(chunks.glob("c*"))]
        out[name] = {"lines": len(got), "chunk_lines": sum(len(p) for p in per),
                     "header_only_chunks": sum(1 for p in per if not p),
                     "ascending": got == sorted(got), "max_ion": max(got, default=0)}
    return out


def fixed_speeds(trial: dict, key: str, conc: int, sec: float | None = None) -> dict:
    s = sec if sec is not None else trial["sec_per_ion"]
    return {key: {"sec_per_ion": trial["sec_per_ion"], "overhead_sec": trial["overhead_sec"],
                  "best_conc": conc, "curve": {str(conc): conc / s}}}


def run_stage(stage: str, base: Path, rows: dict) -> dict:
    srim = Path(os.environ["SRIM_STUDIO_SRIM_DIR"])
    seed = SEEDS[stage]
    calc = 2 if stage.startswith("fc") else 1
    n = {1: N_KP, 2: N_FC}[calc]
    disk = (0, 0, 0, 0, 0, 0)
    split = True
    workers = CAP
    sp_path = base / f"speeds_{stage}.json"
    sp_path.unlink(missing_ok=True)
    nodraw.speeds_file(sp_path, True).unlink(missing_ok=True)
    if stage == "fc_events":
        n, disk = N_EV, (0, 1, 1, 0, 1, 0)
    if stage == "bt_probe":
        si = TargetAtom("Si", 14, 28.0855, 1 / 3, 37.0, 2.0, 4.7)
        o = TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
        from srim_studio.core.trimin import TrimInput
        inp = TrimInput(Beam("He", 2, 4.0026, 20.0), [Layer("SiO2", 1500.0, 2.65, [si, o])], 1600,
                        calc=1, seed=seed, title="acceptance", disk=(0, 1, 1, 0, 0, 0))
        real_dir = None
    else:
        inp, real_dir = real_input(REAL.get(stage.split("_")[0], "SiO2"), n, seed, calc, disk)
    key = speed_key(inp)
    auto = stage.endswith("_auto")
    if stage.endswith("_single"):
        split, workers = False, 1
        sp_path = None
    elif stage.endswith("_fixed16") or stage in ("fc_events", "bt_probe"):
        src = {"kp_fixed16": "kp_auto", "fc_fixed16": "fc_auto", "fc_events": "fc_auto"}.get(stage)
        if src:
            if src not in rows:
                raise SystemExit(f"{stage} には先に {src} が要る")
            trial = {"sec_per_ion": rows[src]["sec_per_ion"], "overhead_sec": rows[src]["overhead_sec"]}
        else:
            trial = {"sec_per_ion": 0.005, "overhead_sec": 1.0}
        if stage.endswith("_fixed16"):
            sp = fixed_speeds(trial, key, 16)
        else:
            conc = 8 if stage == "fc_events" else 4
            # チャンク数をちょうど conc にする（plan_chunks は max(conc, ceil(n·秒/60))）
            sp = fixed_speeds(trial, key, conc, min(trial["sec_per_ion"], conc * 60.0 / inp.n_ions))
        nodraw.speeds_file(sp_path, ND).write_text(json.dumps(sp))
    job = Job(stage, stage, inp, split)
    out = base / "out" / stage
    r = Runner(srim, base / "work", out, workers, speeds_path=sp_path, no_draw=ND,
               verdict_path=base / nodraw.CHECK_FILE)
    row = {"stage": stage, "n": inp.n_ions, "calc": inp.calc, "cap": workers, "disk": list(inp.disk),
           "no_draw_wanted": ND, "started": datetime.now().isoformat(timespec="seconds")}
    try:
        if ND:
            t0 = time.perf_counter()
            r._settle_no_draw()        # 初回の自己確認は時計の外（アプリでは 1 回だけ）
            row["self_check_sec"] = time.perf_counter() - t0
            row["no_draw_active"] = r.no_draw_active
            if not r.no_draw_active:
                raise SystemExit(f"{stage}: 描画を止められませんでした（{r.no_draw_notice}）")
        if auto:
            t0 = time.perf_counter()
            r.estimate([job])
            row["estimate_sec"] = time.perf_counter() - t0
            sp = r.speeds[key]
            row.update(sec_per_ion=sp["sec_per_ion"], overhead_sec=sp["overhead_sec"],
                       best_conc=sp.get("best_conc"), curve=sp.get("curve"))
            row["eta_pred_sec"] = job_seconds(job, r.speeds, workers)
        t0 = time.perf_counter()
        r.start([job])
        row["eta_status_sec"] = r.status()["eta_sec"]
        r.wait()
        wall = time.perf_counter() - t0
        st = r.status()
        js = st["jobs"][0]
        rec = r._recs[0]
        row.update(wall_sec=wall, ions_per_s=inp.n_ions / wall, conc=rec.conc, chunks=len(rec.chunks),
                   state=js["state"], error=js["error"], job_dir=js["out_dir"],
                   seeds=[c.seed for c in rec.chunks], chunk_ions=[c.n_ions for c in rec.chunks],
                   chunks_no_draw=sum(1 for c in rec.chunks if c.no_draw))
        merged = Path(js["out_dir"]) / "merged"
        if js["state"] == "done":
            row["summary"] = summarize(merged)
            vac_text = (merged / "VACANCY.txt").read_text(encoding="latin-1")
            row["header_vac"] = header_vacancies(vac_text)
            row["total_ions"] = read_total_ions(vac_text)
            row["events"] = event_check(merged, Path(js["out_dir"]) / "chunks")
        if real_dir is not None:
            row["real"] = real_dir.name
            row["real_summary"] = summarize(real_dir)
            row["real_header_vac"] = header_vacancies((real_dir / "VACANCY.txt").read_text(encoding="latin-1"))
    finally:
        r.cancel()
        r.wait(60)
    return row


# ---- 判定 ----

P_3SIGMA = 0.0026997960632601866   # 正規分布で |z| > 3 になる確率（両側）


def _betacf(a: float, b: float, x: float) -> float:
    """不完全ベータ関数の連分数（Numerical Recipes の betacf）。"""
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > 1e-300 else 1e-300)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        for aa in (m * (b - m) * x / ((qam + m2) * (a + m2)), -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))):
            d = 1.0 + aa * d
            d = 1.0 / (d if abs(d) > 1e-300 else 1e-300)
            c = 1.0 + aa / c
            c = c if abs(c) > 1e-300 else 1e-300
            h *= d * c
        if abs(d * c - 1.0) < 1e-14:
            break
    return h


def t_two_sided(x: float, df: int) -> float:
    """自由度 df の t 分布で |T| > x になる確率（scipy なしで、2·t.sf(x, df) と同じ値）。"""
    import math
    if x <= 0:
        return 1.0
    z = df / (df + x * x)
    a, b = df / 2.0, 0.5
    lbt = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(z) + b * math.log(1 - z)
    if z < (a + 1) / (a + b + 2):
        return math.exp(lbt) * _betacf(a, b, z) / a
    return 1.0 - math.exp(lbt) * _betacf(b, a, 1 - z) / b


def t_critical(df: int, p: float = P_3SIGMA) -> float:
    """|T| > c の確率が p になる c（自由度 df）。df = 15 で 3.586、7 で 4.530、31 で 3.261。"""
    lo, hi = 0.0, 1e3
    for _ in range(200):
        mid = (lo + hi) / 2
        if t_two_sided(mid, df) > p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def sample_excess_kurtosis(t: np.ndarray) -> np.ndarray:
    """チャンクの値（axis 0 がチャンク）の超過尖度。偏りを直した G2（正規なら平均 0）。チャンクが 4 本未満なら 0。"""
    k = t.shape[0]
    if k < 4:
        return np.zeros(t.shape[1:])
    d = t - t.mean(axis=0)
    m2 = (d ** 2).mean(axis=0)
    m4 = (d ** 4).mean(axis=0)
    g2 = np.where(m2 > 0, m4 / np.where(m2 > 0, m2, 1) ** 2 - 3.0, 0.0)
    return np.where(m2 > 0, ((k + 1) * g2 + 6) * (k - 1) / ((k - 2) * (k - 3)), 0.0)


def expected_outliers(t: np.ndarray, use: np.ndarray, crit: float) -> float:
    """t 分布の線を越えるセルの数の期待値を、チャンクの値の裾の重さ（尖り κ）で補正して出す。
    k 本から出した分散の揺れは正規なら 2/(k−1) だが、裾が重いと 2/(k−1) + κ/k に増える（σ が小さく出る回が増え、
    外れが増える）。分散の揺れが同じになる自由度 df = 2 / (2/(k−1) + κ/k) の t 分布で、各セルの外れの確率を足す。
    κ は 0 未満を 0 にする（正規より軽い裾で線を緩めない）。"""
    k = t.shape[0]
    kap = np.clip(sample_excess_kurtosis(t), 0.0, None)
    df = 2.0 / (2.0 / (k - 1) + kap / k)
    return float(sum(_t_tail_cached(round(float(crit), 6), round(float(v), 2)) for v in df[use]))


@functools.lru_cache(maxsize=None)
def _t_tail_cached(x: float, df: float) -> float:
    return t_two_sided(x, df)


def poisson_tail(c: int, lam: float) -> float:
    """X ~ Poisson(lam) で X ≥ c になる確率。"""
    import math
    if c <= 0:
        return 1.0
    term, s = math.exp(-lam), 0.0
    for i in range(c):
        s += term
        term *= lam / (i + 1)
    return max(0.0, 1.0 - s)


COUNT_ALPHA = 1e-4    # 外れたセルの数がこれより起きにくい多さなら不合格（2026-12-12 の調査で決めた。下の per_bin）


def per_bin(single_dir: Path, split_dir: Path, name: str, poisson_floor: bool = False) -> dict:
    """単独と分割の結果フォルダから表を読み、per_bin_arrays で比べる。"""
    single_text = (single_dir / "merged" / name).read_text(encoding="latin-1")
    chunk_dirs = sorted((split_dir / "chunks").glob("c*"))
    texts = [(c / name).read_text(encoding="latin-1") for c in chunk_dirs]
    res = per_bin_arrays(parse_table(single_text), read_total_ions(single_text),
                         parse_table((split_dir / "merged" / name).read_text(encoding="latin-1")),
                         [parse_table(x) for x in texts], np.array([read_total_ions(x) for x in texts]), poisson_floor)
    res["file"] = name
    return res


def per_bin_arrays(single: np.ndarray, n_s: float, merged: np.ndarray, tabs: list[np.ndarray], ions: np.ndarray,
                   poisson_floor: bool = False) -> dict:
    """単独と分割の各ビンの差を、チャンク間のばらつきから出した σ と比べる（表は 1 列目が深さ）。
    チャンク i（n_i イオン）の 1 イオンあたりの値 t_i から、1 イオンあたりの分散 s² = Σ n_i (t_i − w)² / (k − 1)
    （w はチャンクのイオン数重み平均）。
    単独（N_s）と分割（N_m）は独立なので σ_diff = s √(1/N_s + 1/N_m)。
    σ を k 本のチャンクから見積もるので、差 / σ_diff は正規ではなく自由度 k − 1 の t 分布に従う。
    合格の線は「正規の 3σ と同じ外れの確率（0.27 %）」になる t 分布の値（k = 16 なら 3.59、`t_critical`）。
    s = 0 のビン（全チャンクで同じ値、多くは 0）は差も 0 なら合格。
    チャンクがほぼ 0 のセル（値が 0 でないチャンクが半分未満。飛程より深い裾など）は、数が少なすぎて
    チャンク間のばらつきが σ を過小に見積もる（全部 0 で σ = 0、「∞σ」になる）ので数えない（skipped に数だけ残す）。
    poisson_floor：RANGE のイオン分布（列 1）は止まったイオンの数の度数分布なので、数が少ないビンでは
    チャンク間のばらつきが σ を過小に見積もる（全チャンク 0・単独だけ 1 個 → s = 0）。このときは
    両方を合わせた個数から出したポアソンの分散 λ(1/N_s + 1/N_m)/Δz²（λ は 1 イオンあたりの個数）を下限にする。
    expected_out は偶然で外れるセル数の期待値（数えたセル × 0.27 %、チャンクの値が正規分布のとき）。

    判定（ok）は「外れたセルの数」で決める（2026-12-12 の調査、01_設計/2026-12-12_統計のずれ_調査）：
    - チャンクの値は正規より裾が重い（まれに大きな反跳）。k 本から出した σ が小さく出る回が増え、1 セルの外れの率は
      0.27 % より高い（同じ入力の結果を並べ替えて測ると、K-P 2,500 イオン/チャンクで 1.1 倍、625 で 1.2 倍、
      Full cascade 50 で 2.0 倍）。そこで期待値をチャンクの値の尖りで補正する（expected_out_adj、expected_outliers）。
    - 外れはまとまって出る（隣のビン・同じビンの別の列。1 つの大きな反跳が複数のセルに効く）ので、ポアソンより
      多くなりやすい。外れの数が補正した期待値のポアソン分布で COUNT_ALPHA（1e-4）より起きにくいときだけ不合格。
      並べ替えで測った「正しい合算が不合格になる率」は K-P 0〜0.03 %、Full cascade 50 イオン/チャンクで 0.3 %
      （前の「99 % 以上のセルが合格」は 166 セルで外れ 2 個から不合格になり、9〜17 %）。
    out_single_high は外れのうち単独 > 合算の数。σ を分割の側だけから出すので、正の歪みがあると
    「分割のチャンクに大きな反跳が少ない → 分割の平均も σ も小さい → 単独 > 合算で外れ」が多くなる（偏りではない）。
    s² はチャンクのイオン数重み平均 w のまわりで出す（2026-12-12 まで合算の表 m のまわりだった。合算が間違っていると
    そのずれが σ に入り、ずれ自体を隠す：合算が一様に 5 % 大きい表でも外れ 0 になった）。合算の表と w の
    最大相対差（merge_vs_weighted、書き出しの 5 桁の丸めで約 5e-5）と、深さの列が一致するか（depth_match）も返す。"""
    t = np.stack([tb[:, 1:] for tb in tabs])                  # (k, bins, cols)
    m = merged[:, 1:]
    w = (ions[:, None, None] * t).sum(axis=0) / ions.sum()
    s2 = (ions[:, None, None] * (t - w[None]) ** 2).sum(axis=0) / (len(tabs) - 1)
    big = np.abs(w) > 1e-6 * max(float(np.abs(w).max()), 1e-300)
    merge_rel = float(np.max(np.where(big, np.abs(m - w) / np.where(big, np.abs(w), 1), 0))) if w.size else 0.0
    # 深さの列も合算の表は 5 桁（1200.01 → 1.2000E+03）なので、相対 1e-4 で比べる（ビンの幅 300 Å よりずっと細かい）
    depth_match = all(tb.shape == merged.shape and np.allclose(tb[:, 0], merged[:, 0], rtol=1e-4) for tb in tabs) \
        and single.shape == merged.shape and bool(np.allclose(single[:, 0], merged[:, 0], rtol=1e-4))
    n_m = ions.sum()
    var = s2 * (1 / n_s + 1 / n_m)
    if poisson_floor:
        dz = np.diff(merged[:, 0], prepend=0.0) * 1e-8            # ビン幅 [cm]
        lam = (single[:, 1] * n_s + m[:, 0] * n_m) * dz / (n_s + n_m)
        var[:, 0] = np.maximum(var[:, 0], lam * (1 / n_s + 1 / n_m) / dz ** 2)
    sd = np.sqrt(var)
    d = np.abs(single[:, 1:] - m)
    tol = 1e-9 * np.maximum(np.abs(m), np.abs(single[:, 1:])) + 1e-30
    k = len(tabs)
    crit = t_critical(k - 1)
    ok = np.where(sd > 0, d <= crit * sd, d <= tol)
    use_chunks = (t != 0).sum(axis=0) * 2 >= k                # 値のあるチャンクが半分以上のセルだけ数える
    use = use_chunks.copy()
    if poisson_floor:
        use[:, 0] = True                                        # 下限つきの列はポアソンの σ で数える
    sig = np.where(sd > 0, d / np.where(sd > 0, sd, 1), 0)
    worst = float(np.max(np.where(use, sig, 0))) if use.any() else 0.0
    cells = int(use.sum())
    n_out = int((~ok & use).sum())
    # 尖りの補正は値のあるチャンクが半分以上のセルだけ。下限のためだけに数えるセル（ほぼ 0 のチャンクばかり）は
    # 尖りが大きく出て期待値を不当に大きくするので、正規の率のまま（そこの σ は主にポアソンの下限で、外れはもっと少ない）
    lam = expected_outliers(t, use & use_chunks, crit) + P_3SIGMA * int((use & ~use_chunks).sum())
    signed = np.where(sd > 0, (single[:, 1:] - m) / np.where(sd > 0, sd, 1), 0)
    p_count = poisson_tail(n_out, lam)
    return {"cells": cells, "pass": cells - n_out, "out": n_out,
            "fraction": float((cells - n_out) / cells) if cells else 1.0,
            "worst_sigma": worst, "chunks": k, "crit": crit, "skipped": int((~use).sum()),
            "expected_out": cells * P_3SIGMA, "expected_out_adj": lam,
            "p_count": p_count, "ok": bool(p_count >= COUNT_ALPHA),
            "out_single_high": int((~ok & use & (signed > 0)).sum()),
            "merge_vs_weighted": merge_rel, "depth_match": depth_match}


def pct(a: float, b: float) -> float:
    return (a - b) / b * 100


def report(base: Path) -> str:
    rows = load_rows(base)
    for r in rows.values():   # 要約は今のコードで読み直す（記録したあとに outputs を直しても表が古くならない）
        if r.get("state") == "done" and Path(r["job_dir"], "merged").is_dir():
            r["summary"] = summarize(Path(r["job_dir"]) / "merged")
        if r.get("real"):
            r["real_summary"] = summarize(Path(os.environ["SRIM_REAL_DIR"]) / r["real"])
    L = ["| 基準 | 内容 | 数値 | 判定 |", "|---|---|---|---|"]
    res = {}

    def line(no, what, num, ok):
        res[no] = res.get(no, True) and ok
        L.append(f"| {no} | {what} | {num} | {'合格' if ok else '不合格'} |")

    s, f = rows.get("kp_single"), rows.get("kp_fixed16")
    if s and f and s.get("summary") and f.get("summary"):
        for q in ("total_vac_per_ion", "mean_range_um"):
            dv = pct(f["summary"][q], s["summary"][q])
            line(1, f"{q}（16 分割 vs 単独、{s['n']} イオン）",
                 f"{f['summary'][q]:.5g} vs {s['summary'][q]:.5g}（{dv:+.2f} %）", abs(dv) <= 1.0)
        for name, floor in (("VACANCY.txt", False), ("RANGE.txt", False), ("RANGE.txt", True)):
            pb = per_bin(Path(s["job_dir"]), Path(f["job_dir"]), name, floor)
            if name == "VACANCY.txt":
                line(1, "VACANCY.txt の合算の表 = チャンクのイオン数重み平均（書き出しの 5 桁の丸め 1e-4 以内）・深さの列が同じ",
                     f"最大相対差 {pb['merge_vs_weighted']:.1e}、深さ {'一致' if pb['depth_match'] else '不一致'}",
                     pb["merge_vs_weighted"] <= 1e-4 and pb["depth_match"])
            what = (f"{name} の各ビン・各列で t 分布の線（自由度 {pb['chunks'] - 1}、{pb['crit']:.2f}σ）を越えたセルの数が、"
                    f"偶然で起きる範囲（裾の重さで補正した期待値のポアソン分布で確率 {COUNT_ALPHA:g} 以上）"
                    + ("（イオン分布の σ にポアソンの下限）" if floor else
                       "（σ はチャンク間のばらつきだけ）" if name == "RANGE.txt" else ""))
            ok = pb["ok"]
            num = (f"外れ {pb['out']}/{pb['cells']}（うち単独 > 合算 {pb['out_single_high']}、最大 {pb['worst_sigma']:.2f}σ）、"
                   f"期待値 {pb['expected_out_adj']:.2f} 個（正規なら {pb['expected_out']:.2f}）、"
                   f"これ以上になる確率 {pb['p_count']:.2g}、ほぼ 0 のセル {pb['skipped']} を除外")
            if name == "RANGE.txt" and not floor:
                L.append(f"| 1（参考） | {what} | {num} | {'合格' if ok else '下の行で判定'} |")
                continue
            line(1, what, num, ok)
        line(1, "16 分割の種がすべて異なる", f"{len(set(f['seeds']))}/{len(f['seeds'])}",
             len(set(f["seeds"])) == len(f["seeds"]) == 16)
    # 基準 2（設計書どおり）：K-P quick で 16 ワーカーの壁時計 ≤ 単独の 1/8（同じイオン数なので壁時計の比 ≥ 8）。
    # Full cascade は設計書の基準ではないので参考として同じ比を出す
    for kind in ("kp", "fc"):
        s1 = rows.get(f"{kind}_single")
        for st, what in ((f"{kind}_fixed16", "16 本固定"), (f"{kind}_auto", "自動")):
            x = rows.get(st)
            if not (s1 and x and "wall_sec" in x and "wall_sec" in s1):
                continue
            ratio = s1["wall_sec"] / x["wall_sec"]
            what = f"{kind.upper()}：{what}（同時 {x['conc']} 本・{x['chunks']} チャンク）の壁時計 ≤ 単独の 1/8"
            num = f"{s1['wall_sec']:.1f} / {x['wall_sec']:.1f} s = {ratio:.2f}×"
            if kind == "kp":
                line(2, what, num, ratio >= 8.0)
            else:
                L.append(f"| 2（参考） | {what} | {num} | {'≥ 8' if ratio >= 8.0 else '< 8'} |")
    for st in ("kp_auto", "al2o3_auto", "yag_auto"):
        a = rows.get(st)
        if a and a.get("summary"):
            dv = pct(a["summary"]["total_vac_per_ion"], a["real_summary"]["total_vac_per_ion"])
            line(3, f"{a['real']}：総空孔数/イオン（今回 {a['n']} vs 既存 30000 イオン）",
                 f"{a['summary']['total_vac_per_ion']:.5g} vs {a['real_summary']['total_vac_per_ion']:.5g}（{dv:+.2f} %）",
                 abs(dv) <= 2.0)
    for st in ("kp_auto", "al2o3_auto", "yag_auto"):
        a = rows.get(st)
        if a and a.get("eta_pred_sec"):
            ratio = a["eta_pred_sec"] / a["wall_sec"]
            line(4, f"{st}：見積もり ÷ 実測（同時 {a['conc']} 本・{a['chunks']} チャンク）",
                 f"{a['eta_pred_sec']:.1f} / {a['wall_sec']:.1f} s = {ratio:.2f}", 0.7 <= ratio <= 1.3)
    e = rows.get("fc_events")
    if e:
        ok = e["state"] == "done" and e.get("total_ions") == e["n"] and e["chunks"] == 8
        line(5, f"Full cascade {e['n']} イオン・{e['chunks']} 分割（COLLISON/BACKSCAT/TRANSMIT オン）",
             f"状態 {e['state']}、Total Ions {e.get('total_ions')}" + (f"、{e['error']}" if e.get("error") else ""), ok)
    L.append("")
    L.append("判定まとめ: " + "、".join(f"基準 {k} {'合格' if v else '不合格'}" for k, v in sorted(res.items())))
    L.append("")
    L.append("| 段 | イオン | calc | 上限 | 同時 | チャンク | 壁時計 s | ions/s | 試走＋試し撃ち s | best_conc | curve（ions/s） |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for st in ORDER:
        r = rows.get(st)
        if not r or "wall_sec" not in r:
            continue
        curve = ", ".join(f"{k}:{v:.1f}" for k, v in sorted((r.get("curve") or {}).items(), key=lambda kv: int(kv[0])))
        est = f"{r['estimate_sec']:.1f}" if r.get("estimate_sec") else "–"
        L.append(f"| {st} | {r['n']} | {r['calc']} | {r['cap']} | {r['conc']} | {r['chunks']} | {r['wall_sec']:.1f} | "
                 f"{r['ions_per_s']:.1f} | {est} | {r.get('best_conc') or '–'} | {curve or '–'} |")
    L.append("")
    L.append("| 段 | 総空孔数/イオン（表の積分） | 見出しの Total Target Vacancies | 平均射影飛程 µm | straggling µm |")
    L.append("|---|---|---|---|---|")
    for st in ORDER:
        r = rows.get(st)
        if r and r.get("summary"):
            sm = r["summary"]
            L.append(f"| {st} | {sm['total_vac_per_ion']:.5g} | {r.get('header_vac')} | {sm['mean_range_um']:.4f} | "
                     f"{sm['straggle_um']:.4f} |")
            if r.get("real_summary") and st in ("kp_auto", "al2o3_auto", "yag_auto"):
                rs = r["real_summary"]
                L.append(f"| 既存 {r['real']} | {rs['total_vac_per_ion']:.5g} | {r.get('real_header_vac')} | "
                         f"{rs['mean_range_um']:.4f} | {rs['straggle_um']:.4f} |")
    return "\n".join(L) + "\n"


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    global ND
    sys.stdout.reconfigure(encoding="utf-8")   # 表の ≤ などを cp932 のコンソールでも落とさない
    args = sys.argv[1:]
    if "--no-draw" in args:
        ND = True
        args.remove("--no-draw")
    base = Path(args[0])
    base.mkdir(parents=True, exist_ok=True)
    stages = args[1:] or ORDER + ["report"]
    for st in stages:
        if st == "report":
            text = report(base)
            (base / "acceptance_tables.md").write_text(text, encoding="utf-8")
            print(text, flush=True)
            continue
        rows = load_rows(base)
        if st in rows:
            print(f"{st}: 記録済み（飛ばす）", flush=True)
            continue
        print(f"{st}: 開始 {datetime.now():%H:%M:%S}", flush=True)
        row = run_stage(st, base, rows)
        save_row(base, row)
        print(f"{st}: {row.get('state')} 壁時計 {row.get('wall_sec', 0):.1f} s, {row.get('ions_per_s', 0):.1f} ions/s, "
              f"同時 {row.get('conc')}, チャンク {row.get('chunks')}"
              + (f", 試走 {row['estimate_sec']:.1f} s, best {row.get('best_conc')}, 見積もり {row.get('eta_pred_sec')}"
                 if row.get("estimate_sec") else "") + (f", エラー {row['error']}" if row.get("error") else ""),
              flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
