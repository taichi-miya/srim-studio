"""R41：3 計算・4 シーケンスの「やること」の段と、見積もりの窓の見本（docs/design/ia_v2.md §12.5）。

使い方: python scripts/screenshot_calc_redesign.py [出力フォルダ（既定 docs/screenshots）]
  offscreen・偽の Runner（SRIM は動かさない）。明るい・暗いの 2 つずつ、窓全体（1440 × 900。_1280 は 1280 × 800）：
    calc_redesign_{theme}_1_unestimated.png      いまの段は ③（「見積もる」だけが強調）
    calc_redesign_{theme}_1_unestimated_1280.png 狭い中央（分割の絵は ② の下）
    calc_redesign_{theme}_2_popup_running.png    見積もりの窓（段の印・進み具合・経過と残り・中止）
    calc_redesign_{theme}_3_popup_done.png       見積もりの窓（終わった：所要・判定・「④ 実行へ」）
    calc_redesign_{theme}_4_lead_run.png         「④ 実行へ」のあと（④ が淡く光り、帯の「実行」が強調）
    calc_redesign_{theme}_5_running.png          実行中（④ の進み具合・右の絵に点）
    calc_redesign_{theme}_6_popup_cancelled.png  見積もりを中止した窓
    calc_redesign_{theme}_7_sequence.png         4 シーケンス（未見積もり：② の「見積もる」が強調）
    calc_redesign_{theme}_8_sequence_ready.png   4 シーケンス（見積もり済み：帯の「すべて実行」が強調）
    calc_redesign_{theme}_9_popup_ng.png         見積もりの窓（突き抜けあり：「③ で飛跡を見る」）
    calc_redesign_{theme}_10_popup_failed.png    見積もりの窓（失敗：理由と次にすること）
    calc_redesign_{theme}_11_running_1280.png    狭い中央の実行中（分割の絵は ④ の下）
    calc_redesign_{theme}_12_done.png            終わったバッチ（全部済み・帯の「結果を見る」）
    calc_redesign_{theme}_13_multi.png           3 バッチを選んだとき（④ に順番と時刻・表）
    calc_redesign_{theme}_14_degrader.png        ディグレーダー付き（③ は飛ばし、絵は ② の下に幅いっぱい）
    calc_redesign_{theme}_15_tutorial_3_4.png    チュートリアル 3-4 で見積もりの窓が出ているところ
  動きは「動かす」（既定）。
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
    from test_ui_tutorial import tapp  # noqa: E402,F401


def _out() -> Path:
    p = Path(os.environ.get("SRIM_STUDIO_SHOT_DIR") or ROOT / "docs" / "screenshots")
    p.mkdir(parents=True, exist_ok=True)
    return p


def _shot(app, name: str) -> None:
    app.win.setProperty("noticeShown", False)
    process(150)
    assert app.win.grabWindow().save(str(_out() / f"calc_redesign_{name}.png"))


@pytest.fixture
def capp(qapp, tmp_path, monkeypatch, open_app):
    import conftest
    from fakes import FakeRunner
    from test_tutorial_app import _fake_srim
    b = conftest._build_backend(tmp_path, monkeypatch, _atomdata(), str(_fake_srim(tmp_path)))
    b._cfg.workers = 16
    b._runner_factory = lambda *a, **k: FakeRunner(*a, best_conc=8, **k)
    sio2 = next(m for m in b.ws.materials.values() if m.name == "SiO2")
    sio2.layers[0].width_um = 3.0
    beams = list(b.ws.beams)
    cid = b.createCalcs([sio2.id], [beams[0]])[0]
    b.edit("calc", [cid], "n_ions", "30000")
    b.ids = {"calc": cid, "mat": sio2.id, "beams": beams}
    app = open_app(b)
    app.backend = b
    return app


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_calc_page_and_popup(capp, theme, qml_env):
    from fakes import FakeRunner
    app, b = capp, capp.backend
    b.themeMode = theme
    cid = b.ids["calc"]
    b.step = 2
    b.select("calc", cid, "single")
    process(400)
    _shot(app, f"{theme}_1_unestimated")
    app.win.setWidth(1280)
    app.win.setHeight(800)
    process(400)
    _shot(app, f"{theme}_1_unestimated_1280")
    app.win.setWidth(1440)
    app.win.setHeight(900)
    process(300)

    # 見積もりの窓（見積もりの間）
    b._runner_factory = lambda *a, **k: FakeRunner(*a, best_conc=8, step_sec=6.0, **k)
    assert b.run.estimate([cid]) == ""
    _wait(lambda: b.run.phase == "trial", 20000)
    process(1500)
    assert find(app, "estimateDialog").property("phase") == "running"
    _shot(app, f"{theme}_2_popup_running")
    click_cancel = find(app, "estimateDialog.cancel")
    from test_ui_shell import click
    click(app, click_cancel)
    _wait(lambda: b.run.state == "idle", 20000)
    process(300)
    _shot(app, f"{theme}_6_popup_cancelled")
    click(app, find(app, "estimateDialog.close"))

    # 見積もりの窓（終わった）
    b._runner_factory = lambda *a, **k: FakeRunner(*a, best_conc=8, step_sec=0.05, **k)
    assert b.run.estimate([cid]) == ""
    _wait(lambda: find(app, "estimateDialog").property("phase") == "done", 20000)
    process(300)
    _shot(app, f"{theme}_3_popup_done")
    click(app, find(app, "estimateDialog.lead"))
    process(450)                 # 回して光らせている途中（220 ms で出て 0.7 秒置く）
    _shot(app, f"{theme}_4_lead_run")

    # 実行中
    b._runner_factory = lambda *a, **k: FakeRunner(*a, best_conc=8, step_sec=6.0, sec_per_ion=0.02, **k)
    assert b.seq.runBatches([cid]) == ""
    _wait(lambda: b.run.state == "running" and b.run.progress > 0.2, 20000)
    process(800)
    _shot(app, f"{theme}_5_running")
    b.run.cancel()
    _wait(lambda: b.run.state == "idle", 20000)
    assert qml_env.messages == []


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_sequence_page(capp, theme, qml_env):
    from fakes import FakeRunner
    app, b = capp, capp.backend
    b.themeMode = theme
    cid = b.ids["calc"]
    others = [m.id for m in b.ws.materials.values() if m.id != b.ids["mat"]][:2]
    more = b.createCalcs(others, b.ids["beams"][:1])
    b.seq.addToSequence([cid] + more)
    b.step = 3
    b.select("calc", cid, "single")
    process(400)
    _shot(app, f"{theme}_7_sequence")
    b._runner_factory = lambda *a, **k: FakeRunner(*a, best_conc=8, step_sec=0.05, **k)
    assert b.seq.estimateAll() == ""
    _wait(lambda: b.run.state == "idle" and find(app, "estimateDialog").property("phase") == "done", 20000)
    find(app, "estimateDialog").setProperty("phase", "hidden")
    process(300)
    _shot(app, f"{theme}_8_sequence_ready")
    assert qml_env.messages == []


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_more_states(capp, theme, qml_env):
    from fakes import FakeRunner
    from test_ui_shell import click
    app, b = capp, capp.backend
    b.themeMode = theme
    cid = b.ids["calc"]
    b.step = 2
    b.select("calc", cid, "single")
    process(300)
    dlg = find(app, "estimateDialog")
    b._runner_factory = lambda *a, **k: FakeRunner(*a, best_conc=8, step_sec=0.05, preview_ok=lambda i: False, **k)
    assert b.run.estimate([cid]) == ""
    _wait(lambda: dlg.property("phase") == "done", 20000)
    _shot(app, f"{theme}_9_popup_ng")
    click(app, find(app, "estimateDialog.close"))

    class Broken(FakeRunner):
        def estimate(self, jobs):
            raise RuntimeError("TRIM.exe が起動しません")
    b._runner_factory = lambda *a, **k: Broken(*a, **k)
    assert b.run.estimate([cid]) == ""
    _wait(lambda: dlg.property("phase") == "failed", 20000)
    _shot(app, f"{theme}_10_popup_failed")
    click(app, find(app, "estimateDialog.close"))

    b._runner_factory = lambda *a, **k: FakeRunner(*a, best_conc=8, step_sec=0.05, **k)
    assert b.run.estimate([cid]) == ""
    _wait(lambda: dlg.property("phase") == "done", 20000)
    click(app, find(app, "estimateDialog.close"))
    app.win.setWidth(1280)
    app.win.setHeight(800)
    b._runner_factory = lambda *a, **k: FakeRunner(*a, best_conc=8, step_sec=4.0, sec_per_ion=0.01, **k)
    assert b.seq.runBatches([cid]) == ""
    _wait(lambda: b.run.state == "running" and b.run.progress > 0.1, 20000)
    process(800)
    _shot(app, f"{theme}_11_running_1280")
    _wait(lambda: b.run.state == "idle", 60000)
    app.win.setWidth(1440)
    app.win.setHeight(900)
    process(600)
    _shot(app, f"{theme}_12_done")

    others = [m.id for m in b.ws.materials.values() if m.id != b.ids["mat"]][:2]
    more = b.createCalcs(others, b.ids["beams"][:1])
    b.select("calc", more[0], "single")
    b.select("calc", more[1], "toggle")
    b._runner_factory = lambda *a, **k: FakeRunner(*a, best_conc=8, step_sec=0.05, **k)
    assert b.run.estimate(more) == ""
    _wait(lambda: dlg.property("phase") == "done", 20000)
    from PySide6.QtCore import Q_ARG, QMetaObject
    QMetaObject.invokeMethod(dlg, "lead", Q_ARG("QVariant", "run"))     # 「④ 実行へ」と同じ（窓の大きさを変えたあとの押す位置に左右されない）
    process(1800)
    assert dlg.property("phase") == "hidden"
    from test_ui_shell import scroll_into_view
    t4 = find(app, "calc.table")
    scroll_into_view(t4)                       # ④ の表と順番が見える所（窓の大きさを変えたあとでも同じ絵にする）
    process(300)
    _shot(app, f"{theme}_13_multi")

    bid = b.ids["beams"][0]
    did = b.degraders.createFromPreset("kasada-18")
    assert b.degraders.attach(bid, did) == ""
    dc = b.createCalcs([b.ids["mat"]], [bid])[0]
    b.select("calc", dc, "single")
    process(500)
    _shot(app, f"{theme}_14_degrader")
    assert qml_env.messages == []


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_tutorial_estimate_popup(tapp, theme, qml_env):
    from fakes import FakeRunner
    from tutorial_helpers import wait_step
    app, b = tapp, tapp.backend
    app.backend = b
    b.themeMode = theme
    b._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=4.0, **k)
    assert b.tour.start("3") == ""
    b.tour.begin()
    b.tour._go(next(i for i, s in enumerate(b.tour._steps) if s["id"] == "3-4"))
    wait_step(b, "3-4")
    process(800)
    b.select("calc", b.tour._id("calc"), "single") if b.tour._id("calc") in b.ws.calcs else None
    process(300)
    assert b.run.estimate(list(b._sel["calc"])) == ""
    _wait(lambda: b.run.phase == "trial", 20000)
    process(1500)
    _shot(app, f"{theme}_15_tutorial_3_4")
    b.run.cancel()
    _wait(lambda: b.run.state == "idle", 20000)
    b.tour.suspend()


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if args:
        os.environ["SRIM_STUDIO_SHOT_DIR"] = str(Path(args[0]).resolve())
    os.chdir(ROOT)
    extra = [a for a in sys.argv[1:] if a.startswith("-")]
    return pytest.main([__file__, "-q", "-p", "conftest", "-p", "no:cacheprovider",
                        "-o", "python_files=screenshot_calc_redesign.py", "--rootdir", str(ROOT), *extra])


if __name__ == "__main__":
    sys.exit(main())
