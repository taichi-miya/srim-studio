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
    assert item.property("n") == len(i18n.LANGUAGES)
    assert item.property("first") == "日本語"


def test_en(qapp):
    i18n.set_language("en")
    _e, _b, item = make_item()
    assert item.property("a") == "OK"
    assert item.property("b") == "en"


def test_params_from_qml_numbers(qapp, fixture_locales):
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


QML_REAL = b"""
import QtQuick
Item {
    property real ed: 25
    property real pct: 50
    property real frac: 0.75
    property real bump: 7.5
    property string ed_text: i18n.t("library.ed_value", {value: ed})
    property string run_text: i18n.t("degrader.plan.running", {percent: Math.round(pct)})
    property string frac_text: i18n.t("library.ed_value", {value: frac})
    property string flag_text: i18n.t("library.ed_value", {value: true})
    property string count_text: i18n.tn("shell.count_items", pct / 5, {})
}
"""


def test_integral_real_numbers_print_without_point(qapp):
    """QML の real（double）は Python では float。integral は "25" と出す（"25.0" は旧画面と違う）。"""
    engine = QQmlEngine()
    bridge = I18nBridge(engine)
    engine.rootContext().setContextProperty("i18n", bridge)
    comp = QQmlComponent(engine)
    comp.setData(QML_REAL, QUrl())
    item = comp.create()
    assert item is not None, comp.errorString()
    assert item.property("ed_text") == "E_d 25 eV"
    assert item.property("run_text") == "実行中 50 %"
    assert item.property("frac_text") == "E_d 0.75 eV"
    assert item.property("flag_text") == "E_d True eV"
    assert item.property("count_text") == i18n.tn("shell.count_items", 10)
    assert "." not in item.property("count_text")


def test_bridge_slot_normalises_floats(qapp):
    b = I18nBridge()
    assert b.t("library.ed_value", {"value": 25.0}) == "E_d 25 eV"
    assert b.t("library.ed_value", {"value": 7.5}) == "E_d 7.5 eV"
    assert b.t("library.ed_value", {"value": True}) == "E_d True eV"
    assert b.tn("shell.count_items", 3, {"x": 2.0}) == i18n.tn("shell.count_items", 3)

