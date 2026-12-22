"""保存された出典の文字列を画面に出す形にする。保存の形（「手入力」の印と末尾「（母相 Fe の値を流用）」）は core/sources.py
で決まり、訳さない。表示の決まりは書き出すファイルと同じ core/sources.display。"""
from __future__ import annotations

from srim_studio import i18n
from srim_studio.core.sources import display

__all__ = ["manual_label", "source_display"]


def manual_label() -> str:
    """手入力の値の表示の語（保存の印そのものではない）。"""
    return i18n.t("material.source.manual")


def source_display(source: str | None) -> str:
    """画面の出典の表示（今の言語の core/sources.display）。出典なし "" は "" のまま（画面は「出典なし」）。"""
    return display(source, i18n.current())
