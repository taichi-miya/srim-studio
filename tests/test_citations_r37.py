"""R37：出典の書式・札（タグ）・ⓘ の中身・引用リスト（references.txt／.bib）・SRIM 使用例・おすすめ度の色の札。"""
import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

from srim_studio.core.candinfo import detail_tags, ed_info, ed_tags, orientation_text, param_info, param_tags
from srim_studio.core.citeformat import bibtex, doi_url, format_authors, format_citation, parse_journal
from srim_studio.core.ed import load_db, recommend
from srim_studio.core.ed.model import EdRecord, Source
from srim_studio.core.ed.srim_usage import (SrimUsage, composition_gap, load_srim_usage, match_usage,
                                            normalize_at_pct, usage_ed_records)
from srim_studio.core.materials import _source_label
from srim_studio.core.params import load_params
from srim_studio.core.params.recommend import cite_param
from srim_studio.core.references import (DEFAULT_SOFTWARE_CREDIT, collect, label_index, references_bib,
                                         references_txt, write_references)
from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput

NO_CACHE = Path("nonexistent")
THEME = Path(__file__).resolve().parent.parent / "srim_studio" / "qml" / "Theme" / "Theme.qml"


@pytest.fixture(scope="module")
def db():
    recs, srcs = load_db(cache_path=NO_CACHE)
    precs, psrc = load_params(cache_path=NO_CACHE)
    return recs, srcs, precs, psrc


# ---- 出典の書式 ------------------------------------------------------------------------------
def test_konobeyev_in_the_usual_format(db):
    _, srcs, _, _ = db
    assert format_citation(srcs["konobeyev2017"]) == (
        "A. Yu. Konobeyev, U. Fischer, Yu. A. Korovin, S. P. Simakov, Nucl. Energy Technol. 3 (2017) 169–175.")
    assert format_citation(srcs["ziegler2010"]) == (
        "J. F. Ziegler, M. D. Ziegler, J. P. Biersack, Nucl. Instrum. Methods Phys. Res. B 268 (2010) 1818–1823.")
    assert format_citation(srcs["zinkle1997"]) == "S. J. Zinkle, C. Kinoshita, J. Nucl. Mater. 251 (1997) 200–217."


def test_journal_variants_parse():
    assert parse_journal("J. Am. Ceram. Soc. 69, 325-332", 1986) == {
        "journal": "J. Am. Ceram. Soc.", "journal_full": "J. Am. Ceram. Soc.", "volume": "69", "year": 1986,
        "pages": "325–332"}
    assert parse_journal("Phys. Rev. 133 (1964) A595-A606")["pages"] == "A595–A606"
    assert parse_journal("Phys. Scr. T167 (2016) 014018")["volume"] == "T167"
    assert parse_journal("Sci Rep 6 (2016) 20669")["journal"] == "Sci. Rep."
    assert parse_journal("pdg.lbl.gov") is None


def test_authors():
    assert format_authors("Ingel, R. P.; Lewis, D., III") == "R. P. Ingel, D. Lewis III"
    assert format_authors("SUGIYAMA, M.; ENDO, S.") == "M. Sugiyama, S. Endo"
    assert format_authors("Particle Data Group") == "Particle Data Group"
    assert format_authors("Anthony, J. W.; Nichols, M. C. (eds.)") == "J. W. Anthony, M. C. Nichols (Eds.)"
    assert format_authors("Bouvier et al.") == "Bouvier et al."


def test_every_bundled_source_formats_and_has_bibtex(db):
    _, srcs, _, psrc = db
    for s in {**psrc, **srcs}.values():
        c = format_citation(s)
        assert c.endswith(".") and (str(s.year) in c if s.year else True) and "--" not in c, s.id
        assert s.authors.split(",")[0].split(";")[0].strip().lower()[:3] in c.lower(), s.id
        b = bibtex(s)
        assert b.startswith("@") and b.count("{") == b.count("}"), s.id
        if s.doi:
            assert "doi = {" + s.doi + "}" in b


def test_bibtex_article():
    s = Source("konobeyev2017", "Konobeyev, A. Yu.; Fischer, U.", 2017, "Evaluation of E_d",
               "Nuclear Energy and Technology 3 (2017) 169-175", "10.1016/j.nucet.2017.08.007")
    b = bibtex(s)
    assert b.splitlines()[0] == "@article{konobeyev2017,"
    assert "author = {Konobeyev, A. Yu. and Fischer, U.}" in b and "pages = {169--175}" in b
    assert "journal = {Nucl. Energy Technol.}" in b and "volume = {3}" in b
    assert doi_url("doi:10.1/x") == "https://doi.org/10.1/x" and doi_url("") == ""


# ---- 札（タグ）と方位 -------------------------------------------------------------------------
def test_orientation_text_precise():
    assert orientation_text("resolved", "[A] phase bcc; direction <110>") == "〈110〉"
    assert orientation_text("resolved", "[A] phase 3C; direction [110]") == "[110]"
    assert orientation_text("resolved", "[A] phase alpha; direction [11-20] (minimum)") == "[11-20]（最小の方向）"
    assert orientation_text("resolved", "[A] phase 3C; direction normal to (111), sense 1") == "(111) 面の法線"
    assert orientation_text("resolved", "") == "方向別（方向は原文を参照）"
    assert orientation_text("averaged", "[A] phase alpha-quartz; averaged (20 directions)") == "方位平均（20 方向）"
    assert orientation_text("averaged", "") == "方位平均"
    assert orientation_text("minimum", "[B] phase 4H", "classical MD: classical MD, 146 directions") == "最小値（146 方向のうち）"
    assert orientation_text("minimum", "") == "最小値"
    assert orientation_text("unknown") == "方位 不明"


def test_orientation_text_over_all_records(db):
    recs = db[0]
    for r in recs:
        t = orientation_text(r.orientation, r.note, r.method_detail)
        assert t and "<" not in t and ">" not in t and "⟨" not in t, r.id   # 画面の書体にある〈〉で書く
        if r.orientation == "resolved":
            assert not t.startswith("方位平均") and t != "最小値", r.id


def test_detail_tags():
    assert detail_tags("AIMD: DFT-LDA, GP code") == ["AIMD"]
    assert detail_tags("classical MD: BKS + ZBL") == ["MD"]
    assert detail_tags("ML-potential MD: GAP") == ["MD（機械学習ポテンシャル）"]
    assert detail_tags("single-crystal electron irradiation, resistivity") == ["電子線照射", "抵抗率"]
    assert detail_tags("") == []


def test_ed_tags_kind_detail_orientation_temp_phase_citations(db):
    recs, srcs, _, _ = db
    r = next(x for x in recs if "GAP" in x.method_detail and x.orientation == "resolved")
    src = replace(srcs[r.source_id], citations=405, citations_date="2026-12-10")
    tags = ed_tags(r, src)
    kinds = [t["kind"] for t in tags]
    assert tags[0]["text"] == "計算値" and "MD（機械学習ポテンシャル）" in [t["text"] for t in tags]
    assert kinds.index("orientation") > kinds.index("detail")
    assert next(t for t in tags if t["kind"] == "phase")["text"] == "bcc"
    cite = next(t for t in tags if t["kind"] == "cite")
    assert cite["text"] == "引用 405" and "2026-12-10" in cite["tip"]
    assert next(t for t in tags if t["kind"] == "temperature")["text"] == "0 K"   # 0 K の MD
    room = replace(r, temperature_K=300.0)
    assert "300 K" in [t["text"] for t in ed_tags(room, src)]        # E_d は温度が記録されていれば室温でも出す
    assert "temperature" not in [t["kind"] for t in ed_tags(replace(r, temperature_K=None), src)]
    assert srcs[r.source_id].citations is not None                     # 同梱の引用数がある
    no_count = replace(srcs[r.source_id], citations=None, citations_date=None)
    assert "cite" not in [t["kind"] for t in ed_tags(r, no_count)]    # 引用数が無ければ出さない
    exp = next(x for x in recs if x.method == "experiment" and "electron" in x.method_detail)
    assert [t["text"] for t in ed_tags(exp, None)][:2] == ["実験値", "電子線照射"]
    ev = next(x for x in recs if x.method == "evaluated")
    assert ed_tags(ev, None)[0]["text"] == "評価値"


def test_param_tags_and_srim_usage_tag(db):
    _, _, precs, psrc = db
    q = next(r for r in precs if r.id == "density.SiO2.quartz.hom-meas")
    texts = [t["text"] for t in param_tags(q, replace(psrc[q.source_id], citations=12, citations_date="2026-12-10"))]
    assert texts[0] == "評価値" and "便覧" in texts and q.phase_ja in texts and "引用 12" in texts
    lit = next(r for r in precs if r.method == "literature_use")   # 論文の SRIM 計算の入力値（例 SiC の SRIM-2010 FC）
    if True:
        assert "SRIM 使用例" in [t["text"] for t in param_tags(lit, None)]


def test_info_card_contents(db):
    recs, srcs, precs, psrc = db
    r = next(x for x in recs if x.id == "konobeyev2017-Fe")
    info = ed_info(r, srcs[r.source_id])
    rows = {x["label"]: x["text"] for x in info["rows"]}
    assert rows["値"].startswith("40") and rows["値"].endswith("eV")
    assert rows["方法"].startswith("評価値") and rows["論文の場所"] == r.locator
    assert {"方位", "温度", "母材・相", "確度", "注記"} <= set(rows)
    assert info["citation"].startswith("A. Yu. Konobeyev") and info["doi"] == "10.1016/j.nucet.2017.08.007"
    assert info["doiUrl"] == "https://doi.org/10.1016/j.nucet.2017.08.007"
    assert info["grade"] == r.grade and info["gradeReason"] and info["gradeName"]
    u = next(x for x in recs if x.uncertainty_eV)
    assert " ± " in {x["label"]: x["text"] for x in ed_info(u, srcs.get(u.source_id))["rows"]}["値"]
    q = next(x for x in precs if x.id == "density.SiO2.quartz.hom-meas")
    pi = param_info(q, psrc[q.source_id])
    prow = {x["label"]: x["text"] for x in pi["rows"]}
    assert prow["値"] == "2.65 g/cm³" and "SiO2" in prow["物質・相"] and pi["url"]


# ---- 引用リスト ---------------------------------------------------------------------------------
def _inp(atoms, density_source=None, mass_source=None):
    return TrimInput(Beam("Si", 14, 27.977, 3000.0, mass_source=mass_source),
                     [Layer("SiO2", 30000.0, 2.65, atoms, density_source=density_source)], 1000)


def test_references_srim_always_dedupe_and_credit(db):
    recs, srcs, precs, psrc = db
    allsrc = {**psrc, **srcs}
    o = next(x for x in recs if x.id.startswith("zinkle1997") and x.element == "O")
    si = next(x for x in recs if x.id.startswith("zinkle1997") and x.element == "Si")
    dens = next(x for x in precs if x.id == "density.SiO2.quartz.hom-meas")
    atoms = [TargetAtom("Si", 14, 28.09, 1, si.value_eV, 2, 4.7, ed_source=_source_label(si, srcs)),
             TargetAtom("O", 8, 16.0, 2, o.value_eV, 2, 2.0, ed_source=_source_label(o, srcs)),
             TargetAtom("O", 8, 16.0, 0, 1, 2, 2.0, ed_source="手入力")]
    refs = collect(_inp(atoms, cite_param(dens, psrc)), recs, precs, allsrc)
    ids = [e.source.id for e in refs.entries]
    assert ids == ["ziegler2010", dens.source_id, "zinkle1997"]   # SRIM が先頭・Zinkle は 1 回だけ
    assert refs.entries[1].uses == ["密度: SiO2"] and refs.entries[2].uses == ["E_d: Si（SiO2）", "E_d: O（SiO2）"]
    assert refs.unresolved == [] and refs.credit == DEFAULT_SOFTWARE_CREDIT
    txt = references_txt(refs)
    assert txt.startswith("引用文献") and "[1] J. F. Ziegler" in txt and "https://doi.org/10.1016/j.nimb.2010.02.091" in txt
    assert "[3] S. J. Zinkle, C. Kinoshita, J. Nucl. Mater. 251 (1997) 200–217." in txt
    assert txt.count("Zinkle") == 1
    assert "ソフトウェア（Software credit）:\nSRIM Studio, https://github.com/taichi-miya/srim-studio" in txt
    bib = references_bib(refs)
    assert bib.count("@article{") == 2 and "@software{srim_studio" in bib and "to be confirmed" in bib
    assert "@article{ziegler2010," in bib


def test_references_without_any_source_still_cite_srim_and_keep_unknown_labels(db):
    recs, srcs, precs, psrc = db
    atoms = [TargetAtom("Si", 14, 28.09, 1, 35, 2, 4.7, ed_source="My lab notebook p.3")]
    refs = collect(_inp(atoms), recs, precs, {**psrc, **srcs}, rule_sources=["解析: Song 2020", "解析: Song 2020"],
                   credit="X, https://example.org/x")
    assert [e.source.id for e in refs.entries] == ["ziegler2010"]
    assert refs.unresolved == [("E_d: Si（SiO2）", "My lab notebook p.3")]
    txt = references_txt(refs)
    assert "My lab notebook p.3" in txt and txt.count("解析: Song 2020") == 1 and "X, https://example.org/x" in txt


def test_label_index_covers_every_record_and_fallback(db):
    recs, srcs, precs, psrc = db
    allsrc = {**psrc, **srcs}
    idx = label_index(recs, precs, allsrc)
    for r in recs:
        assert idx[_source_label(r, allsrc)] in allsrc
    for r in precs:
        assert idx[cite_param(r, allsrc)] == r.source_id or idx[cite_param(r, allsrc)] in allsrc
    from srim_studio.core.references import resolve
    assert resolve("Konobeyev 2017, Table 4 (typed by hand)", {}, allsrc) == "konobeyev2017"
    assert resolve("Nobody 1900", {}, allsrc) is None


def test_write_references_files_and_mass_density(tmp_path, db):
    recs, srcs, precs, psrc = db
    allsrc = {**psrc, **srcs}
    mass = next(x for x in precs if x.param == "ion_mass")
    inp = _inp([TargetAtom("Si", 14, 28.09, 1, 35, 2, 4.7)], mass_source=cite_param(mass, allsrc))
    write_references(tmp_path, inp, credit="C", db=(recs, precs, allsrc))
    txt = (tmp_path / "references.txt").read_text(encoding="utf-8")
    assert "イオン質量: Si" in txt
    assert (tmp_path / "references.bib").read_text(encoding="utf-8").startswith("@")


# ---- SRIM 使用例（同じ組成で SRIM を使った論文） ---------------------------------------------------
USAGE = SrimUsage(id="usage.test.sio2", source_id="konobeyev2017", ion="Si", energy_MeV=3.0, target_name="SiO2 glass",
                  composition_at_pct={"Si": 33.4, "O": 66.6}, density=2.2, ed_eV={"Si": 15.0, "O": 28.0},
                  locator="Table 1", srim_mode="K-P", dpa_definition="NRT", lattice_eV={"Si": 2.0},
                  surface_eV={"O": 2.0}, verification="A")


def test_usage_loader_and_normalisation(tmp_path):
    assert len(load_srim_usage()) > 0          # 同梱は SRIM 使用論文の調査（test_srim_usage_data.py が中身を固定）
    (tmp_path / "srim_usage.json").write_text(json.dumps([{**USAGE.__dict__, "composition_at_pct": {"Si": 1, "O": 2},
                                                            "unknown_key": 1}]), encoding="utf-8")
    u = load_srim_usage(tmp_path)[0]
    assert u.composition_at_pct == pytest.approx({"Si": 100 / 3, "O": 200 / 3})
    assert normalize_at_pct({"Si": 1, "O": 2}) == pytest.approx({"Si": 33.333333, "O": 66.666667})


def test_usage_matching_tolerance():
    assert composition_gap({"Si": 1, "O": 2}, {"Si": 33.4, "O": 66.6}) == pytest.approx(0.0667, abs=1e-3)
    assert composition_gap({"Si": 1, "O": 2}, {"Si": 33.4}) is None
    assert match_usage({"Si": 1, "O": 2}, [USAGE]) == [USAGE]
    assert match_usage({"Si": 1, "O": 2}, [USAGE], tol_at_pct=0.05) == []
    off = replace(USAGE, id="off", composition_at_pct={"Si": 34.5, "O": 65.5})
    assert match_usage({"Si": 1, "O": 2}, [off]) == [] and match_usage({"Si": 1, "O": 2}, [off], tol_at_pct=1.5) == [off]
    assert match_usage({"Si": 1, "O": 2}, [off, USAGE], tol_at_pct=1.5) == [USAGE, off]   # 差の小さい順
    assert match_usage({"Si": 1, "C": 1}, [USAGE]) == []


def test_usage_set_recommended_first_under_both_policies(db):
    recs, srcs, _, _ = db
    for policy in ("element_only", "auto"):
        out = {r.element: r for r in recommend({"Si": 1, "O": 2}, recs, srcs, policy, [USAGE])}
        assert out["Si"].tier == out["O"].tier == "srim_usage" and out["Si"].usage_id == USAGE.id
        assert out["Si"].record.value_eV == 15.0 and out["O"].record.value_eV == 28.0
        assert out["O"].reason_ja.startswith("同じ組成で SRIM 計算した論文の値（")
    plain = {r.element: r for r in recommend({"Si": 1, "O": 2}, recs, srcs, "element_only")}
    assert plain["Si"].tier != "srim_usage"
    far = {r.element: r for r in recommend({"Si": 1, "O": 2}, recs, srcs, "auto", [USAGE], tol_at_pct=0.01)}
    assert far["Si"].tier != "srim_usage"


def test_usage_records_cite_the_paper_in_references(db):
    recs, srcs, precs, psrc = db
    urecs = usage_ed_records(USAGE)
    assert {r.method for r in urecs} == {"srim_usage"} and all(r.grade == "B" for r in urecs)
    tags = [t["text"] for t in ed_tags(urecs[0], None)]
    assert "SRIM 使用例" in tags and "SRIM の入力値（方位の区別なし）" in tags
    label = _source_label(urecs[0], srcs)
    atoms = [TargetAtom("Si", 14, 28.09, 1, 15.0, 2, 4.7, ed_source=label)]
    refs = collect(_inp(atoms, density_source=label), recs + urecs, precs, {**psrc, **srcs})
    assert [e.source.id for e in refs.entries] == ["ziegler2010", "konobeyev2017"]
    assert refs.entries[1].uses == ["密度: SiO2", "E_d: Si（SiO2）"]


# ---- おすすめ度の色（パワプロの能力ランク）--------------------------------------------------------
def _lum(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _contrast(a, b):
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def test_grade_colours_are_theme_tokens_with_contrast():
    # パワプロの能力ランクの文字色（本人のスクリーンショットから採取、design_system.md §2.1）。両テーマ同じ色
    text = THEME.read_text(encoding="utf-8")
    want = {"gradeS": "#F85997", "gradeA": "#E415CC", "gradeB": "#E11944", "gradeC": "#E2810E",
            "gradeD": "#C0BD00", "gradeF": "#1593E0"}
    for theme in ("light", "dark"):
        block = re.search(r'"%s": \{(.*?)\}' % theme, text, re.S).group(1)
        vals = dict(re.findall(r'"(grade\w+)": "(#[0-9A-Fa-f]{6})"', block))
        assert set(vals) == set(want), theme
        assert {k: vals[k] for k in want} == want, theme
        surface = re.search(r'"surface": "(#[0-9A-Fa-f]{6})"', block).group(1)
        if theme == "dark":  # 暗い地では文字そのものが大きな文字の基準 3:1 を満たす
            for g in "SABCDF":
                assert _contrast(want["grade" + g], surface) >= 3.0, g
    assert "gradeOn" not in text
    assert "function gradeColor(g)" in text


# ---- 温度の札（密度は必ず K で、分からなければ「温度不明」。°C は K に直す）------------------------
def test_density_always_has_kelvin_temperature_tag(db):
    from srim_studio.core.candinfo import kelvin_card, kelvin_tag, temperature_k
    _, _, precs, psrc = db
    dens = [r for r in precs if r.param == "density"]
    for r in dens:
        t = [x for x in param_tags(r, None) if x["kind"] == "temperature"]
        assert len(t) == 1, r.id
        assert t[0]["text"] == "温度不明" or re.fullmatch(r"-?\d+ K", t[0]["text"]), (r.id, t)
        if r.temperature_K is not None:
            assert t[0]["text"] == f"{round(r.temperature_K)} K"
    fe = next(r for r in dens if r.temperature_K == 1189)
    assert "1189 K" in [x["text"] for x in param_tags(fe, None)]
    unknown = replace(fe, temperature_K=None, conditions="", note="")
    assert "温度不明" in [x["text"] for x in param_tags(unknown, None)]
    assert {x["label"]: x["text"] for x in param_info(unknown, None)["rows"]}["温度"] == "温度不明（記載なし）"
    c = replace(fe, temperature_K=None, conditions="measured at 20 °C", note="")
    assert "293 K" in [x["text"] for x in param_tags(c, None)]
    assert {x["label"]: x["text"] for x in param_info(c, None)["rows"]}["温度"] == "293.15 K（原文 20 °C）"
    assert temperature_k(None, "at 916 ℃") == (pytest.approx(1189.15), "916 ℃")
    assert kelvin_tag(293.15) == "293 K" and kelvin_tag(None) == "温度不明" and kelvin_card(300.0, "") == "300 K"
    mass = next(r for r in precs if r.param == "ion_mass")
    assert "temperature" not in [x["kind"] for x in param_tags(mass, None)]   # 密度以外は温度があるときだけ


def test_lattice_and_surface_sources_reach_references(db):
    recs, srcs, precs, psrc = db
    allsrc = {**psrc, **srcs}
    lat = next(r for r in precs if r.param == "e_lattice")
    surf = next(r for r in precs if r.param == "e_surface" and r.source_id != "ziegler2010") if any(
        r.param == "e_surface" and r.source_id != "ziegler2010" for r in precs) else next(r for r in precs if r.param == "e_surface")
    atoms = [TargetAtom("Si", 14, 28.09, 1, 35, lat.value, surf.value,
                        lattice_source=cite_param(lat, allsrc), surface_source=cite_param(surf, allsrc))]
    refs = collect(_inp(atoms), recs, precs, allsrc)
    uses = [u for e in refs.entries for u in e.uses]
    assert "lattice: Si（SiO2）" in uses and "surface: Si（SiO2）" in uses and refs.unresolved == []


def test_methods_paragraph_two_is_not_in_the_copied_sentence(tmp_path, make_result_dir):
    from srim_studio.core.workspace import scan_results
    d = make_result_dir(tmp_path / "out", "20240928_SiO2_Si_3MeV")
    (d / "methods.txt").write_text("Sentence one.\n\nReferences: see references.txt.\n", encoding="utf-8")
    results, _ = scan_results([tmp_path / "out"], None)
    assert [r.methods for r in results] == ["Sentence one."]


def test_write_references_survives_unreadable_database(tmp_path, monkeypatch):
    import srim_studio.core.references as R

    def broken():
        raise ValueError("broken data")
    monkeypatch.setattr(R, "default_db", broken)
    atoms = [TargetAtom("Si", 14, 28.09, 1, 35, 2, 4.7, ed_source="Konobeyev 2017 Table 4")]
    refs = R.write_references(tmp_path, _inp(atoms), credit="C")
    txt = (tmp_path / "references.txt").read_text(encoding="utf-8")
    assert "Ziegler" in txt and "Konobeyev 2017 Table 4" in txt and refs.unresolved

