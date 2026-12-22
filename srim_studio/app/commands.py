"""Ctrl+K のコマンド：登録・条件・絞り込み・グループ分け。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from srim_studio import i18n
from srim_studio.core.workspace import matches


@dataclass(frozen=True)
class Command:
    id: str
    text: str
    group: str            # "selection" | "calc" | "create" | "result" | "nav" | "view" | "settings"
    keys: tuple[str, ...] = ()
    danger: bool = False
    confirm: bool = False
    hint: str = ""


GROUP_TITLE_KEYS = {g: f"commands.group.{g}" for g in ("calc", "create", "result", "nav", "view", "settings", "recent", "found")}
EMPTY_ORDER = ("selection", "calc", "recent", "view")   # 何も打たないときに出すグループ（この順）


def _item(c: Command, text: str) -> dict:
    return {"id": c.id, "text": text, "keys": list(c.keys), "hint": c.hint, "danger": c.danger,
            "confirm": c.confirm}


class CommandRegistry:
    def __init__(self):
        self._cmds: list[tuple[Command, Callable, Callable, Callable | None]] = []

    def register(self, cmd: Command, when: Callable[[object], bool], run: Callable[[], str],
                 label: Callable[[object], str] | None = None) -> None:
        """label: 名前が選択によって変わるコマンドの表示文（無ければ cmd.text）。"""
        self._cmds = [t for t in self._cmds if t[0].id != cmd.id]
        self._cmds.append((cmd, when, run, label))

    def run(self, ctx, command_id: str) -> str:
        t = next((t for t in self._cmds if t[0].id == command_id), None)
        if t is None:
            return i18n.t("commands.unavailable")
        if not t[1](ctx):
            return i18n.t("commands.not_now")
        return t[2]() or ""

    def available(self, ctx, query: str, *, selection_title: str = "",
                  extra: dict[str, list[dict]] | None = None) -> list[dict]:
        """extra: {"recent": [項目], "found": [項目]}（名前で開く・最近。オブジェクトに依存するので呼び出し側が作る）。"""
        extra = extra or {}
        live = [(c, label(ctx) if label else c.text) for c, when, _run, label in self._cmds if when(ctx)]
        q = (query or "").strip()
        if q:
            items = [_item(c, text) for c, text in live if matches([text, c.hint], q)]
            items += extra.get("found", [])
            return [{"title": i18n.t(GROUP_TITLE_KEYS["found"]), "items": items}] if items else []
        out = []
        for g in EMPTY_ORDER:
            if g == "recent":
                items = extra.get("recent", [])
            else:
                items = [_item(c, text) for c, text in live if c.group == g]
            if items:
                out.append({"title": selection_title if g == "selection" else i18n.t(GROUP_TITLE_KEYS[g]), "items": items})
        return out
