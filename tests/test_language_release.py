"""言語ごとの出し方（i18n.RELEASE）と、どの言語で開くか：前の版の設定 × Windows の表示言語、隠した言語、再起動での切り替え。"""
import ctypes
import json

import pytest
from PySide6.QtCore import QCoreApplication, QPointF, QTimer
from PySide6.QtGui import QFontInfo
from PySide6.QtQuick import QQuickWindow
from test_ui_langpick import find_picker
from test_ui_shell import app_window, app_window_running, click, find, open_app, process, text_of  # noqa: F401

import srim_studio.app.backend as backend_mod
from srim_studio import cli, i18n
from srim_studio.app import langpick
from srim_studio.app.qmlcheck import missing_glyphs, walk
from srim_studio.core.config import config_path, load_config, save_config

LANGID = {"ja": 0x0411, "ko": 0x0412, "zh-Hans": 0x0804, "zh-Hant": 0x0404, "en": 0x0409, "fr": 0x040C}
BROKEN = "{壊れた"


def _windows(monkeypatch, name):
    monkeypatch.setattr(ctypes.windll.kernel32, "GetUserDefaultUILanguage", lambda: LANGID[name])


def _write(saved):
    if saved is not None:
        config_path().parent.mkdir(parents=True, exist_ok=True)
        config_path().write_text(saved, encoding="utf-8")


def _no_picker(monkeypatch):
    monkeypatch.setattr(langpick, "pick_language", lambda d: pytest.fail("窓を出した"))


@pytest.fixture
def user_env(monkeypatch):
    """利用者の環境：開発用の環境変数なし、初回の窓は出る。"""
    monkeypatch.delenv(i18n.RELEASE_ENV, raising=False)
    monkeypatch.delenv(i18n.CHOICE_ENV, raising=False)
    monkeypatch.setenv(langpick.PROMPT_ENV, "1")
    monkeypatch.setattr(i18n, "RELEASE", dict.fromkeys(i18n.LANGUAGES, "open"))     # 今の表に頼らない（表を見るのは test_committed_state だけ）
    yield
    i18n.set_language("ja")


@pytest.fixture
def released(user_env, monkeypatch):
    """選択を開いた版。"""
    monkeypatch.setattr(i18n, "CHOICE_OPEN", True)


@pytest.fixture
def ko_zh_hidden(released, monkeypatch):
    monkeypatch.setitem(i18n.RELEASE, "ko", "hidden")
    monkeypatch.setitem(i18n.RELEASE, "zh", "hidden")


# ---- 出し方の表 ----

def test_committed_state(monkeypatch):
    """公開の設定そのもの。0.2.0 で 4 言語とも選べるようにした（2026-12-23 本人の OK）。"""
    monkeypatch.delenv("SRIM_STUDIO_LANGUAGE_CHOICE", raising=False)
    monkeypatch.delenv("SRIM_STUDIO_LANGUAGES", raising=False)
    assert i18n.CHOICE_OPEN is True
    assert i18n.offered() == ("ja", "en", "ko", "zh")
    assert i18n.RELEASE == dict.fromkeys(i18n.LANGUAGES, "open")


def test_all_open_offers_all_four(released):
    assert i18n.offered() == i18n.LANGUAGES == ("ja", "en", "ko", "zh")
    assert i18n.offered_names() == [{"code": c, "name": i18n.LANGUAGE_NAMES[c]} for c in i18n.LANGUAGES]


@pytest.mark.parametrize("state, offered, label", [("hidden", False, None), ("review", True, "한국어 (검토 중)"), ("open", True, "한국어")])
def test_one_line_switches_a_language(released, monkeypatch, state, offered, label):
    monkeypatch.setitem(i18n.RELEASE, "ko", state)
    names = {x["code"]: x["name"] for x in i18n.offered_names()}
    assert ("ko" in names) is offered and names.get("ko") == label
    assert [c for c in names if c != "ko"] == ["ja", "en", "zh"]
    assert i18n.usable("ko") == ("ko" if offered else "en")


def test_review_label_in_each_language(released, monkeypatch):
    for c in i18n.LANGUAGES:
        monkeypatch.setitem(i18n.RELEASE, c, "review")
    assert [x["name"] for x in i18n.offered_names()] == [
        "日本語 (確認中)", "English (under review)", "한국어 (검토 중)", "简体中文 (校对中)"]


def test_usable(ko_zh_hidden, monkeypatch):
    assert [i18n.usable(c) for c in ("ja", "en", "ko", "zh", "", "fr")] == ["ja", "en", "en", "en", "", "en"]
    monkeypatch.setitem(i18n.RELEASE, "en", "hidden")      # 英語を隠したら日本語（隠した言語へは代えない）
    assert [i18n.usable(c) for c in ("ja", "en", "ko", "")] == ["ja", "ja", "ja", ""]


def test_release_env_offers_all(ko_zh_hidden, monkeypatch):
    monkeypatch.setitem(i18n.RELEASE, "ko", "review")
    monkeypatch.setenv(i18n.RELEASE_ENV, "all")
    assert i18n.offered() == i18n.LANGUAGES
    assert {x["code"]: x["name"] for x in i18n.offered_names()} == i18n.LANGUAGE_NAMES
    monkeypatch.setenv(i18n.RELEASE_ENV, "ko")             # all のほかは無視
    assert i18n.offered() == ("ja", "en", "ko")


# ---- 起動：保存された設定 × Windows の表示言語 → 窓の初期選択（None は窓なし）・開く言語 ----

SAVED = {"none": None, "no_field": '{"theme": "dark"}', "empty": '{"language": ""}', "ja": '{"language": "ja"}',
         "en": '{"language": "en"}', "ko": '{"language": "ko"}', "zh": '{"language": "zh"}', "broken": BROKEN}
WINDOWS = {"ja": "ja", "en": "en", "ko": "ko", "zh-Hans": "zh", "zh-Hant": "zh", "fr": "en"}      # Windows → その言語


def _expected(saved, windows, hidden=()):
    use = lambda c: "en" if c in hidden else c  # noqa: E731
    if saved == "none":
        return (use(WINDOWS[windows]),) * 2
    if saved == "empty":            # 0.1.6・0.1.7 で入れた人：これまで日本語だったので日本語を選んでおく
        return "ja", "ja"
    return None, use(saved) if saved in i18n.LANGUAGES else "ja"


def _start(monkeypatch):
    seen = []
    monkeypatch.setattr(langpick, "pick_language", lambda d: seen.append(d) or d)
    opened = langpick.choose_startup_language()
    assert opened == i18n.current()
    return (seen[0] if seen else None), opened


@pytest.mark.parametrize("windows", WINDOWS)
@pytest.mark.parametrize("saved", SAVED)
def test_startup_language_matrix(released, monkeypatch, saved, windows):
    _write(SAVED[saved])
    _windows(monkeypatch, windows)
    picker, opened = _start(monkeypatch)
    assert (picker, opened) == _expected(saved, windows)
    if picker is None:
        assert config_path().read_text(encoding="utf-8") == SAVED[saved]     # 窓を出さない起動は設定に触らない
    else:
        assert load_config().language == opened
        _no_picker(monkeypatch)                                              # 次の起動では聞かない
        assert langpick.choose_startup_language() == opened


@pytest.mark.parametrize("windows", WINDOWS)
@pytest.mark.parametrize("saved", SAVED)
def test_startup_language_matrix_with_hidden(ko_zh_hidden, monkeypatch, saved, windows):
    _write(SAVED[saved])
    _windows(monkeypatch, windows)
    assert _start(monkeypatch) == _expected(saved, windows, hidden=("ko", "zh"))


@pytest.mark.parametrize("windows", WINDOWS)
@pytest.mark.parametrize("saved", SAVED)
def test_closed_choice_is_japanese_only(user_env, monkeypatch, saved, windows):
    """選択を開くまで：アプリも CLI も日本語。設定は作らず、書き換えない。"""
    monkeypatch.setattr(i18n, "CHOICE_OPEN", False)
    _write(SAVED[saved])
    _windows(monkeypatch, windows)
    assert _start(monkeypatch) == (None, "ja")
    i18n.set_language("en")
    cli.set_cli_language()
    assert i18n.current() == "ja"
    assert (config_path().read_text(encoding="utf-8") if config_path().exists() else None) == SAVED[saved]


def test_dev_variable_opens_choice(user_env, monkeypatch):
    monkeypatch.setattr(i18n, "CHOICE_OPEN", False)
    monkeypatch.setenv(i18n.CHOICE_ENV, "1")
    _windows(monkeypatch, "ko")
    assert _start(monkeypatch) == ("ko", "ko")


@pytest.mark.parametrize("saved, opened", [(None, "ko"), ('{"language": ""}', "ja")])
@pytest.mark.parametrize("how", ["no_prompt", "qml_failure"])
def test_startup_without_a_window(released, monkeypatch, how, saved, opened):
    """窓を出せない回も、窓の初期選択と同じ言語で開く（保存しない）。"""
    _write(saved)
    _windows(monkeypatch, "ko")

    def boom(default):
        raise RuntimeError("qml")
    monkeypatch.setattr(langpick, "pick_language", boom)
    if how == "no_prompt":
        monkeypatch.setenv(langpick.PROMPT_ENV, "0")
    assert langpick.choose_startup_language() == opened
    assert (config_path().read_text(encoding="utf-8") if config_path().exists() else None) == saved


@pytest.mark.parametrize("saved, windows, want", [
    ("none", "ko", "ko"), ("none", "zh-Hant", "zh"), ("none", "fr", "en"), ("empty", "zh-Hans", "ja"), ("empty", "en", "ja"), ("empty", "ja", "ja"), ("no_field", "ko", "ja"),
    ("broken", "en", "ja"), ("ja", "ko", "ja"), ("en", "ja", "en"), ("ko", "ja", "ko"), ("zh", "ja", "zh")])
def test_cli_language_when_open(released, monkeypatch, saved, windows, want):
    _write(SAVED[saved])
    _windows(monkeypatch, windows)
    cli.set_cli_language()
    assert i18n.current() == want


@pytest.mark.parametrize("hidden", [(), ("ko", "zh"), ("ja",)])
@pytest.mark.parametrize("windows", WINDOWS)
@pytest.mark.parametrize("saved", SAVED)
def test_app_and_cli_agree(released, monkeypatch, saved, windows, hidden):
    """同じ設定・同じ Windows なら、アプリの窓の初期選択（窓が無ければ開く言語）と CLI は同じ言語。CLI は設定を作らず、書き換えない。"""
    for c in hidden:
        monkeypatch.setitem(i18n.RELEASE, c, "hidden")
    _write(SAVED[saved])
    _windows(monkeypatch, windows)
    cli.set_cli_language()
    from_cli = i18n.current()
    assert (config_path().read_text(encoding="utf-8") if config_path().exists() else None) == SAVED[saved]
    assert from_cli not in hidden and _start(monkeypatch)[1] == from_cli


# ---- 隠した言語 ----

def test_hidden_language_never_leaks(ko_zh_hidden, monkeypatch, backend_fake):
    _windows(monkeypatch, "ko")
    cli.set_cli_language()                       # 設定なし
    assert i18n.current() == "en"
    _write(SAVED["ko"])
    cli.set_cli_language()
    assert i18n.current() == "en"
    _no_picker(monkeypatch)
    assert langpick.choose_startup_language() == "en"
    b = backend_fake
    b._cfg.language = load_config().language
    assert b._cfg.language == "ko"
    assert b.languagePending is False and b.settings["language"]["value"] == "en"
    assert b.setSetting("language", "ko") == [i18n.t("settings.err.language")]
    assert b.setSetting("theme", "dark") == []   # ほかの設定の保存でも、保存された言語は残る
    assert load_config().theme == "dark" and load_config().language == "ko"
    monkeypatch.setitem(i18n.RELEASE, "ko", "open")          # また出したら、聞かずに韓国語で開く
    assert langpick.choose_startup_language() == "ko"


def test_hidden_language_settings_row_keeps_saved(ko_zh_hidden, open_app, backend_fake):
    b = backend_fake
    b._cfg.language = "ko"
    save_config(b._cfg)
    i18n.set_language("en")
    app = open_app(b)
    b.settingsRequested.emit()
    process(100)
    seg = find(app, "settings.language")
    assert _labels(seg) == ["日本語", "English"] and seg.property("currentIndex") == 1
    _click_label(app, seg, "English")            # もう選ばれている物を押しても、保存された言語を書き換えない
    assert load_config().language == "ko"
    _click_label(app, seg, "日本語")
    assert load_config().language == "ja" and b.languagePending is True


# ---- 設定で選ぶ → 計算中・練習中は断る → 再起動 → その言語で開く ----

def _labels(seg):
    return [it.property("text") for it in walk(seg) if it.inherits("QQuickText") and it.isVisible()]


def _click_label(app, seg, label):
    click(app, next(it for it in walk(seg) if it.inherits("QQuickText") and it.property("text") == label))


@pytest.mark.parametrize("lang", i18n.LANGUAGES)
def test_switch_every_language_through_restart(released, monkeypatch, open_app, backend_fake, qtbot, lang):
    from fakes import FakeRunner
    b = backend_fake
    start = "en" if lang == "ja" else "ja"
    b._cfg.language = start
    save_config(b._cfg)
    i18n.set_language(start)
    app = open_app(b)
    spawned, quits = [], []
    monkeypatch.setattr(backend_mod, "_spawn_restart", lambda args: spawned.append(args) or True)
    monkeypatch.setattr(QCoreApplication, "quit", lambda: quits.append(1))
    monkeypatch.setattr("sys.argv", ["cli.py", "app"])

    b._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=2.0, **k)
    cid = b.createCalcs([next(m.id for m in b.ws.materials.values() if m.name == "SiO2")], [next(iter(b.ws.beams))])
    assert b.run.start(cid) == ""
    qtbot.waitUntil(lambda: b.run.state == "running", timeout=5000)

    b.settingsRequested.emit()
    process(100)
    _click_label(app, find(app, "settings.language"), i18n.LANGUAGE_NAMES[lang])
    assert load_config().language == lang and b.languagePending is True and i18n.current() == start   # 選ぶのは計算中でもできる
    btn = find(app, "settings.language.restart")
    click(app, btn)
    assert text_of(find(app, "settings.language.message")) == i18n.t("backend.practice.busy")
    assert not spawned and not quits and b.run.state == "running"

    b.run.shutdown(timeout=5)
    qtbot.waitUntil(lambda: b.busy_reason() == "", timeout=10_000)
    with monkeypatch.context() as m:
        m.setattr(b, "practice_active", lambda: True)
        click(app, btn)
        assert text_of(find(app, "settings.language.message")) == i18n.t("settings.restart.practice")
        assert not spawned and not quits
    click(app, btn)
    assert spawned == [["-P", "-m", "srim_studio.cli", "app"]] and quits == [1]

    _no_picker(monkeypatch)
    _windows(monkeypatch, "fr")
    assert langpick.choose_startup_language() == lang
    app2 = open_app(b)                           # 次の起動の画面
    assert app2.engine._i18n.lang == lang and b.languagePending is False
    app2.backend.settingsRequested.emit()
    process(100)
    assert text_of(find(app2, "settingsClose")) == i18n.t_in(lang, "settings.close")


# ---- 選択肢が増えても窓と設定の欄に収まる ----

def _offer(monkeypatch, n, state):
    for i, c in enumerate(i18n.LANGUAGES):
        monkeypatch.setitem(i18n.RELEASE, c, "hidden" if i >= n else (state if i >= 2 else "open"))


def _rect(item):
    p = item.mapToScene(QPointF(0, 0))
    return p.x(), p.y(), p.x() + item.width(), p.y() + item.height()


SANS = {"ja": "IBM Plex Sans JP", "en": "IBM Plex Sans JP", "ko": "IBM Plex Sans KR", "zh": "IBM Plex Sans SC"}


@pytest.mark.parametrize("hidden", i18n.LANGUAGES)
def test_picker_has_no_text_of_a_hidden_language(released, monkeypatch, qml_env, hidden):
    monkeypatch.setitem(i18n.RELEASE, hidden, "hidden")
    out = []

    def act():
        win = find_picker()
        out.extend(it.property("text") for it in walk(QQuickWindow.contentItem(win)) if it.inherits("QQuickText"))
        win.close()
    QTimer.singleShot(300, act)
    langpick.pick_language("en")
    for c in i18n.LANGUAGES:
        for text in (i18n.t_in(c, "common.language_prompt"), i18n.t_in(c, "common.language_later"), i18n.LANGUAGE_NAMES[c]):
            assert (text in out) is (c != hidden), (c, text, out)


@pytest.mark.parametrize("n, state", [(2, "open"), (3, "review"), (4, "review"), (4, "open")])
def test_picker_fits(released, monkeypatch, qml_env, n, state):
    _offer(monkeypatch, n, state)
    out = {}

    def act():
        win = find_picker()
        try:
            root = QQuickWindow.contentItem(win)
            out["size"] = (win.width(), win.height())
            out["texts"] = [(it.property("text"), it.property("contentWidth"), it.width(), _rect(it))
                            for it in walk(root) if it.inherits("QQuickText") and it.isVisible()]
            out["fonts"] = {it.property("text"): QFontInfo(it.property("font")).family()
                            for it in walk(root) if it.inherits("QQuickText") and it.isVisible()}
            out["boxes"] = [_rect(it) for it in walk(root) if it.objectName().startswith("languagePicker.")]
            out["glyphs"] = missing_glyphs(root)
        finally:
            win.close()

    QTimer.singleShot(300, act)
    langpick.pick_language("ja")
    w, h = out["size"]
    texts = out["texts"]
    names = [x["name"] for x in i18n.offered_names()]
    assert [t for t, *_ in texts if t in names] == names
    assert len(out["boxes"]) == n + 1            # 選択肢と決定
    assert all(0 <= r[0] and 0 <= r[1] and r[2] <= w and r[3] <= h for *_, r in texts)
    assert all(cw <= tw + 1 for _, cw, tw, _ in texts)
    codes = i18n.LANGUAGES[:n]                   # 問いと下の一言は、選べる言語のぶんだけ、その言語の書体で
    prompts, laters = ([i18n.t_in(c, k) for c in codes] for k in ("common.language_prompt", "common.language_later"))
    assert [t for t, *_ in texts] == [*prompts, *names, *laters, "OK"]
    assert [out["fonts"][t] for t in (*prompts, *laters)] == [SANS[c] for c in codes] * 2
    rows = [r for t, _, _, r in texts if t in prompts] + out["boxes"][:n] + [r for t, _, _, r in texts if t in laters] + out["boxes"][n:]
    assert all(a[3] <= b[1] for a, b in zip(rows, rows[1:])), rows      # 上から 問い・選択肢・下の一言・決定。重ならない
    assert out["glyphs"] == [] and qml_env.messages == []
    if n == 2:
        assert (w, h) == (360, 330)              # 2 言語の窓は前と同じ


@pytest.mark.parametrize("lang, n, state", [(c, n, s) for n, s in ((2, "open"), (3, "review"), (4, "review"), (4, "open"))
                                            for c in i18n.LANGUAGES[:n]])
def test_settings_row_fits(released, monkeypatch, open_app, backend_fake, lang, n, state):
    _offer(monkeypatch, n, state)
    i18n.set_language(lang)
    app = open_app(backend_fake)
    app.win.setWidth(1280)
    process(100)
    backend_fake.settingsRequested.emit()
    process(100)
    seg = find(app, "settings.language")
    texts = [it for it in walk(seg) if it.inherits("QQuickText") and it.isVisible()]
    assert [it.property("text") for it in texts] == [x["name"] for x in i18n.offered_names()]
    cell = (seg.width() - 4) / n
    assert all(it.width() + 16 <= cell for it in texts), (cell, [it.width() for it in texts])   # 左右 8 px 以上空く
    assert seg.mapToScene(QPointF(seg.width(), 0)).x() <= app.win.width()
    assert missing_glyphs(seg) == []
    if n == 2:
        assert seg.width() == 300
