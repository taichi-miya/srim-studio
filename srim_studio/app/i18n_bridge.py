"""QML の `i18n`：翻訳モジュールを画面から呼ぶ橋。言語は起動時に決まる（変更は再起動）。"""
from __future__ import annotations

from PySide6.QtCore import Property, QObject, Slot

from .. import i18n


class I18nBridge(QObject):
    @Slot(str, result=str)
    def t1(self, key: str) -> str:
        return i18n.t(key)

    @Slot(str, "QVariantMap", result=str)
    def t(self, key: str, params: dict) -> str:
        return i18n.t(key, **params)

    @Slot(str, int, "QVariantMap", result=str)
    def tn(self, key: str, n: int, params: dict) -> str:
        return i18n.tn(key, n, **params)

    @Property(str, constant=True)
    def lang(self) -> str:
        return self._lang

    @Property(bool, constant=True)
    def choiceOpen(self) -> bool:
        return self._choice_open

    @Property("QVariantList", constant=True)
    def languageNames(self) -> list:
        return [{"code": c, "name": i18n.LANGUAGE_NAMES[c]} for c in i18n.LANGUAGES]

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._lang = i18n.current()
        self._choice_open = i18n.choice_open()
