"""保存された出典の文字列を画面に出す形にする（保存の形と日本語の表示の形は core/sources.py。2 冊目で t() に替える）。"""
from __future__ import annotations

from srim_studio.core.sources import MANUAL_JA, display_ja

__all__ = ["MANUAL_JA", "source_display"]


def source_display(source: str | None) -> str:
    """画面の出典の表示（core の display_ja と同じ 1 つの実装）。出典なし "" は "" のまま（画面は「出典なし」）。"""
    return display_ja(source)
