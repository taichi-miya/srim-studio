"""チュートリアルの韓国語・中国語の文：もれ・形・日本語の残り・使わない言葉・部品の名前・答えの判定。英語は test_tutorial_i18n.py。"""
from __future__ import annotations

import json
import re

import pytest
from test_i18n_translations import EXTRA, ROOT, chk
from test_tutorial_i18n import TUT, _get, _ja, _leaves, _step_texts

from srim_studio import i18n
from srim_studio.tutorial import answers, content, lint

pytestmark = pytest.mark.parametrize("lang", EXTRA)
FILES = ("chapters", "quizzes", "tips")


def _text(lang: str, name: str) -> dict:
    return json.loads((TUT / "locales" / lang / f"{name}.json").read_text(encoding="utf-8"))


@pytest.fixture
def screen(lang):
    i18n.set_language(lang)
    yield
    i18n.set_language("ja")


@pytest.mark.parametrize("name", FILES)
def test_texts_have_the_same_leaves_as_japanese(lang, name):
    ja, tr = _ja(name), _text(lang, name)
    assert set(_leaves(tr)) == set(_leaves(ja))
    assert not [p for p in _leaves(tr) if _get(tr, p) == ""]


@pytest.mark.parametrize("name", FILES)
def test_texts_have_no_japanese(lang, name):
    tr = _text(lang, name)
    bad = [(p, _get(tr, p)) for p in _leaves(tr) if isinstance(_get(tr, p), str) and chk.has_japanese(_get(tr, p), lang)]
    assert not bad, bad


def test_shape_and_style(lang):
    assert lint.text_shape_problems(lang) == []
    assert lint.problems(content.load(lang), answers.compute(), lang) == []


def test_style_follows_glossary(lang):
    style = _text(lang, "style")
    glossary = json.loads((ROOT / "docs" / "i18n" / f"glossary.{lang}.json").read_text(encoding="utf-8"))
    assert {w for _, w in style["forbidden"]} >= set(glossary["forbidden"])
    assert [t[1] for t in style["terms"]] == [t[1] for t in _ja("style")["terms"]]      # 初出の段は ja と同じ
    assert style["limits"] is None
    # 決めた語が、初出の段に本当に出ているか（正規表現の書きまちがいも拾う）
    c = content.load(lang)
    for word, first, rx in style["terms"]:
        s = c.step(first)
        assert any(re.search(rx, t) for v in [s] + list(s.get("variants", [])) for t in _step_texts(v)), (word, first)


def test_steps_quote_real_ui_labels(lang):
    """ja の「…」が画面の部品の文なら、同じ段の訳に、その部品の訳がそのまま入っている。"""
    ja_cat, tr_cat = i18n.catalog("ja"), i18n.catalog(lang)
    keys: dict[str, list[str]] = {}
    for k, v in ja_cat.items():
        if isinstance(v, str):
            keys.setdefault(v, []).append(k)
    ja_c, tr_c = content.load("ja"), content.load(lang)
    bad, n = [], 0
    for ch in ja_c.chapters:
        for s in ch["steps"]:
            e = tr_c.step(s["id"])
            ja_text, tr_text = ("\n".join(t for v in [x] + list(x.get("variants", [])) for t in _step_texts(v)) for x in (s, e))
            for q in sorted(set(re.findall(r"「([^「」]+)」", ja_text)) & set(keys)):
                n += 1
                wanted = {str(tr_cat[k]) for k in keys[q] if isinstance(tr_cat.get(k), str)}
                if not any(w in tr_text for w in wanted):
                    bad.append(f"{s['id']}: 「{q}」 → {sorted(wanted)}")
    assert n >= 30
    assert not bad, bad


UNITS = {
    "ko": (["36분", "36 분", "5시간 20분", "5 시간 20 분", "2480초", "36 分", "36 min"], ["4배", "4 배", "4개", "4 倍", "4 times"]),
    "zh": (["36 分钟", "36分", "5 小时 20 分钟", "5个小时20分钟", "2480 秒", "36 分", "36 min"], ["4 倍", "4倍", "4 个", "4 times", "4x"]),
}
MINUTES = [36, 36, 320, 320, 2480 / 60, 36, 36]


def test_answers_read_in_the_language(lang, screen):
    times, numbers = UNITS[lang]
    assert [content.parse_duration(s) for s in times] == MINUTES
    assert [content.parse_number(s) for s in numbers] == [4] * 5
    assert [content.parse_number(s) for s in ("4 TIMES", "4 X", "0.34 DPA", "9.6E22 Atoms/cm³")] == [4, 4, 0.34, 9.6e22]     # 英字の単位は大文字でも読む
    assert [content.parse_duration(s) for s in ("36 MIN", "5 H 20 Min")] == [36, 320]


def test_answers_graded_the_same(lang, screen):
    v = answers.compute()
    qz = content.load().quizzes
    for qid, q in qz.items():
        for p in q["parts"]:
            if p["type"] in ("number", "duration"):
                shown = content.answer_text(p, v)                 # 画面に出る正解を、そのまま打ち込んでも合う
                assert content.check_part(p, shown, v)["ok"], (qid, shown)
                assert content.check_part(p, "abc", v)["error"]
    r = content.check_part(qz["Q3-3"]["parts"][0], "2", v)
    assert not r["ok"] and r["feedback"] == _text(lang, "quizzes")["Q3-3"]["parts"]["x"]["mistakes"][0]["text"]


def test_placeholder_example_can_be_typed(lang, screen):
    """時間の欄の「例」に書いた形が、そのまま読める。"""
    text = re.sub(r"^[^:：]*[:：]\s*", "", i18n.t("tour.quiz.example_duration"))
    assert [content.parse_duration(s) for s in re.split(r"[,、]\s*", text)] == [36, 320]


def test_data_tips_file_exists(lang):
    assert json.loads((ROOT / "srim_studio" / "data" / "locales" / lang / "tips.json").read_text(encoding="utf-8")) == {}


def test_steps_quote_the_practice_names(lang):
    """練習用の作業と例題の名前（sandbox.py が付ける）が、それを押す段の文と同じ。"""
    def text(sid):
        s = content.load(lang).step(sid)
        return "\n".join(t for v in [s] + list(s.get("variants", [])) for t in _step_texts(v))

    def name(key):
        return i18n.t_in(lang, "tutorial." + key).rstrip(" :：")

    for sid, key in (("4-1", "sandbox.sequence_name"), ("3-1", "sandbox.material_name"), ("2-6", "example.wheel_b_name"),
                     ("4-1", "example.prefix.A_kp"), ("4-11", "example.prefix.B_combined")):
        assert name(key) in text(sid), (sid, name(key))
