"""ARM 版 Windows で本物の TRIM.exe が動くかの試験（Mac 対応の設計 2026-12-22）。x64 の PC でも同じに動く。

使い方: python scripts/trial_arm_windows.py --srim <SRIM-2013> --out <結果フォルダ> [--ref <x64 の結果フォルダ>]
- 同じ種の計算を、描画の停止なし・ありで 1 本ずつ走らせ、終了コード・時間・7 出力を記録する。
- --ref があれば、x64 で取った出力とバイト単位で比べ、違えば数値の差の大きさも出す。
- 1・2・4 本同時の速さを測る。結果は <out>/result.json。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from srim_studio.core import nodraw, worker
from srim_studio.core.platform import check_srim_dir, physical_cores, syswow64
from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput
from srim_studio.core.worker import JobObject, TrimRun, prepare_worker

NUM = re.compile(rb"[-+]?(?:\d+\.?\d*|\.\d+)(?:E[-+]?\d+)?", re.I)   # LATERAL は 33251407.E-05 の形
CASES = {"kp_s11": (1, 200, 11), "kp_s303": (1, 200, 303), "fc_s404": (2, 40, 404)}
TIMEOUT = 180


def make_input(calc: int, n: int, seed: int) -> TrimInput:
    si = TargetAtom("Si", 14, 28.0855, 1 / 3, 37.0, 2.0, 4.7)
    o = TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
    return TrimInput(Beam("Si", 14, 27.977, 3000.0), [Layer("SiO2", 30000.0, 2.65, [si, o])], n, calc=calc, seed=seed)


def run_all(runs: list[TrimRun]) -> tuple[float, str]:
    """全部走らせて（秒, 失敗の理由）。"""
    t0, why = time.perf_counter(), ""
    try:
        for r in runs:
            r.start()
        while any(r.poll() is None for r in runs):
            for r in runs:
                if r.check_dialog():
                    why = r.error_detail or "dialog"
            if time.perf_counter() - t0 > TIMEOUT:
                why = f"timeout {TIMEOUT} s"
                break
            time.sleep(0.05)
    except Exception as e:  # noqa: BLE001  試験なので理由を残して次へ進む
        why = repr(e)
    finally:
        sec = time.perf_counter() - t0
        for r in runs:
            r.kill()
    codes = [r.poll() for r in runs]
    if not why and any(codes):
        why = f"exit {codes}"
    return sec, why


def diff_numbers(a: bytes, b: bytes) -> dict:
    x, y = [float(v) for v in NUM.findall(a)], [float(v) for v in NUM.findall(b)]
    if len(x) != len(y):
        return {"numbers": [len(x), len(y)]}
    rel = [abs(p - q) / max(abs(p), abs(q)) for p, q in zip(x, y) if p != q]
    return {"numbers": len(x), "differ": len(rel), "max_rel": max(rel, default=0.0)}


def stub_info() -> dict:
    p = syswow64("win32u.dll")
    info: dict = {"path": str(p), "exists": p.is_file()}
    if p.is_file():
        data = p.read_bytes()
        info["sha256"] = hashlib.sha256(data).hexdigest()
        try:
            off, names = nodraw.pe_exports(data)
            info["bytes"] = {n: data[off(names[n]):off(names[n]) + 32].hex() for n in nodraw.TARGETS if n in names}
            nodraw.stubs_from_dll(data)
            info["usable"] = True
        except Exception as e:  # noqa: BLE001
            info["usable"], info["why"] = False, repr(e)
    return info


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--srim", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--ref", type=Path)
    a = ap.parse_args()
    problems = check_srim_dir(a.srim)
    if problems:
        print("\n".join(problems))
        return 2
    a.out.mkdir(parents=True, exist_ok=True)
    desk = worker.hidden_desktop()
    res: dict = {"machine": platform.machine(), "python": sys.version, "windows": platform.version(),
                 "cpu_arch_env": os.environ.get("PROCESSOR_IDENTIFIER", ""),
                 "physical_cores": physical_cores(), "hidden_desktop": desk.ok, "hidden_desktop_reason": desk.reason,
                 "trim_sha256": hashlib.sha256((a.srim / "TRIM.exe").read_bytes()).hexdigest(),
                 "win32u": stub_info(), "cases": {}, "speed": {}}
    ok = True
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        work, job = Path(tmp) / "work", JobObject()
        ws = [prepare_worker(a.srim, work, i) for i in range(1, 5)]
        for name, (calc, n, seed) in CASES.items():
            for nd in (False, True):
                r = TrimRun(ws[0], make_input(calc, n, seed), job=job, no_draw=nd, desktop=desk)
                sec, why = run_all([r])
                row = {"sec": round(sec, 2), "error": why, "hidden": r.hidden, "no_draw_applied": r.no_draw_applied,
                       "no_draw_reason": r.no_draw_reason}
                if not why:
                    files = {f: (ws[0] / f"{f}.txt").read_bytes() for f in nodraw.COMPARE_FILES
                             if (ws[0] / f"{f}.txt").is_file()}
                    row["missing"] = [f for f in worker.OUTPUT_NAMES if not (ws[0] / f"{f}.txt").is_file()]
                    d = a.out / f"{name}_{'nodraw' if nd else 'draw'}"
                    d.mkdir(exist_ok=True)
                    for f, b in files.items():
                        (d / f"{f}.txt").write_bytes(b)
                    if a.ref:
                        row["vs_x64"] = {}
                        for f, b in files.items():
                            q = (a.ref / f"{name}_draw" / f"{f}.txt").read_bytes()
                            row["vs_x64"][f] = "same" if q == b else diff_numbers(q, b)
                    ok = ok and not row["missing"]
                ok = ok and not why
                res["cases"][f"{name}/{'nodraw' if nd else 'draw'}"] = row
        for nd in (False, True):
            if nd and not any(c["no_draw_applied"] for c in res["cases"].values()):
                continue
            for conc in (1, 2, 4):
                runs = [TrimRun(w, make_input(1, 400, 900 + i), job=job, no_draw=nd, desktop=desk)
                        for i, w in enumerate(ws[:conc])]
                sec, why = run_all(runs)
                res["speed"][f"{'nodraw' if nd else 'draw'}/{conc}"] = {"ions_per_s": round(400 * conc / sec, 1),
                                                                         "sec": round(sec, 2), "error": why}
        job.close()
    res["ok"] = ok
    text = json.dumps(res, ensure_ascii=False, indent=1)
    (a.out / "result.json").write_text(text, encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    print(text)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
