"""チュートリアル（設計 TM00_CS02）の全部の段のスクリーンショット（offscreen、偽の Runner。SRIM は動かさない）。

使い方: python scripts/screenshot_tutorial.py [出力フォルダ（既定 docs/screenshots）] [--only light|dark] [--size 1440x900]
  明るいテーマ × 1440×900 で、初回のダイアログ・序章・各章の入口・全部の段（入ったとき・☐ がそろったとき）・確認問題（予告・
  まちがい・正解・もう一度・全問合格）・章の終わり（バッジの授与）・札のカード・設定・修了証を
  tutorial2_light_{番号}_{名前}.png に書く。暗いテーマは主な画面だけ（tutorial2_dark_*）。1280×800 の主な画面（tutorial2_*_1280_*）。
  第 3 章の本計算は偽の Runner で、結果は例題 A に ±1 % のゆらぎを足したもの（tests/fakes.write_example_like）。
  利用者のデータには触らない（LOCALAPPDATA と USERPROFILE を一時フォルダにする）。修了証の名前は例の名前（試験 太郎）。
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
os.environ["SRIM_STUDIO_TUTORIAL_PROMPT"] = "1"
TMP = Path(tempfile.mkdtemp(prefix="srim_tut2_shots_"))
os.environ["LOCALAPPDATA"] = str(TMP / "localappdata")
os.environ["USERPROFILE"] = str(TMP / "home")
os.environ.pop("SRIM_STUDIO_SRIM_DIR", None)


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    only = next((sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == "--only"), "")
    out = Path(args[0]) if args else ROOT / "docs" / "screenshots"
    out.mkdir(parents=True, exist_ok=True)
    from PySide6.QtCore import QMetaObject
    from PySide6.QtWidgets import QApplication

    import srim_studio
    assert Path(srim_studio.__file__).resolve().parents[1] == ROOT, srim_studio.__file__
    app = QApplication.instance() or QApplication(sys.argv)  # noqa: F841
    from fakes import FakeRunner, write_example_like
    from qt_helpers import wait
    from tutorial_helpers import atom_tutorial, quiz_answers, _wrong, until

    from srim_studio.app import backend as bmod
    from srim_studio.app.main import build_engine
    from srim_studio.app.qmlcheck import MessageLog, load_fonts, walk
    from srim_studio.core.config import Config
    from srim_studio.core.platform import SETUP_FILES
    from srim_studio.core.workspace import Workspace
    load_fonts()
    log = MessageLog()
    log.install()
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
    cfg = Config(srim_dir=str(srim), work_dir=str(TMP / "work"), out_dir=str(TMP / "out"), workers=8)
    b = bmod.Backend(ws, cfg, atom_tutorial(), runner_factory=FakeRunner)

    def runner(*a, **k):
        m = b.ws.materials.get("m-tut")
        return FakeRunner(*a, preview_ok=lambda i: m is not None and m.layers[0].width_um >= 2.0, step_sec=1.2,
                          best_conc=8, result_writer=write_example_like, **k)
    b._runner_factory = runner
    engine = build_engine(b)
    win = engine.rootObjects()[0]
    win.resize(1440, 900)
    wait(500)
    n = [0]
    t = b.tour

    def find(name):
        return next((it for it in walk(win.contentItem()) if it.objectName() == name), None)

    def settle(ms=700):
        wait(ms)
        ov = find("tourOverlay")
        if ov is not None:
            for _ in range(40):
                QMetaObject.invokeMethod(ov, "refresh")
                if ov.property("settled"):
                    break
                wait(100)
        wait(150)

    def shot(theme, name, ms=700, tag=""):
        b.themeMode = theme
        settle(ms)
        n[0] += 1
        p = out / f"tutorial2_{theme}{tag}_{n[0]:02d}_{name}.png"
        win.grabWindow().save(str(p))
        print(p.name, flush=True)

    def sid():
        st = t.step
        return st.get("id", "") if st and st.get("screen") == "step" else t.screen

    def wait_done():
        until(lambda: t.step.get("completed") is True, 30000, what=sid())

    def go(theme, ids_and_actions, done_shots=()):
        """段ごとに：入ったときを撮る → 操作 → ☐ がそろったら（指定の段は撮って）〔次へ〕。"""
        for s, act in ids_and_actions:
            until(lambda: sid() == s, 30000, what=f"{s}（いま {sid()}）")
            shot(theme, s.replace("-", "_"))
            if act:
                act()
            if t.step.get("kind") == "operate":
                wait_done()
                if s in done_shots:
                    shot(theme, s.replace("-", "_") + "_done")
            t.next()
            wait(100)

    def quiz(theme, wrong=(), shots=True):
        until(lambda: (t.quiz or {}).get("phase") == "intro", 10000)
        if shots:
            shot(theme, sid().replace("-", "_") + "_announce")
        t.quizBegin()
        seen = set()
        for _ in range(30):
            q = t.quiz
            if q["phase"] == "done":
                break
            qid = q["qid"]
            ans = _wrong(b, qid) if qid in wrong and qid not in seen else quiz_answers(b, qid)
            if shots and qid not in seen:
                shot(theme, qid.replace("-", "_") + "_ask")
            seen_before = qid in seen
            seen.add(qid)
            t.answer(qid, ans)
            if shots:
                shot(theme, qid.replace("-", "_") + ("_retry_ok" if seen_before else ("_wrong" if qid in wrong else "_ok")))
            t.quizNext()
            wait(100)
        if shots:
            shot(theme, sid().replace("-", "_") + "_done")
        t.next()
        wait(200)

    def mid():
        return "m-tut"

    def cid():
        return t._id("calc")

    themes = ["light", "dark"] if not only else [only]
    for theme in themes:
        dark = theme == "dark"
        b.themeMode = theme
        t.clearFirstLaunch()
        shot(theme, "first_launch")
        t.answerFirstLaunch("accepted")
        shot(theme, "opening")
        t.begin()
        shot(theme, "ch1_intro")
        t.begin()

        def lib():
            b.library.fillLayer(mid(), 0, "lib:sic-3c")

        def dens():
            b.setFocusField(["material", mid(), 0], "density")
            wait(400)
            shot(theme, "1_3_candidates")
            rows = b.paramCandidates(mid(), 0, "density", "")
            r = next(x for x in rows if "3C" in x["phase"] and abs(x["value"] - 3.21) < 5e-4)
            b.applyParamRecord(mid(), 0, "density", "", r["id"])

        def info():     # 候補の i の印を押す（札に「おすすめ度の基準」）
            from PySide6.QtCore import QPointF, Qt
            from PySide6.QtTest import QTest
            it = find("paramInfo.density.SiC.3c.snead")
            if it is not None:
                p = it.mapToScene(QPointF(it.width() / 2, it.height() / 2)).toPoint()
                QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, p)
                wait(300)
            else:
                t.report("info_card", {"kind": "density", "id": "x"})

        ch1 = [("1-1", None), ("1-2", lib), ("1-3", dens), ("1-4", info),
               ("1-5", lambda: b.edit("material", [mid()], "layer0.width_um", "1.5")),
               ("1-6", lambda: b.setFocusField(["material", mid(), 0, "C"], "e_d")), ("1-7", None), ("1-8", None)]
        if dark:
            ch1 = [(s, a) for s, a in ch1]
        go(theme, ch1, done_shots=("1-2", "1-4", "1-5"))
        quiz(theme, wrong=("Q1-1",), shots=not dark)
        shot(theme, "ch1_end_badge", 1200)

        # 第 2 章（続けて）
        t.nextChapter()
        shot(theme, "ch2_intro")
        t.begin()

        def newbeam():
            bid = b.create("beam")
            wait(300)
            shot(theme, "2_2_new_beam")
            b.applyBeamLine(bid, "Si 3 MeV 2+")

        def periodic():
            pop = find("beam.ionPopup")
            if pop is not None:
                pop.setProperty("open", True)
                wait(500)
                shot(theme, "2_3_periodic_open")
                pop.setProperty("open", False)
            else:
                t.report("periodic_open", True)
                t.report("periodic_closed", True)

        def he():
            b.select("beam", "b-tut-he", "single")
            wait(300)
            bv = find("beamView")
            bv.setProperty("degWanted", True)
            t.report("degrader_toggle", True)

        def wheel():
            did = b.degraders.createFromPreset("kasada-18")
            b.degraders.attach("b-tut-he", did)

        go(theme, [("2-1", lambda: b.goToBeams()), ("2-2", newbeam), ("2-3", periodic), ("2-4", None), ("2-5", he),
                   ("2-6", wheel), ("2-7", None), ("2-8", lambda: b.select("beam", t._id("si_beam"), "single"))],
           done_shots=("2-2", "2-5"))
        quiz(theme, wrong=("Q2-2",), shots=not dark)
        shot(theme, "ch2_end_badge", 1200)

        # 第 3 章（続けて）
        t.nextChapter()
        shot(theme, "ch3_intro")
        t.begin()

        def make():
            b.createFlowCalcs()

        def est():
            b.run.estimate([cid()])
            wait(300)
            shot(theme, "3_4_estimating", 300)

        def thicken():
            b.focusLastLayerThickness(cid())
            t.report("thicken", cid())
            wait(300)
            shot(theme, "3_6_thickness_field")
            b.edit("material", [mid()], "layer0.width_um", "2")

        def est2():
            b.step = 2
            b.select("calc", cid(), "single")
            wait(300)
            b.run.estimate([cid()])

        def run():
            b.seq.runBatches([cid()])

        def wait_run():
            wait(800)
            shot(theme, "3_10_running", 300)

        go(theme, [("3-1", make), ("3-2", lambda: (b.edit("calc", [cid()], "calc", 1), t.report("calc_mode", 1))),
                   ("3-3", lambda: b.edit("calc", [cid()], "n_ions", 10000)), ("3-4", est), ("3-5", None), ("3-6", thicken),
                   ("3-7", est2), ("3-8", lambda: b.run.applyConcAdvice(cid())), ("3-9", run), ("3-10", wait_run)],
           done_shots=("3-4", "3-7", "3-10"))
        quiz(theme, wrong=("Q3-2",), shots=not dark)
        shot(theme, "ch3_end_badge", 1200)

        # 第 4 章（続けて）
        t.nextChapter()
        shot(theme, "ch4_intro")
        t.begin()
        ids = t.result_ids

        def open_mine():
            b.mode = "analysis"
            b.openResult(ids()["mine"], 0)

        def overlay_a():
            b.select("result", ids()["A.kp"], "toggle")

        def plan():
            an = b.analysis
            an.setPlanMode("dpa")
            an.setPlanRegion("")
            for k, v in (("target_dpa", "1"), ("current_uA", "1"), ("charge", "2"), ("area_cm2", "1")):
                an.setPlan(k, v)

        def ex_b():
            b.openResult(ids()["B.combined"], 0)
            wait(300)
            t.report("breakdown_basis", 1)
            seg = find("analysis.degrader.basis")
            if seg is not None:
                seg.setProperty("currentIndex", 1)
            wait(300)
            shot(theme, "4_11_own_slots")
            t.report("breakdown_basis", 0)

        def refs():
            b.openResult(ids()["main"], 0)
            wait(300)
            sec = find("result.referencesSection")
            if sec is not None:
                sec.setProperty("expanded", True)
            t.report("references_viewed", ids()["main"])

        go(theme, [("4-1", open_mine), ("4-2", overlay_a), ("4-3", lambda: b.openResult(ids()["A.kp"], 0)), ("4-4", None),
                   ("4-5", lambda: b.analysis.setPhi("1e16"))],
           done_shots=("4-2",))
        quiz(theme, wrong=("Q4-1",), shots=not dark)
        go(theme, [("4-7", lambda: (b.analysis.selectRegion("peak"), b.analysis.selectRegion("damage_layer"))), ("4-8", plan),
                   ("4-9", None), ("4-10", lambda: b.analysis.selectRegion("indent")), ("4-11", ex_b), ("4-12", refs)],
           done_shots=("4-8",))
        quiz(theme, wrong=("Q4-3",), shots=not dark)
        shot(theme, "ch4_end_certified", 1200)
        t.finish()
        wait(300)
        win.setProperty("profileOpen", True)
        shot(theme, "profile_card")
        win.setProperty("profileOpen", False)
        t.setCertificate("試験 太郎", "例の大学 工学研究科")
        b.settingsRequested.emit()
        wait(300)
        sec = find("settings.tutorialSection")
        if sec is not None:
            fl = sec.parentItem()
            while fl is not None and fl.property("contentY") is None:
                fl = fl.parentItem()
            if fl is not None:
                y = sec.mapToItem(fl.property("contentItem"), 0, 0).y() if hasattr(sec, "mapToItem") else 0
                fl.setProperty("contentY", max(0.0, min(fl.property("contentHeight") - fl.height(), y - 20)))
        shot(theme, "settings_tutorial")
        win.setProperty("settingsOpen", False)
        win.setProperty("settingsTab", False)
        if theme == "light":
            cert = out / "tutorial2_certificate.png"
            t.exportCertificate(str(cert))
            for _ in range(50):
                if cert.exists():
                    break
                wait(100)
            print(cert.name)
            # 1280 × 800（右の欄は重ね表示）の主な画面
            win.resize(1280, 800)
            wait(300)
            t.resetAll()
            st = t.store
            for c in ("1", "2", "3", "4"):
                st.chapter(c)["badge"]["earned_at"] = None
            st.data["certification"]["issued_at"] = None
            t.start("1")
            if t.screen == "opening":
                shot(theme, "opening", tag="_1280")
                t.begin()
            t.begin()
            for s, act in ch1[:3]:
                until(lambda: sid() == s, 10000)
                if s == "1-3":
                    b.setFocusField(["material", mid(), 0], "density")
                shot(theme, s.replace("-", "_"), tag="_1280")
                if s != "1-3" and act:
                    act()
                    wait_done()
                t.next()
            t.suspend()
            t.start("3")
            shot(theme, "ch3_intro", tag="_1280")
            t.begin()
            until(lambda: sid() == "3-1", 10000)
            shot(theme, "3_1_prepared", tag="_1280")
            t.next()
            shot(theme, "3_2", tag="_1280")
            t.suspend()
            t.start("4")
            t.begin()
            shot(theme, "4_1_no_mine", tag="_1280")
            t.suspend()
            win.resize(1440, 900)
            wait(300)
        # 次のテーマのために記録を空に戻す
        t.resetAll()
        st = t.store
        for c in ("1", "2", "3", "4"):
            st.chapter(c)["badge"]["earned_at"] = None
        st.data["certification"]["issued_at"] = None
        st.data["opening_seen"] = False
        n[0] = 0
    b.run.shutdown(timeout=3)
    print("QML messages:", log.messages)
    engine.deleteLater()
    return 0 if not log.messages else 1


if __name__ == "__main__":
    sys.exit(main())
