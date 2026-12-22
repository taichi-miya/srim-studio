"""`backend.tipStore`：計算を待つ間の「照射の Tips」（同梱 ＋ 本人が貼り付けて取り込んだ分）と、取り込みの画面の窓口。

取り込みは「設定 → Tips → 貼り付けて取り込む」：貼った文を読み（preview）、確かめてから保存する（commit）。
保存先はアプリのデータフォルダ（%LOCALAPPDATA%\\SRIMStudio\\tips.json）だけで、外へは送らない。書式は core/tips.py。"""
from __future__ import annotations

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot

from srim_studio import i18n
from srim_studio.core import tips as T


class TipsController(QObject):
    changed = Signal()

    def __init__(self, backend):
        super().__init__(backend)
        self._b = backend
        self._items: list | None = None
        self.problems: list[str] = []

    def _load(self) -> list:
        if self._items is None:
            bundled, p1 = T.load_tips()
            user, p2 = T.load_user()
            self.problems = p1 + p2
            seen = {t["title"] for t in user}
            # 同じ見出しは取り込んだ分を使う（本人が直したもの）
            self._items = [{**t, "origin": "bundled"} for t in bundled if t["title"] not in seen] + \
                          [{**t, "origin": "user"} for t in user]
            for t in self._items:
                t["imageUrl"] = QUrl.fromLocalFile(t["image"]).toString() if t.get("image") else ""
        return self._items

    items = Property("QVariantList", lambda s: [dict(t) for t in s._load()], notify=changed)
    userCount = Property(int, lambda s: sum(t["origin"] == "user" for t in s._load()), notify=changed)
    bundledCount = Property(int, lambda s: sum(t["origin"] == "bundled" for t in s._load()), notify=changed)
    userPath = Property(str, lambda s: str(T.user_path()), constant=True)

    @Slot(str, result="QVariant")
    def preview(self, text: str) -> dict:
        """貼った文を読んだ結果（まだ保存しない）。同じ見出しが既にあるカードは conflict。"""
        res = T.parse_pasted(text)
        have = {t["title"] for t in self._load()}
        res["cards"] = [{**c, "conflict": c["title"] in have} for c in res["cards"]]
        res["conflicts"] = sum(c["conflict"] for c in res["cards"])
        return res

    @Slot(str, "QVariantList", result="QVariant")
    def commit(self, text: str, overwrite: list) -> dict:
        """読めたカードを取り込んで保存する。同じ見出しは overwrite（見出しの一覧）に入っているものだけ置き換える。"""
        res = T.parse_pasted(text)
        if not res["cards"]:
            return {"error": i18n.t("settings.tips.err_none"), "added": 0, "replaced": 0, "skipped": 0}
        user, _ = T.load_user()
        merged, n = T.merge_cards(user, res["cards"], {str(x) for x in overwrite})
        try:
            T.save_user(merged)
        except OSError as e:
            return {"error": i18n.t("settings.tips.err_save", reason=e.strerror or e), "added": 0, "replaced": 0, "skipped": 0}
        self._items = None
        self.changed.emit()
        msg = i18n.tn("settings.tips.imported", n["added"]) \
            + (i18n.tn("settings.tips.imported_replaced", n["replaced"]) if n["replaced"] else "") \
            + (i18n.tn("settings.tips.imported_skipped", n["skipped"]) if n["skipped"] else "")
        self._b._notify_ok(msg, "success")
        return {"error": "", **n}

    @Slot(result=str)
    def clearUser(self) -> str:
        """取り込んだ Tips をすべて消す（同梱の分は残る）。"""
        try:
            T.save_user([])
        except OSError as e:
            return i18n.t("settings.tips.err_clear", reason=e.strerror or e)
        self._items = None
        self.changed.emit()
        self._b._notify(i18n.t("settings.tips.cleared"), "info")
        return ""
