"""画面側のテスト用の偽物。TRIM は動かさない（TRIM を動かすテストは @pytest.mark.srim で本物を使う）。"""
from __future__ import annotations

import json
import math
import threading
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from srim_studio.core import nodraw
from srim_studio.core.config import config_dir
from srim_studio.core.preview import IonPath, Preview
from srim_studio.core.scheduler import SchedulerError, claim_job_dir, speed_key

_FIXTURES = Path(__file__).parent / "fixtures" / "chunkA"


def write_result(base: Path, name: str, inp) -> Path:
    """アプリの出力と同じ並びの結果フォルダ（merged/・recipe.json・methods.txt）を合成データで作る。
    損傷：0.9 µm まで 0.020、1.0〜2.0 µm で 0.020→0.180 に直線で上昇、2.1〜2.5 µm で 0 へ下降。
    イオン分布：2.2 µm 中心・σ 0.2 µm のガウス。"""
    n = inp.n_ions

    def header(fname: str) -> list[str]:
        out = []
        for ln in (_FIXTURES / fname).read_text(encoding="utf-8", errors="replace").splitlines():
            out.append(ln)
            if ln.startswith("-----------  "):
                break
        return [ln.replace("Total Ions calculated =100.00", f"Total Ions calculated ={n}.00") for ln in out]

    def vac(k: int) -> float:
        if k <= 9:
            return 0.020
        if k <= 20:
            return 0.020 + (k - 10) / 10 * 0.160
        return max(0.0, 0.180 * (25 - k) / 5)

    d = Path(base) / name
    (d / "merged").mkdir(parents=True)
    ks = range(1, 31)
    v_lines = header("VACANCY.txt") + [
        f"{k * 1000.0:.5E}  {vac(k) * 0.1:.5E}  {vac(k) * 0.9:.5E}" for k in ks]
    r_lines = header("RANGE.txt") + [
        f"{k * 1000.0:.5E}  {math.exp(-0.5 * ((k * 0.1 - 0.05 - 2.2) / 0.2) ** 2) * 1e4:.5E}  0.0000E+00  0.0000E+00"
        for k in ks]
    (d / "merged" / "VACANCY.txt").write_text("\n".join(v_lines) + "\n", encoding="utf-8")
    (d / "merged" / "RANGE.txt").write_text("\n".join(r_lines) + "\n", encoding="utf-8")
    recipe = {"job": {"id": name, "name": name, "split": True}, "trim_input": asdict(inp),
              "chunks": [{"index": 1, "n_ions": n, "seed": 1}], "versions": {}}
    (d / "recipe.json").write_text(json.dumps(recipe, ensure_ascii=False, indent=1), encoding="utf-8")
    (d / "methods.txt").write_text("合成データの方法文\n", encoding="utf-8")
    return d


def write_example_like(base: Path, name: str, inp) -> Path:
    """チュートリアル第 4 章用：同梱の例題 A（K-P）の merged の出力を、分けて計算したくらいのゆらぎ（±1 %）を足して写す。
    レシピはこの計算の入力（分割あり・シードは自動）。本物の SRIM が無くても、自分の結果と例題 A を重ねて比べられる。"""
    import random
    import shutil
    src = Path(__file__).resolve().parents[1] / "srim_studio" / "tutorial" / "examples" / "A_si3000_sic2um" / "kp"
    d = Path(base) / name
    (d / "merged").mkdir(parents=True)
    rnd = random.Random(7)
    for f in (src / "merged").iterdir():
        if f.name in ("VACANCY.txt", "RANGE.txt"):
            out = []
            for ln in f.read_text(encoding="latin-1").splitlines():
                parts = ln.split()
                if len(parts) >= 2 and parts[0][:1].isdigit() and "E" in parts[0]:
                    try:
                        vals = [float(x) for x in parts]
                        vals[1:] = [v * (1 + rnd.uniform(-0.01, 0.01)) for v in vals[1:]]
                        ln = "  ".join(f"{v:.5E}" for v in vals)
                    except ValueError:
                        pass
                out.append(ln)
            (d / "merged" / f.name).write_text("\n".join(out) + "\n", encoding="latin-1")
        else:
            shutil.copy2(f, d / "merged" / f.name)
    recipe = {"job": {"id": name, "name": name, "split": True}, "trim_input": asdict(inp),
              "chunks": [{"index": i + 1, "n_ions": inp.n_ions // 8, "seed": 101 + i} for i in range(8)], "versions": {}}
    (d / "recipe.json").write_text(json.dumps(recipe, ensure_ascii=False, indent=1), encoding="utf-8")
    for f in ("methods.txt", "references.txt", "references.bib"):
        if (src / f).is_file():
            shutil.copy2(src / f, d / f)
    return d


def fake_preview(inp, ok: bool = True) -> Preview:
    """試し撃ちの偽物：6 本の飛跡（表面から止まるまで）と止まった深さ。ok=False は標的を突き抜けた形。"""
    target = sum(ly.width_A for ly in inp.layers) * 1e-4
    edges, acc = [], 0.0
    for ly in inp.layers[:-1]:
        acc += ly.width_A * 1e-4
        edges.append(acc)
    reach = target * (1.3 if not ok else 0.7)
    def fate(i: int) -> str:     # 突き抜けた形では、深くまで行く 5 本（1〜5）が標的の底を越える
        return "stopped" if ok or i == 0 else "transmitted"

    def path(i: int) -> IonPath:
        r = reach * (0.7 if fate(i) == "stopped" and not ok else 1.0)
        n = 9 if fate(i) == "stopped" else 8          # 突き抜けた飛跡は底の手前の衝突点で終わる（RANGE_3D に載らない）
        return IonPath(i, [min(r * k / 8, target * 0.995) if fate(i) != "stopped" else r * k / 8 for k in range(n)],
                       [0.1 * (i - 3) * (k / 8) ** 2 for k in range(n)], fate(i))
    paths = [path(i) for i in range(6)]
    stops = [reach * (0.9 + 0.02 * i) for i in range(6)] if ok else [target * 0.8, target * 0.9]
    verdict = (f"止まった深さは最大 {max(stops):.2f} µm、標的は {target:.2f} µm です。" if ok
               else f"標的 {target:.2f} µm を突き抜けたイオンがあります。標的を厚くしてください。")
    return Preview(30, paths, stops, 0 if ok else 5, 0, target, edges, max(stops), verdict, ok)


class FakeRunner:
    """Runner と同じ公開 API（estimate・start・cancel・status・wait・speeds）。
    試走は step_sec かかり、実行はジョブごとに 4 歩で進んで合成の結果フォルダを書く。"""

    STEPS = 4

    def __init__(self, srim_dir, work_dir, out_dir, workers, speeds_path=None, no_draw=False, verdict_path=None, *,
                 sec_per_ion: float = 0.01, overhead: float = 1.0, step_sec: float = 0.05,
                 preview_ok=lambda i: True, merge_sec: float = 0.0, best_conc: int = 16, result_writer=None):
        self.srim_dir, self.work_dir, self.out_dir = Path(srim_dir), Path(work_dir), Path(out_dir)
        self.workers = max(1, int(workers))
        self.no_draw_wanted, self.no_draw_notice = no_draw, None
        nd = no_draw and nodraw.expected_active(True, self.srim_dir, Path(verdict_path) if verdict_path
                                                else config_dir() / nodraw.CHECK_FILE)
        self.speeds_path = nodraw.speeds_file(Path(speeds_path), nd) if speeds_path else None   # Runner と同じ選び方
        self.sec_per_ion, self.overhead, self.step_sec = sec_per_ion, overhead, step_sec
        self.preview_ok = preview_ok
        self.result_writer = result_writer or write_result         # 結果の中身（チュートリアルは例題 A に近い物を書く）
        self.merge_sec, self.best_conc = merge_sec, best_conc     # 合算・書き出しの時間（0 なら一瞬）、偽の曲線の頂点
        self._phase, self._ladder_conc = "", 0                     # Runner と同じ：見積もりのいまの段（表示だけ）
        self.previews: dict[str, Preview] = {}
        self.preview_errors: dict[str, str] = {}
        self.calls = {"estimate": 0, "start": 0, "cancel": 0}
        self._lock = threading.RLock()
        self._cancel = threading.Event()
        self._state = "idle"
        self._jobs: list[dict] = []
        self._thread: threading.Thread | None = None
        self._speeds = self._load()

    def _load(self) -> dict:
        try:
            data = json.loads(self.speeds_path.read_text(encoding="utf-8")) if self.speeds_path else {}
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    @property
    def speeds(self) -> dict:
        with self._lock:
            return {k: dict(v) for k, v in self._speeds.items()}

    def _begin(self, state: str) -> None:
        with self._lock:
            if self._state in ("running", "estimating"):
                raise SchedulerError("別の計算または試走が実行中です。")
            self._cancel.clear()
            self._state = state

    def estimate(self, jobs) -> dict:
        self.calls["estimate"] += 1
        self._begin("estimating")
        try:
            todo = {}
            for j in jobs:
                todo.setdefault(speed_key(j.inp), None)
            for k in todo:
                if k in self._speeds:
                    continue
                self._phase = "trial"
                if self._cancel.wait(self.step_sec):
                    break
                self._phase, self._ladder_conc = "ladder", self.best_conc
                top = self.best_conc     # 偽の曲線：頂点（best_conc）までは本数に比例して伸び、その先は伸びない
                with self._lock:
                    self._speeds[k] = {"sec_per_ion": self.sec_per_ion, "overhead_sec": self.overhead,
                                       "best_conc": top,
                                       "curve": {str(c): min(c, top) / self.sec_per_ion for c in (1, 2, 4, 8, 16)
                                                 if c <= max(top, 1) or c == 16}}
            if self.speeds_path:
                self.speeds_path.parent.mkdir(parents=True, exist_ok=True)
                self.speeds_path.write_text(json.dumps(self._speeds), encoding="utf-8")
            self._phase = "preview"
            self.previews = {j.id: fake_preview(j.inp, self.preview_ok(i)) for i, j in enumerate(jobs)}
            return {j.id: self._speeds[speed_key(j.inp)]["sec_per_ion"]
                    for j in jobs if speed_key(j.inp) in self._speeds}
        finally:
            with self._lock:
                self._state = "cancelled" if self._cancel.is_set() else "idle"
                self._phase, self._ladder_conc = "", 0

    def start(self, jobs) -> None:
        self.calls["start"] += 1
        if not jobs:
            raise SchedulerError("ジョブがありません。")
        self._begin("running")
        day = datetime.now().strftime("%Y%m%d")
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self._jobs = [{"job": j, "id": j.id, "name": j.name, "state": "pending", "done_ions": 0,
                       "total_ions": j.inp.n_ions, "error": None, "chunks_done": 0, "chunks_total": self._n_chunks(j),
                       "out_dir": str(claim_job_dir(self.out_dir, j.name, day))} for j in jobs]
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _n_chunks(self, job) -> int:
        """Runner と同じ規則のチャンクの数（画面の「チャンク 4 / 8 完了」を本物と同じ形にする）。進みは 4 歩のまま。"""
        from srim_studio.core.scheduler import plan_chunks, resolve_conc
        conc, sec = resolve_conc(job, self._speeds.get(speed_key(job.inp)), self.workers)
        try:
            return len(plan_chunks(job, conc, sec, 1))
        except ValueError:
            return self.STEPS

    def _run(self) -> None:
        for rec in self._jobs:
            if self._cancel.is_set():
                break
            with self._lock:
                rec["state"] = "running"
            for i in range(1, self.STEPS + 1):
                if self._cancel.wait(self.step_sec):
                    break
                with self._lock:
                    rec["done_ions"] = rec["total_ions"] * i // self.STEPS
                    rec["chunks_done"] = rec["chunks_total"] * i // self.STEPS
            if self._cancel.is_set():
                break
            if self.merge_sec > 0:                    # Runner と同じ段：合算（merging）→ 書き出し（stage = writing）
                with self._lock:
                    rec["state"] = "merging"
                self._cancel.wait(self.merge_sec / 2)
                with self._lock:
                    rec["stage"] = "writing"
                if self._cancel.wait(self.merge_sec / 2):
                    break
            d = Path(rec["out_dir"])
            self.result_writer(d.parent, d.name, rec["job"].inp)
            with self._lock:
                rec["state"] = "done"
        with self._lock:
            for rec in self._jobs:
                if rec["state"] in ("pending", "running", "merging"):
                    rec["state"] = "cancelled"
            self._state = "cancelled" if self._cancel.is_set() else "done"

    def cancel(self) -> None:
        self.calls["cancel"] += 1
        with self._lock:
            if self._state not in ("running", "estimating"):
                return
            self._cancel.set()

    def wait(self, timeout: float | None = None) -> None:
        t = self._thread
        if t is not None:
            t.join(timeout)

    def status(self) -> dict:
        with self._lock:
            jobs = [{k: v for k, v in rec.items() if k != "job"} for rec in self._jobs]
            eta, finish = None, None
            if self._state == "running":
                left = sum(r["total_ions"] - r["done_ions"] for r in self._jobs if r["state"] != "done")
                eta = left * self.sec_per_ion / self.workers
                finish = datetime.fromtimestamp(time.time() + eta).isoformat(timespec="seconds")
            elif self._state == "done":
                eta, finish = 0.0, datetime.now().isoformat(timespec="seconds")
            for j in jobs:
                j["stage"] = j.get("stage", "") if j["state"] == "merging" else ""
            return {"state": self._state, "jobs": jobs, "eta_sec": eta, "finish_at": finish,
                    "workers": self.workers, "error": None,
                    "phase": self._phase if self._state == "estimating" else "", "ladder_conc": self._ladder_conc}
