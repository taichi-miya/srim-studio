"""3 計算の「見積もる」が始まるかを、本物の SRIM で確かめる（チュートリアルを見ての修正点 23・22）。

使い方: python scripts/repro_calc_estimate.py [flow ...]   flow = fresh / ctrl_e / practice（省略で全部）
- 利用者データ（%LOCALAPPDATA%\\SRIMStudio）には触らない：LOCALAPPDATA を一時フォルダに替えてから読み込む。
- SRIM の場所は SRIM_STUDIO_SRIM_DIR。見積もりの段（phase）・状態・知らせを 0.5 秒ごとに書き出す。
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="srim_repro_"))
os.environ["LOCALAPPDATA"] = str(TMP / "localappdata")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["SRIM_STUDIO_TUTORIAL_PROMPT"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QCoreApplication  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from srim_studio.app.backend import Backend  # noqa: E402
from srim_studio.core.config import Config  # noqa: E402
from srim_studio.core.workspace import Workspace  # noqa: E402


def pump(sec: float) -> None:
    end = time.monotonic() + sec
    while time.monotonic() < end:
        QCoreApplication.processEvents()
        time.sleep(0.01)


def watch(b, label: str, limit: float = 600) -> None:
    t0, last = time.monotonic(), None
    while time.monotonic() - t0 < limit:
        pump(0.5)
        st = b.run.state
        line = (st, b.run.property("phase") if b.run.property("phase") is not None else "",
                b.run.property("activity") or "", b.notice.get("text", ""))
        if line != last:
            print(f"  [{label} {time.monotonic() - t0:6.1f}s] state={line[0]} phase={line[1]!r} "
                  f"activity={line[2]!r} notice={line[3]!r}", flush=True)
            last = line
        if st == "idle" and time.monotonic() - t0 > 1:
            return
    print(f"  [{label}] まだ終わらない（{limit} 秒）")


def backend(srim: Path, sub: str) -> Backend:
    ws = Workspace(TMP / sub / "workspace.json")
    ws.seed()
    cfg = Config(srim_dir=str(srim), work_dir=str(TMP / sub / "work"), out_dir=str(TMP / sub / "out"), workers=4)
    return Backend(ws, cfg)


def first_calc(b) -> str:
    mid = next(m.id for m in b.ws.materials.values() if m.name == "SiO2")
    bid = next(iter(b.ws.beams))
    cid = b.createCalcs([mid], [bid])[0]
    b.edit("calc", [cid], "n_ions", "300")
    return cid


def flow_fresh(srim: Path) -> None:
    print("== fresh：新しい作業で計算を作り、3 計算の「見積もる」（backend.run.estimate）")
    b = backend(srim, "fresh")
    cid = first_calc(b)
    b.step = 2
    b.select("calc", cid, "single")
    pump(0.2)
    print("  estimate() ->", repr(b.run.estimate([cid])))
    watch(b, "fresh")
    print("  preview:", {k: v for k, v in b.run.previewFor(cid).items() if k in ("ok", "error", "nIons")})


def flow_ctrl_e(srim: Path) -> None:
    print("== ctrl_e：Ctrl+E と同じ道（runCommand('run.estimate')）。選んでいないとき・選んだとき")
    b = backend(srim, "ctrl_e")
    cid = first_calc(b)
    b.step = 2
    b.select("calc", cid, "toggle")   # 外す
    b._sel["calc"] = []
    b._sync_selection()
    pump(0.2)
    print("  選択なし runCommand ->", repr(b.runCommand("run.estimate")), "state", b.run.state,
          "notice", repr(b.notice.get("text")))
    b.select("calc", cid, "single")
    print("  選択あり runCommand ->", repr(b.runCommand("run.estimate")))
    watch(b, "ctrl_e")


def flow_practice(srim: Path) -> None:
    print("== practice：チュートリアル第 2 章の練習のバッチ（2.1 で行を押さずに「計算」→ 2.2 の「見積もる」）")
    b = backend(srim, "practice")
    print("  tour.start('2') ->", repr(b.tour.start("2")), "step", b.tour.step.get("id"))
    b.step = 2                        # 行を押さずに「計算」の段
    pump(0.3)
    print("  計算の段・選択", b.selection, "インスペクター kind", (b.inspector or {}).get("kind"),
          "段", b.tour.step.get("id"))
    cid = b.tour._id("ch2.calc")
    b.select("calc", cid, "single")
    pump(0.5)
    print("  行を選んだあと 段", b.tour.step.get("id"))
    b.step = 2
    pump(0.5)
    print("  段", b.tour.step.get("id"), "estimate() ->", repr(b.run.estimate([cid])))
    watch(b, "practice")
    pump(1.0)
    print("  段", b.tour.step.get("id"), "preview", {k: v for k, v in b.run.previewFor(cid).items()
                                                    if k in ("ok", "error", "targetUm")})
    b.tour.suspend()


def main() -> None:
    srim = Path(os.environ.get("SRIM_STUDIO_SRIM_DIR", ""))
    if not (srim / "TRIM.exe").is_file():
        sys.exit("SRIM_STUDIO_SRIM_DIR に TRIM.exe がありません")
    QGuiApplication(sys.argv[:1])
    flows = sys.argv[1:] or ["fresh", "ctrl_e", "practice"]
    for f in flows:
        {"fresh": flow_fresh, "ctrl_e": flow_ctrl_e, "practice": flow_practice}[f](srim)
    print("一時フォルダ:", TMP)


if __name__ == "__main__":
    main()
