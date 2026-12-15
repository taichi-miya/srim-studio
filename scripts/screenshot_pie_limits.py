"""押し込み深さの上限 2 本（本人の決定 2026-12-15・案 C）の画面のスクリーンショット（offscreen。SRIM は動かさない）。

使い方: python scripts/screenshot_pie_limits.py [出力フォルダ（既定 docs/screenshots）] [--card 札の画像の出力フォルダ]
  同梱の例題 A（3 MeV Si → SiC 2 µm、K-P、t ＝ 1.70 µm）を Φ ＝ 1e16 で開き、範囲「押し込みの塑性域」を選んだところを
  pie_two_limits_{light,dark}.png に書く（実線 t/5 ＝ 340 nm、破線 t/8.4 ＝ 202 nm、右のナノインデンテーションの節）。
  --card を付けると、厳しい側の ⓘ の札を開いたところ（pie_two_limits_{light,dark}_card.png）もそのフォルダに書く。
  利用者のデータには触らない（LOCALAPPDATA と USERPROFILE を一時フォルダにする）。
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["QT_SCALE_FACTOR"] = "1"
os.environ["SRIM_STUDIO_TUTORIAL_PROMPT"] = "0"
TMP = Path(tempfile.mkdtemp(prefix="srim_pie_shots_"))
os.environ["LOCALAPPDATA"] = str(TMP / "localappdata")
os.environ["USERPROFILE"] = str(TMP / "home")
os.environ.pop("SRIM_STUDIO_SRIM_DIR", None)


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    card_dir = next((Path(sys.argv[i + 1]) for i, a in enumerate(sys.argv) if a == "--card"), None)
    if card_dir is not None:
        args = [a for a in args if Path(a) != card_dir]
    out = Path(args[0]) if args else ROOT / "docs" / "screenshots"
    out.mkdir(parents=True, exist_ok=True)
    from PySide6.QtCore import QPointF
    from PySide6.QtWidgets import QApplication

    import srim_studio
    assert Path(srim_studio.__file__).resolve().parents[1] == ROOT, srim_studio.__file__
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    from fakes import FakeRunner
    from qt_helpers import wait
    from tutorial_helpers import atom_tutorial

    from srim_studio.app import backend as bmod
    from srim_studio.app.main import build_engine
    from srim_studio.app.qmlcheck import load_fonts, walk
    from srim_studio.core.config import Config
    from srim_studio.core.workspace import Workspace
    load_fonts()
    bmod.find_candidates = lambda: []
    ws = Workspace(TMP / "ws" / "workspace.json")
    ws.seed()
    cfg = Config(srim_dir="", work_dir=str(TMP / "work"), out_dir=str(TMP / "out"), workers=2)
    src = ROOT / "srim_studio" / "tutorial" / "examples" / "A_si3000_sic2um" / "kp"
    shutil.copytree(src, TMP / "out" / "20261212_SiC_Si_3MeV")
    b = bmod.Backend(ws, cfg, atom_tutorial(), runner_factory=FakeRunner)
    engine = build_engine(b)
    win = engine.rootObjects()[0]
    win.resize(1440, 900)
    wait(400)

    def find(name):
        return next((it for it in walk(win.contentItem()) if it.objectName() == name), None)

    def shot(path, ms=700):
        wait(ms)
        win.grabWindow().save(str(path))
        print(path.name, flush=True)

    b.refreshResults()
    wait(1500)
    b.openLatestResult()
    wait(300)
    a = b.analysis
    a.setPhi("1e16")
    a.selectRegion("indent")
    wait(300)
    ind = a.indent
    print(f"t = {a.header['damageEndUm']:.3f} µm, h_max = {ind['hMaxNm']:.1f} nm, strict = {ind['strictNm']:.1f} nm, "
          f"safe = {ind['safeNm']:.1f} nm", flush=True)
    # 右の欄をナノインデンテーションの節まで送る
    sec = find("analysis.indentSection")
    fl = sec.parentItem()
    while fl is not None and fl.property("contentY") is None:
        fl = fl.parentItem()
    if fl is not None:
        y = sec.mapToScene(QPointF(0, 0)).y() - fl.mapToScene(QPointF(0, 0)).y() + fl.property("contentY")
        fl.setProperty("contentY", max(0.0, min(y - 8, fl.property("contentHeight") - fl.height())))
    lim = find("analysis.indentLimits")
    for th in ("light", "dark"):
        b.themeMode = th
        lim.setProperty("openId", "")
        shot(out / f"pie_two_limits_{th}.png")
        if card_dir is not None:
            card_dir.mkdir(parents=True, exist_ok=True)
            lim.setProperty("openId", "strict")
            shot(card_dir / f"pie_two_limits_{th}_card.png")
    lim.setProperty("openId", "")
    b.run.shutdown(timeout=3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
