"""一覧の行モデル（QML の ListView が使う）。"""
from __future__ import annotations

from PySide6.QtCore import Property, QAbstractListModel, QModelIndex, Qt, Signal, Slot

ROLE_NAMES = ["id", "kind", "title", "subtitle", "trailing", "trailingUnit", "subtrailing", "subtrailingAccent",
              "group", "state", "selected", "titleIsFormula", "pickable", "thumb", "detail", "stateCode"]
_FIRST = int(Qt.ItemDataRole.UserRole) + 1
ROLES = {_FIRST + i: n.encode() for i, n in enumerate(ROLE_NAMES)}
_ROLE_OF = {n: _FIRST + i for i, n in enumerate(ROLE_NAMES)}
_DEFAULTS = {"subtrailingAccent": False, "selected": False, "titleIsFormula": True, "pickable": False, "thumb": {},
             "detail": ""}


class ObjectListModel(QAbstractListModel):
    countChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows: list[dict] = []

    def roleNames(self):
        return dict(ROLES)

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index, role=int(Qt.ItemDataRole.DisplayRole)):
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        name = ROLES.get(role)
        if name is None:
            return None
        key = name.decode()
        return self._rows[index.row()].get(key, _DEFAULTS.get(key, ""))

    def set_rows(self, rows: list[dict]) -> None:
        old = len(self._rows)
        self.beginResetModel()
        self._rows = [dict(r) for r in rows]
        self.endResetModel()
        if old != len(self._rows):
            self.countChanged.emit()

    def set_selection(self, ids) -> None:
        ids = set(ids)
        for i, r in enumerate(self._rows):
            sel = r.get("id") in ids
            if bool(r.get("selected")) != sel:
                r["selected"] = sel
                ix = self.index(i)
                self.dataChanged.emit(ix, ix, [_ROLE_OF["selected"]])

    def ids(self) -> list[str]:
        return [r.get("id", "") for r in self._rows]

    def row(self, i: int) -> dict:
        return dict(self._rows[i])

    count = Property(int, lambda self: len(self._rows), notify=countChanged)

    @Slot(str, str, result=int)
    def countWhere(self, role: str, value: str) -> int:
        return sum(1 for r in self._rows if str(r.get(role, "")) == value)
