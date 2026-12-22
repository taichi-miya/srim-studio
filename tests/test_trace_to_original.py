"""孫引き確認（01_設計/2026-12-11_孫引き確認_TM00_CS01.md）を当てたあとの DB（scripts/apply_trace_to_original.py）。"""
from pathlib import Path

import pytest

from srim_studio.core.candinfo import ed_info, ed_tags, param_info, param_tags
from srim_studio.core.ed import load_db, recommend
from srim_studio.core.params import candidates, cite_param, load_params, recommend_param

NO_CACHE = Path("nonexistent")
# 値を最初に見つけた二次文献（これ自身の値でない記録の source にはしない）
SECONDARY = {"vajda2004", "nordlund2006", "chun2015kns", "bhadeshia1997", "walker2009", "gaganidze2023innumat",
             "huguetgarcia2015", "ioffe_sic", "yuan2017"}
# source_id を原典に付け替えた記録 → (原典, 原典の DOI, 経由した二次文献)
REMAPPED = {
    "lit.fe.Fe.nordlund2006.averaged": ("astm_e693_94", "", "nordlund2006"),
    "lit.v.V.vajda2004.minimum": ("millerchaplin1974", "10.1080/00337577408232154", "vajda2004"),
    "lit.mo.Mo.vajda2004.minimum": ("zagurban1983", "10.1002/pssa.2210760133", "vajda2004"),
    "density.fe88-74cr9-63c0-510mn0-405w0.rt.lit2026": ("tavassoli_disdc2004", "", "chun2015kns"),
    "density.fe69-65cr20-12al9-21ti0-437o.lit2026": ("inco_ma956", "", "bhadeshia1997"),
    "density.fe69-65cr20-12al9-21ti0-437o.lit2026.2": ("regle1994", "", "bhadeshia1997"),
    "density.fe83-40cr14-86ti1-153o0-198m.lit2026": ("regle1994", "", "bhadeshia1997"),
    "density.fe69-31cr18-98al10-59ti0-543.plansee-spec.lit2026": ("plansee_pm2000", "", "walker2009"),
    "density.w.astm-b311.lit2026": ("hirai2017", "10.1016/j.fusengdes.2017.07.009", "gaganidze2023innumat"),
    "density.sic.fiber.lit2026": ("bunsell2006", "10.1007/s10853-006-6566-z", "huguetgarcia2015"),
    "density.sic.fiber.lit2026.2": ("bunsell2006", "10.1007/s10853-006-6566-z", "huguetgarcia2015"),
    "density.sic.3c.ioffe_sic": ("taylorjones1960", "", "ioffe_sic"),
    "density.sic.3c.ioffe_sic.2": ("kern1969", "10.1016/b978-0-08-006768-1.50007-3", "ioffe_sic"),
    "density.sic.4h.ioffe_sic": ("gomesdemesquita1967", "10.1107/S0365110X67003275", "ioffe_sic"),
}
# 原典の本文・表で一致し A にした 20 件
TO_A = {"lit.fe.Fe.maury1976.100", "lit.fe.Fe.maury1976.110", "lit.fe.Fe.maury1976.111",
        "lit.y4zr3o12.Zr.mohan2020.111", "lit.y4zr3o12.Zr.mohan2020.111.2", "lit.y4zr3o12.Y.mohan2020.110",
        "lit.y4zr3o12.O.mohan2020.minimum", "density.sio2.alpha-cristobalite.downs1994",
        "density.sio2.stishovite.sugiyama1987", "density.al2o3.gamma-alumina.luo2021",
        "density.hfo2.orthorhombic-i.suyama1987", "density.y2o3.cubic-c-type.ferreira2005",
        "density.mgal2o4.spinel.peterson1991", "density.mgal2o4.spinel.peterson1991.2",
        *(f"density.{c}.{p}.lim2022" for c in ("zr0-97y0-06o2-03", "zr0-96y0-08o2-04", "zr0-95y0-1o2-05")
          for p in ("tetragonal", "cubic"))}
CU = "lit.cu.Cu.urban1981.minimum"
MA956_DUP, MA956_A = "density.fe69-65cr20-12al9-21ti0-437o.lit2026", "density.fe69-65cr20-12al9-21ti0-437o.product.lit2026"


@pytest.fixture(scope="module")
def db():
    ed, src = load_db(cache_path=NO_CACHE)
    params, psrc = load_params(cache_path=NO_CACHE)
    return {r.id: r for r in ed}, src, {r.id: r for r in params}, params, psrc


def _rec(db, rid):
    ed, _, par, _, _ = db
    return ed.get(rid) or par[rid]


def test_sources_resolve_to_originals(db):
    _, src, _, _, _ = db
    for rid, (orig, doi, _) in REMAPPED.items():
        r = _rec(db, rid)
        assert r.source_id == orig, rid
        s = src[orig]
        assert s.doi.lower() == doi.lower(), rid
        assert s.doi or s.doc_id, rid  # DOI の無い原典は資料番号で特定する
    # 確度 B の記録（原文で確かめていない値）は、二次文献を出典にしない
    ed, _, par, _, _ = db
    assert not [r.id for r in [*ed.values(), *par.values()] if r.verification == "B" and r.source_id in SECONDARY]
    # 原典の書誌（追加・修正）
    assert src["zagurban1983"].journal == "Phys. Status Solidi A 76 (1983) 285-295"
    assert src["wright1981"].authors == "Wright, A. F.; Lehmann, M. S."
    assert src["peterson1991"].authors.startswith("Peterson, R. C.") and "1455-1458" in src["peterson1991"].journal


def test_via_trail_present(db):
    _, src, _, _, _ = db
    for rid, (_, _, via) in REMAPPED.items():
        r = _rec(db, rid)
        assert r.via_source_id == via and r.via_locator, rid
        assert via in src
    r = _rec(db, "lit.fe.Fe.maury1976.100")
    assert (r.source_id, r.via_source_id, r.via_locator) == ("maury1976", "nordlund2006", "Table 1")
    assert _rec(db, "lit.al2o3.O.pells1983.minimum-orientation-not-").via_source_id == "yuan2017"
    cod = _rec(db, "density.sio2.moganite.heaney2001")
    assert cod.source_id == "heaney2001" and cod.via_locator.startswith("COD 9002648") and cod.locator == "original not checked"
    cod = _rec(db, "density.sio2.coesite.angel2003")   # 2026-12-12 に原典で確認：場所は原典、経路は残す
    assert cod.via_locator.startswith("COD 9007161") and cod.locator == "Table 2 p.170"
    assert _rec(db, "density.8YSZ.ingel").via_source_id == "ghazanfari2017"
    # 孫引きでない（はじめから原典の抄録・便覧を読んだ）記録には経路を付けない
    assert not _rec(db, "density.Fe.pdg").via_locator and not _rec(db, "lit.sic.C.devanathan2000.minimum").via_locator
    info = ed_info(r, src["maury1976"], via_src=src["nordlund2006"])
    assert {"label": "経由（孫引き）", "text": "Nordlund 2006, Table 1"} in info["rows"]


def test_verification_upgrades_and_unverified(db):
    ed, _, par, _, _ = db
    for rid in TO_A:
        r = _rec(db, rid)
        assert r.verification == "A" and "[A]" in r.note and "[B]" not in r.note, rid
    assert sum(r.verification == "A" for r in [*ed.values(), *par.values()] if r.via_locator or r.id in TO_A) >= 20
    # 原典未確認：値も確度 B もそのまま、出典は原典、注記で知らせる
    r = _rec(db, "density.w.astm-b311.lit2026")
    assert (r.value, r.verification, r.source_id) == (19.0, "B", "hirai2017") and "原典未確認" in r.note
    assert r.locator == "original not checked"
    assert "原典未確認" in _rec(db, "lit.fe.Fe.nordlund2006.averaged").note


def test_mismatch_flagged_but_value_kept(db):
    ed, src, _, _, _ = db
    r = ed[CU]
    assert r.value_eV == 19.0 and r.temperature_K == 4.2 and r.verification == "B" and r.source_id == "urban1981"
    assert "16.5 eV（10 K）" in r.needs_check and "17.5 eV（70 K）" in r.needs_check
    assert r.grade == "D" and r.grade_reason.startswith("要確認：")
    assert {"text": "要確認", "kind": "check", "tip": r.needs_check} in ed_tags(r, src.get(r.source_id))
    assert any(row["label"] == "要確認" for row in ed_info(r, src.get(r.source_id))["rows"])
    recs = recommend({"Cu": 1.0}, list(ed.values()), src)
    assert recs[0].record is None or recs[0].record.id != CU


def test_note_fixes(db):
    mo = _rec(db, "lit.mo.Mo.vajda2004.minimum")
    assert "800 K" in mo.note and "550 K" not in mo.note and mo.value_eV == 34.5
    assert "30-35" in _rec(db, "lit.fe.Fe.maury1976.110").note
    barry = _rec(db, "lit.sic.C.barry1991.minimum")
    assert "C/Si" in barry.note and barry.value_eV == 21.8 and barry.source_id == "barry1991"
    sic4h = _rec(db, "density.sic.4h.ioffe_sic")   # 2026-12-12 に原典で帰属の誤りと決着 → 候補に出さない
    assert sic4h.hidden and not sic4h.needs_check and "6H" in sic4h.note and sic4h.verification == "B"


def test_temperatures_in_kelvin(db):
    _, _, _, _, psrc = db
    bq = _rec(db, "density.sio2.beta-quartz.wright1981")
    assert bq.temperature_K == pytest.approx(863.15) and "unconfirmed" not in bq.conditions
    t = next(x for x in param_tags(bq, psrc.get(bq.source_id)) if x["kind"] == "temperature")
    assert t["text"] == "863 K"
    assert any(row["label"] == "温度" and row["text"].startswith("863.15 K") for row in param_info(bq, None)["rows"])
    assert bq.grade == "D" and "863 K" in bq.grade_reason
    assert _rec(db, "lit.mo.Mo.vajda2004.minimum").temperature_K == 70.0
    assert _rec(db, "density.sic.amorphous.jiang2004").temperature_K == 295.0
    assert _rec(db, "density.mgal2o4.spinel.peterson1991").temperature_K == 293.0


def test_ma956_duplicate_hidden(db):
    _, _, par, params, psrc = db
    dup = par[MA956_DUP]
    assert dup.hidden and dup.value == 7.2 and dup.same_data_as == MA956_A
    f = par[MA956_A].host_formula
    ids = [r.id for r in candidates("density", formula=f, records=params, sources=psrc)]
    assert MA956_A in ids and MA956_DUP not in ids
    rec, _ = recommend_param("density", formula=f, records=params, sources=psrc)
    assert rec is not None and rec.id != MA956_DUP


def test_undated_original_label_has_no_year_zero(db):
    _, _, par, _, psrc = db
    r = par["density.fe69-31cr18-98al10-59ti0-543.plansee-spec.lit2026"]
    assert cite_param(r, psrc) == "Plansee original not checked"


# 2026-12-12 追記：本人が取った原典 28 本で確かめた 34 件（33 件 A、4H は帰属の誤りで候補から外す）
ADD_A_1212 = {
    "lit.sic.C.li2019.minimum", "lit.sic.Si.li2019.minimum", "lit.sic.C.li2019.averaged-over-2-wyckoff-",
    "lit.sic.Si.li2019.averaged-over-2-wyckoff-", "lit.sic.C.barry1991.minimum", "lit.fe.Fe.lucasson1962.minimum",
    "lit.al2o3.O.arnold1960.minimum-orientation-not-", "lit.al2o3.Al.arnold1960.minimum-orientation-not-",
    "density.8YSZ.ingel", "density.sic.fiber.lit2026", "density.sic.fiber.lit2026.2",
    "density.sio2.alpha-cristobalite.pluth1985", "density.sio2.tridymite.graetsch2009", "density.sio2.coesite.angel2003",
    "density.al2o3.corundum.schreyer2014", "density.al2o3.corundum.maslen1993", "density.al2o3.corundum.leszczynski1994",
    "density.gan.wurtzite.leszczynski1994", "density.zro2.monoclinic.howard1988",
    "density.zro2.monoclinic.suzukimuresan2010", "density.zro2.cubic.katz1971", "density.hfo2.monoclinic.ruh1970",
    "density.fe.gamma-fe-fcc.basinski1955", "density.w.alpha-w-bcc.dubrovinsky1997", "density.v.bcc.straumanis1959",
    "density.ti.beta-ti-bcc.levinger1953", "density.mgal2o4.spinel.redfern1999", "density.ga2o3.beta-ga2o3.ahman1996",
    "density.ga2o3.alpha-ga2o3.marezio1967", "density.si3n4.beta-si3n4.duboulay2004",
    "density.bn.hexagonal.kurakevych2007", "density.b4c.b4c.clark1943", "density.ceo2.fluorite.artini2015"}


def test_addendum_20261212_originals_read(db):
    assert len(ADD_A_1212) == 33
    for rid in ADD_A_1212:
        r = _rec(db, rid)
        assert r.verification == "A" and "[A]" in r.note and "原典未確認" not in r.note, rid
        assert r.locator and r.locator != "original not checked", rid
    # 値を直した 3 件（原典のセル・モル体積から計算し直し）
    assert _rec(db, "density.fe.gamma-fe-fcc.basinski1955").value == 7.648        # kX → Å の換算漏れ（前 7.697）
    assert "3.6394 kX" in _rec(db, "density.fe.gamma-fe-fcc.basinski1955").conditions
    assert _rec(db, "density.al2o3.corundum.leszczynski1994").value == 3.989      # 前 3.986（NIST の表）
    assert _rec(db, "density.w.alpha-w-bcc.dubrovinsky1997").value == 19.258      # 前 19.261（COD の a）
    # 要注意だった問い
    li = _rec(db, "lit.sic.Si.li2019.minimum")
    assert li.value_eV == 41.0 and "方位を示していない" in li.note and "41.5" in li.note
    barry = _rec(db, "lit.sic.C.barry1991.minimum")
    assert barry.element == "C" and barry.uncertainty_eV == 1.5 and "C と確認" in barry.note
    fe = _rec(db, "lit.fe.Fe.lucasson1962.minimum")
    assert fe.value_eV == 17.0 and "T_d = 16 eV" in fe.note and "24 eV" in fe.note and fe.via_source_id == "nordlund2006"
    assert "2 通りの読み" in _rec(db, "lit.al2o3.O.arnold1960.minimum-orientation-not-").note
    assert "MX-1" in _rec(db, "density.sio2.tridymite.graetsch2009").phase_en
    # Cu 19 eV（Urban & Yoshida 1981）は原典が無く未決着のまま
    assert _rec(db, CU).needs_check and _rec(db, CU).verification == "B"


def test_sic_4h_attribution_settled_and_hidden(db):
    _, _, par, params, psrc = db
    ids = [r.id for r in candidates("density", formula="SiC", records=params, sources=psrc)]
    assert "density.sic.4h.ioffe_sic" not in ids and "density.sic.6h.capitani2007" in ids
    rec, _ = recommend_param("density", formula="SiC", records=params, sources=psrc)
    assert rec is not None and rec.id != "density.sic.4h.ioffe_sic"
