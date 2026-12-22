"""計算を待つ間の「照射の Tips」：同梱のファイルの読み方、NotebookLM の出力を貼り付けて取り込む（設定 → Tips）、
3 計算のカード（自動で次へ・ポインタで止まる・← →）。チュートリアルを見ての修正点 28 と本人の決定（2026-12-15）。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from test_ui_shell import app_window, click, find, no_qt_messages, open_app, process  # noqa: F401

from srim_studio.core import tips as T

FIX = Path(__file__).parent / "fixtures"
PASTE = (FIX / "tips_notebooklm_paste.txt").read_text(encoding="utf-8")


# ---- 同梱のファイル（JSON の形）----

def test_bundled_file_ships_empty():
    tips, problems = T.load_tips(T.default_path())
    assert tips == [] and problems == []


def test_sample_file_loads(tmp_path):
    tips, problems = T.load_tips(FIX / "tips_sample.json")
    assert len(tips) == 2 and problems == []
    assert all(t["title"] and t["body"] and t["citation"] and t["image"] == "" for t in tips)


def test_bad_cards_are_dropped_with_reasons(tmp_path):
    png = tmp_path / "pic.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    p = tmp_path / "tips.json"
    p.write_text(json.dumps({"version": 1, "tips": [
        {"title": "A", "body": "b", "citation": "c", "image": "pic.png"},
        {"title": "B", "body": "b"},                                     # 出典なし
        {"title": "C", "body": "b", "citation": "c", "image": "none.png"},
        {"id": "dup", "title": "D", "body": "b", "citation": "c"}, {"id": "dup", "title": "E", "body": "b", "citation": "c"},
        "x"]}), encoding="utf-8")
    tips, problems = T.load_tips(p)
    assert [t["title"] for t in tips] == ["A", "C", "D"]
    assert tips[0]["image"] == str(png.resolve()) and tips[1]["image"] == ""
    assert any("citation" in s for s in problems) and any("none.png" in s for s in problems)
    assert any("重なって" in s for s in problems) and any("形が違います" in s for s in problems)


def test_unknown_version_and_missing_file(tmp_path):
    p = tmp_path / "t.json"
    p.write_text('{"version": 2, "tips": []}', encoding="utf-8")
    assert T.load_tips(p)[0] == [] and "version" in T.load_tips(p)[1][0]
    assert T.load_tips(tmp_path / "none.json") == ([], [])


def test_env_override(monkeypatch):
    monkeypatch.setenv(T.TIPS_ENV, str(FIX / "tips_sample.json"))
    assert len(T.load_tips()[0]) == 2


# ---- 文を言語ごとのファイルに置く形（locales/<言語>/<名前>）----

def _write(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def test_inline_tips_file_still_read(en, tmp_path, monkeypatch):
    """SRIM_STUDIO_TIPS の下書き（文を中に持つ）は、English でも今のまま読む（訳さない）。"""
    p = _write(tmp_path / "draft.json", {"version": 1, "tips": [
        {"id": "a", "title": "下書き", "body": "本文。", "citation": "本 1.1"}]})
    _write(tmp_path / "locales" / "en" / "draft.json", {"a": {"title": "Draft", "body": "Body.", "citation": "Book 1.1"}})
    monkeypatch.setenv(T.TIPS_ENV, str(p))
    assert T.load_tips() == ([{"id": "a", "title": "下書き", "body": "本文。", "citation": "本 1.1", "image": ""}], [])


def test_missing_texts_come_from_the_locale_file(tmp_path):
    p = _write(tmp_path / "tips.json", {"version": 1, "tips": [{"id": "a"}, {"id": "b"}]})
    _write(tmp_path / "locales" / "ja" / "tips.json",
           {"a": {"title": "題", "body": "本文", "citation": "出典"}, "b": {"title": "題2", "body": "本文2", "citation": "出典2"}})
    _write(tmp_path / "locales" / "en" / "tips.json", {"a": {"title": "Title", "body": "Body"}})
    tips, problems = T.load_tips(p, "en")
    assert problems == []
    assert [(t["title"], t["body"], t["citation"]) for t in tips] == [("Title", "Body", "出典"), ("題2", "本文2", "出典2")]
    assert T.load_tips(p, "ja")[0][0]["title"] == "題"


# ---- 貼り付け（NotebookLM の出力の癖ごと）----

def test_parse_notebooklm_paste():
    r = T.parse_pasted(PASTE)
    assert r["format"] == "markdown" and r["ignored"].startswith("以下は")
    titles = [c["title"] for c in r["cards"]]
    assert titles == ["はじき出しは連鎖する", "dpa は「何回はじき出されたか」",
                      "はじき出しのしきいエネルギー E_d は方向で変わる、と覚えておくと便利", "Kinchin-Pease model"]
    c1 = r["cards"][0]
    assert "**" not in c1["body"] and "（PKA）" in c1["body"]
    assert c1["body"].endswith("動くこともあります。") and "  " not in c1["body"]          # 行末の空白を落とし、日本語は空白なしでつなぐ
    assert c1["citation"] == "Was, Fundamentals of Radiation Materials Science, 2nd ed., 3.1, p. 000"
    assert r["cards"][1]["citation"].startswith("Was,")                                   # 「- 出典:」（箇条の印）
    long = r["cards"][2]
    assert long["citation"].endswith("2.2, p. 000")                                       # 「* **出典**：」
    assert any("見出し" in w for w in long["warnings"]) and any("本文" in w for w in long["warnings"])
    assert r["cards"][3]["body"] == "The Kinchin-Pease model counts displaced atoms from the damage energy."
    assert r["rejected"] == [{"title": "出典を書き忘れたカード", "reason": "出典の行（「出典: …」）がありません"}]


def test_parse_json_paste():
    text = (FIX / "tips_sample.json").read_text(encoding="utf-8")
    r = T.parse_pasted(text)
    assert r["format"] == "json" and len(r["cards"]) == 2 and r["rejected"] == []
    r2 = T.parse_pasted('[{"title": "x", "body": "y"}]')
    assert r2["cards"] == [] and "出典" in r2["rejected"][0]["reason"]
    assert "JSON を読めません" in T.parse_pasted("{oops")["rejected"][0]["reason"]


def test_merge_asks_before_overwriting():
    old = [{"id": "user-1", "title": "はじき出しは連鎖する", "body": "古い", "citation": "c"}]
    new = T.parse_pasted(PASTE)["cards"]
    kept, n = T.merge_cards(old, new, set())
    assert n == {"added": 3, "replaced": 0, "skipped": 1} and kept[0]["body"] == "古い"
    over, n2 = T.merge_cards(old, new, {"はじき出しは連鎖する"})
    assert n2["replaced"] == 1 and over[0]["id"] == "user-1" and over[0]["body"] != "古い"
    assert len({t["id"] for t in over}) == len(over)


def test_store_commit_and_clear(backend_fake):
    b = backend_fake
    st = b.tipStore
    assert st.userCount == 0 and b.tips == []
    pv = st.preview(PASTE)
    assert len(pv["cards"]) == 4 and pv["conflicts"] == 0
    seen = []
    b.tipsChanged.connect(lambda: seen.append(1))
    r = st.commit(PASTE, [])
    assert r["error"] == "" and r["added"] == 4 and seen
    saved = json.loads(T.user_path().read_text(encoding="utf-8"))
    assert len(saved["tips"]) == 4 and all(t["citation"] for t in saved["tips"])
    assert len(b.tips) == 4 and b.tips[0]["origin"] == "user"
    assert st.preview(PASTE)["conflicts"] == 4
    assert st.commit(PASTE, [])["skipped"] == 4
    assert st.clearUser() == "" and st.userCount == 0 and b.tips == []


# ---- 設定 → Tips（画面）----

def test_settings_paste_preview_and_import(app_window):
    app, b = app_window, app_window.backend
    b.tipStore.commit("## はじき出しは連鎖する\n古い本文\n出典: 古い出典", [])
    b.settingsRequested.emit()
    process(200)
    _scroll_into_view(find(app, "settings.tips"))
    click(app, find(app, "settings.tips.paste"))
    find(app, "settings.tips.input").setProperty("text", PASTE)
    process(500)
    summary = find(app, "settings.tips.summary").property("text")
    assert "読めたカード 4 枚" in summary and "取り込まないカード 1 枚" in summary and "同じ見出し" in summary
    assert find(app, "settings.tips.card.0").isVisible() and find(app, "settings.tips.rejected.0").isVisible()
    imp = find(app, "settings.tips.import")
    assert imp.property("text") == "3 枚を取り込む"           # 上書きの印を付けるまで、同じ見出しのカードは入れない
    _scroll_into_view(find(app, "settings.tips.overwrite.0"))
    click(app, find(app, "settings.tips.overwrite.0"))
    process(100)
    assert imp.property("text") == "4 枚を取り込む"
    _scroll_into_view(imp)
    click(app, imp)
    process(200)
    assert b.tipStore.userCount == 4
    assert next(t for t in b.tips if t["title"] == "はじき出しは連鎖する")["body"] != "古い本文"


def _scroll_into_view(item):
    flick = item.parentItem()
    while flick is not None and flick.property("contentY") is None:
        flick = flick.parentItem()
    flick.setProperty("contentY", max(0, item.mapToItem(flick.property("contentItem"), 0, 0).y() - 20))
    process(100)


# ---- 3 計算のカード ----

def _carousel(app_window, tips, interval=0):
    from qt_helpers import load_inline  # noqa: F401
    b = app_window.backend
    b._tipsctl._items = [{**t, "origin": "user", "imageUrl": ""} for t in tips]
    b.tipsChanged.emit()
    cid = b.createCalcs([next(m.id for m in b.ws.materials.values() if m.name == "SiO2")], [next(iter(b.ws.beams))])[0]
    b.step = 2
    b.select("calc", cid, "single")
    process(200)
    return cid


def test_carousel_hidden_without_tips_and_shown_while_waiting(app_window):
    from fakes import FakeRunner
    app, b = app_window, app_window.backend
    cid = _carousel(app_window, [])
    b._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=1.5, **k)
    assert b.run.estimate([cid]) == ""
    process(300)
    assert not find(app, "calc.tips").isVisible() and not find(app, "calc.tipsBelow").isVisible()
    b.run.cancel()
    process(800)
    tips, _ = T.load_tips(FIX / "tips_sample.json")
    b._tipsctl._items = [{**t, "origin": "user", "imageUrl": ""} for t in tips]
    b.tipsChanged.emit()
    assert b.run.estimate([cid]) == ""
    process(300)
    car = find(app, "calc.tips")
    assert car.isVisible()
    assert find_text(app, "tips.citation", car).startswith("G. S. Was")      # 出典をカードの下に小さく
    b.run.cancel()
    process(800)


def find_text(app, name, under):
    from srim_studio.app.qmlcheck import walk
    return next(it for it in walk(under) if it.objectName() == name).property("text")


def test_carousel_auto_advance_pause_and_keys(app_window):
    from qt_helpers import load_inline
    root = load_inline("import QtQuick\nimport components\n"
                       "TipsCarousel { width: 600; interval: 300; tips: ["
                       "{ title: 'A', body: 'a', citation: 'ca', imageUrl: '' },"
                       "{ title: 'B', body: 'b', citation: 'cb', imageUrl: '' },"
                       "{ title: 'C', body: 'c', citation: 'cc', imageUrl: '' }] }", size=(600, 300))
    QTest.mouseMove(root.window(), QPoint(590, 290))           # ポインタはカードの外（置くと止まる）
    assert root.property("index") == 0 and root.property("paused") is False
    process(450)
    assert root.property("index") == 1                       # 自動で次へ
    root.setProperty("held", True)
    process(500)
    assert root.property("index") == 1                       # 止めているあいだは動かない
    root.setProperty("held", False)
    root.forceActiveFocus()
    QTest.keyClick(root.window(), Qt.Key_Right)
    assert root.property("index") == 2
    QTest.keyClick(root.window(), Qt.Key_Left)
    QTest.keyClick(root.window(), Qt.Key_Left)
    assert root.property("index") == 0
    QTest.keyClick(root.window(), Qt.Key_Space)
    assert root.property("held") is True


def test_carousel_pauses_on_hover():
    from qt_helpers import load_inline
    root = load_inline("import QtQuick\nimport components\n"
                       "TipsCarousel { width: 600; interval: 250; tips: ["
                       "{ title: 'A', body: 'a', citation: 'ca', imageUrl: '' },"
                       "{ title: 'B', body: 'b', citation: 'cb', imageUrl: '' }] }", size=(600, 200))
    win = root.window()
    QTest.mouseMove(win, root.mapToScene(QPointF(100, 40)).toPoint())
    process(600)
    assert root.property("paused") is True and root.property("index") == 0
