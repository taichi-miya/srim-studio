"""references.txt・ed_sources.txt・分析のきまりの出典が、書き出した時の画面の言語になること（日本語は前と 1 文字も違わない）。

tests/fixtures/i18n_p6/references_ja.txt は、この言語対応を入れる前のコードが _inp() から書いた本文。
"""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from i18n_residue_scan import has_fullwidth_punct, has_japanese
from test_app_analysis import backend_with_result  # noqa: F401
from srim_studio import i18n
from srim_studio.core import analysis
from srim_studio.core.ed import load_db
from srim_studio.core.outputs import ed_sources_text
from srim_studio.core.params import load_params
from srim_studio.core.references import collect, references_txt, write_references
from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput

FIX = Path(__file__).parent / "fixtures" / "i18n_p6"
NO_CACHE = Path("nonexistent")
RULES = ["Plateau: Song et al. 2020"]
CREDIT = "SRIM Studio, https://example.org"
KONO = "Konobeyev 2017 Table 4"
LEGACY = KONO + "（母相 Fe の値を流用）"            # 保存の形
INTERIM = KONO + " (host Fe value)"                 # 途中の形
MIX = "混合則（vol% SiC 60・Al2O3 40・各相の密度から、気孔なし）"
OLD_LOCATOR = "Ziegler 2010 SRIM 同梱デモ Trim.d10 (Si: 15/2/4.7)"      # 旧い日本語の locator（保存済みの材料）
NEW_LOCATOR = "Ziegler 2010 SRIM bundled demo Trim.d10 (Si: 15/2/4.7)"


def bundled_db() -> tuple:
    recs, srcs = load_db(cache_path=NO_CACHE)
    precs, psrc = load_params(cache_path=NO_CACHE)
    return recs, precs, {**psrc, **srcs}


@pytest.fixture(scope="module")
def db():
    return bundled_db()


def _inp() -> TrimInput:
    """イオン質量・密度・E_d（手入力 1・流用 1・特定できない出典 1）・lattice・surface の出典と、名前の無い層を持つ入力。"""
    si = TargetAtom("Si", 14, 28.0855, 1, 40.0, 2.0, 4.7, ed_source="Zinkle & Kinoshita 1997 Table 3 (SiC)",
                    lattice_source="Ziegler 2010 Data/Compound.dat (ICRU-590)",
                    surface_source="Ziegler 2010 Data/ATOMDATA (Heat Subl)")
    c = TargetAtom("C", 6, 12.011, 1, 21.0, 2.0, 7.41, ed_source="手入力")
    fe = TargetAtom("Fe", 26, 55.845, 0.99, 40.0, 3.0, 4.34, ed_source=KONO)
    n = TargetAtom("N", 7, 14.007, 0.01, 40.0, 3.0, 2.0, ed_source=LEGACY)
    fe2 = TargetAtom("Fe", 26, 55.845, 1, 25.0, 3.0, 4.34, ed_source="My lab notebook p.3")
    return TrimInput(Beam("Si", 14, 27.977, 3000.0, mass_source="Ziegler 2010 Data/ATOMDATA (MAI Weight)"),
                     [Layer("SiC", 10000.0, 3.21, [si, c],
                            density_source="Snead 2017 Density, porosity, and fiber volume fraction"),
                      Layer("Steel", 10000.0, 7.87, [fe, n], density_source="Particle Data Group 2024 iron (Fe)"),
                      Layer("", 10000.0, 7.87, [fe2])], 1000)


def _refs(db, **kw):
    return collect(_inp(), *db, rule_sources=RULES, credit=CREDIT, **kw)


def _frozen() -> str:
    return (FIX / "references_ja.txt").read_text(encoding="utf-8")


# ---- references.txt ----

def test_references_txt_ja_unchanged(db):
    assert references_txt(_refs(db)) == _frozen()


def test_references_txt_english(en, db):
    text = references_txt(_refs(db))
    assert text.startswith("References") and not has_japanese(text) and not has_fullwidth_punct(text), text
    for part in ("Calculation with SRIM-2013", "Ion mass: Si", "Density: SiC", "E_d: Si (SiC)", "lattice: Si (SiC)",
                 "E_d: N (Steel) (host Fe value used)", "- E_d: Fe (Layer 3): My lab notebook p.3", RULES[0], CREDIT):
        assert part in text, part
    ja = _frozen().splitlines()                      # 行の並びと書誌・番号は日本語と同じ（言葉だけ違う）
    assert len(text.splitlines()) == len(ja)
    assert [x for x in text.splitlines() if x.startswith("[")] == [x for x in ja if x.startswith("[")]


def test_language_argument_wins(en, db):
    assert references_txt(_refs(db, lang="ja")) == _frozen()
    refs = _refs(db, lang="en")
    i18n.set_language("ja")                          # 集めた後に言語が変わっても、集めた時の言語で書く
    assert references_txt(refs).startswith("References") and refs.lang == "en"


def test_english_unresolved_value_uses_display_form(en):
    text = references_txt(collect(_inp(), [], [], {}))      # 出典の表が空：流用も「特定できなかった値」に出る
    assert f"- E_d: N (Steel) (host Fe value used): {KONO} (host Fe value used)" in text
    assert not has_japanese(text)


def test_write_references_language(tmp_path, db):
    write_references(tmp_path, _inp(), RULES, CREDIT, db=db, lang="en")
    assert (tmp_path / "references.txt").read_text(encoding="utf-8").startswith("References")
    write_references(tmp_path, _inp(), RULES, CREDIT, db=db)
    assert (tmp_path / "references.txt").read_text(encoding="utf-8") == _frozen()


def test_result_panel_reads_english_list(tmp_path, en, db):
    """結果の画面は references.txt の行を読む：番号の行と、字下げした「何に使ったか」の行がどの言語でも付く。"""
    from types import SimpleNamespace

    from srim_studio.app.backend import Backend
    write_references(tmp_path, _inp(), RULES, CREDIT, db=db)
    rows = Backend.referencesOf(SimpleNamespace(_results={"r": SimpleNamespace(path=tmp_path)}), "r")
    assert rows[0].startswith("[1] J. F. Ziegler") and "Calculation with SRIM-2013" in rows[0].splitlines()[1]


# ---- 分析のきまりの出典 ----

def _with_source(source: str, key: str = "indent_safe_divisor"):
    rules = analysis.load_rules()
    return analysis.with_overrides(rules, {key: {"value": rules[key].value, "source": source}})


def test_english_headings_do_not_claim_as_entered():
    """出典はアプリの既定のことも、古い注記を今の英語に直した物のこともある。「打ったまま」「記録のまま」と書かない。"""
    en = i18n.catalog("en")
    assert en["refs.rules_head"] == "Sources of the analysis rules:" and en["excel.ref.rules_head"] == "Sources of the analysis rules"
    assert en["refs.unresolved_head"] == "Values whose source could not be identified:"
    assert en["excel.ref.unresolved_head"] == "Values whose source could not be identified"
    assert "\n\nSources of the indentation limits:\n" in analysis.pie_methods_text(1.7, analysis.load_rules())
    assert not [k for k, v in en.items() if isinstance(v, str) and ("(as entered)" in v or "as recorded)" in v)]


def test_rule_source_follows_export_language():
    key = "indent_safe_divisor"
    default = {lang: i18n.t_in(lang, f"analysis.ruledata.{key}.source") for lang in i18n.LANGUAGES}
    for typed in default.values():                    # 別の言語の既定の文を手で打った・その言語で保存した
        r = _with_source(typed)[key]
        for lang in i18n.LANGUAGES:
            assert analysis.rule_source_text(r, lang) == default[lang]
    for lang in i18n.LANGUAGES:
        assert analysis.rule_source_text(_with_source("研究室の決まり（2026）")[key], lang) == "研究室の決まり（2026）"
        assert analysis.rule_source_text(replace(r, source=""), lang) == ""


def test_rule_source_lines_selection_and_labels():
    rules = analysis.load_rules()
    want = [f"{r.label}: {r.source}" for r in rules.values() if r.source and not r.provisional]
    assert want and analysis.rule_source_lines(rules, "ja") == want       # 既定のきまりは前の backend._rule_sources と同じ行
    english = analysis.rule_source_lines(rules, "en")                     # 画面が日本語でも、名前も出典も指定の言語
    assert len(english) == len(want) and not any(has_japanese(x) or has_fullwidth_punct(x) for x in english), english
    key = "indent_safe_divisor"
    typed = _with_source(i18n.t_in("en", f"analysis.ruledata.{key}.source"))
    line = f"{rules[key].label}: {i18n.t_in('ja', f'analysis.ruledata.{key}.source')}"
    assert line in analysis.rule_source_lines(typed, "ja")


def test_exported_references_follow_ui_language(backend_with_result):
    """画面から書き出すと、見出し・何に使ったか・きまりの行が今の言語。手で打った英語の既定の出典も日本語の一覧では日本語。"""
    b = backend_with_result
    b.select("result", b.results.ids()[0], "single")
    r = b._results[b._sel_ids()[-1]]
    key = "indent_plastic_factor"
    en_src, ja_src = (i18n.t_in(lang, f"analysis.ruledata.{key}.source") for lang in ("en", "ja"))
    assert b.analysis.setRule(key, "4", en_src) == ""
    path = Path(r.path) / "references.txt"
    assert b.exportReferences() == ""
    text = path.read_text(encoding="utf-8")
    assert text.startswith("引用文献") and ja_src in text and en_src not in text
    i18n.set_language("en")
    try:
        assert b.exportReferences() == ""
        text = path.read_text(encoding="utf-8")
        assert text.startswith("References") and en_src in text
        assert not has_japanese(text) and not has_fullwidth_punct(text), text
        assert b._references_for(r)[0].lang == "en"
    finally:
        i18n.set_language("ja")


# ---- ed_sources.txt ----

def test_ed_sources_txt_english(en):
    text = ed_sources_text(_inp())
    assert not has_japanese(text) and not has_fullwidth_punct(text), text
    assert "SiC\tC\tE_d = 21.0 eV\tManual entry\n" in text
    assert f"Steel\tN\tE_d = 40.0 eV\t{KONO} (host Fe value used)\n" in text
    assert "\t手入力\n" in ed_sources_text(_inp(), "ja")


def test_ed_sources_txt_modern_locator():
    inp = _inp()
    inp.layers[0].atoms[0].ed_source = OLD_LOCATOR
    for lang in i18n.LANGUAGES:
        first = ed_sources_text(inp, lang).splitlines()[0]
        assert first == f"SiC\tSi\tE_d = 40.0 eV\t{NEW_LOCATOR}"


# ---- 表示の決まりは画面と 1 つ ----

def test_display_matches_screen():
    from srim_studio.app.sourcetext import source_display
    from srim_studio.core.sources import display, display_ja
    cases = ("", None, "manual", "手入力", LEGACY, INTERIM, MIX, OLD_LOCATOR, OLD_LOCATOR + "（母相 Fe の値を流用）",
             " 自分のノート ", "Zinkle 1997 Table 3")
    for lang in i18n.LANGUAGES:
        i18n.set_language(lang)
        for s in cases:
            assert source_display(s) == display(s, lang), (lang, s)
            assert display(s, "ja") == display_ja(s), (lang, s)
    assert display(MIX, "ja") == MIX and display(INTERIM, "ja") == LEGACY and display("manual", "ja") == "手入力"
    assert display(" 自分のノート ", "en") == " 自分のノート "


# ---- methods.txt は言語に依らない ----

def test_methods_and_bib_same_in_both_languages(tmp_path, db):
    from srim_studio.core.references import methods_sentence
    got = {}
    for lang in i18n.LANGUAGES:
        d = tmp_path / lang
        d.mkdir()
        refs = write_references(d, _inp(), RULES, CREDIT, db=db, lang=lang)
        got[lang] = (methods_sentence(refs), (d / "references.bib").read_bytes())
    assert got["ja"] == got["en"]


def test_refs_catalog_is_used():
    keys = {k for k in i18n.catalog("ja") if k.startswith("refs.")}
    src = (Path(__file__).parent.parent / "srim_studio" / "core" / "references.py").read_text(encoding="utf-8")
    assert keys and not [k for k in keys if json.dumps(k) not in src]


# ---- 同梱の出典の表示（sources.display）と、同梱の例題の写し ----

def test_display_all_bundled_labels_english():
    """同梱の全ラベルが、日本語でない表示でかな・漢字・全角の記号を含まない（訳さない書誌の著者 芝 清之 を除く）。日本語の表示は変わらない。"""
    from srim_studio.core.references import default_db, label_index
    from srim_studio.core.sources import display
    labels = list(label_index(*default_db()))
    shown = {s: display(s, "en") for s in labels}
    assert len(labels) > 300 and sum(shown[s] != s for s in labels) == 20      # SRIM 使用例の標的の呼び名だけ
    assert not [v for v in shown.values() if (has_japanese(v) or has_fullwidth_punct(v)) and "芝 清之" not in v]
    assert all(display(s, "ja") == s for s in labels)
    assert display("Fujii 2010 Sec2 (pure Fe（試料は A533B 鋼）)" + "（母相 Fe の値を流用）", "en") == \
        "Fujii 2010 Sec2 (pure Fe (sample: A533B steel)) (host Fe value used)"
    assert display("自分のノート（試料は A 鋼）・B", "en") == "自分のノート（試料は A 鋼）・B"          # 利用者が打った出典はそのまま


def test_references_txt_in_matches_written_english(db):
    """日本語で書いた本文を直したものと、はじめから英語で書いたものが同じ（出典の文字列が英語の入力で）。"""
    ja, en = (references_txt(collect(_inp(), *db, rule_sources=["Edge: Someone 2020"], credit=CREDIT, lang=lang))
              for lang in ("ja", "en"))
    from srim_studio.core.references import references_txt_in
    got, want = references_txt_in(ja, "en").splitlines(), en.splitlines()
    assert len(got) == len(want)
    diff = [(g, w) for g, w in zip(got, want) if g != w]
    assert len(diff) == 1 and diff[0][0].startswith("- E_d: Fe")      # 特定できない値の行だけは触らない
    assert references_txt_in(ja, "ja") == ja


def test_regions_sheet_rule_source_in_export_language(backend_with_result):
    """Excel の 4 枚目のきまりの出典：手で打った英語の既定の文は、日本語では日本語の既定の文で出る（m1 の残り）。"""
    b = backend_with_result
    b.select("result", b.results.ids()[0], "single")
    key = "indent_plastic_factor"
    en_src, ja_src = (i18n.t_in(lang, f"analysis.ruledata.{key}.source") for lang in ("en", "ja"))
    assert b.analysis.setRule(key, "4", en_src) == ""
    got = [r[3] for r in b.analysis._regions_sheet()["rules"]]
    assert ja_src in got and en_src not in got
    assert b.analysis.setRule(key, "4", "研究室の決まり") == ""
    assert "研究室の決まり" in [r[3] for r in b.analysis._regions_sheet()["rules"]]


# ---- ディグレーダーの結果の書き出し ----

EXAMPLE_B = Path(__file__).resolve().parents[1] / "srim_studio" / "tutorial" / "examples" / "B_he3000_kasada18_f82h"


@pytest.fixture
def degrader_result(backend, tmp_path, qtbot):
    """同梱の例題 B の合成した結果（recipe.json の試料に箔は入っていない）を、結果のフォルダとして読ませたところ。"""
    import shutil
    shutil.copytree(EXAMPLE_B / "combined", tmp_path / "out" / "20261212_F82H_He_3MeV")
    with qtbot.waitSignal(backend.resultsRefreshed, timeout=10_000):
        backend.refreshResults()
    backend.select("result", backend.results.ids()[0], "single")
    return backend


def test_export_references_of_degrader_result_keeps_foil_sources(degrader_result):
    """「引用文献を書き出す」で、箔と遮蔽の材料の出典（Al・Ta）が消えない。英語でも同じ文献・同じ番号。"""
    b = degrader_result
    r = b._results[b._sel_ids()[-1]]
    path = Path(r.path) / "references.txt"
    before = path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    assert "密度: Al foil、密度: Ta foil" in before
    assert b.exportReferences() == ""
    assert path.read_text(encoding="utf-8") == before
    assert "Particle Data Group" in (Path(r.path) / "references.bib").read_text(encoding="utf-8")
    i18n.set_language("en")
    try:
        assert b.exportReferences() == ""
    finally:
        i18n.set_language("ja")
    text = path.read_text(encoding="utf-8")
    assert "Density: Al foil, Density: Ta foil" in text and "E_d: Al (Al foil), E_d: Ta (Ta foil)" in text
    assert [x for x in text.splitlines() if x[:1] == "["] == [x for x in before.splitlines() if x[:1] == "["]


def test_export_references_keeps_the_file_when_foils_cannot_be_rebuilt(degrader_result):
    b = degrader_result
    r = b._results[b._sel_ids()[-1]]
    recipe = Path(r.path) / "recipe.json"
    d = json.loads(recipe.read_text(encoding="utf-8"))
    for e in d["degrader"]["degrader"]["entries"]:
        e["material"] = None
    recipe.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    before = [(Path(r.path) / n).read_bytes() for n in ("references.txt", "references.bib")]
    assert "引用文献を書き出せませんでした" in b.exportReferences()
    assert [(Path(r.path) / n).read_bytes() for n in ("references.txt", "references.bib")] == before


# ---- recipe.json が読めない結果（同期の途中など。一覧に出た後に壊れた・消えた） ----

def _files(r):
    return [(Path(r.path) / n).read_bytes() for n in ("references.txt", "references.bib")]


def _break_recipe(r, how):
    p = Path(r.path) / "recipe.json"
    if how == "missing":
        p.unlink()
    else:
        p.write_bytes(p.read_bytes()[:200] if how == "truncated" else b"[]")


@pytest.mark.parametrize("how", ["truncated", "missing", "not_a_dict"])
def test_export_references_refused_when_recipe_unreadable(degrader_result, how):
    """箔のある結果かどうか分からないので、試料だけの一覧で上書きしない。Excel の 3 枚目は計算時の一覧。"""
    b = degrader_result
    r = b._results[b._sel_ids()[-1]]
    before = _files(r)
    _break_recipe(r, how)
    assert "引用文献を書き出せませんでした" in b.exportReferences()
    assert _files(r) == before
    refs, text = b._references_for(r)
    assert refs is None and text == before[0].decode("utf-8").replace("\r\n", "\n") and "Al foil" in text


@pytest.mark.parametrize("legacy", [False, True])
def test_export_references_without_degrader(backend_with_result, legacy):
    """ふつうの結果は今までどおり書き直す。旧い形の結果には recipe.json が無いので、無くても書き直す。"""
    b = backend_with_result
    b.select("result", b.results.ids()[0], "single")
    r = b._results[b._sel_ids()[-1]]
    recipe = Path(r.path) / "recipe.json"
    if legacy:
        recipe.unlink(missing_ok=True)
        r.legacy = True
    else:
        assert not r.legacy and "degrader" not in json.loads(recipe.read_text(encoding="utf-8"))
    assert b.exportReferences() == ""
    assert (Path(r.path) / "references.txt").read_text(encoding="utf-8").startswith("引用文献")
    assert b._references_for(r)[0] is not None


@pytest.mark.parametrize("how", ["intact", "truncated", "missing"])
def test_duty_survives_unreadable_recipe(degrader_result, how):
    """一覧に出た後で recipe.json が読めなくなっても、ビームが当たる時間の割合（5/6）を 1 にしない：
    画面の時間と dpa 速度、時間から決める Φ（保存される）、Excel の入力と計画の表。"""
    b = degrader_result
    a, r = b.analysis, b._results[b._sel_ids()[-1]]
    for key, v in (("current_uA", "1"), ("charge", "2"), ("area_cm2", "1")):
        assert a.setPlan(key, v) == ""
    if how != "intact":
        _break_recipe(r, how)
    flux = 1e-6 / (2 * 1.602176634e-19)
    assert a.setPhi("1e16") == ""
    want = pytest.approx(1e16 / (flux * 5 / 6), rel=1e-6)
    assert a.planOut["duty"] == pytest.approx(5 / 6) and a.planOut["timeS"] == want
    book = a._workbook_data()
    assert book.inputs.duty == pytest.approx(5 / 6)
    assert dict((k, v) for k, v, _ in book.regions_sheet["plan"])["Irradiation time"] == want
    assert a.setPlanMode("time") == "" and a.setPlan("time_s", "3600") == ""
    assert b.ws.analyses[r.id]["phi"] == pytest.approx(flux * 5 / 6 * 3600, rel=1e-2)
