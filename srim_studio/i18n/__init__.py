"""翻訳の仕組み。キー方式の JSON 辞書（ja が正、en が 2 つ目）。Qt には依存しない。"""
from __future__ import annotations

import json
import locale
import os
from pathlib import Path

LANGUAGES: tuple[str, ...] = ("ja", "en")
LANGUAGE_NAMES: dict[str, str] = {"ja": "日本語", "en": "English"}   # 各言語で書いた名前。訳さない

# 英語の訳がそろうまで、言語の選択（初回の窓・設定の欄・コマンド）を隠して日本語で開く。出すときに True
CHOICE_OPEN = False
CHOICE_ENV = "SRIM_STUDIO_LANGUAGE_CHOICE"   # "1" で出す・"0" で隠す（開発とテスト用。CHOICE_OPEN より優先）

_LOCALES = Path(__file__).parent / "locales"
_cache: dict[str, dict[str, object]] = {}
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


def catalog(lang: str) -> dict[str, object]:
    """その言語の全ファイルを 1 つの平らな辞書にまとめたもの（現在の言語に関係なく返す）。"""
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
        _cache[lang] = merged
    return _cache[lang]


def _lookup(key: str) -> object:
    v = catalog(_lang).get(key)
    if v is None:
        if os.environ.get("SRIM_I18N_STRICT") == "1":
            raise KeyError(f"{_lang}: 辞書にキーが無い: {key}")
        v = catalog("ja").get(key)      # 無ければ ja に戻す
        if v is None:
            return key                   # ja にも無ければキー名をそのまま出す
    return v


def t(key: str, **kw) -> str:
    v = _lookup(key)
    if isinstance(v, dict):
        raise TypeError(f"{key} は複数形の値。tn() を使う")
    return v.format(**kw) if kw else v


def tn(key: str, n: int, **kw) -> str:
    v = _lookup(key)
    if isinstance(v, dict):
        v = v["one"] if n == 1 else v["other"]
    return v.format(n=n, **kw)


def detect_system_language() -> str:
    """Windows の表示言語が日本語なら "ja"、それ以外は "en"。"""
    try:
        import ctypes
        lid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        return "ja" if (lid & 0x3FF) == 0x11 else "en"
    except Exception:
        pass
    try:
        code = locale.getlocale()[0] or ""
    except Exception:
        code = ""
    return "ja" if code.lower().startswith("ja") else "en"
