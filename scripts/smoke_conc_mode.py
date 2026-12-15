"""本物の TRIM.exe で並列数の 2 つのモードを確かめる（2026-12-15 本人の決定：絵の本数 ＝ 実際に同時に走る本数）。

使い方: python scripts/smoke_conc_mode.py <ASCII の作業フォルダ> [手動の本数=4] [手動のイオン数=400] [上限=8] [おまかせのイオン数=3000] [nodraw]
  SRIM は環境変数 SRIM_STUDIO_SRIM_DIR。速さは作業フォルダの speeds.json に測る（利用者の speeds.json は使わない・書かない）。
  nodraw：描画を止めて走らせる（自己確認の判定も作業フォルダに置く）。
  1. 手動 N：threads=N のジョブを走らせ、同時に走った TRIM の本数の最大が N、チャンクの数が N の倍数か。
  2. おまかせ：見積もり（速さ・並列数の試し撃ち）→ 絵と同じ関数（resolve_conc・plan_chunks）で本数とチャンクを出し、
     その本数で走ったか（アプリと同じく本数を Job.threads に入れて渡す）。
  始める前と終わったあとに TRIM.exe の PID を数え、このスクリプトが起動した物だけが残っていれば止める（ほかの TRIM には触らない）。
  出力は 1 行の JSON。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from srim_studio.core.scheduler import Job, Runner, plan_chunks, resolve_conc, speed_key  # noqa: E402
from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput  # noqa: E402


def trim_pids() -> set[int]:
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq TRIM.exe", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True).stdout
    pids = set()
    for line in out.splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) > 1 and parts[0].lower().startswith("trim"):
            pids.add(int(parts[1]))
    return pids


def job(name: str, n: int, threads: int) -> Job:
    si = TargetAtom("Si", 14, 28.0855, 1 / 3, 37.0, 2.0, 4.7)
    o = TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
    inp = TrimInput(Beam("Si", 14, 27.977, 3000.0), [Layer("SiO2", 30000.0, 2.65, [si, o])], n, calc=1, seed=4242)
    return Job(name, name, inp, True, threads=threads)


def run_and_watch(r: Runner, j: Job) -> dict:
    """走らせながら、同時に走っている TRIM の本数（Runner の実行中の数）の最大を数える。"""
    peak, stop = [0], threading.Event()

    def watch():
        while not stop.is_set():
            with r._lock:
                peak[0] = max(peak[0], len(r._active))
            time.sleep(0.01)
    t = threading.Thread(target=watch, daemon=True)
    t.start()
    t0 = time.perf_counter()
    r.start([j])
    r.wait()
    stop.set()
    t.join()
    st = r.status()
    rec = r._recs[0]
    return {"state": st["state"], "job": st["jobs"][0]["state"], "conc": rec.conc, "peak": peak[0],
            "chunks": len(rec.chunks), "ions": [c.n_ions for c in rec.chunks], "wall": round(time.perf_counter() - t0, 1)}


def main() -> int:
    base = Path(sys.argv[1])
    manual = int(sys.argv[2]) if len(sys.argv) > 2 else 4
    n = int(sys.argv[3]) if len(sys.argv) > 3 else 400
    limit = int(sys.argv[4]) if len(sys.argv) > 4 else 8
    n_auto = int(sys.argv[5]) if len(sys.argv) > 5 else 3000
    nd = {"no_draw": "nodraw" in sys.argv[6:], "verdict_path": base / "nodraw_check.json"}
    srim = Path(os.environ["SRIM_STUDIO_SRIM_DIR"])
    before = trim_pids()
    out: dict = {"trim_before": sorted(before), "no_draw": nd["no_draw"]}
    speeds = base / "speeds.json"
    try:
        r = Runner(srim, base / "work", base / "out", max(limit, manual), speeds_path=speeds, **nd)
        m = run_and_watch(r, job("manual", n, manual))
        m["ok"] = m["state"] == "done" and m["peak"] == manual == m["conc"] and m["chunks"] % manual == 0
        out["manual"] = m

        a = job("auto", n_auto, 0)
        r2 = Runner(srim, base / "work", base / "out", limit, speeds_path=speeds, **nd)
        t0 = time.perf_counter()
        r2.estimate([a])
        entry = r2.speeds.get(speed_key(a.inp))
        conc, sec = resolve_conc(a, entry, limit)                  # 絵と同じ関数（アプリは上限 = 設定の並列数）
        drawn = plan_chunks(replace(a, threads=conc), conc, sec, 1)
        res = run_and_watch(r2, replace(a, threads=conc))           # アプリと同じく本数を入れて渡す
        res.update(estimate_sec=round(time.perf_counter() - t0 - res["wall"], 1), drawn_lanes=conc,
                   drawn_chunks=len(drawn), curve=entry.get("curve") if entry else None)
        res["ok"] = (res["state"] == "done" and res["peak"] == conc == res["conc"]
                     and res["chunks"] == len(drawn) and res["ions"] == [c.n_ions for c in drawn])
        out["auto"] = res
    finally:
        mine = trim_pids() - before
        for pid in mine:      # このスクリプトが起動して残った TRIM.exe だけを止める
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
        out["trim_left_killed"] = sorted(mine)
        out["trim_after"] = sorted(trim_pids())
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out.get("manual", {}).get("ok") and out.get("auto", {}).get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
