"""情報設計 v2 の見本の QML を PNG に書き出す（docs/design/ia_v2.md の図）。

    python mockups/ia2/render_ia2.py                  # 全部（2 テーマ × 8 枚）
    python mockups/ia2/render_ia2.py light calc4

出力：docs/mockups/ia2/{theme}_{screen}.png（1440 × 900、devicePixelRatio 2 → 2880 × 1800 px）。
mockups/render_mockups.py と同じ検査（QML の警告・書体に無い字・大きさ）で失敗にする。
"""
import faulthandler
import os
import sys
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_SCALE_FACTOR"] = "2"
os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "1"

from PySide6.QtCore import QEventLoop, QTimer, QUrl  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQuick import QQuickView  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from srim_studio.app.i18n_bridge import attach  # noqa: E402
from srim_studio.app.qmlcheck import QML_DIR, MessageLog, load_fonts, missing_glyphs  # noqa: E402

OUT_DIR = ROOT / "docs" / "mockups" / "ia2"
THEMES = ["light", "dark"]
SCREENS = ["material", "beam", "calc4", "calc16", "motion", "sequence", "analysis", "settings"]
SIZE = (1440, 900)
SCALE = 2

log = MessageLog()


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def render(view, theme_name, screen):
    faulthandler.dump_traceback_later(90, exit=True)
    log.messages.clear()
    theme = view.engine().singletonInstance("Theme", "Theme")
    theme.setProperty("followSystem", False)
    theme.setProperty("manualDark", theme_name == "dark")
    view.setInitialProperties({"screen": screen})
    view.setSource(QUrl.fromLocalFile(str(Path(__file__).with_name("Ia2.qml"))))
    if view.status() != QQuickView.Ready:
        raise SystemExit("\n".join(e.toString() for e in view.errors()))
    view.show()
    wait(700)                  # 並列数の補間（220 ms）が終わるまで待つ
    view.grabWindow()          # 1 回目は Canvas が描き終わっていないことがあるので捨てる
    wait(200)
    img = view.grabWindow()
    if (img.width(), img.height()) != (SIZE[0] * SCALE, SIZE[1] * SCALE):
        raise SystemExit(f"画像の大きさが違う: {img.width()} × {img.height()}")
    problems = list(log.messages) + missing_glyphs(view.rootObject())
    faulthandler.cancel_dump_traceback_later()
    out = OUT_DIR / f"{theme_name}_{screen}.png"
    img.save(str(out))
    view.setSource(QUrl())
    view.engine().clearComponentCache()
    return out, problems


def main():
    log.install()
    app = QGuiApplication(sys.argv[:1])  # noqa: F841
    load_fonts()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    themes = [a for a in sys.argv[1:] if a in THEMES] or THEMES
    screens = [a for a in sys.argv[1:] if a in SCREENS] or SCREENS
    failed = False
    for t in themes:
        view = QQuickView()
        view.engine().addImportPath(str(QML_DIR))
        attach(view.engine())
        view.setResizeMode(QQuickView.SizeRootObjectToView)
        view.resize(*SIZE)
        for s in screens:
            out, problems = render(view, t, s)
            print(("NG  " if problems else "ok  ") + str(out.relative_to(ROOT)))
            for p in problems:
                print("    " + p)
            failed |= bool(problems)
        view.close()
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
