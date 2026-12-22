"""QML テストの共通ヘルパ。qml_env fixture を有効にして使う。"""
from pathlib import Path

from PySide6.QtCore import QEventLoop, QTimer, QUrl
from PySide6.QtQml import QQmlComponent
from PySide6.QtQuick import QQuickView

from srim_studio.app.i18n_bridge import attach
from srim_studio.app.qmlcheck import QML_DIR

MOCKUP_QML = Path(__file__).resolve().parents[1] / "mockups" / "Mockup.qml"
_views = []
_items = []


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def _new_view(size):
    view = QQuickView()
    view.engine().addImportPath(str(QML_DIR))
    attach(view.engine())          # 部品は QML の i18n を使う
    view.setResizeMode(QQuickView.SizeRootObjectToView)
    view.resize(*size)
    _views.append(view)
    return view


def load_inline(source: str, size=(400, 200)):
    """QML の断片を読み込み、ルート項目を返す。"""
    view = _new_view(size)
    comp = QQmlComponent(view.engine())
    comp.setData(source.encode("utf-8"), QUrl.fromLocalFile(str(QML_DIR / "inline.qml")))
    obj = comp.create()
    if obj is None:
        raise AssertionError("\n".join(e.toString() for e in comp.errors()))
    obj.setParentItem(view.contentItem())
    view.show()
    wait(100)
    _items.extend([obj, comp])
    return obj


def render_mockup(theme: str, screen: str, size=(1440, 900)):
    """見本を描いて view を返す（PNG は書かない）。"""
    view = _new_view(size)
    theme_obj = view.engine().singletonInstance("Theme", "Theme")
    theme_obj.setProperty("followSystem", False)
    theme_obj.setProperty("manualDark", theme == "dark")
    rail = screen.endswith("_rail")
    view.setInitialProperties({"screen": screen[:-5] if rail else screen, "rail": rail})
    view.setSource(QUrl.fromLocalFile(str(MOCKUP_QML)))
    assert view.status() == QQuickView.Ready, "\n".join(e.toString() for e in view.errors())
    view.show()
    wait(400)
    view.grabWindow()
    wait(200)
    return view


def close_all():
    for item in _items:
        if hasattr(item, "setParentItem"):
            item.setParentItem(None)
    _items.clear()
    for view in _views:
        view.close()
        view.setSource(QUrl())
    _views.clear()
