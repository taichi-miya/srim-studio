"""3 計算の分割の絵・待ちの帯・ステータスバーのスクリーンショット（チュートリアルを見ての修正点 22〜30・52・53）。

使い方: python scripts/screenshot_calc.py [出力フォルダ（既定 docs/screenshots）]
  偽の Runner・offscreen（SRIM は動かさない）。両テーマで calc_{light,dark}_{name}.png を書く：
  threads1・threads4・threads16（見積もる前のバッチ。並列数に絵が付いてくる）、estimating（見積もりの段の印と経過、ステータスバーの模式図）、
  conc_auto_unmeasured・conc_auto・conc_manual（並列数のおまかせと手動。_1280 は狭い窓）、
  running（列ごとにイオンが積もる・残り秒・Tips のカード）、done（結果を見る）、degrader（種類ごとの列と箔）、empty（バッチの無いタブ）。
  Tips は tests/fixtures/tips_sample.json（試験用の見本。本物の Tips は本人が srim_studio/data/tips.json に足す）。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "scripts")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_SCALE_FACTOR", "2")
os.environ["SRIM_STUDIO_TIPS"] = str(ROOT / "tests" / "fixtures" / "tips_sample.json")

import pytest  # noqa: E402

if __name__ != "__main__":
    from screenshot_ia2 import _atomdata, _wait  # noqa: E402
    from test_ui_shell import find, open_app, process  # noqa: E402,F401

THEMES = ["light", "dark"]


def _out() -> Path:
    p = Path(os.environ.get("SRIM_STUDIO_SHOT_DIR") or ROOT / "docs" / "screenshots")
    p.mkdir(parents=True, exist_ok=True)
    return p


@pytest.fixture
def capp(qapp, tmp_path, monkeypatch, open_app):
    import conftest
    from fakes import FakeRunner
    from test_tutorial_app import _fake_srim
    srim = _fake_srim(tmp_path)
    b = conftest._build_backend(tmp_path, monkeypatch, _atomdata(), str(srim))
    b._cfg.workers = 16
    b._runner_factory = lambda *a, **k: FakeRunner(*a, best_conc=8, **k)
    sio2 = next(m for m in b.ws.materials.values() if m.name == "SiO2")
    sio2.layers[0].width_um = 3.0
    bid = next(iter(b.ws.beams))
    cid = b.createCalcs([sio2.id], [bid])[0]
    b.edit("calc", [cid], "n_ions", "30000")
    b.ids = {"calc": cid, "beam": bid, "mat": sio2.id}
    app = open_app(b)
    app.backend = b
    return app


def _shot(app, theme: str, name: str, settle: int = 600) -> None:
    app.backend.themeMode = theme
    process(settle)
    app.win.setProperty("noticeShown", False)
    process(100)
    assert app.win.grabWindow().save(str(_out() / f"calc_{theme}_{name}.png"))


def _scroll_to(app, name):
    it = find(app, name)
    flick = it.parentItem()
    while flick is not None and flick.property("contentY") is None:
        flick = flick.parentItem()
    flick.setProperty("contentY", max(0, it.mapToItem(flick.property("contentItem"), 0, 0).y() - 8))
    process(100)


@pytest.mark.parametrize("theme", THEMES)
def test_threads(capp, theme, qml_env):
    b = capp.backend
    b.step = 2
    b.select("calc", b.ids["calc"], "single")
    for n in (1, 4, 16):
        b.seq.setThreads([b.ids["calc"]], n)
        process(400)
        _scroll_to(capp, "calc.splitRow")
        _shot(capp, theme, f"threads{n}")
    b.seq.setThreads([b.ids["calc"]], 4)
    capp.win.setWidth(1280)                         # 狭い窓：イオン数・分割実行・並列数・要約が 1 行に収まるか
    capp.win.setHeight(800)
    process(400)
    _scroll_to(capp, "calc.splitRow")
    _shot(capp, theme, "threads4_1280")
    capp.win.setWidth(1440)
    capp.win.setHeight(900)
    assert qml_env.messages == []


@pytest.mark.parametrize("theme", THEMES)
def test_advice(capp, theme, qml_env):
    """このPCに合う並列数：測った速さ（このPCに近い形の見本の曲線）と、バッチの大きさ（30,000 個と 3,000 個）で変わる本数。"""
    from test_calc_advice import ENTRY, _measured
    b = capp.backend
    cid = b.ids["calc"]
    b.step = 2
    b.select("calc", cid, "single")
    _measured(b, cid, ENTRY)
    for n, name in ((30000, "advice_30000"), (3000, "advice_3000")):
        b.edit("calc", [cid], "n_ions", str(n))
        b.seq.setThreads([cid], 16)
        process(400)
        _scroll_to(capp, "calc.splitRow")
        if n == 3000:
            from test_ui_shell import click
            click(capp, find(capp, "calc.advice.why"))
        _shot(capp, theme, name)
    b.edit("calc", [cid], "n_ions", "30000")
    assert qml_env.messages == []


@pytest.mark.parametrize("theme", THEMES)
def test_conc_modes(capp, theme, qml_env):
    """並列数のおまかせと手動（2026-12-15）：まだ速さが無いおまかせ（絵は分けない）・測ったあとのおまかせ・手動。1440 と 1280。"""
    from test_calc_advice import ENTRY, _measured
    b = capp.backend
    cid = b.ids["calc"]
    b.step = 2
    b.select("calc", cid, "single")
    b.seq.setThreads([cid], 0)
    for w, h, suf in ((1440, 900, ""), (1280, 800, "_1280")):
        capp.win.setWidth(w)
        capp.win.setHeight(h)
        b._speeds = lambda: {}
        b.seq.setThreads([cid], 0)
        process(400)
        _scroll_to(capp, "calc.splitRow")
        _shot(capp, theme, "conc_auto_unmeasured" + suf)
        _measured(b, cid, ENTRY)
        b._refresh()
        process(400)
        _scroll_to(capp, "calc.splitRow")
        _shot(capp, theme, "conc_auto" + suf)
        b.seq.setThreads([cid], 5)
        process(400)
        _scroll_to(capp, "calc.splitRow")
        _shot(capp, theme, "conc_manual" + suf)
    capp.win.setWidth(1440)
    capp.win.setHeight(900)
    b.seq.setThreads([cid], 0)
    assert qml_env.messages == []


@pytest.mark.parametrize("theme", THEMES)
def test_estimating_running_done(capp, theme, qml_env):
    from fakes import FakeRunner
    b = capp.backend
    cid = b.ids["calc"]
    b.step = 2
    b.select("calc", cid, "single")
    b.seq.setThreads([cid], 8)
    b._runner_factory = lambda *a, **k: FakeRunner(*a, best_conc=8, step_sec=6.0, **k)
    assert b.run.estimate([cid]) == ""
    _wait(lambda: b.run.phase == "trial", 5000)
    process(1500)
    _shot(capp, theme, "estimating", settle=300)
    b.run.cancel()
    _wait(lambda: b.run.state == "idle", 15000)
    b._runner_factory = lambda *a, **k: FakeRunner(*a, best_conc=8, step_sec=0.05, **k)
    assert b.run.estimate([cid]) == ""
    _wait(lambda: b.run.state == "idle" and b.run.previewFor(cid).get("ok") is True)
    b._runner_factory = lambda *a, **k: FakeRunner(*a, best_conc=8, step_sec=4.0, sec_per_ion=0.02, **k)
    assert b.seq.runBatches([cid]) == ""
    _wait(lambda: b.run.state == "running" and b.run.progress >= 0.5, 20000)
    process(800)
    _shot(capp, theme, "running", settle=300)
    capp.win.setWidth(1280)                         # 狭い窓：ステータスバーの項目が重ならないか
    capp.win.setHeight(800)
    process(400)
    _shot(capp, theme, "running_1280", settle=200)
    capp.win.setWidth(1440)
    capp.win.setHeight(900)
    b.run.cancel()
    _wait(lambda: b.run.state == "idle", 20000)
    assert qml_env.messages == []


@pytest.mark.parametrize("theme", THEMES)
def test_done(capp, theme, qml_env):
    from fakes import FakeRunner
    b = capp.backend
    cid = b.ids["calc"]
    b._runner_factory = lambda *a, **k: FakeRunner(*a, best_conc=8, step_sec=0.05, **k)
    b.step = 2
    b.select("calc", cid, "single")
    assert b.seq.runBatches([cid]) == ""
    _wait(lambda: b.ws.calcs[cid].state == "done" and b.run.state == "idle" and b.seq._queue is None)
    b.select("calc", cid, "single")
    process(300)
    _shot(capp, theme, "done")
    assert qml_env.messages == []


@pytest.mark.parametrize("theme", THEMES)
def test_degrader_and_empty(capp, theme, qml_env):
    b = capp.backend
    did = b.degraders.createFromPreset("kasada-18")
    assert b.degraders.attach(b.ids["beam"], did) == ""
    cid = b.createCalcs([b.ids["mat"]], [b.ids["beam"]])[0]
    b.step = 2
    b.select("calc", cid, "single")
    process(400)
    _scroll_to(capp, "calc.lanesBlock")
    _shot(capp, theme, "degrader")
    b.degraders.attach(b.ids["beam"], "")
    b.seq.newSequence()
    b._sel["calc"] = []
    b._sync_selection()
    b.step = 2
    _shot(capp, theme, "empty")
    assert qml_env.messages == []


@pytest.mark.parametrize("theme", THEMES)
def test_settings_tips(capp, theme, qml_env):
    """設定 → Tips：NotebookLM の出力（癖ごと）を貼り付けたところ。読めたカード・注意・取り込まないカード・同じ見出し。"""
    from test_tips import PASTE, _scroll_into_view
    from test_ui_shell import click
    b = capp.backend
    b.tipStore.commit("## はじき出しは連鎖する\n古い本文\n出典: 古い出典", [])
    b.settingsRequested.emit()
    process(200)
    _scroll_into_view(find(capp, "settings.tips"))
    click(capp, find(capp, "settings.tips.paste"))
    find(capp, "settings.tips.input").setProperty("text", PASTE)
    process(500)
    _scroll_into_view(find(capp, "settings.tips.summary"))
    _shot(capp, theme, "settings_tips")
    b.tipStore.clearUser()
    assert qml_env.messages == []


def main() -> int:
    if len(sys.argv) > 1:
        os.environ["SRIM_STUDIO_SHOT_DIR"] = str(Path(sys.argv[1]).resolve())
    os.chdir(ROOT)
    return pytest.main([__file__, "-q", "-p", "conftest", "-p", "no:cacheprovider",
                        "-o", "python_files=screenshot_calc.py", "--rootdir", str(ROOT)])


if __name__ == "__main__":
    sys.exit(main())
