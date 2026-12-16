"""設定の「言語 / Language」：保存・再起動待ち・再起動の拒否と起こし直し・コマンド・設定の欄。"""
from PySide6.QtCore import QCoreApplication, Qt
from test_ui_shell import app_window, click, find, key, open_app, palette_groups, process, text_of, type_keys  # noqa: F401

import srim_studio.app.backend as backend_mod
from srim_studio.core.config import load_config


def test_set_language_saves_and_marks_pending(backend_fake):
    assert backend_fake.languagePending is False
    assert backend_fake.setSetting("language", "en") == []
    assert load_config().language == "en" and backend_fake.languagePending is True


def test_set_language_rejects_unknown(backend_fake):
    assert backend_fake.setSetting("language", "fr") == ["この言語は選べません"]


def test_set_language_back_to_current_clears_pending(backend_fake):
    backend_fake.setSetting("language", "en")
    backend_fake.setSetting("language", "ja")
    assert backend_fake.languagePending is False


def test_restart_refused_while_busy(backend_fake, monkeypatch):
    monkeypatch.setattr(backend_fake, "busy_reason", lambda: "いまの計算が終わってから始められます。終わったら、もう一度始めてください")
    assert backend_fake.restartApp().startswith("いまの計算")


def test_restart_refused_in_practice(backend_fake, monkeypatch):
    monkeypatch.setattr(backend_fake, "practice_active", lambda: True)
    assert backend_fake.restartApp() == "練習を終えてから再起動してください"


def test_restart_spawns_with_same_args(backend_fake, monkeypatch):
    seen = []
    monkeypatch.setattr(backend_mod, "_spawn_restart", lambda args: seen.append(args) or True)
    monkeypatch.setattr(QCoreApplication, "quit", lambda: None)
    assert backend_fake.restartApp() == ""
    assert seen and seen[0][:3] == ["-P", "-m", "srim_studio.cli"]


def test_restart_spawn_failure_does_not_quit(backend_fake, monkeypatch):
    quit_calls = []
    monkeypatch.setattr(backend_mod, "_spawn_restart", lambda args: False)
    monkeypatch.setattr(QCoreApplication, "quit", lambda: quit_calls.append(1))
    assert backend_fake.restartApp() != "" and not quit_calls


def test_language_command_listed(app_window):
    key(app_window, "Ctrl+K")
    type_keys(app_window, "Language")
    ids = [i["id"] for g in palette_groups(app_window) for i in g["items"]]
    assert "settings.language" in ids


def test_language_command_opens_settings(app_window):
    key(app_window, "Ctrl+K")
    type_keys(app_window, "Language")
    key(app_window, Qt.Key_Return)
    process(200)
    assert find(app_window, "settingsView").isVisible() and find(app_window, "settings.language").isVisible()


def test_settings_language_row(app_window, monkeypatch):
    b = app_window.backend
    b.setSetting("language", "en")
    b.settingsRequested.emit()
    process(100)
    assert find(app_window, "settings.language").isVisible()
    btn = find(app_window, "settings.language.restart")
    assert btn.isVisible()
    assert text_of(btn) == "再起動 / Restart"      # 読めない言語でも押せるよう固定の二言語
    monkeypatch.setattr(backend_mod, "_spawn_restart", lambda args: False)
    click(app_window, btn)
    assert text_of(find(app_window, "settings.language.message")) != ""
