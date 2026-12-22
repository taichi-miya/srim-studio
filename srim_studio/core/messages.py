"""作業ファイルに保存するアプリ自身の文（止めた理由・失敗）の決まり文句（Qt 非依存）。

メモリの中は {"code": str, "params": dict}（言語に依らない）か文字列（旧データ・例外の文・TRIM の出した文）。
workspace.json には、旧い版 0.1.4 も同じ文を出せるように旧い欄（error・stopped_reason）へ日本語の文（render）を、
新しい欄（error_msg・stopped_msg。旧い版は読み飛ばす）へコードを書く（to_saved）。読むときは新しい欄を優先する（from_saved）。
"""
from __future__ import annotations

import os

from srim_studio import i18n

Msg = dict

def msg(code: str, /, **params) -> Msg:
    return {"code": code, "params": params}


def render(value: str | dict | None, lang: str | None = None) -> str:
    """画面・出力に出す文。文字列（旧データ・例外の文）はそのまま、dict はコードから作る（辞書の saved.<コード>）。

    lang を渡すとその言語で、None は今の言語で出す。
    """
    if value is None:
        return ""
    if isinstance(value, dict):
        code = str(value.get("code", ""))
        lang = lang or i18n.current()
        if code == "_join":
            p = value.get("params") or {}
            return str(p.get("sep", "\n")).join(render(i, lang) if isinstance(i, dict) else str(i) for i in p.get("items", []))
        key = f"saved.{code}"
        if key not in i18n.catalog("ja") and code in i18n.catalog("ja"):
            key = code                      # 画面の文の辞書のキーをそのままコードにしたもの（CodedStr）
        if key not in i18n.catalog(lang) and key not in i18n.catalog("ja"):
            return code
        p = value.get("params") or {}
        try:
            if isinstance(i18n.catalog("ja").get(key), dict) or ("n" in p and isinstance(i18n.catalog(lang).get(key), dict)):   # ja は単複の区別が無く文字列のこともある
                params = {k: render(v, lang) if isinstance(v, dict) else v for k, v in p.items() if k != "n"}
                return i18n.tn_in(lang, key, p.get("n", 0), **params)
            params = {k: render(v, lang) if isinstance(v, dict) else v for k, v in p.items()}   # 入れ子の文（理由など）も同じ言語で
            try:
                return i18n.t_in(lang, key, **params)
            except (KeyError, IndexError, ValueError):
                return i18n.t_in(lang, key)
        except TypeError:        # 保存データの差し込みが足りない（n が無いなど）：表示は落とさず、日本語の文かコードにする
            try:
                return i18n.t_in("ja", key, **{k: render(v, "ja") if isinstance(v, dict) else v for k, v in p.items()})
            except Exception:
                return code
    return str(value)


class CodedStr(str):
    """画面に出す文（今の言語）で、同じ文のコードを .coded に持つ。計算の失敗として保存するとき（c.error）にコードを取り出す。"""
    coded: Msg


def _param(v):
    if isinstance(v, CodedStr):
        return v.coded
    if isinstance(v, CodedError):
        return error_value(v)
    return str(v) if isinstance(v, (BaseException, os.PathLike)) else v


def coded(key: str, /, **kw) -> CodedStr:
    """i18n.t(key, **kw) と同じ文。コードは key そのもの（辞書の saved.<key> が無ければ key の辞書の文を使う）。"""
    s = CodedStr(i18n.t(key, **kw))
    s.coded = msg(key, **{k: _param(v) for k, v in kw.items()})
    return s


def coded_n(key: str, n: int, /, **kw) -> CodedStr:
    """i18n.tn の版。"""
    s = CodedStr(i18n.tn(key, n, **kw))
    s.coded = msg(key, n=n, **{k: _param(v) for k, v in kw.items()})
    return s


def coded_join(items, sep: str = "\n") -> CodedStr:
    """文を sep でつないだ文。つなぐ前の文がコードを持っていれば、全体もコードにする。"""
    items = list(items)
    s = CodedStr(sep.join(items))
    s.coded = msg("_join", sep=sep, items=[i.coded if isinstance(i, CodedStr) else str(i) for i in items])
    return s


def saved_value(v):
    """c.error などに入れる値：CodedStr ならコード、それ以外はそのまま。"""
    return v.coded if isinstance(v, CodedStr) else v


class CodedError(Exception):
    """rec.error に入りうる例外。コード（と差し込み）を運び、保存のときは日本語の文とコードに分かれる。"""

    def __init__(self, code: str | Msg, /, **params):
        """code はコード（と差し込み）か、出来上がった値（msg()・coded_join の .coded。文字列ならその文のまま）。"""
        super().__init__(code)
        self.msg: Msg = code if isinstance(code, dict) else msg(code, **{k: _param(v) for k, v in params.items()})

    def __str__(self) -> str:
        return render(self.msg)


def _known(v: Msg) -> bool:
    code = str(v.get("code", ""))
    return code == "_join" or f"saved.{code}" in i18n.catalog("ja") or code in i18n.catalog("ja")


def error_value(e: BaseException) -> str | Msg:
    """rec.error・c.error に入れる値。CodedError はコード（saved.<コード> か画面の文の辞書のキー）、それ以外は例外の文。"""
    if isinstance(e, CodedError) and _known(e.msg):
        return e.msg
    return str(e)      # コードでない例外・辞書に無いコード（文そのものを渡した MergeError など）は文のまま


def coded_error(e: BaseException) -> str:
    """例外の文（今の言語）。コードを持つ例外なら、保存できるコードつきの文（CodedStr）にする
    （画面へ返す文を c.error にも入れる所で使う）。"""
    v = error_value(e)
    if not isinstance(v, dict):
        return v
    s = CodedStr(str(e))
    s.coded = v
    return s


def to_saved(value):
    """保存の形 (旧い欄の値, 新しい欄の値)。コードは旧い欄に日本語の文（0.1.4 は日本語の版なので常に日本語）、新しい欄にコード。文字列・None はそのまま、新しい欄は None。"""
    if isinstance(value, dict):
        return render(value, lang="ja"), value
    return value, None


def from_saved(legacy, code):
    """読み込み：新しい欄のコードがあればそれ、無ければ旧い欄（文字列。この枝の途中の保存なら dict）。"""
    return code if isinstance(code, dict) else legacy
