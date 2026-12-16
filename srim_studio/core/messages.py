"""作業ファイルに保存するアプリ自身の文（止めた理由・失敗）の決まり文句（Qt 非依存）。

メモリの中は {"code": str, "params": dict}（言語に依らない）か文字列（旧データ・例外の文・TRIM の出した文）。
workspace.json には、旧い版 0.1.4 も同じ文を出せるように旧い欄（error・stopped_reason）へ日本語の文（render）を、
新しい欄（error_msg・stopped_msg。旧い版は読み飛ばす）へコードを書く（to_saved）。読むときは新しい欄を優先する（from_saved）。
"""
from __future__ import annotations

Msg = dict

MESSAGES_JA = {
    "seq.stopped_after_failure": "失敗したため、残りのバッチを止めました",
    "run.status_unreadable": "実行状況を読めなくなりました",
    "run.failed": "失敗しました",
    "run.chunks_left": "終わっていないチャンクが残りました",
}


def msg(code: str, **params) -> Msg:
    return {"code": code, "params": params}


def render(value: str | dict | None) -> str:
    """画面・出力に出す文。文字列（旧データ・例外の文）はそのまま、dict はコードから作る。"""
    if value is None:
        return ""
    if isinstance(value, dict):
        code = str(value.get("code", ""))
        tmpl = MESSAGES_JA.get(code)
        if tmpl is None:
            return code
        try:
            return tmpl.format(**(value.get("params") or {}))
        except (KeyError, IndexError):
            return tmpl
    return str(value)


def to_saved(value):
    """保存の形 (旧い欄の値, 新しい欄の値)。コードは旧い欄に日本語の文、新しい欄にコード。文字列・None はそのまま、新しい欄は None。"""
    if isinstance(value, dict):
        return render(value), value
    return value, None


def from_saved(legacy, code):
    """読み込み：新しい欄のコードがあればそれ、無ければ旧い欄（文字列。この枝の途中の保存なら dict）。"""
    return code if isinstance(code, dict) else legacy
