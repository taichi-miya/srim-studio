"""画面の起動。QML の `backend` を作って Main.qml を読む。"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtWidgets import QApplication

from srim_studio import i18n
from .backend import Backend
from .i18n_bridge import attach
from .langpick import choose_startup_language
from .qmlcheck import QML_DIR, load_fonts

ICON_PATH = Path(__file__).resolve().parent.parent / "data" / "srim_studio.ico"
APP_USER_MODEL_ID = "SRIMStudio.SRIMStudio"


def app_icon() -> QIcon:
    """窓・タスクバーのアイコン（docs/logo の icon を 16〜256 px で入れた ico）。"""
    return QIcon(str(ICON_PATH))


def set_taskbar_identity() -> None:
    """タスクバーで python.exe と別のアプリとして扱わせる（でないと Python の印が出る）。"""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except (AttributeError, OSError):
        pass


def build_engine(backend: Backend) -> QQmlApplicationEngine:
    """backend をつないで Main.qml を読んだ engine。読めなければ rootObjects が空。"""
    engine = QQmlApplicationEngine()
    engine.addImportPath(str(QML_DIR))
    engine.rootContext().setContextProperty("backend", backend)
    attach(engine)   # QML の i18n（engine が持ち続ける）
    engine.load(QUrl.fromLocalFile(str(QML_DIR / "Main.qml")))
    return engine


def run() -> int:
    from ..core.appdata import APP_NAME
    set_taskbar_identity()   # 窓を作る前に
    app = QApplication.instance() or QApplication(sys.argv)   # QFileDialog のため QApplication
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(app_icon())
    load_fonts()
    choose_startup_language()   # 初回だけ言語を選ばせる（Backend は保存された設定を読む）
    backend = Backend()
    app.aboutToQuit.connect(backend.shutdown)
    engine = build_engine(backend)
    if not engine.rootObjects():
        print(i18n.t("backend.startup.qml_failed"))
        return 1
    backend.refreshResults()   # 出力先と取り込んだフォルダの結果を読む（読むまで履歴のバッチ・分析は開けない）
    return app.exec()
