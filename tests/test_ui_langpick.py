"""初回起動の言語選択の窓（langpick）。"""
import pytest
from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest

from srim_studio import i18n
from srim_studio.app import langpick
from srim_studio.app.langpick import choose_startup_language, needs_language_choice, pick_language
from srim_studio.app.qmlcheck import missing_glyphs, walk
from srim_studio.core.config import Config, config_path, load_config


def find_picker():
    for w in QGuiApplication.allWindows():
        if w.objectName() == "languagePicker":
            return w
    return None


def click(win, name):
    item = next((i for i in walk(QQuickWindow.contentItem(win)) if i.objectName() == name), None)
    assert item is not None, name
    p = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
    QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, p.toPoint())


def test_needs_choice_only_when_unselected(monkeypatch):
    monkeypatch.setenv("SRIM_STUDIO_LANGUAGE_PROMPT", "1")
    assert needs_language_choice(Config(language="")) is True
    assert needs_language_choice(Config(language="ja")) is False
    monkeypatch.setenv("SRIM_STUDIO_LANGUAGE_PROMPT", "0")
    assert needs_language_choice(Config(language="")) is False


def test_picker_preselects_default_and_returns_choice(qml_env):
    seen = {}

    def act():
        win = find_picker()
        assert win is not None
        seen["selected"] = win.property("selected")
        click(win, "languagePicker.option.en")
        click(win, "languagePicker.ok")

    QTimer.singleShot(300, act)
    assert pick_language("ja") == "en"
    assert seen["selected"] == "ja"


def test_picker_closed_uses_preselected(qml_env):
    QTimer.singleShot(300, lambda: find_picker().close())
    assert pick_language("en") == "en"


def test_choose_startup_saves_choice(monkeypatch, qml_env):
    monkeypatch.setenv("SRIM_STUDIO_LANGUAGE_PROMPT", "1")
    monkeypatch.setattr(langpick, "pick_language", lambda default: "en")
    assert choose_startup_language() == "en"
    assert load_config().language == "en" and i18n.current() == "en"


def test_run_skips_picker_for_existing_config(monkeypatch):
    monkeypatch.setenv("SRIM_STUDIO_LANGUAGE_PROMPT", "1")
    config_path().parent.mkdir(parents=True, exist_ok=True)
    config_path().write_text('{"theme": "dark"}', encoding="utf-8")
    monkeypatch.setattr(langpick, "pick_language", lambda d: pytest.fail("窓を出した"))
    assert choose_startup_language() == "ja"


def test_no_prompt_uses_system_language_without_saving(monkeypatch):
    monkeypatch.setenv("SRIM_STUDIO_LANGUAGE_PROMPT", "0")
    monkeypatch.setattr(langpick, "detect_system_language", lambda: "en")
    assert choose_startup_language() == "en"
    assert not config_path().exists()


def test_picker_glyphs(qml_env):
    result = {}

    def act():
        win = find_picker()
        result["glyphs"] = missing_glyphs(QQuickWindow.contentItem(win))
        win.close()

    QTimer.singleShot(300, act)
    pick_language("ja")
    assert result["glyphs"] == []
    assert qml_env.messages == []


def test_choose_startup_survives_save_failure(monkeypatch, qml_env):
    monkeypatch.setenv("SRIM_STUDIO_LANGUAGE_PROMPT", "1")
    monkeypatch.setattr(langpick, "pick_language", lambda default: "en")

    def boom(cfg):
        raise OSError("disk")
    monkeypatch.setattr(langpick, "save_config", boom)
    assert choose_startup_language() == "en" and i18n.current() == "en"


def test_choose_startup_survives_qml_failure(monkeypatch, qml_env):
    monkeypatch.setenv("SRIM_STUDIO_LANGUAGE_PROMPT", "1")
    monkeypatch.setattr(langpick, "detect_system_language", lambda: "en")

    def boom(default):
        raise RuntimeError("qml")
    monkeypatch.setattr(langpick, "pick_language", boom)
    assert choose_startup_language() == "en" and i18n.current() == "en"
    assert not config_path().exists()


def test_picker_not_visible_does_not_hang(monkeypatch, qml_env):
    from PySide6.QtQuick import QQuickWindow
    monkeypatch.setattr(QQuickWindow, "isVisible", lambda self: False)
    assert pick_language("ja") == "ja"
