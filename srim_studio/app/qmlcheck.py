"""QML の読み込み検査の共通部品（見本の書き出しとテストが使う）。"""
from pathlib import Path

from PySide6.QtCore import qInstallMessageHandler
from PySide6.QtGui import QFont, QFontDatabase, QRawFont

QML_DIR = Path(__file__).resolve().parents[1] / "qml"
# 言語の書体に無い字（韓国語の書体のギリシャ文字、利用者がほかの言語で付けた名前など）を描く同梱の書体。前から順に探す
_JP, _KR, _SC = "IBM Plex Sans JP", "IBM Plex Sans KR", "IBM Plex Sans SC"
FONT_FALLBACK = {_JP: (_SC, _KR), _KR: (_JP, _SC), _SC: (_JP, _KR)}

# offscreen のプラットフォームが出す、QML と関係のない知らせ
IGNORED = ("Cannot find font directory", "Qt no longer ships fonts")


def load_fonts() -> None:
    for f in sorted((QML_DIR / "fonts").rglob("*.ttf")):
        if QFontDatabase.addApplicationFont(str(f)) < 0:
            raise RuntimeError(f"書体を読めない: {f.name}")  # i18n: keep 開発用の診断（利用者の画面には出ない）
    for family, others in FONT_FALLBACK.items():
        QFont.insertSubstitutions(family, others)


class MessageLog:
    """Qt のメッセージ（QML の警告など）を messages に溜める。"""

    def __init__(self):
        self.messages: list[str] = []

    def _on_message(self, mode, context, text):
        if not any(s in text for s in IGNORED):
            self.messages.append(text)

    def install(self):
        qInstallMessageHandler(self._on_message)

    def uninstall(self):
        qInstallMessageHandler(None)


def walk(item):
    yield item
    for child in item.childItems():
        yield from walk(child)


def missing_glyphs(root):
    """見えている Text の各字が、その Text の書体（と FONT_FALLBACK の書体）にあるかを調べる。"""
    problems = []
    cache = {}
    for it in walk(root):
        if not it.inherits("QQuickText") or not it.isVisible():
            continue
        text = it.property("text") or ""
        font = it.property("font")
        key = (font.family(), font.weight())
        if key not in cache:
            fonts = [QRawFont.fromFont(font)]
            for other in FONT_FALLBACK.get(font.family(), ()):
                f2 = QFont(font)
                f2.setFamily(other)
                fonts.append(QRawFont.fromFont(f2))
            cache[key] = fonts
        raw = cache[key][0]
        if raw.familyName() != font.family():
            problems.append(f"書体が見つからない: {font.family()}（{raw.familyName()} に落ちた）: {text!r}")  # i18n: keep 開発用の診断（テストの失敗文）
            continue
        bad = sorted({c for c in text if not c.isspace() and not any(f.supportsCharacter(ord(c)) for f in cache[key])})
        if bad:
            problems.append(f"{font.family()} に無い字 {''.join(bad)!r}: {text!r}")  # i18n: keep 開発用の診断（テストの失敗文）
    return problems
