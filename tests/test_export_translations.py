"""書き出し（Excel・references.txt・ed_sources.txt）の韓国語・中国語。英語と同じことを、言語を変えて見る。"""
import re
import unicodedata

import pytest

import test_xlsx_i18n as X
from srim_studio import i18n
from srim_studio.core import xlsx_export
from srim_studio.core.outputs import ed_sources_text
from srim_studio.core.references import collect, references_txt, references_txt_in
from srim_studio.core.sources import display
from test_app_analysis import a, backend_with_result  # noqa: F401
from test_references_i18n import CREDIT, KONO, LEGACY, MIX, _inp, bundled_db

LANGS = [lang for lang in i18n.LANGUAGES if lang not in ("ja", "en")]
KANA = re.compile(r"[぀-ヿ「」]")
pytestmark = pytest.mark.parametrize("lang", LANGS)


@pytest.fixture(scope="module")
def db():
    return bundled_db()


def _leftover(text: str, lang: str) -> bool:
    """日本語の残り。韓国語は漢字も、中国語は簡体字の表（GB2312）に無い漢字も数える。"""
    han = re.findall(r"[一-鿿]", text)
    return bool(KANA.search(text)) or (bool(han) if lang == "ko" else any(not c.encode("gb2312", "ignore") for c in han))


def _width(s: str) -> int:
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


@pytest.mark.parametrize("variant", X.VARIANTS)
def test_workbook_has_no_japanese(tmp_path, lang, variant):
    d = X._dump(X._book(tmp_path, lang, variant))
    assert not [s for s in X._all_strings(d) if _leftover(s, lang)]


def test_workbook_same_formulas_and_numbers(tmp_path, lang):
    wj, wt = X._book(tmp_path / "ja", "ja"), X._book(tmp_path / lang, lang)
    ja, tr = X._dump(wj), X._dump(wt)
    raw = [xlsx_export.sheet_name("raw", x) for x in ("ja", lang)]
    assert X._formulas(tr) == {k: [v.replace(*raw) for v in vs] for k, vs in X._formulas(ja).items()}
    number = lambda v: not isinstance(v, str)  # noqa: E731
    assert X._by_column(ja, number) == X._by_column(tr, number)
    assert all(dest in wt.sheetnames for dn in wt.defined_names.values() for dest, _ in dn.destinations)
    assert set(X._at_names(wt)) == set(X._at_names(wj))


def test_language_font_only_where_needed(tmp_path, lang):
    name = {"ko": "Malgun Gothic", "zh": "Microsoft YaHei"}[lang]
    fonts = {c.font.name for ws in X._book(tmp_path / lang, lang) for row in ws.iter_rows() for c in row
             if c.data_type == "s" and _width(str(c.value)) > len(str(c.value))}
    assert fonts == {name}
    for other in ("ja", "en"):
        assert not {c.font.name for ws in X._book(tmp_path / other, other) for row in ws.iter_rows() for c in row} & {name}


def test_column_notes_fit_beside_the_table(lang):
    """D 列の注記は折り返さず、右の表（F 列）で切れる。"""
    assert not {k: n for k in [*X._keys("excel.dpa.note."), *X._keys("excel.dpa.mean_at.")]
                if (n := _width(i18n.t_in(lang, k))) > 66}


def test_split_note_keeps_words_and_numbers(lang):
    """幅で区切った行の切れ目が、英数字の語（VACANCY.txt・c/(n+c) など）の途中に来ない。"""
    for k in ("excel.dpa.formula_note", "excel.dpa.material_note", "cautions.fc_dpa"):
        text = i18n.t_in(lang, k)
        parts = xlsx_export.split_note(text)
        assert "".join(parts) == text and all(_width(p) <= xlsx_export.NOTE_WIDTH + 2 for p in parts)
        for p, q in zip(parts, parts[1:]):
            assert not (re.search(r"[\w./(+]$", p, re.A) and re.match(r"[\w./)+]", q, re.A)), (p[-12:], q[:12])


def test_dpa_note_keeps_the_numbers(lang):
    s = i18n.t_in(lang, "excel.dpa.formula_note")
    assert all(x in s for x in ("10⁸", "c/n", "c/(n+c)", "K-P", "NRT", "VACANCY.txt", "1/(Å·ion)"))


def test_references_txt(db, lang):
    kw = dict(rule_sources=["Edge: Someone 2020"], credit=CREDIT)
    ja, tr = (references_txt(collect(_inp(), *db, lang=x, **kw)) for x in ("ja", lang))
    assert not _leftover(tr, lang), tr
    assert len(tr.splitlines()) == len(ja.splitlines())
    assert [x for x in tr.splitlines() if x[:1] == "["] == [x for x in ja.splitlines() if x[:1] == "["]
    used = [x for x in tr.splitlines() if x.startswith(i18n.t_in(lang, "refs.used"))]
    assert used and all(x.startswith("    ") for x in used)          # 結果の画面は字下げで「何に使ったか」と見分ける
    diff = [(g, w) for g, w in zip(references_txt_in(ja, lang).splitlines(), tr.splitlines()) if g != w]
    assert len(diff) == 1 and diff[0][0].startswith("- E_d: Fe")     # 例題の写し：特定できない値の行だけは触らない


def test_ed_sources_txt(lang):
    text = ed_sources_text(_inp(), lang)
    assert not _leftover(text, lang), text
    assert i18n.t_in(lang, "material.source.manual") in text
    assert KONO + i18n.t_in(lang, "material.source.trace", host="Fe") in text


def test_bundled_source_labels(lang):
    from srim_studio.core.references import default_db, label_index
    shown = [display(s, lang) for s in label_index(*default_db())]
    assert not [v for v in shown if _leftover(v, lang) and "芝 清之" not in v]      # 書誌の著者名は訳さない
    assert not _leftover(display(MIX, lang), lang) and not _leftover(display(LEGACY, lang), lang)


def test_analysis_export(a, backend_with_result, tmp_path, lang):  # noqa: F811
    """分析の画面から書き出したブック（きまりの名前・出典・Full cascade の注意を含む）。"""
    next(iter(backend_with_result._results.values())).inp.calc = 2
    i18n.set_language(lang)          # 言語は起動の時に決まる：計算もこの言語で
    try:
        a.setPhi("1e16")
        d = X._exported(a, tmp_path / f"{lang}.xlsx")
    finally:
        i18n.set_language("ja")
    assert d["sheets"] == [xlsx_export.sheet_name(k, lang) for k in ("raw", "dpa", "ref", "pie")]
    texts = [re.sub("合成データの方法文|^任意 1$", "", s) for s in X._all_strings(d)]      # 試験の準備が日本語で作った文と範囲の名前
    assert not [s for s in texts if _leftover(s, lang)]


def test_example_references(tmp_path, lang):
    """例題の写しの references.txt：見出し・使った値・材料名がその言語。番号の行（書誌）は同梱のまま。"""
    from srim_studio.tutorial import sandbox
    from srim_studio.tutorial.answers import A_DIR, B_DIR
    sandbox.install_examples(tmp_path, lang)
    files = sorted(tmp_path.rglob("references.txt"))
    assert len(files) == len([*A_DIR.rglob("references.txt"), *B_DIR.rglob("references.txt")])
    bundled = {x for d in (A_DIR, B_DIR) for f in d.rglob("references.txt")
               for x in f.read_text(encoding="utf-8").splitlines() if x[:1] == "["}
    for f in files:
        lines = f.read_text(encoding="utf-8").splitlines()
        assert lines[0] == i18n.t_in(lang, "refs.heading")
        assert {x for x in lines if x[:1] == "["} <= bundled
        assert not [x for x in lines if x[:1] != "[" and _leftover(x, lang)]
