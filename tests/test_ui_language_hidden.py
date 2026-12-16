"""英語の訳がそろうまで言語の選択を隠す：初回の窓・設定の欄・コマンドが出ず、日本語で開く。"""
import pytest
from test_ui_shell import app_window, find, key, open_app, palette_groups, process, type_keys  # noqa: F401

from srim_studio import i18n
from srim_studio.app import langpick
from srim_studio.core.config import Config, load_config, save_config


@pytest.fixture
def hidden(monkeypatch):
    monkeypatch.delenv(i18n.CHOICE_ENV, raising=False)
    monkeypatch.setattr(i18n, "CHOICE_OPEN", False)


def test_choice_open_follows_env_over_default(monkeypatch):
    monkeypatch.setattr(i18n, "CHOICE_OPEN", False)
    monkeypatch.delenv(i18n.CHOICE_ENV, raising=False)
    assert i18n.choice_open() is False
    monkeypatch.setenv(i18n.CHOICE_ENV, "1")
    assert i18n.choice_open() is True
    monkeypatch.setattr(i18n, "CHOICE_OPEN", True)
    monkeypatch.setenv(i18n.CHOICE_ENV, "0")
    assert i18n.choice_open() is False
    monkeypatch.setenv(i18n.CHOICE_ENV, "yes")      # 0/1 以外は既定に従う
    assert i18n.choice_open() is True


def test_hidden_opens_in_japanese_without_picker_or_saving(hidden, monkeypatch):
    save_config(Config(language="en"))
    monkeypatch.setenv(langpick.PROMPT_ENV, "1")
    monkeypatch.setattr(langpick, "pick_language", lambda d: pytest.fail("窓を出した"))
    monkeypatch.setattr(langpick, "detect_system_language", lambda: "en")
    i18n.set_language("en")
    assert langpick.choose_startup_language() == "ja"
    assert i18n.current() == "ja" and load_config().language == "en"   # 保存された選択はそのまま


def test_hidden_first_run_does_not_create_config(hidden, monkeypatch):
    monkeypatch.setenv(langpick.PROMPT_ENV, "1")
    monkeypatch.setattr(langpick, "pick_language", lambda d: pytest.fail("窓を出した"))
    assert langpick.choose_startup_language() == "ja"
    assert load_config().language == ""      # 未選択のまま（選択を出したときに初回の窓が出る）


def test_hidden_command_not_listed(hidden, app_window):
    key(app_window, "Ctrl+K")
    type_keys(app_window, "Language")
    ids = [i["id"] for g in palette_groups(app_window) for i in g["items"]]
    assert "settings.language" not in ids
    assert app_window.backend.runCommand("settings.language") == "いまは実行できません"


def test_hidden_settings_row_not_shown(hidden, app_window):
    app_window.backend.settingsRequested.emit()
    process(100)
    assert find(app_window, "settingsView").isVisible()
    assert not find(app_window, "settings.language").isVisible()


def test_user_from_hidden_period_gets_picker_when_choice_opens(hidden, monkeypatch):
    monkeypatch.setenv(langpick.PROMPT_ENV, "1")
    monkeypatch.setattr(langpick, "pick_language", lambda d: pytest.fail("隠している間に窓を出した"))
    assert langpick.choose_startup_language() == "ja"
    save_config(load_config())          # 隠している間にアプリが設定を保存する（language は "" のまま）
    monkeypatch.setenv(i18n.CHOICE_ENV, "1")
    monkeypatch.setattr(langpick, "pick_language", lambda d: "en")
    assert langpick.choose_startup_language() == "en" and load_config().language == "en"
