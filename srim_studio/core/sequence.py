"""シーケンス（バッチの並びとグループ）・実行の記録・順に 1 バッチずつ流すキュー。Qt には依存しない。

バッチは workspace の CalcObj（材料 × ビーム × 計算の設定 ＋ 並列数）。ここではその id だけを扱う。
"""
from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from srim_studio import i18n
from .messages import from_saved, msg as code_msg, to_saved

ON_FAILURE = ("continue", "stop")
RUN_STATES = ("queued", "running", "done", "failed", "canceled")
FINAL_BATCH = ("done", "failed", "cancelled", "skipped")


def _id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


@dataclass
class Group:
    id: str
    title: str
    batch_ids: list[str] = field(default_factory=list)
    on_failure: str = "continue"
    collapsed: bool = False


@dataclass
class Sequence:
    id: str
    title: str
    groups: list[Group] = field(default_factory=list)
    unplaced: list[str] = field(default_factory=list)
    created_at: str = ""
    tag: str = ""       # 役割の印（"migrated" = 旧い計算を移したシーケンス）。題の文には頼らない

    # ---- 読む ----

    def order(self) -> list[str]:
        """並び順（グループの順 → グループの中の順）。未配置は含まない。"""
        return [b for g in self.groups for b in g.batch_ids]

    def all_ids(self) -> list[str]:
        return self.order() + list(self.unplaced)

    def group_of(self, batch_id: str) -> Group | None:
        return next((g for g in self.groups if batch_id in g.batch_ids), None)

    def group(self, group_id: str) -> Group | None:
        return next((g for g in self.groups if g.id == group_id), None)

    def __contains__(self, batch_id: str) -> bool:
        return batch_id in self.unplaced or self.group_of(batch_id) is not None

    # ---- 変える ----

    def add_group(self, title: str = "") -> Group:
        g = Group(_id("g"), title or i18n.t("run.sequence.group", n=len(self.groups) + 1))
        self.groups.append(g)
        return g

    def add_unplaced(self, batch_id: str) -> None:
        if batch_id not in self:
            self.unplaced.append(batch_id)

    def place(self, batch_id: str, group_id: str | None = None, index: int | None = None) -> None:
        """バッチを並びに入れる（未配置からでも、別の位置からでも）。グループの指定が無ければ最後のグループの末尾。"""
        self.detach(batch_id)
        g = self.group(group_id) if group_id else (self.groups[-1] if self.groups else None)
        if g is None:
            g = self.add_group()
        if index is None or not 0 <= index <= len(g.batch_ids):
            g.batch_ids.append(batch_id)
        else:
            g.batch_ids.insert(index, batch_id)

    def detach(self, batch_id: str) -> None:
        """並びからも未配置からも外す（バッチ自体は消さない）。"""
        if batch_id in self.unplaced:
            self.unplaced.remove(batch_id)
        g = self.group_of(batch_id)
        if g is not None:
            g.batch_ids.remove(batch_id)

    def remove(self, batch_id: str) -> None:
        self.detach(batch_id)

    def move(self, batch_id: str, delta: int) -> bool:
        """並びの中で delta（±1）動かす。グループの端を越えると隣のグループへ移る。動いたら True。"""
        g = self.group_of(batch_id)
        if g is None or delta == 0:
            return False
        step = 1 if delta > 0 else -1
        moved = False
        for _ in range(abs(delta)):
            g = self.group_of(batch_id)
            gi, i = self.groups.index(g), g.batch_ids.index(batch_id)
            j = i + step
            if 0 <= j < len(g.batch_ids):
                g.batch_ids[i], g.batch_ids[j] = g.batch_ids[j], g.batch_ids[i]
            else:
                ng = gi + step
                if not 0 <= ng < len(self.groups):
                    break
                g.batch_ids.remove(batch_id)
                target = self.groups[ng].batch_ids
                if step > 0:
                    target.insert(0, batch_id)
                else:
                    target.append(batch_id)
            moved = True
        return moved

    def move_group(self, group_id: str, delta: int) -> bool:
        g = self.group(group_id)
        if g is None:
            return False
        i = self.groups.index(g)
        j = max(0, min(len(self.groups) - 1, i + delta))
        if i == j:
            return False
        self.groups.insert(j, self.groups.pop(i))
        return True

    def group_batches(self, batch_ids: list[str], title: str = "") -> Group | None:
        """選んだバッチを新しいグループにまとめる（Ctrl+G）。グループは最初のバッチがあった位置に入る。"""
        ids = [b for b in self.order() if b in set(batch_ids)] + [b for b in batch_ids if b in self.unplaced]
        if not ids:
            return None
        first = self.group_of(ids[0])
        at = self.groups.index(first) + 1 if first is not None else len(self.groups)
        if first is not None and first.batch_ids.index(ids[0]) == 0:
            at -= 1
        for b in ids:
            self.detach(b)
        g = Group(_id("g"), title or i18n.t("run.sequence.group", n=len(self.groups) + 1), list(ids))
        self.groups.insert(min(at, len(self.groups)), g)
        self.drop_empty_groups()
        return g

    def drop_empty_groups(self) -> None:
        self.groups = [g for g in self.groups if g.batch_ids] or self.groups[:1]

    # ---- 保存 ----

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Sequence":
        groups = [Group(str(g["id"]), str(g.get("title", "")), [str(b) for b in g.get("batch_ids", [])],
                        g.get("on_failure", "continue") if g.get("on_failure") in ON_FAILURE else "continue",
                        bool(g.get("collapsed", False)))
                  for g in d.get("groups", [])]
        return Sequence(str(d["id"]), str(d.get("title", "")), groups, [str(b) for b in d.get("unplaced", [])],
                        str(d.get("created_at", "")), str(d.get("tag", "")))


def new_sequence(title: str, now: datetime | None = None, tag: str = "") -> Sequence:
    s = Sequence(_id("s"), title, created_at=(now or datetime.now()).isoformat(timespec="seconds"), tag=tag)
    s.add_group("")
    return s


@dataclass
class RunRecord:
    """左の履歴の 1 行：シーケンスを「すべて実行」した 1 回（またはバッチ 1 つだけの実行）。
    バッチの条件の写しは CalcObj.snapshot（実行を始めた時点）に残る。"""
    id: str
    title: str
    started_at: str
    batch_ids: list[str]
    sequence_id: str = ""
    finished_at: str = ""
    state: str = "queued"
    stopped_reason: str | dict = ""   # メモリはコード（messages.msg）か旧データの日本語の文

    def to_dict(self) -> dict:
        """保存の形：stopped_reason は旧い版も出せる日本語の文、コードは stopped_msg（旧い版は読み飛ばす）。"""
        d = asdict(self)
        d["stopped_reason"], d["stopped_msg"] = to_saved(self.stopped_reason)
        return d

    @staticmethod
    def from_dict(d: dict) -> "RunRecord":
        st = d.get("state", "done")
        return RunRecord(str(d["id"]), str(d.get("title", "")), str(d.get("started_at", "")),
                         [str(b) for b in d.get("batch_ids", [])], str(d.get("sequence_id", "")),
                         str(d.get("finished_at", "")), st if st in RUN_STATES else "done",
                         _stopped_from(d.get("stopped_reason"), d.get("stopped_msg")))


def _stopped_from(legacy, code) -> str | dict:
    v = from_saved(legacy, code)
    return v if isinstance(v, dict) else str(v or "")


def new_run(title: str, batch_ids: list[str], sequence_id: str = "", now: datetime | None = None) -> RunRecord:
    return RunRecord(_id("r"), title, (now or datetime.now()).isoformat(timespec="seconds"), list(batch_ids),
                     sequence_id)


def run_state(batch_states: list[str], queued: bool = False) -> str:
    """バッチの状態（CalcObj.state）から、実行 1 回の状態。"""
    if queued:
        return "queued"
    if any(s == "running" for s in batch_states):
        return "running"
    if any(s == "draft" for s in batch_states):
        return "running" if any(s in FINAL_BATCH for s in batch_states) else "queued"
    if any(s == "failed" for s in batch_states):
        return "failed"
    if any(s == "cancelled" for s in batch_states):
        return "canceled"
    return "done"


def schedule(order: list[str], seconds: dict[str, float | None], start: datetime
             ) -> tuple[list[tuple[datetime, datetime] | None], float | None, datetime | None]:
    """並び順に 1 バッチずつ走らせたときの各バッチの開始・終了、合計の秒、終了予定。
    所要が分からないバッチは None（その後ろも時刻は決まらない＝None）。合計も None。"""
    out: list[tuple[datetime, datetime] | None] = []
    t, known = start, True
    total = 0.0
    for b in order:
        s = seconds.get(b)
        if s is None or not known:
            known = False
            out.append(None)
            continue
        end = t + timedelta(seconds=float(s))
        out.append((t, end))
        total += float(s)
        t = end
    return out, (total if known else None), (t if known else None)


class SequenceQueue:
    """シーケンスを上から 1 バッチずつ流す状態機械（バッチの中は並列数の分だけ同時に走る）。
    items: (バッチ id, グループ id, 失敗したときの扱い "continue"|"stop")。"""

    def __init__(self, items: list[tuple[str, str, str]]):
        self.items = list(items)
        self.states: dict[str, str] = {b: "pending" for b, _, _ in self.items}
        self.current: str | None = None
        self.stopped_reason: str | dict = ""

    @staticmethod
    def from_sequence(seq: Sequence, runnable: set[str] | None = None) -> "SequenceQueue":
        return SequenceQueue([(b, g.id, g.on_failure) for g in seq.groups for b in g.batch_ids
                              if runnable is None or b in runnable])

    @property
    def done(self) -> bool:
        return self.current is None and all(s != "pending" for s in self.states.values())

    def next(self) -> str | None:
        """次に走らせるバッチ（走らせ始めたことにする）。無ければ None。"""
        if self.current is not None:
            return None
        for b, _, _ in self.items:
            if self.states[b] == "pending":
                self.states[b] = "running"
                self.current = b
                return b
        return None

    def mark(self, batch_id: str, state: str) -> None:
        """いま走っているバッチが終わった（done / failed / cancelled）。止める決まりなら残りを飛ばす。"""
        if batch_id not in self.states:
            return
        self.states[batch_id] = state
        if self.current == batch_id:
            self.current = None
        if state == "failed":
            pol = next(p for b, _, p in self.items if b == batch_id)
            if pol == "stop":
                self.stopped_reason = code_msg("seq.stopped_after_failure")
                self._skip_rest("skipped")
        elif state == "cancelled":
            self._skip_rest("cancelled")

    def cancel(self) -> None:
        self._skip_rest("cancelled")

    def _skip_rest(self, state: str) -> None:
        for b in self.states:
            if self.states[b] == "pending":
                self.states[b] = state

    def remaining(self) -> list[str]:
        return [b for b, _, _ in self.items if self.states[b] in ("pending", "running")]

    def counts(self) -> dict[str, int]:
        out = {k: 0 for k in ("pending", "running", "done", "failed", "cancelled", "skipped")}
        for s in self.states.values():
            out[s] = out.get(s, 0) + 1
        return out
