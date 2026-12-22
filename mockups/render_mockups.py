"""見本の QML を PNG に書き出す。

    python mockups/render_mockups.py                 # 全部（2 テーマ × 6 = 12 枚）
    python mockups/render_mockups.py light material

出力：docs/mockups/{theme}_{screen}.png（1440 × 900、devicePixelRatio 2 → 2880 × 1800 px）。
screen の末尾が _rail のものは、左ペインを閉じた（細い帯にした）状態。
画面は出さず（offscreen）に描く。次のどれかがあれば失敗にする：
- QML の警告（読み込みエラー、バインディングのループなど）
- 文字の中に、指定した書体に無い字がある（別の書体に落ちる・豆腐になる）
- 画像の大きさが 2880 × 1800 でない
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

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from srim_studio.app.i18n_bridge import attach  # noqa: E402
from srim_studio.app.qmlcheck import QML_DIR, MessageLog, load_fonts, missing_glyphs  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "docs" / "mockups"
THEMES = ["light", "dark"]
SCREENS = ["material", "estimate", "compare", "analysis", "palette", "compare_rail"]
SIZE = (1440, 900)
SCALE = 2

log = MessageLog()


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def render(view, theme_name, screen):
    # QML の読み込みが止まったら、どこで止まったかを 90 秒後に書き出す（Windows では終了までしないことがあるので、外から時間を切って動かす）
    faulthandler.dump_traceback_later(90, exit=True)
    log.messages.clear()
    engine = view.engine()
    theme = engine.singletonInstance("Theme", "Theme")
    theme.setProperty("followSystem", False)
    theme.setProperty("manualDark", theme_name == "dark")
    rail = screen.endswith("_rail")
    view.setInitialProperties({"screen": screen[:-5] if rail else screen, "rail": rail})
    view.setSource(QUrl.fromLocalFile(str(Path(__file__).with_name("Mockup.qml"))))
    if view.status() != QQuickView.Ready:
        raise SystemExit("\n".join(e.toString() for e in view.errors()))
    view.show()
    wait(400)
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
    engine.clearComponentCache()
    return out, problems


def main():
    log.install()
    app = QGuiApplication(sys.argv[:1])  # noqa: F841
    load_fonts()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    dirs = [a for a in sys.argv[1:] if a in THEMES] or THEMES
    screens = [a for a in sys.argv[1:] if a in SCREENS] or SCREENS

    failed = False
    for d in dirs:
        view = QQuickView()
        view.engine().addImportPath(str(QML_DIR))
        attach(view.engine())
        view.setResizeMode(QQuickView.SizeRootObjectToView)
        view.resize(*SIZE)
        for s in screens:
            out, problems = render(view, d, s)
            print(("NG  " if problems else "ok  ") + str(out.relative_to(ROOT)))
            for p in problems:
                print("    " + p)
            failed |= bool(problems)
        view.close()
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
