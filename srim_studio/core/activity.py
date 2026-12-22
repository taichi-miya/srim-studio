"""いま何をしているかの一言と、残り時間（秒まで）。Qt 非依存（画面は app/runctl.py が 500 ms ごとに読む）。

- 残り時間は「終わる時刻」をなめらかにする（残りの秒そのものを平均すると、時計が進んでも数字が減らない）。
  Runner の見積もりが来るたびに、終わる時刻をその値へ alpha の割合だけ寄せる。来ない間はその時刻へ向けて 1 秒ずつ減る。
  Runner の見積もりより遅れている（走っているチャンクが見込みを過ぎて、見積もりが減らない）ときは、終わる時刻を後ろへずらさず
  1 秒ずつ減らし続ける（数字を止めて見せない）。ただし Runner の見積もりの floor 倍より少なくはしない（そこからは寄せる）。
- 一言は、実際にある状態（Runner の state・phase・ジョブの state）だけから作る。見せるためだけの段は作らない。
"""
from __future__ import annotations

import math

from srim_studio import i18n

# 見積もりの段（Runner.status()["phase"]）→ 辞書のキー（一言は run_activity が t() で引く。import の時に t() を呼ばない）
ESTIMATE_PHASE_KEY = {
    "check": "progress.phase.check",
    "trial": "progress.phase.trial",
    "ladder": "progress.phase.ladder",
    "split": "progress.phase.split",
    "preview": "progress.phase.preview",
}
# 見積もりの段の並び（画面の段の印。check は初回だけなので、あれば先頭に足す）
ESTIMATE_STEPS = ("trial", "ladder", "preview")
STEP_KEY = {0: "progress.step.0", 1: "progress.step.1", 2: "progress.step.2", 3: "progress.step.3"}


def fmt_remaining(sec: float | None) -> str:
    """「3 分 12 秒」「42 秒」「1 時間 3 分 12 秒」（English は「3 min 12 s」）。分からなければ「—」。"""
    if sec is None or not math.isfinite(sec):
        return "—"
    s = max(0, int(math.ceil(sec)))
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    if h:
        return i18n.t("progress.time.h_m_s", h=h, m=m, s=f"{s:02d}")
    if m:
        return i18n.t("progress.time.m_s", m=m, s=f"{s:02d}")
    return i18n.t("progress.time.s", s=s)


def fmt_duration(sec: float | None) -> str:
    """所要の見込み：1 分未満は「40 秒」、1 時間未満は「3 分 10 秒」（10 分以上は「12 分」）、それ以上は「1 時間 5 分」。"""
    if sec is None or not math.isfinite(sec):
        return "—"
    s = max(0, int(round(sec)))
    if s < 60:
        return i18n.t("progress.time.s", s=max(1, s))
    if s < 600:
        return i18n.t("progress.time.m_s", m=s // 60, s=f"{s % 60:02d}")
    if s < 3600:
        return i18n.t("progress.time.m", m=round(s / 60))
    m = round(s / 60)
    return i18n.t("progress.time.h_m", h=m // 60, m=m % 60)


class EtaSmoother:
    """Runner の残り秒（揺れる）から、1 秒ずつなめらかに減る残り秒を作る。now は秒（time.monotonic など）。"""

    def __init__(self, alpha: float = 0.25, snap_sec: float = 600.0, floor: float = 0.8):
        self.alpha = alpha
        self.snap_sec = snap_sec          # これより大きく外れたら寄せずに合わせる（バッチの切り替わりなど）
        self.floor = floor                # 遅れているときも、Runner の見積もりのこの割合より少なくは見せない
        self._finish: float | None = None

    def reset(self) -> None:
        self._finish = None

    def feed(self, raw_sec: float | None, now: float) -> None:
        if raw_sec is None or not math.isfinite(raw_sec):
            return
        raw = max(0.0, float(raw_sec))
        target = now + raw
        if self._finish is None or abs(target - self._finish) > self.snap_sec:
            self._finish = target
            return
        nxt = self._finish + self.alpha * (target - self._finish)
        if nxt > self._finish:            # 遅れている：下限（見積もりの floor 倍）を割るまでは、終わる時刻を後ろへずらさない
            nxt = max(self._finish, min(nxt, now + self.floor * raw))
        self._finish = nxt

    def remaining(self, now: float) -> float | None:
        return None if self._finish is None else max(0.0, self._finish - now)


def run_activity(state: str, *, phase: str = "", ladder_conc: int = 0, checking: bool = False, started: bool = True,
                 jobs: list[dict] | None = None) -> str:
    """RunController の状態から一言。state は idle / estimating / running。"""
    if state == "estimating":
        if phase == "ladder" and ladder_conc > 0:
            return i18n.t("progress.phase.ladder_conc", conc=ladder_conc)
        return i18n.t(ESTIMATE_PHASE_KEY.get(phase, "progress.phase.prepare"))
    if state != "running":
        return ""
    if checking:
        return i18n.t(ESTIMATE_PHASE_KEY["check"])
    jobs = jobs or []
    if not started or not jobs:
        return i18n.t("progress.run.checking_input")
    if any(j.get("stage") == "writing" for j in jobs):
        return i18n.t("progress.run.writing")
    if any(j.get("state") == "merging" for j in jobs):
        return i18n.t("progress.run.merging")
    done = sum(int(j.get("chunksDone", 0)) for j in jobs)
    total = sum(int(j.get("chunksTotal", 0)) for j in jobs)
    if total > 1:
        return i18n.t("progress.run.chunks", done=done, total=total)
    return i18n.t("progress.run.running")
