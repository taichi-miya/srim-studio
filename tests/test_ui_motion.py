"""動きの修正（2026-12-15、本人がアプリを触っての指摘）。

1. チュートリアルの目印：スクロールすると縁が後から付いてきた（暗幕の切り抜きと縁が別々に、250 ms ごとの測り直しと 220 ms の補間で動いていた）。
   いまは縁も切り抜きも目印の位置に結び付いた 1 つの holes を読むので、スクロールしたその場で同じ所に来る。
2. 待ちの動き（「待つのがしんどい。くるくる回すとかだけでだいぶ違う」）：計算中の印が回る（動きを減らす設定では濃さが脈打つ）、
   見積もりの段の印・進みの分からない帯・実行中のビームの流れ。動くのは計算中だけで、終われば時計は止まる。
"""
from __future__ import annotations

import pytest
from PySide6.QtCore import QPointF, QRectF
from fakes import FakeRunner
from test_ui_shell import app_window, find, no_qt_messages, open_app, process, text_of  # noqa: F401
from test_ui_tutorial import overlay, settled, tapp  # noqa: F401
from tutorial_helpers import wait_step


def _rect(it) -> QRectF:
    p = it.mapToScene(QPointF(0, 0))
    return QRectF(p.x(), p.y(), it.width(), it.height())


def _flick_of(it):
    p = it.parentItem()
    while p is not None and p.property("contentY") is None:
        p = p.parentItem()
    return p


def _expected_hole(target, flick, pad=4) -> dict | None:
    """目印の見えている所（スクロールの枠で切った矩形）＋ pad。見えていなければ None。"""
    r = _rect(target).intersected(_rect(flick))
    if r.width() < 4 or r.height() < 4:
        return None
    return {"x": r.x() - pad, "y": r.y() - pad, "w": r.width() + 2 * pad, "h": r.height() + 2 * pad}


def _holes(app) -> list[dict]:
    v = overlay(app).property("holes")
    return v.toVariant() if hasattr(v, "toVariant") else v


def _frame(app) -> dict | None:
    from srim_studio.app.qmlcheck import walk
    fr = next((it for it in walk(overlay(app)) if it.objectName() == "tour.frame.0" and it.isVisible()), None)
    if fr is None:
        return None
    p = fr.mapToScene(QPointF(0, 0))
    return {"x": p.x(), "y": p.y(), "w": fr.width(), "h": fr.height()}


def _close(a: dict, b: dict, tol=0.51) -> bool:
    return all(abs(a[k] - b[k]) <= tol for k in ("x", "y", "w", "h"))


def _lum(img, x, y) -> float:
    c = img.pixelColor(int(x), int(y))
    return 0.2126 * c.red() + 0.7152 * c.green() + 0.0722 * c.blue()


@pytest.mark.parametrize("dark", [False, True])
def test_spotlight_moves_with_scroll_in_the_same_frame(tapp, dark):  # noqa: F811
    """3-3（イオン数の欄）：中央を 6 px ずつスクロールし、測り直しを待たずに毎回、縁＝目印の見えている所＝暗幕の切り抜き。
    描いた絵でも、切り抜きの左の縁のすぐ内側は暗くなく、すぐ外側は暗い。目印が上に隠れていくと縁も切れて縮み、隠れると消える。"""
    from test_ui_shell import theme
    app, b = tapp, tapp.backend
    theme(app).setProperty("followSystem", False)
    theme(app).setProperty("manualDark", dark)
    assert b.tour.start("3") == ""
    b.tour.begin()
    b.tour._go(next(i for i, s in enumerate(b.tour._steps) if s["id"] == "3-3"))
    wait_step(b, "3-3")
    settled(app)
    target = find(app, "calcView.ions")
    flick = _flick_of(target)
    assert flick is not None
    flick.setProperty("contentY", 0)
    process(50)
    top = _rect(target).y() - _rect(flick).y()
    scrim = find(app, "tour.scrim")
    seen_partial = seen_gone = False
    y = 0.0
    while y <= top + target.height() + 12:
        flick.setProperty("contentY", y)          # 測り直し（refresh）も待ち時間も挟まない
        want = _expected_hole(target, flick)
        hs = _holes(app)
        if want is None:
            assert hs == [] and _frame(app) is None, (y, hs)
            seen_gone = True
        else:
            assert len(hs) == 1 and _close(hs[0], want), (y, hs, want)
            fr = _frame(app)
            assert fr is not None and _close(fr, want), (y, fr, want)
            if want["h"] < target.height() + 8 - 1:
                seen_partial = True
        img = app.win.grabWindow()                 # 1 フレーム描く：暗幕もこのフレームで同じ切り抜き
        painted = scrim.property("painted")
        painted = painted.toVariant() if hasattr(painted, "toVariant") else painted
        assert painted == hs, (y, painted, hs)
        if want is not None and want["h"] >= 24:
            dpr = img.devicePixelRatio()
            mid = (want["y"] + want["h"] / 2) * dpr
            inside, outside = _lum(img, (want["x"] + 3) * dpr, mid), _lum(img, (want["x"] - 3) * dpr, mid)
            assert outside < inside * 0.88, (y, inside, outside)     # 外は暗幕で暗い（暗いテーマでも 1 割以上）
        y += 6
    assert seen_partial and seen_gone
    b.tour.suspend()


# ---- 2. 待ちの動き ----

def _motion_of(obj):
    from PySide6.QtQml import qmlEngine
    return qmlEngine(obj).singletonInstance("Theme", "Motion")


def _theme_of(obj):
    from PySide6.QtQml import qmlEngine
    return qmlEngine(obj).singletonInstance("Theme", "Theme")


def _child(root, name):
    from srim_studio.app.qmlcheck import walk
    return next(it for it in walk(root) if it.objectName() == name)


def _samples(get, n=4, ms=120):
    from qt_helpers import wait
    out = []
    for i in range(n):
        if i:
            wait(ms)
        out.append(get())
    return out


@pytest.mark.parametrize("reduce", [False, True])
def test_busy_mark_moves_only_while_active(qml_env, reduce):
    """印は active の間だけ時計を回して動く：ふだんは回り（1 周 1.2 秒）、動きを減らす設定では回らずに濃さが脈打つ。
    active を切ると時計は止まり、使う部品の数は 0 に戻る。"""
    from qt_helpers import load_inline, wait
    root = load_inline("import QtQuick\nimport components\nItem { width: 60; height: 60\n"
                       "  BusyMark { objectName: \"bm\"; size: 24 } }", size=(60, 60))
    theme, motion = _theme_of(root), _motion_of(root)
    theme.setProperty("reduceMotion", reduce)
    try:
        bm = _child(root, "bm")
        ring = _child(bm, "busyRing")
        wait(50)
        assert bm.property("moving") is True and motion.property("running") is True and motion.property("users") >= 1
        rot = _samples(lambda: ring.property("rotation"))
        op = _samples(lambda: ring.property("opacity"), ms=200)
        if reduce:
            assert set(rot) == {0.0} and len(set(round(o, 3) for o in op)) > 2 and min(op) >= 0.3
        else:
            assert len(set(round(r, 1) for r in rot)) == len(rot) and set(op) == {1.0}
        bm.setProperty("active", False)
        wait(50)
        assert bm.property("moving") is False and motion.property("users") == 0 and motion.property("running") is False
        t0 = motion.property("time")
        wait(150)
        assert motion.property("time") == t0                       # 止まった時計は進まない
    finally:
        theme.setProperty("reduceMotion", False)
    assert qml_env.messages == []


def test_progress_bar_sweeps_when_progress_is_unknown(qml_env):
    from qt_helpers import load_inline, wait
    root = load_inline("import QtQuick\nimport components\nItem { width: 300; height: 20\n"
                       "  ProgressBar { objectName: \"pb\"; width: 240; indeterminate: true } }", size=(300, 20))
    pb = _child(root, "pb")
    sweep = _child(pb, "progressSweep")
    xs = _samples(lambda: sweep.property("x"))
    assert pb.property("animating") is True and len(set(round(x, 1) for x in xs)) == len(xs)
    pb.setProperty("indeterminate", False)
    pb.setProperty("value", 0.5)
    pb.setProperty("moving", True)
    sheen = _child(pb, "progressSheen")
    assert len(set(round(x, 1) for x in _samples(lambda: sheen.property("x")))) > 2
    pb.setProperty("moving", False)
    wait(50)
    assert pb.property("animating") is False and _motion_of(root).property("users") == 0
    assert qml_env.messages == []


@pytest.fixture
def mrun(open_app, backend_fake):
    b = backend_fake
    b._cfg.workers = 8
    assert b.setSetting("motion", "full") == []
    return open_app(b)


def _dots(app):
    from srim_studio.app.qmlcheck import walk
    return [it for it in walk(_child(find(app, "calc.lanes"), "sceneFlow")) if it.objectName().startswith("ionDot.") and it.isVisible()]


def test_waits_keep_moving_and_stop_when_idle(mrun):
    """見積もり：いまの段の印が回り、流れる帯が動く。実行：数が変わらない間も、イオンの点が束を下り、残りの秒が 1 秒ごとに減る。
    窓を隠すと時計は止まり、出すと戻る。終わると、使う部品は 0・時計は止まる。"""
    from test_ui_calc_visual import _calc
    from tutorial_helpers import until
    app, b = mrun, mrun.backend
    motion = app.engine.singletonInstance("Theme", "Motion")
    cid = _calc(b, n=30000)
    b.step = 2
    b.select("calc", cid, "single")
    process(200)
    assert motion.property("users") == 0 and motion.property("running") is False      # 何も待っていなければ時計は止まっている
    b._runner_factory = lambda *a, **k: FakeRunner(*a, best_conc=4, step_sec=3.0, **k)
    assert b.run.estimate([cid]) == ""
    until(lambda: b.run.phase == "trial", 3000)
    process(300)
    now = find(app, "estimateStep.trial.busy")
    assert now.isVisible() and now.property("moving") is True
    assert find(app, "estimateDialog.progress").property("animating") is True and find(app, "statusBusy").property("moving") is True
    ring = _child(now, "busyRing")
    assert len(set(round(r, 1) for r in _samples(lambda: ring.property("rotation")))) > 2
    until(lambda: b.run.state == "idle", 10000)
    b._runner_factory = lambda *a, **k: FakeRunner(*a, best_conc=4, step_sec=4.0, sec_per_ion=0.01, **k)
    assert b.seq.runBatches([cid]) == ""
    until(lambda: b.run.state == "running" and b.run.progress > 0, 10000)
    process(300)
    flow = _child(find(app, "calc.lanes"), "sceneFlow")
    assert flow.property("moving") is True and len(_dots(app)) >= 4
    p0 = b.run.progress
    d0 = _dots(app)[0]
    ys = _samples(lambda: d0.property("y"), n=4, ms=100)
    assert b.run.progress == p0 and len(set(round(y, 1) for y in ys)) == len(ys)      # 進みが同じでも点は流れる
    assert find(app, "calc.progress").property("animating") is True
    rem = _samples(lambda: text_of(find(app, "statusRemainingText")), n=3, ms=1100)
    assert len(set(rem)) == 3, rem                                                       # 1 秒ごとに減る
    app.win.hide()
    process(100)
    assert motion.property("live") is False and motion.property("running") is False
    t0 = motion.property("time")
    process(200)
    assert motion.property("time") == t0
    app.win.show()
    process(200)
    assert motion.property("running") is True
    b.run.cancel()
    until(lambda: b.run.state == "idle", 10000)
    process(300)
    assert motion.property("users") == 0 and motion.property("running") is False


def test_reduced_motion_pulses_instead_of_spinning(mrun):
    """動きを減らす設定：印は回らずに濃さが脈打ち、ビームの点は流れずに止まる深さで濃さが脈打つ（それでも何かは動く）。"""
    from test_ui_calc_visual import _calc
    from tutorial_helpers import until
    app, b = mrun, mrun.backend
    assert b.setSetting("motion", "reduce") == [] and b.reduceMotion is True
    cid = _calc(b, n=30000)
    b.step = 2
    b.select("calc", cid, "single")
    b._runner_factory = lambda *a, **k: FakeRunner(*a, best_conc=4, step_sec=0.05, **k)
    assert b.run.estimate([cid]) == ""
    until(lambda: b.run.state == "idle", 10000)
    b._runner_factory = lambda *a, **k: FakeRunner(*a, best_conc=4, step_sec=4.0, **k)
    assert b.seq.runBatches([cid]) == ""
    until(lambda: b.run.state == "running" and b.run.progress > 0, 10000)
    process(300)
    ring = _child(find(app, "statusBusy"), "busyRing")
    assert set(_samples(lambda: ring.property("rotation"))) == {0.0}
    assert len(set(round(o, 3) for o in _samples(lambda: ring.property("opacity"), ms=200))) > 2
    d0 = _dots(app)[0]
    assert len(set(_samples(lambda: d0.property("y")))) == 1                          # 点は流れない
    assert len(set(round(o, 3) for o in _samples(lambda: d0.property("opacity"), ms=200))) > 2
    b.run.cancel()
    until(lambda: b.run.state == "idle", 10000)


def test_tabs_round_only_the_top_corners(app_window):
    """上端のタブ：上の 2 つの角だけ丸い（下は中央とつながる）。いま・ホバーの面は 1 枚の丸い矩形を下で切ったもの（重ね塗りしない）。"""
    from PySide6.QtCore import QPointF
    from PySide6.QtTest import QTest
    app, b = app_window, app_window.backend
    b.seq.newSequence()
    process(200)
    tabs = b.seq.tabs
    cur = find(app, "tab." + b.seq.currentId)
    other = find(app, "tab." + next(t["id"] for t in tabs if t["id"] != b.seq.currentId))
    shape = _child(cur, "tabShape")
    theme = app.engine.singletonInstance("Theme", "Theme")
    assert shape.property("radius") == theme.property("radiusS")
    clip = shape.parentItem()
    assert clip.property("clip") is True and shape.height() >= clip.height() + shape.property("radius")
    assert clip.height() == cur.height() - clip.y()                                     # いまのタブは下の線まで届く
    c = other.mapToScene(QPointF(other.width() / 2, other.height() / 2)).toPoint()
    QTest.mouseMove(app.win, c)
    process(200)
    oshape = _child(other, "tabShape")
    assert oshape.isVisible() and oshape.property("color").alpha() < 255                  # ホバーは淡い 1 枚
