"""並列の速さの受け入れ（設計書 §7.9 基準 2・4、基準 1 の統計）を繰り返して測り直し、時間の内訳も記録する。

使い方: python scripts/remeasure_speedup.py <ASCII の作業フォルダ> run <組> <回> [<回> ...]
        python scripts/remeasure_speedup.py <ASCII の作業フォルダ> report
  --hb-off を付けると、案 H（書き終えた TRIM を待たずに止める）と案 B（チャンクごとの足し込み）を切って測る（対照。別の作業フォルダで）。
  負荷の確認（2026-12-11 夜〜）：各段の前に 5 秒の CPU 使用率が 10 % 以下になるまで待ち、段の後にも 5 秒測る。
  段の最中のほかのプロセスの CPU（全体の忙しさ − 自分の TRIM のジョブ − この Python）も記録し、
  前後どちらかが 10 % を超えるか、最中のほかのプロセスが全体の 10 % を超えたら、その回は捨てて（discards.jsonl）測り直す。
  --draw3 を付けると、止める入口を描画の 3 つだけにして測る（パレットの 2 つを足す前との比較用。別の作業フォルダで）。
  組: kp10（K-P 10,000 イオン：SiO2/Al2O3/YAG 自動・単独・16 本固定）、kp40（K-P 40,000：自動・単独・16 本固定）、
      fc（Full cascade 800：自動・単独・16 本固定）。
  回ごとに <作業フォルダ>/<組>/r<回>/ に acceptance.py と同じ記録（acceptance.jsonl）を作る。種は組と回でずらす。
  描画は止める（アプリの既定）。各段の前に tasklist でほかの TRIM.exe が無いことを確かめ、あれば無くなるまで待って記録する。
  環境変数は acceptance.py と同じ（SRIM_STUDIO_SRIM_DIR、SRIM_REAL_DIR）。
  各段の行に "prof"（Runner の各手順の時刻：ワーカー準備・TRIM 起動・TRIM 実行・出力の移動・合算・合算後の処理）を足す。
"""
from __future__ import annotations

import json
import os
import statistics as stats
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import acceptance as acc  # noqa: E402
from srim_studio.core import scheduler as sch  # noqa: E402
from srim_studio.core import worker as wk  # noqa: E402

SETS = {
    "kp10": (10000, ["kp_auto", "al2o3_auto", "yag_auto", "kp_single", "kp_fixed16"]),
    "kp40": (40000, ["kp_auto", "kp_single", "kp_fixed16"]),
    "fc": (None, ["fc_auto", "fc_single", "fc_fixed16"]),
}
SET_INDEX = {"kp10": 0, "kp40": 1, "fc": 2}
BASE_SEEDS = dict(acc.SEEDS)

# ---- 計測の差し込み（アプリのコードは変えない） ----
EV: list[tuple] = []
_lk = threading.Lock()


def _log(*e) -> None:
    with _lk:
        EV.append(e)


def _wrap_fn(mod, name, tag):
    f = getattr(mod, name)

    def g(*a, **k):
        t0 = time.perf_counter()
        try:
            return f(*a, **k)
        finally:
            _log(tag, t0, time.perf_counter(), threading.current_thread().name)
    setattr(mod, name, g)


def install() -> None:
    _wrap_fn(sch, "prepare_worker", "prepare")
    _wrap_fn(sch, "ensure_runtime", "runtime")
    _wrap_fn(sch, "merge_job", "merge")
    _wrap_fn(sch.IncrementalMerge, "finish", "merge")
    _wrap_fn(sch.IncrementalMerge, "add", "merge_add")
    for name, tag in (("_on_job_merged", "post"), ("_finish", "finish")):
        _wrap_fn(sch.Runner, name, tag)
    fin = sch.Runner._finish

    def finish_hook(self, fatal):
        LOAD["other_end"] = other_load_during()
        LOAD["early_exits"] = getattr(self, "early_exits", None)
        return fin(self, fatal)
    sch.Runner._finish = finish_hook
    st = wk.TrimRun.start

    def start(self):
        t0 = time.perf_counter()
        try:
            return st(self)
        finally:
            _log("launch", t0, time.perf_counter(), threading.current_thread().name, bool(getattr(self, "hidden", False)))
    wk.TrimRun.start = start
    ex = sch.Runner._execute

    def execute(self, slot, wdir, inp, *a, **k):
        t0 = time.perf_counter()
        res = ex(self, slot, wdir, inp, *a, **k)
        t1 = time.perf_counter()
        if res is not None:
            _log("trim", t0, t1, slot, inp.n_ions, res[2])
        return res
    sch.Runner._execute = execute
    col = sch.Runner._collect

    def collect(run, dest, code):
        t0 = time.perf_counter()
        try:
            return col(run, dest, code)
        finally:
            _log("collect", t0, time.perf_counter(), threading.current_thread().name)
    sch.Runner._collect = staticmethod(collect)
    rs = sch.Runner.start

    def rstart(self, jobs):
        LOAD.clear()
        LOAD.update(t0=time.perf_counter(), sys0=_sys_busy(), job0=_job_cpu(self._job), self0=_self_cpu())
        LOAD["runner"] = self
        _log("run_begin", time.perf_counter())
        t0 = time.perf_counter()
        try:
            return rs(self, jobs)
        finally:
            _log("start_call", t0, time.perf_counter())
    sch.Runner.start = rstart


LOAD: dict = {}


def _ft(f) -> int:
    return (f.dwHighDateTime << 32) | f.dwLowDateTime


def _sys_busy() -> float:
    """全 CPU の忙しい時間の合計（秒、全論理 CPU 分）。"""
    import ctypes
    from ctypes import wintypes
    i, k, u = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
    ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(i), ctypes.byref(k), ctypes.byref(u))
    return (_ft(k) + _ft(u) - _ft(i)) / 1e7


def _job_cpu(job) -> float:
    """Runner のジョブオブジェクトに入った TRIM の CPU 秒の合計（JOBOBJECT_BASIC_ACCOUNTING_INFORMATION）。"""
    import ctypes
    h = getattr(job, "_h", None)
    if not h:
        return 0.0
    buf = (ctypes.c_longlong * 6)()
    if not ctypes.windll.kernel32.QueryInformationJobObject(ctypes.c_void_p(h), 1, buf, ctypes.sizeof(buf), None):
        return 0.0
    return (buf[0] + buf[1]) / 1e7


def _self_cpu() -> float:
    import ctypes
    from ctypes import wintypes
    a, b, k, u = (wintypes.FILETIME() for _ in range(4))
    ctypes.windll.kernel32.GetProcessTimes(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(a),
                                           ctypes.byref(b), ctypes.byref(k), ctypes.byref(u))
    return (_ft(k) + _ft(u)) / 1e7


def other_load_during() -> float | None:
    """start からこの呼び出しまでの、ほかのプロセスの CPU（全論理 CPU に対する %）。"""
    if "t0" not in LOAD:
        return None
    r = LOAD["runner"]
    dt = time.perf_counter() - LOAD["t0"]
    busy = _sys_busy() - LOAD["sys0"]
    mine = (_job_cpu(r._job) - LOAD["job0"]) + (_self_cpu() - LOAD["self0"])
    return round(100.0 * max(0.0, busy - mine) / (dt * (os.cpu_count() or 1)), 1) if dt > 0 else None


def _proc_cpu() -> dict[int, tuple[str, float]]:
    """{pid: (名前, CPU 秒)}（開けるプロセスだけ）。"""
    import ctypes
    from ctypes import wintypes
    k32, psapi = ctypes.windll.kernel32, ctypes.windll.psapi
    k32.OpenProcess.restype = wintypes.HANDLE
    arr = (wintypes.DWORD * 4096)()
    got = wintypes.DWORD()
    psapi.EnumProcesses(arr, ctypes.sizeof(arr), ctypes.byref(got))
    out = {}
    for pid in arr[:got.value // 4]:
        h = k32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            continue
        try:
            a, b, k, u = (wintypes.FILETIME() for _ in range(4))
            if k32.GetProcessTimes(wintypes.HANDLE(h), ctypes.byref(a), ctypes.byref(b), ctypes.byref(k), ctypes.byref(u)):
                buf = ctypes.create_unicode_buffer(520)
                n = wintypes.DWORD(520)
                name = buf.value.rsplit("\\", 1)[-1] if k32.QueryFullProcessImageNameW(wintypes.HANDLE(h), 0, buf, ctypes.byref(n)) else str(pid)
                out[pid] = (name, (_ft(k) + _ft(u)) / 1e7)
        finally:
            k32.CloseHandle(wintypes.HANDLE(h))
    return out


def load_sample(sec: float = 5.0) -> tuple[float, list[str]]:
    """sec 秒の全体の CPU 使用率 % と、その間に CPU を多く使ったプロセス（上位 5、平均のコア数）。"""
    a = _proc_cpu()
    cpu = cpu_percent(sec)
    b = _proc_cpu()
    d = sorted(((b[p][1] - a[p][1], b[p][0]) for p in b if p in a), reverse=True)[:5]
    return round(cpu, 1), [f"{n}:{x / sec:.2f}" for x, n in d if x > 0]


def prof_summary(ev: list[tuple]) -> dict:
    """実行（start 以降）の時刻を、start を 0 として秒でまとめる。"""
    begins = [e[1] for e in ev if e[0] == "run_begin"]
    if not begins:
        return {}
    t0 = begins[-1]
    run = [e for e in ev if e[0] != "run_begin" and e[1] >= t0 - 1e-6]

    def spans(tag):
        return [(e[1] - t0, e[2] - t0) for e in run if e[0] == tag]
    trims = [e for e in run if e[0] == "trim"]
    out = {"start_call": sum(b - a for a, b in spans("start_call"))}
    prep = spans("prepare")
    out["prepare_max_end"] = max((b for a, b in prep), default=0.0)
    out["prepare_sum"] = sum(b - a for a, b in prep)
    lau = [b - a for a, b in spans("launch")]
    out["launch_mean"] = stats.mean(lau) if lau else 0.0
    out["launch_max"] = max(lau, default=0.0)
    out["hidden"] = sum(1 for e in run if e[0] == "launch" and e[4])
    out["launches"] = len(lau)
    # trim: (call, return, 実行秒 = 起動後〜終了)
    out["chunks"] = [{"slot": e[3], "n": e[4], "call": round(e[1] - t0, 3), "end": round(e[2] - t0, 3),
                      "run_sec": round(e[5], 3)} for e in trims]
    if trims:
        ends = sorted(e[2] - t0 for e in trims)
        rs = [e[5] for e in trims]
        out["first_end"], out["last_end"] = ends[0], ends[-1]
        out["median_end"] = stats.median(ends)
        out["run_sec_min"], out["run_sec_med"], out["run_sec_max"] = min(rs), stats.median(rs), max(rs)
        out["sec_per_ion_med"] = stats.median(e[5] / e[4] for e in trims)
    col = spans("collect")
    out["collect_sum"] = sum(b - a for a, b in col)
    out["collect_max"] = max((b - a for a, b in col), default=0.0)
    for tag in ("merge", "post", "finish"):
        sp = spans(tag)
        out[tag] = sum(b - a for a, b in sp)
        if sp:
            out[tag + "_end"] = max(b for a, b in sp)
    return out


def trim_running() -> int:
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq TRIM.exe", "/FO", "CSV", "/NH"],
                       capture_output=True, text=True, errors="replace")
    return sum(1 for ln in r.stdout.splitlines() if ln.lower().startswith('"trim.exe"'))


def wait_idle() -> float:
    t0 = time.perf_counter()
    while trim_running():
        time.sleep(10)
    return time.perf_counter() - t0


def cpu_percent(interval: float = 5.0) -> float:
    """全 CPU の使用率（GetSystemTimes の差。psutil なし）。"""
    import ctypes
    from ctypes import wintypes

    def snap():
        i, k, u = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
        ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(i), ctypes.byref(k), ctypes.byref(u))
        return [(f.dwHighDateTime << 32) | f.dwLowDateTime for f in (i, k, u)]
    a = snap()
    time.sleep(interval)
    b = snap()
    idle, tot = b[0] - a[0], (b[1] - a[1]) + (b[2] - a[2])   # カーネル時間はアイドルを含む
    return 100.0 * (tot - idle) / tot if tot else 0.0


def spawn_ms() -> float:
    """32 ビットの cmd.exe を一時停止で起動するのにかかる ms（2026-12-11 夕方に一時 460 ms まで遅くなったのを見張る）。"""
    exe = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "SysWOW64" / "cmd.exe"
    best = 1e9
    for _ in range(3):
        t0 = time.perf_counter()
        p = subprocess.Popen([str(exe)], creationflags=0x4 | 0x08000000)   # CREATE_SUSPENDED | CREATE_NO_WINDOW
        best = min(best, (time.perf_counter() - t0) * 1000)
        p.kill()
        p.wait()
    return best


def quiet_check(max_cpu: float = 10.0, max_spawn_ms: float = 50.0, limit_sec: float = 600.0) -> tuple[float, float]:
    """CPU 使用率とプロセスの起動の速さが落ち着くまで待つ（上限 limit_sec。超えたらそのまま測って記録に残す）。"""
    t0 = time.perf_counter()
    while True:
        cpu, sp = cpu_percent(), spawn_ms()
        if (cpu <= max_cpu and sp <= max_spawn_ms) or time.perf_counter() - t0 > limit_sec:
            return round(cpu, 1), round(sp, 1)
        print(f"  待機：CPU {cpu:.0f} %、起動 {sp:.0f} ms", flush=True)
        time.sleep(20)


def run_set(base: Path, name: str, rep: int) -> None:
    n, stages = SETS[name]
    acc.ND = True
    if n:
        acc.N_KP = n
    off = (SET_INDEX[name] * 8 + rep) * 3000
    acc.SEEDS.clear()
    acc.SEEDS.update({k: v + off for k, v in BASE_SEEDS.items()})
    d = base / name / f"r{rep}"
    d.mkdir(parents=True, exist_ok=True)
    for st in stages:
        rows = acc.load_rows(d)
        if st in rows:
            print(f"{name} r{rep} {st}: 記録済み", flush=True)
            continue
        for attempt in range(6):
            waited = wait_idle()
            cpu, spawn_ms = quiet_check()
            load0, top0 = load_sample()
            if load0 > 10.0:
                print(f"  待機：段の前の 5 秒 {load0:.0f} %（{', '.join(top0)}）", flush=True)
                time.sleep(20)
                continue
            print(f"{name} r{rep} {st}: 開始 {datetime.now():%H:%M:%S}（前 {load0:.1f} %）"
                  + (f"（他の TRIM を {waited:.0f} s 待った）" if waited > 0.5 else ""), flush=True)
            EV.clear()
            LOAD.clear()
            row = acc.run_stage(st, d, rows)
            row["prof"] = prof_summary(list(EV))
            row["other_cpu_during_pct"] = LOAD.get("other_end")
            row["early_exits"] = LOAD.get("early_exits")
            load1, top1 = load_sample()
            row.update(load_before_pct=load0, top_before=top0, load_after_pct=load1, top_after=top1, attempt=attempt)
            od = row["other_cpu_during_pct"]
            if load1 > 10.0 or (od is not None and od > 10.0):
                with open(d / "discards.jsonl", "a", encoding="utf-8") as f:
                    f.write(json.dumps({k: row.get(k) for k in ("stage", "wall_sec", "load_before_pct", "load_after_pct",
                                                               "other_cpu_during_pct", "top_before", "top_after")},
                                       ensure_ascii=False) + "\n")
                print(f"  捨てる：後 {load1:.0f} %、最中のほか {od} %（{', '.join(top1)}）。測り直す", flush=True)
                time.sleep(20)
                continue
            break
        else:
            raise SystemExit(f"{name} r{rep} {st}: 静かにならないので中止")
        row["waited_other_trim_sec"] = round(waited, 1)
        row["cpu_before_pct"] = cpu
        row["spawn_ms"] = spawn_ms
        row["trim_left_after"] = trim_running()
        acc.save_row(d, row)
        p = row["prof"]
        print(f"  {row.get('state')} 壁時計 {row.get('wall_sec', 0):.1f} s 同時 {row.get('conc')} チャンク {row.get('chunks')} "
              f"TRIM 実行 {p.get('run_sec_min', 0):.1f}〜{p.get('run_sec_max', 0):.1f} s 合算 {p.get('merge', 0):.2f} s "
              f"後処理 {p.get('post', 0):.2f} s CPU 事前 {cpu:.0f} % 起動 {spawn_ms:.0f} ms 隠し {p.get('hidden')}/{p.get('launches')} "
              f"残り {row['trim_left_after']} 早止め {row.get('early_exits')} 前/最中/後 {load0}/{row['other_cpu_during_pct']}/{load1} %" + (f" 見積もり {row['eta_pred_sec']:.1f} s" if row.get("eta_pred_sec") else ""),
              flush=True)


# ---- 集計 ----

def t_tail(df: int, x: float = 3.0) -> float:
    return acc.t_two_sided(x, df)


def fmt_spread(v: list[float], nd=1) -> str:
    if not v:
        return "–"
    return f"{stats.median(v):.{nd}f}（{min(v):.{nd}f}〜{max(v):.{nd}f}、n={len(v)}）"


def report(base: Path) -> str:
    L = []
    allrows = {}
    for name in SETS:
        for d in sorted((base / name).glob("r*")):
            allrows[(name, int(d.name[1:]))] = (d, acc.load_rows(d))
    L.append("## 壁時計と倍率（倍率は同じ回の単独 ÷ 並列）\n")
    L.append("| 組 | 段 | 壁時計 s 中央値（最小〜最大） | 倍率 中央値（最小〜最大） | 同時×チャンク |")
    L.append("|---|---|---|---|---|")
    for name in SETS:
        reps = [(r, v) for (nm, r), v in sorted(allrows.items()) if nm == name]
        for st in SETS[name][1]:
            walls, ratios, shapes = [], [], set()
            for r, (d, rows) in reps:
                x = rows.get(st)
                if not x or "wall_sec" not in x or x.get("state") != "done":
                    continue
                walls.append(x["wall_sec"])
                shapes.add(f"{x['conc']}×{x['chunks']}")
                s1 = rows.get(st.split("_")[0] + "_single") if not st.startswith(("al2o3", "yag")) else None
                if s1 and s1 is not x and "wall_sec" in s1:
                    ratios.append(s1["wall_sec"] / x["wall_sec"])
            L.append(f"| {name} | {st} | {fmt_spread(walls)} | {fmt_spread(ratios, 2) if ratios else '–'} | "
                     f"{', '.join(sorted(shapes))} |")
    L.append("\n## 見積もり ÷ 実測（自動の段）\n")
    L.append("| 組 | 段 | 見積もり÷実測（回ごと） | 範囲 |")
    L.append("|---|---|---|---|")
    for name in SETS:
        for st in SETS[name][1]:
            if not st.endswith("_auto"):
                continue
            v = [rows[st]["eta_pred_sec"] / rows[st]["wall_sec"] for (nm, r), (d, rows) in sorted(allrows.items())
                 if nm == name and st in rows and rows[st].get("eta_pred_sec") and rows[st].get("wall_sec")]
            L.append(f"| {name} | {st} | {', '.join(f'{x:.2f}' for x in v)} | "
                     f"{(f'{min(v):.2f}〜{max(v):.2f}') if v else '–'} |")
    L.append("\n## 単独と分割の各ビン（3σ の外のセル数）\n")
    L.append("| 組 | 回 | 比べる分割 | チャンク | VACANCY 外/全（ほぼ 0 のセルを除く） | VACANCY 最大σ | RANGE（下限つき）外/全 | 偶然の期待値（線は t 分布・自由度 k−1 で外れ 0.27 %） |")
    L.append("|---|---|---|---|---|---|---|---|")
    tot = {}
    for (name, r), (d, rows) in sorted(allrows.items()):
        s = rows.get(("fc" if name == "fc" else "kp") + "_single")
        for st in (("fc_fixed16", "fc_auto") if name == "fc" else ("kp_fixed16", "kp_auto")):
            f = rows.get(st)
            if not (s and f and s.get("state") == "done" and f.get("state") == "done"):
                continue
            pv = acc.per_bin(Path(s["job_dir"]), Path(f["job_dir"]), "VACANCY.txt")
            pr = acc.per_bin(Path(s["job_dir"]), Path(f["job_dir"]), "RANGE.txt", True)
            k = pv["chunks"]
            p = pv["expected_out"] / pv["cells"] if pv["cells"] else 0.0
            out_v = pv["cells"] - pv["pass"]
            L.append(f"| {name} | {r} | {st} | {k} | {out_v}/{pv['cells']} | {pv['worst_sigma']:.2f} | "
                     f"{pr['cells'] - pr['pass']}/{pr['cells']} | {pv['cells'] * p:.2f}（p={p * 100:.2f} %） |")
            a = tot.setdefault((name, st), [0, 0, 0.0])
            a[0] += out_v
            a[1] += pv["cells"]
            a[2] += pv["cells"] * p
    L.append("\n| 組 | 分割 | VACANCY 外の合計 / 数えたセル | 期待値（線は t 分布、外れ 0.27 %） | （参考）旧の線 3σ・t 分布での期待値 |")
    L.append("|---|---|---|---|---|")
    for (name, st), (o, c, e) in tot.items():
        L.append(f"| {name} | {st} | {o}/{c} | {e:.1f} | {c * t_tail(15):.1f} |")
    L.append("\n## 時間の内訳（実行の段、start を 0 とした秒。中央値）\n")
    L.append("| 組 | 段 | 壁時計 | start 呼び出し | ワーカー準備の終わり | 起動 平均/最大 | TRIM 実行 最短/中央/最長 | "
             "最初/最後の TRIM 終了 | 出力移動 合計 | 合算 | 合算後 | 1 イオンの秒（ms） |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for name in SETS:
        for st in SETS[name][1]:
            ps = [(rows[st]["wall_sec"], {**rows[st]["prof"], "sec_per_ion_ms": rows[st]["prof"].get("sec_per_ion_med", 0) * 1000}) for (nm, r), (d, rows) in sorted(allrows.items())
                  if nm == name and st in rows and rows[st].get("prof")]
            if not ps:
                continue

            def m(key, nd=2):
                v = [p[key] for w, p in ps if key in p]
                return f"{stats.median(v):.{nd}f}" if v else "–"
            L.append(f"| {name} | {st} | {stats.median(w for w, p in ps):.1f} | {m('start_call')} | {m('prepare_max_end')} | "
                     f"{m('launch_mean', 3)}/{m('launch_max', 3)} | {m('run_sec_min', 1)}/{m('run_sec_med', 1)}/{m('run_sec_max', 1)} | "
                     f"{m('first_end', 1)}/{m('last_end', 1)} | {m('collect_sum')} | {m('merge')} | {m('post')} | "
                     f"{m('sec_per_ion_ms')} |")
    return "\n".join(L) + "\n"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    base = Path(sys.argv[1])
    if sys.argv[2] == "report":
        text = report(base)
        (base / "remeasure_tables.md").write_text(text, encoding="utf-8")
        print(text)
        return 0
    install()
    args = [a for a in sys.argv[3:] if not a.startswith("--")]
    if "--draw3" in sys.argv:   # 比べる相手：描画の 3 つだけを止める（2026-12-11 夕方までの形）
        from srim_studio.core import nodraw
        nodraw.TARGETS = {n: v for n, v in nodraw.TARGETS.items() if n.startswith(("NtGdiRectangle", "NtUserInvalidateRect", "NtGdiPolyPatBlt"))}
        nodraw._STUB_CACHE.clear()
    if "--hb-off" in sys.argv:
        init = sch.Runner.__init__

        def init_off(self, *a, **k):
            k.update(fast_exit=False, merge_as_you_go=False)
            init(self, *a, **k)
        sch.Runner.__init__ = init_off
    name = args[0]
    for rep in args[1:]:
        run_set(base, name, int(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
