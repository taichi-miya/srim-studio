"""同梱の SRIM 使用例（SRIM 使用論文 103 本, 2026-12-11）の中身と、おすすめの段での扱い。
データは scripts/convert_srim_usage.py が調査ファイルから作る。"""
from __future__ import annotations

import json

import pytest

from srim_studio.core.citeformat import format_citation
from srim_studio.core.ed import load_db, recommend
from srim_studio.core.ed.model import DATA_DIR
from srim_studio.core.ed.srim_usage import (first_eligible, load_srim_usage, match_usage, status_text,
                                            tier_eligible, usage_ed_records)

RAW = json.loads((DATA_DIR / "srim_usage.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def db():
    recs, srcs = load_db()
    return recs, srcs, load_srim_usage()


def _by(usages, uid):
    return next(u for u in usages if u.id == uid)


def test_counts(db):
    _, srcs, usages = db
    assert len(usages) == 152                                    # 143 データ行（複数組成の行は組成ごと）
    assert len({u.source_id for u in usages}) == 123             # 確認済み 123 本（§8 の 32 本・§9 の 20 本を含む）
    assert all(u.source_id in srcs for u in usages)
    eligible = [u for u in usages if tier_eligible(u)]
    assert len(eligible) == 57 and len({u.source_id for u in eligible}) == 40
    stated = {r["source_id"] for r in RAW if r["ed_eV"] or r["ed_all_eV"] is not None or r["ed_other_eV"]}
    assert len(stated) == 65                                     # E_d を 1 つでも書いた論文（§7.6 の 36 ＋ §8.6 の 19 ＋ §9.6 の 10）
    assert sum(1 for u in usages if not u.composition_at_pct) == 51
    # §9（2026-12-12 夜間依頼の PDF）の行は追加日が 2026-12-12
    assert sum(1 for r in RAW if r["added_on"] == "2026-12-12") == 25


def test_missing_values_stay_empty_with_status(db):
    usages = db[2]
    for u in usages:
        if u.density is None:
            assert status_text(u, "density", "") in ("記載なし", "未確認")
        if not u.ed_eV:
            assert u.status.get("ed") or u.ed_other_eV or not u.composition_at_pct
        if not u.composition_at_pct:
            assert u.status.get("composition")
        assert u.lattice_eV == {} and u.surface_eV == {}           # どの論文にも書かれていない
        assert u.status.get("lattice") and u.status.get("surface")
    yutani = next(u for u in usages if u.source_id == "yutani2007")
    assert yutani.energy_MeV is None and status_text(yutani, "energy") == "記載なし"
    assert status_text(yutani, "ed") == "未確認" and yutani.composition_text == "Table1"


def test_casalegno_2018(db):
    _, srcs, usages = db
    s = srcs["casalegno2018"]
    assert s.doi == "10.1016/j.jnucmat.2018.01.033" and s.journal == "J. Nucl. Mater. 501 (2018) 172-180"
    assert format_citation(s).startswith("V. Casalegno, S. Kondo, T. Hinoki")
    sic = _by(usages, "usage.casalegno2018.cvd-sic.si5100kev")
    # 論文は化合物ごとに 1 値（SiC 35・CA 20）で、どの元素に使ったかは書いていない → 元素に割り当てず、おすすめの段に入れない
    assert sic.ed_eV == {} and sic.ed_all_eV == 35.0 and not tier_eligible(sic)
    assert status_text(sic, "ed").startswith("化合物で 1 値（論文の書き方）")
    assert sic.density == 3.21 and sic.srim_mode == "K-P" and sic.srim_version == "SRIM2013"
    assert sic.energy_MeV == 5.1 and sic.ion == "Si" and sic.locator == "Sec2"
    ca = _by(usages, "usage.casalegno2018.cao-al2o3-glass-ceramic-ca.si5100kev")
    assert ca.composition_text == "49.7CaO-50.3Al2O3 (wt%)" and ca.composition_basis == "oxide_wt"
    assert ca.composition_at_pct == pytest.approx({"Ca": 20.906, "Al": 23.275, "O": 55.819}, abs=0.01)
    assert ca.ed_eV == {} and ca.ed_all_eV == 20.0 and ca.density == 3.04 and not tier_eligible(ca)


def test_sic_composition_match_and_recommendation(db):
    recs, srcs, usages = db
    hits = match_usage({"Si": 1, "C": 1}, usages, srcs)
    ids = {u.id for u in hits}
    assert "usage.casalegno2018.cvd-sic.si5100kev" in ids and "usage.miyagishi2025.sic-layer.si5100kev" in ids
    assert len(hits) == 33 and all(u.composition_at_pct == {"Si": 50.0, "C": 50.0} for u in hits)
    out = {r.element: r for r in recommend({"Si": 1, "C": 1}, recs, srcs, "element_only", usages)}
    assert out["Si"].tier == out["C"].tier == "srim_usage"
    assert out["Si"].usage_id == "usage.miyagishi2025.sic-layer.si5100kev"      # 新しい順、同年はファイル順
    assert (out["Si"].record.value_eV, out["C"].record.value_eV) == (35.0, 21.0)
    assert out["Si"].reason.startswith("同じ組成で SRIM 計算した論文の値（")
    assert "論文にある値: E_d（Si・C）・密度 3.21 g/cm³" in out["Si"].reason


def test_w_alloy_composition_match(db):
    recs, srcs, usages = db
    u = _by(usages, "usage.wang2025.w-0-3cr.fe6400kev")
    assert u.composition_text == "W-0.3Cr (at.%)" and u.composition_at_pct == pytest.approx({"W": 99.7, "Cr": 0.3})
    assert [x.id for x in match_usage({"W": 99.7, "Cr": 0.3}, usages, srcs)] == [u.id]
    assert match_usage({"W": 97, "Cr": 3}, usages, srcs) == []
    out = {r.element: r for r in recommend({"W": 99.7, "Cr": 0.3}, recs, srcs, "auto", usages)}
    assert out["W"].tier == out["Cr"].tier == "srim_usage"
    assert (out["W"].record.value_eV, out["Cr"].record.value_eV) == (90.0, 40.0)
    assert "密度は記載なし" in out["W"].reason


def test_wt_percent_converted_to_at_percent(db):
    usages = db[2]
    f82h = _by(usages, "usage.lee2026.f82h-iea.h2000kev")
    assert f82h.composition_basis == "wt" and "(wt%)" in f82h.composition_text
    assert sum(f82h.composition_at_pct.values()) == pytest.approx(100.0)
    assert f82h.composition_at_pct["Cr"] == pytest.approx(8.63, abs=0.01)    # 8 wt% Cr → 約 8.6 at%
    assert f82h.ed_eV == {"Fe": 40.0, "Cr": 40.0, "W": 90.0} and f82h.ed_other_eV == {"Mn": 40.0}


def test_only_stated_values_recommended_others_fall_back(db):
    recs, srcs, usages = db
    f82h = _by(usages, "usage.lee2026.f82h-iea.h2000kev")
    out = {r.element: r for r in recommend(f82h.composition_at_pct, recs, srcs, "element_only", usages)}
    assert {e for e, r in out.items() if r.tier == "srim_usage"} == {"Fe", "Cr", "W"}
    for el in ("V", "C", "Ta"):
        assert out[el].tier != "srim_usage"
        assert "この元素の E_d を書いていない" in out[el].reason
    assert "V・C・Ta の E_d は論文に無いので、ふだんの選び方" in out["Fe"].reason


def test_reference_only_usage_does_not_shadow_a_later_paper(db):
    recs, srcs, usages = db
    hits = match_usage({"Al": 2, "O": 3}, usages, srcs)
    assert not tier_eligible(hits[0])                    # 先頭は E_d を書いていない 2026 年の論文
    assert first_eligible(hits).id == "usage.miyagishi2025.alumina-layer.si5100kev"
    out = {r.element: r for r in recommend({"Al": 2, "O": 3}, recs, srcs, "element_only", usages)}
    assert (out["Al"].record.value_eV, out["O"].record.value_eV) == (47.5, 21.0)


def test_no_ed_records_never_enter_the_tier(db):
    recs, srcs, usages = db
    cu = [u for u in match_usage({"Cu": 1}, usages, srcs)]
    assert cu and not any(tier_eligible(u) for u in cu)
    out = recommend({"Cu": 1}, recs, srcs, "element_only", usages)
    assert out[0].tier != "srim_usage"
    assert all(usage_ed_records(u) == [] for u in cu)


def test_single_value_not_copied_to_unnamed_elements(db):
    """論文が 1 値を W 基・Fe 基の値として書いたときは、その元素だけに入れる（Re・Ta・Mo・Cr・Al には写さない）。"""
    recs, srcs, usages = db
    for u in (x for x in usages if x.source_id == "wang2021"):
        assert u.ed_eV == {"W": 90.0} and u.ed_all_eV is None
        if len(u.composition_at_pct) > 1:
            assert "記載なし" in status_text(u, "ed")
    for u in (x for x in usages if x.source_id == "abe2026"):
        assert u.ed_eV == {"Fe": 40.0} and "Cr・Al に同じ値を使ったかは記載なし" in status_text(u, "ed")
    out = {r.element: r for r in recommend({"W": 95, "Ta": 5}, recs, srcs, "element_only", usages)}
    assert out["W"].tier == "srim_usage" and out["Ta"].tier != "srim_usage"
    assert "この元素の E_d を書いていない" in out["Ta"].reason


def test_unattributed_ed_leaves_the_tier(db):
    usages = db[2]
    fecral = _by(usages, "usage.yu2021.fecral.fe6400kev")
    assert fecral.ed_eV == {} and fecral.ed_other_eV == {"Fe": 40.0} and not tier_eligible(fecral)
    assert status_text(fecral, "ed").startswith("帰属不明")


def test_mullite_nominal_composition_is_marked(db):
    recs, srcs, usages = db
    m = _by(usages, "usage.miyagishi2025.mullite-layer.si5100kev")
    assert m.status["composition"].startswith("公称組成（論文に記載なし）") and tier_eligible(m)
    out = {r.element: r for r in recommend({"Al": 6, "Si": 2, "O": 13}, recs, srcs, "element_only", usages)}
    assert out["Al"].tier == "srim_usage" and "組成は公称組成で、論文に記載なし" in out["Al"].reason


def test_compound_single_value_is_not_assigned_to_elements(db):
    """化合物で 1 値の書き方（Casalegno 2018・Oono 2011 ZrH2 ほか）は ed_all_eV にだけ残し、おすすめにしない。"""
    recs, srcs, usages = db
    zrh2 = _by(usages, "usage.oono2011.zrh2-zr-hydride.fe6400kev")
    assert zrh2.ed_eV == {} and zrh2.ed_all_eV == 40.0 and status_text(zrh2, "ed").startswith("化合物で 1 値")
    out = recommend({"Zr": 1, "H": 2}, recs, srcs, "element_only", usages)
    assert all(r.tier != "srim_usage" for r in out)
    for u in usages:      # 1 値の論文で元素に割り当てたのは、単元素の標的か、論文がその元素を名指ししたものだけ
        if u.ed_all_eV is not None:
            assert u.ed_eV == {} and "化合物で 1 値（論文の書き方）" in status_text(u, "ed")
    assert {u.source_id for u in usages if u.ed_all_eV is not None} == {
        "casalegno2018", "oono2011", "oono2015", "oono2013", "himei2013",
        # §8 追加抽出（本人取得の PDF）: SiC・鋼・Zr 水素化物などに 1 値だけを書いた論文
        "nogami2004", "katoh2006", "kondo2003", "park2003", "ozawa2005", "oono2013b", "parish2017", "murase1996",
        "dewi2001", "wakai2021", "wakai2021b",
        # §9（2026-12-12 夜間依頼の PDF）: SiC・SiC 繊維に 45 eV、CVD SiC に 30 eV（sublattice averaged）
        "hasegawa1998", "hasegawa1999", "hasegawa2000", "nogami2000", "nogami2001", "ohtsuka1999", "snead2002"}


def test_section9_rows_keep_only_paper_stated_values(db):
    """§9（2026-12-12 夜間依頼で本人が取った PDF 20 本）の行。書いてある値だけを入れる。"""
    recs, srcs, usages = db
    tag = _by(usages, "usage.taguchi2002.sic-sic-composite-sic.si6000kev")
    assert tag.ed_eV == {"Si": 35.0, "C": 20.0} and tier_eligible(tag) and tag.density is None
    mo = _by(usages, "usage.hasegawa1985.mo-single-crystal.he50000kev")
    assert mo.ed_eV == {"Mo": 60.0} and mo.composition_at_pct == {"Mo": 100.0}   # 単元素の標的に 1 値
    # 「SiC fibers」とだけ書いた密度 2.7 の計算は、SiC の組成一致には出さない
    fib = _by(usages, "usage.hasegawa1999.sic-fibers-density-2-7.he3000kev")
    assert fib.density == 2.7 and fib.composition_at_pct == {} and fib.ed_all_eV == 45.0 and not tier_eligible(fib)
    assert fib.id not in {u.id for u in match_usage({"Si": 1, "C": 1}, usages, srcs)}
    # H2+ で陽子 1 個のエネルギーを書いていないものは空のまま
    h = _by(usages, "usage.fukuda1998.austenitic-steels-304ss-xm-19")
    assert h.ion == "H" and h.energy_MeV is None and status_text(h, "energy") == "記載なし" and h.srim_version == "TRIM-85"
    assert srcs["ohtsuka1999"].journal == "Proc. Ion Implantation Technology (IIT-98) 2 (1999) 779-782"
