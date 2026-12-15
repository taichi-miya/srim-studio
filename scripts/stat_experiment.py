"""分割の統計の調査（2026-12-12）用に、同じ入力の独立な結果をたくさん作る（本物の TRIM）。

使い方: python scripts/stat_experiment.py <ASCII の作業フォルダ> singles|groups [--count 16] [--n 40000]
  singles : 単独（1 チャンク）を count 本。種は 70001 + 100·i。16 本を同時に走らせる（出力は種で決まり、同時本数に依らない）
  groups  : 16 チャンクの分割を count 組。基準の種は 80001 + 16·j（アプリと同じくチャンクの種は基準 + 0..15 の連番）
  入力は acceptance.py の K-P と同じ（SiO2 に Si 3 MeV、既存の TRIM.IN のイオン数と種だけ変える）。描画は止める（アプリの既定）。
  種は 2026-12-11 の測定（1001〜8016・25001〜33016・52001〜58216）と重ならない。
  環境変数は acceptance.py と同じ（SRIM_STUDIO_SRIM_DIR、SRIM_REAL_DIR）。始める前にほかの TRIM.exe が無くなるまで待つ。
  結果は <作業フォルダ>/<singles|groups>/out/ に。解析は analyze_merge_stats.py。
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import acceptance as acc  # noqa: E402
from remeasure_speedup import cpu_percent, trim_running  # noqa: E402
from srim_studio.core import nodraw  # noqa: E402
from srim_studio.core.scheduler import Job, Runner, speed_key  # noqa: E402

SINGLE_SEED0, SINGLE_STEP = 70001, 100
GROUP_SEED0, GROUP_STEP = 80001, 16


def main() -> int:
    args = sys.argv[1:]
    count, n = 16, 40000
    if "--count" in args:
        i = args.index("--count")
        count = int(args[i + 1])
        del args[i:i + 2]
    if "--n" in args:
        i = args.index("--n")
        n = int(args[i + 1])
        del args[i:i + 2]
    if len(args) != 2 or args[1] not in ("singles", "groups"):
        print(__doc__)
        return 2
    sys.stdout.reconfigure(encoding="utf-8")
    base, kind = Path(args[0]) / args[1], args[1]
    base.mkdir(parents=True, exist_ok=True)
    srim = Path(os.environ["SRIM_STUDIO_SRIM_DIR"])
    jobs = []
    for i in range(count):
        seed = SINGLE_SEED0 + SINGLE_STEP * i if kind == "singles" else GROUP_SEED0 + GROUP_STEP * i
        inp, _ = acc.real_input("SiO2", n, seed, 1)
        jobs.append(Job(f"{kind}{i:02d}", f"{kind}{i:02d}_s{seed}", inp, kind == "groups"))
    key = speed_key(jobs[0].inp)
    sp_path = base / "speeds.json"
    nodraw.speeds_file(sp_path, True).write_text(json.dumps(acc.fixed_speeds({"sec_per_ion": 0.0096, "overhead_sec": 1.0},
                                                                             key, 16)))
    t0 = time.perf_counter()
    while trim_running():
        print(f"ほかの TRIM.exe が動いているので待つ（{datetime.now():%H:%M:%S}）", flush=True)
        time.sleep(15)
    print(f"開始前の CPU {cpu_percent():.1f} %（待ち {time.perf_counter() - t0:.0f} s）", flush=True)
    r = Runner(srim, base / "work", base / "out", 16, speeds_path=sp_path, no_draw=True,
               verdict_path=base / nodraw.CHECK_FILE)
    t0 = time.perf_counter()
    try:
        r.start(jobs)
        while r._thread is not None and r._thread.is_alive():
            r.wait(60)
            st = r.status()
            done = sum(j["chunks_done"] for j in st["jobs"])
            tot = sum(j["chunks_total"] for j in st["jobs"])
            print(f"{time.perf_counter() - t0:6.0f} s  {st['state']}  チャンク {done}/{tot}", flush=True)
    finally:
        r.cancel()
        r.wait(60)
    st = r.status()
    rows = [{"name": j.name, "seed": j.inp.seed, "state": js["state"], "error": js["error"], "dir": js["out_dir"],
             "seeds": [c.seed for c in rec.chunks]}
            for j, js, rec in zip(jobs, st["jobs"], r._recs)]
    (base / "runs.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    bad = [x for x in rows if x["state"] != "done"]
    print(f"終了 {time.perf_counter() - t0:.0f} s、失敗 {len(bad)}、描画を止めた: {r.no_draw_active}", flush=True)
    for x in bad:
        print("  ", x["name"], x["state"], x["error"])
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
