"""QML の `i18n`（I18nBridge）：翻訳の呼び出し・言語・言語名。"""
from PySide6.QtCore import QUrl
from PySide6.QtQml import QQmlComponent, QQmlEngine

from srim_studio import i18n
from srim_studio.app.i18n_bridge import I18nBridge
from srim_studio.app.main import build_engine

QML = b"""
import QtQuick
Item {
    property string a: i18n.t("common.ok", {})
    property string a1: i18n.t1("common.ok")
    property string b: i18n.lang
    property int n: i18n.languageNames.length
    property string first: i18n.languageNames[0].name
}
"""


def make_item():
    engine = QQmlEngine()
    bridge = I18nBridge(engine)
    engine.rootContext().setContextProperty("i18n", bridge)
    comp = QQmlComponent(engine)
    comp.setData(QML, QUrl())
    item = comp.create()
    assert item is not None, comp.errorString()
    item._keep = (engine, bridge, comp)
    return engine, bridge, item


def test_ja(qapp):
    _e, _b, item = make_item()
    assert item.property("a") == "決定"
    assert item.property("a1") == "決定"
    assert item.property("b") == "ja"
    assert item.property("n") == 2
    assert item.property("first") == "日本語"


def test_en(qapp):
    i18n.set_language("en")
    _e, _b, item = make_item()
    assert item.property("a") == "OK"
    assert item.property("b") == "en"


def test_params_from_qml_numbers(qapp):
    b = I18nBridge()
    key = next(k for k, v in i18n.catalog("ja").items()
               if isinstance(v, str) and "{value" in v)
    assert b.t(key, {"value": 1234.5678}) != ""
    assert b.t(key, {"value": 3}) != ""


def test_main_qml_no_warnings(qml_env, backend_fake):
    engine = build_engine(backend_fake)
    assert engine.rootObjects()
    assert qml_env.messages == []
    assert engine._i18n.lang == "ja"
