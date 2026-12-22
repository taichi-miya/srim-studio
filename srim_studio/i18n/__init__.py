"""翻訳の仕組み。キー方式の JSON 辞書（ja が正、en・ko・zh はその訳）。Qt には依存しない。"""
from __future__ import annotations

import json
import locale
import os
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

LANGUAGES: tuple[str, ...] = ("ja", "en", "ko", "zh")
LANGUAGE_NAMES: dict[str, str] = {"ja": "日本語", "en": "English", "ko": "한국어", "zh": "简体中文"}   # 各言語で書いた名前。訳さない
_WINDOWS_LANGID = {0x11: "ja", 0x12: "ko", 0x04: "zh"}     # 主言語 ID。ほかは en

# 言語の選択（初回の窓・設定の欄・コマンド）を出すか。False なら隠して日本語で開く（0.2.0 で True にした）
CHOICE_OPEN = True
CHOICE_ENV = "SRIM_STUDIO_LANGUAGE_CHOICE"   # "1" で出す・"0" で隠す（開発とテスト用。CHOICE_OPEN より優先）

# 言語ごとの出し方：hidden（選ばせない）・review（名前に「確認中」を添えて選ばせる）・open。出し方を変える時に触るのはこの行だけ
RELEASE: dict[str, str] = {"ja": "open", "en": "open", "ko": "open", "zh": "open"}
RELEASE_ENV = "SRIM_STUDIO_LANGUAGES"        # "all" なら 4 言語とも open として扱う（開発・テスト・訳の確認用）。ほかの値は無視

_DEFAULT_LOCALES = Path(__file__).parent / "locales"
_LOCALES = _DEFAULT_LOCALES
_cache: dict[str, Mapping[str, object]] = {}
_lang = "ja"


def set_language(code: str) -> None:
    global _lang
    if code not in LANGUAGES:
        raise ValueError(f"未対応の言語: {code!r}")
    _lang = code


def current() -> str:
    return _lang


def choice_open() -> bool:
    """言語を選ばせるか（初回の窓・設定の欄・コマンド）。"""
    v = os.environ.get(CHOICE_ENV)
    return v == "1" if v in ("0", "1") else CHOICE_OPEN


def _release(code: str) -> str:
    return "open" if os.environ.get(RELEASE_ENV) == "all" else RELEASE[code]


def offered() -> tuple[str, ...]:
    """利用者に選ばせる言語（LANGUAGES の順）。"""
    return tuple(c for c in LANGUAGES if _release(c) != "hidden")


def usable(code: str) -> str:
    """その言語で開いてよければそのまま、"" は ""（未選択）、隠した言語は英語（英語も隠していれば日本語）。"""
    langs = offered()
    if code == "" or code in langs:
        return code
    return "en" if "en" in langs else "ja"


def offered_names() -> list[dict]:
    """選択肢に出す名前（その言語で書く）。review の言語には「確認中」を添える。"""
    return [{"code": c, "name": LANGUAGE_NAMES[c] + (f" ({t_in(c, 'common.language_review')})" if _release(c) == "review" else "")}
            for c in offered()]


def use_locales_dir(path) -> None:
    """辞書の置き場を差し替えてキャッシュを消す（テスト専用）。None で元に戻す。"""
    global _LOCALES
    _LOCALES = _DEFAULT_LOCALES if path is None else Path(path)
    _cache.clear()


def catalog(lang: str) -> Mapping[str, object]:
    """その言語の全ファイルを 1 つの平らな読み取り専用の辞書にまとめたもの（現在の言語に関係なく返す）。"""
    if lang not in LANGUAGES:
        raise ValueError(f"未対応の言語: {lang!r}")
    if lang not in _cache:
        merged: dict[str, object] = {}
        d = _LOCALES / lang
        for f in sorted(d.glob("*.json")) if d.is_dir() else []:
            data = json.loads(f.read_text(encoding="utf-8"))
            for k, v in data.items():
                if k.split(".", 1)[0] != f.stem:
                    raise ValueError(f"{lang}/{f.name}: キー {k!r} の先頭がファイル名と一致しない")
                merged[k] = v
        _cache[lang] = MappingProxyType(merged)
    return _cache[lang]


def _strict() -> bool:
    return os.environ.get("SRIM_I18N_STRICT") == "1"


def _lookup(key: str, lang: str | None = None) -> object:
    lang = lang or _lang
    v = catalog(lang).get(key)
    if v is None:
        if _strict():
            raise KeyError(f"{lang}: 辞書にキーが無い: {key}")
        v = (catalog("en").get(key) if lang not in ("ja", "en") else None) or catalog("ja").get(key)   # 無ければ en、ja の順に戻す
        if v is None:
            return key                   # ja にも無ければキー名をそのまま出す
    return v


def _pick(v: object, n: int | None) -> str:
    if isinstance(v, dict):
        if n is None:
            raise TypeError("複数形の値。tn() を使う")
        return v["one"] if n == 1 else v["other"]
    return v  # type: ignore[return-value]


def _render(key: str, template: str, n: int | None, kw: dict, always: bool, lang: str | None = None) -> str:
    """差し込む。失敗したら strict は例外、普段は ja の文で差し込み直し、それも失敗したらキー名。"""
    try:
        return template.format(**kw) if (kw or always) else template
    except (KeyError, IndexError, ValueError):
        if _strict():
            raise
    if (lang or _lang) != "ja":
        ja = catalog("ja").get(key)
        if ja is not None:
            try:
                return _pick(ja, n).format(**kw)
            except (KeyError, IndexError, ValueError, TypeError):
                pass
    return key


def t(key: str, /, **kw) -> str:
    v = _lookup(key)
    if isinstance(v, dict):
        raise TypeError(f"{key} は複数形の値。tn() を使う")
    return _render(key, v, None, kw, False)


def t_in(lang: str, key: str, /, **kw) -> str:
    """今の言語を変えずに、指定の言語で引く（保存の旧い欄に日本語を書くときなど）。"""
    v = _lookup(key, lang)
    if isinstance(v, dict):
        raise TypeError(f"{key} は複数形の値。tn() を使う")
    return _render(key, v, None, kw, False, lang)


def tn_in(lang: str, key: str, n: int, /, **kw) -> str:
    """tn の言語指定版（今の言語を変えない）。"""
    if "n" in kw:
        raise TypeError("tn_in() の差し込み名に n は使えない（個数は n として自動で入る）")
    v = _lookup(key, lang)
    return _render(key, _pick(v, n), n, {"n": n, **kw}, True, lang)


def tn(key: str, n: int, /, **kw) -> str:
    if "n" in kw:
        raise TypeError("tn() の差し込み名に n は使えない（個数は n として自動で入る）")
    v = _lookup(key)
    if v == key:                         # 辞書に無い（strict でない）
        return key
    return _render(key, _pick(v, n), n, {"n": n, **kw}, True)


def detect_system_language() -> str:
    """Windows の表示言語が日本語なら "ja"、韓国語なら "ko"、中国語（簡体・繁体）なら "zh"、それ以外は "en"。"""
    try:
        import ctypes
        lid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        return _WINDOWS_LANGID.get(lid & 0x3FF, "en")
    except Exception:
        pass
    try:
        code = locale.getlocale()[0] or ""
    except Exception:
        code = ""
    return next((c for c, name in (("ja", "japanese"), ("ko", "korean"), ("zh", "chinese"))
                 if code.lower().startswith((c, name))), "en")
