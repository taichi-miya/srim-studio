"""情報設計 v2 の画面のスクリーンショット（offscreen、偽の Runner。SRIM は動かさない）。

使い方: python scripts/screenshot_ia2.py [出力フォルダ（既定 docs/screenshots）]
  両テーマ × 準備の 4 段（材料・ビーム・計算 4・計算 16・シーケンス）・分析・設定を
  ia2_{light,dark}_{material,library,beam,calc4,calc16,calc_inspector,sequence,sequence_inspector,analysis,settings}.png に書く（docs/mockups/ia2/ と同じ 2 倍の画素）。
  元素のデータは SRIM_STUDIO_SRIM_DIR（無ければ %LOCALAPPDATA%\\SRIMStudio\\SRIM-2013）の ATOMDATA を読むだけ。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_SCALE_FACTOR", "2")
_REAL_LOCAL = os.environ.get("LOCALAPPDATA", "")     # conftest が差し替える前の場所（ATOMDATA を読むだけ）

import pytest  # noqa: E402

if __name__ != "__main__":
    from test_ui_shell import open_app, process  # noqa: E402,F401

THEMES = ["light", "dark"]


def _out() -> Path:
    p = Path(os.environ.get("SRIM_STUDIO_SHOT_DIR") or ROOT / "docs" / "screenshots")
    p.mkdir(parents=True, exist_ok=True)
    return p


def _atomdata():
    from srim_studio.core.elements import load_atomdata
    d = os.environ.get("SRIM_STUDIO_SRIM_DIR") or str(Path(_REAL_LOCAL) / "SRIMStudio" / "SRIM-2013")
    p = Path(d) / "Data" / "ATOMDATA"
    return load_atomdata(p if p.is_file() else ROOT / "tests" / "fixtures" / "ATOMDATA_mini")


def _wait(pred, ms=15000):
    from qt_helpers import wait
    t = 0
    while not pred() and t < ms:
        wait(50)
        t += 50
    assert pred()


@pytest.fixture
def ia2(qapp, tmp_path, monkeypatch, open_app):
    """見本と同じ並びの状態：2 層の「被覆 SiO₂」、エネルギー系列のシーケンス（2 グループ）、実行の履歴 3 件。"""
    import conftest
    from srim_studio.core.workspace import BeamObj, CalcObj, LayerSpec, MaterialObj, new_id
    srim = tmp_path / "srim"
    (srim / "Data").mkdir(parents=True)
    (srim / "SRIM-Setup").mkdir()
    (srim / "TRIM.exe").write_bytes(b"")
    (srim / "Data" / "ATOMDATA").write_bytes(b"")
    from srim_studio.core.platform import SETUP_FILES
    for f in SETUP_FILES:
        (srim / "SRIM-Setup" / f).write_bytes(b"")
    b = conftest._build_backend(tmp_path, monkeypatch, _atomdata(), str(srim))
    b._cfg.workers = 16
    ws = b.ws
    pre = {m.name: m for m in ws.materials.values()}
    coat = MaterialObj(new_id("m"), "被覆 SiO2", [LayerSpec(pre["8YSZ"].layers[0].material, 0.6),
                                                 LayerSpec(pre["SiO2"].layers[0].material, 2.4)])
    ws.materials = {coat.id: coat, **ws.materials}
    for m, t in (("SiO2", 3.0), ("Al2O3", 3.0)):
        pre[m].layers[0].width_um = t
    si3 = next(iter(ws.beams.values()))
    beams = {"3": si3}
    for e, ion in ((1000.0, "Si"), (5000.0, "Si"), (1000.0, "Au")):
        bo = BeamObj(new_id("b"), ion, None, e)
        ws.beams[bo.id] = bo
        beams[f"{e / 1000:g}{ion}"] = bo
    s = b.seq.current()
    s.title = "エネルギー系列"
    # 実行の履歴（完了した実行）：Al₂O₃ の厚さ系列・4 材料の比較
    hist = []
    for title, specs in (("4 材料の比較", [("SiO2", "3"), ("Al2O3", "3"), ("YAG", "3"), ("8YSZ", "3")]),
                         ("Al2O3 の厚さ系列", [("Al2O3", "1Si"), ("Al2O3", "3"), ("Al2O3", "5Si")])):
        ids = []
        for mname, bk in specs:
            c = CalcObj(new_id("c"), pre[mname].id, beams[bk].id, n_ions=2000, created_at="2026-12-11T10:00:00")
            ws.calcs[c.id] = c
            ids.append(c.id)
        hist.append((title, ids))
    b._refresh()
    for title, ids in hist:
        sid = b.seq.newSequence()
        b.seq.rename(sid, title)
        b.seq.addToSequence(ids)
        assert b.seq.runAll() == ""
        _wait(lambda: all(ws.calcs[i].state == "done" for i in ids) and b.run.state == "idle" and b.seq._queue is None)
        b.seq.closeTab(sid)
    b.seq.openTab(s.id)
    # このタブのバッチ：グループ 1 エネルギー 3 点（被覆 SiO₂）、グループ 2 材料を比べる、未配置 1 件
    ids1, ids2 = [], []
    for bk in ("1Si", "3", "5Si"):
        ids1 += b.createCalcs([coat.id], [beams[bk].id])
    for mname in ("SiO2", "Al2O3", "8YSZ"):
        ids2 += b.createCalcs([pre[mname].id], [si3.id])
    loose = b.createCalcs([pre["SiO2"].id], [beams["1Au"].id])
    for c in ids1 + ids2:
        ws.calcs[c].threads = 4 if c in ids1 else 16
    ws.calcs[ids2[2]].calc, ws.calcs[ids2[2]].n_ions, ws.calcs[ids2[2]].threads = 2, 5000, 8
    ws.calcs[loose[0]].n_ions = 10000
    b.seq.addToSequence(ids1)
    g = b.seq.current().groups[0]
    g.title = "エネルギー 3 点"
    b.seq.addToSequence(ids2)
    g2 = b.seq.groupBatches(ids2)
    b.seq.renameGroup(g2, "材料を比べる")
    b._refresh()
    with_speed = ids1 + ids2[:2] + loose
    b.run.estimate(with_speed)
    _wait(lambda: b.run.state == "idle" and all(b._state_label(ws.calcs[i]) == "見積もり済み" for i in with_speed))
    b.select("material", coat.id, "single")
    b.select("beam", si3.id, "single")
    b.ids = {"coat": coat.id, "ids1": ids1, "ids2": ids2, "si3": si3.id, "hist": hist}
    app = open_app(b)
    app.backend = b
    return app


def _shot(app, theme: str, name: str) -> None:
    app.backend.themeMode = theme
    process(600)
    app.win.setProperty("noticeShown", False)      # 準備の途中の一言（見積もりが終わりました など）は写さない
    process(100)
    assert app.win.grabWindow().save(str(_out() / f"ia2_{theme}_{name}.png"))


@pytest.mark.parametrize("theme", THEMES)
def test_steps(ia2, theme, qml_env):
    b = ia2.backend
    b.step = 0
    b.select("material", b.ids["coat"], "single")
    _shot(ia2, theme, "material")
    b.goToBeams()
    b.select("beam", b.ids["si3"], "single")
    _shot(ia2, theme, "beam")
    b.step = 2
    b.select("calc", b.ids["ids1"][1], "single")
    b.seq.setThreads([b.ids["ids1"][1]], 4)
    process(400)
    _shot(ia2, theme, "calc4")
    b.seq.setThreads([b.ids["ids1"][1]], 16)
    process(400)
    _shot(ia2, theme, "calc16")
    b.seq.setThreads([b.ids["ids1"][1]], 4)
    b.step = 3
    b.select("calc", b.ids["ids1"][1], "single")
    _shot(ia2, theme, "sequence")
    b.setInspectorShown(True)                       # インスペクターはどの段でも開ける（段ごとに覚える）
    _shot(ia2, theme, "sequence_inspector")
    b.setInspectorShown(False)
    b.step = 2
    b.setInspectorShown(True)
    _shot(ia2, theme, "calc_inspector")
    b.setInspectorShown(False)
    b.step = 0
    from test_ui_shell import find
    find(ia2, "explorer").setProperty("source", "library")
    _shot(ia2, theme, "library")
    find(ia2, "explorer").setProperty("source", "workspace")
    assert qml_env.messages == []


@pytest.mark.parametrize("theme", THEMES)
def test_analysis_and_settings(ia2, theme, qml_env):
    b = ia2.backend
    h = b.seq.history
    first = h[0]["batches"][0]["resultId"]
    b.openResult(first, 0)
    b.openResult(h[1]["batches"][0]["resultId"], 0)
    b.openResult(first, 0)
    b.analysis.setPhi("1e16")
    process(600)
    _shot(ia2, theme, "analysis")
    b.settingsRequested.emit()
    process(200)
    from srim_studio.app.qmlcheck import walk
    sec = next(it for it in walk(ia2.win.contentItem()) if it.objectName() == "settings.runSection")
    flick = sec.parentItem()
    while flick is not None and flick.property("contentY") is None:
        flick = flick.parentItem()
    flick.setProperty("contentY", max(0, sec.mapToItem(flick.property("contentItem"), 0, 0).y() - 420))
    _shot(ia2, theme, "settings")
    assert qml_env.messages == []


def main() -> int:
    if len(sys.argv) > 1:
        os.environ["SRIM_STUDIO_SHOT_DIR"] = str(Path(sys.argv[1]).resolve())
    os.chdir(ROOT)
    return pytest.main([__file__, "-q", "-p", "conftest", "-p", "no:cacheprovider",
                        "-o", "python_files=screenshot_ia2.py", "--rootdir", str(ROOT)])


if __name__ == "__main__":
    sys.exit(main())
