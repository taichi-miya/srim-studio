"""ja・en 以外の訳（韓国語・中国語）の検査。中身は scripts/i18n_check.py。"""
import importlib.util
import json
from pathlib import Path

import pytest

from srim_studio import i18n

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("i18n_check", ROOT / "scripts" / "i18n_check.py")
chk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(chk)
EXTRA = [c for c in i18n.LANGUAGES if c not in ("ja", "en")]


@pytest.mark.parametrize("lang", EXTRA)
def test_translation_is_complete_and_follows_glossary(lang):
    bad = list(chk.problems(lang))
    assert not bad, "\n".join(f"{k}: {m}" for k, m in bad)


@pytest.mark.parametrize("lang", EXTRA)
def test_source_text_unchanged_since_translated(lang):
    """訳した後に ja の文が変わったキー。訳を見直してから i18n_check.py <言語> --stamp で記録し直す。"""
    stamp = json.loads((ROOT / f"docs/i18n/source_hash.{lang}.json").read_text(encoding="utf-8"))
    ja = i18n.catalog("ja")
    assert [k for k in ja if stamp.get(k) != chk.digest(ja[k])] == []


@pytest.mark.parametrize("lang", EXTRA)
def test_exceptions_are_still_needed(lang):
    g = json.loads((ROOT / f"docs/i18n/glossary.{lang}.json").read_text(encoding="utf-8"))
    assert all(isinstance(r, str) and r.strip() for r in g["exceptions"].values())
    ja, tr = i18n.catalog("ja"), i18n.catalog(lang)
    stale = [k for k in g["exceptions"] if k not in ja or not (
        chk.missing_terms(ja[k], tr[k], g["terms"], lang) or chk.has_japanese(" ".join(chk.strings(tr[k])), lang) or any(w in tr[k] for w in g["forbidden"]))]
    assert stale == []


def test_missing_key_falls_back_to_english_then_japanese(monkeypatch):
    monkeypatch.setenv("SRIM_I18N_STRICT", "0")
    cats = {"ja": {"a": "あ", "b": "い"}, "en": {"a": "A"}, "ko": {}}
    monkeypatch.setattr(i18n, "catalog", lambda lang: cats[lang])
    i18n.set_language("ko")
    assert (i18n.t("a"), i18n.t("b"), i18n.t("c")) == ("A", "い", "c")


@pytest.mark.parametrize("langid, want", [(0x0411, "ja"), (0x0412, "ko"), (0x0409, "en"), (0x0804, "zh"), (0x0404, "zh"), (0x040C, "en")])
def test_windows_display_language(monkeypatch, langid, want):
    import ctypes
    monkeypatch.setattr(ctypes.windll.kernel32, "GetUserDefaultUILanguage", lambda: langid)
    assert i18n.detect_system_language() == want
