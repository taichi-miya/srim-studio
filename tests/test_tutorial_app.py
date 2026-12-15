"""チュートリアルの段が、アプリの本当の状態（backend の操作）で進むこと。偽の Runner・offscreen・QML なし。

1 本の計算を通す（設計 TM00_CS02 §2）：第 1 章で SiC を入れ、第 2 章で Si のビームを作り、第 3 章でバッチを作って走らせ、
第 4 章でその結果を例題 A に重ねて分析する。☐ がそろっても勝手には進まず、〔次へ〕（tour.next）で進む。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from fakes import FakeRunner, write_example_like
from tutorial_helpers import (act_next, atom_tutorial, begin_chapter, checks, pass_quizzes, settle, step_id, until, wait_done,
                              wait_step)

from srim_studio.core.config import config_dir
from srim_studio.tutorial import sandbox


def _fake_srim(tmp_path: Path) -> Path:
    from srim_studio.core.platform import SETUP_FILES
    srim = tmp_path / "srim"
    (srim / "Data").mkdir(parents=True)
    (srim / "SRIM-Setup").mkdir()
    (srim / "TRIM.exe").write_bytes(b"")
    (srim / "Data" / "ATOMDATA").write_bytes(b"")
    for f in SETUP_FILES:
        (srim / "SRIM-Setup" / f).write_bytes(b"")
    return srim


def fake_runner(b, **kw):
    def make(*a, **k):
        m = b.ws.materials.get(sandbox.MAT_ID)
        return FakeRunner(*a, preview_ok=lambda i: m is not None and m.layers[0].width_um >= 2.0, best_conc=8,
                          result_writer=write_example_like, **{**k, **kw})
    return make


@pytest.fixture
def b_nosrim(qapp, tmp_path, monkeypatch, atom_mini):
    import conftest
    b = conftest._build_backend(tmp_path, monkeypatch, atom_mini, "")
    yield b
    b.run.shutdown(timeout=3)


@pytest.fixture
def b_srim(qapp, tmp_path, monkeypatch):
    import conftest
    b = conftest._build_backend(tmp_path, monkeypatch, atom_tutorial(), str(_fake_srim(tmp_path)))
    b._runner_factory = fake_runner(b)
    yield b
    b.run.shutdown(timeout=3)


def rid(b, alias):
    return b.tour.result_ids()[alias]


def mid(b):
    return b.tour._id("mat")


def walk_chapter1(b, srim: bool, start: bool = True):
    if start:
        begin_chapter(b, "1")
    wait_step(b, "1-1")
    assert b.tour.step["completed"] is True                      # 読む段は、はじめから〔次へ〕が押せる
    b.tour.next()
    wait_step(b, "1-2")
    assert checks(b) == [False] and not b.tour.step["completed"]
    if srim:
        assert b.library.fillLayer(mid(b), 0, "lib:sic-3c") == ""
    else:
        b.tour.report("library_detail", "sic-3c")
    act_next(b)
    wait_step(b, "1-3")
    b.setFocusField(["material", mid(b), 0], "density")
    until(lambda: checks(b) == [True, False])
    rows = b.paramCandidates(mid(b), 0, "density", "")
    wrong = next(r for r in rows if abs(r["value"] - 3.214) < 1e-6)
    b.applyParamRecord(mid(b), 0, "density", "", wrong["id"])
    until(lambda: b.tour.checks[1]["warn"] != "")              # 3.214 を押すと、項目の横に注意（✓ にはしない）
    assert "3.214 ではなく" in b.tour.checks[1]["warn"] and not checks(b)[1]
    r = next(r for r in rows if "3C" in r["phase"] and abs(r["value"] - 3.21) < 5e-4)
    b.applyParamRecord(mid(b), 0, "density", "", r["id"])
    act_next(b)
    wait_step(b, "1-4")
    b.tour.report("info_card", {"kind": "density", "id": "x"})
    act_next(b)
    wait_step(b, "1-5")
    b.edit("material", [mid(b)], "layer0.width_um", "1.5")
    act_next(b)
    wait_step(b, "1-6")
    b.setFocusField(["material", mid(b), 0, "C"], "e_d")
    act_next(b)
    for s in ("1-7", "1-8"):
        wait_step(b, s)
        b.tour.next()
    wait_step(b, "1-q")
    pass_quizzes(b)
    until(lambda: b.tour.screen == "end")


def walk_chapter2(b, srim: bool, start: bool = True):
    if start:
        begin_chapter(b, "2")
    wait_step(b, "2-1")
    b.goToBeams()
    act_next(b)
    wait_step(b, "2-2")
    assert checks(b) == [False, False]
    bid = b.create("beam")
    until(lambda: checks(b)[0])
    assert b.applyBeamLine(bid, "Si 3 MeV 2+") == ""
    act_next(b)
    assert b.tour._id("si_beam") == bid
    wait_step(b, "2-3")
    b.tour.report("periodic_open", True)
    b.tour.report("periodic_closed", True)
    act_next(b)
    wait_step(b, "2-4")
    b.tour.next()
    wait_step(b, "2-5")
    b.select("beam", sandbox.HE_ID, "single")
    b.tour.report("degrader_toggle", True)
    act_next(b)
    wait_step(b, "2-6")
    did = b.degraders.createFromPreset("kasada-18") if srim else sandbox.WHEEL_B_ID
    assert b.degraders.attach(sandbox.HE_ID, did) == ""
    act_next(b)
    wait_step(b, "2-7")
    b.tour.next()
    wait_step(b, "2-8")
    b.select("beam", bid, "single")
    act_next(b)
    wait_step(b, "2-q")
    pass_quizzes(b)
    until(lambda: b.tour.screen == "end")


def walk_chapter3(b, start: bool = True):
    if start:
        begin_chapter(b, "3")
    wait_step(b, "3-1")
    if not b.tour.state()["tour"]["prepared_calc"]:
        b.select("material", mid(b), "single")
        b.select("beam", b.tour._id("si_beam"), "single")
        b.createFlowCalcs()
    act_next(b)
    cid = b.tour._id("calc")
    assert cid and b.ws.calcs[cid].material_id == mid(b)
    wait_step(b, "3-2")
    assert checks(b) == [False]                                   # 既定の K-P のままでは ✓ にならない（押した出来事で決まる）
    b.edit("calc", [cid], "calc", 1)
    b.tour.report("calc_mode", 1)
    act_next(b)
    wait_step(b, "3-3")
    b.edit("calc", [cid], "n_ions", 10000)
    act_next(b)
    wait_step(b, "3-4")
    b.select("calc", cid, "single")
    assert b.run.estimate([cid]) == ""
    act_next(b, 20000)
    wait_step(b, "3-5")
    assert b.tour.step["body"].count("30 個中 5 個") == 1          # 偽の試し撃ちの突き抜けの数を差し込む
    b.tour.next()
    wait_step(b, "3-6")
    b.focusLastLayerThickness(cid)
    b.tour.report("thicken", cid)
    b.edit("material", [mid(b)], "layer0.width_um", "2")
    act_next(b)
    wait_step(b, "3-7")
    b.step = 2
    b.select("calc", cid, "single")
    assert b.run.estimate([cid]) == ""
    act_next(b, 20000)
    wait_step(b, "3-8")
    adv = b.run.concAdvice(cid)
    assert adv["state"] == "measured"
    if not adv["applied"]:
        assert b.run.applyConcAdvice(cid) == ""
    act_next(b)
    wait_step(b, "3-9")
    n = b.tour.state()["practice"]["calc"]["threads"]
    assert f"{n:g} 本に分けて" in b.tour.step["body"] and n == b.run.concAdvice(cid)["best"]     # おまかせ＝すすめた本数
    b.seq.runBatches([cid])
    act_next(b)
    wait_step(b, "3-10")
    wait_done(b, 30000)
    b.tour.next()
    wait_step(b, "3-q")
    pass_quizzes(b, wrong_first={"Q3-2"})
    until(lambda: b.tour.screen == "end")
    assert b.tour._id("mine_calc") == cid


def walk_chapter4(b, mine: bool, start: bool = True):
    if start:
        begin_chapter(b, "4")
    wait_step(b, "4-1")
    b.mode = "analysis"
    b.openResult(rid(b, "mine" if mine else "A.kp"), 0)
    act_next(b)
    if mine:
        wait_step(b, "4-2")
        b.select("result", rid(b, "A.kp"), "toggle")
        act_next(b)
        wait_step(b, "4-3")
        b.openResult(rid(b, "A.kp"), 0)
        act_next(b)
    wait_step(b, "4-4")
    b.tour.next()
    wait_step(b, "4-5")
    assert b.analysis.setPhi("1e16") == ""
    act_next(b)
    wait_step(b, "4-6")
    nodes = {n["id"]: n for n in b.analysis.flow["nodes"]}
    assert nodes["n"]["kind"] == "blank" and nodes["dpa"]["kind"] == "blank"
    pass_quizzes(b, wrong_first={"Q4-1"})
    assert all(n["kind"] != "blank" for n in b.analysis.flow["nodes"])
    wait_step(b, "4-7")
    b.analysis.selectRegion("peak")
    settle()
    assert checks(b) == [True, False]
    b.analysis.selectRegion("damage_layer")
    act_next(b)
    wait_step(b, "4-8")
    an = b.analysis
    assert an.setPlanMode("dpa") == ""
    for k, v in (("target_dpa", "1"), ("current_uA", "1"), ("charge", "2"), ("area_cm2", "1")):
        an.setPlan(k, v)
        settle()
    act_next(b)
    assert an.planOut["timeText"] == "41 分"
    wait_step(b, "4-9")
    b.tour.next()
    wait_step(b, "4-10")
    b.analysis.selectRegion("indent")
    act_next(b)
    wait_step(b, "4-11")
    b.openResult(rid(b, "B.combined"), 0)
    b.tour.report("breakdown_basis", 0)                            # 「寄与」を先に押しても、「そのスロットだけ」の後でないと ✓ にならない
    settle()
    assert checks(b) == [True, False, False]
    b.tour.report("breakdown_basis", 1)
    b.tour.report("breakdown_basis", 0)
    act_next(b)
    wait_step(b, "4-12")
    main = rid(b, "main")
    b.openResult(main, 0)
    b.tour.report("references_viewed", main)
    act_next(b)
    wait_step(b, "4-q")
    pass_quizzes(b)
    until(lambda: b.tour.screen == "end")


def test_whole_course_with_fake_runner(b_srim):
    """序章 → 第 1〜4 章を、章の終わりの〔第 N 章へ〕でつないで通す。バッジ 4 つで認定。"""
    b = b_srim
    assert b.tour.start("1") == "" and b.tour.screen == "opening"
    b.tour.begin()
    assert b.tour.screen == "intro" and b.tour.card["chapterId"] == "1"
    b.tour.begin()
    walk_chapter1(b, srim=True, start=False)
    assert b.tour.card["justEarned"] and b.tour.card["badgeName"] == "結晶バッジ"
    assert b.tour.nextChapter() == "" and b.tour.screen == "intro"
    b.tour.begin()
    walk_chapter2(b, srim=True, start=False)
    assert b.tour.nextChapter() == ""
    b.tour.begin()
    walk_chapter3(b, start=False)
    assert b.tour.nextChapter() == ""
    b.tour.begin()
    walk_chapter4(b, mine=True, start=False)
    p = b.tour.progress
    assert p["badges"] == 4 and p["certifiedAt"]
    assert b.tour.card["certified"]
    st = json.loads((config_dir() / "tutorial.json").read_text(encoding="utf-8"))
    assert st["version"] == 2 and st["chapters"]["4"]["ring"] == {"done": 17, "total": 17, "delegated": 0}
    assert st["chapters"]["1"]["quiz"]["Q1-1"]["solved"]


def test_chapters_from_the_card_without_srim(b_nosrim):
    """SRIM なし：第 1・2・4 章は同梱のデータと例題で通り、第 3 章は鍵（SRIM を取り込むと受けられる）。"""
    b = b_nosrim
    assert not b.tour.srimAvailable
    walk_chapter1(b, srim=False)
    walk_chapter2(b, srim=False)
    assert b.tour.start("3") != "" and "SRIM" in b.tour.start("3")
    walk_chapter4(b, mine=False)
    p = b.tour.progress
    assert [c["earnedAt"] != "" for c in p["chapters"]] == [True, True, False, True]
    assert p["chapters"][2]["locked"] and not p["certifiedAt"]


def test_chapter_start_prepares_the_previous_end_state(b_srim):
    """章から始めると、前の章の終わりの状態を用意する（§8.2）。第 3 章は「練習用のバッチを用意しました」。"""
    b = b_srim
    begin_chapter(b, "3")
    wait_step(b, "3-1")
    st = b.tour.step
    assert st["title"] == "練習用のバッチを用意しました" and st["completed"]
    m = b.ws.materials[mid(b)]
    assert m.layers[0].material.library_id == "sic-3c" and m.layers[0].width_um == 1.5
    si = b.ws.beams[b.tour._id("si_beam")]
    assert (si.ion, si.energy_keV, si.charge) == ("Si", 3000.0, 2)
    assert any("用意しました" in x for x in st["prepared"])
    b.tour.suspend()
    begin_chapter(b, "2")
    wait_step(b, "2-1")
    assert sandbox.HE_ID in b.ws.beams and b.tour._id("si_beam") == ""
    assert sandbox.HE_ID not in [c.beam_id for c in b.ws.calcs.values()]      # He のビームは SiC の組み合わせに入れない


def test_steps_do_not_advance_by_themselves(b_srim):
    """☐ がそろっても勝手に進まない。そろうまで〔次へ〕は効かない。偽→真の変化だけを ✓ にする。"""
    b = b_srim
    begin_chapter(b, "1")
    b.tour.next()
    wait_step(b, "1-2")
    b.tour.next()                                                  # まだ押せない
    settle(100)
    assert step_id(b) == "1-2"
    b.library.fillLayer(mid(b), 0, "lib:sic-3c")
    wait_done(b)
    settle(600)
    assert step_id(b) == "1-2"
    b.tour.next()
    wait_step(b, "1-3")
    b.tour._go(4)                                                  # 1-5：厚さ。いま 1.0 → 1.5 にして ✓
    wait_step(b, "1-5")
    b.edit("material", [mid(b)], "layer0.width_um", "1.5")
    wait_done(b)
    b.tour.back()
    wait_step(b, "1-4")
    b.tour._go(4)                                                  # 戻って入り直すと、準備で 1.0 に戻してから見る
    wait_step(b, "1-5")
    assert b.ws.materials[mid(b)].layers[0].width_um == 1.0 and checks(b) == [False]


def test_delegated_step_withholds_badge_until_redone(b_nosrim):
    b = b_nosrim
    begin_chapter(b, "1")
    b.tour._go(4)
    wait_step(b, "1-5")
    b.tour.delegate()
    wait_done(b)
    assert b.tour.store.chapter("1")["steps"]["1-5"] == {"done": True, "delegated": True}
    b.tour.next()
    for s in ("1-6",):
        wait_step(b, s)
        b.tour.delegate()
        act_next(b)
    for s in ("1-7", "1-8"):
        wait_step(b, s)
        b.tour.next()
    pass_quizzes(b)
    until(lambda: b.tour.screen == "end")
    assert b.tour.store.chapter("1")["badge"]["earned_at"] is None
    assert b.tour.card["delegated"] == 2 and not b.tour.card["justEarned"]
    assert b.tour.progress["chapters"][0]["ringDelegated"] > 0
    assert b.tour.redoDelegated("1") == ""
    wait_step(b, "1-5")
    b.edit("material", [mid(b)], "layer0.width_um", "1.4")
    b.edit("material", [mid(b)], "layer0.width_um", "1.5")
    act_next(b)
    wait_step(b, "1-6")
    b.setFocusPath(["material", mid(b)])
    b.setFocusField(["material", mid(b), 0, "C"], "e_d")
    act_next(b)
    until(lambda: b.tour.screen == "end")
    assert b.tour.store.chapter("1")["badge"]["earned_at"]


def test_quiz_locks_and_reasks_wrong_ones_shuffled(b_nosrim):
    b = b_nosrim
    begin_chapter(b, "4")
    b.tour._go(next(i for i, s in enumerate(b.tour._steps) if s["id"] == "4-q"))
    wait_step(b, "4-q")
    q = b.tour.quiz
    assert q["phase"] == "intro" and q["total"] == 4
    b.tour.quizBegin()
    q = b.tour.quiz
    assert q["qid"] == "Q4-3" and q["pos"] == 1 and not q["locked"]
    r = b.tour.answer("Q4-3", ["abc"])                              # 読めない数値は固めない
    assert r.get("errors") and not b.tour.quiz["locked"]
    r = b.tour.answer("Q4-3", ["6.24e12"])                          # 価数の入れ忘れ
    q = b.tour.quiz
    assert not r["ok"] and q["locked"] and "価数" in q["parts"][0]["feedback"] and q["parts"][0]["answerText"].startswith("3.12")
    assert b.tour.answer("Q4-3", ["3.12e12"]).get("locked")          # 固まったら答え直せない
    b.tour.quizNext()
    for qid in ("Q4-4", "Q4-5"):
        assert b.tour.quiz["qid"] == qid
        b.tour.answer(qid, [{"Q4-4": "41 分", "Q4-5": "0.34"}[qid]])
        assert b.tour.quiz["ok"]
        b.tour.quizNext()
    q = b.tour.quiz
    assert q["qid"] == "Q4-6"
    b.tour.answer("Q4-6", [[0, 1, 2, 4]])                            # PC の型番を選び、密度を選ばなかった
    q = b.tour.quiz
    states = {o["orig"]: o["state"] for o in q["parts"][0]["options"]}
    assert states[4] == "wrong" and states[3] == "missed" and states[0] == "right" and states[5] == ""
    first_order = [o["orig"] for o in q["parts"][0]["options"]]
    b.tour.quizNext()
    q = b.tour.quiz
    assert q["qid"] == "Q4-3" and q["retry"] and q["count"] == 6
    b.tour.answer("Q4-3", ["3.12e12"])
    b.tour.quizNext()
    q = b.tour.quiz
    assert q["qid"] == "Q4-6" and q["retry"]
    assert [o["orig"] for o in q["parts"][0]["options"]] != first_order       # もう一度は選択肢の順を入れ替える
    b.tour.answer("Q4-6", [[0, 1, 2, 3]])
    b.tour.quizNext()
    assert b.tour.quiz["phase"] == "done" and b.tour.step["completed"]
    rec = b.tour.store.quiz("4", "Q4-3")
    assert rec["solved"] and rec["solution_viewed"] and rec["tries"] == 2


def test_practice_does_not_touch_users_workspace(b_srim, tmp_path):
    b = b_srim
    b.ws.save()
    b._save_config()
    out = Path(b._cfg.out_dir)
    (out / "r1" / "merged").mkdir(parents=True, exist_ok=True)
    (out / "r1" / "merged" / "VACANCY.txt").write_text("x", encoding="utf-8")

    def digest():
        h = hashlib.sha256()
        for p in [user_ws.path] + sorted(out.rglob("*")):
            if p.is_file():
                h.update(str(p).encode())
                h.update(p.read_bytes())
        return h.hexdigest()
    user_ws = b.ws
    before = digest()
    begin_chapter(b, "1")
    assert b.ws is not user_ws and b.ws.path == sandbox.sandbox_dir() / "workspace.json"
    assert Path(b._cfg.out_dir) == sandbox.sandbox_dir() / "results"
    b.edit("material", [mid(b)], "layer0.width_um", "3")
    b.tour.suspend()
    assert b.ws is user_ws and not b.practice
    cfg = json.loads((config_dir() / "config.json").read_text(encoding="utf-8"))
    assert cfg["out_dir"] == str(out)
    assert digest() == before
    assert "m-tut" not in json.loads(user_ws.path.read_text(encoding="utf-8"))["materials"]


def test_practice_refuses_while_running(qapp, tmp_path, monkeypatch):
    import conftest
    b = conftest._build_backend(tmp_path, monkeypatch, atom_tutorial(), str(_fake_srim(tmp_path)))
    b._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=2.0, **k)
    try:
        cid = b.createCalcs([next(iter(b.ws.materials))], [next(iter(b.ws.beams))])[0]
        assert b.run.start([cid]) == ""
        until(lambda: b.run.state != "idle")
        msg = b.tour.start("1")
        assert "終わってから" in msg and not b.practice
        b.run.cancel()
        until(lambda: b.run.state == "idle", 10000)
    finally:
        b.run.shutdown(timeout=3)


def test_resume_reset_and_first_launch(b_nosrim, monkeypatch):
    b = b_nosrim
    begin_chapter(b, "1")
    b.tour.next()
    wait_step(b, "1-2")
    b.tour.suspend()
    assert b.tour.progress["resumeLabel"] == "第 1 章 2 / 8 から"
    assert b.tour.resume() == "" and b.tour.screen == "intro" and b.tour.card["resume"]
    b.tour.begin()
    assert step_id(b) == "1-2"
    b.tour.suspend()
    b.tour.resetChapter("1")
    assert b.tour.store.chapter("1")["state"] == "not_started"
    monkeypatch.setenv("SRIM_STUDIO_TUTORIAL_PROMPT", "1")
    b.tour.clearFirstLaunch()
    assert b.tour.firstLaunchPending
    b.tour.answerFirstLaunch("later")
    assert not b.tour.firstLaunchPending and b.tour.progress["dot"]
    b.tour.answerFirstLaunch("accepted")
    assert b.practice and b.tour.screen in ("opening", "intro")
    b.tour.later()
    assert not b.practice


def test_commands_in_palette(b_nosrim):
    b = b_nosrim
    ids = [i["id"] for g in b.commands("チュートリアル") for i in g["items"]]
    assert "tutorial.resume" in ids and "tutorial.suspend" not in ids
    assert b.runCommand("tutorial.resume") == ""
    assert b.practice
    ids = [i["id"] for g in b.commands("チュートリアル") for i in g["items"]]
    assert "tutorial.suspend" in ids
    assert b.runCommand("tutorial.suspend") == ""
    assert not b.practice


def test_practice_tips_fallback(b_nosrim):
    """本人の Tips が 1 枚も無いとき、練習中だけチュートリアルの 3 枚を出す（計算の待ちに読む物）。"""
    b = b_nosrim
    assert b.tips == []
    begin_chapter(b, "1")
    assert [t["title"] for t in b.tips] == ["dpa とは", "E_d と損傷の量", "K-P quick と Full cascade"]
    b.tour.suspend()
    assert b.tips == []


def test_stopped_run_and_failed_estimate_say_how_to_go_on(b_srim):
    """第 3 章：本計算の途中で練習を中断すると計算は止まる。続きから入ると 3-10 に「止まりました。〔戻る〕でもう一度」と出て、
    戻って「実行」し直せば終えられる。見積もりが失敗したときも、その ☐ の横に「もう一度『見積もる』」と出る（行き止まりを作らない）。"""
    b = b_srim
    b._runner_factory = fake_runner(b, step_sec=1.0)
    begin_chapter(b, "3")
    cid = b.tour._id("calc")
    b.tour._go(next(i for i, s in enumerate(b.tour._steps) if s["id"] == "3-4"))
    wait_step(b, "3-4")
    b.tour.report("estimate_error", "テストの失敗")
    until(lambda: "もう一度「見積もる」" in b.tour.checks[1]["warn"])
    b.edit("material", [mid(b)], "layer0.width_um", "2")
    b.tour._go(next(i for i, s in enumerate(b.tour._steps) if s["id"] == "3-9"))
    wait_step(b, "3-9")
    b.seq.runBatches([cid])
    act_next(b)
    wait_step(b, "3-10")
    until(lambda: b.ws.calcs[cid].state == "running", 10000)
    b.tour.suspend()                                               # 練習を終えると、練習の計算は止める
    assert b.tour.resume() == ""
    b.tour.begin()
    wait_step(b, "3-10")
    assert b.ws.calcs[cid].state in ("cancelled", "failed")
    until(lambda: "止まりました" in b.tour.checks[0]["warn"])
    assert not b.tour.step["completed"]
    b.tour.back()
    wait_step(b, "3-9")
    b.seq.runBatches([cid])
    act_next(b)
    wait_step(b, "3-10")
    wait_done(b, 30000)
