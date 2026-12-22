"""韓国語・中国語で開いた画面の歯止め：日本語の残り・はみ出し・書体。画面の開き方と見分け方は test_ui_english.py を使う。

SRIM_STUDIO_SHOT_DIR を付けると、各画面を PNG に残す（目で見て確かめる用）。
"""
import os
import re
from pathlib import Path

import pytest
from PySide6.QtCore import QPointF
from i18n_later import LATER as EN_LATER, allowed
from test_i18n_translations import EXTRA, chk
from test_ui_english import SCREENS, ScreenProblems, _analysis_roots, _expand, _overflow, _tour_goto, _tour_start, _visible_texts, _where
from test_ui_shell import app_window, find, no_qt_messages, open_app, process  # noqa: F401

from srim_studio import i18n
from srim_studio.app.qmlcheck import missing_glyphs
from srim_studio.core import flow
from srim_studio.tutorial import content

# 書体を中で切り替えた文（修了証）：数字用の書体の Text でも、本文は span の書体で描かれる
_SPAN = re.compile(r"<span style=\\?\"font-family:\\*'IBM Plex Sans (?:KR|SC)\\*'")


def _without_later(text: str) -> str:
    """英語の画面でも出てよい日本語（文の中の一部分）も除く。中国語は漢字を使うので、allowed() の「漢字が残っていないか」では見分けられない。"""
    for w in i18n.LANGUAGE_NAMES.values():     # 言語の名前は各言語で書いたまま出る
        text = text.replace(w, "")
    for e in (e for v in EN_LATER.values() for e in v if isinstance(e, re.Pattern)):
        text = e.sub("", text)
    return text


@pytest.fixture
def app_window_tr(request, qapp, open_app, lang):
    i18n.set_language(lang)
    yield open_app(request.getfixturevalue("backend_fake"))
    i18n.set_language("ja")


def problems_on(roots, lang) -> list[str]:
    out = []
    for root in roots:
        for it, kind in _visible_texts(root):
            text = it.property("text") or ""
            if chk.has_japanese(_without_later(text), lang) and not allowed(text, it):
                out.append(f"日本語: {text!r}  [{_where(it)}]")
            if over := _overflow(it, kind, root):
                out.append(f"はみ出し: {text!r} {over}  [{_where(it)}]")
        out += [f"書体: {p}" for p in missing_glyphs(root) if not _SPAN.search(p)]
    return out


ASSERTS_ENGLISH = {"beam_mass_manual", "degrader_may_not_stop", "degrader_check_states"}


def _practice(alias, *keys):
    """練習用の作業を今の言語で作り、例題の結果を引用文献・詳細の欄まで開く。keys の訳が画面に出ること。英語版は言語を en と決めているので別に持つ。"""
    def build(app):
        b, lang = app.backend, i18n.current()
        t = _tour_start(app, "4", begin=2)
        assert b.practice_active() and b.ws.ui["tutorial"]["lang"] == lang
        b.mode = "analysis"
        b.currentKind = "result"
        b.select("result", t.result_ids()[alias], "single")
        process(600)
        _expand(app, "result.referencesSection")
        _expand(app, "result.detailSection")
        roots = [find(app, "history"), *_analysis_roots(app)]
        shown = [it.property("text") or "" for r in roots for it, _k in _visible_texts(r)]
        for key in keys:
            assert any(i18n.t(key).strip() in x for x in shown), (key, shown)
        return roots
    return build


OWN = {
    "practice_history": _practice("A.kp", "tutorial.example.prefix.A_kp", "tutorial.example.prefix.B_combined"),
    "practice_example_b": _practice("B.combined", "presetdata.degrader.kasada-18.thick_ta"),
}


@pytest.mark.parametrize("name", list(SCREENS))
@pytest.mark.parametrize("lang", EXTRA)
def test_translated_screens(app_window_tr, lang, name):
    try:
        roots = OWN.get(name, SCREENS[name])(app_window_tr)
    except ScreenProblems:
        raise
    except AssertionError:            # 開き方の中で英語の文を確かめている画面：開いた所までの窓全体を調べる
        assert name in ASSERTS_ENGLISH
        roots = [app_window_tr.root]
    assert roots and all(r.isVisible() for r in roots), f"{name} の画面が開いていない"
    if d := os.environ.get("SRIM_STUDIO_SHOT_DIR"):
        Path(d).mkdir(parents=True, exist_ok=True)
        app_window_tr.win.grabWindow().save(str(Path(d) / f"{lang}_{name}.png"))
    problems = problems_on(roots, lang)
    if problems:
        raise ScreenProblems(f"{lang} の {name} の画面:\n" + "\n".join(problems))


def _small(app):
    app.win.setWidth(1280)
    app.win.setHeight(800)
    return app.backend


def _shot(app, name):
    if d := os.environ.get("SRIM_STUDIO_SHOT_DIR"):
        Path(d).mkdir(parents=True, exist_ok=True)
        app.win.grabWindow().save(str(Path(d) / f"{name}.png"))


@pytest.mark.parametrize("lang", EXTRA)
def test_translated_every_step_fits(app_window_tr, lang):
    """1280×800 で、全部の章の読む段・操作の段（「もっと読む」と脚注も開いて）。SRIM なしの差し替えの文も見る。"""
    app = app_window_tr
    b = _small(app)
    out, seen = [], set()
    srim_ok = b._srim_ok
    for srim in (True, False):
        for chapter in "1234":
            b._srim_ok = srim_ok
            t = _tour_start(app, chapter, begin=2)
            if not srim:
                b._srim_ok = False
                b._atomdata = None
                b.srimChanged.emit()
            for i, s in enumerate(t._steps):
                if s["kind"] not in ("read", "operate"):
                    continue
                t._go(i)
                find(app, "tourOverlay").setProperty("moreOpen", True)
                process(250)
                shown = (s["id"], t.step.get("title"), t.step.get("body"))
                if shown in seen:
                    continue
                seen.add(shown)
                _shot(app, f"{lang}_step_{s['id']}{'' if srim else '_nosrim'}")
                out += [f"{s['id']}{'' if srim else '（SRIM なし）'}: {p}" for p in problems_on([find(app, "tour.card")], lang)]
            t.suspend()
            process(100)
    assert len(seen) >= 40, len(seen)
    assert not out, "\n".join(out)


@pytest.mark.parametrize("lang", EXTRA)
def test_translated_every_quiz_fits(app_window_tr, lang):
    """1280×800 で、全問をまずまちがえ（ヒントも全部開く）、組の最後のやり直しで正しく答える。"""
    from tutorial_helpers import _wrong, quiz_answers
    app = app_window_tr
    b = _small(app)
    out, asked = [], []
    for sid in ("1-q", "2-q", "3-q", "4-6", "4-q"):
        t = _tour_goto(app, sid[0], sid)
        t.quizBegin()
        process(200)
        seen = set()
        for _ in range(20):
            if t.quiz["phase"] == "done":
                break
            qid = t.quiz["qid"]
            first = qid not in seen
            if first:
                for _ in range(len(t._c.quizzes[qid].get("hints", []))):
                    t.hint(qid)
                process(200)
                out += [f"{qid}（問・ヒント）: {p}" for p in problems_on([find(app, "tour.card")], lang)]
            r = t.answer(qid, _wrong(b, qid) if first else quiz_answers(b, qid))
            assert "errors" not in r, (qid, r)
            process(300)
            assert t.quiz["ok"] is not first, qid
            _shot(app, f"{lang}_quiz_{qid}_{'wrong' if first else 'right'}")
            out += [f"{qid}（{'まちがい' if first else '正解'}）: {p}" for p in problems_on([find(app, "tour.card")], lang)]
            seen.add(qid)
            asked.append(qid)
            t.quizNext()
            process(150)
        assert t.quiz["phase"] == "done", sid
        t.suspend()
        process(100)
    assert sorted(set(asked)) == sorted(content.load(lang).quizzes) and len(asked) == 26
    assert not out, "\n".join(out)


@pytest.mark.parametrize("width", [1280, 1440])
@pytest.mark.parametrize("lang", EXTRA)
def test_translated_calc_flow_fits(app_window_tr, lang, width):
    """分析の「計算の流れ」の図：箱（幅は固定、折り返しなし）と矢印の文が、どの範囲を代表にしても枠に収まる。平均の名前は代表の範囲で決まる。"""
    app = app_window_tr
    app.win.setWidth(width)
    app.win.setHeight(800 if width == 1280 else 900)
    SCREENS["analysis_phi"](app)
    a = app.backend.analysis
    out, seen = [], set()
    for rid in list(a._v["regionIds"]):
        a.setRepresentative(rid)
        process(200)
        name = a._region(rid)["name"]
        assert find(app, "flow.dpa").property("unit") == i18n.t("beamtext.flow.region_avg", region=flow.short_region(name))
        for nid in ("I", "flux", "phi", "vac", "vac_cm", "rho", "n", "dpa"):
            box = find(app, "flow." + nid)
            for it, _k in _visible_texts(box):
                right = it.mapToItem(box, QPointF(it.width(), 0)).x()
                seen.add(it.property("text"))
                if right > box.width() - 4:
                    out.append(f"{rid} {nid}: {it.property('text')!r} 右端 {right:.0f} / 箱 {box.width():.0f}")
        for eid in ("I-flux", "flux-phi", "vac-vac_cm", "rho-n"):
            edge = find(app, "flowEdge." + eid)
            for it, _k in _visible_texts(edge):
                seen.add(it.property("text"))
                if it.width() > edge.width() - 4:
                    out.append(f"{rid} {eid}: {it.property('text')!r} 幅 {it.width():.0f} / 矢印 {edge.width():.0f}")
        find(app, "analysis.scroll").setProperty("contentY", find(app, "analysis.flowSection").mapToItem(
            find(app, "analysis.scroll").property("contentItem"), QPointF(0, 0)).y() - 40)
        process(100)
        _shot(app, f"{lang}_flow_{width}_{rid}")
    assert i18n.t("beamtext.flow.n") in seen and len(a._v["regionIds"]) >= 3
    assert not out, "\n".join(dict.fromkeys(out))


# ---- 別の言語で作った練習用の作業の知らせ（重ね表示の上に出て、押せて、切れない） ----

def _language_notice(app, made, lang, size=(1280, 800)):
    from srim_studio.tutorial import sandbox
    from tutorial_helpers import atom_tutorial
    b = app.backend
    app.win.setWidth(size[0])
    app.win.setHeight(size[1])
    b._atomdata = atom_tutorial()
    i18n.set_language(made)
    d = sandbox.sandbox_dir()
    sandbox.create(d / "workspace.json", d / "results", True)
    i18n.set_language(lang)
    assert b.tour.start("1") == ""
    process(400)
    return find(app, "notice")


def _box(it):
    p = it.mapToScene(QPointF(0, 0))
    return p.x(), p.y(), p.x() + it.width(), p.y() + it.height()


def _apart(a, b):
    return a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]


@pytest.mark.parametrize("size", [(1280, 800), (1440, 900)])
@pytest.mark.parametrize("lang, made", [(a, b) for a in i18n.LANGUAGES for b in i18n.LANGUAGES if a != b])
def test_language_notice_fits(app_window_tr, qml_env, lang, made, size):
    app = app_window_tr
    note = _language_notice(app, made, lang, size)
    for screen in ("opening", "intro"):
        assert app.backend.tour.screen == screen
        if screen == "opening" and not note.isVisible():      # 序章のカードは高い：重なる窓では、次の章の入口まで待つ
            assert not _apart(_box(note), _box(find(app, "tour.card")))
            app.backend.tour.begin()
            process(300)
            continue
        assert note.isVisible(), screen
        _shot(app, f"notice_{lang}_{made}_{size[0]}_{screen}")
        x0, y0, x1, y1 = _box(note)
        assert 0 <= x0 and 0 <= y0 and x1 <= size[0] and y1 <= size[1]
        items = [it for it, _k in _visible_texts(note)]
        assert [it.property("text") for it in items] == [i18n.t("tour.practice_other_language", language=i18n.LANGUAGE_NAMES[made]),
                                                         i18n.t("tour.menu.reset_practice")]
        for it in items:
            bx = _box(it)
            assert x0 <= bx[0] and y0 <= bx[1] and bx[2] <= x1 and bx[3] <= y1, (it.property("text"), bx, (x0, y0, x1, y1))
            assert it.property("contentWidth") <= it.width() + 1 and it.property("contentHeight") <= it.height() + 1
            assert not it.property("truncated")
        assert _apart(_box(items[0]), _box(items[1])) and _apart(_box(note), _box(find(app, "tour.card")))
        assert missing_glyphs(note) == []
        app.backend.tour.begin()
        process(300)
    assert qml_env.messages == []


@pytest.mark.parametrize("lang", ["en"])
def test_language_notice_is_clickable_above_the_tutorial(app_window_tr, lang):
    """重ね表示の暗幕に遮られない。作り直すのはボタンを押した時だけで、文を押したら知らせを閉じるだけ。"""
    from PySide6.QtCore import QObject, Qt
    from PySide6.QtTest import QTest
    app = app_window_tr
    b = app.backend

    def press(it):
        QTest.mouseClick(app.win, Qt.LeftButton, Qt.NoModifier, it.mapToScene(QPointF(it.width() / 2, it.height() / 2)).toPoint())
        process(300)
    note = _language_notice(app, "ja", lang)
    assert app.win.findChild(QObject, "noticeTimer").property("running") is False      # 1 回しか出ないので、時間では消さない
    b.tour.begin()                       # 序章 → 章の入口
    process(300)
    text, button = [it for it, _k in _visible_texts(note)]
    press(text)
    assert not note.isVisible() and b.ws.ui["tutorial"]["lang"] == "ja" and b.practice_active()
    b.tour.suspend()
    note = _language_notice(app, "ja", lang)
    press([it for it, _k in _visible_texts(note)][1])
    assert b.practice_active() and b.ws.ui["tutorial"]["lang"] == "en"
    assert b.ws.materials["m-tut"].name == "Practice material"
    b._notify("next", "info")
    assert app.win.findChild(QObject, "noticeTimer").property("running") is True


@pytest.mark.parametrize("lang", ["en"])
def test_language_notice_never_covers_the_steps(app_window_tr, lang):
    """段に進んだら、吹き出しと目印に重なる間は出さない。"""
    app = app_window_tr
    note = _language_notice(app, "ja", lang)
    t = app.backend.tour
    t.begin()
    t.begin()
    for i, _s in enumerate(t._steps):
        t._go(i)
        process(500)
        if note.isVisible():
            holes = [h.toVariant() if hasattr(h, "toVariant") else h for h in find(app, "tourOverlay").property("holes").toVariant()]
            assert _apart(_box(note), _box(find(app, "tour.card"))), i
            assert all(_apart(_box(note), (h["x"], h["y"], h["x"] + h["w"], h["y"] + h["h"])) for h in holes), i
