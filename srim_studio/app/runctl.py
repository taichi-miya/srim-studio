"""`backend.run`：試走・実行・中止・ステータスバー。

Runner の重い呼び出し（estimate・start・cancel）はすべて別スレッド（AsyncRunner）で行い、結果は GUI スレッドへ戻す。
実行中は 500 ms ごとに Runner.status() を読み、計算の状態と結果の一覧を更新する。"""
from __future__ import annotations

import json
import math
import threading
import time
from dataclasses import asdict, replace
from datetime import datetime, timedelta

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from srim_studio import i18n

from srim_studio.core.activity import STEP_KEY, EtaSmoother, fmt_duration, fmt_remaining, run_activity
from srim_studio.core.batch import to_job, validate_batch
from srim_studio.core.config import config_dir, resolve_srim_dir, validate_work_dir
from srim_studio.core.eta import advise_conc, batch_eta
from srim_studio.core.platform import physical_cores
from srim_studio.core.preview import verdict
from srim_studio.core.scheduler import SEED_MAX, TRIAL_IONS, conc_basis, conc_speed, plan_chunks, resolve_conc, speed_key
from srim_studio.core.workspace import (_now_iso, scan_result_dir, to_jobspec, unique_job_names)
from srim_studio.core.messages import coded, coded_join, coded_n, msg as code_msg, render

from .asyncrun import AsyncRunner
from .composition import stack_layers

TICK_MS = 500
EDITABLE = ("draft", "failed", "cancelled")
# 見積もりの段の印（画面）：key・名前。check は初回の自己確認があったときだけ出す
EST_STEPS = (("check", "calc.step.check"), ("trial", "calc.step.trial"), ("ladder", "calc.step.ladder"), ("preview", "calc.step.preview"))


def mode_label(code: int) -> str:
    """計算モードの番号 → 名前（画面の言語で。1・2 は SRIM の選択肢名なので訳さない）。"""
    return i18n.t(f"calc.mode_label.{code}" if code in range(1, 8) else "calc.mode_label.other", code=code)


def _clock(dt: datetime, now: datetime) -> str:
    return dt.strftime("%H:%M") if dt.date() == now.date() else f"{dt.month}/{dt.day} {dt:%H:%M}"


def _minutes(sec: float | None) -> int:
    return -1 if sec is None else round(sec / 60)


def _do_start(runner, jobs, started: threading.Event) -> None:
    try:
        runner.start(jobs)
    finally:
        started.set()


def _do_estimate(runner, jobs, finished: threading.Event):
    try:
        return runner.estimate(jobs)
    finally:
        finished.set()


class RunController(QObject):
    changed = Signal()
    estimateDone = Signal(dict)
    estimateFailed = Signal(str, str)   # (code: cancelled/failed, 画面用の文)
    runFinished = Signal(dict)
    previewsChanged = Signal()

    def __init__(self, backend):
        super().__init__(backend)
        self._b = backend
        self._async = AsyncRunner(self)
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._tick)
        self._state = "idle"
        self._runner = None
        self._jobs: list[dict] = []
        self._calc_of: dict[str, str] = {}     # Runner のジョブ名 → 計算 id
        self._prev: dict[str, tuple] = {}      # 計算 id → 実行前の (state, snapshot, error, result_dir)
        self._started = False
        self._checking = False                 # 初回の自己確認（描画の停止を確かめている）の最中
        self._cancel_req = False
        self._start_ev = threading.Event()
        self._est_ev = threading.Event()       # 試走のスレッドが終わった
        self._dropped = 0
        self._previews: dict[str, dict] = {}   # 計算 id → {sig, data, error}。メモリだけ（保存しない）
        self._eta_sec: float | None = None
        self._finish_at: datetime | None = None
        self._eta = EtaSmoother()              # 残り時間（秒まで）：終わる時刻をなめらかにする（core/activity.py）
        self._phase = ""                       # 見積もりのいまの段（Runner.status()["phase"]）
        self._ladder_conc = 0
        self._seen_phases: list[str] = []      # この見積もりで通った段（印の「済み」「前回の値」に使う）
        self._t0 = 0.0                         # 見積もり・実行を始めた時刻（経過の秒）
        self._est_count = 0                    # 見積もっているバッチの数（ステータスバーの模式図）
        # 見積もりの見込みの秒（見積もりの窓の残り）。速さを測る見積もり（full）と試し撃ちだけ（quick）で、1 バッチあたりの
        # 前回の秒を覚える（メモリだけ）。まだ無ければ目安（初めての条件は 30 秒〜1 分）
        self._est_kind = "full"
        self._est_units = 1
        self._est_last: dict[str, float] = {}
        self.clock = time.monotonic            # 試験で差し替える
        self._rev = 0
        self.quiet = False                     # シーケンスの途中のバッチ：1 件ごとの「完了しました」を出さない
        self.preview_fetches = 0
        backend.undoStateChanged.connect(self._purge_previews)   # 計算を消したら、その試し撃ちも捨てる
        for sig in (backend.selectionChanged, backend.currentKindChanged, backend.workersChanged, backend.shellChanged):
            sig.connect(self.changed)   # 同時本数は選択・コア数でも変わる。いまの一言は段でも変わる

    # ---- QML に見える値 ----

    state = Property(str, lambda s: s._state, notify=changed)
    checking = Property(bool, lambda s: s._state == "running" and s._checking, notify=changed)
    jobs = Property("QVariantList", lambda s: [dict(j) for j in s._jobs], notify=changed)
    runningCount = Property(int, lambda s: sum(j["state"] in ("running", "merging") for j in s._jobs), notify=changed)
    waitingCount = Property(int, lambda s: sum(j["state"] == "pending" for j in s._jobs), notify=changed)

    def _progress(self) -> float:
        total = sum(j["totalIons"] for j in self._jobs)
        # 走っているチャンクの見込みの分も足す（Runner の est_ions。終わったチャンクだけだと 1 回のチャンクで 0 % のままになる）
        return min(1.0, sum(j.get("estIons", j["doneIons"]) for j in self._jobs) / total) if total else 0.0

    progress = Property(float, _progress, notify=changed)
    remainingMin = Property(int, lambda s: -1 if s._eta_sec is None else max(0, math.ceil(s._eta_sec / 60)),
                            notify=changed)
    finishAtText = Property(str, lambda s: "—" if s._finish_at is None else _clock(s._finish_at, datetime.now()),
                            notify=changed)

    # ---- 残り時間（秒まで）といまの一言（チュートリアルを見ての修正点 29）----

    def _remaining_sec(self) -> float | None:
        """実行中の残り秒：いまのバッチ（なめらかにした値）＋ シーケンスでこのあとに走るバッチの見積もり。分からなければ None。
        ディグレーダーの計算は backend.degraders 側（同じ式）。"""
        if self._state != "running":
            return None
        cur = self._eta.remaining(self.clock())
        if cur is None:
            return None
        seq = getattr(self._b, "_seq", None)
        return cur + (seq.pending_seconds() if seq is not None else 0.0)

    remainingSec = Property(int, lambda s: -1 if (r := s._remaining_sec()) is None else int(math.ceil(r)), notify=changed)
    remainingText = Property(str, lambda s: fmt_remaining(s._remaining_sec()), notify=changed)
    # シーケンスの残りのバッチまで含めた終了予定（いまのバッチだけなら finishAtText と同じ）
    finishAllText = Property(str, lambda s: "—" if (r := s._remaining_sec()) is None else
                             _clock(datetime.now() + timedelta(seconds=r), datetime.now()), notify=changed)
    phase = Property(str, lambda s: s._phase if s._state == "estimating" else "", notify=changed)
    estimatingCount = Property(int, lambda s: s._est_count if s._state == "estimating" else 0, notify=changed)
    elapsedSec = Property(int, lambda s: int(s.clock() - s._t0) if s._state != "idle" and s._t0 else 0, notify=changed)

    EST_GUESS = {"full": 45.0, "quick": 8.0}     # 前回の値が無いときの 1 バッチあたりの目安の秒

    def _expect_sec(self) -> float:
        per = self._est_last.get(self._est_kind, self.EST_GUESS[self._est_kind])
        return per * max(1, self._est_units)

    # 見積もりの見込み（秒）と、その残り。前回の値から（無ければ目安）。見込みを過ぎたら残りは 0
    estimateExpectSec = Property(int, lambda s: int(round(s._expect_sec())) if s._state == "estimating" else -1, notify=changed)
    estimateRemainingSec = Property(int, lambda s: max(0, int(math.ceil(s._expect_sec() - (s.clock() - s._t0))))
                                    if s._state == "estimating" else -1, notify=changed)
    estimateMeasured = Property(bool, lambda s: s._est_kind in s._est_last, notify=changed)   # 見込みは前回の値から

    def _activity(self) -> str:
        """いま何をしているか（ステータスバーの一言）。走っていなければ、いまの段で何を決めているか。"""
        b = self._b
        deg = getattr(b, "_degraders", None)
        if self._state == "idle" and deg is not None and deg.busy():
            return deg.activity()
        if self._state != "idle":
            return run_activity(self._state, phase=self._phase, ladder_conc=self._ladder_conc,
                                checking=self._checking, started=self._started,
                                jobs=[{"state": j["state"], "stage": j.get("stage", ""), "chunksDone": j.get("chunksDone", 0),
                                       "chunksTotal": j.get("chunksTotal", 0)} for j in self._jobs])
        if b._kind == "result":
            return i18n.t("shell.status.analysing")
        key = STEP_KEY.get(b._get_step())
        return i18n.t(key) if key else ""

    activity = Property(str, _activity, notify=changed)

    def _estimate_steps(self) -> list:
        """見積もりの段の印：[{key, label, state（done／now／todo／skip）}]。check は通ったときだけ。"""
        if self._state != "estimating":
            return []
        keys = [k for k, _ in EST_STEPS if k != "check" or "check" in self._seen_phases]
        cur = keys.index(self._phase) if self._phase in keys else -1
        out = []
        for i, (k, label) in enumerate((k, lab) for k, lab in EST_STEPS if k in keys):
            if i == cur:
                st = "now"
            elif cur >= 0 and i < cur:
                st = "done" if k in self._seen_phases else "skip"
            else:
                st = "todo"
            text = i18n.t(label)
            if st == "now" and k == "ladder" and self._ladder_conc:
                text = i18n.t("calc.step.ladder_conc", label=text, n=self._ladder_conc)
            out.append({"key": k, "label": text, "state": st})
        return out

    estimateSteps = Property("QVariantList", _estimate_steps, notify=changed)

    def _concurrency(self) -> int:
        """同時に動かす TRIM の本数（分割の図と同じ値）。実行中は動いている計算に入れた本数、そうでなければ選んでいる計算の
        conc_of の最大。おまかせでまだ速さが無い（実行の前の見積もりで決まる）計算だけなら -1。"""
        b = self._b
        if self._state == "running":
            live = [j for j in self._jobs if j["state"] in ("running", "merging")] or self._jobs
            vals = [int(j.get("conc") or 0) for j in live]
            return max(vals) if vals and max(vals) > 0 else -1
        ids = b._sel_ids() if b._kind == "calc" else []
        best = -1
        for c in self._calcs(ids):
            ci = self.conc_of(c)
            if ci["basis"] != "unmeasured":
                best = max(best, ci["conc"])
        return best

    concurrency = Property(int, _concurrency, notify=changed)

    # ---- 並列数（2026-12-15 本人の決定：分割の図と実際の実行はいつも同じ本数）----
    # バッチの threads が 0 ならおまかせ（このPCで測った速さから所要が一番短い本数。上限は設定の並列数）、
    # 1 以上なら手動でちょうどその本数。絵（lanePlan）・所要（estimateFor）・実行（_prepare が Job に入れる）が conc_of を使う。

    def conc_limit(self) -> int:
        """おまかせで選ぶ本数の上限（設定の並列数）。見積もりで試す本数の上限と同じ。"""
        return max(1, int(self._b._cfg.workers))

    def _job_of(self, c):
        """計算 c の Job（threads はバッチの値のまま。0 ならおまかせ）。作れなければ None。"""
        b = self._b
        if b._atomdata is None:
            return None
        try:
            return to_job(self._specs([c])[0], b._atomdata)
        except (KeyError, ValueError, TypeError):
            return None

    def conc_of(self, c, job=None) -> dict:
        """このバッチを走らせる同時本数 {"conc", "auto", "basis"}。
        basis：nosplit（分けない。1 本）／manual（手動）／advice（おまかせ・測った速さから）／default（おまかせ・測り切って
        いないので初期値）／unmeasured（おまかせ・まだ速さが無い。実行の前の見積もりで決まる。conc は仮の初期値）／
        ran（実行中・実行後：実行を始めたときに決めて Job に入れた本数）。"""
        auto = not c.threads
        if c.state == "running":
            row = next((r for r in self._jobs if r["calcId"] == c.id and r.get("conc")), None)
            if row is not None:
                return {"conc": int(row["conc"]), "auto": auto, "basis": "ran"}
        if c.state not in EDITABLE and isinstance(c.snapshot, dict) and int(c.snapshot.get("threads") or 0) > 0:
            return {"conc": int(c.snapshot["threads"]), "auto": auto, "basis": "ran"}
        job = job or self._job_of(c)
        if job is None:
            return {"conc": max(1, int(c.threads or 1)), "auto": auto, "basis": "manual" if c.threads else "unmeasured"}
        entry = self._b._speeds().get(speed_key(job.inp))
        basis = conc_basis(job, entry, self.conc_limit())
        conc = 1 if basis == "nosplit" else resolve_conc(job, entry, self.conc_limit())[0]
        return {"conc": conc, "auto": auto, "basis": basis}

    def _auto_note(self, ids) -> str:
        """見積もりのあと：おまかせのバッチに決まった本数（実行の前に知らせる）。"""
        ns = sorted({ci["conc"] for c in self._calcs(ids) if not c.threads
                     and (ci := self.conc_of(c))["basis"] in ("advice", "default")})
        if not ns:
            return ""
        return (i18n.t("calc.run.auto_note", n=ns[0]) if len(ns) == 1
                else i18n.t("calc.run.auto_note_range", a=ns[0], b=ns[-1]))

    def recover(self) -> None:
        """起動時：前回 shutdown されずに終わって running のまま残った計算を、中止にする。"""
        b = self._b
        stale = [c for c in b.ws.calcs.values() if c.state == "running"]
        for c in stale:
            c.state = "cancelled"
        if stale:
            b._save()

    def _set_state(self, state: str) -> None:
        self._state = state
        self.changed.emit()

    # ---- 検査・ジョブの組み立て ----

    def _calcs(self, ids) -> list:
        return [self._b.ws.calcs[str(i)] for i in ids if str(i) in self._b.ws.calcs]

    def _specs(self, calcs):
        ws = self._b.ws
        return [to_jobspec(c, ws, n) for c, n in zip(calcs, unique_job_names(calcs, ws))]

    def _prepare(self, ids, *, start: bool):
        """検査（同期）。落ちれば (理由, None, None)、通れば ("", 計算, ジョブ)。"""
        b = self._b
        if self._state != "idle":
            return (coded("calc.err.busy_run") if start else
                    (coded("calc.err.no_est_running") if self._state == "running" else
                     coded("calc.err.est_busy")), None, None)
        b._refresh_srim()
        if not b._srim_ok:
            return b._srim_text, None, None
        work = b._cfg.work_dir
        if not work:
            return coded("calc.err.no_workdir"), None, None
        if (problems := validate_work_dir(work)):
            return coded_join(problems), None, None
        deg = getattr(b, "_degraders", None)
        if deg is not None and deg.busy():
            return coded("calc.err.deg_busy"), None, None
        calcs = self._calcs(ids)
        with_deg = [c for c in calcs if (bm := b.ws.beams.get(c.beam_id)) is not None and bm.degrader_id]
        if with_deg:   # ディグレーダー付きは種類ごとのジョブと合成が要る。backend.degraders.start で走らせる（R34）
            return coded_n("calc.err.deg_beam", len(with_deg)), None, None
        self._dropped = 0
        if start:
            self._dropped = len(calcs)
            calcs = [c for c in calcs if c.state in EDITABLE]
            self._dropped -= len(calcs)
        if not calcs:
            return (coded("calc.err.none_runnable") if start
                    else coded("calc.err.none_selected")), None, None
        if b._atomdata is None:
            from .backend import no_atomdata
            return no_atomdata(), None, None
        try:
            specs = self._specs(calcs)
        except KeyError:
            return coded("calc.err.missing"), None, None
        if (errs := validate_batch(specs, b._atomdata)):
            return coded_join(errs), None, None
        try:
            jobs = [to_job(s, b._atomdata) for s in specs]
        except (KeyError, ValueError, TypeError) as e:
            return coded("calc.err.conditions", error=e), None, None
        if start:    # 走らせる本数を決めて Job に入れる（分割の図と同じ conc_of。Runner はその本数ちょうどで走らせる）
            jobs = [replace(j, threads=self.conc_of(c, j)["conc"]) for c, j in zip(calcs, jobs)]
        return "", calcs, jobs

    def _new_runner(self, calcs=(), jobs=()):
        """Runner の同時本数の上限は、設定の並列数と、走らせる本数（実行は Job に入れた本数、見積もりは手動の本数）の大きいほう。"""
        b = self._b
        workers = max([b._cfg.workers] + [int(c.threads or 0) for c in calcs] + [int(j.threads or 0) for j in jobs])
        return b._runner_factory(resolve_srim_dir(b._cfg), b._cfg.work_dir, b._cfg.out_dir, workers,
                                 speeds_path=config_dir() / "speeds.json", no_draw=b._cfg.no_draw)

    def _no_draw_notice(self, runner) -> str:
        """自己確認で描画の停止を自動で切ったときの 1 行（1 つの Runner につき 1 回だけ出す）。"""
        self._b.noDrawChanged.emit()           # 自己確認の判定が変わったかもしれない
        msg = getattr(runner, "no_draw_notice", None)
        if not msg or getattr(runner, "_notice_shown", False):
            return ""
        runner._notice_shown = True
        return msg

    def _reject(self, msg: str, anchor: str, notify: bool) -> str:
        if notify:
            self._b._notify(msg, "danger", anchor=anchor)
        return msg

    # ---- 見積もり ----

    @Slot("QVariantList", int, result="QVariant")
    def estimateFor(self, calc_ids: list, workers: int) -> dict:
        """試走はしない。保存済みの速さから、所要時間と完了時刻を出す。本数は分割の図・実行と同じ（手動はその本数、
        おまかせは所要が一番短い本数）。workers は互換のため受け取るだけ（おまかせの上限は設定の並列数 conc_limit）。"""
        b = self._b
        out = {"perCalc": [], "totalMinutes": -1, "totalSec": -1, "totalText": "—", "finishAtText": "—", "missing": [],
               "trialText": "", "secPerIon": []}
        calcs = self._calcs(calc_ids)
        if not calcs or b._atomdata is None:
            return out
        try:
            jobs = [to_job(s, b._atomdata) for s in self._specs(calcs)]
        except (KeyError, ValueError, TypeError):
            return out
        now = datetime.now()
        eta = batch_eta(jobs, b._speeds(), self.conc_limit(), now)
        for c, p in zip(calcs, eta["per_job"]):
            out["perCalc"].append({"id": c.id, "minutes": _minutes(p["seconds"]),
                                   "finishAt": _clock(p["finish_at"], now) if p["finish_at"] else "—"})
            if p["seconds"] is None:
                out["missing"].append(b._calc_title(c))
        out["totalMinutes"] = _minutes(eta["total_sec"])
        # 1 分未満も「0 分」にしない：秒まで（ステータスバー・下端の帯・所要・すすめる並列数で同じ書き方）
        out["totalSec"] = -1 if eta["total_sec"] is None else float(eta["total_sec"])
        out["totalText"] = fmt_duration(eta["total_sec"])
        out["finishAtText"] = _clock(eta["finish_at"], now) if eta["finish_at"] else "—"
        out["trialText"] = self._trial_text(jobs, now)
        speeds = b._speeds()
        secs = [speeds[k]["sec_per_ion"] for k in (speed_key(j.inp) for j in jobs) if k in speeds]
        out["secPerIon"] = [min(secs), max(secs)] if secs else []
        return out

    def _trial_text(self, jobs, now: datetime) -> str:
        times = []
        for j in jobs:
            try:
                times.append(datetime.fromisoformat(self._b.ws.trials[speed_key(j.inp)]))
            except (KeyError, ValueError):
                pass
        if not times:
            return ""
        return i18n.tn("calc.trial", len(times), ions=TRIAL_IONS[-1], time=_clock(max(times), now))

    def _split_degrader(self, calc_ids) -> tuple[list[str], list[str]]:
        """(ふつうの計算, ディグレーダー付きの計算)。ディグレーダー付きは backend.degraders で走らせる（R34）。"""
        deg = getattr(self._b, "_degraders", None)
        ids = [str(i) for i in calc_ids]
        if deg is None:
            return ids, []
        return [i for i in ids if not deg.is_degrader_calc(i)], [i for i in ids if deg.is_degrader_calc(i)]

    @Slot("QVariantList", result=str)
    def estimate(self, calc_ids: list) -> str:
        plain, with_deg = self._split_degrader(calc_ids)
        if with_deg and not plain:
            return self._reject(i18n.t("calc.err.deg_no_est"), "estimate", True)
        return self._estimate(plain, True)

    def _estimate(self, calc_ids, notify: bool) -> str:
        msg, calcs, jobs = self._prepare(calc_ids, start=False)
        if msg:
            return self._reject(msg, "estimate", notify)
        b = self._b
        try:
            runner = self._new_runner(calcs)
        except Exception as e:  # noqa: BLE001  Runner を作れない理由も日本語で返す
            return self._reject(i18n.t("calc.err.est_start", error=e), "estimate", notify)
        b._save_failed = False
        ids = [c.id for c in calcs]
        before = set(runner.speeds)
        self._runner, self._started, self._cancel_req = runner, True, False
        self._est_ev = threading.Event()
        self._phase, self._ladder_conc, self._seen_phases, self._t0 = "", 0, [], self.clock()
        self._est_count = len(ids)
        missing = [j for j in jobs if speed_key(j.inp) not in before]
        self._est_kind = "full" if missing else "quick"
        self._est_units = len(missing) if missing else len(jobs)
        self._set_state("estimating")
        self._timer.start()             # 見積もりの段（phase）を 500 ms ごとに読む
        b._notify(i18n.t("calc.plan.estimating"), anchor="estimate")
        self._async.submit(_do_estimate, runner, jobs, self._est_ev, on_done=lambda _r: self._estimate_done(runner, ids, jobs, before),
                           on_error=self._estimate_failed)
        return ""

    def _estimate_done(self, runner, ids, jobs, before: set) -> None:
        b = self._b
        self._keep_previews(runner, ids, jobs)
        speeds = runner.speeds
        now = _now_iso()
        for j in jobs:
            k = speed_key(j.inp)
            if k in speeds and k not in before:
                b.ws.trials[k] = now
        b._save()
        b._speeds_cache = None
        self._timer.stop()
        if not self._cancel_req and self._t0:
            self._est_last[self._est_kind] = max(1.0, (self.clock() - self._t0) / max(1, self._est_units))
        self._phase, self._ladder_conc = "", 0
        self._set_state("idle")
        b._refresh()
        if self._cancel_req or any(speed_key(j.inp) not in speeds for j in jobs):
            b._notify(i18n.t("calc.est.cancelled"), "info", anchor="estimate")
            self.estimateFailed.emit("cancelled", i18n.t("calc.est.cancelled"))
            return
        nd = self._no_draw_notice(runner)
        note = self._auto_note(ids)          # おまかせのバッチに決まった本数（描画の停止の知らせがあっても添える）
        msg = nd or i18n.t("calc.est.done")
        b._notify_ok(msg.rstrip("。") + note if note else msg, "info" if nd else "success")
        self.estimateDone.emit(self.estimateFor(ids, b._cfg.workers))

    def _estimate_failed(self, e) -> None:
        self._timer.stop()
        self._phase, self._ladder_conc = "", 0
        self._set_state("idle")
        msg = i18n.t("calc.est.failed", error=e)
        self._b._notify(msg, "danger", anchor="estimate")
        self.estimateFailed.emit("failed", msg)

    # ---- 試し撃ち（メモリだけ。計算の材料・ビームを変えたら古い物は返さない）----

    def _preview_sig(self, calc_id: str) -> str:
        c = self._b.ws.calcs.get(calc_id)
        if c is None:
            return ""
        try:
            d = asdict(to_jobspec(c, self._b.ws, "x"))
        except KeyError:
            return ""
        for k in ("name", "n_ions", "calc", "disk", "split", "threads"):    # 試し撃ちは常に K-P・少数イオン。これらでは変わらない
            d.pop(k, None)
        return json.dumps(d, sort_keys=True, default=str)

    def _purge_previews(self) -> None:
        for cid in [c for c in self._previews if c not in self._b.ws.calcs]:
            del self._previews[cid]

    def _keep_previews(self, runner, ids, jobs) -> None:
        self._purge_previews()
        pvs = getattr(runner, "previews", None) or {}
        errs = getattr(runner, "preview_errors", None) or {}
        for cid, j in zip(ids, jobs):
            pv = pvs.get(j.id)
            self._rev += 1
            self._previews[cid] = {"sig": self._preview_sig(cid), "error": errs.get(j.id, ""), "rev": self._rev,
                                   "data": None if pv is None else {
                                       "ok": pv.ok, "verdict": verdict(pv), "targetUm": pv.target_um,
                                       "layerEdges": list(pv.layer_edges_um), "maxStopUm": pv.max_stop_um,
                                       "stopDepths": list(pv.stop_depth_um), "transmitted": pv.transmitted,
                                       "backscattered": pv.backscattered, "nIons": pv.n_ions,
                                       "counted": getattr(pv, "counted", True),
                                       "paths": [{"depth": list(p.depth_um), "lateral": list(p.lateral_um),
                                                  "fate": getattr(p, "fate", "stopped")} for p in pv.paths]}}
        self.previewsChanged.emit()

    # ---- 分けて並列に走らせる様子（計算の画面の図）----

    @Slot(str, result="QVariant")
    def lanePlan(self, calc_id: str) -> dict:
        """1 件の計算を、実行と同じ規則（conc_of の本数・plan_chunks）でチャンクに分けた結果。分割の図はこの本数で描き、
        実行（_prepare）も同じ本数を Job に入れて渡すので、絵と実際の実行はいつも同じ（2026-12-15）。
        lanes は同時に走る本数ぶんの列で、チャンク i は列 (i-1) % 本数 に並べる（キューの順に配られる目安）。
        実行中・実行後は Runner の実際のチャンク（種・状態）を使う。種は実行を始めるまで決まらない（seedKnown=False）。
        おまかせでまだ速さが無い（undecided）ときは、本数は実行の前の見積もりで決まるので、絵（view）は分けない 1 本。"""
        b = self._b
        calcs = self._calcs([calc_id])
        if not calcs or b._atomdata is None:
            return {}
        c = calcs[0]
        job = self._job_of(c)
        if job is None:
            return {}
        ci = self.conc_of(c, job)
        conc = ci["conc"]
        sec = conc_speed(b._speeds().get(speed_key(job.inp)), conc)[1]
        # 実行中・実行後だけ Runner の実際のチャンクを使う。中止・失敗のあとの未実行のバッチ（また変えられる）は、
        # 前の実行の行やチャンクを使わず、いまの本数で分け直す（並列数を変えたら絵も次の実行も新しい本数）
        row = next((r for r in self._jobs if r["calcId"] == c.id), None) if c.state not in EDITABLE else None
        job_id = next((j for j, cid in self._calc_of.items() if cid == c.id), None)
        live, fracs = [], {}
        if row is not None and self._runner is not None and job_id and hasattr(self._runner, "chunks"):
            try:
                live = self._runner.chunks(job_id)
                fracs = self._runner.chunk_fracs(job_id) if hasattr(self._runner, "chunk_fracs") else {}
            except Exception:  # noqa: BLE001  図のための読み取り。読めなければ計画どおりに描く
                live = []
        seed_known = bool(live) or 1 <= job.inp.seed <= SEED_MAX
        chunks = live or plan_chunks(job, conc, sec, job.inp.seed if 1 <= job.inp.seed <= SEED_MAX else 1)
        k = len(chunks)
        n_lanes = max(1, min(conc, k))
        done_ions = row["doneIons"] if row else 0
        acc, out = 0, []
        for ch in chunks:
            st = ch.state
            if not live and row is not None:          # Runner がチャンクを見せないとき（試験用の Runner）は、終わったイオン数から
                acc += ch.n_ions
                st = "done" if acc <= done_ions else ("running" if row["state"] == "running" else "pending")
            out.append({"index": ch.index, "ions": ch.n_ions, "seed": ch.seed if seed_known else None, "state": st,
                        "frac": 1.0 if st == "done" else (fracs.get(ch.index, 0.0) if st == "running" else 0.0)})
        lanes = [{"lane": i + 1, "chunks": [x for x in out if (x["index"] - 1) % n_lanes == i]} for i in range(n_lanes)]
        for ln in lanes:
            ln["ions"] = sum(x["ions"] for x in ln["chunks"])
            ln["done"] = sum(x["ions"] for x in ln["chunks"] if x["state"] == "done")
            ln["progress"] = sum(x["ions"] * x["frac"] for x in ln["chunks"]) / ln["ions"] if ln["ions"] else 0.0   # 走っているチャンクの見込みも
        q, r = divmod(job.inp.n_ions, k)
        # 絵に描く分け方：実行と同じ本数・チャンク（上の lanes そのもの）。おまかせでまだ速さが無いときだけ、分けない 1 本
        undecided = ci["basis"] == "unmeasured" and row is None and c.state in EDITABLE
        n = job.inp.n_ions
        view = ({"lanes": 1, "laneIons": [n], "chunks": 1, "rounds": 1, "perChunk": n} if undecided else
                {"lanes": n_lanes, "laneIons": [ln["ions"] for ln in lanes], "chunks": k,
                 "rounds": math.ceil(k / n_lanes), "perChunk": q})
        return {"total": n, "conc": conc, "auto": ci["auto"], "basis": ci["basis"], "undecided": undecided,
                "cap": self.conc_limit(), "threads": c.threads, "chunks": k, "lanes": lanes, "q": q, "r": r,
                "view": view,
                "rounds": math.ceil(k / n_lanes), "split": k > 1, "seedKnown": seed_known,
                "measured": sec is not None, "calc": job.inp.calc,
                "jobState": row["state"] if row else c.state, "chunkIons": [x["ions"] for x in out],
                "layers": stack_layers(b.ws.materials[c.material_id]) if c.material_id in b.ws.materials else [],
                "beamLabel": b._calc_title(c).split(' → ')[0], "angle": job.inp.beam.angle_deg}

    # ---- このPCに合う並列数（3 計算の「このPCでは N 本に分けるのがよさそうです」・チュートリアルの練習でも使う）----

    @Slot(str, result="QVariant")
    def concAdvice(self, calc_id: str) -> dict:
        """このバッチ（イオン数・モード）に、このPCで測った速さからすすめる並列数（＝おまかせの本数。上限は設定の並列数）。
        state：none（バッチが無い・ディグレーダー）／nosplit（分けない設定）／unmeasured（まだ測っていない・測り切っていない）／
        measured。measured のとき best・current（走らせる本数）・auto・applied（おまかせか、手動でもおすすめと同じ）・
        points（並列数ごとの所要の見込みと測った総スループット）・text・reason。"""
        b = self._b
        calcs = self._calcs([calc_id])
        if not calcs or b._atomdata is None:
            return {"state": "none"}
        c = calcs[0]
        deg = getattr(b, "_degraders", None)
        if deg is not None and deg.is_degrader_calc(c):
            return {"state": "none"}
        job = self._job_of(c)
        if job is None:
            return {"state": "none"}
        ci = self.conc_of(c, job)
        current, auto = ci["conc"], ci["auto"]
        if not job.split or job.inp.calc not in (1, 2):
            return {"state": "nosplit", "current": current, "auto": auto,
                    "text": i18n.t("calc.advice.nosplit.text"), "reason": i18n.t("calc.advice.nosplit.reason")}
        entry = b._speeds().get(speed_key(job.inp))
        adv = advise_conc(job, entry, self.conc_limit())
        if adv is None:
            part = bool(entry and entry.get("sec_per_ion"))
            return {"state": "unmeasured", "current": current, "auto": auto,
                    "text": i18n.t("calc.advice.unmeasured.text"),
                    "reason": i18n.t("calc.advice.unmeasured.part" if part else "calc.advice.unmeasured.new")
                              + (i18n.t("calc.advice.auto_later") if auto else "")}
        pts = adv["points"]
        best = adv["best"]
        sec = {p["conc"]: p["sec"] for p in pts}
        top = pts[-1]
        mode = {1: "K-P", 2: "Full cascade"}.get(job.inp.calc, "")
        ions = f"{job.inp.n_ions:,}"
        if best < top["conc"] and top["sec"] > sec[best] * 1.03:
            reason = i18n.tn("calc.advice.reason_a", best, ions=ions, mode=mode, best_time=fmt_duration(sec[best]),
                             top=top["conc"], top_time=fmt_duration(top["sec"]))
        elif best < top["conc"]:
            reason = i18n.t("calc.advice.reason_b", ions=ions, mode=mode, best=best, top=top["conc"],
                            best_time=fmt_duration(sec[best]))
        else:
            reason = i18n.tn("calc.advice.reason_c", best, ions=ions, mode=mode, best_time=fmt_duration(sec[best]))
        if current != best and current in sec:
            reason += i18n.tn("calc.advice.reason_now", current, time=fmt_duration(sec[current]))
        return {"state": "measured", "best": best, "current": current, "auto": auto, "applied": auto or current == best,
                "bestSec": sec[best], "currentSec": sec.get(current, -1),
                "points": [{"conc": p["conc"], "sec": p["sec"], "secText": fmt_duration(p["sec"]),
                            "tp": p["tp"], "best": p["conc"] == best, "current": p["conc"] == current} for p in pts],
                "text": i18n.tn("calc.advice.text", best), "reason": reason,
                "physical": physical_cores()}

    @Slot(str, result=str)
    def applyConcAdvice(self, calc_id: str) -> str:
        """「おまかせにする」：このバッチの並列数をおまかせ（threads 0）にする。走る本数はすすめた本数になり、
        イオン数やモードを変えるとそれに合わせて変わる。"""
        adv = self.concAdvice(calc_id)
        if adv.get("state") != "measured":
            return i18n.t("calc.err.no_advice")
        c = self._b.ws.calcs.get(str(calc_id))
        if c is None or c.state not in EDITABLE:
            return i18n.t("calc.err.advice_locked")
        self._b._seq.setThreads([str(calc_id)], 0)
        self._b._notify_ok(i18n.t("calc.run.auto_set", n=adv["best"]), "success")
        return ""

    @Slot(str, result=str)
    def previewRev(self, calc_id: str) -> str:
        """試し撃ちが変わったかを軽く調べる印（画面が毎回作り直さないため）。無い・古いときは空。"""
        rec = self._previews.get(str(calc_id))
        return "" if rec is None or rec["sig"] != self._preview_sig(str(calc_id)) else str(rec["rev"])

    @Slot(str, result="QVariant")
    def previewFor(self, calc_id: str) -> dict:
        """直近の見積もりの試し撃ち。無い・条件が変わった・できなかったときは {} か {"error": 理由}。"""
        self.preview_fetches += 1      # 画面が図の元データを取りに来た回数（実行中の更新で増えないことをテストする）
        rec = self._previews.get(str(calc_id))
        if rec is None or rec["sig"] != self._preview_sig(str(calc_id)):
            return {}
        if rec["data"] is None:
            return {"error": rec["error"] or i18n.t("calc.err.preview_none")}
        return {**rec["data"], "error": ""}

    # ---- 実行 ----

    @Slot("QVariantList", result=str)
    def start(self, calc_ids: list) -> str:
        """選んだバッチを実行する。ディグレーダー付きのバッチ 1 件は backend.degraders.start へ回す。"""
        plain, with_deg = self._split_degrader(calc_ids)
        if with_deg:
            if plain or len(with_deg) > 1:
                return self._reject(i18n.t("calc.err.deg_one_by_one"), "start", True)
            if self._state != "idle":
                return self._reject(i18n.t("calc.err.busy_run"), "start", True)
            msg = self._b._degraders.start(with_deg[0])
            return self._reject(msg, "start", True) if msg else ""
        return self._start(calc_ids, True)

    def _start(self, calc_ids, notify: bool) -> str:
        msg, calcs, jobs = self._prepare(calc_ids, start=True)
        if msg:
            return self._reject(msg, "start", notify)
        b = self._b
        try:
            runner = self._new_runner(calcs, jobs)
        except Exception as e:  # noqa: BLE001
            return self._reject(coded("calc.err.run_start", error=e), "start", notify)
        b._save_failed = False
        specs = self._specs(calcs)
        for s, j in zip(specs, jobs):
            s.threads = j.threads           # 結果の写しには実際に走らせた本数（おまかせなら決めた本数）
        self._prev = {c.id: (c.state, c.snapshot, c.error, c.result_dir) for c in calcs}
        self._calc_of = {j.id: c.id for j, c in zip(jobs, calcs)}
        self._jobs = [{"calcId": c.id, "name": j.name, "state": "pending", "progress": 0.0, "doneIons": 0,
                       "totalIons": j.inp.n_ions, "error": "", "outDir": "", "conc": j.threads}
                      for j, c in zip(jobs, calcs)]
        for c, s in zip(calcs, specs):
            c.state, c.snapshot, c.error, c.result_dir = "running", asdict(s), None, None
        b._undo.clear()    # 状態は元に戻す対象ではない。古い履歴を戻すと実行中の計算を下書きに戻してしまう
        b._save()
        b._refresh()
        self._runner, self._started, self._cancel_req, self._checking = runner, False, False, False
        self._start_ev = threading.Event()
        self._eta_sec, self._finish_at = None, None
        self._eta.reset()
        self._t0 = self.clock()
        self._set_state("running")
        if self._dropped:
            b._notify(i18n.tn("calc.run.dropped", self._dropped), anchor="start")
        self._timer.start()
        self._async.submit(_do_start, runner, jobs, self._start_ev, on_done=lambda _r: self._start_done(runner),
                           on_error=self._start_failed)
        return ""

    def _start_done(self, runner) -> None:
        if runner is not self._runner:
            return
        self._started, self._checking = True, False
        if (nd := self._no_draw_notice(runner)):
            self._b._notify(nd, "info")
        if self._cancel_req:
            self._send_cancel()

    def _start_failed(self, e) -> None:
        """Runner.start が始められなかった（ジョブは一度も動いていない）。計算を実行前の状態へ戻す。"""
        b = self._b
        self._timer.stop()
        for cid, (state, snap, err, rdir) in self._prev.items():
            c = b.ws.calcs.get(cid)
            if c is not None and c.state == "running":
                c.state, c.snapshot, c.error, c.result_dir = state, snap, err, rdir
        self._jobs, self._eta_sec, self._finish_at = [], None, None
        b._save()
        b._refresh()
        self._set_state("idle")
        b._notify(i18n.t("calc.err.run_start_failed", error=e), "danger", anchor="start")

    # ---- 中止 ----

    @Slot()
    def cancel(self) -> None:
        if self._state == "idle" or self._runner is None:
            return
        self._b._notify(i18n.t("calc.run.cancelling"))
        if getattr(self._b, "_seq", None) is not None:
            self._b._seq.cancel_current()     # シーケンスの残りのバッチも止める
        self._cancel_req = True
        if self._state == "running" and not self._started:
            self._send_cancel()         # 自己確認の最中でもすぐ止める。start が返ったらもう一度送る（_start_done）
            return
        if self._state == "estimating":
            self._async.submit(self._cancel_estimate, self._runner, on_error=lambda e: self._b._notify(
                i18n.t("calc.err.cancel", error=e), "danger"))
            return
        self._send_cancel()

    def _cancel_estimate(self, runner) -> None:
        """試走が始まる前の中止は、本物の Runner なら 1 回で覚えられる（始まる前の中止）。
        偽の Runner（tests/fakes.py）は覚えないので、試走が中止を受け取るまで繰り返す。"""
        deadline = time.monotonic() + 5
        while not self._est_ev.is_set() and time.monotonic() < deadline:
            runner.cancel()
            if runner.status()["state"] == "estimating":
                return
            self._est_ev.wait(0.02)

    def _send_cancel(self) -> None:
        self._async.submit(self._runner.cancel, on_error=lambda e: self._b._notify(
            i18n.t("calc.err.cancel", error=e), "danger"))

    def shutdown(self, timeout: float = 10.0) -> None:
        """窓を閉じるとき：止めて、TRIM.exe が残らないようにして、計算の状態を確定する。"""
        self._timer.stop()
        r = self._runner
        if r is None or self._state == "idle":
            return
        deadline = time.monotonic() + timeout
        if self._state == "running" and not self._started:
            try:
                r.cancel()              # 自己確認の最中なら、その TRIM を止めて start を早く返させる
            except Exception:  # noqa: BLE001
                pass
            self._start_ev.wait(timeout)
        try:
            if self._state == "estimating":
                while not self._est_ev.is_set() and time.monotonic() < deadline:
                    r.cancel()
                    self._est_ev.wait(0.02)
            r.cancel()
            r.wait(max(0.0, deadline - time.monotonic()))
            while r.status()["state"] in ("running", "estimating") and time.monotonic() < deadline:
                time.sleep(0.05)
        except Exception:  # noqa: BLE001  閉じる途中なので、止められなかった理由は atexit の cancel に任せる
            pass
        try:
            if self._state == "running":
                try:
                    st = r.status()
                except Exception:  # noqa: BLE001  読めなくても、走っていた計算は中止として確定する
                    st = {}
                self._apply(st, closing=True)
        finally:
            self._state = "idle"
            self.changed.emit()

    # ---- 実行中の監視 ----

    def _tick(self) -> None:
        if self._state == "estimating" and self._runner is not None:
            self._tick_estimate()
            return
        if self._state != "running" or self._runner is None:
            return
        if not self._started:           # start が返る前：初回の自己確認の最中かだけを読む
            try:
                chk = bool((self._runner.status().get("no_draw") or {}).get("checking"))
            except Exception:  # noqa: BLE001  始まる前の読み取りの失敗は、始まってから扱う
                return
            if chk != self._checking:
                self._checking = chk
                self.changed.emit()
            return
        try:
            st = self._runner.status()
        except Exception as e:  # noqa: BLE001  毎回 Qt へ例外を投げ続けないよう、実行を失敗として終える
            self._fail_run(e)
            return
        self._apply(st)

    def _tick_estimate(self) -> None:
        """見積もりの段を読む（表示だけ。読めなくても見積もりは止めない）。経過の秒も動かすので毎回知らせる。"""
        try:
            st = self._runner.status()
        except Exception:  # noqa: BLE001
            st = {}
        ph = str(st.get("phase") or "")
        if ph and ph not in self._seen_phases:
            self._seen_phases.append(ph)
        self._phase, self._ladder_conc = ph, int(st.get("ladder_conc") or 0)
        self.changed.emit()

    def _fail_run(self, e) -> None:
        b = self._b
        self._timer.stop()
        for row in self._jobs:
            c = b.ws.calcs.get(row["calcId"])
            if c is not None and c.state == "running":
                c.state, c.error = "failed", code_msg("run.status_unreadable")
                row["state"] = "failed"
        runner, self._runner = self._runner, None
        if runner is not None:
            self._async.submit(runner.cancel)
        b._save()
        b._refresh()
        self._set_state("idle")
        b._notify(i18n.t("calc.err.status_lost", error=e), "danger")
        # 読めなくなる前に終わっていた計算は、その状態のまま数える（_finish と同じ数え方）
        self.runFinished.emit({k: sum(row.get("state") == k for row in self._jobs)
                               for k in ("done", "failed", "cancelled")})

    def _apply(self, st: dict, closing: bool = False) -> None:
        b = self._b
        by_id = {j["id"]: j for j in st.get("jobs", [])}
        dirty, new_results = False, False
        job_of = {v: k for k, v in self._calc_of.items()}
        for row in self._jobs:
            j = by_id.get(job_of.get(row["calcId"]))
            if j is None:
                continue
            total = j["total_ions"] or 1
            row.update(state=j["state"], doneIons=j["done_ions"], totalIons=j["total_ions"],
                       progress=min(1.0, j["done_ions"] / total), error=render(j.get("error")),
                       outDir=j.get("out_dir") or "", stage=j.get("stage") or "",
                       estIons=float(j.get("est_ions", j["done_ions"])),
                       chunksDone=int(j.get("chunks_done") or 0), chunksTotal=int(j.get("chunks_total") or 0))
            c = b.ws.calcs.get(row["calcId"])
            if c is None or c.state != "running" or j["state"] not in ("done", "failed", "cancelled"):
                continue
            dirty = True
            if j["state"] == "done":
                c.state, c.result_dir, c.error = "done", j["out_dir"], None
                r, problems = scan_result_dir(j["out_dir"], b._atomdata)
                if r is not None:
                    b._results[r.id] = r
                    new_results = True
                b._result_problems += problems
            elif j["state"] == "failed":
                c.state, c.error = "failed", j.get("error") or code_msg("run.failed")
            else:
                c.state = "cancelled"
        self._eta_sec = st.get("eta_sec")
        self._eta.feed(self._eta_sec, self.clock())
        fa = st.get("finish_at")
        self._finish_at = datetime.fromisoformat(fa) if fa else None
        finished = st.get("state") in ("done", "cancelled")
        if finished or closing:
            for row in self._jobs:     # Runner が終わっているのに残っている計算は、中止として確定する
                c = b.ws.calcs.get(row["calcId"])
                if c is not None and c.state == "running":
                    c.state, dirty = "cancelled", True
        if dirty:
            b._save()
            b._refresh()
        if new_results:
            b.resultsRefreshed.emit()
        self.changed.emit()
        if finished:
            self._finish(st)

    def _finish(self, st: dict) -> None:
        self._timer.stop()
        counts = {k: sum(j["state"] == k for j in self._jobs) for k in ("done", "failed", "cancelled")}
        self._set_state("idle")
        b = self._b
        if self.quiet:
            self.runFinished.emit(counts)
            return
        if counts["failed"]:
            first = next((j["error"] for j in self._jobs if j["state"] == "failed" and j["error"]), "")
            b._notify(i18n.tn("calc.run.failed_first", counts["failed"], first=first) if first
                      else i18n.tn("calc.run.failed", counts["failed"]), "danger")
        elif counts["cancelled"]:
            b._notify(i18n.t("calc.run.cancelled", done=counts["done"]), "info")
        else:
            b._notify_ok(i18n.t("calc.run.finished"), "success", "open_result")
        self.runFinished.emit(counts)
