"""待ちの動きとタブの角の見本（2026-12-15、本人がアプリを触っての指摘）。

使い方: python scripts/screenshot_motion.py [出力フォルダ（既定 docs/screenshots）]
  offscreen。動きは 200 ms ごとに 6 コマ撮って 1 枚に縦に並べる（コマ送りの帯。左に経過 ms）。
  偽の Runner（SRIM は動かさない）：
    motion_estimate_{light,dark}_{full,reduce}.png  見積もりの段の印（いまの段で回る）・流れる帯・経過の秒・ステータスバーの左
    motion_run_{light,dark}_{full,reduce}.png       実行中の分割の絵（イオンの点が束を下って試料へ入る）・進みの帯・残りの秒・ステータスバー
    motion_tabs_{light,dark}.png                    上端のタブ（上の 2 つの角だけ丸い。いま・ホバー・ふつう、1440 と 1280）
  本物の SRIM（環境変数 SRIM_STUDIO_SRIM_DIR があるときだけ。-m srim で選ぶ。起動した TRIM は Runner の cancel・wait で止める）：
    motion_srim_estimate_light.png・motion_srim_run_light.png
  動き（設定の「動き」）は full（回す）と reduce（動きを減らす：濃さが脈打つ）を明示して撮る（Windows の設定に左右されない）。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "scripts")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_SCALE_FACTOR", "1")
os.environ["SRIM_STUDIO_TIPS"] = str(ROOT / "tests" / "fixtures" / "tips_sample.json")

import pytest  # noqa: E402

if __name__ != "__main__":
    from screenshot_ia2 import _atomdata, _wait  # noqa: E402
    from test_ui_shell import find, open_app, process  # noqa: E402,F401

FRAMES, STEP_MS = 6, 200


def _out() -> Path:
    p = Path(os.environ.get("SRIM_STUDIO_SHOT_DIR") or ROOT / "docs" / "screenshots")
    p.mkdir(parents=True, exist_ok=True)
    return p


def _rect_of(items, pad=8):
    """部品（複数可）を囲む窓の中の矩形（論理 px）。"""
    from PySide6.QtCore import QPointF, QRectF
    r = QRectF()
    for it in items:
        p = it.mapToScene(QPointF(0, 0))
        r = r.united(QRectF(p.x(), p.y(), it.width(), it.height()))
    return r.adjusted(-pad, -pad, pad, pad)


def strip(app, regions, path: Path, frames=FRAMES, step_ms=STEP_MS) -> None:
    """regions（矩形のリスト）を step_ms ごとに frames コマ撮り、コマを縦に、領域を横に並べた 1 枚にする。"""
    from PySide6.QtCore import QPoint, QRect, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QPainter
    shots = []
    for i in range(frames):
        if i:
            process(step_ms)
        shots.append(app.win.grabWindow())
    dpr = shots[0].devicePixelRatio()
    rects = [QRect(int(r.x() * dpr), int(r.y() * dpr), int(r.width() * dpr), int(r.height() * dpr)) for r in regions]
    label_w, gap = int(64 * dpr), int(6 * dpr)
    W = label_w + sum(r.width() for r in rects) + gap * (len(rects) - 1)
    H = sum(max(r.height() for r in rects) + gap for _ in shots)
    out = QImage(W, H, QImage.Format_RGB32)
    out.fill(QColor("#808080"))
    p = QPainter(out)
    f = QFont("IBM Plex Mono")
    f.setPixelSize(int(12 * dpr))
    p.setFont(f)
    y = 0
    rh = max(r.height() for r in rects)
    for i, img in enumerate(shots):
        p.setPen(QColor("#FFFFFF"))
        p.drawText(QRect(0, y, label_w - 4, rh), Qt.AlignRight | Qt.AlignVCenter, f"{i * step_ms} ms")
        x = label_w
        for r in rects:
            p.drawImage(QPoint(x, y), img.copy(r))
            x += r.width() + gap
        y += rh + gap
    p.end()
    assert out.save(str(path)), path


def _motion(app, mode: str) -> None:
    assert app.backend.setSetting("motion", mode) == []
    process(50)


@pytest.fixture
def mapp(qapp, tmp_path, monkeypatch, open_app):
    import conftest
    from fakes import FakeRunner
    from test_tutorial_app import _fake_srim
    b = conftest._build_backend(tmp_path, monkeypatch, _atomdata(), str(_fake_srim(tmp_path)))
    b._cfg.workers = 16
    b._runner_factory = lambda *a, **k: FakeRunner(*a, best_conc=8, **k)
    sio2 = next(m for m in b.ws.materials.values() if m.name == "SiO2")
    sio2.layers[0].width_um = 3.0
    cid = b.createCalcs([sio2.id], [next(iter(b.ws.beams))])[0]
    b.edit("calc", [cid], "n_ions", "30000")
    b.ids = {"calc": cid}
    app = open_app(b)
    app.backend = b
    return app


def _scroll_to(app, name, above=8):
    it = find(app, name)
    flick = it.parentItem()
    while flick is not None and flick.property("contentY") is None:
        flick = flick.parentItem()
    flick.setProperty("contentY", max(0, it.mapToItem(flick.property("contentItem"), 0, 0).y() - above))
    process(100)


@pytest.mark.parametrize("motion", ["full", "reduce"])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_estimate_and_run_strips(mapp, theme, motion, qml_env):
    from fakes import FakeRunner
    app, b = mapp, mapp.backend
    b.themeMode = theme
    _motion(app, motion)
    cid = b.ids["calc"]
    b.step = 2
    b.select("calc", cid, "single")
    b.seq.setThreads([cid], 8)
    b._runner_factory = lambda *a, **k: FakeRunner(*a, best_conc=8, step_sec=8.0, **k)
    assert b.run.estimate([cid]) == ""
    _wait(lambda: b.run.phase == "trial", 5000)
    process(1200)
    app.win.setProperty("noticeShown", False)
    # R41：見積もりの段・経過・進み具合は見積もりの窓（真ん中）の中
    strip(app, [_rect_of([find(app, "calc.estimateSteps"), find(app, "calc.elapsed"), find(app, "estimateDialog.progress")]),
                _rect_of([find(app, "statusBusy"), find(app, "statusActivity")], pad=6)],
          _out() / f"motion_estimate_{theme}_{motion}.png")
    b.run.cancel()
    _wait(lambda: b.run.state == "idle", 20000)
    b._runner_factory = lambda *a, **k: FakeRunner(*a, best_conc=8, step_sec=0.05, **k)
    assert b.run.estimate([cid]) == ""
    _wait(lambda: b.run.state == "idle" and b.run.previewFor(cid).get("ok") is True)
    b._runner_factory = lambda *a, **k: FakeRunner(*a, best_conc=8, step_sec=6.0, sec_per_ion=0.02, **k)
    assert b.seq.runBatches([cid]) == ""
    _wait(lambda: b.run.state == "running" and b.run.progress > 0.2, 20000)
    process(600)
    app.win.setProperty("noticeShown", False)
    _scroll_to(app, "calc.wait")
    lanes = find(app, "calc.lanes")
    strip(app, [_rect_of([lanes], pad=0), _rect_of([find(app, "calc.runRow")]),
                _rect_of([find(app, "statusBusy"), find(app, "statusActivity")], pad=6)],
          _out() / f"motion_run_{theme}_{motion}.png")
    b.run.cancel()
    _wait(lambda: b.run.state == "idle", 20000)
    assert qml_env.messages == []


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_tabs(mapp, theme, qml_env):
    """上端のタブ：いま（面の色・上端の青い線が角に沿う）・ホバー・ふつう。1440 と 1280 を縦に並べる。"""
    from PySide6.QtCore import QPoint, QPointF, QRect
    from PySide6.QtGui import QColor, QImage, QPainter
    from PySide6.QtTest import QTest
    app, b = mapp, mapp.backend
    b.themeMode = theme
    for _ in range(2):
        b.seq.newSequence()
    process(200)
    tabs = b.seq.tabs
    b.seq.openTab(tabs[1]["id"])
    process(200)
    shots = []
    for w, h in ((1440, 900), (1280, 800)):
        app.win.setWidth(w)
        app.win.setHeight(h)
        process(300)
        hov = find(app, "tab." + tabs[2]["id"])
        c = hov.mapToScene(QPointF(hov.width() / 2, hov.height() / 2)).toPoint()
        QTest.mouseMove(app.win, c)
        process(200)
        img = app.win.grabWindow()
        dpr = img.devicePixelRatio()
        shots.append(img.copy(QRect(0, 0, int(w * dpr), int(80 * dpr))))
        QTest.mouseMove(app.win, QPoint(5, 500))
    out = QImage(max(s.width() for s in shots), sum(s.height() for s in shots) + 8, QImage.Format_RGB32)
    out.fill(QColor("#808080"))
    p = QPainter(out)
    y = 0
    for s in shots:
        p.drawImage(QPoint(0, y), s)
        y += s.height() + 8
    p.end()
    assert out.save(str(_out() / f"motion_tabs_{theme}.png"))
    app.win.setWidth(1440)
    app.win.setHeight(900)
    assert qml_env.messages == []


@pytest.mark.srim
def test_real_srim_strips(srim_dir, tmp_path, monkeypatch, qapp, open_app, trim_processes, qml_env):
    """本物の TRIM で見積もりと実行（SiO2 に 3 MeV Si、2,000 個 → 20,000 個）。動きは full。"""
    import conftest
    from srim_studio.core.elements import load_atomdata
    from srim_studio.core.scheduler import Runner
    before = trim_processes()
    b = conftest._build_backend(tmp_path, monkeypatch, load_atomdata(srim_dir / "Data" / "ATOMDATA"), str(srim_dir))
    b._cfg.workers = 4
    work = tmp_path / "trimwork"
    work.mkdir()
    b._cfg.work_dir = str(work)
    made = []

    def factory(*a, **k):
        r = Runner(*a, **k)
        made.append(r)
        return r
    b._runner_factory = factory
    app = open_app(b)
    try:
        _motion(app, "full")
        mid = next(m.id for m in b.ws.materials.values() if m.name == "SiO2")
        cid = b.createCalcs([mid], [next(iter(b.ws.beams))])[0]
        assert b.edit("calc", [cid], "n_ions", "2000") == ""
        b.step = 2
        b.select("calc", cid, "single")
        process(300)
        assert b.run.estimate([cid]) == ""
        _wait(lambda: b.run.phase in ("trial", "ladder"), 120000)
        process(800)
        app.win.setProperty("noticeShown", False)
        _scroll_to(app, "calc.wait")
        strip(app, [_rect_of([find(app, "calc.estimateSteps"), find(app, "calc.elapsed")]),
                    _rect_of([find(app, "statusBusy"), find(app, "statusActivity")], pad=6)],
              _out() / "motion_srim_estimate_light.png")
        _wait(lambda: b.run.state == "idle", 600000)
        assert b.edit("calc", [cid], "n_ions", "20000") == ""
        assert b.seq.runBatches([cid]) == ""
        _wait(lambda: b.run.state == "running", 120000)
        process(4000)
        app.win.setProperty("noticeShown", False)
        _scroll_to(app, "calc.wait")
        strip(app, [_rect_of([find(app, "calc.lanes")], pad=0), _rect_of([find(app, "calc.runRow")]),
                    _rect_of([find(app, "statusBusy"), find(app, "statusActivity")], pad=6)],
              _out() / "motion_srim_run_light.png", frames=6, step_ms=1000)
        b.run.cancel()
        _wait(lambda: b.run.state == "idle", 120000)
    finally:
        for r in made:
            try:
                r.cancel()
                r.wait(60)
            except Exception:  # noqa: BLE001
                pass
        b.run.shutdown(timeout=30)
    assert trim_processes() <= before


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if args:
        os.environ["SRIM_STUDIO_SHOT_DIR"] = str(Path(args[0]).resolve())
    os.chdir(ROOT)
    extra = [a for a in sys.argv[1:] if a.startswith("-")]
    return pytest.main([__file__, "-q", "-p", "conftest", "-p", "no:cacheprovider",
                        "-o", "python_files=screenshot_motion.py", "--rootdir", str(ROOT), *extra])


if __name__ == "__main__":
    sys.exit(main())
