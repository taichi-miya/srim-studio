"""主画面の骨格（Main.qml）：左ペイン・ステータスバー・Ctrl+K・設定・キー。Backend は FakeRunner につないだもの。"""
import re

import pytest
from fakes import FakeRunner
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from qt_helpers import wait

from srim_studio.app.main import build_engine
from srim_studio.app.qmlcheck import QML_DIR, missing_glyphs, walk
from srim_studio.core.config import load_config

MODS = {"Ctrl": Qt.ControlModifier, "Shift": Qt.ShiftModifier, "Alt": Qt.AltModifier}


class AppWin:
    def __init__(self, engine, backend):
        self.engine, self.backend = engine, backend
        self.win = engine.rootObjects()[0]
        self.root = self.win.contentItem()


def process(ms=30):
    wait(ms)


def find(app, name):
    for it in walk(app.root):
        if it.objectName() == name:
            return it
    raise AssertionError(f"objectName {name!r} が見つからない")


def find_all(app, name):
    return [it for it in walk(app.root) if it.objectName() == name]


def key(app, seq):
    """"Ctrl+B" のような文字列、または Qt.Key_*（窓にそのまま送る）。"""
    if isinstance(seq, str):
        *mods, k = seq.split("+")
        mod = Qt.NoModifier
        for m in mods:
            mod |= MODS[m]
        code = getattr(Qt, "Key_" + k) if len(k) > 1 else getattr(Qt, "Key_" + k.upper())
        QTest.keyClick(app.win, code, mod)
    else:
        QTest.keyClick(app.win, seq)
    process()


def type_char(app, ch):
    if ch.isascii():
        QTest.keyClick(app.win, ch)
        return
    for kind in (QEvent.KeyPress, QEvent.KeyRelease):   # QTest.keyClick は非 ASCII 1 字で落ちる（Qt のクラッシュ）
        QCoreApplication.sendEvent(app.win, QKeyEvent(kind, 0, Qt.NoModifier, ch))


def type_keys(app, text):
    for ch in text:
        type_char(app, ch)
    process()


def type_into(app, item, text):
    item.forceActiveFocus()
    process()
    type_keys(app, text)


def set_text(app, item, text):
    """欄に文字を打って Enter で確定する。"""
    item.forceActiveFocus()
    process()
    QTest.keyClick(app.win, Qt.Key_A, Qt.ControlModifier)
    for ch in text:
        type_char(app, ch)
    QTest.keyClick(app.win, Qt.Key_Return)
    process()


def scroll_into_view(item) -> None:
    """item の真ん中が、いちばん近い Flickable の見えている所に無ければ、使う人のように回して見せる。"""
    from PySide6.QtCore import QPointF
    flick = item.parentItem()
    while flick is not None and flick.property("contentY") is None:
        flick = flick.parentItem()
    if flick is None:
        return
    c = item.mapToItem(flick, QPointF(item.width() / 2, item.height() / 2))
    if 0 <= c.y() <= flick.height():
        return
    y = item.mapToItem(flick.property("contentItem"), QPointF(0, 0)).y()
    top = max(0.0, min(y - 40, flick.property("contentHeight") - flick.height()))
    flick.setProperty("contentY", top)
    process(50)


def click(app, item):
    from PySide6.QtCore import QPointF
    scroll_into_view(item)       # R41：計算の画面は段が縦に並ぶので、下の段の部品は回してから押す
    p = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
    QTest.mouseClick(app.win, Qt.LeftButton, Qt.NoModifier, p)
    process()


def close_estimate_dialog(app):
    """見積もりが終わったあとの見積もりの窓（R41）を「閉じる」で閉じる（後ろの画面を押すテスト用）。出ていなければ何もしない。"""
    dlg = find(app, "estimateDialog")
    if dlg.property("phase") in ("done", "failed", "cancelled"):
        click(app, find(app, "estimateDialog.close"))
    assert dlg.property("phase") in ("hidden", "running", "cancelling")


def text_of(item):
    return item.property("text")


def theme(app):
    return app.engine.singletonInstance("Theme", "Theme")


def visible_titles(app):
    m = {"material": app.backend.materials, "beam": app.backend.beams, "calc": app.backend.calcs,
         "result": app.backend.results}[app.backend.currentKind]
    return [m.row(i)["title"] for i in range(m.rowCount())]


def section_texts(app):
    return {it.property("text") for it in find_all(app, "groupHeader") if it.isVisible()}


@pytest.fixture(autouse=True)
def no_qt_messages(qml_env):
    yield
    assert qml_env.messages == []


@pytest.fixture
def open_app(qml_env):
    made = []

    def make(backend, show_wait=250):
        engine = build_engine(backend)
        assert engine.rootObjects(), "Main.qml を読めなかった"
        app = AppWin(engine, backend)
        app.win.requestActivate()
        wait(show_wait)
        made.append(app)
        return app

    yield make
    for a in made:
        a.win.close()
        a.root = None
        a.engine.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


@pytest.fixture
def app_window(open_app, backend_fake):
    return open_app(backend_fake)


@pytest.fixture
def app_window_no_srim(open_app, backend):
    return open_app(backend)


def palette_groups(app):
    return find(app, "palette").property("groups").toVariant()


def mid(b, name="SiO2"):
    return next(m.id for m in b.ws.materials.values() if m.name == name)


@pytest.fixture
def app_window_with_history(open_app, backend_fake):
    b = backend_fake
    ids = b.createCalcs([mid(b)], [next(iter(b.ws.beams))])
    old = b.createCalcs([mid(b, "YAG")], [next(iter(b.ws.beams))])
    b.ws.calcs[old[0]].created_at = "2026-09-28T10:00:00"
    b.ws.calcs[old[0]].state = "done"
    b._refresh()
    b.currentKind = "calc"
    return open_app(b)


@pytest.fixture
def app_window_running(open_app, backend_fake):
    b = backend_fake
    b._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=2.0, **k)
    cid = b.createCalcs([mid(b)], [next(iter(b.ws.beams))])
    assert b.run.start(cid) == ""
    deadline = 0
    while b.run.runningCount == 0 and deadline < 100:
        wait(50)
        deadline += 1
    return open_app(b)


def fake(app):
    return app.backend.run._runner


# ---- 読み込み・骨格 ----

def test_main_loads_clean_each_kind(app_window, qml_env):
    for k in ("material", "beam", "calc", "result"):
        app_window.backend.currentKind = k
        process()
        assert qml_env.messages == [] and missing_glyphs(app_window.root) == []


def test_layout_dimensions(app_window):
    w = app_window.win
    assert (w.width(), w.height()) == (1440, 900) and (w.minimumWidth(), w.minimumHeight()) == (1280, 800)
    assert find(app_window, "history").width() == 272
    assert find(app_window, "inspector").width() == 368                   # design/reel：材料の段は右（参照の欄）が既定で開く。幅 378 から gutter 10 を引いたカード
    assert find(app_window, "center").width() == 1440 - 272 - 378 - 2
    key(app_window, "Ctrl+I")
    assert find(app_window, "center").width() == 1440 - 272 - 1


def test_ctrl_b_rail_and_persist(app_window):
    assert not find(app_window, "rail").isVisible() and find(app_window, "history").isVisible()
    key(app_window, "Ctrl+B")
    assert find(app_window, "rail").isVisible() and not find(app_window, "history").isVisible()
    assert load_config().left_collapsed
    assert find(app_window, "center").x() == 57
    key(app_window, "Ctrl+B")
    assert find(app_window, "history").isVisible() and not load_config().left_collapsed


def test_kind_shortcuts(app_window):
    key(app_window, "Alt+3")
    assert app_window.backend.currentKind == "calc"
    key(app_window, "Ctrl+2")
    assert app_window.backend.currentKind == "result"
    key(app_window, "Ctrl+1")
    assert app_window.backend.currentKind == "calc"            # 準備は前の段に戻る
    key(app_window, "Alt+1")
    assert app_window.backend.currentKind == "material"


def test_mode_switch_click(app_window):
    seg = find(app_window, "modeSwitch")
    from PySide6.QtCore import QPointF
    p = seg.mapToScene(QPointF(seg.width() * 0.75, seg.height() / 2)).toPoint()   # 2 つ目（分析）
    QTest.mouseClick(app_window.win, Qt.LeftButton, Qt.NoModifier, p)
    process()
    assert app_window.backend.currentKind == "result" and app_window.backend.mode == "analysis"


def test_date_section_headers(app_window_with_history):
    texts = {it.property("text") for it in find_all(app_window_with_history, "historyGroup") if it.isVisible()}
    assert "2026年9月" in texts


def test_search_filters(app_window):
    type_into(app_window, find(app_window, "search"), "YAG")
    assert visible_titles(app_window) == ["YAG"]
    assert app_window.backend.searchOf("material") == "YAG"


def test_ctrl_f_focuses_search(app_window):
    key(app_window, "Ctrl+F")
    type_keys(app_window, "Al")
    assert app_window.backend.searchOf("material") == "Al"


def test_sort_menu(app_window):
    click(app_window, find(app_window, "sortButton"))
    assert find(app_window, "sortMenu").isVisible()
    click(app_window, find(app_window, "sort.name"))
    assert app_window.backend.sortOf("material") == "name" and not find(app_window, "sortMenu").isVisible()
    titles = visible_titles(app_window)
    assert titles == sorted(titles, key=str.casefold)


def test_row_click_selects_and_arrow_moves(app_window):
    b = app_window.backend
    b.setExplorerView("details")                     # 矢印キーで動くのは詳細の表示（行の一覧）
    process()
    ids = [b.materials.row(i)["id"] for i in range(b.materials.rowCount())]
    click(app_window, find(app_window, "row." + ids[1]))
    assert list(b.selection) == [ids[1]]
    key(app_window, Qt.Key_Down)
    assert list(b.selection) == [ids[2]]
    key(app_window, Qt.Key_Up)
    assert list(b.selection) == [ids[1]]


def test_create_button_and_count(app_window):
    b = app_window.backend
    n = b.materials.rowCount()
    assert text_of(find(app_window, "countText")) == f"{n} 件"
    click(app_window, find(app_window, "createButton"))
    assert b.materials.rowCount() == n + 1
    b.currentKind = "result"
    process()
    assert not find(app_window, "setupFrame").isVisible()       # 分析には部品棚が無い


def test_ctrl_n_creates_for_current_kind(app_window):
    b = app_window.backend
    n = b.beams.rowCount()
    key(app_window, "Alt+2")
    key(app_window, "Ctrl+N")
    assert b.beams.rowCount() == n + 1


def test_delete_and_undo_keys(app_window):
    b = app_window.backend
    n = b.materials.rowCount()
    click(app_window, find(app_window, "row." + b.materials.row(0)["id"]))
    key(app_window, Qt.Key_Delete)
    assert b.materials.rowCount() == n - 1
    key(app_window, "Ctrl+Z")
    assert b.materials.rowCount() == n
    key(app_window, "Ctrl+Y")
    assert b.materials.rowCount() == n - 1


def test_ctrl_a_selects_all_but_not_while_typing(app_window):
    b = app_window.backend
    key(app_window, "Ctrl+A")
    assert len(b.selection) == b.materials.rowCount()
    click(app_window, find(app_window, "row." + b.materials.row(0)["id"]))
    assert len(b.selection) == 1
    find(app_window, "search").forceActiveFocus()
    process()
    key(app_window, "Ctrl+A")                       # 欄の中の全選択。一覧は変わらない
    assert len(b.selection) == 1


def test_typing_keeps_delete_for_the_field(app_window):
    b = app_window.backend
    click(app_window, find(app_window, "row." + b.materials.row(0)["id"]))
    n = b.materials.rowCount()
    type_into(app_window, find(app_window, "search"), "YAG")
    key(app_window, Qt.Key_Backspace)
    key(app_window, Qt.Key_Delete)                  # 欄の中の文字を消すだけ。選んだ材料は消さない
    assert app_window.backend.searchOf("material") == "YA"
    assert len(b.ws.materials) == n


def test_duplicate_past_run_into_new_sequence(app_window_with_history):
    """実行済みのバッチは左の履歴に 1 行。行のボタンで、その条件の新しいシーケンス（タブ）を作る。"""
    app = app_window_with_history
    b = app.backend
    run = next(h for h in b.seq.history if h["state"] == "done")
    row = find(app, "run." + run["id"])
    from PySide6.QtCore import QPointF
    QTest.mouseMove(app.win, row.mapToScene(QPointF(row.width() / 2, row.height() / 2)).toPoint())
    process()
    btn = next(it for it in find_all(app, "runAction") if it.isVisible())
    assert btn.property("text") == "複製"
    n = len(b.ws.calcs)
    click(app, btn)
    assert len(b.ws.calcs) == n + 1 and b.seq.current().title.endswith("の複製")


# ---- Ctrl+K ----

def test_palette_flow(app_window):
    key(app_window, "Ctrl+K")
    p = find(app_window, "palette")
    assert p.isVisible()
    type_keys(app_window, "テーマ")
    key(app_window, Qt.Key_Return)
    assert app_window.backend.themeMode in ("light", "dark") and not p.isVisible()


def test_palette_escape_returns_focus(app_window):
    s = find(app_window, "search")
    s.forceActiveFocus()
    process()
    key(app_window, "Ctrl+K")
    assert find(app_window, "palette").isVisible()
    key(app_window, Qt.Key_Escape)
    assert not find(app_window, "palette").isVisible()
    assert app_window.win.activeFocusItem() is not None
    type_keys(app_window, "x")
    assert app_window.backend.searchOf("material") == "x"


def test_palette_ctrl_k_toggles_and_blocks_other_keys(app_window):
    key(app_window, "Ctrl+K")
    key(app_window, "Alt+3")                         # パレットの下の画面は動かさない
    assert app_window.backend.currentKind == "material"
    key(app_window, "Ctrl+K")
    assert not find(app_window, "palette").isVisible()


def test_palette_confirm_needs_second_enter(open_app, backend_fake):
    b = backend_fake
    b._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=2.0, **k)
    cid = b.createCalcs([mid(b)], [next(iter(b.ws.beams))])
    assert b.run.start(cid) == ""
    wait(300)
    app = open_app(b)
    key(app, "Ctrl+K")
    type_keys(app, "中止")
    items = palette_groups(app)[0]["items"]
    assert any(i["id"] == "run.cancel" for i in items)
    key(app, Qt.Key_Return)                           # 1 回目：確認の文言に変わるだけ
    assert fake(app).calls["cancel"] == 0 and find(app, "palette").isVisible()
    assert palette_groups(app)[0]["items"][0]["text"] == "もう一度 Enter で中止"
    key(app, Qt.Key_Return)
    wait(200)
    assert fake(app).calls["cancel"] == 1 and not find(app, "palette").isVisible()


def test_palette_open_command_selects_object(app_window):
    key(app_window, "Ctrl+K")
    type_keys(app_window, "YAG")
    key(app_window, Qt.Key_Return)
    b = app_window.backend
    assert [t for t in visible_titles(app_window) if t == "YAG"] and len(b.selection) == 1


# ---- テーマ ----

def test_theme_binding(app_window):
    app_window.backend.themeMode = "dark"
    process()
    assert theme(app_window).property("dark") is True and theme(app_window).property("followSystem") is False
    app_window.backend.themeMode = "light"
    process()
    assert theme(app_window).property("dark") is False
    app_window.backend.themeMode = "system"
    process()
    assert theme(app_window).property("followSystem") is True


# ---- 設定 ----

def test_first_run_opens_settings(app_window_no_srim, tmp_path):
    a = app_window_no_srim
    assert find(a, "settingsView").isVisible()
    set_text(a, find(a, "settings.srim_dir"), str(tmp_path))
    assert "TRIM.exe" in text_of(find(a, "settings.srim_dir.problem"))


def test_settings_ok_path_shows_usable(open_app, backend):
    from srim_studio.core.platform import SETUP_FILES
    srim = backend._cfg.work_dir + "_srim"
    from pathlib import Path
    p = Path(srim)
    (p / "Data").mkdir(parents=True)
    (p / "SRIM-Setup").mkdir()
    (p / "TRIM.exe").write_bytes(b"")
    (p / "Data" / "ATOMDATA").write_bytes(b"")
    for f in SETUP_FILES:
        (p / "SRIM-Setup" / f).write_bytes(b"")
    a = open_app(backend)
    set_text(a, find(a, "settings.srim_dir"), str(p))
    assert text_of(find(a, "settings.srim_dir.problem")) == "使えます"
    assert backend.srimOk
    assert text_of(find(a, "settings.srim_dir.problem")) == "使えます"


def test_settings_no_draw_toggle(open_app, backend_fake):
    from srim_studio.core import nodraw
    from srim_studio.core.config import config_dir
    b = backend_fake
    a = open_app(b)
    click(a, find(a, "statusSrim"))
    tog = find(a, "settings.no_draw")
    assert tog.property("checked") is True and "まだ確かめていません" in text_of(find(a, "settings.no_draw.status"))
    assert not find(a, "statusNoDraw").isVisible()
    click(a, tog)
    assert b._cfg.no_draw is False and load_config().no_draw is False and tog.property("checked") is False
    assert b.noDraw["state"] == "off"
    vp = config_dir() / nodraw.CHECK_FILE
    nodraw.save_verdict(vp, nodraw.identity(b._cfg.srim_dir), False, "確認で結果が一致しませんでした")
    click(a, tog)                                           # 入れ直すと確かめ直す（前の食い違いを消す）
    assert b._cfg.no_draw is True and b.noDraw["state"] == "unchecked"
    nodraw.save_verdict(vp, nodraw.identity(b._cfg.srim_dir), False, "確認で結果が一致しませんでした")
    b.noDrawChanged.emit()
    process()
    assert "一致しませんでした" in text_of(find(a, "settings.no_draw.status")) and find(a, "statusNoDraw").isVisible()


def test_settings_pick_button_uses_dialog(open_app, backend, monkeypatch, tmp_path):
    from srim_studio.app import backend as bmod
    monkeypatch.setattr(bmod, "_dialog_folder", lambda *a, **k: str(tmp_path / "newout"))
    a = open_app(backend)
    click(a, find(a, "settings.out_dir.pick"))
    assert backend._cfg.out_dir == str(tmp_path / "newout")
    assert text_of(find(a, "settings.out_dir.problem")) == "使えます"


def _scroll_into_view(item):
    """設定の画面は縦に長いので、item が見える位置まで Flickable を動かす。"""
    from PySide6.QtCore import QPointF
    f = item.parentItem()
    while f is not None and f.property("contentY") is None:
        f = f.parentItem()
    y = item.mapToItem(f.property("contentItem"), QPointF(0, 0)).y()
    f.setProperty("contentY", max(0.0, y - 40))
    process()


def test_settings_theme_and_policy(open_app, backend):
    a = open_app(backend)
    from PySide6.QtCore import QPointF
    seg = find(a, "settings.theme")
    _scroll_into_view(seg)
    p = seg.mapToScene(QPointF(seg.width() * 0.95, seg.height() / 2)).toPoint()    # 暗い
    QTest.mouseClick(a.win, Qt.LeftButton, Qt.NoModifier, p)
    process()
    assert backend.themeMode == "dark"
    seg = find(a, "settings.ed_policy")
    _scroll_into_view(seg)
    p = seg.mapToScene(QPointF(seg.width() * 0.9, seg.height() / 2)).toPoint()
    QTest.mouseClick(a.win, Qt.LeftButton, Qt.NoModifier, p)
    process()
    assert backend._cfg.ed_policy == "auto"


def test_settings_tab_hides_inspector_and_close(app_window_no_srim):
    a = app_window_no_srim
    assert find(a, "settingsView").isVisible() and not find(a, "inspector").isVisible()   # 初回は SRIM の場所から
    click(a, find(a, "settingsClose"))
    assert not [i for i in find_all(a, "settingsView") if i.isVisible()]
    assert find(a, "inspector").isVisible()                              # design/reel：材料の段は右（参照の欄）が既定で開く


def test_status_bar_srim_opens_settings(app_window):
    assert not [i for i in find_all(app_window, "settingsView") if i.isVisible()]
    click(app_window, find(app_window, "statusSrim"))
    assert find(app_window, "settingsView").isVisible()
    app_window.backend.currentKind = "calc"                  # 種類を変えると設定を閉じる
    process()
    assert not [i for i in find_all(app_window, "settingsView") if i.isVisible()]


# ---- ステータスバー ----

def test_status_bar_idle(app_window):
    a = app_window
    assert text_of_status(a, "statusConcurrency") == "並列数上限 2"
    assert not find(a, "statusCancel").isVisible()


def test_status_bar_concurrency_after_estimate(app_window, qtbot):
    b = app_window.backend
    cid = b.createCalcs([mid(b)], [next(iter(b.ws.beams))])
    b.select("calc", cid[0], "single")
    with qtbot.waitSignal(b.run.estimateDone, timeout=5000):
        assert b.run.estimate(cid) == ""
    process()
    assert "2 / 2" in text_of_status(app_window, "statusConcurrency")
    assert "並列数" in text_of_status(app_window, "statusConcurrency")
    assert find(app_window, "statusEstimate").isVisible()


def test_cancel_needs_two_clicks(app_window_running):
    a = app_window_running
    click(a, find(a, "statusCancel"))
    assert fake(a).calls["cancel"] == 0
    assert "中止する（TRIM を止めます）" in button_text(find(a, "statusCancel"))
    click(a, find(a, "statusCancel"))
    wait(200)
    assert fake(a).calls["cancel"] == 1


def test_cancel_confirmation_expires(app_window_running):
    a = app_window_running
    click(a, find(a, "statusCancel"))
    wait(4300)
    assert button_text(find(a, "statusCancel")) == "中止"
    click(a, find(a, "statusCancel"))
    assert fake(a).calls["cancel"] == 0                      # また 1 回目から


def test_status_bar_running_items(app_window_running):
    a = app_window_running
    assert find(a, "statusRemaining").isVisible() and find(a, "statusCancel").isVisible()
    assert "1 件" in text_of_status(a, "statusRunning")


def text_of_status(app, name):
    item = find(app, name)
    texts = [it.property("text") for it in walk(item) if it.inherits("QQuickText") and it.isVisible()]
    return "".join(t for t in texts if t)


def button_text(btn):
    return btn.property("text")


# ---- 通知 ----

def test_notice_shows_and_dismiss_on_new(app_window):
    b = app_window.backend
    b._notify("テスト通知", "info")
    process()
    n = find(app_window, "notice")
    assert n.isVisible() and "テスト通知" in text_of_status(app_window, "notice")


# ---- 起動・規約 ----

def test_run_loads_main(qapp, backend, monkeypatch, qml_env):
    from PySide6.QtWidgets import QApplication
    from srim_studio.app import main as m
    monkeypatch.setattr(m, "Backend", lambda: backend)
    monkeypatch.setattr(QApplication, "exec", lambda self=None: 0)
    assert m.run() == 0
    assert qml_env.messages == []


def test_qml_exists_slot(backend):
    assert backend.qmlExists("views/SettingsView.qml") and not backend.qmlExists("views/NoSuchView.qml")
    assert not backend.qmlExists("../app/backend.py")


def test_count_where(backend_fake):
    b = backend_fake
    b.createCalcs([mid(b)], [next(iter(b.ws.beams))])
    assert b.calcs.countWhere("state", "未見積もり") == 1 and b.calcs.countWhere("state", "完了") == 0


def test_no_raw_style_literals():
    for f in QML_DIR.rglob("*.qml"):
        if f.name == "Theme.qml":
            continue
        s = f.read_text(encoding="utf-8")
        assert not re.search(r'#[0-9A-Fa-f]{3,8}\b|Qt\.rgba\(|font\.pixelSize:\s*\d', s), f.name


# ---- 見た目の修正（第 1 回レビュー）----

def sub_texts(source_text, role_extra=""):
    """MixedText を描き、下付き（本文より小さい）で描かれた断片を返す。"""
    from qt_helpers import load_inline
    item = load_inline(f'import QtQuick\nimport components\nMixedText {{ text: "{source_text}"; {role_extra} }}')
    size = item.property("size")
    return [t.property("text") for t in walk(item)
            if t.inherits("QQuickText") and t.property("font").pixelSize() < size]


def test_subscript_only_in_real_formulas(qml_env):
    assert sub_texts("F82H", "formulas: false") == []          # 名前としての F82H
    assert sub_texts("Al2O3") == ["2", "3"]
    assert sub_texts("SiO2 (film)") == ["2"]
    assert sub_texts("7.87 g/cm3") == []                       # 単位の数字は下げない
    assert sub_texts("3 MeV Si → Al2O3") == ["2", "3"]
    assert sub_texts("Ca(OH)2") == ["2"]


def test_material_density_and_long_subtitle(app_window):
    b = app_window.backend
    rows = {b.materials.row(i)["title"]: b.materials.row(i) for i in range(b.materials.rowCount())}
    assert "g/cm³" in rows["SiO2"]["subtitle"] and "g/cm3" not in rows["SiO2"]["subtitle"]
    f82h = rows["F82H"]
    assert f82h["titleIsFormula"] is False and rows["SiO2"]["titleIsFormula"] is True
    assert " 他 " in f82h["subtitle"] and f82h["subtitle"].endswith("g/cm³")     # 密度は省かれない
    b.setExplorerView("details")
    b.setSearch("material", "F82H")                   # 一覧の見えている範囲に出す
    process()
    row = find(app_window, "row." + f82h["id"])
    assert find_in(row, "subtitle").width() <= row.width() - 24


def find_in(item, name):
    return next(i for i in walk(item) if i.objectName() == name)


def test_list_row_elides_subtitle(qml_env):
    from qt_helpers import load_inline
    row = load_inline('import QtQuick\nimport components\nListRow { width: 200; title: "SiO2"; '
                      'subtitle: "Fe, Cr, W, C, V, Si, Mn, N, Ni, Ta, 7.87 g/cm"; trailing: "3"; trailingUnit: "µm" }', (300, 100))
    sub = find_in(row, "subtitle")
    shown = [t.property("text") for t in walk(sub) if t.inherits("QQuickText")]
    assert sub.width() <= 200 - 24 and "…" in "".join(shown)


def test_ctrl_z_in_field_edits_the_field_not_the_app(app_window):
    b = app_window.backend
    click(app_window, find(app_window, "row." + b.materials.row(0)["id"]))
    key(app_window, Qt.Key_Delete)
    assert b.canUndo
    n = len(b.ws.materials)
    type_into(app_window, find(app_window, "search"), "Zr")
    key(app_window, "Ctrl+Z")
    assert len(b.ws.materials) == n and b.canUndo           # アプリの取り消しは走らない
    assert b.searchOf("material") != "Zr"                   # 欄の中の取り消し


def test_settings_blocks_delete_and_esc_closes(app_window):
    b = app_window.backend
    click(app_window, find(app_window, "row." + b.materials.row(0)["id"]))
    click(app_window, find(app_window, "statusSrim"))
    n = len(b.ws.materials)
    key(app_window, Qt.Key_Delete)
    assert len(b.ws.materials) == n
    key(app_window, Qt.Key_Escape)
    assert not [i for i in find_all(app_window, "settingsView") if i.isVisible()]
    assert b.currentKind == "material"


def test_preexisting_notice_times_out(open_app, backend_fake):
    from PySide6.QtCore import QObject
    backend_fake._notify("起動時の知らせ", "info")
    a = open_app(backend_fake)
    assert find(a, "notice").isVisible()
    assert a.win.findChild(QObject, "noticeTimer").property("running") is True


# ---- SRIM を取り込む（R31） ----

def _fake_srim_tree(p):
    from srim_studio.core.platform import SETUP_FILES
    (p / "Data").mkdir(parents=True)
    (p / "Data" / "ATOMDATA").write_bytes(b"")
    (p / "SRIM-Setup").mkdir()
    for f in SETUP_FILES:
        (p / "SRIM-Setup" / f).write_bytes(b"")
    (p / "TRIM.exe").write_bytes(b"MZ")
    return p


def _wait_import(b, timeout=10.0):
    import time
    t0 = time.time()
    while b.srimImport["state"] == "running" and time.time() - t0 < timeout:
        process()
        wait(20)
    process()


def test_first_run_lists_candidates_and_imports_inline(open_app, backend, tmp_path):
    src = _fake_srim_tree(tmp_path / "Docs" / "SRIM")
    backend._find_candidates = lambda: [{"path": str(src), "kind": "folder", "ok": True, "note": ""}]
    a = open_app(backend)
    assert find(a, "settingsView").isVisible()                     # SRIM が無いので設定から始まる
    click(a, find(a, "settings.srimImport.candidate.0"))
    _wait_import(backend)
    from srim_studio.core.srimimport import import_target
    assert backend.srimImport["state"] == "done" and "取り込みました" in text_of(find(a, "settings.srimImport.status"))
    assert backend._cfg.srim_dir == str(import_target()) and backend.srimOk
    assert text_of(find(a, "settings.srim_dir.problem")) == "使えます"
    assert (src / "TRIM.exe").read_bytes() == b"MZ"                # 元はそのまま


def test_import_unsupported_file_shows_message(open_app, backend, monkeypatch, tmp_path):
    from srim_studio.app import backend as bmod
    exe = tmp_path / "SRIM-2013-Std.exe"
    exe.write_bytes(b"MZ")
    monkeypatch.setattr(bmod, "_dialog_file", lambda title, flt: str(exe))
    a = open_app(backend)
    click(a, find(a, "settings.srimImport.pickZip"))
    _wait_import(backend)
    assert backend.srimImport["state"] == "failed" and "自己解凍形式" in text_of(find(a, "settings.srimImport.status"))
    assert not backend.srimOk


def test_import_refused_while_running(backend):
    backend._run._state = "running"
    assert "最中は取り込めません" in backend.importSrim("C:/somewhere")
    backend._run._state = "idle"


def test_settings_shows_imported_copy_when_config_empty(open_app, backend):
    from srim_studio.core.srimimport import import_target
    _fake_srim_tree(import_target())
    backend._refresh_srim()
    a = open_app(backend)
    assert backend.settings["srim_dir"]["value"] == str(import_target()) and backend.srimOk
