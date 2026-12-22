"""methods.txt は画面の言語に関係なく英語（同じバイト）。同梱のデータの出典は英語の形に直し、利用者が打った出典は変えない。"""
import json
import shutil
from dataclasses import replace

import pytest

from i18n_residue_scan import has_fullwidth_punct, has_japanese
from srim_studio import i18n
from srim_studio.core import degrader as dg
from srim_studio.core import references
from srim_studio.core.analysis import load_rules, pie_methods_text, with_overrides
from srim_studio.core.locator_alias import CAUTION_LOCATORS, legacy_label_map
from srim_studio.core.materials import PRESETS_PATH, _source_label
from srim_studio.core.outputs import ed_text, finalize_job, input_sources_text, methods_source
from srim_studio.core.params.recommend import cite_param
from srim_studio.core.references import default_db
from srim_studio.core.scheduler import Chunk, Job
from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput
from test_degrader import kasada, sample_job
from test_outputs import _merged

TRACE = "（母相 Fe の値を流用）"
OLD_SI = "Ziegler 2010 SRIM 同梱デモ Trim.d10 (Si: 15/2/4.7)"
OLD_F82H = "芝 清之 1997 4.2.1 節 密度 (p. 29)"
MIX = "混合則（vol% SiC 60・Al2O3 40・各相の密度から、気孔なし）"        # setLayerVolume が書く形
USAGE = "Fujii 2010 Sec2 (pure Fe（試料は A533B 鋼）)"


def _clean(s: str) -> bool:
    return not has_japanese(s) and not has_fullwidth_punct(s)


def test_methods_source_stock_phrases():
    assert methods_source("手入力") is None and methods_source("") is None
    assert methods_source("manual") is None and methods_source(None) is None
    assert methods_source("Konobeyev 2017 Table 4（母相 Fe の値を流用）") == "Konobeyev 2017 Table 4 (host Fe value)"
    assert methods_source("混合則（vol% SiC 60 %・Al2O3 40 %・各相の密度から、気孔なし）") == \
        "mixing rule (vol% SiC 60 %, Al2O3 40 %, from the phase densities, no porosity)"
    assert methods_source("Ziegler 2010 SRIM 同梱デモ Trim.d10 (Si: 15/2/4.7)") == "Ziegler 2010 SRIM bundled demo Trim.d10 (Si: 15/2/4.7)"
    assert methods_source("芝 清之 1997 4.2.1 節 密度 (p. 29)") == "Shiba 1997 Sec. 4.2.1, density (p. 29)"


@pytest.mark.parametrize("old, new", [
    (USAGE, "Fujii 2010 Sec2 (pure Fe (sample: A533B steel))"),
    ("Abe 2026 Sec2.4 (Fe-Cr-Al combinatorial：Fe-12Cr)", "Abe 2026 Sec2.4 (Fe-Cr-Al combinatorial: Fe-12Cr)"),
    ("Taguchi 2004 Sec2, Fig1 (SiC/SiC composite (SiC として計算))",
     "Taguchi 2004 Sec2, Fig1 (SiC/SiC composite (calculated as SiC))"),
    ("Himei 2013 Sec2, Fig1 (W（ろう付け継手の W 側）)", "Himei 2013 Sec2, Fig1 (W (W side of a brazed joint))"),
    ("Miyazawa 2014 Sec2, Fig1 (pure V (V-4Cr-4Ti ほかの模型))",
     "Miyazawa 2014 Sec2, Fig1 (pure V (model for V-4Cr-4Ti and other alloys))"),
])
def test_usage_target_names(old, new):
    assert methods_source(old) == new


def test_user_typed_source_untouched():
    assert methods_source("Smith 2020, 1×10⁸ cm⁻² (sample：A)") == "Smith 2020, 1×10⁸ cm⁻² (sample：A)"
    for s in (" 自分のノート：芝 清之・試料は A ", "芝 清之 1997 自分で測った（SiC として計算）", "Vol.1（p.7）"):
        assert methods_source(s) == s


def _all_labels() -> set[str]:
    ed, params, sources = default_db()       # SRIM 使用例の E_d（usage_ed_records）も入っている
    out = {_source_label(x, sources) for r in ed for x in (r, replace(r, host_kind="element"))}
    out |= {cite_param(r, sources) for r in params}
    out |= {MIX} | set(legacy_label_map())
    for p in json.loads(PRESETS_PATH.read_text(encoding="utf-8")):
        out |= {p["density_source"]} | {a.get(k) or "" for a in p["atoms"] for k in ("ed_source", "lattice_source", "surface_source")}
    return {s for s in out if s and not s.endswith("を流用）")}


def test_methods_source_all_bundled_labels_english():
    labels = _all_labels()
    assert len(labels) > 300 and any(has_japanese(s) for s in labels)
    bad = []
    for s in labels:
        got = methods_source(s)
        if not _clean(got) or "  " in got:
            bad.append((s, got))
        assert methods_source(s + TRACE) == methods_source(s + " (host Fe value)") == got + " (host Fe value)", s
        if _clean(s) and not any(c in s for c in CAUTION_LOCATORS):
            assert got == s                  # もともと英語の出典は 1 文字も変えない（en ダッシュ・ä も）。注意書きだけ括弧に入れる
    assert not bad


def test_cautions_in_parentheses():
    """「原典未確認」などの注意は、出典の名前の続きに見えないように括弧の中に書く。"""
    for old, new in (
            ("ASTM International 1994 original not checked", "ASTM International 1994 (original not checked)"),
            ("ASTM International 1994 原典未確認", "ASTM International 1994 (original not checked)"),
            ("Urban & Yoshida 1981 19 eV not in the abstract of the original (main text not checked)",
             "Urban & Yoshida 1981 (19 eV not in the abstract of the original; main text not checked)"),
            ("Plansee original not checked", "Plansee (original not checked)")):
        assert methods_source(old) == new, old
    got = {s: methods_source(s) for s in _all_labels() if "not checked" in s or "未確認" in s}
    assert len(got) > 30
    for s, m in got.items():
        depth, outside = 0, ""
        for ch in m:
            depth += (ch == "(") - (ch == ")")
            outside += ch if depth == 0 else ""
        assert depth == 0 and "not checked" not in outside and "not checked" in m, (s, m)
    # 注意書きの一覧に、データの注意の locator が全部ある
    ed, params, _ = default_db()
    assert {r.locator for r in [*ed, *params] if "not checked" in r.locator} == set(CAUTION_LOCATORS)


def test_library_material_names_in_english():
    """名前を変えていないライブラリの材料だけ、どの言語で足しても英語の名前。1 字でも変えた名前・自分の材料はそのまま。"""
    from srim_studio.core.library import display, english_name, load_library
    for e in load_library()[1]:
        en = display(e.id, "name", "en")
        assert en
        for lang in i18n.LANGUAGES:
            assert english_name(display(e.id, "name", lang)) == en, (e.id, lang)
    ja = display("sic-3c", "name", "ja")
    for name in (ja + " ", ja + "2", ja[1:], ja.replace("（", "("), "自分の SiC", ""):
        assert english_name(name) == name


def test_library_names_in_density_and_binding_sentences():
    from srim_studio.core.library import display
    inp = _inp()
    inp.layers[0].name = display("sic-3c", "name", "ja")
    inp.layers[1].name = display("f82h", "name", "ko")
    text = input_sources_text(inp)
    assert "Target densities: SiC (3C, high-purity CVD) 3.2 g/cm3 (set by the user); " \
           "F82H (reduced-activation ferritic steel) 7.87 g/cm3 (Shiba 1997" in text
    assert "Lattice binding energies: SiC (3C, high-purity CVD) Si 2 eV (Ziegler 2010" in text
    assert _clean(text)
    inp.layers[0].name += "・自作"
    assert display("sic-3c", "name", "ja") + "・自作 3.2 g/cm3" in input_sources_text(inp)


def test_caution_sentences_of_the_paper_text():
    def atom(sym, z, e_d, source):
        return TargetAtom(sym, z, 1.0, 0.5, e_d, 2.0, 4.7, ed_source=source)
    beam = Beam("He", 2, 4.0, 3000.0)
    fe = [atom("Fe", 26, 40.0, "ASTM International 1994 original not checked"), atom("Si", 14, 37.0, "Konobeyev 2017 Table 4")]
    assert ed_text(TrimInput(beam, [Layer("x", 1e4, 7.0, fe)], 100)) == (
        "Displacement energies of 40 eV (Fe) and 37 eV (Si) were taken from ASTM International 1994 (original not checked) "
        "for Fe and Konobeyev 2017 Table 4 for Si.")
    cu = [atom("Cu", 29, 19.0, "Urban & Yoshida 1981 19 eV not in the abstract of the original (main text not checked)")]
    assert ed_text(TrimInput(beam, [Layer("x", 1e4, 8.9, cu)], 100)) == (
        "Displacement energies of 19 eV (Cu) were taken from Urban & Yoshida 1981 "
        "(19 eV not in the abstract of the original; main text not checked).")


def test_caution_change_is_for_methods_only():
    """利用者が打った出典は変えない。保存する文字列・一覧の表示・出典の引き戻しも変わらない。"""
    from srim_studio.core.references import label_index, resolve
    from srim_studio.core.sources import display
    s = "ASTM International 1994 original not checked"
    for typed in ("My notes 2020 original not checked", s + " p. 3", "original not checked", "My notes 原典未確認"):
        assert methods_source(typed) == typed
    assert display(s, "en") == display(s, "ja") == s
    db = default_db()
    assert resolve(s, label_index(*db), db[2]) is not None


def _inp(user: bool = False) -> TrimInput:
    """手入力の密度・流用の E_d・旧い locator・混合則の密度・使用例の組を 1 つに。user は利用者が日本語で打った出典も。"""
    def atom(sym, z, m, ed_source, lattice_source=None):
        return TargetAtom(sym, z, m, 0.5, 40.0, 2.0, 4.7, ed_source=ed_source, lattice_source=lattice_source)
    layers = [
        Layer("SiC 膜", 10000.0, 3.2, [atom("Si", 14, 28.09, "Lefèvre 2009 abstract (SiC)", OLD_SI),
                                      atom("C", 6, 12.01, "手入力")], density_source="手入力"),
        Layer("F82H", 10000.0, 7.87, [atom("Fe", 26, 55.85, USAGE), atom("N", 7, 14.01, "Konobeyev 2017 Table 4" + TRACE)],
              density_source=OLD_F82H),
        Layer("mix", 10000.0, 3.5, [atom("O", 8, 16.0, "自分のノート" if user else "Konobeyev 2017 Table 4")],
              density_source=MIX)]
    return TrimInput(Beam("He", 2, 4.0, 3000.0, mass_source="手入力"), layers, 100, calc=2)


def _methods(tmp_path, name: str) -> bytes:
    src = tmp_path / name
    src.mkdir()
    jd = src / "job"
    shutil.copytree(_merged(src), jd / "merged")
    finalize_job(Job("j1", "demo", _inp()), [Chunk("j1", 1, 100, 1)], jd, {"srim-studio": "0.1.0", "srim": "2013"})
    return (jd / "methods.txt").read_bytes()


def test_methods_same_bytes_in_both_languages(tmp_path):
    got = {}
    for lang in i18n.LANGUAGES:
        i18n.set_language(lang)
        got[lang] = _methods(tmp_path, lang)
    i18n.set_language("ja")
    assert got["ja"] == got["en"]
    text = got["ja"].decode("utf-8")
    assert _clean(text.replace("SiC 膜", ""))              # 材料の名前（利用者のデータ）だけは日本語のまま
    assert "Ion mass: 4 u (set by the user)." in text
    assert "SiC 膜 3.2 g/cm3 (set by the user); F82H 7.87 g/cm3 (Shiba 1997 Sec. 4.2.1, density (p. 29)); mix 3.5 g/cm3 " \
           "(mixing rule (vol% SiC 60, Al2O3 40, from the phase densities, no porosity))." in text
    assert "SiC 膜 Si 2 eV (Ziegler 2010 SRIM bundled demo Trim.d10 (Si: 15/2/4.7))." in text
    assert "Lefèvre 2009 abstract (SiC) for Si" in text       # 同梱の出典の文字を「_」に潰さない
    assert "Fujii 2010 Sec2 (pure Fe (sample: A533B steel)) for Fe" in text
    assert "Konobeyev 2017 Table 4 (host Fe value) for N" in text


def test_japanese_source_typed_by_user_in_ed_sentence():
    assert "a user-specified source for O" in ed_text(_inp(user=True))     # E_d の 1 文は今までどおり


def test_old_and_current_locator_are_one_citation():
    a = _inp()
    a.layers[1].atoms[0].ed_source = "ASTM International 1994 原典未確認"
    a.layers[1].atoms[1].ed_source = "ASTM International 1994 original not checked"
    assert "ASTM International 1994 (original not checked) for Fe and N" in ed_text(a)


def test_unreadable_database_keeps_methods(monkeypatch):
    """同梱のデータが読めなくても methods.txt の文は作れる（結果を失わない）。"""
    from srim_studio.core import locator_alias, sources

    def broken():
        raise OSError("x")
    for f in (locator_alias.legacy_label_map, sources._bundled_labels):
        f.cache_clear()
    with monkeypatch.context() as mp:
        mp.setattr(references, "default_db", broken)
        assert input_sources_text(_inp()) and ed_text(_inp())
        assert methods_source(USAGE) == USAGE
    assert methods_source(USAGE) != USAGE


def test_pie_methods_sources_english_in_both_languages():
    got = {}
    for lang in i18n.LANGUAGES:
        i18n.set_language(lang)
        rules = load_rules()
        none = {**rules, "indent_plastic_factor": replace(rules["indent_plastic_factor"], source="")}
        mine = with_overrides(rules, {"indent_plastic_factor": {"value": 4, "source": "研究室の決まり"}})
        typed = with_overrides(rules, {"indent_plastic_factor": {"value": 4, "source": ""},
                                       "indent_strict_factor": {"value": 9, "source": ""}})
        got[lang] = [pie_methods_text(2.0, r) for r in (rules, none, mine, typed)]
    i18n.set_language("ja")
    assert got["ja"] == got["en"]
    default, none, mine, typed = got["ja"]
    assert _clean(default) and _clean(none) and _clean(typed)
    # 論文に貼る文：こちらの確度の印と "our"（論文の著者を指してしまう）は書かない
    assert "Kiener et al. 2012, J. Mater. Res. 27, 2724 / Kareer et al. 2018, J. Nucl. Mater. 498, 274\n" in default
    assert "Geng et al. 2024, J. Nucl. Mater. 593, 155013 (the plastic zone" in default
    assert "The factor 8.4 is a conversion made in SRIM Studio, rounding 3/tan 19.7° ≈ 8.38" in default
    assert "verification" not in default and " our " not in default
    assert "- h ≤ t/5: no source (provisional default)\n" in none
    assert "- h ≤ t/4: entered by the user, no source given\n" in typed          # 利用者の値は「既定」と書かない
    assert typed.endswith("- h ≤ t/9: entered by the user, no source given") and "default" not in typed
    assert "stays within the damaged layer (value entered by the user, no source given)." in typed
    assert "assumes a plastic zone of 9h (value entered by the user, no source given)." in typed and "provisional" not in typed
    assert "stays within the damaged layer (provisional value without a source)." in none
    assert "- h ≤ t/4: 研究室の決まり\n" in mine                              # 利用者が入れた出典はそのまま


def test_degrader_methods_english():
    plan = dg.plan_jobs(kasada(100.0), sample_job())
    lay = plan.sample.layers[0]
    lay.density_source = OLD_F82H
    lay.atoms[0].lattice_source, lay.atoms[0].ed_source = OLD_SI, USAGE
    lay.atoms[1].ed_source = "Konobeyev 2017 Table 4" + TRACE
    got = {}
    for lang in i18n.LANGUAGES:
        i18n.set_language(lang)
        got[lang] = dg.methods_text(plan, 1000, "t")
    i18n.set_language("ja")
    assert got["ja"] == got["en"] and _clean(got["ja"])
    assert "Shiba 1997 Sec. 4.2.1, density (p. 29)" in got["ja"] and "(host Fe value)" in got["ja"]


# ---- 材料の名前：ライブラリの材料は英語の名前、利用者の名前は付けたとおり（ascii_name に通さない）----

def _lib(entry_id: str, lang: str) -> str:
    from srim_studio.core.library import display
    return display(entry_id, "name", lang)


def _two_si_layers(a: str, b: str) -> TrimInput:
    def si(e_d):
        return [TargetAtom("Si", 14, 28.09, 1.0, e_d, 2.0, 4.7, ed_source="Konobeyev 2017 Table 4")]
    return TrimInput(Beam("He", 2, 4.0, 3000.0), [Layer(a, 1e4, 2.65, si(37.0)), Layer(b, 1e4, 3.2, si(35.0))], 100)


def test_ed_sentence_names_the_library_layers_in_english():
    want = ("Displacement energies of 37 eV (Si in SiO2 (α-quartz)) and 35 eV (Si in SiC (3C, high-purity CVD)) "
            "were taken from Konobeyev 2017 Table 4.")
    for lang in i18n.LANGUAGES:
        assert ed_text(_two_si_layers(_lib("sio2-quartz", lang), _lib("sic-3c", lang))) == want, lang


def test_ed_sentence_keeps_names_given_by_the_user():
    for mine in (_lib("sic-3c", "ja") + "2", "自作の膜 β", "내 시료", "film α"):
        assert f"35 eV (Si in {mine})" in ed_text(_two_si_layers("SiO2", mine))
    assert "35 eV (Si in layer2)" in ed_text(_two_si_layers("SiO2", ""))


def _library_wheel(names: tuple[str, str, str], label: str = ""):
    d = kasada(100.0)
    d.entries[1].material.name, d.entries[2].material.name, d.entries[-1].material.name = names
    d.entries[2].label = label
    return dg.plan_jobs(d, sample_job())


def test_wheel_description_names_library_foils_in_english():
    got = {}
    for lang in i18n.LANGUAGES:
        plan = _library_wheel(tuple(_lib(i, lang) for i in ("al", "ti", "ta")))
        got[lang] = [dg.methods_text(plan, 1000, "t"), *(dg.type_methods_text(plan, t, 1000, "t") for t in plan.types)]
    assert got["ja"] == got["en"] == got["ko"] == got["zh"]
    whole = got["ja"][0]
    assert "4 x Al (aluminium) 5 um foil, 4 x Ti (α-titanium) 5.5 um foil" in whole
    assert "3 x Ta (tantalum) 100 um shield" in whole
    assert "Al (aluminium) 5 um 4/15; Ti (α-titanium) 5.5 um 4/15" in whole
    assert "Slot type 'Ti (α-titanium) 5.5 um' of an 18-slot" in got["ja"][3]
    assert "Slot type 'open' of" in got["ja"][1]
    assert not any("_" in t for t in got["ja"])


def test_wheel_description_keeps_user_names():
    plan = _library_wheel(("自作の箔 α", _lib("ti", "ja") + "2", "遮蔽の板"), label="薄い箔")
    text = dg.methods_text(plan, 1000, "t")
    assert f"4 x 自作の箔 α 5 um foil, 4 x {_lib('ti', 'ja')}2 5.5 um foil" in text and "3 x 遮蔽の板 100 um shield" in text
    assert "自作の箔 α 5 um 4/15; 薄い箔 4/15" in text
    assert "Slot type '薄い箔' of" in dg.type_methods_text(plan, plan.types[2], 1000, "t")


def test_raw_foil_job_names_the_library_foil_in_english(tmp_path):
    """箔つきの TRIM のジョブ（raw フォルダ）の methods.txt も同じ。層の名前「…… foil」はアプリが付けた物。"""
    got = {}
    for lang in i18n.LANGUAGES:
        plan = _library_wheel(tuple(_lib(i, lang) for i in ("al", "ti", "ta")))
        job = plan.types[2].stack
        src = tmp_path / lang
        src.mkdir()
        shutil.copytree(_merged(src), src / "job" / "merged")
        before = json.dumps([ly.name for ly in job.inp.layers])
        finalize_job(job, [Chunk(job.id, 1, 100, 1)], src / "job", {"srim-studio": "t"})
        assert json.dumps([ly.name for ly in job.inp.layers]) == before
        got[lang] = (src / "job" / "methods.txt").read_text(encoding="utf-8")
    assert got["ja"] == got["en"] == got["ko"] == got["zh"]
    assert "Target densities: Ti (α-titanium) foil 2.7 g/cm3" in got["ja"]


def test_trim_in_and_job_names_do_not_use_the_english_name():
    """SRIM が読む TRIM.IN とジョブの名前は、これまでどおり材料の名前から作る（英語の名前に替えない）。"""
    from srim_studio.core.trimin import write_trim_in
    plan = _library_wheel(tuple(_lib(i, "ja") for i in ("al", "ti", "ta")))
    t = plan.types[2]
    trim = write_trim_in(t.stack.inp)
    assert trim.isascii() and '"Ti_-_ foil"' in trim and "titanium" not in trim
    assert t.stack.name.endswith("_deg_foil2_Ti_-_5.5um")
