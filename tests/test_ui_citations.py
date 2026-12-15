"""R37 の画面：候補の札・おすすめ度の色・ⓘ の札と DOI のリンク・SRIM 使用例の組・引用リストの書き出し。"""
from dataclasses import replace

import pytest
from test_ui_calc import open_section, scroll_to
from test_ui_material import mid_of, settle
from test_ui_result import hover, one_result, one_result_phi  # noqa: F401
from test_ui_shell import app_window, click, find, find_all, key, no_qt_messages, open_app, process, theme  # noqa: F401

from srim_studio.app import backend as bmod
from srim_studio.app.qmlcheck import missing_glyphs
from srim_studio.core.ed.srim_usage import SrimUsage

USAGE = SrimUsage(id="usage.test.sio2", source_id="zinkle1997", ion="Si", energy_MeV=3.0, target_name="SiO2 glass",
                  composition_at_pct={"Si": 33.33, "O": 66.67}, density=2.2, ed_eV={"Si": 15.0, "O": 28.0},
                  locator="Table 1", srim_mode="K-P", dpa_definition="NRT", verification="A")


def _o_atom(app):
    b = app.backend
    b.select("material", mid_of(b, "SiO2"), "single")
    process()
    b.setFocusPath(["material", mid_of(b, "SiO2"), 0, "O"])
    process()
    settle(app)
    return b


def test_rows_have_tags_full_citation_and_info(app_window):
    b = _o_atom(app_window)
    rows = b.edCandidates(mid_of(b, "SiO2"), 0, "O", "", "citations")
    z = next(r for r in rows if r["id"].startswith("zinkle1997"))
    assert z["citationFull"] == "S. J. Zinkle, C. Kinoshita, J. Nucl. Mater. 251 (1997) 200–217."
    assert [t["kind"] for t in z["tags"]][:1] == ["method"] and any(t["kind"] == "orientation" for t in z["tags"])
    assert z["info"]["doiUrl"] == "https://doi.org/10.1016/S0022-3115(97)00224-9"
    d = b.paramCandidates(mid_of(b, "SiO2"), 0, "density", "")
    assert all(r["tags"] and r["citationFull"] and r["info"]["rows"] for r in d)


def test_citation_count_chip_with_retrieval_date_on_hover(app_window):
    b = app_window.backend
    b._sources["zinkle1997"] = replace(b._sources["zinkle1997"], citations=405, citations_date="2026-12-10")
    _o_atom(app_window)
    rid = next(r["id"] for r in b.edCandidates(mid_of(b, "SiO2"), 0, "O", "", "citations") if r["id"].startswith("zinkle1997"))
    chips = [it for i in range(8) for it in find_all(app_window, f"edTag.{rid}.{i}")]
    cite = next(c for c in chips if c.property("kind") == "cite")
    assert "引用 405" in [c.property("modelData")["text"] for c in chips if c.property("kind") == "cite"]
    assert cite.property("tip") == "OpenAlex, 2026-12-10 時点"
    assert missing_glyphs(app_window.root) == []


def test_badge_fill_is_the_pawapuro_token(app_window):
    b = _o_atom(app_window)
    row = b.edCandidates(mid_of(b, "SiO2"), 0, "O", "", "citations")[0]
    badge = find(app_window, f"edGrade.{row['id']}")
    t = theme(app_window)
    assert badge.property("letterColor") == t.property("grade" + row["grade"])
    assert badge.property("color") is None  # 地の四角は置かない（色つきの文字だけ）


def test_info_card_opens_inline_and_doi_opens_browser(app_window, monkeypatch):
    opened = []
    monkeypatch.setattr(bmod, "_open_url", opened.append)
    b = _o_atom(app_window)
    rid = next(r["id"] for r in b.edCandidates(mid_of(b, "SiO2"), 0, "O", "", "citations") if r["id"].startswith("zinkle1997"))
    card = find(app_window, f"edInfoCard.{rid}")
    assert not card.isVisible()
    scroll_to(app_window, find(app_window, f"edInfo.{rid}"))
    click(app_window, find(app_window, f"edInfo.{rid}"))
    settle(app_window)
    assert card.isVisible()
    assert find(app_window, f"edInfoCitation.{rid}").property("text").startswith("S. J. Zinkle")
    link = find(app_window, f"edDoi.{rid}")
    scroll_to(app_window, link)
    assert link.property("text") == "10.1016/S0022-3115(97)00224-9"
    click(app_window, link)
    assert opened == ["https://doi.org/10.1016/S0022-3115(97)00224-9"]
    assert missing_glyphs(app_window.root) == []
    scroll_to(app_window, find(app_window, f"edInfo.{rid}"))
    click(app_window, find(app_window, f"edInfo.{rid}"))
    assert not card.isVisible()


def test_open_link_rejects_non_web(app_window, monkeypatch):
    opened = []
    monkeypatch.setattr(bmod, "_open_url", opened.append)
    b = app_window.backend
    assert b.openLink("file:///C:/Windows") != "" and opened == []
    assert b.openLink("10.1/x") == "" and opened == ["https://doi.org/10.1/x"]


def test_srim_usage_group_on_top_and_set_apply_undo(app_window):
    b = app_window.backend
    b._usages = [USAGE]
    b._cfg.ed_policy = "element_only"
    b = _o_atom(app_window)
    mid = mid_of(b, "SiO2")
    sets = b.srimUsageSets(mid, 0)
    assert len(sets) == 1 and sets[0]["recommended"] and not sets[0]["applied"]
    assert sets[0]["valueText"] == "E_d Si 15・O 28 eV、2.2 g/cm³"
    assert "SRIM 使用例" in [t["text"] for t in sets[0]["tags"]]
    assert sets[0]["reason"].startswith("同じ組成で SRIM 計算した論文の値（S. J. Zinkle")
    group = find(app_window, "usageGroup.ed")
    assert group.isVisible()
    o_atom = next(a for a in b.inspector["layers"][0]["atoms"] if a["symbol"] == "O")
    assert o_atom["recommended"] is False and "SRIM" in o_atom["reason"]   # おすすめは論文の組（まだ入れていない）
    mat = b.ws.materials[mid].layers[0].material
    before = ({a.symbol: (a.e_d, a.ed_source) for a in mat.atoms}, mat.density, mat.density_source)
    btn = next(it for it in find_all(app_window, f"usageApply.{USAGE.id}") if it.isVisible())   # E_d の節の組
    scroll_to(app_window, btn)
    click(app_window, btn)
    settle(app_window)
    mat = b.ws.materials[mid].layers[0].material
    assert {a.symbol: a.e_d for a in mat.atoms} == {"Si": 15.0, "O": 28.0} and mat.density == 2.2
    assert all("Zinkle" in a.ed_source for a in mat.atoms) and "Zinkle" in mat.density_source
    assert b.srimUsageSets(mid, 0)[0]["applied"]
    o_atom = next(a for a in b.inspector["layers"][0]["atoms"] if a["symbol"] == "O")
    assert o_atom["tierLabel"] == "同じ組成で SRIM を使った論文の値"
    b.undo()                                                    # 1 回で全部戻る
    mat = b.ws.materials[mid].layers[0].material
    assert ({a.symbol: (a.e_d, a.ed_source) for a in mat.atoms}, mat.density, mat.density_source) == before
    assert missing_glyphs(app_window.root) == []


def test_usage_set_refused_for_other_composition(app_window):
    b = app_window.backend
    b._usages = [replace(USAGE, composition_at_pct={"Si": 40.0, "O": 60.0})]
    mid = mid_of(b, "SiO2")
    assert b.srimUsageSets(mid, 0) == []
    assert b.applySrimUsageSet(mid, 0, USAGE.id) == "この層の組成と論文の組成が合いません"


def test_export_references_button_writes_files_with_rule_sources(one_result_phi):
    app = one_result_phi
    b = app.backend
    assert b.analysis.setRule("indent_plastic_factor", "4", "研究室の決まり") == ""
    process(100)
    r = b._results[b._sel_ids()[-1]]
    open_section(app, "result.methodsSection")
    btn = find(app, "result.exportReferences")
    scroll_to(app, btn)
    assert btn.isVisible()
    click(app, btn)
    process(200)
    txt = (r.path / "references.txt").read_text(encoding="utf-8")
    assert txt.startswith("引用文献") and "[1] J. F. Ziegler" in txt and "SRIM Studio" in txt
    assert "解析のきまりの根拠" in txt and "研究室の決まり" in txt and "Song et al. 2020" in txt
    assert "@article{ziegler2010," in (r.path / "references.bib").read_text(encoding="utf-8")
    assert "引用リスト" in b.notice["text"]


def test_export_references_cites_both_pie_limits(one_result_phi):
    """引用リストの「解析のきまりの根拠」に、押し込み深さの上限 2 本の出典（Kiener 2012・Kareer 2018 と Geng 2024）。"""
    b = one_result_phi.backend
    r = b._results[b._sel_ids()[-1]]
    assert b.exportReferences() == ""
    txt = (r.path / "references.txt").read_text(encoding="utf-8")
    rules = txt.split("解析のきまりの根拠", 1)[1]
    assert "Kiener et al. 2012" in rules and "Kareer et al. 2018" in rules
    assert "厳しい側の線" in rules and "Geng et al. 2024, J. Nucl. Mater. 593, 155013" in rules and "R ＝ 3a" in rules


def test_tag_hover_shows_retrieval_date(app_window):
    b = app_window.backend
    b._sources["zinkle1997"] = replace(b._sources["zinkle1997"], citations=405, citations_date="2026-12-10")
    _o_atom(app_window)
    rid = next(r["id"] for r in b.edCandidates(mid_of(b, "SiO2"), 0, "O", "", "citations") if r["id"].startswith("zinkle1997"))
    cite = next(c for i in range(8) for c in find_all(app_window, f"edTag.{rid}.{i}") if c.property("kind") == "cite")
    tip = find(app_window, f"edTagTip.{rid}")
    scroll_to(app_window, cite)
    assert not tip.isVisible()
    hover(app_window, cite)
    assert tip.isVisible() and tip.property("text") == "OpenAlex, 2026-12-10 時点"


def test_density_rows_carry_kelvin_tag(app_window):
    b = app_window.backend
    rows = b.paramCandidates(mid_of(b, "SiO2"), 0, "density", "")
    assert all(any(t["kind"] == "temperature" for t in r["tags"]) for r in rows)


def test_apply_recommendations_applies_whole_usage_set_and_density_not_doubly_recommended(app_window):
    b = app_window.backend
    b._usages = [USAGE]
    mid = mid_of(b, "SiO2")
    dens = b.paramCandidates(mid, 0, "density", "")
    assert not any(r["recommended"] for r in dens)          # おすすめは論文の組の方
    assert b.applyRecommendations(mid) == ""
    mat = b.ws.materials[mid].layers[0].material
    assert {a.symbol: a.e_d for a in mat.atoms} == {"Si": 15.0, "O": 28.0} and mat.density == 2.2
    b.undo()
    assert b.ws.materials[mid].layers[0].material.density == 2.65


def test_usage_with_low_grade_is_listed_but_not_recommended(app_window):
    b = app_window.backend
    b._usages = [replace(USAGE, verification="C")]           # 抜粋だけ → おすすめ度 D
    mid = mid_of(b, "SiO2")
    sets = b.srimUsageSets(mid, 0)
    assert len(sets) == 1 and sets[0]["grade"] == "D" and not sets[0]["recommended"]
    assert any(r["recommended"] for r in b.paramCandidates(mid, 0, "density", ""))


def test_new_formula_takes_usage_density_and_ed(app_window):
    b = app_window.backend
    b._usages = [USAGE]
    mid = b.create("material")
    assert b.setLayerFormula(mid, 0, "SiO2") == ""
    mat = b.ws.materials[mid].layers[0].material
    assert mat.density == 2.2 and "Zinkle" in mat.density_source
    assert {a.symbol: a.e_d for a in mat.atoms} == {"Si": 15.0, "O": 28.0}
