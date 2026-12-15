"""チュートリアルの指摘の直し（app-fixes）の画面のスクリーンショット（offscreen、偽の Runner。SRIM は動かさない）。

使い方: python scripts/screenshot_fixes.py [出力フォルダ（既定 docs/screenshots）]
  fixes_{light,dark}_*.png を書く：分析の空の画面（結果なし・結果あり）、組成の at %・体積 %（1440 と 1280）、
  クイズの数値の欄（「1」で正解）、チュートリアルで例題を開いたところ、スクロールのバー（履歴・材料・結果）。
  利用者のデータには触らない（LOCALAPPDATA を一時フォルダにする）。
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
TMP = Path(tempfile.mkdtemp(prefix="srim_fix_shots_"))
os.environ["LOCALAPPDATA"] = str(TMP / "localappdata")
os.environ["USERPROFILE"] = str(TMP / "home")
os.environ.pop("SRIM_STUDIO_SRIM_DIR", None)


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "screenshots"
    out.mkdir(parents=True, exist_ok=True)
    from PySide6.QtCore import QMetaObject, QPointF, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    import srim_studio
    assert Path(srim_studio.__file__).resolve().parents[1] == ROOT, srim_studio.__file__
    app = QApplication.instance() or QApplication(sys.argv)
    from fakes import FakeRunner, write_result
    from qt_helpers import wait
    from tutorial_helpers import atom_tutorial

    from srim_studio.app import backend as bmod
    from srim_studio.app.main import build_engine
    from srim_studio.app.qmlcheck import load_fonts, walk
    from srim_studio.core.config import Config
    from srim_studio.core.platform import SETUP_FILES
    from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput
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
    wait(400)

    def find(name):
        return next((it for it in walk(win.contentItem()) if it.objectName() == name), None)

    def shot(name, ms=600):
        wait(ms)
        ov = find("tourOverlay")
        if ov is not None and ov.isVisible():
            QMetaObject.invokeMethod(ov, "refresh")
            wait(300)
        p = out / f"fixes_{name}.png"
        win.grabWindow().save(str(p))
        print(p.name)

    def click(item):
        p = item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint()
        QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, p)
        wait(150)

    def click_segment(seg, label):
        model = list(seg.property("model").toVariant())
        i = model.index(label)
        p = seg.mapToScene(QPointF(seg.width() * (i + 0.5) / len(model), seg.height() / 2)).toPoint()
        QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, p)
        wait(150)

    def set_text(item, text):
        from PySide6.QtCore import QCoreApplication, QEvent
        from PySide6.QtGui import QKeyEvent
        item.forceActiveFocus()
        wait(30)
        QTest.keyClick(win, Qt.Key_A, Qt.ControlModifier)
        for ch in text:
            if ch.isascii():
                QTest.keyClick(win, ch)
            else:
                for kind in (QEvent.KeyPress, QEvent.KeyRelease):
                    QCoreApplication.sendEvent(win, QKeyEvent(kind, 0, Qt.NoModifier, ch))
        QTest.keyClick(win, Qt.Key_Return)
        wait(100)

    def scroll_to(name):
        """name の部品が上に来るまで、それを含む Flickable を回す。"""
        t = find(name)
        fl = t.parentItem()
        while fl is not None and fl.property("contentY") is None:
            fl = fl.parentItem()
        y = t.mapToScene(QPointF(0, 0)).y() - fl.mapToScene(QPointF(0, 0)).y() + fl.property("contentY")
        fl.setProperty("contentY", max(0.0, min(y - 16, fl.property("contentHeight") - fl.height())))
        wait(100)

    themes = ("light", "dark")
    # 1) 分析の空の画面：結果なし
    for th in themes:
        b.themeMode = th
        b.mode = "analysis"
        shot(f"{th}_analysis_empty_none")
    # 2) 結果あり・何も選んでいない（起動時に読み込んだあと）
    si = TargetAtom("Si", 14, 28.0855, 1 / 3, 37.0, 2.0, 4.7)
    o = TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
    inp = TrimInput(Beam("Si", 14, 27.977, 3000.0), [Layer("SiO2", 30000.0, 2.65, [si, o])], 30000, calc=1, seed=1)
    for i in range(24):
        write_result(TMP / "out", f"2026120{i % 9 + 1}_SiO2_Si_{i}MeV", inp)
    b.refreshResults()
    wait(1500)
    for th in themes:
        b.themeMode = th
        shot(f"{th}_analysis_empty_pick")
    # 2b) 結果を開いたところ：中央・右の欄・左の履歴のスクロールのバー（中身があふれているときだけ）
    b.openLatestResult()
    b.analysis.setPhi("1e16")
    for th in themes:
        b.themeMode = th
        shot(f"{th}_scrollbars_analysis", 900)
    # 3) 組成：at % と体積 %
    b.themeMode = "light"
    b.mode = "setup"
    b.step = 0
    mid = next(m.id for m in b.ws.materials.values() if m.name == "SiO2")
    b.select("material", mid, "single")
    wait(300)
    click_segment(find("material.compMode"), "元素と比")
    click_segment(find("material.basis"), "at %")
    shot("light_material_atpct")
    bar = next(it for it in walk(find("materialView")) if it.inherits("QQuickScrollBar") and it.isVisible())
    QTest.mouseMove(win, bar.mapToScene(QPointF(bar.width() - 4, bar.height() / 3)).toPoint())
    shot("light_scrollbar_hover", 500)
    QTest.mouseMove(win, bar.mapToScene(QPointF(-300, bar.height() / 3)).toPoint())
    click_segment(find("material.basis"), "体積 %")
    wait(200)
    click(find("material.volume.add"))
    set_text(find("material.volume.row.1.formula"), "Al2O3")
    set_text(find("material.volume.row.0.vol"), "70")
    set_text(find("material.volume.row.1.vol"), "30")
    click(find("material.volume.add"))
    set_text(find("material.volume.row.2.formula"), "WO3")
    set_text(find("material.volume.row.2.vol"), "5")
    scroll_to("material.volume")
    for th in themes:
        b.themeMode = th
        shot(f"{th}_material_volume")
    b.themeMode = "light"
    win.resize(1280, 800)
    wait(300)
    scroll_to("material.volume")
    shot("light_material_volume_1280")
    win.resize(1440, 900)
    wait(300)
    # 4) クイズ：「1」で正解
    b.tour.start("1")
    b.tour._go(next(i for i, s in enumerate(b.tour._steps) if s["id"] == "1.q3"))
    wait(500)
    click(find("quiz.1-3.b.opt.3"))
    set_text(find("quiz.1-3.a.field"), "1")
    wait(300)
    shot("light_quiz_integer_ok")
    b.tour.suspend()
    # 5) チュートリアル 3.1：左のペインを閉じていても開いて、例題を押せる
    b.leftCollapsed = True
    b.tour.start("3")
    wait(300)
    b.mode = "analysis"
    shot("light_tutorial_31_list_open", 900)
    b.tour.suspend()
    return 0


if __name__ == "__main__":
    sys.exit(main())
