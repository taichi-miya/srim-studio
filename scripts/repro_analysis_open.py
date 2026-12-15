"""分析を開いたときの空白（指摘 1-9）と、取り込んだ結果を選べない（指摘 3-1）を、偽の Runner で再現して確かめる。

使い方: python scripts/repro_analysis_open.py [出力フォルダ（既定 docs/screenshots）]
  チュートリアルの段 1.9・3.1 と、ふつうの作業（結果なし・結果あり）で、分析に切り替えて左の「取り込んだ結果」を押す。
  そのときの選択・分析の状態を標準出力に、画面を repro_*.png に書く。利用者のデータには触らない。
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QT_SCALE_FACTOR"] = "1"
os.environ["SRIM_STUDIO_TUTORIAL_PROMPT"] = "0"
TMP = Path(tempfile.mkdtemp(prefix="srim_repro_"))
os.environ["LOCALAPPDATA"] = str(TMP / "localappdata")
os.environ["USERPROFILE"] = str(TMP / "home")
os.environ.pop("SRIM_STUDIO_SRIM_DIR", None)


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "screenshots"
    out.mkdir(parents=True, exist_ok=True)
    from PySide6.QtCore import QMetaObject, QPointF, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv)
    from fakes import FakeRunner
    from qt_helpers import wait
    from tutorial_helpers import atom_tutorial

    from srim_studio.app import backend as bmod
    from srim_studio.app.main import build_engine
    from srim_studio.app.qmlcheck import load_fonts, walk
    from srim_studio.core.config import Config
    from srim_studio.core.platform import SETUP_FILES
    from srim_studio.core.workspace import Workspace
    load_fonts()
    srim = TMP / "srim"
    (srim / "Data").mkdir(parents=True)
    (srim / "SRIM-Setup").mkdir()
    (srim / "TRIM.exe").write_bytes(b"")
    (srim / "Data" / "ATOMDATA").write_bytes(b"")
    for f in SETUP_FILES:
        (srim / "SRIM-Setup" / f).write_bytes(b"")
    bmod.find_candidates = lambda: []
    ws = Workspace(TMP / "ws" / "workspace.json")
    ws.seed()
    cfg = Config(srim_dir=str(srim), work_dir=str(TMP / "work"), out_dir=str(TMP / "out"), workers=2)
    b = bmod.Backend(ws, cfg, atom_tutorial(), runner_factory=FakeRunner)
    engine = build_engine(b)
    win = engine.rootObjects()[0]
    win.resize(1440, 900)
    wait(500)

    def find(name):
        return next((it for it in walk(win.contentItem()) if it.objectName() == name), None)

    def state(tag):
        loose = [r["title"] for r in b.seq.looseResults]
        res = find("resultView")
        empty = find("result.empty")
        print(f"[{tag}] mode={b.mode} sel={[x[-24:] for x in b.selection]} valid={b.analysis.valid} err={b.analysis.error!r} "
              f"loose={loose} resultView={'yes' if res is not None and res.isVisible() else 'no'} "
              f"emptyText={(empty.property('text') if empty is not None and empty.isVisible() else '')!r}")

    def shot(name, ms=600):
        wait(ms)
        ov = find("tourOverlay")
        if ov is not None:
            QMetaObject.invokeMethod(ov, "refresh")
        wait(200)
        p = out / f"repro_{name}.png"
        win.grabWindow().save(str(p))
        print("  ->", p.name)

    def click(item):
        p = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
        QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, p)
        wait(200)

    # 1) ふつうの作業：結果なしで分析へ
    b.mode = "analysis"
    wait(300)
    state("own, no results")
    shot("own_empty")

    # 2) チュートリアル 1.9：準備（材料の段）から Ctrl+2 で分析へ
    b.mode = "setup"
    b.tour.answerFirstLaunch("accepted")
    b.tour.start("1")
    b.tour._go(next(i for i, s in enumerate(b.tour._steps) if s["id"] == "1.9"))
    wait(300)
    QTest.keyClick(win, Qt.Key_2, Qt.ControlModifier)
    wait(400)
    state("tour 1.9 after Ctrl+2")
    shot("tour19_analysis")
    for r in b.seq.looseResults:
        it = find("looseResult." + r["id"])
        print("   loose row", r["title"], "visible" if it is not None and it.isVisible() else "missing")
    rid = b.tour.result_ids()["A.kp"]
    row = find("looseResult." + rid)
    if row is not None:
        click(row)
    state("tour 1.9 after click A.kp")
    shot("tour19_opened")
    rid_fc = b.tour.result_ids()["A.fc"]
    row = find("looseResult." + rid_fc)
    if row is not None:
        click(row)
    state("tour 1.9 after click A.fc (not the anchor)")

    # 3) チュートリアル 3.1
    b.tour.suspend()
    b.tour.start("3")
    b.tour._go(next(i for i, s in enumerate(b.tour._steps) if s["id"] == "3.1"))
    wait(300)
    b.mode = "analysis"
    wait(300)
    state("tour 3.1 analysis")
    shot("tour31_analysis")
    row = find("looseResult." + rid)
    if row is not None:
        click(row)
    state("tour 3.1 after click A.kp")
    shot("tour31_opened")
    b.tour.suspend()
    wait(300)
    state("after suspend")

    # 4) 起動し直し：出力先に結果があり、取り込んだ SRIM のフォルダもある作業を、新しい Backend で開く
    from fakes import write_result
    from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput
    si = TargetAtom("Si", 14, 28.0855, 1 / 3, 37.0, 2.0, 4.7)
    o = TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
    inp = TrimInput(Beam("Si", 14, 27.977, 3000.0), [Layer("SiO2", 30000.0, 2.65, [si, o])], 30000, calc=1, seed=1)
    write_result(TMP / "out", "20261201_SiO2_Si_3MeV", inp)
    write_result(TMP / "imported", "old_srim_run", inp)
    ws2 = Workspace(TMP / "ws2" / "workspace.json")
    ws2.seed()
    ws2.result_dirs = [str(TMP / "imported")]
    ws2.save()
    engine.deleteLater()
    b2 = bmod.Backend(ws2, cfg, atom_tutorial(), runner_factory=FakeRunner)
    engine2 = build_engine(b2)
    win2 = engine2.rootObjects()[0]
    win2.resize(1440, 900)
    b2.refreshResults()          # main.run と同じ（起動時に結果を読む）
    wait(800)
    b2.mode = "analysis"
    wait(800)
    print(f"[restart] results known={len(b2._results)} loose={[r['title'] for r in b2.seq.looseResults]} "
          f"valid={b2.analysis.valid}")
    p = out / "repro_restart_analysis.png"
    win2.grabWindow().save(str(p))
    print("  ->", p.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
