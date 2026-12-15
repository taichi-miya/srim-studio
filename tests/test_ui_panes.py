"""ペインの幅と右の欄の出し方（design/reel、本人決定 2026-12-12）。

- 窓が 1440 px 以上：右の欄（インスペクター・参照の欄）は横に並べる（中央が狭くなる）。
- 1440 px 未満：右の欄は中央の上に重ねて出す（中央は狭くならず、押した欄が動かない）。既定は閉じていて、欄を押すか切り替えで開く。
- 左（履歴）と右の欄は、内側の縁のつまみで幅を変えられる（ダブルクリック・Enter で既定、←→ でも、幅は設定に残る）。
"""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtTest import QTest
from test_ui_shell import app_window, click, find, key, no_qt_messages, open_app, process, theme  # noqa: F401

from srim_studio.core.config import load_config


def _mid(b, name="SiO2"):
    return next(m.id for m in b.ws.materials.values() if m.name == name)


def _rect(it) -> QRectF:
    return it.mapRectToScene(QRectF(0, 0, it.width(), it.height()))


def _resize(app, w, h):
    app.win.resize(w, h)
    process(150)


def _material(app):
    b = app.backend
    b.step = 0
    b.select("material", _mid(b), "single")
    process(150)
    return b


def _drag(app, item, dx):
    c = _rect(item).center().toPoint()
    QTest.mousePress(app.win, Qt.LeftButton, Qt.NoModifier, c)
    for i in range(1, 6):
        QTest.mouseMove(app.win, c + QPointF(dx * i / 5, 0).toPoint())
        process(10)
    QTest.mouseRelease(app.win, Qt.LeftButton, Qt.NoModifier, c + QPointF(dx, 0).toPoint())
    process(80)


# ---- 1440 未満は重ねて出す ----

def test_overlay_below_1440_center_and_field_stay(app_window):
    app = app_window
    _resize(app, 1280, 800)
    b = _material(app)
    center = find(app, "center")
    assert b.inspectorShown is False                       # 狭い窓では、材料の段でも右の欄は既定で閉じる
    assert center.width() == 1280 - 272 - 1
    dens = find(app, "material.density.0")
    before = _rect(dens)
    click(app, dens)                                       # 文献の候補がある欄を押す → 右の欄が重なって開く
    process(150)
    insp = find(app, "inspectorCard")
    assert insp.isVisible() and b.inspectorShown
    assert center.width() == 1280 - 272 - 1                # 中央は狭くならない
    after = _rect(dens)
    assert abs(after.x() - before.x()) <= 12 and abs(after.y() - before.y()) <= 12
    card = _rect(insp)
    assert card.right() <= 1280 and card.left() > center.x()
    for name in ("material.pickBeam", "inspectorToggle"):  # 主ボタンと開閉のボタンは覆わない
        assert not card.intersects(_rect(find(app, name))), name
    assert find(app, "inspectorBlocker").isVisible()       # 重ねた欄の空いたところを押しても、下の中央には届かない


def test_overlay_close_keeps_saved_choice(app_window):
    app = app_window
    _resize(app, 1280, 800)
    b = _material(app)
    click(app, find(app, "material.density.0"))
    assert b.inspectorShown
    click(app, find(app, "inspectorToggle"))               # 重ねた欄を閉じる
    assert not b.inspectorShown
    assert "0" not in (b._ui().get("inspector") or {})     # 覗いただけなので、広い窓での開閉の記憶は変えない
    _resize(app, 1440, 900)
    assert b.inspectorShown                                # 1440 では今までどおり横に並べて開いている
    center, card = find(app, "center"), find(app, "inspectorCard")
    assert center.width() == 1440 - 272 - 378 - 2
    assert not _rect(center).intersects(_rect(card))


def test_overlay_opens_with_ctrl_i_and_closes_with_escape(app_window):
    app = app_window
    _resize(app, 1280, 800)
    b = _material(app)
    key(app, "Ctrl+I")
    assert b.inspectorShown and find(app, "inspectorCard").isVisible()
    assert find(app, "center").width() == 1280 - 272 - 1
    key(app, "Escape")
    assert not b.inspectorShown
    assert "0" not in (b._ui().get("inspector") or {})     # 狭い窓の開け閉めは、広い窓の記憶に書かない
    _resize(app, 1440, 900)
    assert b.inspectorShown                                # 1440 では材料の段の参照の欄は既定どおり開いている


def test_overlay_only_for_fields_with_candidates(app_window):
    """狭い窓では、厚さ・化学式など候補の無い欄を押しても右の欄は開かない（編集中の中央を覆わない）。"""
    app = app_window
    _resize(app, 1280, 800)
    b = _material(app)
    for name in ("material.width.0", "material.formula.0"):
        click(app, find(app, name))
        process(100)
        assert not b.inspectorShown, name
    click(app, find(app, "material.density.0"))
    assert b.inspectorShown
    click(app, find(app, "material.formula.0"))          # 候補の無い欄に移ると閉じる（厚さの欄は重ねた欄の下）
    process(100)
    assert not b.inspectorShown


def test_overlay_never_covers_primary_buttons(app_window):
    """1280 で右の欄を開いても、どの段の主ボタンと右上の開閉のボタンも覆わない。"""
    app = app_window
    _resize(app, 1280, 800)
    b = app.backend
    cid = b.createCalcs([_mid(b)], [next(iter(b.ws.beams))])[0]
    b.seq.addToSequence([cid])
    for step, name in ((0, "material.pickBeam"), (1, "beam.makeCalc"), (2, "calc.primary"), (3, "seq.runAll")):
        b.step = step
        if step == 0:
            b.select("material", _mid(b), "single")
        if step >= 2:
            b.select("calc", cid, "single")
        b.setInspectorShown(True)
        process(120)
        card = _rect(find(app, "inspectorCard"))
        assert find(app, "inspectorCard").isVisible(), step
        for n in (name, "inspectorToggle"):
            assert not card.intersects(_rect(find(app, n))), (step, n)


def test_overlay_keeps_analysis_export_clear(app_window, tmp_path, make_result_dir, qtbot):
    from test_ui_result import _load
    app = app_window
    _resize(app, 1280, 800)
    _load(app, tmp_path, make_result_dir, qtbot, ["20240928_SiO2_Si_3MeV"])
    b = app.backend
    assert not b.inspectorShown                            # 1280 の分析は図を全幅に（右の欄は既定で閉じる）
    key(app, "Ctrl+I")
    card = _rect(find(app, "inspectorCard"))
    assert find(app, "inspectorCard").isVisible()
    for n in ("analysis.export", "inspectorToggle"):
        assert not card.intersects(_rect(find(app, n))), n


def test_side_by_side_at_exactly_1440(app_window):
    app = app_window
    b = _material(app)
    assert app.win.width() == 1440 and b.inspectorShown
    before = _rect(find(app, "material.density.0"))
    key(app, "Ctrl+I")
    key(app, "Ctrl+I")
    assert find(app, "center").width() == 1440 - 272 - 378 - 2
    assert abs(_rect(find(app, "material.density.0")).x() - before.x()) <= 1


# ---- つまみで幅を変える ----

def test_left_splitter_drag_clamp_persist_reset(app_window):
    app = app_window
    hist, split = find(app, "history"), find(app, "leftSplitter")
    assert hist.width() == 272 and split.isVisible()
    _drag(app, split, 60)
    assert hist.width() == 332 and find(app, "center").x() == 333
    assert load_config().left_pane_width == 332
    _drag(app, split, -600)                                # 最小で止まる
    assert hist.width() == 220 and load_config().left_pane_width == 220
    _drag(app, split, 900)                                 # 最大で止まる（右の欄を横に並べていても、中央の最小幅を残す）
    t = theme(app)
    assert hist.width() == min(t.property("collectionMax"), 1440 - t.property("centerMin") - t.property("inspectorMin"))
    QTest.mouseDClick(app.win, Qt.LeftButton, Qt.NoModifier, _rect(split).center().toPoint())
    process(80)
    assert hist.width() == 272 and load_config().left_pane_width == 0


def test_left_splitter_keyboard(app_window):
    app = app_window
    split, hist = find(app, "leftSplitter"), find(app, "history")
    split.forceActiveFocus()
    process()
    key(app, "Right")
    assert hist.width() == 288
    key(app, "Ctrl+Alt+Left")
    key(app, "Ctrl+Alt+Left")
    assert hist.width() == 256 and load_config().left_pane_width == 256
    key(app, "Return")
    assert hist.width() == 272


def test_left_collapsed_hides_splitter_and_keeps_width(app_window):
    app = app_window
    _drag(app, find(app, "leftSplitter"), 40)
    key(app, "Ctrl+B")
    assert not find(app, "leftSplitter").isVisible() and find(app, "center").x() == 57
    assert load_config().left_pane_width == 312
    key(app, "Ctrl+B")
    assert find(app, "history").width() == 312


def test_right_splitter_side_by_side(app_window):
    app = app_window
    _material(app)
    card, center = find(app, "inspectorCard"), find(app, "center")
    split = find(app, "rightSplitter")
    assert split.isVisible() and card.width() == 368
    _drag(app, split, -60)                                 # 左へ動かすと右の欄が広がる
    assert card.width() == 428 and center.width() == 1440 - 272 - 438 - 2
    assert load_config().right_pane_width == 438
    _drag(app, split, 400)                                 # 窓の中で（最小で止まる）
    assert card.width() == theme(app).property("inspectorMin") - 10      # 最小
    _drag(app, split, -900)                                # 最大：中央の最小幅 640 を残す
    assert center.width() >= theme(app).property("centerMin")
    QTest.mouseDClick(app.win, Qt.LeftButton, Qt.NoModifier, _rect(split).center().toPoint())
    process(80)
    assert card.width() == 368 and load_config().right_pane_width == 0


def test_right_splitter_overlay_width(app_window):
    app = app_window
    _resize(app, 1280, 800)
    _material(app)
    click(app, find(app, "material.density.0"))
    card, center = find(app, "inspectorCard"), find(app, "center")
    w0, cw = card.width(), center.width()
    _drag(app, find(app, "rightSplitter"), -60)
    assert card.width() == w0 + 60 and center.width() == cw     # 重ねた欄の幅も変えられる。中央は動かない
    assert load_config().right_pane_width == 378 + 60


def test_pane_widths_survive_restart(open_app, backend_fake):
    """幅は設定（config.json）に残り、次に開いたときもその幅で出る。壊れた値は読まない。"""
    import json

    from srim_studio.core.config import config_path, save_config
    app = open_app(backend_fake)
    _drag(app, find(app, "leftSplitter"), 24)
    _material(app)
    _drag(app, find(app, "rightSplitter"), -30)
    cfg = load_config()
    assert (cfg.left_pane_width, cfg.right_pane_width) == (296, 408)
    backend_fake._cfg.left_pane_width, backend_fake._cfg.right_pane_width = cfg.left_pane_width, cfg.right_pane_width
    app2 = open_app(backend_fake)                         # 開き直す（設定から読んだ幅）
    _material(app2)
    assert find(app2, "history").width() == 296 and find(app2, "inspectorCard").width() == 408 - 10
    save_config(cfg)
    data = json.loads(config_path().read_text(encoding="utf-8"))
    data.update(left_pane_width=-5, right_pane_width="wide")
    config_path().write_text(json.dumps(data), encoding="utf-8")
    assert (load_config().left_pane_width, load_config().right_pane_width) == (0, 0)
