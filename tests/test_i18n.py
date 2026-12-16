import pytest

from srim_studio import i18n


def test_t_returns_language_text():
    i18n.set_language("ja"); assert i18n.t("common.language") == "言語"
    i18n.set_language("en"); assert i18n.t("common.language") == "Language"


def test_named_placeholders_and_format_spec():
    i18n.set_language("en")
    assert i18n.t("common.test_value", value=1.23456) == "Value 1.23"


def test_tn_plural_en_and_single_ja():
    i18n.set_language("en")
    assert i18n.tn("common.test_batches", 1) == "1 batch"
    assert i18n.tn("common.test_batches", 3) == "3 batches"
    i18n.set_language("ja")
    assert i18n.tn("common.test_batches", 3) == "3 バッチ"


def test_missing_key_strict_raises(monkeypatch):
    monkeypatch.setenv("SRIM_I18N_STRICT", "1")
    with pytest.raises(KeyError):
        i18n.t("common.no_such_key")


def test_missing_en_falls_back_to_ja(monkeypatch):
    monkeypatch.delenv("SRIM_I18N_STRICT", raising=False)
    i18n.set_language("en")
    assert i18n.t("common.test_only_ja") == "日本語だけ"


def test_unknown_language_rejected():
    with pytest.raises(ValueError):
        i18n.set_language("fr")


def test_detect_system_language_returns_known_code():
    assert i18n.detect_system_language() in i18n.LANGUAGES


def test_catalog_returns_each_language_regardless_of_current():
    i18n.set_language("ja")
    assert i18n.catalog("en")["common.language_prompt"] == "Choose your language"
    i18n.set_language("en")
    assert i18n.catalog("ja")["common.language_prompt"] == "言語を選んでください"


def test_current_and_language_names():
    i18n.set_language("en")
    assert i18n.current() == "en"
    assert i18n.LANGUAGE_NAMES == {"ja": "日本語", "en": "English"}


def test_key_prefix_must_match_filename(tmp_path, monkeypatch):
    d = tmp_path / "ja"; d.mkdir()
    (d / "common.json").write_text('{"other.x": "a"}', encoding="utf-8")
    monkeypatch.setattr(i18n, "_LOCALES", tmp_path)
    monkeypatch.setattr(i18n, "_cache", {})
    with pytest.raises(ValueError):
        i18n.catalog("ja")
