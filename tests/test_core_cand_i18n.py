"""候補の札・ⓘ の札・おすすめ度・確度・分類・おすすめの理由・材料とライブラリの案内とエラー・注意書きが辞書を通る。

保存する出典の文字列（_source_label・cite_param）と材料のメモの「要入力: …」は言語に依存しない（設計書 §6.8 の最後）。
"""
from dataclasses import replace
from pathlib import Path

import pytest

from srim_studio import i18n
from srim_studio.core import candinfo, cautions, grades
from srim_studio.core.ed.model import load_db
from srim_studio.core.ed.recommend import classify, recommend
from srim_studio.core.ed.srim_usage import load_srim_usage, paper_values_text
from srim_studio.core.elements import SYMBOLS, Element, parse_formula
from srim_studio.core.library import LibraryContext, load_library, resolve_all, to_material
from srim_studio.core.materials import _source_label, material_from_formula
from srim_studio.core.messages import coded_n, render
from srim_studio.core.params.model import load_params
from srim_studio.core.params.recommend import cite_param, method_label, recommend_param

from i18n_residue_scan import has_japanese

NO_CACHE = Path("nonexistent-citation-cache.json")


@pytest.fixture(scope="module")
def db():
    """日本語のときに読み込んだ文献データ（おすすめ度の理由は読み込んだ時に作る。言語を変えた後も今の言語で出ること）。"""
    i18n.set_language("ja")
    recs, srcs = load_db(cache_path=NO_CACHE)
    precs, psrcs = load_params(cache_path=NO_CACHE)
    return recs, srcs, precs, psrcs, load_srim_usage()


@pytest.fixture(scope="module")
def atomdata(request):
    from srim_studio.core.elements import load_atomdata
    mini = load_atomdata(Path(__file__).parent / "fixtures" / "ATOMDATA_mini")
    p = next(iter(mini.values()))
    out = dict(mini)
    for i, s in enumerate(sorted(SYMBOLS)):
        out.setdefault(s, Element(i + 1, s, s, p.mai_mass, p.natural_weight, p.density, p.heat_subl))
    return out


GRADES_EN = ["Highly recommended", "Recommended", "Usable", "Via citation", "Reference only", "Not recommended"]
GRADES_JA = ["とてもおすすめ", "おすすめ", "使える", "引用経由", "参考", "おすすめしない"]


def test_grade_labels_english(en):
    assert [grades.label(g) for g in "SABCDF"] == GRADES_EN
    assert grades.label("") == "" and grades.label("Z") == ""


def test_grade_labels_japanese_unchanged():
    assert [grades.label(g) for g in "SABCDF"] == GRADES_JA


def test_grade_criteria_and_badge_english(en):
    crit = grades.criteria()
    assert [g for g, _ in crit] == list("SABCDF") and not any(has_japanese(t) for _, t in crit)
    assert grades.grade_badge("A", "x") == "Recommendation grade A (Recommended). x"


def test_verification_labels_english(en):
    assert [candinfo.verification_label(v) for v in "ABC"] == [
        "Checked in the original", "Checked via a reliable citation", "Search excerpt only (original not checked)"]
    assert candinfo.verification_label("") == "Not recorded"


def test_tables_follow_language_after_import():
    """モジュールの表は import 時の言語で固まらない（Review Focus 2）。"""
    from srim_studio.core.ed.recommend import trace_tag
    i18n.set_language("en")
    try:
        assert grades.label("S") == "Highly recommended"
        assert candinfo.kind_label("experiment") == "Experimental" and method_label("handbook") == "Handbook"
        assert trace_tag() == "Host value used"
        assert classify(parse_formula("SiO2")).label == "Compound (oxide)"
    finally:
        i18n.set_language("ja")
    assert grades.label("S") == "とてもおすすめ" and classify(parse_formula("SiO2")).label == "化合物（酸化物）"


def test_classify_english(en):
    assert [classify(parse_formula(f)).label for f in ("W", "Fe9Cr1", "SiO2", "Si3N4")] == [
        "Pure element", "Alloy", "Compound (oxide)", "Compound (nitride)"]


def test_fc_caution_english_matches_paper_text(en):
    s = cautions.fc_mode_text()
    assert "K-P quick" in s and "Stoller et al. 2013" in s and not has_japanese(s)
    d = cautions.dpa_caution(2)
    assert "Agarwal et al. 2021" in d and "Lin et al. 2023" in d and "overestimat" in d and not has_japanese(d)
    assert cautions.dpa_caution(1) == ""
    # 論文用の英文と Excel 用の日本語の文は画面の言語に関係なく同じ
    assert cautions.dpa_caution_en(2) == cautions.FC_DPA_EN
    assert cautions.dpa_caution_ja(2).startswith("この dpa は Full cascade の VACANCY.txt の空孔数から")


def test_ed_spread_english(db, en):
    recs, srcs, *_ = db
    w = cautions.ed_spread("W", recs, srcs)
    assert "from 51 to 95.9 eV" in w and "Nordlund et al. 2018" in w and "Maury et al. 1978" in w and "42–44 eV" in w
    assert not has_japanese(w) and w.endswith("state the value you used and its source.")
    assert "ASTM International 1994" in cautions.ed_spread("Fe", recs, srcs)
    assert cautions.ed_spread("O", recs, srcs) == ""


def test_trace_host_reason_english(db, en):
    recs, srcs, *_ = db
    comp = parse_formula("Fe99.5Cr0.5")
    out = {r.element: r for r in recommend(comp, [r for r in recs if r.element != "Cr"], srcs, "auto")}
    cr = out["Cr"]
    assert cr.tier == "trace_host"
    assert cr.reason.startswith("Trace elements: host value used") and "the host Fe value" in cr.reason
    assert not has_japanese(cr.reason)
    tags = candinfo.ed_tags(cr.record, srcs.get(cr.record.source_id))
    assert any(t["text"] == "Host value used" for t in tags)
    info = candinfo.ed_info(cr.record, srcs.get(cr.record.source_id))
    assert [r["label"] for r in info["rows"][:3]] == ["Value", "Rule", "Taken from"]
    assert not has_japanese(grades.reason_text(cr.record.grade_reason))
    # 保存する出典の印は言語に依らない
    assert _source_label(cr.record, srcs).endswith("（母相 Fe の値を流用）")


def test_grade_reasons_follow_language(db):
    """ja で読み込んだ記録の理由も、表示の時の言語で出る。"""
    recs, _, precs, *_ = db
    derived = next(r for r in precs if r.method == "derived" and not r.grade_override and not r.needs_check)
    assert grades.reason_text(derived.grade_reason) == "文献の数値から換算した値"
    i18n.set_language("en")
    try:
        assert grades.reason_text(derived.grade_reason) == "Derived from published values"
        texts = [grades.reason_text(r.grade_reason) for r in [*recs, *precs]]
        bad = [t for t, r in zip(texts, [*recs, *precs]) if has_japanese(t.replace(r.needs_check, "").replace(r.grade_override_reason, ""))]
        assert not bad, bad[:5]
    finally:
        i18n.set_language("ja")


def _core_parts(tags, info):
    """core/ が作る札・ⓘ の文（データの文：相の名前・注記・要確認の理由・方法の細目・論文の場所などは除く）。"""
    out = [t["text"] for t in tags if t["kind"] not in ("phase",)]
    out += [t["tip"] for t in tags if t["kind"] in ("temperature", "srim", "cite")]
    out += [r["label"] for r in info["rows"]] + [info["gradeName"], info.get("gradeNote", "")]
    if info["citation"] and "not found" in info["citation"].lower():
        out.append(info["citation"])
    return out


def test_candidate_cards_english_over_whole_db(db, en):
    recs, srcs, precs, psrcs, usages = db
    parts = []
    for r in recs:
        src = srcs.get(r.source_id)
        parts += _core_parts(candinfo.ed_tags(r, src), candinfo.ed_info(r, src, via_src=srcs.get(r.via_source_id)))
        parts.append(candinfo.orientation_text(r.orientation, r.note, r.method_detail))
    for r in precs:
        src = psrcs.get(r.source_id)
        parts += _core_parts(candinfo.param_tags(r, src), candinfo.param_info(r, src))
    for u in usages:
        parts += [t["text"] for t in candinfo.usage_ref_tags(srcs.get(u.source_id))]
    for a in ("lattice", "surface"):
        for loc in ("", "Data/ATOMDATA"):
            info = candinfo.srim_default_binding_info(a, "Si", 3.0, loc, None)
            parts += [r["label"] for r in info["rows"]] + [r["text"] for r in info["rows"][1:]] + [info["gradeNote"], info["citation"]]
    bad = sorted({p for p in parts if has_japanese(p)})
    assert not bad, bad[:20]


def test_orientation_and_temperature_english(en):
    assert candinfo.orientation_text("resolved", "") == "Direction-resolved (see the original for the direction)"
    assert candinfo.orientation_text("resolved", "[A] phase alpha; direction [11-20] (minimum)") == "[11-20] (direction of the minimum)"
    assert candinfo.orientation_text("resolved", "[A] direction normal to (111), sense 1") == "Normal to the (111) plane"
    assert candinfo.orientation_text("averaged", "[A] averaged (20 directions)") == "Orientation-averaged (20 directions)"
    assert candinfo.orientation_text("averaged", "[A] averaged (1 directions)") == "Orientation-averaged (1 direction)"
    assert candinfo.orientation_text("minimum", "", "146 directions") == "Minimum (of 146 directions)"
    assert candinfo.orientation_text("unknown") == "Orientation unknown"
    assert candinfo.kelvin_tag(None) == "Temperature unknown" and candinfo.kelvin_tag(293.15) == "293 K"
    assert candinfo.kelvin_card(293.15, "20 °C") == "293.15 K (original: 20 °C)"
    assert candinfo.detail_tags("ML-potential MD: GAP") == ["MD (machine-learning potential)"]
    assert candinfo.detail_tags("single-crystal electron irradiation, resistivity") == ["Electron irradiation", "Resistivity"]
    assert candinfo.detail_tags("AIMD: DFT-LDA") == ["AIMD"]


def test_recommendation_reasons_english(db, en):
    recs, srcs, precs, psrcs, usages = db
    for f in ("W", "SiO2", "Al2O3", "SiC", "Y3Al5O12", "MgF2", "Fe9Cr1", "Xe"):
        for pol in ("auto", "element_only"):
            for x in recommend(parse_formula(f), recs, srcs, pol, usages):
                assert not has_japanese(_strip_data(x.reason, usages)), (f, x.reason)
    r = next(x for x in recommend(parse_formula("Xe"), recs, srcs, "auto") if x.element == "Xe")
    assert r.reason.startswith("No registered value. Enter it by hand") or r.record is not None
    _, why = recommend_param("density", formula="Zz", records=precs, sources=psrcs)
    assert why == "No registered value. Enter it by hand (no source)"
    rec, why = recommend_param("e_surface", element="W", records=precs, sources=psrcs)
    assert rec is not None and "recommendation grade" in why and not has_japanese(why.replace(rec.phase_ja or "", ""))


def _strip_data(text: str, usages) -> str:
    """データの文（4 冊目）を除く：SRIM 使用例の status の語（記載なし・帰属不明…）と、保存する出典の決まり文句。"""
    import i18n_later
    for u in usages:
        for v in u.status.values():
            text = text.replace(str(v), "")
    for e in i18n_later.LATER["keep"]:
        text = e.sub("", text)
    return text


def test_srim_usage_texts_english(db, en):
    *_, usages = db
    assert usages
    for u in usages:
        t = paper_values_text(u)
        assert t.startswith("Values in the paper: ")
        for w in ("記載なし", "未確認"):           # data の status の語（4 冊目）は除く
            t = t.replace(w, "")
        assert not has_japanese(t.replace("".join(str(v) for v in u.status.values()), "")), t


def test_saved_source_strings_unchanged_in_english(db, atomdata):
    """保存する出典の文字列と、ライブラリから写した材料の値・出典は言語に依存しない（設計書 §6.8 の最後）。
    名前とメモは足した時の言語（§6.6。tests/test_libdata_i18n.py）。"""
    recs, srcs, precs, psrcs, usages = db
    cats, entries = load_library()

    def snapshot():
        labels = [_source_label(r, srcs) for r in recs] + [cite_param(r, psrcs) for r in precs]
        ctx = LibraryContext(recs, srcs, precs, psrcs, usages, "element_only", 0.5)
        mats = []
        for r in resolve_all(entries, ctx, cats):
            try:
                mats.append(to_material(r, atomdata).to_dict())
            except ValueError:
                mats.append(None)
        for f, rho in (("SiO2", None), ("Al2O3", None), ("SiC", None), ("W", None), ("Fe98Cr1Mn1", 7.8), ("Fe99.5Cr0.5", 7.8)):
            mats.append(material_from_formula(f, f, rho, atomdata, recs, srcs, "auto", precs, psrcs, usages).to_dict())
        return labels, mats

    ja = snapshot()
    i18n.set_language("en")
    try:
        en_ = snapshot()
    finally:
        i18n.set_language("ja")
    lib_n = len(entries)      # 後ろの 6 件（化学式から作る材料）は丸ごと同じ
    for a, b in zip(ja[1][:lib_n], en_[1][:lib_n]):
        assert (a is None) == (b is None)
        if a is not None:
            assert {k: v for k, v in a.items() if k not in ("name", "note")} == {k: v for k, v in b.items() if k not in ("name", "note")}
    assert en_[0] == ja[0] and en_[1][lib_n:] == ja[1][lib_n:]
    assert any(m and "要入力: " in m["note"] for m in ja[1])      # 日本語の要入力の材料のメモは旧い版と同じ決まり文句


def test_library_texts_english(db, atomdata, en):
    recs, srcs, precs, psrcs, usages = db
    cats, entries = load_library()
    ctx = LibraryContext(recs, srcs, precs, psrcs, usages, "element_only", 0.5)
    rs = resolve_all(entries, ctx, cats)
    need = [r for r in rs if r["missing"]]
    assert need and all(not has_japanese(m) for r in need for m in r["missing"])
    for r in rs:
        for a in r["atoms"]:
            for k in ("lattice", "surface"):
                assert not has_japanese(_strip_data(a[k]["reason"], usages)), a[k]["reason"]
            assert not has_japanese(_strip_data(a["ed"]["reason"], usages)), a["ed"]["reason"]
        comp = r["composition"]       # 組成の出典の頭（core の語）。続きの文献名・論文の場所はデータ
        if comp.get("kind") == "formula":
            assert comp["source"] == "Chemical formula"
        elif comp.get("kind") == "nominal" and comp["status"] == "ok":
            assert comp["source"].startswith(("Nominal composition", "Analysed composition")), comp["source"]
    no_comp = next((r for r in rs if not r["atoms"]), None)
    if no_comp is not None:
        with pytest.raises(ValueError) as e:
            to_material(no_comp, atomdata)
        assert "Input required" in str(e.value) and "composition" in str(e.value)


def test_material_errors_english(db, atomdata, en):
    recs, srcs, precs, psrcs, usages = db
    with pytest.raises(ValueError) as e:
        material_from_formula("x", "Zz2", None, atomdata, recs, srcs, "auto", precs, psrcs, usages)
    assert not has_japanese(str(e.value))
    with pytest.raises(ValueError) as e:
        material_from_formula("x", "SiO2", 2.0, {}, recs, srcs, "auto", precs, psrcs, usages)
    assert str(e.value) == "Not in the SRIM atomic data: Si, O"


def test_coded_plural_renders_in_english():
    """数を数える文のコード（ja は単数・複数の区別なし、en は one/other）を English で出せる。"""
    v = coded_n("cand.orient.averaged_n", 20)
    i18n.set_language("en")
    try:
        assert render(v.coded) == "Orientation-averaged (20 directions)"
    finally:
        i18n.set_language("ja")
    assert render(v.coded) == "方位平均（20 方向）"


def test_orientation_with_semicolon_inside_parentheses():
    """3C-SiC の C の記録。括弧の中の ; で切れて「方向別（(max）」と出ていた。"""
    from srim_studio.core.candinfo import orientation_text
    text = orientation_text("resolved", "[B] phase 3C; direction (max; [111] or [-1-1-1]); direction unverified")
    assert "[111]" in text and "[-1-1-1]" in text and "max" not in text
