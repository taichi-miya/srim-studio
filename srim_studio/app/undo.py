"""元に戻す／やり直す。変更は SnapshotCommand 1 種類（作る・消す・編集・複製・掃引はすべてこれ）。"""
from __future__ import annotations

from typing import Callable


class SnapshotCommand:
    """changes: (kind, id, before, after)。before/after は Workspace.get_raw の写し（None は存在しない）。"""

    def __init__(self, ws, changes: list[tuple[str, str, dict | None, dict | None]], text: str,
                 on_apply: Callable[[], None] | None = None):
        self.ws, self.changes, self.text, self.on_apply = ws, list(changes), text, on_apply

    def redo(self) -> None:
        for kind, id_, _before, after in self.changes:
            self.ws.put_raw(kind, id_, after)
        self._done()

    def undo(self) -> None:
        for kind, id_, before, _after in reversed(self.changes):
            self.ws.put_raw(kind, id_, before)
        self._done()

    def _done(self) -> None:
        if self.on_apply:
            self.on_apply()


class UndoStack:
    LIMIT = 200

    def __init__(self):
        self._undo: list[SnapshotCommand] = []
        self._redo: list[SnapshotCommand] = []

    def push(self, cmd: SnapshotCommand) -> None:
        self._undo.append(cmd)
        del self._undo[:-self.LIMIT]
        self._redo.clear()

    def clear(self) -> None:
        self._undo.clear()
        self._redo.clear()

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    @property
    def undo_text(self) -> str:
        return self._undo[-1].text if self._undo else ""

    @property
    def redo_text(self) -> str:
        return self._redo[-1].text if self._redo else ""

    def undo(self) -> str:
        if not self._undo:
            return ""
        cmd = self._undo.pop()
        self._redo.append(cmd)   # 先に移す：undo() の中の通知で can_redo を読まれても正しい
        cmd.undo()
        return cmd.text

    def redo(self) -> str:
        if not self._redo:
            return ""
        cmd = self._redo.pop()
        self._undo.append(cmd)
        cmd.redo()
        return cmd.text
