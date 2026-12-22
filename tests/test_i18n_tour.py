"""チュートリアルの枠（12 冊目）の focused test：tour_ctl.py の組み立てる文（English と日本語のそのまま）、
QML が呼ぶキーと差し込み名が辞書と合っていること。章・段・問の文（5 冊目）は見ない。"""
import re
from pathlib import Path

import pytest
from test_ui_english import backend_fake_en  # noqa: F401
from tutorial_helpers import atom_tutorial

from srim_studio import i18n

QML_DIR = Path(__file__).resolve().parent.parent / "srim_studio" / "qml"
QML_FILES = sorted((QML_DIR / "tutorial").glob("*.qml")) + [QML_DIR / "components" / "TipsCarousel.qml",
                                                              QML_DIR / "components" / "LaneDiagram.qml"]
CALL = re.compile(r"i18n\.(t1|t|tn)\(")


def _args(src: str, start: int) -> list[str]:
    """start（「(」の次）から対応する「)」までの、いちばん外側のカンマで分けた引数。"""
    depth, args, cur, i, quote = 0, [], [], start, ""
    while i < len(src):
        c = src[i]
        if quote:
            cur.append(c)
            if c == "\\":
                cur.append(src[i + 1])
                i += 1
            elif c == quote:
                quote = ""
        elif c in "\"'":
            quote = c
            cur.append(c)
        elif c in "([{":
            depth += 1
            cur.append(c)
        elif c in ")]}":
            if depth == 0:
                args.append("".join(cur).strip())
                return args
            depth -= 1
            cur.append(c)
        elif c == "," and depth == 0:
            args.append("".join(cur).strip())
            cur = []
        else:
            cur.append(c)
        i += 1
    raise AssertionError("呼び出しが閉じていない")


def _object_names(obj: str) -> set:
    """`{a: …, b: …}` のいちばん外側のキー名（中の呼び出しの `{…}` は見ない）。"""
    out, depth, quote, i = set(), 0, "", 0
    while i < len(obj):
        c = obj[i]
        if quote:
            if c == "\\":
                i += 1
            elif c == quote:
                quote = ""
        elif c in "\"'":
            quote = c
        elif c in "([{":
            depth += 1
            if depth == 1 and c == "{":
                m = re.match(r"\s*(\w+)\s*:", obj[i + 1:])
                if m:
                    out.add(m.group(1))
        elif c in ")]}":
            depth -= 1
        elif c == "," and depth == 1:
            m = re.match(r"\s*(\w+)\s*:", obj[i + 1:])
            if m:
                out.add(m.group(1))
        i += 1
    return out


def _qml_calls():
    for f in QML_FILES:
        src = f.read_text(encoding="utf-8")
        for m in CALL.finditer(src):
            line = src.count("\n", 0, m.start()) + 1
            args = _args(src, m.end())
            keys = re.findall(r'"([a-z_]+\.[A-Za-z0-9_.]+)"', args[0])
            i = 2 if m.group(1) == "tn" else 1
            names = _object_names(args[i]) if len(args) > i else set()
            yield f"{f.name}:{line}", m.group(1), keys, names


def test_qml_keys_exist_and_params_match():
    """QML が呼ぶキーは両言語の辞書にあり、差し込み名が辞書の `{…}` と同じ（ずれると利用者の画面で ja に落ちる）。"""
    ja, en = i18n.catalog("ja"), i18n.catalog("en")
    seen = 0
    for where, kind, keys, names in _qml_calls():
        assert keys, f"{where}: キーが読めない"
        for k in keys:
            seen += 1
            assert k in ja and k in en, f"{where}: {k} が辞書に無い"
            holders = set(re.findall(r"\{(\w+)\}", ja[k]))
            if kind == "tn":
                assert isinstance(en[k], dict), f"{where}: {k} は複数形ではない"
                holders.discard("n")
            else:
                assert isinstance(en[k], str), f"{where}: {k} は複数形（tn を使う）"
            ok = holders <= names if len(keys) > 1 else names == holders     # 条件で選ぶキーは、共通の差し込み名から要る分を使う
            assert ok, f"{where}: {k} の差し込み名 {sorted(names)} ≠ {sorted(holders)}"
    assert seen > 100


@pytest.fixture
def ja_tour(backend_fake, monkeypatch):
    return backend_fake


def _start(b):
    b._atomdata = atom_tutorial()
    assert b.tour.start("1") == ""
    b.tour.begin()
    b.tour.begin()


def test_english_tour_texts(backend_fake_en):
    b = backend_fake_en
    t = b.tour
    b._atomdata = None                       # SRIM の元素データが無い PC
    assert t._live_values()["why_no_mine"] == "SRIM is not set up yet, so "
    assert t.start("3") == "Chapter 3 needs SRIM. Import SRIM in Settings to take it"
    assert b._notice["text"] == "Chapter 3 needs SRIM. Import SRIM in Settings to take it"
    assert t.start("9") == "There is no such chapter"
    assert t.redoDelegated("1") == "There are no steps that were done for you"
    assert t.exportCertificate("") == "Not certified yet (you are certified once you have all four badges)"
    assert t.certificateSaved("") == "Could not export it"
    assert b._notice["text"] == "Could not export the certificate"
    _start(b)
    assert t.step["counter"] == "Chapter 1: 1 / 8"
    assert t.progress["chapters"][0]["label"] == "From chapter 1, 1 / 8"
    t._go(next(i for i, s in enumerate(t._steps) if s["id"] == "1-q"))
    assert t.step["counter"] == "Chapter 1 quiz"
    assert t.progress["chapters"][0]["label"] == "From the chapter 1 quiz"
    t.suspend()
    assert t.start("1") == "" and t.card["chapterJa"] == "Chapter 1"
    t.suspend()
    assert t.resetPractice() == ""
    assert b._notice["text"] == "The practice workspace was reset"
    t.start("1")
    t.begin()
    t.begin()
    t._complete(True)
    assert t.message == "Done for you"
    t._complete(False)
    assert t.message == "Done"
    assert t.certificateDefaultPath().endswith("SRIMStudio_certificate.png")
    assert i18n.t("tour.cert.dialog_title") == "Save the certificate" and i18n.t("tour.cert.png_filter") == "PNG image (*.png)"
    assert i18n.t("tour.cert.exported", name="a.png") == "Exported the certificate: a.png"
    assert i18n.t("tour.err.save_failed", reason="disk full") == "Could not save the tutorial progress (disk full)"
    assert i18n.t("tour.err.practice_failed", reason="x") == "Could not create the practice workspace (x)"
    assert i18n.t("tour.err.rebuild_failed", reason="x") == "Could not rebuild it (x)"


def test_japanese_tour_texts_unchanged(backend_fake):
    b = backend_fake
    t = b.tour
    b._atomdata = None
    assert t._live_values()["why_no_mine"] == "SRIM がまだ無いので、"
    assert t.start("3") == "第 3 章は SRIM が要ります。設定で SRIM を取り込むと受けられます"
    assert b._notice["text"] == "第 3 章は SRIM が要ります。設定で SRIM を取り込むと受けられます"
    assert t.start("9") == "その章はありません"
    assert t.redoDelegated("1") == "代わりにやった段はありません"
    assert t.exportCertificate("") == "まだ認定されていません（4 つのバッジがそろうと認定）"
    assert t.certificateSaved("") == "書き出せませんでした"
    assert b._notice["text"] == "修了証を書き出せませんでした"
    _start(b)
    assert t.step["counter"] == "第 1 章 1 / 8"
    assert t.progress["chapters"][0]["label"] == "第 1 章 1 / 8 から"
    t._go(next(i for i, s in enumerate(t._steps) if s["id"] == "1-q"))
    assert t.step["counter"] == "第 1 章 確認問題"
    assert t.progress["chapters"][0]["label"] == "第 1 章 確認問題から"
    t.suspend()
    assert t.start("1") == "" and t.card["chapterJa"] == "第 1 章"
    t.suspend()
    assert t.resetPractice() == ""
    assert b._notice["text"] == "練習用の作業を最初からにしました"
    t.start("1")
    t.begin()
    t.begin()
    t._complete(True)
    assert t.message == "代わりにやりました"
    t._complete(False)
    assert t.message == "できました"
    assert i18n.t("tour.err.save_failed", reason="x") == "チュートリアルの記録を保存できませんでした（x）"
    assert i18n.t("tour.err.practice_failed", reason="x") == "練習用の作業を作れませんでした（x）"
    assert i18n.t("tour.err.rebuild_failed", reason="x") == "作り直せませんでした（x）"
    assert i18n.t("tour.cert.exported", name="a.png") == "修了証を書き出しました：a.png"
    assert i18n.t("tour.cert.dialog_title") == "修了証を保存" and i18n.t("tour.cert.png_filter") == "PNG 画像 (*.png)"
    assert i18n.t("tour.eta_default") == "1 分ほど"
    assert i18n.t("tour.why_no_calc") == "第 3 章の計算がまだ無いので、"


def test_tour_frame_sentences_in_both_languages():
    """QML が組み立てる枠の文：ja はもとの文字列と同じ、en は語順と複数形が合っている。"""
    ja = lambda k, **kw: i18n.t(k, **kw)       # noqa: E731
    assert ja("tour.award_announce", badge="結晶バッジ", count=2) == "結晶バッジを手に入れました。4 つのうち 2 つ目です"
    assert ja("tour.chapter_title", id="1", title="材料の設定") == "第 1 章\u3000材料の設定"
    assert ja("tour.state.earned_redo", date="2026-12-15") == "2026-12-15 にもらった（やり直し中）"
    assert i18n.tn("tour.award.delegated", 2, badge="イオンバッジ") == "代わりにやった段が 2 つあります。自分でやり直すとイオンバッジがもらえます"
    assert i18n.tn("tour.intro.how_value", 2, badge="結晶バッジ").endswith("確認問題（2 問）があり、結晶バッジがもらえます。")
    assert ja("tour.look", text="x") == "見るところ：x" and ja("tour.quiz.hint_n", n=2, text="x") == "ヒント 2：x"
    assert ja("tour.quiz.wrong_answer_is", answer="4 倍") == "まちがい\u3000正解は 4 倍"
    assert ja("tour.quiz.solution", text="x") == "解き方：x"
    assert ja("tour.history", list=ja("tour.history.item", date="2026-11-01", kind="major")) == "前の版の認定：2026-11-01（major）"
    assert ja("tour.certified_line", date="2026-12-15") == "4 つのバッジがそろいました。SRIM Studio 認定（2026-12-15）。右上の札から修了証を書き出せます。"
    assert ja("tour.end.counter", n="2") == "第 2 章の終わり"
    assert ja("tour.cert.disclaimer") == "この PC の SRIM Studio が発行した記録です。所属機関の資格・単位ではありません。"
    i18n.set_language("en")
    try:
        assert i18n.t("tour.award_announce", badge="Crystal badge", count=2) == "You earned the Crystal badge. That is 2 of 4"
        assert i18n.t("tour.end.counter", n="2") == "End of chapter 2"
        assert i18n.tn("tour.quiz.announce", 1) == "Quiz time (1 question)"
        assert i18n.tn("tour.quiz.announce", 3) == "Quiz time (3 questions)"
        assert i18n.tn("tour.quiz.passed", 1) == "Quiz passed (1 question)"
        assert i18n.tn("tour.award.delegated", 1, badge="Ion badge") == "1 step was done for you. Redo it yourself to earn the Ion badge"
        assert i18n.tn("tour.award.delegated", 2, badge="Ion badge") == "2 steps were done for you. Redo them yourself to earn the Ion badge"
        assert i18n.tn("tour.state.delegated", 1) == "1 step done for you" and i18n.tn("tour.state.delegated", 2) == "2 steps done for you"
        assert i18n.tn("tour.intro.how_value", 1, badge="Crystal badge").endswith("there is a quiz (1 question), and you earn the Crystal badge.")
        assert i18n.t("tour.look", text="x") == "Where to look: x" and i18n.t("tour.quiz.hint_n", n=2, text="x") == "Hint 2: x"
        assert i18n.t("tour.check.todo", text="x") == "Not yet: x" and i18n.t("tour.quiz.opt_missed", text="x") == "x (this is the right answer)"
        assert i18n.t("tour.history", list=", ".join([i18n.t("tour.history.item", date="2026-11-01", kind="major")])) == "Earlier certifications: 2026-11-01 (major)"
        assert i18n.t("tour.cert.disclaimer") == ("This is a record issued by SRIM Studio on this PC. "
                                                   "It is not a qualification or academic credit from any institution the holder belongs to.")
        assert i18n.t("tour.badge_progress", label="Ion badge", percent="40") == "Ion badge (40 % done)"
        assert i18n.t("tour.state.earned", date="2026-12-15") == "Earned on 2026-12-15"
        assert i18n.t("tour.quiz.solution", text="x") == "How to solve it: x"
        assert i18n.t("tour.profile_name") == "Tutorial and certification"
        assert i18n.t("tour.cert.body").startswith("Completed by the holder, on the actual screens")
    finally:
        i18n.set_language("ja")
