"""文献調査 2 本（Ed 拡充・入力値の出典 拡充）で足した記録の検証。

方針: この 2 本からは確度 A・B だけ（C・check_only は JSON に入れない）。研究用の E_d 記録は recommendable=False で、
自動推薦（element_only が既定）は従来どおり Konobeyev 2017・Zinkle 1997 のまま。
確度は R36 で "verification" に改名（旧 confidence）。相別調査の記録（確度 C を含む）は test_grades.py で確かめる。
"""
import json
import re
from collections import Counter
from pathlib import Path

import pytest

from srim_studio.core.config import Config
from srim_studio.core.ed import load_db, recommend, search
from srim_studio.core.elements import parse_formula
from srim_studio.core.materials import builtin_presets
from srim_studio.core.params import candidates, load_params, recommend_param

NO_CACHE = Path("nonexistent")
# 孫引き確認（2026-12-11）で付け替えた原典のうち、版・年が特定できないもの（資料番号 doc_id で特定）
UNDATED_ORIGINALS = {"plansee_pm2000", "inco_ma956"}
STANDARDS = {"astm_e693_94"}  # DOI の無い規格（規格番号で特定）
BASELINE = Path(__file__).parent / "fixtures" / "recommend_baseline.json"
# おすすめ度（R36）で密度のおすすめが変わった組成: PDG（確度 B）→ 原文で確かめた Handbook of Mineralogy（S）
GRADE_CHANGES = {"Fe": ("density.Fe.pdg", "density.fe.alpha-fe-bcc.hom2001"),          # 7.874 → 7.874
                 "UO2": ("density.UO2.pdg", "density.uo2.fluorite.hom2001"),        # 10.96 → 10.969
                 # 同じおすすめ度 B どうしで method の順（X 線密度 > SRIM の既定値）。6.1 → 6.093
                 "GaN": (None, "density.gan.wurtzite.leszczynski1994"),
                 # 2026-12-12 本人取得の原典で X 線密度を確かめて A（おすすめ度 S）にしたもの。値は 0.3% 以内
                 "Al2O3": ("density.Al2O3.alpha.hom-meas", "density.al2o3.corundum.leszczynski1994"),  # 3.98 → 3.989
                 "W": ("density.W.pdg", "density.w.alpha-w-bcc.dubrovinsky1997"),                     # 19.3 → 19.258
                 "ZrO2": ("density.ZrO2.monoclinic.xray", "density.zro2.monoclinic.howard1988")}       # 5.81 → 5.81（同じセル）
BASE_SRC = {"konobeyev2017", "zinkle1997", "ziegler2010", "hom2001", "pdg2012", "pdg2024", "snead2017",
            "jaerit97038", "ingel1986"}


GAP_STUDY = "library gap study TM00_CS01"  # 材料ライブラリ不足値の調査（確度 C も入れる。test_library_gap_study.py で確かめる）


def ed():
    recs, srcs = load_db(cache_path=NO_CACHE)
    return [r for r in recs if r.source_id not in ("konobeyev2017", "zinkle1997") and r.added_by != GAP_STUDY], recs, srcs


def dens():
    recs, srcs = load_params(cache_path=NO_CACHE)
    return [r for r in recs if r.added_on == "2026-12-11" and r.id.endswith(tuple(["lit2026"] + [f"lit2026.{i}" for i in range(2, 6)]))], \
        recs, srcs


def test_default_policy_is_element_only():
    assert Config().ed_policy == "element_only"


def test_existing_recommendations_unchanged():
    """既存プリセット・代表組成の E_d 推薦は element_only でも auto でも文献調査の前後で変わらない。密度は既存の組成で変わらない。"""
    base = json.loads(BASELINE.read_text(encoding="utf-8"))
    recs, srcs = load_db(cache_path=NO_CACHE)
    prec, psrc = load_params(cache_path=NO_CACHE)
    for key, want in base["ed"].items():
        f, pol = key.split("|")
        # 微量元素に母相の値を流用する規則（本人決定 2026-12-11）は文献データと別の話なので外して比べる
        got = {x.element: [x.record.id if x.record else None, x.tier]
               for x in recommend(parse_formula(f), recs, srcs, pol, trace_max_at_pct=0)}
        assert got == want, key
    for f, rid in base["density"].items():
        got, _ = recommend_param("density", formula=f, records=prec, sources=psrc)
        if f in GRADE_CHANGES:  # おすすめ度（R36）・原典の確認で変わったもの。値は 0.3% 以内
            assert (rid, got.id) == GRADE_CHANGES[f], f
        elif rid is not None:  # 以前は候補なしだった組成（C・Si・GaN）に新しい候補が付くのは意図どおり
            assert got.id == rid, f
    for m in builtin_presets():  # 同梱プリセットの密度のおすすめは変わらない
        if m.formula in base["density"] and base["density"][m.formula]:
            got, _ = recommend_param("density", formula=m.formula, records=prec, sources=psrc)
            want = GRADE_CHANGES[m.formula][1] if m.formula in GRADE_CHANGES else base["density"][m.formula]
            assert got.id == want, m.name


def test_ed_counts_match_the_study():
    new, _, _ = ed()
    assert len(new) == 100  # data-ready 108 行 − 確度 C 7 − YSZ の別読み 1
    # 孫引き確認（2026-12-11）で原典を読んだ 7 件（Maury 1976 の Fe 3 件・Mohan 2020 の Y4Zr3O12 4 件）を B→A
    # 2026-12-12 に本人取得の原典でさらに 8 件（Li 2019 の SiC 4 件・Barry 1991・Lucasson 1962・Arnold 1960 の 2 件）を B→A
    assert Counter(r.verification for r in new) == {"A": 74, "B": 26}
    c = Counter((r.host_formula, r.verification) for r in new)
    assert {h: n for (h, k), n in c.items() if k == "A"} == {
        "SiC": 19, "Fe": 15, "W": 13, "Al2O3": 9, "SiO2": 4, "MgO": 5, "Y4Zr3O12": 4, "C": 1, "Cu": 1, "Ni": 1,
        "Pd": 1, "Pt": 1}
    assert {h: n for (h, k), n in c.items() if k == "B"} == {
        "SiC": 9, "Fe": 1, "W": 2, "Al2O3": 2, "GaN": 1, "Cu": 1, "Mo": 1, "V": 3, "Y2Ti2O7": 1, "Y3Al5O12": 4,
        "Zr0.905Y0.19O2.095": 1}


def test_density_counts_match_the_study():
    new, _, _ = dens()
    assert len(new) == 34 and {r.verification for r in new} <= {"A", "B"}
    c = Counter(r.host_formula for r in new)
    assert c["SiC"] == 8 and c["W"] == 2 and c["C"] == 4 and c["TiB2"] == 2
    assert sum(1 for r in new if r.host_formula.startswith(("Fe", "W9", "W7"))) == 9  # 鋼 6 + W-Re 3


def test_only_a_and_b_are_candidates():
    new_ed, recs, srcs = ed()
    new_d, precs, psrcs = dens()
    assert all(r.verification in ("A", "B") for r in new_ed + new_d)
    for el in {r.element for r in new_ed}:
        assert all(r.verification in ("", "A", "B") for r in search(recs, srcs, element=el) if r.added_by != GAP_STUDY)
    # C・check_only の行は DB に入っていない
    assert not [r for r in precs if r.value in (3.239, 5.04, 1.77, 5.66, 5.56) and r.source_id not in ("pdg2024", "ziegler2010")]
    # この 2 本では V-4Cr-4Ti の 6.05 を C で外した。材料ライブラリ不足値の調査（2026-12-11）は ARIES のページを読んで B で入れた
    assert not [r for r in precs if r.host_formula and r.host_formula.startswith("V9") and "6.05" in str(r.value)
                and r.added_by != GAP_STUDY]
    assert not [r for r in recs if r.element == "Cr" and r.host_formula in ("FeCr", "Fe9Cr1") ]
    dois = {srcs[r.source_id].doi for r in recs}
    for skipped in ("10.1016/j.jnucmat.2007.01.023", "10.1016/S0925-9635(02)00212-1", "10.1016/j.nimb.2018.01.015",
                    "10.1016/j.jnucmat.2017.08.019", "10.1016/j.jnucmat.2004.04.264", "10.1016/j.jnucmat.2019.04.002"):
        assert skipped not in dois


def test_every_record_has_a_resolvable_source():
    new_ed, recs, srcs = ed()
    new_d, precs, psrcs = dens()
    assert len({r.id for r in recs}) == len(recs)
    for r in new_ed:  # E_d は DOI 必須（規格は規格番号）
        s = srcs[r.source_id]
        assert re.fullmatch(r"10\.\d{4,9}/\S+", s.doi) if r.source_id not in STANDARDS else s.doc_id, r.id
        assert s.authors and s.title and s.journal and s.year
    for r in new_d:  # 密度: DOI、無ければ ISBN、無ければ資料番号（製品資料・予稿）か url
        s = psrcs[r.source_id]
        assert s.doi or s.isbn or s.doc_id or s.url, r.id
        assert s.authors and s.title and s.journal and (s.year or r.source_id in UNDATED_ORIGINALS)
        assert re.fullmatch(r"10\.\d{4,9}/\S+", s.doi) if s.doi else True
    dois = [s.doi.lower() for s in srcs.values() if s.doi]
    assert len(dois) == len(set(dois))  # 同じ DOI の出典を重ねない
    assert {"specialmetals2004", "nanmac2009", "coorstek2024", "chun2015kns", "gaganidze2023innumat"} <= set(psrcs)
    assert all(psrcs[i].doc_id and not psrcs[i].doi for i in
               ("specialmetals2004", "nanmac2009", "coorstek2024", "chun2015kns", "gaganidze2023innumat"))
    assert psrcs["iaea2022zr"].isbn == "978-92-0-109321-9"


def test_no_duplicate_of_konobeyev_or_zinkle():
    new, _, _ = ed()
    assert not [r for r in new if r.source_id in ("konobeyev2017", "zinkle1997")]
    keys = [(r.host_formula, r.element, r.source_id, r.value_eV, r.orientation, r.note) for r in new]
    assert len(keys) == len(set(keys))
    assert all(not r.recommendable for r in new)


def test_orientation_encoding():
    new, _, _ = ed()
    assert {r.orientation for r in new} <= {"resolved", "averaged", "minimum"}
    for r in new:
        if r.orientation == "resolved":
            assert "direction" in r.note, r.id
        assert r.verification in r.note
    med = [r for r in new if "MEDIAN" in r.note]
    assert sorted(r.value_eV for r in med) == [50.0, 57.4] and all(r.orientation == "averaged" for r in med)  # Beeler 2016 300/500 K


def _one(records, **kw):
    hits = [r for r in records if all(getattr(r, k) == v for k, v in kw.items())]
    assert len(hits) == 1, (kw, [r.id for r in hits])
    return hits[0]


def test_spot_values_ed():
    new, _, _ = ed()
    lucas = {(r.element, r.orientation): r for r in new if r.source_id == "lucas2005" and r.orientation != "resolved"}
    assert lucas[("C", "averaged")].value_eV == 19 and lucas[("Si", "averaged")].value_eV == 38
    assert lucas[("C", "averaged")].temperature_K == 300
    assert _one(new, source_id="lucas2005", element="C", value_eV=38).note.count("[111]") == 1
    nord = [r for r in new if r.source_id == "nordlund2006"]
    assert _one(nord, element="Fe", value_eV=17.0, orientation="resolved").uncertainty_eV == 1
    assert _one(nord, value_eV=44.8, orientation="averaged").uncertainty_eV == 0.4
    assert _one([r for r in new if r.source_id == "maury1978"], value_eV=42.0).orientation == "resolved"
    assert "<100>" in _one([r for r in new if r.source_id == "maury1978"], value_eV=42.0).note
    wang = {r.element: r for r in new if r.source_id == "wang2015" and r.orientation == "averaged"}
    assert wang["O"].value_eV == 28.9 and wang["Si"].value_eV == 70.5 and wang["O"].temperature_K == 0
    assert _one(new, source_id="debacker2016", value_eV=51.0).method == "evaluated"
    assert _one(new, source_id="nordlund2018natcommun", element="W").value_eV == 70


def test_siC_si35_is_only_what_the_source_says():
    new, _, _ = ed()
    s35 = [r for r in new if r.element == "Si" and r.host_formula == "SiC" and r.value_eV == 35]
    assert len(s35) == 1 and s35[0].source_id == "devanathan2000"
    assert s35[0].orientation == "minimum" and s35[0].method == "calculation" and "unconfirmed" in s35[0].note
    assert not [r for r in new if r.host_formula == "SiC" and r.method == "evaluated"]
    sic = {p.name: p for p in builtin_presets()}["SiC"]  # SiC プリセットは同じ組成で SRIM を使った論文の値の組（R37）
    assert {a.symbol: a.e_d for a in sic.atoms} == {"Si": 35.0, "C": 21.0}
    assert all("Miyagishi 2025" in a.ed_source and "devanathan" not in a.ed_source.lower() for a in sic.atoms)


def test_ysz_is_one_threshold_not_two_values():
    new, _, _ = ed()
    ysz = [r for r in new if r.source_id == "costantini2007"]
    assert len(ysz) == 1 and ysz[0].element == "O" and ysz[0].value_eV == 120
    assert "read two ways" in ysz[0].note and "not two independent" in ysz[0].note and "Zr/Y" in ysz[0].note
    assert not [r for r in new if r.element in ("Zr", "Y") and "Zr0.905" in (r.host_formula or "")]


def test_spot_values_density():
    new, recs, srcs = dens()
    kw = {"records": recs, "sources": srcs}
    ma = [r for r in new if r.id.startswith("density.fe69-65")]
    assert {r.value for r in ma} == {7.25, 7.2, 7.12}
    top, _ = recommend_param("density", formula=ma[0].host_formula, **kw)
    assert top.value == 7.25 and top.source_id == "specialmetals2004" and top.method == "spec"
    w25 = _one(new, host_formula="W75.239Re24.761")
    assert w25.value == 19.7 and w25.source_id == "nanmac2009"
    cvd = _one(new, host_formula="SiC", conditions="HR/LR grade")
    assert cvd.value == 3.21 and cvd.source_id == "coorstek2024" and cvd.verification == "A"
    assert _one(new, host_formula="SiC", conditions="used in SRIM").source_id == "huguetgarcia2015"
    # SiC の既定は従来どおり（標準の相の Snead 2017）
    sic, _ = recommend_param("density", formula="SiC", **kw)
    assert sic.id == "density.SiC.3c.snead"
    assert len(candidates("density", formula="SiC", **kw)) >= 10
    assert _one(new, host_formula="Fe88.74Cr9.63C0.510Mn0.405W0.333V0.219N0.119Ta0.037").value == 7.75


def test_alloy_presets_only_with_composition_and_density_sources():
    ps = {m.name: m for m in builtin_presets()}
    names = list(ps)
    assert names[:8] == ["SiO2", "Al2O3", "YAG", "mullite", "8YSZ", "F82H", "W", "SiC"]
    assert names[8:] == ["MA956", "PM2000", "MA957", "EUROFER97", "W-3Re"]
    for n in ("V-4Cr-4Ti", "Zircaloy-4", "9Cr-ODS", "W-25Re", "W-5Re"):
        assert n not in ps  # 密度か組成の A/B 出典がそろわない
    new, recs, srcs = dens()
    pr, ps_src = load_params(cache_path=NO_CACHE)
    ed_recs, ed_src = load_db(cache_path=NO_CACHE)
    want = {"MA956": 7.25, "PM2000": 7.18, "MA957": 7.62, "EUROFER97": 7.75, "W-3Re": 19.4}
    for n, d in want.items():
        m = ps[n]
        assert m.density == d and m.density_source
        rec, _ = recommend_param("density", formula=m.formula, records=pr, sources=ps_src)
        assert rec.value == d and rec.verification in ("A", "B")
        for a in m.atoms:  # E_d は材料ライブラリと同じ道筋（微量元素は母相 Fe の値を流用、本人決定 2026-12-11）
            r = {x.element: x for x in recommend(parse_formula(m.formula), ed_recs, ed_src, "element_only")}[a.symbol]
            assert r.record is not None and a.e_d == r.record.value_eV
            assert r.record.source_id == "konobeyev2017"
        assert "composition" in m.note
    assert {a.symbol for a in ps["W-3Re"].atoms} == {"W", "Re"}
