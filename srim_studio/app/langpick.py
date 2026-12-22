"""初回起動の言語選択。設定が無い（language が空）ときだけ、主画面の前に小さな窓を出す。"""
from __future__ import annotations

import os

from PySide6.QtCore import QEventLoop, QUrl
from PySide6.QtQml import QQmlComponent, QQmlEngine

from .. import i18n
from ..core.config import Config, load_config, save_config, unchosen_language
from .qmlcheck import QML_DIR

PROMPT_ENV = "SRIM_STUDIO_LANGUAGE_PROMPT"   # "0" なら窓を出さない（テスト用）


def needs_language_choice(cfg: Config) -> bool:
    return cfg.language == "" and os.environ.get(PROMPT_ENV) != "0"


def pick_language(default: str) -> str:
    """窓を出して選ばれた言語コードを返す。× で閉じたら default（最初から選んである方）。"""
    engine = QQmlEngine()
    engine.addImportPath(str(QML_DIR))
    comp = QQmlComponent(engine, QUrl.fromLocalFile(str(QML_DIR / "LanguagePicker.qml")))
    win = comp.createWithInitialProperties({
        "texts": [{"code": c, "prompt": i18n.t_in(c, "common.language_prompt"), "later": i18n.t_in(c, "common.language_later")}
                  for c in i18n.offered()],
        "languages": i18n.offered_names(),
        "selected": default,
    })
    if win is None:
        raise RuntimeError(comp.errorString())
    result = [default]
    loop = QEventLoop()

    def on_chosen(code: str) -> None:
        result[0] = code
        win.close()

    win.chosen.connect(on_chosen)
    win.visibleChanged.connect(lambda v: None if v else loop.quit())   # × でも close() でも
    if win.isVisible():            # 出なかった窓を待ち続けない
        loop.exec()
    win.setVisible(False)
    win.deleteLater()
    comp.deleteLater()
    engine.deleteLater()
    return result[0]


def choose_startup_language() -> str:
    """起動時の言語を決めて i18n に設定する。初回だけ窓で選ばせて設定に保存する。"""
    if not i18n.choice_open():     # 選択を隠している間は、保存された設定に関係なく日本語（設定は触らない）
        i18n.set_language("ja")
        return "ja"
    first = unchosen_language()    # 窓の初期選択
    cfg = load_config()
    if needs_language_choice(cfg):
        try:
            cfg.language = pick_language(first)
        except RuntimeError:       # 窓を作れなくても起動は止めない（保存せず、この回は初期選択の言語）
            cfg.language = ""
        else:
            try:
                save_config(cfg)
            except OSError:        # 保存できなくても起動は止めない（次回また聞く）
                pass
    lang = i18n.usable(cfg.language) or first     # 隠した言語が保存されていても、設定は書き換えない
    i18n.set_language(lang)
    return lang
