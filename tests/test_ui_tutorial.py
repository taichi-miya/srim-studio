"""チュートリアルの画面（設計 TM00_CS02）：序章・章の入口・吹き出し（やること・なぜ・☐）・確認問題・バッジ・章の終わり。
offscreen・偽の Runner。各章を本物の画面のクリックと打鍵で通し（1440 × 900 と 1280 × 800）、両テーマで QML の警告 0。

押す前に「目印の真ん中が切り抜きの中にある」のを待つ（click_target）。以前の不安定さ（test_chapter1・no_srim_walk が
ときどき落ちる）は、押した瞬間の切り抜きが 250 ms ごとの測り直しより古く、動いている目印（スクロール・回し込みの途中）を
暗幕が弾くことがあったため。重ね表示は押したときに測り直すようにし、テストは切り抜きの中に入ってから押す。
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QMetaObject, QPointF, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from test_ui_shell import click, find, find_all, key, open_app, process, set_text, theme, type_char  # noqa: F401
from tutorial_helpers import atom_tutorial, begin_chapter, checks, pass_quizzes, step_id, until, wait_done, wait_step

from srim_studio.app.qmlcheck import missing_glyphs, walk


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


@pytest.fixture
def tapp(open_app, tmp_path, monkeypatch):
    import conftest
    from fakes import FakeRunner
    b = conftest._build_backend(tmp_path, monkeypatch, atom_tutorial(), str(_fake_srim(tmp_path)))
    mat = lambda: b.ws.materials.get("m-tut")        # noqa: E731
    b._runner_factory = lambda *a, **k: FakeRunner(*a, preview_ok=lambda i: mat() is not None and mat().layers[0].width_um >= 2.0,
                                                   **k)
    app = open_app(b)
    yield app
    b.run.shutdown(timeout=3)


@pytest.fixture
def tapp_nosrim(open_app, tmp_path, monkeypatch):
    """SRIM も元素データも無い PC（atomdata が None）。起動すると設定（SRIM の場所）が開く。"""
    import conftest
    b = conftest._build_backend(tmp_path, monkeypatch, None, "")
    assert b._atomdata is None
    return open_app(b)


# ---- 重ね表示の補助 ----
def overlay(app):
    return find(app, "tourOverlay")


def holes(app):
    v = overlay(app).property("holes")
    return v.toVariant() if hasattr(v, "toVariant") else v


def refresh(app):
    QMetaObject.invokeMethod(overlay(app), "refresh")
    process(30)


def settled(app, timeout_ms=6000):
    """重ね表示が落ち着く（準備の時計が止まり、切り抜きが 2 回続けて動かない）まで待つ。"""
    until(lambda: overlay(app).property("settled") is True, timeout_ms, what="重ね表示が落ち着かない")


def center_of(app, it):
    return it.mapToScene(QPointF(it.width() / 2, it.height() / 2))


def in_hole(app, it) -> bool:
    c = center_of(app, it)
    if not (0 <= c.x() < app.win.width() and 0 <= c.y() < app.win.height()):
        return False
    return any(h["x"] <= c.x() <= h["x"] + h["w"] and h["y"] <= c.y() <= h["y"] + h["h"] for h in holes(app))


def on_visible_part(it, p) -> bool:
    """点 p（窓の座標）が、部品の見えている所（スクロールの欄などで切られていない所）にあるか。"""
    a = it
    while a is not None:
        if a is it or a.clip():
            q = a.mapFromScene(QPointF(p))
            if not (0 <= q.x() < a.width() and 0 <= q.y() < a.height()):
                return False
        a = a.parentItem()
    return True


def click_target(app, name_or_get, timeout_ms=6000, pos=None, mods=Qt.NoModifier):
    """部品の真ん中（pos があればその割合の点）が切り抜きの中に入り、見えるまで待ってから押す。
    切り抜きは見えている所より 4 px 広いので、切り抜きの中というだけでは、押しても部品に届かないことがある。"""
    pos = pos or (0.5, 0.5)
    get = name_or_get if callable(name_or_get) else (lambda: find(app, name_or_get))
    t = 0
    while True:
        refresh(app)
        it = get()
        p = it.mapToScene(QPointF(it.width() * pos[0], it.height() * pos[1])).toPoint()
        if in_hole(app, it) and on_visible_part(it, p):
            break
        if t > timeout_ms:
            raise AssertionError(f"{it.objectName()} が切り抜きの中に来ない・見えない（{p} / {holes(app)}）")
        process(100)
        t += 130
    QTest.mouseClick(app.win, Qt.LeftButton, mods, p)
    process()


def wait_still(app, get, timeout_ms=6000, gap_ms=150):
    """部品の画面上の位置が 2 回（gap_ms 間隔で）続けて動かなくなるまで待つ（レイアウトのアニメーション待ち）。"""
    last, t = None, 0
    while True:
        it = get()
        p = it.mapToScene(QPointF(0, 0))
        cur = (round(p.x(), 1), round(p.y(), 1), round(it.height(), 1))
        if cur == last:
            return
        if t > timeout_ms:
            raise AssertionError(f"{it.objectName()} の位置が落ち着かない（{last} → {cur}）")
        last = cur
        process(gap_ms)
        t += gap_ms + 30


def press_next(app, b):
    """吹き出しの〔次へ〕を押す（押せるのは ☐ がそろってから）。"""
    wait_done(b)
    nb = find(app, "tour.next")
    until(lambda: nb.property("enabled") is True)
    click(app, nb)
    process(100)


def type_into(app, name, text):
    it = find(app, name)
    click_target(app, lambda: find(app, name))
    set_text(app, it, text)


def size(app, w, h):
    app.win.setWidth(w)
    app.win.setHeight(h)
    process(200)


# ---- 第 1 章：本物の画面で ----
def walk_ch1_on_screen(app, b):
    begin_chapter_on_screen(app, b, "1")
    wait_step(b, "1-1")
    settled(app)
    assert find(app, "tour.counter").property("text") == "第 1 章 1 / 8"
    assert "1 材料" in find(app, "tour.title").property("text")
    click(app, find(app, "tour.next"))                 # 読む段ははじめから〔次へ〕が押せる
    wait_step(b, "1-2")
    settled(app)
    assert find(app, "tour.next").property("enabled") is False
    # 暗幕の上（切り抜きの外）の部品は押しても何も起きない
    refresh(app)
    other = next(it for it in walk(app.root) if it.objectName().startswith("library.row.lib:") and it.isVisible()
                 and it.objectName() != "library.row.lib:sic-3c" and 0 < center_of(app, it).y() < app.win.height() - 40
                 and not in_hole(app, it))
    before = repr(b.ws.materials)
    QTest.mouseClick(app.win, Qt.LeftButton, Qt.NoModifier, center_of(app, other).toPoint())
    QTest.mouseClick(app.win, Qt.LeftButton, Qt.NoModifier, center_of(app, other).toPoint())
    process(200)
    assert repr(b.ws.materials) == before and b.tour.step["id"] == "1-2"
    row = find(app, "library.row.lib:sic-3c")
    click_target(app, lambda: find(app, "library.row.lib:sic-3c"), pos=(0.3, 0.5))     # 行に乗せると「入れる」が出る
    QTest.mouseMove(app.win, center_of(app, row).toPoint())
    process(100)
    click_target(app, "library.fill.lib:sic-3c")
    wait_done(b)
    assert step_id(b) == "1-2"                          # ✓ がそろっても勝手に進まない
    press_next(app, b)
    wait_step(b, "1-3")
    settled(app)
    click_target(app, "material.density.0")
    until(lambda: checks(b)[0])
    assert checks(b) == [True, False]
    rows = []
    until(lambda: rows.extend(_density_apply(app)) or bool(rows), 4000)
    click_target(app, lambda: _density_apply(app)[0])
    press_next(app, b)
    wait_step(b, "1-4")
    settled(app)
    info = [it for it in walk(app.root) if it.objectName().startswith("paramInfo.") and it.isVisible()]
    assert info
    click_target(app, lambda: [it for it in walk(app.root) if it.objectName().startswith("paramInfo.") and it.isVisible()][0])
    crit = [it for it in walk(app.root) if it.objectName().startswith("paramGradeCriteria.") and it.isVisible()]
    assert crit, "i の札に「おすすめ度の基準」が無い"
    press_next(app, b)
    wait_step(b, "1-5")
    settled(app)
    type_into(app, "material.width.0", "1.5")
    press_next(app, b)
    wait_step(b, "1-6")
    settled(app)
    click_target(app, "atom.0.C.ed")
    press_next(app, b)
    wait_step(b, "1-7")
    press_next(app, b)
    wait_step(b, "1-8")
    press_next(app, b)
    wait_step(b, "1-q")


def _density_apply(app):
    out = []
    for it in walk(app.root):
        n = it.objectName()
        if n.startswith("paramApply.") and it.isVisible() and "3C" in (it.parentItem().parentItem().property("row") or {}).get("phase", ""):
            out.append(it)
    return out


def begin_chapter_on_screen(app, b, c):
    assert b.tour.start(c) == ""
    process(200)
    if b.tour.screen == "opening":
        assert find(app, "tour.openingTitle").isVisible()
        click(app, find(app, "tour.begin"))
        process(100)
    assert b.tour.screen == "intro"
    assert find(app, "tour.introTitle").isVisible()
    click(app, find(app, "tour.begin"))
    process(200)


def answer_on_screen(app, b, qid, wrong=False):
    """いまの問に本物の画面で答える（選ぶ問は選択肢を押し、数値の問は打鍵）。"""
    from tutorial_helpers import _wrong, quiz_answers
    ans = _wrong(b, qid) if wrong else quiz_answers(b, qid)
    q = b.tour.quiz
    for p, a in zip(q["parts"], ans):
        if p["type"] in ("number", "duration"):
            f = find(app, f"quiz.{qid}.{p['id']}.field")
            f.forceActiveFocus()
            process()
            for ch in str(a):
                type_char(app, ch)
        elif p["type"] == "choice":
            click(app, find(app, f"quiz.{qid}.{p['id']}.opt.{a}"))
        else:
            for i in a:
                click(app, find(app, f"quiz.{qid}.{p['id']}.opt.{i}"))
    click(app, find(app, f"quiz.{qid}.submit"))
    process(100)


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_chapter1_through_the_real_screen(tapp, qml_env, mode):
    """第 1 章を、切り抜きの中の本物の部品を押して進める。☐ がそろっても勝手に進まず、〔次へ〕で進む。警告 0。"""
    app, b = tapp, tapp.backend
    b.themeMode = mode
    walk_ch1_on_screen(app, b)
    settled(app)
    assert find(app, "quiz.announce").isVisible() and "全 2 問" in find(app, "quiz.announce").property("text")
    click(app, find(app, "tour.quizBegin"))
    process(100)
    answer_on_screen(app, b, "Q1-1", wrong=True)
    assert b.tour.quiz["locked"] and not b.tour.quiz["ok"]
    click(app, find(app, "quiz.next"))
    process(100)
    answer_on_screen(app, b, "Q1-2")
    click(app, find(app, "quiz.next"))
    process(100)
    assert b.tour.quiz["qid"] == "Q1-1" and b.tour.quiz["retry"]        # まちがえた問は組の最後にもう一度
    answer_on_screen(app, b, "Q1-1")
    assert b.tour.quiz["ok"]
    click(app, find(app, "quiz.next"))
    process(100)
    assert b.tour.quiz["phase"] == "done"
    click(app, find(app, "tour.next"))
    process(300)
    assert b.tour.screen == "end"
    assert find(app, "tour.doneLine").property("text") == "材料の設定が完了しました。次はビームです。"
    assert "結晶バッジを手に入れました（1 / 4）" in find(app, "tour.awardText").property("text")
    assert b.tour.store.chapter("1")["badge"]["earned_at"]
    assert qml_env.messages == []
    assert missing_glyphs(app.root) == []


# ---- 第 2〜4 章：本物の画面で（1440 × 900 と 1280 × 800） ----
def visible_in_hole(app, name):
    """同じ objectName の部品のうち、見えていて切り抜きの中にあるもの（無ければ見えているもの）。"""
    its = [it for it in find_all(app, name) if it.isVisible()]
    refresh(app)
    for it in its:
        if in_hole(app, it):
            return it
    return its[0] if its else find(app, name)


def glyphs_ok(app):
    assert missing_glyphs(app.root) == []


def walk_ch2_on_screen(app, b):
    wait_step(b, "2-1")
    settled(app)
    glyphs_ok(app)
    click_target(app, "material.pickBeam")
    press_next(app, b)
    wait_step(b, "2-2")
    settled(app)
    click_target(app, lambda: visible_in_hole(app, "createButton"))
    until(lambda: checks(b)[0])
    type_into(app, "beam.quick", "Si 3 MeV 2+")
    press_next(app, b)
    wait_step(b, "2-3")
    settled(app)
    click_target(app, "beam.periodicButton")
    until(lambda: find(app, "beam.ionPopup").property("open") is True)
    key(app, "Escape")
    press_next(app, b)
    wait_step(b, "2-4")
    settled(app)
    glyphs_ok(app)
    press_next(app, b)
    wait_step(b, "2-5")
    settled(app)
    click_target(app, f"row.{sandbox_he()}")
    until(lambda: checks(b)[0])
    click_target(app, "beam.useDegrader")
    press_next(app, b)
    wait_step(b, "2-6")
    settled(app)
    click_target(app, "beam.degraderPreset.kasada-18")
    press_next(app, b)
    wait_step(b, "2-7")
    settled(app)
    press_next(app, b)
    wait_step(b, "2-8")
    settled(app)
    click_target(app, f"row.{b.tour._id('si_beam')}")
    press_next(app, b)
    wait_step(b, "2-q")


def sandbox_he():
    from srim_studio.tutorial import sandbox
    return sandbox.HE_ID


def walk_ch3_on_screen(app, b):
    wait_step(b, "3-1")
    settled(app)
    if b.tour.state()["tour"]["prepared_calc"]:
        assert b.tour.step["completed"]
    else:
        click_target(app, "beam.makeCalc")
    press_next(app, b)
    wait_step(b, "3-2")
    settled(app)
    seg = [it for it in find_all(app, "calcView.mode") if it.isVisible()]
    if seg and in_hole(app, seg[0]):
        click_target(app, lambda: [it for it in find_all(app, "calcView.mode") if it.isVisible()][0], pos=(0.25, 0.5))
    else:
        click_target(app, "calc.mode.1")
    press_next(app, b)
    wait_step(b, "3-3")
    settled(app)
    type_into(app, "calcView.ions", "10000")
    press_next(app, b)
    wait_step(b, "3-4")
    settled(app)
    click_target(app, "calc.reestimate")
    until(lambda: find(app, "tour.busy").isVisible() or b.tour.step["completed"], 5000)   # 計算中の印が吹き出しの札にも出る
    wait_done(b, 20000)
    press_next(app, b)
    wait_step(b, "3-5")
    settled(app)
    out = [it for it in find_all(app, "calc.preview.out.0") if it.isVisible()]
    assert out and out[0].property("text") == "突き抜け 5"            # 底の線の右の帯に、突き抜けの数（赤）
    press_next(app, b)
    wait_step(b, "3-6")
    settled(app)
    click_target(app, "calc.preview.fix.0")
    until(lambda: checks(b)[0])
    type_into(app, "material.width.0", "2")
    press_next(app, b)
    wait_step(b, "3-7")
    settled(app)
    click_target(app, "flowStep.2")
    until(lambda: checks(b)[0])
    click_target(app, "calc.reestimate")
    wait_done(b, 20000)
    press_next(app, b)
    wait_step(b, "3-8")
    settled(app)
    if not b.tour.step["completed"]:
        click_target(app, "calc.advice.apply")
    press_next(app, b)
    wait_step(b, "3-9")
    settled(app)
    click_target(app, "calc.primary")
    press_next(app, b)
    wait_step(b, "3-10")
    wait_done(b, 30000)
    press_next(app, b)
    wait_step(b, "3-q")


def walk_ch4_on_screen(app, b):
    wait_step(b, "4-1")
    settled(app)
    click_target(app, "modeSwitch", pos=(0.75, 0.5))
    until(lambda: checks(b)[0])
    ids = b.tour.result_ids()
    run = b.tour.resolve_anchor("history.mineRun")
    click_target(app, run)
    click_target(app, f"runBatch.{b.tour._id('calc')}")
    press_next(app, b)
    wait_step(b, "4-2")
    settled(app)
    click_target(app, lambda: find(app, "looseResult." + ids["A.kp"]), mods=Qt.ControlModifier)   # Ctrl を押しながら：重ねる
    until(lambda: checks(b)[0])
    assert len(b._sel["result"]) == 2 and find(app, "compareView").isVisible()
    press_next(app, b)
    wait_step(b, "4-3")
    settled(app)
    click_target(app, lambda: find(app, "looseResult." + ids["A.kp"]))
    press_next(app, b)
    wait_step(b, "4-4")
    settled(app)
    assert "1.45 µm" in b.tour.step["body"] and "1.47 µm" in b.tour.step["body"] and "1.70 µm" in b.tour.step["body"]
    press_next(app, b)
    wait_step(b, "4-5")
    settled(app)
    type_into(app, "analysis.phi", "1e16")
    press_next(app, b)
    wait_step(b, "4-6")
    settled(app)
    click(app, find(app, "tour.quizBegin"))
    process(100)
    answer_on_screen(app, b, "Q4-1")
    click(app, find(app, "quiz.next"))
    answer_on_screen(app, b, "Q4-2")
    click(app, find(app, "quiz.next"))
    process(100)
    click(app, find(app, "tour.next"))
    wait_step(b, "4-7")
    settled(app)
    click_target(app, "region.peak")
    until(lambda: checks(b)[0])
    click_target(app, "region.damage_layer")
    press_next(app, b)
    wait_step(b, "4-8")
    settled(app)
    for name, val in (("plan.target_dpa", "1"), ("plan.current_uA", "1"), ("plan.charge", "2"), ("plan.area_cm2", "1")):
        its = [x for x in find_all(app, name) if x.isVisible()]
        if its:
            type_into(app, name, val)
    press_next(app, b)
    wait_step(b, "4-9")
    settled(app)
    glyphs_ok(app)
    press_next(app, b)
    wait_step(b, "4-10")
    settled(app)
    click_target(app, "band.indent")
    press_next(app, b)
    wait_step(b, "4-11")
    settled(app)
    click_target(app, lambda: find(app, "looseResult." + ids["B.combined"]))
    click_target(app, "analysis.degrader.basis", pos=(0.75, 0.5))
    until(lambda: checks(b)[1])
    click_target(app, "analysis.degrader.basis", pos=(0.25, 0.5))
    press_next(app, b)
    wait_step(b, "4-12")
    settled(app)
    main = b.tour.resolve_anchor("history.main").split("|")
    target = next(n for n in main if any(x.isVisible() for x in find_all(app, n)))
    click_target(app, target)
    settled(app)
    wait_still(app, lambda: find(app, "result.referencesSection").childItems()[1])   # 結果が替わって右の欄の中身が動き終えてから押す
    click_target(app, lambda: find(app, "result.referencesSection").childItems()[1])
    press_next(app, b)
    wait_step(b, "4-q")


def quiz_set_on_screen(app, b, wrong=()):
    settled(app)
    click(app, find(app, "tour.quizBegin"))
    process(100)
    for _ in range(12):
        q = b.tour.quiz
        if q["phase"] == "done":
            break
        qid = q["qid"]
        answer_on_screen(app, b, qid, wrong=(qid in wrong and not q["retry"]))
        click(app, find(app, "quiz.next"))
        process(100)
    click(app, find(app, "tour.next"))
    until(lambda: b.tour.screen == "end")


@pytest.mark.parametrize("size", [(1440, 900), (1280, 800)])
def test_whole_course_through_the_real_screen(tapp, qml_env, size):
    """序章から第 4 章の認定まで、本物の画面のクリックと打鍵で通す（1440 は明るい、1280 は暗いテーマ）。"""
    app, b = tapp, tapp.backend
    app.win.setWidth(size[0])
    app.win.setHeight(size[1])
    process(200)
    b.themeMode = "light" if size[0] >= 1440 else "dark"
    walk_ch1_on_screen(app, b)
    quiz_set_on_screen(app, b)
    click(app, find(app, "tour.nextChapter"))
    process(200)
    click(app, find(app, "tour.begin"))
    walk_ch2_on_screen(app, b)
    quiz_set_on_screen(app, b, wrong={"Q2-2"})
    click(app, find(app, "tour.nextChapter"))
    process(200)
    click(app, find(app, "tour.begin"))
    walk_ch3_on_screen(app, b)
    quiz_set_on_screen(app, b)
    click(app, find(app, "tour.nextChapter"))
    process(200)
    click(app, find(app, "tour.begin"))
    walk_ch4_on_screen(app, b)
    quiz_set_on_screen(app, b, wrong={"Q4-6"})
    assert b.tour.progress["badges"] == 4 and b.tour.progress["certifiedAt"]
    assert find(app, "tour.certified").isVisible()
    assert qml_env.messages == []
    glyphs_ok(app)


def test_no_srim_walk_on_screen(tapp_nosrim, qml_env):
    """SRIM なし：1-2 はライブラリの i（中身）、1-7 は SRIM の既定値の一言、2-6 は例題 B のホイール、第 3 章は鍵、第 4 章は例題 A。"""
    app, b = tapp_nosrim, tapp_nosrim.backend
    assert not b.tour.srimAvailable
    begin_chapter_on_screen(app, b, "1")
    assert not app.win.property("settingsOpen")             # 段に入ると設定は閉じ、本物の画面の上を歩く
    wait_step(b, "1-1")
    press_next(app, b)
    wait_step(b, "1-2")
    settled(app)
    assert "中身" in b.tour.step["title"]
    click_target(app, "library.info.lib:sic-3c")
    press_next(app, b)
    wait_step(b, "1-3")
    settled(app)
    click_target(app, "material.density.0")
    click_target(app, lambda: _density_apply(app)[0])
    press_next(app, b)
    b.tour.suspend()
    b.tour.start("2")
    b.tour.begin()
    b.tour._go(5)                                           # 2-6
    wait_step(b, "2-6")
    settled(app)
    assert "例題 B" in b.tour.checks[0]["text"]
    b.select("beam", sandbox_he(), "single")
    process(200)
    find(app, "beamView").setProperty("degWanted", True)
    settled(app)
    click_target(app, f"beam.degrader.{b.tour._id('wheelB')}")
    press_next(app, b)
    wait_step(b, "2-7")
    b.tour.suspend()
    assert b.tour.start("3") != ""                            # 第 3 章は SRIM が要る
    begin_chapter_on_screen(app, b, "4")
    wait_step(b, "4-1")
    assert "SRIM がまだ無い" in b.tour.step["body"]
    assert qml_env.messages == []
    glyphs_ok(app)


def test_quiz_numbers_accept_integers_full_width_and_ime(tapp, qml_env):
    """数値の欄：半角の「4」、全角の「４」、日本語入力で変換を確定する前の「４」（下線つき）のまま〔答える〕でも受ける（指摘 17）。"""
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtGui import QInputMethodEvent
    app, b = tapp, tapp.backend
    b.tour.start("1")
    b.tour.begin()
    b.tour.begin()
    b.tour._go(next(i for i, s in enumerate(b.tour._steps) if s["id"] == "1-q"))
    for text, how in (("4", "keys"), ("４", "keys"), ("４", "preedit")):
        b.tour.store.quiz("3", "Q3-3")["solved"] = False
        b.tour.suspend()
        b.tour.start("3") if b.tour.srimAvailable else None
        b.tour.begin()
        b.tour.begin()
        b.tour._go(next(i for i, s in enumerate(b.tour._steps) if s["id"] == "3-q"))
        process(200)
        b.tour.quizBegin()
        for qid in ("Q3-1", "Q3-2"):
            from tutorial_helpers import quiz_answers
            b.tour.answer(qid, quiz_answers(b, qid))
            b.tour.quizNext()
        process(200)
        assert b.tour.quiz["qid"] == "Q3-3"
        f = find(app, "quiz.Q3-3.x.field")
        click(app, f)
        if how == "keys":
            type_char(app, text)
        else:
            QCoreApplication.sendEvent(app.win.activeFocusItem(), QInputMethodEvent(text, []))
        process(50)
        click(app, find(app, "quiz.Q3-3.submit"))
        process(100)
        assert b.tour.quiz["locked"] and b.tour.quiz["ok"], (text, how, b.tour.quiz["parts"][0])
        assert find(app, "quiz.Q3-3.x.verdict").property("text") == "正解"
    assert qml_env.messages == []


def test_quiz_locks_colours_and_correct_highlight(tapp, qml_env):
    """答えると選択肢は固まり、まちがいは赤（✕・まちがい）、正しい選択肢は緑の枠（これが正解）。もう押しても変わらない。"""
    app, b = tapp, tapp.backend
    b.tour.start("2")
    b.tour.begin()
    b.tour._go(next(i for i, s in enumerate(b.tour._steps) if s["id"] == "2-q"))
    process(200)
    click(app, find(app, "tour.quizBegin"))
    process(100)
    click(app, find(app, "quiz.Q2-1.x.opt.1"))
    click(app, find(app, "quiz.Q2-1.submit"))
    process(100)
    q = b.tour.quiz
    assert q["locked"] and not q["ok"]
    wrong = find(app, "quiz.Q2-1.x.opt.1")
    right = find(app, "quiz.Q2-1.x.opt.0")
    assert find(app, "quiz.Q2-1.x.opt.1.mark").property("text") == "まちがい"
    assert find(app, "quiz.Q2-1.x.opt.0.mark").property("text") == "これが正解"
    assert wrong.property("st") == "wrong" and right.property("st") == "missed"     # 赤の塗り・緑の枠（色は st で決まる）
    click(app, find(app, "quiz.Q2-1.x.opt.0"))                  # 固まったあとは押しても選び直せない
    assert b.tour.quiz["parts"][0]["options"][0]["state"] in ("missed", "right") and b.tour.quiz["locked"]
    assert not b.tour.store.quiz("2", "Q2-1")["solved"]
    assert "SRIM はイオンの種類とエネルギーで計算し" in find(app, "quiz.Q2-1.x.feedback").property("text")
    assert qml_env.messages == []


def test_reduce_motion_keyboard_and_focus_to_next(tapp):
    """☐ がそろうとフォーカスが〔次へ〕に移り、Enter で進む。F6 で吹き出しとアプリを行き来。動きを減らす設定ではすぐ切り替わる。"""
    app, b = tapp, tapp.backend
    b._cfg.motion = "reduce"
    b.motionChanged.emit()
    process()
    assert theme(app).property("reduceMotion")
    begin_chapter_on_screen(app, b, "1")
    wait_step(b, "1-1")
    ov = overlay(app)
    ov.setProperty("hx", 700.0)
    assert ov.property("hx") == 700.0
    key(app, "F6")
    key(app, "Return")                                      # 読む段は Enter で次へ
    wait_step(b, "1-2")
    settled(app)
    b.library.fillLayer(b.tour._id("mat"), 0, "lib:sic-3c")
    wait_done(b)
    process(300)
    fi = app.win.activeFocusItem()
    assert fi is not None and fi.objectName() == "tour.next"
    key(app, "Return")
    wait_step(b, "1-3")


def test_badges_render_every_kind_and_progress(qml_env):
    from qt_helpers import load_inline
    for kind in ("crystal", "ion", "split", "graph"):
        for prog, earned in ((0.0, False), (0.4, False), (1.0, True)):
            item = load_inline("import QtQuick\nimport \"tutorial\"\nGymBadge { implicitWidth: 96; kind: \"%s\"; progress: %s; earned: %s }"
                               % (kind, prog, "true" if earned else "false"), size=(120, 120))
            img = item.window().grabWindow()
            assert not img.isNull()
            px = {img.pixel(x, y) for x in range(0, 120, 6) for y in range(0, 120, 6)}
            assert len(px) > 2, (kind, prog)                    # 何かが描かれている
    assert qml_env.messages == []


def test_profile_card_settings_and_about(tapp, qml_env):
    app, b = tapp, tapp.backend
    st = b.tour.store
    click(app, find(app, "tour.profile"))
    assert find(app, "tour.profileCard").isVisible()
    assert find(app, "tutorial.chapter.1.start").isVisible()
    assert find(app, "tour.card.badge.1").isVisible()
    key(app, "Escape")
    assert not find(app, "tour.profileCard").isVisible()
    for c in ("1", "2", "3", "4"):
        st.chapter(c)["state"] = "done"
        st.chapter(c)["badge"]["earned_at"] = "2026-12-15"
    st.try_certify("0.1.0")
    b.tour.changed.emit()
    b.settingsRequested.emit()
    process(300)
    assert find(app, "settings.about.badge").property("text") == "2026-12-15 認定"
    assert qml_env.messages == []


def test_certificate_png_with_four_badges(tapp, tmp_path, qtbot):
    app, b = tapp, tapp.backend
    st = b.tour.store
    for c in ("1", "2", "3", "4"):
        st.chapter(c)["badge"]["earned_at"] = "2026-12-15"
    st.try_certify("0.1.0")
    out1 = tmp_path / "cert_blank.png"
    assert b.tour.exportCertificate(str(out1)) == ""
    qtbot.waitUntil(lambda: out1.exists(), timeout=5000)
    img = QImage(str(out1))
    assert (img.width(), img.height()) == (1600, 1132)
    # 4 つのバッジ（各 120 px、y ≒ 470〜590）が描かれている：その帯に強調色の画素がある
    band = {img.pixel(x, y) for x in range(120, 1000, 4) for y in range(470, 600, 4)}
    assert len(band) > 10
    b.tour.setCertificate("試験 太郎", "例の大学")
    assert json.loads((Path(st.path)).read_text(encoding="utf-8"))["certificate"]["name"] == "試験 太郎"
    out2 = tmp_path / "cert_named.png"
    b.tour.exportCertificate(str(out2))
    qtbot.waitUntil(lambda: out2.exists(), timeout=5000)
    assert out1.read_bytes() != out2.read_bytes()


def test_first_launch_dialog_then_opening(open_app, tmp_path, monkeypatch, atom_mini, qml_env):
    import conftest
    monkeypatch.setenv("SRIM_STUDIO_TUTORIAL_PROMPT", "1")
    b = conftest._build_backend(tmp_path, monkeypatch, atom_mini, "")
    app = open_app(b)
    dlg = find(app, "firstLaunch")
    assert not dlg.isVisible() and app.win.property("settingsOpen")
    click(app, find(app, "settingsClose"))
    process(100)
    assert dlg.isVisible() and find(app, "firstLaunch.noSrim").isVisible()
    key(app, "Escape")
    assert not dlg.isVisible() and b.tour.progress["firstAnswer"] == "later" and find(app, "tour.profile.dot").isVisible()
    b.tour.clearFirstLaunch()
    process()
    click(app, find(app, "firstLaunch.accept"))
    process(300)
    assert b.practice and b.tour.screen == "opening"         # 受けると、まず序章（全景）
    assert find(app, "tour.openingTitle").property("text") == "一緒に SiC に Si を打つ計算をしてみましょう"
    for c in "1234":
        assert find(app, f"tour.openingBox.{c}").isVisible()
    click(app, find(app, "tour.later"))                       # 〔あとで〕は初回の「あとで」と同じ（札に点）
    assert not b.practice and find(app, "tour.profile.dot").isVisible()
    assert qml_env.messages == []


def test_every_text_renders_without_missing_glyphs(tapp, qml_env):
    """全部の段の見出し・本文・☐・見るところ・もっと読む・脚注、全部の確認問題の文・選択肢・解説・返事を、両テーマで描いて字の欠けが無いこと。"""
    from srim_studio.tutorial import content
    app, b = tapp, tapp.backend
    c = content.load()
    vals = b.tour._live_values() if b.practice else b.tour.values()
    texts = [c.opening["title"], c.opening["lead"], c.opening["note"]] + list(c.opening["can"])
    for ch in c.chapters:
        texts += [ch["goal"], ch["done_line"]] + list(ch["learn"]) + list(ch["did"])
        for s in ch["steps"]:
            for v in [s] + s.get("variants", []):
                for k in ("title", "body", "more"):
                    texts.append(content.render(v.get(k, ""), {**vals, "pv_transmitted": 14.0, "threads": 8.0, "eta": "20 秒",
                                                              "why_no_mine": ""}))
                texts += [ck["text"] for ck in v.get("checks", [])] + [w["text"] for ck in v.get("checks", []) for w in ck.get("warn", [])]
                texts += list(v.get("look", [])) + [n["text"] for n in v.get("notes", [])]
    for q in c.quizzes.values():
        texts += [content.render(q.get(k, ""), vals) for k in ("prompt", "solution", "explain")]
        texts += [content.render(h, vals) for h in q["hints"]]
        for p in q["parts"]:
            texts += [content.render(t, vals) for t in [p.get("label", "")] + list(p.get("options", [])) +
                      list((p.get("wrong") or {}).values()) + [m["text"] for m in p.get("mistakes", [])]]
    begin_chapter(b, "1")
    process(300)
    probe = find(app, "tour.text")
    for mode in ("light", "dark"):
        b.themeMode = mode
        process(100)
        for t in texts:
            if not t:
                continue
            probe.setProperty("text", t)
            process(1)
            assert missing_glyphs(probe.parentItem()) == [], t
    assert qml_env.messages == []


@pytest.mark.parametrize("size", [(1440, 900), (1280, 800)])
def test_callout_leaves_the_auto_switch_visible(tapp, qml_env, size):
    """3-8：どの空きも目印に重なるときは、目印すべての上か下の帯に縮めて置く。「おまかせ」の切り替えを吹き出しが隠さず、
    縮めても本文のスクロール域が ☐ やボタンの列に重ならない。"""
    app, b = tapp, tapp.backend
    app.win.setWidth(size[0])
    app.win.setHeight(size[1])
    process(200)
    begin_chapter(b, "3")
    cid = b.tour._id("calc")
    b.select("calc", cid, "single")
    b.run.estimate([cid])
    until(lambda: b.run.state == "idle" and b.run.previewFor(cid), 20000)
    b.tour._go(next(i for i, s in enumerate(b.tour._steps) if s["id"] == "3-8"))
    wait_step(b, "3-8")
    settled(app)
    card = find(app, "tour.card")
    r = (card.x(), card.y(), card.width(), card.height())
    sw = next(it for it in find_all(app, "calc.concAuto") if it.isVisible())
    c = sw.mapToScene(QPointF(0, 0))
    assert not (r[0] < c.x() + sw.width() and c.x() < r[0] + r[2] and r[1] < c.y() + sw.height() and c.y() < r[1] + r[3]), (r, c)
    scroll, bottom = find(app, "tour.stepScroll"), find(app, "tour.stepBottom")
    assert scroll.height() >= 40 and scroll.y() + scroll.height() <= bottom.y() + 1, (scroll.y(), scroll.height(), bottom.y())
    assert qml_env.messages == []


def test_references_opened_before_switching_result_counts(tapp, qml_env):
    """4-12：「引用文献」を開いたまま、履歴で自分の結果（または例題 A）に戻っても、☐「引用文献を開く」が付く。"""
    app, b = tapp, tapp.backend
    begin_chapter(b, "4")
    b.tour._go(next(i for i, s in enumerate(b.tour._steps) if s["id"] == "4-12"))
    wait_step(b, "4-12")
    settled(app)
    ids = b.tour.result_ids()
    b.select("result", ids["B.combined"], "single")
    settled(app)
    click_target(app, lambda: find(app, "result.referencesSection").childItems()[1])
    until(lambda: find(app, "result.referencesSection").property("expanded") is True)
    assert checks(b) == [False, False]
    b.select("result", ids["main"], "single")
    wait_done(b)


def test_click_target_waits_until_the_click_point_is_visible(tapp, qml_env):
    """4-12：見出しの真ん中が欄の下端のすぐ外（切り抜きの余白 4 px の中）にあるとき、click_target は押さずに、見えてから押す。"""
    app, b = tapp, tapp.backend
    begin_chapter(b, "4")
    b.tour._go(next(i for i, s in enumerate(b.tour._steps) if s["id"] == "4-12"))
    wait_step(b, "4-12")
    settled(app)
    b.select("result", b.tour.result_ids()["B.combined"], "single")
    settled(app)
    sec = find(app, "result.referencesSection")
    head = lambda: sec.childItems()[1]        # noqa: E731
    wait_still(app, head)
    fl = head()
    while fl and fl.property("contentY") is None:
        fl = fl.parentItem()
    y = head().mapToItem(fl.property("contentItem"), QPointF(0, 0)).y()
    overlay(app).setProperty("_scrolled", {})
    overlay(app).setProperty("_wheelAt", time.time() * 1000)   # 1.5 秒は重ね表示がスクロールしない（押した直後と同じ）
    fl.setProperty("contentY", y + head().height() / 2 - 2 - fl.height())      # 真ん中が下端の 2 px 外
    process(30)
    assert in_hole(app, head()) and not on_visible_part(head(), center_of(app, head()))
    click_target(app, head)
    assert sec.property("expanded") is True


def test_press_on_half_visible_anchor_does_not_scroll_the_pane(tapp, qml_env):
    """4-12：「引用文献」の見出しが半分だけ見えている所を押しても、重ね表示が欄をスクロールして押した先をずらさない（クリックが届く）。"""
    app, b = tapp, tapp.backend
    begin_chapter(b, "4")
    b.tour._go(next(i for i, s in enumerate(b.tour._steps) if s["id"] == "4-12"))
    wait_step(b, "4-12")
    settled(app)
    b.select("result", b.tour.result_ids()["B.combined"], "single")
    settled(app)
    sec = find(app, "result.referencesSection")
    head = lambda: sec.childItems()[1]
    wait_still(app, head)
    fl = head()
    while fl and fl.property("contentY") is None:
        fl = fl.parentItem()
    assert fl is not None
    h = head().height()
    # 見出しの上半分だけが見える位置まで、欄の下端を見出しの途中に合わせる
    y = head().mapToItem(fl.property("contentItem"), QPointF(0, 0)).y()
    overlay(app).setProperty("_scrolled", {})
    overlay(app).setProperty("_wheelAt", time.time() * 1000)   # 位置合わせの間は 250 ms の時計に動かされないよう押さえておく
    fl.setProperty("contentY", y + h / 2 - fl.height())
    process(30)
    overlay(app).setProperty("_wheelAt", 0)   # 押す直前に外す（この先はイベントを回さない）
    top = head().mapToScene(QPointF(0, 0)).y()
    bottom_edge = fl.mapToScene(QPointF(0, fl.height())).y()
    assert top < bottom_edge < top + h, (top, bottom_edge, h)    # 半分だけ見えている
    before = fl.property("contentY")
    p = QPointF(head().mapToScene(QPointF(head().width() / 2, 0)).x(), top + (bottom_edge - top) / 2).toPoint()
    QTest.mousePress(app.win, Qt.LeftButton, Qt.NoModifier, p)
    process(30)
    assert fl.property("contentY") == before, (before, fl.property("contentY"))   # 押している間は動かない
    QTest.mouseRelease(app.win, Qt.LeftButton, Qt.NoModifier, p)
    process(100)
    assert sec.property("expanded") is True
