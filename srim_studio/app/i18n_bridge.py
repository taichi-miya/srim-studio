"""QML の `i18n`：翻訳モジュールを画面から呼ぶ橋。言語は起動時に決まる（変更は再起動）。"""
from __future__ import annotations

from PySide6.QtCore import Property, QObject, Slot

from .. import i18n


def _plain(params: dict) -> dict:
    """QML の数は double で来る。整数の値は int にして "25.0" でなく "25" と出す（bool は float でないのでそのまま）。"""
    return {k: int(v) if isinstance(v, float) and v.is_integer() else v for k, v in params.items()}


class I18nBridge(QObject):
    @Slot(str, result=str)
    def t1(self, key: str) -> str:
        return i18n.t(key)

    @Slot(str, "QVariantMap", result=str)
    def t(self, key: str, params: dict) -> str:
        # 整数でない数は Python の str で出る（JS の toString と違う例：1e-7）。表示用の数は QML 側で String()/fmt() にして渡す。
        return i18n.t(key, **_plain(params))

    @Slot(str, int, "QVariantMap", result=str)
    def tn(self, key: str, n: int, params: dict) -> str:
        return i18n.tn(key, n, **_plain(params))

    @Property(str, constant=True)
    def lang(self) -> str:
        return self._lang

    @Property(bool, constant=True)
    def choiceOpen(self) -> bool:
        return self._choice_open

    @Property("QVariantList", constant=True)
    def languageNames(self) -> list:
        return i18n.offered_names()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._lang = i18n.current()
        self._choice_open = i18n.choice_open()


def attach(engine) -> I18nBridge:
    """engine に QML の `i18n` をつなぐ（engine が持ち続ける）。部品だけを読む見本・テスト用の engine にも使う。"""
    bridge = I18nBridge(engine)
    engine._i18n = bridge
    engine.rootContext().setContextProperty("i18n", bridge)
    return bridge
