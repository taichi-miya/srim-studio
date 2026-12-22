"""`backend.seq`：シーケンス（上のタブ）・実行の履歴（左）・すべて実行のキュー（情報設計 v2）。

バッチは CalcObj。実行は 1 バッチずつ RunController に渡す（バッチの中は並列数の分だけ同時に走る）。
別の実行が走っているあいだに「すべて実行」したシーケンスは、待ち（queued）として後ろに並ぶ。"""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Property, QObject, Signal, Slot

from srim_studio.core.batch import to_job
from srim_studio.core.eta import job_seconds
from srim_studio.core.sequence import SequenceQueue, new_run, new_sequence, run_state, schedule
from srim_studio.core.messages import msg as code_msg, render, saved_value
from srim_studio import i18n
from srim_studio.core.workspace import _parse_dt, date_group, duplicate_calc, energy_text, migrate_sequences, sequence_of

from .composition import stack_layers

BATCH_STATE = {code: f"sequence.state.{code}" for code in
               ("draft", "running", "done", "failed", "cancelled", "skipped", "pending")}     # コード → キー（表示する時に t()）
MODE_SHORT = {1: "sequence.mode.1", 2: "sequence.mode.2", 3: "sequence.mode.3"}

# 計算の設定（3 計算の部品棚）。押すと選んでいるバッチのモードとイオン数を変える
# 名前と説明は sequence.preset.<id>.name／.detail（説明が空のものは無い）。calcPresets() が表示の時に t() する
CALC_PRESETS = [
    {"id": "kp", "calc": 1, "n_ions": 30000, "detail": True},
    {"id": "fc", "calc": 2, "n_ions": 5000, "detail": True},
    {"id": "trial", "calc": 1, "n_ions": 200, "detail": True},
    {"id": "kp_l", "calc": 1, "n_ions": 100000, "detail": False},
    {"id": "sp", "calc": 3, "n_ions": 10000, "detail": False},
    {"id": "kp_s", "calc": 1, "n_ions": 3000, "detail": False},
]


_LEGACY_TITLE_PREFIXES = ("新しいシーケンス", "New sequence")   # i18n: keep 保存済みの題の数え方の互換（訳文を変えても数えられるよう固定）


def _new_sequence(title: str):
    """新しいシーケンス。最初のグループの題も、作った時の言語で付ける（core の new_sequence は日本語の既定名を付ける）。"""
    s = new_sequence(title)
    s.groups[0].title = i18n.t("sequence.group_default", n=1)
    return s


def _hm(dt: datetime) -> str:
    return dt.strftime("%H:%M")


def _dur(sec: float | None) -> str:
    if sec is None:
        return "—"
    m = max(1, round(sec / 60))
    return i18n.t("sequence.dur_hm", h=m // 60, m=m % 60) if m >= 60 else i18n.t("sequence.dur_m", m=m)


class SequenceController(QObject):
    changed = Signal()

    def __init__(self, backend):
        super().__init__(backend)
        self._b = backend
        self._queue: SequenceQueue | None = None     # いま流しているシーケンスのキュー
        self._run_id = ""                            # その実行の id
        self._waiting: list[str] = []                # 待ちの実行の id（先頭から）
        self._pending_start = False                  # 見積もりのあとに始める
        self._pending_interactive = False            # その実行は使う人がいま押したもの（待ちの列から自動で始めたのではない）
        ws = backend.ws
        if migrate_sequences(ws):
            backend._save()
        for r in ws.runs.values():                   # 前回の途中で終わった実行
            if r.state in ("queued", "running"):
                r.state = run_state([ws.calcs[b].state for b in r.batch_ids if b in ws.calcs])
                if r.state in ("queued", "running"):
                    r.state = "canceled"
        self._ensure_tab()
        backend._run.runFinished.connect(self._on_batch_finished)
        backend._degraders.runFinished.connect(self._on_degrader_finished)
        backend._run.estimateDone.connect(self._on_estimated)
        backend._run.estimateFailed.connect(lambda _c, _m: self._on_estimate_failed())
        self._run_state = ""
        backend._run.changed.connect(self._on_run_changed)

    def _on_run_changed(self) -> None:
        """実行中の 500 ms ごとの更新では一覧を作り直さない（進み具合は画面が backend.run から直接読む）。状態が変わったときだけ。"""
        st = self._b._run.state
        if st != self._run_state:
            self._run_state = st
            self.changed.emit()

    # ---- タブ ----

    def _ui(self) -> dict:
        return self._b.ws.ui

    def _ensure_tab(self) -> None:
        ws, ui = self._b.ws, self._b.ws.ui
        tabs = [t for t in ui.get("setupTabs", []) if t in ws.sequences]
        if not tabs:
            if not ws.sequences:
                s = _new_sequence(i18n.t("sequence.new_title"))
                ws.sequences[s.id] = s
                ui["seq_counter"] = ui.get("seq_counter", 0) + 1
            tabs = [max(ws.sequences.values(), key=lambda s: s.created_at).id]
        ui["setupTabs"] = tabs
        if ui.get("currentSeq") not in tabs:
            ui["currentSeq"] = tabs[0]

    def current(self):
        return self._b.ws.sequences.get(self._ui().get("currentSeq", ""))

    def _tabs(self) -> list:
        ws = self._b.ws
        out = []
        for sid in self._ui().get("setupTabs", []):
            s = ws.sequences.get(sid)
            if s is not None:
                out.append({"id": s.id, "title": s.title, "count": len(s.order()),
                            "running": any(ws.calcs[b].state == "running" for b in s.all_ids() if b in ws.calcs)})
        return out

    tabs = Property("QVariantList", _tabs, notify=changed)
    currentId = Property(str, lambda s: s._ui().get("currentSeq", ""), notify=changed)
    # いまの見積もりは「実行」の前の見積もり（終わるとそのまま走る）。見積もりの窓は結果を出さずに閉じる（R41）
    estimatingForRun = Property(bool, lambda s: s._pending_start, notify=changed)
    # その見積もりは、待っていた実行が前の実行のあとに自動で始めたもの（使う人はほかの画面にいるかもしれない）。見積もりの窓は出さない
    estimatingFromQueue = Property(bool, lambda s: s._pending_start and not s._pending_interactive, notify=changed)

    def _touch(self) -> None:
        self._b._save()
        self._b._refresh()          # 部品棚のバッチは、いまのタブの分だけ
        self.changed.emit()

    @Slot(str)
    def openTab(self, seq_id: str) -> None:
        ui = self._ui()
        if seq_id not in self._b.ws.sequences:
            return
        if seq_id not in ui["setupTabs"]:
            ui["setupTabs"].append(seq_id)
        ui["currentSeq"] = seq_id
        self._touch()

    @Slot(str)
    def closeTab(self, seq_id: str) -> None:
        ui = self._ui()
        tabs = ui.get("setupTabs", [])
        if seq_id not in tabs:
            return
        i = tabs.index(seq_id)
        tabs.remove(seq_id)
        s = self._b.ws.sequences.get(seq_id)
        in_runs = any(r.sequence_id == seq_id for r in self._b.ws.runs.values())
        if s is not None and not s.all_ids() and not in_runs:      # 空のシーケンスは閉じたら消す（中身があれば Ctrl+K で開き直せる）
            del self._b.ws.sequences[seq_id]
        if not tabs:            # 最後の 1 枚は閉じても、新しい空のシーケンスを開く
            self.newSequence()
            return
        if ui.get("currentSeq") == seq_id:
            ui["currentSeq"] = tabs[min(i, len(tabs) - 1)]
        self._touch()

    @Slot(int)
    def cycleTab(self, delta: int) -> None:
        tabs = self._ui().get("setupTabs", [])
        if tabs:
            i = tabs.index(self.currentId) if self.currentId in tabs else 0
            self._ui()["currentSeq"] = tabs[(i + delta) % len(tabs)]
            self._touch()

    @Slot(result=str)
    def newSequence(self) -> str:
        ws = self._b.ws
        ui = self._ui()
        if "seq_counter" not in ui:      # 旧いファイル：既存の題から旧来の数え方で初期化
            ui["seq_counter"] = sum(1 for s in ws.sequences.values() if s.title.startswith(_LEGACY_TITLE_PREFIXES))
        ui["seq_counter"] += 1
        n = ui["seq_counter"]
        s = _new_sequence(i18n.t("sequence.new_title") if n == 1 else i18n.t("sequence.new_title_n", n=n))   # 作った時の言語の題（保存したら利用者のデータ）
        ws.sequences[s.id] = s
        self._ui().setdefault("setupTabs", []).append(s.id)
        self._ui()["currentSeq"] = s.id
        self._touch()
        return s.id

    @Slot(str, str)
    def rename(self, seq_id: str, title: str) -> None:
        s = self._b.ws.sequences.get(seq_id)
        if s is not None and title.strip():
            s.title = title.strip()
            self._touch()

    # ---- 未実行のバッチを、いまのタブに属させる ----

    def reconcile(self) -> None:
        """消えた計算の id を外し、どのシーケンス・実行にも属さない未実行の計算を、いまのタブの未配置に入れる。"""
        ws = self._b.ws
        changed = False
        for s in ws.sequences.values():
            for b in list(s.all_ids()):
                if b not in ws.calcs:
                    s.detach(b)
                    changed = True
        cur = self.current()
        in_run = {b for r in ws.runs.values() for b in r.batch_ids}
        for c in sorted(ws.calcs.values(), key=lambda c: c.created_at):
            if c.state == "draft" and c.id not in in_run and sequence_of(ws, c.id) is None and cur is not None:
                cur.add_unplaced(c.id)
                changed = True
        if self._queue is None and migrate_sequences(ws):    # シーケンスを通さずに実行した計算も履歴に 1 行
            changed = True
        if changed:
            self.changed.emit()

    # ---- 並びを変える ----

    @Slot("QVariantList")
    def addToSequence(self, calc_ids: list) -> None:
        """3 計算の「シーケンスに足す」：選んだバッチを並びの最後へ（未配置ならそこから）。"""
        s = self.current()
        if s is None:
            return
        ids = [str(i) for i in calc_ids if str(i) in self._b.ws.calcs]
        for cid in ids:
            other = sequence_of(self._b.ws, cid)
            if other is not None and other is not s:
                other.detach(cid)
            if s.group_of(cid) is None:
                s.place(cid)
        if ids:
            self._b._notify_ok(i18n.tn("sequence.added", len(ids), title=s.title), "success")
        self._touch()

    @Slot(str, int)
    def moveBatch(self, calc_id: str, delta: int) -> None:
        s = self.current()
        if s is not None and s.move(calc_id, delta):
            self._touch()

    @Slot(str, int)
    def placeAt(self, calc_id: str, index: int) -> None:
        """並び全体の index の位置へ入れる（未配置から引いてきたときなど）。"""
        s = self.current()
        if s is None:
            return
        order = [b for b in s.order() if b != calc_id]
        index = max(0, min(len(order), int(index)))
        s.detach(calc_id)
        if index < len(order):
            g = s.group_of(order[index])
            g.batch_ids.insert(g.batch_ids.index(order[index]), calc_id)
        else:
            s.place(calc_id)
        self._touch()

    @Slot(str, int)
    def moveGroup(self, group_id: str, delta: int) -> None:
        s = self.current()
        if s is not None and s.move_group(group_id, delta):
            self._touch()

    @Slot("QVariantList", result=str)
    def groupBatches(self, calc_ids: list) -> str:
        s = self.current()
        if s is None:
            return ""
        g = s.group_batches([str(i) for i in calc_ids], i18n.t("sequence.group_default", n=len(s.groups) + 1))
        if g is None:
            return ""
        self._touch()
        return g.id

    @Slot()
    def addGroup(self) -> None:
        s = self.current()
        if s is not None:
            s.add_group(i18n.t("sequence.group_default", n=len(s.groups) + 1))
            self._touch()

    @Slot(str, str)
    def renameGroup(self, group_id: str, title: str) -> None:
        s = self.current()
        g = s.group(group_id) if s else None
        if g is not None and title.strip():
            g.title = title.strip()
            self._touch()

    @Slot(str, bool)
    def setCollapsed(self, group_id: str, v: bool) -> None:
        s = self.current()
        g = s.group(group_id) if s else None
        if g is not None:
            g.collapsed = bool(v)
            self._touch()

    @Slot(str, str)
    def setOnFailure(self, group_id: str, v: str) -> None:
        s = self.current()
        g = s.group(group_id) if s else None
        if g is not None and v in ("continue", "stop"):
            g.on_failure = v
            self._touch()

    @Slot(str)
    def unplace(self, calc_id: str) -> None:
        s = self.current()
        if s is not None and s.group_of(calc_id) is not None:
            s.detach(calc_id)
            s.unplaced.append(calc_id)
            self._touch()

    # ---- バッチの並列数 ----

    @Slot("QVariantList", int)
    def setThreads(self, calc_ids: list, n: int) -> None:
        """バッチの並列数。n ≥ 1 で手動（ちょうどその本数で走らせる）、0 でおまかせ（このPCで測った速さから所要が一番短い本数）。
        スライダー・数の欄・[ ] キーは手動の本数を入れ、3 計算の「おまかせ」のスイッチと「おまかせにする」が 0 を入れる。"""
        ws = self._b.ws
        n = max(0, int(n))
        hit = False
        for cid in calc_ids:
            c = ws.calcs.get(str(cid))
            if c is not None and c.state in ("draft", "failed", "cancelled") and c.threads != n:
                c.threads, hit = n, True
        if hit:
            self._b._save()
            self._b._refresh()
            self.changed.emit()

    # ---- 所要と時刻 ----

    def _seconds(self, ids: list[str]) -> dict[str, float | None]:
        b = self._b
        out: dict[str, float | None] = {i: None for i in ids}
        calcs = [b.ws.calcs[i] for i in ids if i in b.ws.calcs]
        if not calcs or b._atomdata is None:
            return out
        speeds = b._speeds()
        for c in calcs:
            if self._is_deg(c.id):      # ディグレーダー：種類ごとのジョブと透過のジョブの合計（1 つでも未測定なら —）
                try:
                    plan, _, _ = b._degraders._plan(c.id)
                except Exception:  # noqa: BLE001  計画を作れなければ所要は出さない
                    continue
                secs = [job_seconds(j, speeds, b._cfg.workers) for j in plan.jobs()]
                out[c.id] = None if any(x is None for x in secs) else sum(secs)
                continue
            try:
                job = to_job(b._run._specs([c])[0], b._atomdata)
            except (KeyError, ValueError, TypeError):
                continue
            out[c.id] = job_seconds(job, speeds, b._cfg.workers)
        return out

    def pending_seconds(self) -> float:
        """いま流しているシーケンスで、走っているバッチのあとに残るバッチの見積もりの合計（秒）。未見積もりは 0 として数える。
        ステータスバーの残り時間を、シーケンス全体の残りにするため（バッチの切り替わりで数字が跳ねない）。"""
        q = self._queue
        if q is None:
            return 0.0
        rest = [b for b, _, _ in q.items if q.states.get(b) == "pending"]
        return float(sum(s for s in self._seconds(rest).values() if s)) if rest else 0.0

    def _is_deg(self, calc_id: str) -> bool:
        return self._b._degraders.is_degrader_calc(calc_id)

    def _plain(self, ids) -> list[str]:
        """試し撃ちできるバッチ（ディグレーダー付きは試し撃ちせずに走らせる）。"""
        return [i for i in ids if not self._is_deg(i)]

    def _row(self, c, sec, span) -> dict:
        b, ws = self._b, self._b.ws
        m, bm = ws.materials.get(c.material_id), ws.beams.get(c.beam_id)
        code = b._state_code(c)
        label = i18n.t(f"calc.state.{code}")
        if self._queue is not None and c.id in self._queue.states and self._queue.states[c.id] == "pending":
            label = i18n.t(BATCH_STATE["pending"])
        rdir = os.path.normcase(str(Path(c.result_dir).absolute())) if c.result_dir else ""
        ci = b._run.conc_of(c)        # 走らせる本数（3 計算の分割の図と同じ）
        return {"id": c.id, "title": b._calc_title(c), "mode": i18n.t(MODE_SHORT[c.calc]) if c.calc in MODE_SHORT else i18n.t("sequence.mode.other", code=c.calc),
                "calc": c.calc, "nIons": c.n_ions, "threads": ci["conc"], "threadsSet": c.threads,
                "concAuto": not c.threads, "concUndecided": ci["basis"] == "unmeasured",
                "split": c.split, "state": c.state, "stateLabel": label, "stateCode": code,
                "minutes": None if sec is None else max(1, round(sec / 60)), "durText": _dur(sec),
                "start": "" if span is None else _hm(span[0]), "end": "" if span is None else _hm(span[1]),
                "t0": None if span is None else span[0].timestamp(), "t1": None if span is None else span[1].timestamp(),
                "layers": stack_layers(m) if m else [], "materialName": m.name if m else "",
                "beamLabel": f"{energy_text(bm.energy_keV)} {bm.ion}" if bm else "",
                "selected": c.id in b._sel["calc"], "resultId": rdir if rdir in b._results else ""}

    def _info(self) -> dict:
        s = self.current()
        if s is None:
            return {}
        b, ws = self._b, self._b.ws
        order = [i for i in s.order() if i in ws.calcs]
        todo = [i for i in order if ws.calcs[i].state in ("draft", "failed", "cancelled")]
        secs = self._seconds(order + [i for i in s.unplaced if i in ws.calcs])
        now = datetime.now()
        after = b._run.state == "running" and not self._run_mine_is(s.id)
        start = now
        if after and b._run._finish_at is not None:
            start = max(now, b._run._finish_at)
        spans, total, finish = schedule(todo, secs, start)
        span_of = dict(zip(todo, spans))
        groups = []
        for g in s.groups:
            rows = [self._row(ws.calcs[i], secs.get(i), span_of.get(i)) for i in g.batch_ids if i in ws.calcs]
            gs = [secs.get(i) for i in g.batch_ids if i in ws.calcs]
            groups.append({"id": g.id, "title": g.title, "onFailure": g.on_failure, "collapsed": g.collapsed,
                           "count": len(rows), "durText": _dur(sum(gs) if gs and None not in gs else None),
                           "rows": rows})
        unplaced = [self._row(ws.calcs[i], secs.get(i), None) for i in s.unplaced if i in ws.calcs]
        missing = [b._calc_title(ws.calcs[i]) for i in todo if secs.get(i) is None]
        num = 0
        for g in groups:
            for r in g["rows"]:
                num += 1
                r["num"] = num
        t0 = min((r["t0"] for g in groups for r in g["rows"] if r["t0"] is not None), default=None)
        t1 = max((r["t1"] for g in groups for r in g["rows"] if r["t1"] is not None), default=None)
        return {"id": s.id, "title": s.title, "groups": groups, "unplaced": unplaced,
                "batchCount": len(order), "groupCount": len(s.groups), "todoCount": len(todo),
                "totalIons": sum(ws.calcs[i].n_ions for i in order),
                "totalText": _dur(total) if todo else "—", "startText": _hm(start) if todo else "—",
                "afterCurrent": after, "finishText": _hm(finish) if finish else "—",
                "missing": missing, "t0": t0, "t1": t1, "running": self._run_mine_is(s.id),
                "queued": any(ws.runs[r].sequence_id == s.id for r in self._waiting if r in ws.runs)}

    def _run_mine_is(self, seq_id: str) -> bool:
        r = self._b.ws.runs.get(self._run_id)
        return r is not None and r.sequence_id == seq_id and self._queue is not None

    info = Property("QVariant", _info, notify=changed)

    # ---- 左：実行の履歴 ----

    def _history(self) -> list:
        b, ws = self._b, self._b.ws
        now = datetime.now()
        q = b._search.get("history", "") if isinstance(b._search, dict) else ""
        out = []
        for r in sorted(ws.runs.values(), key=lambda r: r.started_at, reverse=True):
            calcs = [ws.calcs[i] for i in r.batch_ids if i in ws.calcs]
            if not calcs:
                continue
            dt = _parse_dt(r.started_at) or now
            states = []
            batches = []
            for c in calcs:
                st = c.state
                if r.id == self._run_id and self._queue is not None and self._queue.states.get(c.id) in ("pending", "skipped"):
                    st = self._queue.states[c.id]
                if r.id in self._waiting:
                    st = "pending"
                states.append(st)
                rdir = os.path.normcase(str(Path(c.result_dir).absolute())) if c.result_dir else ""
                batches.append({"id": c.id, "title": b._calc_title(c), "state": st,
                                "stateLabel": i18n.t(BATCH_STATE[st]) if st in BATCH_STATE else st, "resultId": rdir if rdir in b._results else ""})
            live = r.id == self._run_id and self._queue is not None
            state = "queued" if r.id in self._waiting else ("running" if live else r.state)
            n, done = len(calcs), sum(s == "done" for s in states)
            failed = sum(s == "failed" for s in states)
            progress = ""
            if state == "running":
                text = i18n.t("sequence.history.running", cur=min(n, done + 1), n=n)
                progress = f"{min(n, done + 1)} / {n}"
            elif state == "queued":
                text = i18n.t("sequence.history.queued")
            elif failed:
                text = i18n.tn("sequence.history.failed", failed)
            elif state == "canceled":
                text = i18n.t("sequence.history.cancelled")
            else:
                text = i18n.t("sequence.history.done")
            fields = [r.title, *[x["title"] for x in batches], dt.strftime("%Y-%m-%d"), f"{dt.month}/{dt.day}"]
            if q.strip() and not all(any(t.lower() in f.lower() for f in fields) for t in q.split()):
                continue
            prog = 0.0
            if live:
                ions = sum(c.n_ions for c in calcs)
                done_ions = sum(c.n_ions for c in calcs if c.state == "done") + int(b._run.progress * sum(
                    c.n_ions for c in calcs if c.state == "running"))
                prog = done_ions / ions if ions else 0.0
            out.append({"id": r.id, "title": r.title, "group": date_group(dt, now),
                        "time": _hm(dt) if dt.date() == now.date() else f"{dt.month}/{dt.day}",
                        "count": n, "state": state, "stateText": text, "progressText": progress, "danger": failed > 0,
                        "progress": prog, "remainingMin": b._run.remainingMin if live else -1,
                        "batches": batches, "sequenceId": r.sequence_id})
        return out

    history = Property("QVariantList", _history, notify=changed)

    def _loose(self) -> list:
        """どの実行のバッチにもつながっていない結果（フォルダから読み込んだ・前の版の出力）。"""
        b, ws = self._b, self._b.ws
        linked = set()
        for c in ws.calcs.values():
            if c.result_dir:
                linked.add(os.path.normcase(str(Path(c.result_dir).absolute())))
                rd = Path(c.result_dir)
                if rd.name == "combined" and rd.parent.is_dir():   # ディグレーダー：種類ごとの結果は合成の画面から見る
                    linked.update(os.path.normcase(str(x.absolute())) for x in rd.parent.glob("type_*"))
        q = b._search.get("history", "")
        out = []
        for i in range(b.results.rowCount()):
            r = b.results.row(i)
            if r["id"] in linked:
                continue
            if q.strip() and not all(any(t.lower() in str(f).lower() for f in r.get("_fields", [r["title"]])) for t in q.split()):
                continue
            out.append({"id": r["id"], "title": r["title"], "subtitle": r.get("subtitle", "")})
        return out

    looseResults = Property("QVariantList", _loose, notify=changed)

    @Slot(str)
    def setHistorySearch(self, text: str) -> None:
        self._b._search["history"] = text
        self.changed.emit()

    @Slot(str, result=str)
    def sequenceFromRun(self, run_id: str) -> str:
        """「この条件で新しいシーケンス」：実行したバッチの写しから、未実行のバッチを作って新しいタブへ。"""
        ws = self._b.ws
        r = ws.runs.get(run_id)
        if r is None:
            return ""
        s = _new_sequence(i18n.t("sequence.copy_title", title=r.title))
        ws.sequences[s.id] = s
        now = datetime.now()
        for cid in r.batch_ids:
            if cid in ws.calcs:
                d = duplicate_calc(ws, cid, now)
                s.place(d.id)
        self._ui().setdefault("setupTabs", []).append(s.id)
        self._ui()["currentSeq"] = s.id
        self._b._save()
        self._b._refresh()
        self.changed.emit()
        self._b._notify_ok(i18n.t("sequence.created", title=s.title), "success")
        return s.id

    # ---- すべて実行 ----

    @Slot(result=str)
    def estimateAll(self) -> str:
        s = self.current()
        if s is None:
            return ""
        ids = self._plain([i for i in s.order() if i in self._b.ws.calcs
                           and self._b.ws.calcs[i].state in ("draft", "failed", "cancelled")])
        if not ids:
            msg = i18n.t("sequence.err.nothing_to_estimate")
            self._b._notify(msg, "danger")
            return msg
        return self._b._run.estimate(ids)

    @Slot(result=str)
    def runAll(self) -> str:
        """いまのタブのシーケンスを上から順に実行する。別の実行が走っていれば、そのあとに待つ。"""
        b, ws = self._b, self._b.ws
        s = self.current()
        if s is None:
            return ""
        if s.unplaced and not s.order():
            msg = i18n.t("sequence.err.not_in_order")
            b._notify(msg, "danger")
            return msg
        ids = [i for i in s.order() if i in ws.calcs and ws.calcs[i].state in ("draft", "failed", "cancelled")]
        return self._enqueue(s, ids)

    @Slot("QVariantList", result=str)
    def runBatches(self, calc_ids: list) -> str:
        """3 計算の「実行」：選んだバッチだけを、シーケンスに足してから実行する（履歴に 1 行残る）。
        未見積もりなら先に見積もる。ほかの未実行のバッチは走らせない。"""
        ws = self._b.ws
        s = self.current()
        if s is None:
            return ""
        want = [str(i) for i in calc_ids if str(i) in ws.calcs]
        # このタブの未配置か、どのシーケンスにも無いものだけ並びに足す（ほかのタブのバッチは、そのタブから黙って移さない）
        self.addToSequence([i for i in want if s.group_of(i) is None and sequence_of(ws, i) in (None, s)])
        order = s.order()
        ids = sorted((i for i in want if ws.calcs[i].state in ("draft", "failed", "cancelled")),
                     key=lambda i: order.index(i) if i in order else len(order))
        return self._enqueue(s, ids)

    def _enqueue(self, s, ids: list) -> str:
        b, ws = self._b, self._b.ws
        if not ids:
            msg = i18n.t("sequence.err.nothing_to_run")
            b._notify(msg, "danger")
            return msg
        if self._run_mine_is(s.id) or any(ws.runs[r].sequence_id == s.id for r in self._waiting if r in ws.runs):
            msg = i18n.t("sequence.err.already_running")
            b._notify(msg, "danger")
            return msg
        r = new_run(s.title, ids, s.id)
        r.state = "queued"
        ws.runs[r.id] = r
        self._waiting.append(r.id)
        b._save()
        if self._queue is None and b._run.state == "idle" and not b._degraders.busy():
            self._start_next_run(interactive=True)
        else:
            b._notify_ok(i18n.t("sequence.queued_after", title=s.title), "info")
        self.changed.emit()
        return ""

    def _start_next_run(self, interactive: bool = False) -> None:
        b, ws = self._b, self._b.ws
        while self._waiting:
            rid = self._waiting.pop(0)
            r = ws.runs.get(rid)
            if r is None:
                continue
            s = ws.sequences.get(r.sequence_id)
            runnable = {i for i in r.batch_ids if i in ws.calcs and ws.calcs[i].state in ("draft", "failed", "cancelled")}
            if s is not None:
                q = SequenceQueue.from_sequence(s, runnable)
                inq = {x for x, _, _ in q.items}
                rest = [(i, "", "continue") for i in r.batch_ids if i in runnable and i not in inq]   # 並びの外のバッチ（ほかのタブ・未配置）も落とさない
                if rest:
                    q = SequenceQueue(q.items + rest)
            else:
                q = SequenceQueue([(i, "", "continue") for i in r.batch_ids if i in runnable])
            if not q.items:
                r.state = "canceled"
                continue
            r.batch_ids = [x for x, _, _ in q.items]
            self._queue, self._run_id = q, rid
            r.state = "running"
            r.started_at = datetime.now().isoformat(timespec="seconds")
            b._save()
            # 未見積もりがあれば、先に試し撃ち（試走）をしてから始める（ディグレーダー付きは試し撃ちしない）
            plain = self._plain(r.batch_ids)
            if plain and any(v is None for v in self._seconds(plain).values()):
                self._pending_start, self._pending_interactive = True, interactive
                b._notify(i18n.t("sequence.est_first"), "info")
                if b._run._estimate(plain, False):
                    self._pending_start = False
                    self._step()
            else:
                self._step()
            self.changed.emit()
            return
        self.changed.emit()

    def _on_estimated(self, _est) -> None:
        if self._pending_start:
            self._pending_start = False
            self._step()

    def _on_estimate_failed(self) -> None:
        if self._pending_start:
            self._pending_start = False
            if self._queue is not None:
                self._queue.cancel()
            self._end_run("canceled", code_msg("seq.estimate_cancelled"))

    def _step(self) -> None:
        """キューの次のバッチを走らせる。無ければ実行を終える。"""
        b = self._b
        q = self._queue
        if q is None:
            return
        while True:
            cid = q.next()
            if cid is None:
                break
            if self._is_deg(cid):        # ディグレーダー付き：種類ごとのジョブと合成は backend.degraders（R34）
                b._degraders.quiet = True
                msg = b._degraders.start(cid)
                if not msg:
                    self.changed.emit()
                    return
                b._degraders.quiet = False
            else:
                b._run.quiet = True
                msg = b._run._start([cid], False)
                if not msg:
                    self.changed.emit()
                    return
                b._run.quiet = False
            c = b.ws.calcs.get(cid)
            if c is not None and c.state not in ("draft", "failed", "cancelled"):
                q.mark(cid, "skipped")
                continue
            q.mark(cid, "failed")
            if c is not None:
                c.error = saved_value(msg)      # 画面の文（今の言語）でなくコード。旧い欄は日本語で残る
            b._notify(i18n.t("sequence.err.start_failed", msg=msg), "danger")
            if not q.remaining():
                break
        self._end_run(None)

    def _on_batch_finished(self, counts: dict) -> None:
        q = self._queue
        if q is None or q.current is None:
            self._start_waiting_if_idle()       # シーケンスの外で直接走らせた計算が終わった：待っていた実行を始める
            return
        b = self._b
        b._run.quiet = False
        c = b.ws.calcs.get(q.current)
        state = c.state if c is not None and c.state in ("done", "failed", "cancelled") else (
            "cancelled" if counts.get("cancelled") else "failed" if counts.get("failed") else "done")
        q.mark(q.current, state)
        if state == "cancelled":
            self._end_run("canceled")
            return
        self._step()

    def _on_degrader_finished(self, res: dict) -> None:
        """ディグレーダーのバッチが終わった：ふつうのバッチと同じ道（_on_batch_finished）へ。"""
        q = self._queue
        if q is None or q.current is None or res.get("calcId") != q.current:
            self._start_waiting_if_idle()
            return
        self._b._degraders.quiet = False
        st = res.get("state")
        self._on_batch_finished({"done": int(st == "done"), "failed": int(st == "failed"),
                                 "cancelled": int(st == "cancelled")})

    def _start_waiting_if_idle(self) -> None:
        b = self._b
        if self._queue is None and self._waiting and b._run.state == "idle" and not b._degraders.busy():
            self._start_next_run()

    def _end_run(self, state: str | None, reason: str | dict = "") -> None:
        b, ws = self._b, self._b.ws
        q, rid = self._queue, self._run_id
        self._queue, self._run_id = None, ""
        b._run.quiet = False
        b._degraders.quiet = False
        r = ws.runs.get(rid)
        if r is not None and q is not None:
            sts = [q.states.get(i, ws.calcs[i].state if i in ws.calcs else "done") for i in r.batch_ids]
            failed = sum(s == "failed" for s in sts)
            done = sum(s == "done" for s in sts)
            r.state = state or ("failed" if failed else ("canceled" if any(s in ("cancelled", "skipped") for s in sts)
                                                      else "done"))
            r.stopped_reason = reason or q.stopped_reason
            r.finished_at = datetime.now().isoformat(timespec="seconds")
            b._save()
            if r.state == "done":
                b._notify_ok(i18n.tn("sequence.run.done", done, title=r.title), "success", "open_result")
            elif r.state == "failed":
                b._notify(i18n.t("sequence.run.failed", title=r.title, failed=failed, done=done) +
                          (i18n.t("sequence.run.failed_reason", reason=render(r.stopped_reason)) if r.stopped_reason else ""), "danger")
            else:
                b._notify(i18n.t("sequence.run.cancelled", title=r.title, done=done), "info")
        self.changed.emit()
        if self._waiting and b._run.state == "idle" and not b._degraders.busy():
            self._start_next_run()

    @Slot(str)
    def cancelRun(self, run_id: str) -> None:
        """待ちの実行を取り消す、または走っている実行を止める（いまのバッチを中止し、残りは中止）。"""
        b, ws = self._b, self._b.ws
        if run_id in self._waiting:
            self._waiting.remove(run_id)
            r = ws.runs.get(run_id)
            if r is not None:
                r.state = "canceled"
                r.finished_at = datetime.now().isoformat(timespec="seconds")
            b._save()
            self.changed.emit()
            return
        if run_id == self._run_id and self._queue is not None:
            self._queue.cancel()
            if b._run.state != "idle":
                b._run.cancel()
            elif b._degraders.busy():
                b._degraders.cancel_runner()   # 終わると runFinished（cancelled）→ _on_degrader_finished で閉じる
            else:
                self._end_run("canceled")

    def cancel_current(self) -> None:
        """ステータスバーの「中止」：走っている実行ぜんぶ（キューの残りも）。"""
        if self._queue is not None:
            self._queue.cancel()
        self._drop_waiting()

    def _drop_waiting(self) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        for rid in self._waiting:
            r = self._b.ws.runs.get(rid)
            if r is not None:
                r.state, r.finished_at = "canceled", now
        self._waiting.clear()
        self._b._save()
        self.changed.emit()

    def shutdown(self) -> None:
        if self._queue is not None:
            self._queue.cancel()
        self._drop_waiting()

    # ---- 3 計算：計算の設定 ----

    @Slot(result="QVariantList")
    def calcPresets(self) -> list:
        return [{**p, "name": i18n.t(f"sequence.preset.{p['id']}.name"),
                 "detail": i18n.t(f"sequence.preset.{p['id']}.detail") if p["detail"] else ""} for p in CALC_PRESETS]

    @Slot(str, "QVariantList", result=str)
    def applyPreset(self, preset_id: str, calc_ids: list) -> str:
        p = next((x for x in CALC_PRESETS if x["id"] == preset_id), None)
        if p is None or not calc_ids:
            return ""
        b = self._b
        msg = b.edit("calc", list(calc_ids), "calc", p["calc"])
        if not msg:
            msg = b.edit("calc", list(calc_ids), "n_ions", p["n_ions"])
        return msg


