"""チュートリアルの行き止まりが無いこと（設計 TM00_CS02 §8.3）：全部の章を最後まで（練習の計算の実行も）進めたあと、
「もう一度」で入り直すと、操作の段はどれも「まだ合っていない」ところから始まり（"initial" の項目を除く）、
「この段を代わりにやる」でも本人の操作でも最後まで進める。元素データが無い PC（SRIM なし）でも第 1・2・4 章が通る。"""
from __future__ import annotations

import pytest
from qt_helpers import wait
from test_tutorial_app import _fake_srim, fake_runner, walk_chapter1, walk_chapter2, walk_chapter3, walk_chapter4
from tutorial_helpers import atom_tutorial, begin_chapter, pass_quizzes, step_id, until, wait_done

from srim_studio.tutorial import content, sandbox


@pytest.fixture
def b_none(qapp, tmp_path, monkeypatch):
    """SRIM も元素データも無い PC（atomdata が None）。"""
    import conftest
    b = conftest._build_backend(tmp_path, monkeypatch, None, "")
    assert b._atomdata is None
    yield b
    b.run.shutdown(timeout=3)


@pytest.fixture
def b_srim(qapp, tmp_path, monkeypatch):
    import conftest
    b = conftest._build_backend(tmp_path, monkeypatch, atom_tutorial(), str(_fake_srim(tmp_path)))
    b._runner_factory = fake_runner(b)
    yield b
    b.run.shutdown(timeout=3)


def all_initial(s: dict, b) -> bool:
    v = b.tour._variant(s)
    return bool(v.get("checks")) and all(ck.get("initial") for ck in v["checks"])


def delegate_through(b, chapter: str) -> None:
    """その章を「もう一度」入って、操作の段は入った時点でまだ合っていないことを確かめ、代わりにやって最後まで進める。"""
    begin_chapter(b, chapter)
    for _ in range(40):
        if b.tour.screen == "end":
            return
        s = b.tour._step()
        if s["kind"] == "operate":
            if not all_initial(s, b):
                assert not b.tour.step["completed"], f"段 {s['id']} は入った時点で ☐ がそろっていて、操作しなくても進めてしまう"
            if not b.tour.step["completed"]:
                b.tour.delegate()
            wait_done(b, 30000)
            b.tour.next()
        elif s["kind"] == "read":
            b.tour.next()
        else:
            pass_quizzes(b)
        wait(30)
    raise AssertionError(f"第 {chapter} 章が終わらない（{step_id(b)}）")


@pytest.mark.parametrize("srim", [False, True])
def test_no_dead_ends_after_finishing_and_restarting(srim, request):
    b = request.getfixturevalue("b_srim" if srim else "b_none")
    walk_chapter1(b, srim=srim)
    walk_chapter2(b, srim=srim)
    if srim:
        walk_chapter3(b)
        assert b.ws.calcs[b.tour._id("calc")].state == "done"
    walk_chapter4(b, mine=srim)
    chapters = ["1", "2", "3", "4"] if srim else ["1", "2", "4"]
    for c in chapters:
        delegate_through(b, c)
        assert b.tour.screen == "end"
        if srim and c == "4":
            assert b.tour.progress["certifiedAt"]
            done = [x for x in b.ws.calcs.values() if x.state == "done"]
            assert len(done) >= 2                                  # 実行済みのバッチは履歴に残し、新しい練習のバッチで走らせ直す
        b.tour.suspend()


@pytest.mark.parametrize("srim", [False, True])
def test_delegate_every_chapter_in_english(srim, request, en):
    """English の画面で、全部の章を「この段を代わりにやる」で最後まで進められる（☐ の条件が表示の文に頼っていない）。"""
    b = request.getfixturevalue("b_srim" if srim else "b_none")
    assert content.load().chapter("1")["badge_name"] == "Crystal badge"
    for c in (["1", "2", "3", "4"] if srim else ["1", "2", "4"]):
        delegate_through(b, c)
        assert b.tour.screen == "end", c
        b.tour.suspend()


def test_redo_delegated_after_running(b_srim):
    """3-3 を代わりにやって本計算まで走らせたあとでも、「自分でやり直す」で 3-3 を本人がやればバッジが付く。"""
    b = b_srim
    begin_chapter(b, "3")
    for _ in range(30):
        s = b.tour._step()
        if b.tour.screen == "end":
            break
        if s["kind"] == "operate":
            if not b.tour.step["completed"]:
                b.tour.delegate()
            wait_done(b, 30000)
            b.tour.next()
        elif s["kind"] == "read":
            b.tour.next()
        else:
            pass_quizzes(b)
    assert b.tour.screen == "end" and not b.tour.card["earnedAt"]
    delegated = b.tour.store.delegated_steps("3")
    assert "3-3" in delegated
    old = b.tour._id("calc")
    assert b.ws.calcs[old].state == "done"
    assert b.tour.redoDelegated("3") == ""                           # 実行済みのバッチは変えられないので、新しいバッチで最初から
    assert b.tour._id("calc") != old and b.ws.calcs[b.tour._id("calc")].state == "draft"
    walk_chapter3(b, start=False)
    assert b.tour.card["earnedAt"] and not b.tour.store.delegated_steps("3")


def test_switching_to_srim_later_rebuilds_chapter1(b_none):
    """SRIM なしで練習を作ったあと SRIM を取り込んでも、1-2（ライブラリから選ぶ）は最初から合ってしまわない。"""
    b = b_none
    begin_chapter(b, "1")
    b.tour.suspend()
    b._atomdata = atom_tutorial()
    b._srim_ok = True
    assert b.tour.srimAvailable
    b.tour.resetChapter("1")
    begin_chapter(b, "1")
    b.tour.next()
    until(lambda: step_id(b) == "1-2")
    assert not b.tour.step["completed"]
    assert b.ws.materials[sandbox.MAT_ID].layers[0].material.library_id == ""


def test_reports_do_not_leak_into_a_new_step(b_none):
    b = b_none
    b.tour.report("library_detail", "sic-3c")                       # ツアーの外でライブラリの中身を開いた
    begin_chapter(b, "1")
    b.tour.next()
    until(lambda: step_id(b) == "1-2")
    wait(100)
    assert not b.tour.step["completed"]


def test_every_step_text_renders_with_live_values(b_srim):
    """全部の段の文の {…} が、例題と練習の値で埋まる（差し込めない印が残らない）。"""
    b = b_srim
    begin_chapter(b, "4")
    vals = b.tour._live_values()
    c = content.load()
    for ch in c.chapters:
        for s in ch["steps"]:
            for v in [s] + s.get("variants", []):
                for k in ("title", "body", "more"):
                    out = content.render(v.get(k, ""), vals)
                    assert "{" not in out, (s["id"], k, out)
