"""チュートリアルの文と構造の分け方：構造に文が残っていないこと、言語ごとの重ね合わせ（無い文は ja）、形の検査、配布物。"""
from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import pytest
from test_tutorial_robust import b_none, delegate_through  # noqa: F401

from srim_studio import i18n
from srim_studio.tutorial import content, lint

ROOT = Path(__file__).resolve().parents[1]
TUT = ROOT / "srim_studio" / "tutorial"
JAPANESE = re.compile(r"[぀-ヿ㐀-鿿々！-｠]")


def _japanese_fields(node, path=()):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _japanese_fields(v, path + (k,))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _japanese_fields(v, path + (i,))
    elif isinstance(node, str) and JAPANESE.search(node):
        yield path


def _ja(name: str) -> dict:
    return json.loads((TUT / "locales" / "ja" / f"{name}.json").read_text(encoding="utf-8"))


@pytest.fixture
def texts_dir(tmp_path, monkeypatch):
    """ja の文の写しを置いた差し替え先。en を書き足して load("en") を確かめる。"""
    (tmp_path / "ja").mkdir()
    (tmp_path / "en").mkdir()
    for f in (TUT / "locales" / "ja").glob("*.json"):
        (tmp_path / "ja" / f.name).write_bytes(f.read_bytes())
    monkeypatch.setattr(content, "LOCALES", tmp_path)
    content.clear_cache()
    yield tmp_path
    monkeypatch.undo()
    content.clear_cache()


def test_structure_files_have_no_text():
    for name in ("chapters.json", "quizzes.json"):
        data = json.loads((TUT / name).read_text(encoding="utf-8"))
        assert not [p for p in _japanese_fields(data) if p != ("_note",)], name


def test_ja_content_overlays_to_the_same_texts():
    c = content.load("ja")
    assert c.chapter("1")["title"] == "材料の設定"
    assert c.step("1-2")["checks"][0]["text"] == "「SiC（3C・CVD 高純度）」の「入れる」を押す"
    assert c.quizzes["Q1-2"]["parts"][0]["wrong"]["1"].startswith("原子の詰まり方が薄いと")
    assert "more" not in c.step("1-1")                                    # 無かった欄は足さない
    assert c.step("3-1")["variants"][0]["look"] == []                     # 空の上書きは残る


def test_load_follows_the_current_language(texts_dir):
    (texts_dir / "en" / "chapters.json").write_text(
        json.dumps({"chapters": {"1": {"title": "Setting up the material"}}}), encoding="utf-8")
    before = i18n.current()
    try:
        i18n.set_language("en")
        assert content.load().chapter("1")["title"] == "Setting up the material"
        i18n.set_language("ja")
        assert content.load().chapter("1")["title"] == "材料の設定"
    finally:
        i18n.set_language(before)


def test_missing_language_text_falls_back_to_ja(texts_dir):
    en = _ja("chapters")
    en["chapters"]["1"]["title"] = "Material"
    del en["chapters"]["1"]["goal"]
    del en["chapters"]["1"]["steps"]["1-2"]["checks"][0]["text"]
    (texts_dir / "en" / "chapters.json").write_text(json.dumps(en), encoding="utf-8")
    c, ja = content.load("en"), content.load("ja")
    assert c.chapter("1")["title"] == "Material"
    assert c.chapter("1")["goal"] == ja.chapter("1")["goal"]
    assert c.step("1-2")["checks"][0] == ja.step("1-2")["checks"][0]
    assert c.quizzes == ja.quizzes                                        # 文のファイルが無ければ全部 ja


def test_text_shape_ja_is_clean():
    assert lint.text_shape_problems("ja") == []


def _shape(mutate) -> list[str]:
    texts = {"chapters": _ja("chapters"), "quizzes": _ja("quizzes")}
    mutate(texts["chapters"], texts["quizzes"])
    return lint.text_shape_problems("en", texts)


def test_text_shape_catches_shifted_options():
    def options(ch, qz):
        qz["Q1-2"]["parts"]["x"]["options"] = qz["Q1-2"]["parts"]["x"]["options"][:2]

    def wrong(ch, qz):
        w = qz["Q1-2"]["parts"]["x"]["wrong"]
        w["0"] = w.pop("1")

    def spec(ch, qz):
        s = ch["chapters"]["4"]["steps"]["4-4"]
        s["body"] = s["body"].replace("{rp_um:.2f}", "{rp_um:.3f}")

    def mark(ch, qz):
        s = ch["chapters"]["1"]["steps"]["1-6"]
        s["body"] = s["body"].replace("*", "")

    probs = _shape(options)
    assert len(probs) == 1 and probs[0].startswith("Q1-2.x: options の数")
    probs = _shape(wrong)
    assert len(probs) == 1 and probs[0].startswith("Q1-2.x: wrong")
    probs = _shape(spec)
    assert len(probs) == 1 and probs[0].startswith("4-4: body") and "差し込み" in probs[0]
    probs = _shape(mark)
    assert len(probs) == 1 and probs[0].startswith("1-6: ") and "脚注の印" in probs[0]


def test_text_shape_ignores_missing_texts():
    def drop(ch, qz):
        del ch["chapters"]["2"]
        del ch["opening"]["title"]
        del qz["Q1-1"]["parts"]["x"]["wrong"]["5"]
    assert _shape(drop) == []


def test_package_data_covers_text_files(tmp_path):
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["setuptools"]["package-data"]
    wanted = {
        "srim_studio.tutorial": [f"locales/{l}/{n}.json" for l in ("ja", "en") for n in ("chapters", "quizzes", "tips", "style")],
        "srim_studio": [f"data/locales/{l}/tips.json" for l in ("ja", "en")],
        "srim_studio.i18n": [p.relative_to(ROOT / "srim_studio" / "i18n").as_posix()
                             for p in (ROOT / "srim_studio" / "i18n" / "locales").rglob("*") if p.is_file()],
    }
    for package, files in wanted.items():
        base = tmp_path / package
        for f in files:
            (base / f).parent.mkdir(parents=True, exist_ok=True)
            (base / f).write_text("{}", encoding="utf-8")
        found = {p.relative_to(base).as_posix() for pat in data[package] for p in base.glob(pat) if p.is_file()}
        assert set(files) <= found, (package, sorted(set(files) - found))


# ---- English の章・段（5 冊目 Task 2） ----

# English の文に残ってはいけない字：かな・漢字と、全角の記号（（）＝／「」〜、。・ など）
NOT_ENGLISH = re.compile(r"[\u3000-\u30ff\u3400-\u9fff\uf900-\ufaff\uff00-\uffef]")
GLOSSARY = json.loads((ROOT / "docs" / "i18n" / "glossary.json").read_text(encoding="utf-8"))


def _en(name: str) -> dict:
    return json.loads((TUT / "locales" / "en" / f"{name}.json").read_text(encoding="utf-8"))


def _leaves(node, path=()):
    """文の欄の葉（文字列と空のリスト）の場所。"""
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _leaves(v, path + (k,))
    elif isinstance(node, list):
        if not node:
            yield path
        for i, v in enumerate(node):
            yield from _leaves(v, path + (i,))
    else:
        yield path


def _get(node, path):
    for p in path:
        node = node[p]
    return node


def _step_texts(v: dict) -> list[str]:
    """1 つの段（か差し替え）の画面に出る文。"""
    out = [v.get("title", ""), v.get("body", ""), v.get("more", ""), v.get("note", "")]
    out += [ck.get("text", "") for ck in v.get("checks", [])]
    out += [w.get("text", "") for ck in v.get("checks", []) for w in ck.get("warn", [])]
    out += list(v.get("look", [])) + [n.get("text", "") for n in v.get("notes", [])]
    return out


def _all_texts(c: content.Content) -> list[str]:
    o = c.opening
    out = [o.get("title", ""), o.get("lead", ""), o.get("note", ""), *o.get("can", [])]
    out += [b.get("text", "") for b in o.get("boxes", [])]
    for ch in c.chapters:
        out += [ch.get(k, "") for k in ("title", "short", "badge_name", "goal", "done_line")]
        out += list(ch.get("learn", [])) + list(ch.get("did", []))
        for s in ch["steps"]:
            for v in [s] + list(s.get("variants", [])):
                out += _step_texts(v)
    return [t for t in out if t]


def test_en_chapter_texts_complete():
    assert lint.text_shape_problems("en") == []
    ja, en = _ja("chapters"), _en("chapters")
    missing = []
    for path in _leaves(ja):
        try:
            got = _get(en, path)
        except (KeyError, IndexError, TypeError):
            missing.append(path)
            continue
        if not isinstance(got, type(_get(ja, path))) or got == "":
            missing.append(path)
    assert not missing, missing


def test_en_chapters_have_no_japanese_and_no_forbidden(en):
    from srim_studio.tutorial import answers
    c = content.load("en")
    assert c.chapter("1")["badge_name"] == "Crystal badge"
    assert [ch["badge_name"] for ch in c.chapters] == ["Crystal badge", "Ion badge", "Split badge", "Graph badge"]
    bad = [t for t in _all_texts(c) if NOT_ENGLISH.search(t)]
    assert not bad, bad
    assert lint.problems(c, answers.compute(), "en") == []


def test_en_style_forbids_glossary_words():
    ja, en = _ja("style"), _en("style")
    words = {w for _, w in en["forbidden"]}
    assert words >= set(GLOSSARY["forbidden_en"])
    for rx, w in en["forbidden"]:
        assert re.search(rx, f"the {w.lower()} here") and re.search(rx, f"{w} here"), w      # 大文字小文字によらず
    assert [t[1] for t in en["terms"]] == [t[1] for t in ja["terms"]]                       # 初出の段は ja と同じ
    assert en["limits"] is None


def test_lint_uses_the_language_style(texts_dir):
    """en の文で English の禁止語・初出より前の語を拾い、ja の決まり（字数・日本語の禁止語）は当てない。"""
    (texts_dir / "en" / "style.json").write_bytes((TUT / "locales" / "en" / "style.json").read_bytes())
    en = _en("chapters")
    en["chapters"]["1"]["steps"]["1-1"]["body"] = "The Dose is set here."
    en["chapters"]["1"]["steps"]["1-2"]["body"] = "Use a random seed."
    en["chapters"]["2"]["did"][0] = "Set the valence to 2+"                 # 章の欄・序章の欄も見る
    en["opening"]["can"][1] = "Analyze the results"
    (texts_dir / "en" / "chapters.json").write_text(json.dumps(en), encoding="utf-8")
    content.clear_cache()
    probs = lint.problems(content.load("en"), lang="en")
    assert any(p.startswith("1-1: ") and "Dose" in p for p in probs), probs
    assert any(p.startswith("1-2: ") and "3-5" in p for p in probs), probs
    assert any(p.startswith("第 2 章: ") and "Valence" in p for p in probs), probs
    assert any(p.startswith("序章: ") and "Analyze" in p for p in probs), probs
    assert not [p for p in probs if "字（" in p], probs


def test_en_steps_quote_real_ui_labels():
    """ja の段の文の「…」が画面の部品の文（ja の辞書の値と同じ）なら、同じ段の en の文にその部品の en の文がある。"""
    ja_cat, en_cat = i18n.catalog("ja"), i18n.catalog("en")
    keys: dict[str, list[str]] = {}
    for k, v in ja_cat.items():
        if isinstance(v, str):
            keys.setdefault(v, []).append(k)
    ja_c, en_c = content.load("ja"), content.load("en")
    bad, n = [], 0
    for ch in ja_c.chapters:
        for s in ch["steps"]:
            e = en_c.step(s["id"])
            ja_text = "\n".join(t for v in [s] + list(s.get("variants", [])) for t in _step_texts(v))
            en_text = "\n".join(t for v in [e] + list(e.get("variants", [])) for t in _step_texts(v))
            for q in sorted(set(re.findall(r"「([^「」]+)」", ja_text))):
                if q not in keys:
                    continue
                n += 1
                wanted = {str(en_cat[k]) for k in keys[q] if isinstance(en_cat.get(k), str)}
                if not any(w in en_text for w in wanted):
                    bad.append(f"{s['id']}: 「{q}」 → {sorted(wanted)}")
    assert n >= 30
    assert not bad, bad


# 章の文が名前で指す練習用の作業・例題：段（variants の番号）と、その段に出てくるはずの名前（辞書のキー）
NAMED = [("2-6", 0, "tutorial.example.wheel_b_name"), ("3-1", None, "tutorial.sandbox.material_name"),
         ("4-1", None, "tutorial.sandbox.sequence_name"), ("4-1", 0, "tutorial.example.prefix.A_kp"),
         ("4-2", None, "tutorial.example.prefix.A_kp"), ("4-3", None, "tutorial.example.prefix.A_kp"),
         ("4-11", None, "tutorial.example.prefix.B_combined")]


def _name_problems(lang: str) -> list[str]:
    """☐ と「見る所」の文に、一覧に出る名前（例題は区切りの前まで）が引用符つきで入っていない段。3-1 は文の中にそのまま出る。"""
    c, out = content.load(lang), []
    for sid, variant, key in NAMED:
        s = c.step(sid)
        s = s if variant is None else s["variants"][variant]
        name = i18n.t_in(lang, key).rstrip(" :：")
        text = "\n".join([x["text"] for x in s.get("checks", [])] + list(s.get("look", [])))
        wanted = [name] if sid == "3-1" else [f"「{name}」", f"“{name}”", f"《{name}》", f"‘{name}’", f'"{name}"', f"'{name}'"]
        if not any(w in text for w in wanted):
            out.append(f"{lang} {sid}: {name!r} が無い: {text!r}")
    return out


@pytest.mark.parametrize("lang", sorted(p.parent.name for p in (TUT / "locales").glob("*/chapters.json")))
def test_practice_names_in_chapters_match_the_catalog(lang):
    assert _name_problems(lang) == []


def test_practice_name_check_catches_a_changed_name(texts_dir):
    en = _en("chapters")
    checks = en["chapters"]["4"]["steps"]["4-1"]["checks"]
    checks[1]["text"] = checks[1]["text"].replace("Practice: Si into SiC", "Practice: Si in SiC")
    (texts_dir / "en" / "chapters.json").write_text(json.dumps(en), encoding="utf-8")
    content.clear_cache()
    assert [p.split(":")[0] for p in _name_problems("en")] == ["en 4-1"]


# ---- 確認問題の English と答えの読み取り（5 冊目 Task 3） ----

def _q(qid: str, i: int = 0) -> dict:
    return content.load().quizzes[qid]["parts"][i]


@pytest.mark.parametrize("lang", ["ja", "en"])
def test_parse_answers_both_languages(lang):
    """どちらの言語の画面でも、日本語と英語の書き方の両方を読む。"""
    before = i18n.current()
    try:
        i18n.set_language(lang)
        assert [content.parse_number(s) for s in ("4 Times", "4 TIMES", "4 X", "4X", "9.6E22 Atoms/cm³", "0.34 DPA", "0.34 UM", "3 Ions")] == \
            [4, 4, 4, 4, 9.6e22, 0.34, 0.34, 3]
        assert [content.parse_number(s) for s in ("9.64E22", "9.64X10^22", "9.64x10^22 atoms/cm3", "2 eV")] == [9.64e22, 9.64e22, 9.64e22, 2]
        with pytest.raises(ValueError):
            content.parse_number("4 Y")
        assert [content.parse_duration(s) for s in ("36 分", "36 min", "36 minutes", "5 時間 20 分", "5 h 20 min",
                                                     "5 hours 20 minutes", "2480 秒", "2480 s")] == \
            [36, 36, 36, 320, 320, 320, 2480 / 60, 2480 / 60]
        assert [content.parse_number(s) for s in ("4 倍", "4 times", "4x", "4 ×", "9.6e22 atoms/cm³")] == [4, 4, 4, 4, 9.6e22]
        assert [content.parse_duration(s) for s in ("36 mins", "2 hrs", "1 hr 5 min", "90 sec", "90 seconds", "5:20")] == \
            [36, 120, 65, 1.5, 1.5, 320]
        assert [content.parse_number(s) for s in ("3 ions", "1 ion", "2 atoms")] == [3, 1, 2]
    finally:
        i18n.set_language(before)


def test_answer_errors_ja():
    from srim_studio.tutorial import answers
    v = answers.compute()
    assert content.check_part(_q("Q4-1"), "", v)["error"] == "数値を入れてください（例：1、0.34、9.6e22、9.6×10^22）"
    assert content.check_part(_q("Q4-1"), "abc", v)["error"] == "数値として読めません（例：1、0.34、9.6e22、9.6×10^22）"
    assert content.check_part(_q("Q2-2"), "", v)["error"] == "時間を入れてください（例「36 分」「5 時間 20 分」）"
    assert content.check_part(_q("Q2-2"), "abc", v)["error"] == "時間として読めません（例「36 分」「5 時間 20 分」「320」）"
    assert content.check_part(_q("Q1-2"), -1, v)["error"] == "どれか 1 つを選んでください"
    assert content.check_part(_q("Q1-1"), [], v)["error"] == "当てはまるものを選んでください"
    assert content.check_part(_q("Q1-1"), [0, 1], v)["feedback"] == "選ぶべきものが、まだ残っています（緑の枠）。"
    assert content.answer_text(_q("Q1-1"), v) == "、".join(_q("Q1-1")["options"][0:5])
    assert content.answer_text(_q("Q3-3"), v) == "4 倍"


def test_answer_errors_english(en):
    from srim_studio.tutorial import answers
    v = answers.compute()
    assert content.check_part(_q("Q4-1"), "abc", v)["error"] == "Cannot read this as a number (e.g. 1, 0.34, 9.6e22, 9.6×10^22)"
    assert content.check_part(_q("Q4-1"), "", v)["error"] == "Enter a number (e.g. 1, 0.34, 9.6e22, 9.6×10^22)"
    assert content.check_part(_q("Q2-2"), "", v)["error"] == "Enter a time (e.g. “36 min”, “5 h 20 min”)"
    assert content.check_part(_q("Q2-2"), "abc", v)["error"] == "Cannot read this as a time (e.g. “36 min”, “5 h 20 min”, “320”)"
    assert content.check_part(_q("Q1-2"), -1, v)["error"] == "Choose one"
    assert content.check_part(_q("Q1-1"), [], {})["error"] == "Choose all that apply"
    assert content.check_part(_q("Q1-1"), [0, 1], v)["feedback"] == "Some right answers are still not chosen (green outline)."


def test_answers_graded_the_same_in_english(en):
    """English の画面でも、答えと「よくあるまちがい」の判定は ja と同じ（文だけが English）。"""
    from srim_studio.tutorial import answers
    v = answers.compute()
    for qid, text in (("Q2-2", "36 min"), ("Q2-2", "36 分"), ("Q3-3", "4 times"), ("Q4-4", "41 min"), ("Q4-1", "9.64e22")):
        assert content.check_part(_q(qid), text, v)["ok"], (qid, text)
    for text in ("2 times", "2 Times"):
        r = content.check_part(_q("Q3-3"), text, v)
        assert not r["ok"] and r["feedback"] == "The scatter falls as 1/√N, not 1/N."
    assert content.check_part(_q("Q3-3"), "4 Times", v)["ok"]
    r = content.check_part(_q("Q1-2"), 1, v)
    assert not r["ok"] and r["feedback"].startswith("With the atoms packed more sparsely")


def test_en_quiz_texts_complete():
    """en の quizzes.json：13 問全部、選択肢の数・wrong の番号・mistakes の数・差し込みが ja と同じ、日本語なし。"""
    assert lint.text_shape_problems("en") == []
    ja, en = _ja("quizzes"), _en("quizzes")
    assert sorted(en) == sorted(ja) and len(en) == 13
    missing = []
    for path in _leaves(ja):
        try:
            got = _get(en, path)
        except (KeyError, IndexError, TypeError):
            missing.append(path)
            continue
        if not isinstance(got, type(_get(ja, path))) or got == "":
            missing.append(path)
    assert not missing, missing
    assert not [p for p in _leaves(en) if not _leaves_has(ja, p)], "ja に無い文がある"
    bad = [(p, _get(en, p)) for p in _leaves(en) if isinstance(_get(en, p), str) and (NOT_ENGLISH.search(_get(en, p))
                                                                                     or re.search("[≈≤]", _get(en, p)))]
    assert not bad, bad


def _leaves_has(node, path) -> bool:
    try:
        _get(node, path)
        return True
    except (KeyError, IndexError, TypeError):
        return False


def test_en_quizzes_pass_style_checks(en):
    from srim_studio.tutorial import answers
    c = content.load("en")
    assert c.quizzes["Q2-2"]["parts"][0]["unit"] == "min" and c.quizzes["Q3-3"]["parts"][0]["unit"] == "times"
    assert c.quizzes["Q4-4"]["parts"][0]["unit"] == "min"
    for qid in ("Q4-1", "Q4-2", "Q4-3", "Q4-5"):
        assert c.quizzes[qid]["parts"][0]["unit"] == content.load("ja").quizzes[qid]["parts"][0]["unit"]
    assert lint.problems(c, answers.compute(), "en") == []


def test_quiz_answer_text_english(en):
    from srim_studio.tutorial import answers
    assert content.answer_text(_q("Q3-3"), answers.compute()) == "4 times"
    assert content.answer_text(_q("Q1-1"), {}) == ", ".join(_en("quizzes")["Q1-1"]["parts"]["x"]["options"][0:5])


# ---- Tips・記録の知らせ・記録の種類・修了証（5 冊目 Task 4） ----

JA_TIPS = [
    ("tut-dpa", "dpa とは",
     "原子 1 個が平均して何回はじき出されたかを表す損傷の量です。SRIM の空孔の数（vac/(Å·ion)）を cm あたりに直し、照射量 Φ を掛けて、原子数密度 n で割ると出ます。",
     "SRIM Studio チュートリアル 第 4 章（計算の流れ：dpa ＝ 空孔数 × 10^8 × Φ ÷ n）"),
    ("tut-ed", "E_d と損傷の量",
     "E_d は原子を元の場所からはじき出すのに要る最小のエネルギーです。NRT の式では、はじき出しの数は 0.8·T_dam／(2E_d) で、E_d が 2 倍なら半分になります。",
     "Norgett MJ, Robinson MT, Torrens IM. Nucl. Eng. Des. 33 (1975) 50–54（このチュートリアルの第 1 章）"),
    ("tut-kp", "K-P quick と Full cascade",
     "K-P quick は反跳原子の先を式で見積もり、Full cascade は連鎖を 1 つずつ追います。止まる深さは同じで、空孔の数は Full cascade が多めに出ます。",
     "Ziegler JF ほか. SRIM の説明書 第 8 章（SRIM-2013 に同梱）／Lin Y-R ほか. 採録原稿 OSTI 2204586"),
]


def _practice_cards() -> list:
    from srim_studio.core import tips as T
    items, problems = T.load_tips(TUT / "tips.json")
    assert problems == []
    return items


def test_practice_tips_japanese_unchanged():
    assert [(t["id"], t["title"], t["body"], t["citation"]) for t in _practice_cards()] == JA_TIPS


def test_practice_tips_english(en):
    items = _practice_cards()
    assert [t["id"] for t in items] == ["tut-dpa", "tut-ed", "tut-kp"]
    texts = [t[k] for t in items for k in ("title", "body", "citation")]
    assert all(texts) and not [s for s in texts if NOT_ENGLISH.search(s)], texts
    assert "et al." in items[2]["citation"]
    for s in texts:
        for rx, word in _en("style")["forbidden"]:
            assert not re.search(rx, s), (word, s)


def test_tip_files_hold_only_structure_and_match_ids():
    cards = json.loads((TUT / "tips.json").read_text(encoding="utf-8"))["tips"]
    assert all(set(c) <= {"id", "image"} for c in cards)
    for lang in ("ja", "en"):
        assert set(_locale(lang, "tips")) == {c["id"] for c in cards}, lang
        path = ROOT / "srim_studio" / "data" / "locales" / lang / "tips.json"
        assert json.loads(path.read_text(encoding="utf-8")) == {}, lang


def _locale(lang: str, name: str) -> dict:
    return json.loads((TUT / "locales" / lang / f"{name}.json").read_text(encoding="utf-8"))


def _broken(tmp_path, progress):
    p = tmp_path / "tutorial.json"
    p.write_text("{", encoding="utf-8")
    return progress.TutorialStore(p, "v")


def _changed(tmp_path, progress):
    p = tmp_path / "moved.json"
    s = progress.TutorialStore(p, "old")
    s.start_chapter("2", "2-1")
    s.start_chapter("3", "3-1")
    s.save()
    return progress.TutorialStore(p, "new")


def _from_v1(tmp_path, progress):
    p = tmp_path / "v1.json"
    p.write_text(json.dumps({"version": 1, "badge": {"issued_at": "2026-12-12"}}), encoding="utf-8")
    return progress.TutorialStore(p, "new")


def _no_backup(tmp_path, progress, monkeypatch):
    def fail(*a):
        raise OSError("locked")
    with monkeypatch.context() as m:              # undo() は conftest の差し替え（LOCALAPPDATA など）まで外す
        m.setattr(progress.os, "replace", fail)
        return _broken(tmp_path, progress)


def test_store_notices_japanese_unchanged(tmp_path, monkeypatch):
    from srim_studio.tutorial import progress
    assert _broken(tmp_path, progress).notice == (
        "チュートリアルの記録（tutorial.json）を読めなかったため tutorial.json.bak に退避し、空から始めます。"
        "バッジが消えたように見えるときは、その退避したファイルを確かめてください。")
    assert _no_backup(tmp_path, progress, monkeypatch).notice == \
        "チュートリアルの記録を読めなかったため、空から始めます（退避に失敗しました）。"
    assert _changed(tmp_path, progress).notice == (
        "チュートリアルの内容が変わったので、途中だった章（第 2 章・第 3 章）は最初からになります。もらったバッジはそのままです。")
    assert _from_v1(tmp_path, progress).notice == \
        "チュートリアルが新しくなりました（章ごとのバッジ 4 つ）。前の認定は記録に残してあります。"


def test_store_notices_english(en, tmp_path, monkeypatch):
    from srim_studio.tutorial import progress
    broken = _broken(tmp_path, progress)
    assert "tutorial.json.bak" in broken.notice and broken.notice_tone == "danger"
    changed = _changed(tmp_path, progress)
    assert "chapter 2, chapter 3" in changed.notice and changed.notice_tone == "info"
    for text in (broken.notice, changed.notice, _from_v1(tmp_path, progress).notice,
                 _no_backup(tmp_path, progress, monkeypatch).notice):
        assert text and not NOT_ENGLISH.search(text) and not text.startswith("tutorial."), text


def test_history_kind_label_japanese_unchanged():
    from srim_studio.tutorial import progress
    assert progress.history_kind_label("旧版（バッジ 1 つ）") == "旧版（バッジ 1 つ）"
    assert progress.history_kind_label("major") == "major"


def test_history_kind_label(en):
    from srim_studio.tutorial import progress
    assert progress.history_kind_label("旧版（バッジ 1 つ）") == "earlier version, one badge"
    assert progress.history_kind_label("major") == "major"


@pytest.mark.parametrize("kind", [None, 3, ["v1"], {"a": 1}])
def test_history_kind_label_of_a_non_string(kind):
    """手で書き換えた記録の、文字でない kind で画面を落とさない（知らない値と同じくそのまま返す）。"""
    from srim_studio.tutorial import progress
    assert progress.history_kind_label(kind) == kind


def test_history_shown_english_saved_unchanged(en, b_none):
    hist = b_none.tour.store.data["certification"]["history"]
    hist.append({"issued_at": "2026-12-12", "content_version": "2026.12-1", "kind": "旧版（バッジ 1 つ）"})
    assert [h["kind"] for h in b_none.tour.progress["history"]] == ["earlier version, one badge"]
    assert hist[0]["kind"] == "旧版（バッジ 1 つ）"


def test_tutorial_json_saves_no_text(en, b_none):
    delegate_through(b_none, "1")
    assert b_none.tour.screen == "end"
    b_none.tour.suspend()
    saved = b_none.tour.store.path.read_text(encoding="utf-8")
    assert '"state": "done"' in saved and not NOT_ENGLISH.search(saved), saved


def _i18n_outside_sans(qml: str) -> list[str]:
    """font.family: Theme.fontNum の Text の text に、sansSpan(...) の外の i18n の呼び出しがあるもの（と、調べた数の確かめ）。"""
    blocks = []
    for m in re.finditer(r"\bText\s*\{", qml):
        depth, i = 1, m.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(qml[i], 0)
            i += 1
        block = qml[m.end():i - 1]
        if "font.family: Theme.fontNum" in block:
            blocks.append(re.search(r"\btext:(.*?)(?=;\s*[\w.]+:|\n)", block).group(1))
    assert len(blocks) >= 3, blocks
    out = []
    for expr in blocks:
        rest = expr
        while "sansSpan(" in rest:
            start = rest.index("sansSpan(")
            depth, i = 1, start + len("sansSpan(")
            while depth:
                depth += {"(": 1, ")": -1}.get(rest[i], 0)
                i += 1
            rest = rest[:start] + rest[i:]
        if "i18n." in rest:
            out.append(expr)
    return out


def test_certificate_words_not_in_number_font():
    """数字の書体（IBM Plex Sans JP でない）の Text に、訳の言葉を直接入れない。"""
    src = (ROOT / "srim_studio" / "qml" / "tutorial" / "Certificate.qml").read_text(encoding="utf-8")
    assert _i18n_outside_sans(src) == []
    bad = src.replace('root.sansSpan(i18n.t1("tour.cert.date"))', 'i18n.t1("tour.cert.date")')
    assert bad != src and len(_i18n_outside_sans(bad)) == 1


# ---- 練習用の作業と同梱の例題（作った時の言語で名前を付ける）----

def _layer_names(folder) -> list[str]:
    d = json.loads((Path(folder) / "recipe.json").read_text(encoding="utf-8"))
    return [ly["name"] for ly in d["trim_input"]["layers"]]


def _sources(recipe: Path) -> list:
    d = json.loads(recipe.read_text(encoding="utf-8"))
    return [(ly.get("density_source"), [(a.get("ed_source"), a.get("lattice_source"), a.get("surface_source"))
                                        for a in ly["atoms"]]) for ly in d["trim_input"]["layers"]]


def test_practice_workspace_in_english(en, tmp_path):
    from i18n_residue_scan import has_japanese

    from srim_studio.tutorial import answers, sandbox
    ws = sandbox.create(tmp_path / "ws.json", tmp_path / "results", has_srim=False)
    sandbox.build_chapter(ws, "2", False)          # 例題 B のホイールは第 2 章から置く
    al = ws.ui["tutorial"]["aliases"]
    wheel = ws.degraders["dg-tut-b"]
    names = [ws.materials["m-tut"].name, ws.materials["m-tut"].layers[0].material.name, ws.sequences["s-tut"].title,
             wheel.name, wheel.note, *[e.label for e in wheel.entries],
             *[n for k in ("A.kp", "A.fc", "B.combined", "B.open", "B.foil1") for n in _layer_names(al[k])]]
    assert not [n for n in names if has_japanese(n)], names
    assert ws.ui["tutorial"]["lang"] == "en"
    assert ws.materials["m-tut"].name == "Practice material" and ws.sequences["s-tut"].title == "Practice: Si into SiC"
    assert ws.materials["m-tut"].layers[0].material.name == "SiC (copy of example A)"
    assert wheel.name == "Example B wheel (Kasada lab 18-hole)"
    assert _layer_names(al["A.kp"]) == ["Example A: SiC (3C, high-purity CVD)"]
    assert _layer_names(al["A.fc"]) == ["Example A (Full cascade): SiC (3C, high-purity CVD)"]
    assert _layer_names(al["B.combined"]) == ["Example B: F82H (reduced-activation ferritic steel)"]
    assert _layer_names(al["B.open"]) == ["F82H (reduced-activation ferritic steel)"]
    assert _sources(Path(al["A.kp"]) / "recipe.json") == _sources(answers.A_DIR / "kp" / "recipe.json")
    assert _sources(Path(al["B.combined"]) / "recipe.json") == _sources(answers.B_DIR / "combined" / "recipe.json")
    for k in ("A.kp", "A.fc"):
        for name in ("ed_sources.txt", "methods.txt"):
            text = (Path(al[k]) / name).read_text(encoding="utf-8")
            assert "SiC (3C, high-purity CVD)" in text and "SiC（3C" not in text, (k, name)


def test_practice_names_stay_in_creation_language(en, tmp_path):
    from i18n_residue_scan import has_japanese

    from srim_studio.tutorial import sandbox
    sandbox.create(tmp_path / "ws.json", tmp_path / "results", has_srim=True)     # 枠だけの材料（SiC でない）
    i18n.set_language("ja")
    ws, notice = sandbox.open_or_create(tmp_path / "ws.json", tmp_path / "results", True)     # 日本語で開き直す
    assert notice == "" and sandbox.practice_lang(ws) == "en"
    said = sandbox.build_chapter(ws, "2", True) + sandbox.build_chapter(ws, "3", True)
    assert ws.materials["m-tut"].name == "Practice material"
    assert ws.materials["m-tut"].layers[0].material.name == "SiC (3C, high-purity CVD)"
    assert ws.sequences["s-tut"].title == "Practice: Si into SiC"
    assert ws.degraders["dg-tut-b"].name == "Example B wheel (Kasada lab 18-hole)"
    assert said == ["第 1 章の材料（SiC・1.5 µm）を用意しました", "第 2 章のビーム（Si 3 MeV 2+）を用意しました",
                    "練習用のバッチを用意しました（SiC 1.5 µm ← Si 3 MeV 2+）"]
    i18n.set_language("en")
    del ws.degraders["dg-tut-b"]
    ws.materials["m-tut"].layers[0].material.library_id = ""
    said = sandbox.build_chapter(ws, "3", True)
    assert said[0] == "Prepared the chapter 1 material (SiC, 1.5 µm)" and not any(has_japanese(s) for s in said)
    assert ws.degraders["dg-tut-b"].name == "Example B wheel (Kasada lab 18-hole)"


def test_old_practice_workspace_is_ja(en, tmp_path):
    import shutil

    from srim_studio.tutorial import sandbox
    i18n.set_language("ja")
    path, results = tmp_path / "ws.json", tmp_path / "results"
    ws = sandbox.create(path, results, has_srim=True)
    assert ws.ui["tutorial"]["lang"] == "ja"
    del ws.ui["tutorial"]["lang"]                     # この冊より前に作った練習用の作業
    ws.save()
    shutil.rmtree(results / "example_A_kp")
    i18n.set_language("en")
    ws, notice = sandbox.open_or_create(path, results, True)
    assert sandbox.practice_lang(ws) == "ja"
    assert notice == "Some example results were missing, so they were copied again from the bundled examples."
    assert _layer_names(results / "example_A_kp") == ["例題 A：SiC（3C・CVD 高純度）"]
    sandbox.build_chapter(ws, "2", True)
    sandbox.build_chapter(ws, "3", True)
    assert ws.materials["m-tut"].name == "練習用の材料"
    assert ws.materials["m-tut"].layers[0].material.name == "SiC（3C・CVD 高純度）"
    assert ws.sequences["s-tut"].title == "練習：SiC に Si"
    wheel = ws.degraders["dg-tut-b"]
    assert wheel.name == "例題 B のホイール（笠田研 18 穴）"
    assert [e.label for e in wheel.entries if e.label] == ["厚い Ta 遮蔽"]


def test_practice_workspace_of_an_unknown_language(en, tmp_path):
    """この版の知らない言語（後の版で作った "xx" など）の練習用の作業でも章を始められる。保存した値は書き換えない。"""
    from srim_studio.tutorial import sandbox
    path, results = tmp_path / "ws.json", tmp_path / "results"
    ws = sandbox.create(path, results, has_srim=True)
    ws.ui["tutorial"]["lang"] = "xx"
    ws.save()
    ws, notice = sandbox.open_or_create(path, results, True)
    assert notice == "" and sandbox.practice_lang(ws) == "en"        # いまの言語
    for c in ("1", "2", "3", "4"):
        sandbox.build_chapter(ws, c, True)
    assert ws.materials["m-tut"].name == "Practice material"
    ws.save()
    assert json.loads(path.read_text(encoding="utf-8"))["ui"]["tutorial"]["lang"] == "xx"
    i18n.set_language("ja")
    assert sandbox.practice_lang(ws) == "ja"


def _example_b_screen(out: dict) -> tuple[dict, list[str]]:
    """結果の degrader.json から、分析の画面に出す文（種類の名前・注意・遮蔽の行・ホイールの名前）。"""
    from srim_studio.app.degrader_ctl import _saved_texts, breakdown_of, shield_text
    from srim_studio.core.messages import render
    from srim_studio.tutorial import answers
    summ = json.loads((Path(out["B.bundle"]) / "degrader.json").read_text(encoding="utf-8"))
    profiles = {k: answers._profile(Path(out[f"B.{k}"]))[0] for k in summ["folders"]}
    bd = breakdown_of(summ, {}, profiles, None)
    texts = [t["label"] for t in bd["types"]] + [t["kindLabel"] for t in bd["types"]]
    texts += [s["label"] for s in bd["dpa"]["series"]] + [summ["degrader"]["name"], summ["degrader"]["note"]]
    texts += _saved_texts(summ, "adjustments") + _saved_texts(summ, "warnings")
    for c in summ["shield_checks"]:
        texts += [render(c["label_msg"]) if "label_msg" in c else c.get("label", ""), shield_text(c)]
    return summ, texts


def test_example_b_breakdown_english(en, tmp_path):
    from i18n_residue_scan import has_japanese

    from srim_studio.tutorial import sandbox
    out = sandbox.install_examples(tmp_path / "results", "en")
    summ, texts = _example_b_screen(out)
    assert not [t for t in texts if has_japanese(t)], texts
    assert len(_saved_texts_of(summ)) == 2 and "Thick Ta shield" in texts
    assert summ["degrader"]["name"] == "Kasada lab 18-hole wheel"
    for k, folder in summ["folders"].items():
        d = json.loads((Path(folder) / "recipe.json").read_text(encoding="utf-8"))["degrader"]
        assert d["degrader"]["name"] == "Kasada lab 18-hole wheel", k
        assert [e["label"] for e in d["degrader"]["entries"] if e["label"]] == ["Thick Ta shield"], k
        assert [c["label_msg"] for c in d["shield_checks"]] == ["Thick Ta shield"], k


def _saved_texts_of(summ: dict) -> list:
    return summ.get("adjustment_msgs") or []


def test_example_b_japanese_unchanged(tmp_path):
    """日本語で写した例題 B の画面の文は、今の同梱の旧い欄の文と同じ。"""
    from srim_studio.tutorial import answers, sandbox
    out = sandbox.install_examples(tmp_path / "results", "ja")
    summ, texts = _example_b_screen(out)
    bundled = json.loads((answers.B_DIR / "degrader.json").read_text(encoding="utf-8"))
    assert texts[-len(bundled["adjustments"]) - 2:-2] == bundled["adjustments"]
    assert "厚い Ta 遮蔽" in texts and summ["degrader"]["name"] == "笠田研 18 穴ホイール"
    assert _layer_names(out["B.combined"]) == ["例題 B：F82H（低放射化フェライト鋼）"]


def _build_script():
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_tutorial_examples", ROOT / "scripts" / "build_tutorial_examples.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _tree_bytes(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_texts_only_is_idempotent_and_pinned(en, tmp_path, monkeypatch):
    import shutil
    out = tmp_path / "examples"
    shutil.copytree(TUT / "examples", out)
    before = _tree_bytes(out)
    import os
    lad = tmp_path / "lad_texts_only"
    monkeypatch.setenv("LOCALAPPDATA", str(lad))             # SRIM を使わないので、作業フォルダも作らない
    assert _build_script().main(["--texts-only", "--out", str(out)]) == 0
    after = _tree_bytes(out)
    assert sorted(after) == sorted(before)
    assert [k for k in before if before[k] != after[k]] == []
    assert os.environ["LOCALAPPDATA"] == str(lad) and not lad.exists()


def test_texts_only_codes_match_old_texts():
    """同梱の例題 B の注意・遮蔽の行のコードは、旧い欄の日本語と同じ文になる。"""
    from srim_studio.core.messages import render
    from srim_studio.tutorial import answers
    files = [answers.B_DIR / "degrader.json"] + sorted(answers.B_DIR.glob("*/recipe.json"))
    for f in files:
        d = json.loads(f.read_text(encoding="utf-8"))
        blk = d.get("degrader") if "trim_input" in d else d
        assert [render(m, "ja") for m in blk["adjustment_msgs"]] == blk["adjustments"], f
        assert [render(m, "ja") for m in blk["warning_msgs"]] == blk["warnings"], f
        assert len(blk["adjustment_msgs"]) == 2
        keys = list(blk)
        assert keys.index("adjustment_msgs") == keys.index("warnings") + 1, f
        for c in blk["shield_checks"]:
            assert render(c["label_msg"], "ja") == c["label"] and render(c["msg"], "ja") == c["text"], f
    rules = answers.example_json(answers.A_DIR)["rules"]
    assert all(set(v) == {"value", "provisional"} for v in rules.values())


# 例題の JSON で日本語が残ってよい欄（開発の記録で画面に出ない・使う時に差し替える・出典の文字列）。*_source の欄はどこでも可
EXAMPLE_JA_FIELDS = {
    "example.json": ("title", "design", "thickness_rule", "previews.*.verdict", "thickness_tries.*.verdict",
                     "library_resolved.**", "wheel.name", "wheel.note", "wheel.entries.*.label"),
    "recipe.json": ("trim_input.layers.*.name", "degrader.degrader.name", "degrader.degrader.note",
                    "degrader.degrader.entries.*.label", "degrader.adjustments.*", "degrader.warnings.*",
                    "degrader.types.*.label", "degrader.shield_checks.*.label", "degrader.shield_checks.*.label_msg",
                    "degrader.shield_checks.*.text"),
    "degrader.json": ("degrader.name", "degrader.note", "degrader.entries.*.label", "adjustments.*", "warnings.*",
                      "types.*.label", "shield_checks.*.label", "shield_checks.*.label_msg", "shield_checks.*.text"),
}


def _field_ok(name: str, path: tuple) -> bool:
    if any(isinstance(p, str) and p.endswith("_source") for p in path):
        return True
    dotted = ".".join("*" if isinstance(p, int) else p for p in path)
    for pat in EXAMPLE_JA_FIELDS.get(name, ()):
        if pat.endswith(".**") and (dotted + ".").startswith(pat[:-2]):
            return True
        if dotted == pat:
            return True
    return False


def test_example_files_japanese_only_in_known_fields():
    bad = []
    for f in sorted((TUT / "examples").rglob("*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        bad += [f"{f.relative_to(TUT).as_posix()}: {p}" for p in _japanese_fields(data) if not _field_ok(f.name, p)]
    assert not bad, "\n".join(bad)


def test_answers_unchanged_by_rules_text():
    from srim_studio.tutorial import answers
    answers.compute.cache_clear()
    ja = answers.compute()
    try:
        i18n.set_language("en")
        answers.compute.cache_clear()
        assert answers.compute() == ja
    finally:
        i18n.set_language("ja")
        answers.compute.cache_clear()
    rules = answers.rules_of(answers.example_json(answers.A_DIR)["rules"])
    assert rules["indent_plastic_factor"].label and rules["indent_plastic_factor"].value == 5


def _reference_files(root: Path) -> list[Path]:
    return sorted(root.rglob("references.txt"))


def test_example_references_in_creation_language(tmp_path):
    """例題の写しの references.txt は作った言語。番号・書誌の行は同梱のまま。日本語で作った写しは同梱と同じバイト。"""
    from i18n_residue_scan import has_fullwidth_punct, has_japanese

    from srim_studio.tutorial import sandbox
    bundled = _reference_files(TUT / "examples")
    sandbox.install_examples(tmp_path / "ja", "ja")
    sandbox.install_examples(tmp_path / "en", "en")
    ja, en = _reference_files(tmp_path / "ja"), _reference_files(tmp_path / "en")
    assert len(bundled) == len(ja) == len(en) == 7
    assert sorted(p.read_bytes() for p in ja) == sorted(p.read_bytes() for p in bundled)
    for a, b in zip(ja, en):
        la, lb = a.read_bytes().decode("utf-8").split("\r\n"), b.read_bytes().decode("utf-8").split("\r\n")
        assert len(la) == len(lb) and lb[0].startswith("References (")
        assert [x for x in la if x[:1] == "["] == [x for x in lb if x[:1] == "["]
        left = [x for x in lb if has_japanese(x) or has_fullwidth_punct(x)]
        assert all(x.startswith("[") and "JAERI-Tech 97-038" in x for x in left), left      # 日本語の報告書の書誌だけ


def test_example_a_references_same_as_collected(tmp_path):
    """例題 A の英語の写しは、recipe.json から英語で作り直した一覧と同じ。"""
    from srim_studio.core.references import collect, default_db, references_txt
    from srim_studio.core.workspace import _inp_from_dict
    from srim_studio.tutorial import sandbox
    out = sandbox.install_examples(tmp_path / "en", "en")
    folder = Path(out["A.kp"])
    inp = _inp_from_dict(json.loads((folder / "recipe.json").read_text(encoding="utf-8"))["trim_input"])
    text = references_txt(collect(inp, *default_db(), lang="en")).replace("Example A: ", "")
    assert (folder / "references.txt").read_bytes().decode("utf-8").replace("\r\n", "\n") == text


def _recipe_sources(folder: Path) -> list[str]:
    ti = json.loads((folder / "recipe.json").read_text(encoding="utf-8"))["trim_input"]
    vals = [ti["beam"].get("mass_source")]
    for ly in ti["layers"]:
        vals += [ly.get("density_source")] + [a.get(f"{k}_source") for a in ly["atoms"] for k in ("lattice", "surface")]
    return [v for v in vals if v]


def test_example_methods_in_english(tmp_path):
    """同梱の例題の methods.txt の出典は、今の methods.txt と同じ英語。写しは、日本語なら同梱と同じバイト、英語なら日本語なし。"""
    from i18n_residue_scan import has_fullwidth_punct, has_japanese

    from srim_studio.core.outputs import methods_source
    from srim_studio.tutorial import sandbox
    from srim_studio.core.outputs import ed_text, input_sources_text
    from srim_studio.core.workspace import _inp_from_dict
    bundled = sorted((TUT / "examples").rglob("methods.txt"))
    assert len(bundled) == 7
    for f in bundled:
        text = f.read_bytes().decode("utf-8")
        assert not has_japanese(text) and not has_fullwidth_punct(text), f          # 材料の名前も英語
        if "Target densities" in text:                   # 今の版で計算し直した時と同じ文
            inp = _inp_from_dict(json.loads((f.parent / "recipe.json").read_text(encoding="utf-8"))["trim_input"])
            assert f" {ed_text(inp)} {input_sources_text(inp)}" in text, f
        if "Target densities" in text:                   # 例題 B の種類ごとの文には試料の出典が無い
            for src in _recipe_sources(f.parent):
                assert f"({methods_source(src)})" in text, (f, src)
    for lang in ("ja", "en"):
        sandbox.install_examples(tmp_path / lang, lang)
    ja, en = (sorted((tmp_path / x).rglob("methods.txt")) for x in ("ja", "en"))
    assert sorted(p.read_bytes() for p in ja) == sorted(p.read_bytes() for p in bundled)
    left = [p for p in en if has_japanese(p.read_text(encoding="utf-8")) or has_fullwidth_punct(p.read_text(encoding="utf-8"))]
    assert len(en) == 7 and not left, left


def test_english_workbook_of_example_a_has_no_japanese_in_methods(en, backend, tmp_path, qtbot):
    import shutil

    import openpyxl
    from i18n_residue_scan import has_fullwidth_punct, has_japanese

    from srim_studio.core.xlsx_export import sheet_name, write_workbook
    from srim_studio.tutorial import sandbox
    out = sandbox.install_examples(tmp_path / "examples", "en")
    shutil.copytree(out["A.kp"], tmp_path / "out" / "example_A_kp")
    with qtbot.waitSignal(backend.resultsRefreshed, timeout=10_000):
        backend.refreshResults()
    backend.select("result", backend.results.ids()[0], "single")
    backend.analysis.setPhi("1e16")
    book = tmp_path / "a.xlsx"
    write_workbook(book, backend.analysis._workbook_data())
    cells = [c.value for row in openpyxl.load_workbook(book)[sheet_name("ref", "en")].iter_rows() for c in row
             if isinstance(c.value, str)]
    box = [v for v in cells if "ions were simulated" in v]
    assert len(box) == 1 and "SRIM bundled demo Trim.d10" in box[0]
    assert not [v for v in cells if has_japanese(v) or has_fullwidth_punct(v)]


def test_example_b_methods_article():
    texts = [f.read_text(encoding="utf-8") for f in sorted((TUT / "examples").rglob("methods.txt")) if "B_he3000" in str(f)]
    assert len(texts) == 5 and all(" an 18-slot degrader wheel (" in t for t in texts)


# ---- 別の言語で作った練習用の作業を開いた時の知らせ ----

MAT_NAME = {"ja": "練習用の材料", "en": "Practice material"}


@pytest.fixture
def practice(backend_fake):
    from tutorial_helpers import atom_tutorial
    backend_fake._atomdata = atom_tutorial()
    yield backend_fake
    i18n.set_language("ja")


def _open(b, lang, chapter="1"):
    """その言語で起動し直したつもりで章を開き、（知らせのボタン, 知らせの文）を返して練習を終える。"""
    i18n.set_language(lang)
    b._notify("")
    assert b.tour.start(chapter) == ""
    shown = b.notice["action"], b.notice["text"]
    b.tour.suspend()
    return shown


def _practice_file():
    from srim_studio.tutorial import sandbox
    return sandbox.sandbox_dir() / "workspace.json"


def _edit_practice(edit):
    d = json.loads(_practice_file().read_text(encoding="utf-8"))
    edit(d["ui"]["tutorial"])
    _practice_file().write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


def test_other_language(en, tmp_path):
    from srim_studio.tutorial import sandbox
    ws = sandbox.create(tmp_path / "ws.json", tmp_path / "results", has_srim=True)
    meta = ws.ui["tutorial"]
    for made, now, want in (("en", "en", None), ("ja", "en", "ja"), ("ko", "zh", "ko"), ("zh", "ja", "zh"),
                            ("xx", "en", None), (["en"], "en", None), (3, "ja", None)):
        meta["lang"] = made
        i18n.set_language(now)
        assert sandbox.other_language(ws) == want, (made, now)
    del meta["lang"]                       # 印の無い旧い作業は日本語
    assert sandbox.other_language(ws) is None
    i18n.set_language("en")
    assert sandbox.other_language(ws) == "ja"


def test_practice_language_notice(practice):
    b = practice
    assert _open(b, "ja") == ("", "")
    i18n.set_language("en")
    assert b.tour.start("1") == ""
    n = b.notice
    assert n["action"] == "practice_reset" and n["actionLabel"] == "Restart practice from scratch"
    assert n["text"] == ("This practice was created in 日本語, so its names do not match the instructions. "
                         "We recommend starting the practice over (you keep your badges).")
    assert b.ws.materials["m-tut"].name == MAT_NAME["ja"]       # 自動では作り直さない
    b.tour.suspend()
    assert b.notice["text"] == ""                               # 練習を終えたら、練習の知らせは残さない
    assert _open(b, "en") == ("", "")                           # 同じ組み合わせでは 1 回だけ
    assert _open(b, "zh")[0] == "practice_reset"
    assert _open(b, "zh") == ("", "") and _open(b, "en") == ("", "") and _open(b, "ja") == ("", "")


def test_no_notice_in_the_same_language(practice):
    b = practice
    for _ in range(2):
        assert _open(b, "en") == ("", "")
    assert "lang_notice" not in json.loads(_practice_file().read_text(encoding="utf-8"))["ui"]["tutorial"]


@pytest.mark.parametrize("edit", [lambda m: m.pop("lang"), lambda m: m.update(lang="xx"), lambda m: m.update(lang=["en"])])
def test_no_notice_while_the_choice_is_closed(practice, monkeypatch, edit):
    """言語を選べない間（日本語だけ）の利用者：旧い作業（印なし）でも、知らない言語でも、何も出さず何も書かない。"""
    monkeypatch.delenv(i18n.CHOICE_ENV)
    monkeypatch.delenv(i18n.RELEASE_ENV)
    monkeypatch.setattr(i18n, "CHOICE_OPEN", False)
    b = practice
    _open(b, "ja")
    _edit_practice(edit)
    for c in ("1", "2", "1"):
        assert _open(b, "ja", c) == ("", "")
    assert "lang_notice" not in json.loads(_practice_file().read_text(encoding="utf-8"))["ui"]["tutorial"]


def test_notice_for_a_practice_in_a_hidden_language(practice, monkeypatch):
    """いまは隠した言語で作った練習：名前は合わないままなので、同じように知らせる。"""
    monkeypatch.delenv(i18n.RELEASE_ENV)
    monkeypatch.setitem(i18n.RELEASE, "ko", "hidden")
    b = practice
    _open(b, "ko")
    action, text = _open(b, "en")
    assert action == "practice_reset" and "한국어" in text


def test_notice_when_resuming_and_when_redoing(practice):
    b = practice
    i18n.set_language("ja")
    b.tour.start("1")
    b.tour.begin()
    b.tour.begin()
    b.tour._complete(True)                 # 代わりにやった段が 1 つ
    b.tour.suspend()
    assert b.tour._store.chapter("1")["state"] == "in_progress"
    i18n.set_language("en")
    assert b.tour.redoDelegated("1") == ""
    assert b.notice["action"] == "practice_reset"
    b.tour.suspend()
    assert _open(b, "ko")[0] == "practice_reset"                # 途中の章を続きから


def test_notice_survives_a_failed_save(practice, monkeypatch):
    """印を保存できなければ、失敗の知らせを残し、次に開いた時にまた知らせる。"""
    b = practice
    _open(b, "ja")
    i18n.set_language("en")
    real = type(b)._save

    def fail_on_mark(self):
        if self.practice_active() and "lang_notice" in self.ws.ui["tutorial"]:
            self._notify("disk", "danger")
            return False
        return real(self)
    with monkeypatch.context() as m:
        m.setattr(type(b), "_save", fail_on_mark)
        assert b.tour.start("1") == ""
        assert b.notice["text"] == "disk" and "lang_notice" not in b.ws.ui["tutorial"]
        b.tour.suspend()
    assert _open(b, "en")[0] == "practice_reset"


def test_notice_button_rebuilds_in_current_language(practice):
    b = practice
    _open(b, "ja")
    rec = b.tour._store.chapter("1")
    rec["badge"]["earned_at"] = "2026-12-01T10:00:00"
    badge = json.loads(json.dumps(rec["badge"]))
    b._save()
    own, own_bytes = b.ws, b.ws.path.read_bytes()
    i18n.set_language("en")
    b.tour.start("1")
    b.runNoticeAction()
    assert b.practice_active() and b.tour.screen in ("opening", "intro")
    assert b.ws.materials["m-tut"].name == MAT_NAME["en"] and b.ws.ui["tutorial"]["lang"] == "en"
    assert b.notice["text"] == "The practice workspace was reset" and b.notice["action"] == ""
    assert b.tour._store.chapter("1")["badge"] == badge
    b.tour.suspend()
    assert b.ws is own and own.path.read_bytes() == own_bytes
    assert _open(b, "en") == ("", "")


def test_notice_button_refused_while_running(practice, monkeypatch):
    b = practice
    _open(b, "ja")
    i18n.set_language("en")
    b.tour.start("1")
    before = _practice_file().read_bytes()
    monkeypatch.setattr(b, "busy_reason", lambda: "busy now")
    monkeypatch.setattr(type(b.tour), "resetPractice", lambda self: pytest.fail("作り直した"))
    b.runNoticeAction()
    assert b.notice["text"] == "busy now" and b.practice_active()
    assert _practice_file().read_bytes() == before


def test_notice_button_reports_a_failed_rebuild(practice, monkeypatch):
    b = practice
    _open(b, "ja")
    i18n.set_language("en")
    b.tour.start("1")
    monkeypatch.setattr(type(b.tour), "resetPractice", lambda self: "Could not rebuild it (x)")
    b.runNoticeAction()
    assert b.notice["text"] == "Could not rebuild it (x)" and b.notice["tone"] == "danger"


def _told():
    return json.loads(_practice_file().read_text(encoding="utf-8"))["ui"]["tutorial"].get("lang_notice")


@pytest.mark.parametrize("how", ["start", "redo"])
@pytest.mark.parametrize("why", ["record", "examples"])
def test_language_notice_does_not_replace_a_notice_of_the_same_call(practice, monkeypatch, why, how):
    """同じ操作で「記録を保存できない」「例題を写し直した」が出たら、それを残す。言語の知らせは印も付けず、次に開いた時に出す。"""
    import shutil
    b = practice
    i18n.set_language("ja")
    b.tour.start("1")
    b.tour.begin()
    b.tour.begin()
    b.tour._complete(True)
    b.tour.suspend()
    i18n.set_language("en")
    b._notify("")
    with monkeypatch.context() as m:
        if why == "record":
            def boom(*a, **k):
                raise OSError(28, "disk full")
            m.setattr(type(b.tour._store), "save", boom)
            want = "Could not save the tutorial progress"
        else:
            shutil.rmtree(_practice_file().parent / "results" / "example_A_kp")
            want = "Some example results were missing"
        assert (b.tour.start("1") if how == "start" else b.tour.redoDelegated("1")) == ""
        assert b.notice["text"].startswith(want) and b.notice["action"] == ""
        assert "lang_notice" not in b.ws.ui["tutorial"]
        b.tour.suspend()
    assert _told() is None
    assert _open(b, "en")[0] == "practice_reset" and _told() == ["en"]


def test_language_notice_is_marked_only_when_shown(practice):
    """前の保存の失敗の知らせを残している間（_save_failed）は、出さず、印も付けない。"""
    b = practice
    _open(b, "ja")
    b._save_failed = True
    assert _open(b, "en") == ("", "") and _told() is None
    b._save_failed = False
    assert _open(b, "en")[0] == "practice_reset" and _told() == ["en"]


def test_language_notice_replaces_an_older_notice(practice):
    """前の操作の知らせが残っているだけなら、言語の知らせを出す。"""
    b = practice
    _open(b, "ja")
    i18n.set_language("en")
    b._notify("older", "info")
    assert b.tour.start("1") == "" and b.notice["action"] == "practice_reset"
