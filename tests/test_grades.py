"""おすすめ度（S・A・B・C・D・F、R36→R37）の規則・並び・データ・移行・バッジ。"""
import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest

from srim_studio.core.ed import load_db, recommend
from srim_studio.core.ed.model import EdRecord, assign_ed_grades, legacy_keys
from srim_studio.core.elements import parse_formula
from srim_studio.core.grades import RECOMMENDABLE, GradeInput, grade_all, grade_one
from srim_studio import i18n
from srim_studio.core.materials import builtin_presets
from srim_studio.core.params import candidates, load_params, recommend_param
from srim_studio.core.params.model import ParamRecord, assign_param_grades

NO_CACHE = Path("nonexistent")
DATA = Path(__file__).resolve().parent.parent / "srim_studio" / "core"


def gi(value, source="s0", verification="A", method="handbook", **kw):
    return GradeInput(group=("density", "X", "p"), source=source, value=value, verification=verification,
                      method=method, **kw)


# ---- 規則（1 つずつ） ------------------------------------------------------------------------
def test_s_needs_top_method_and_two_independent_within_half_percent():
    x = gi(3.997, method="evaluated")
    assert grade_one(x, [gi(3.999, "s1"), gi(3.990, "s2")])[0] == "S"
    assert grade_one(replace(x, method="xray_calc"), [gi(3.999, "s1"), gi(3.990, "s2")])[0] == "S"
    assert grade_one(x, [gi(3.999, "s1")])[0] == "A"  # 1 件だけ
    assert grade_one(x, [gi(3.999, "s1"), gi(3.999, "s1")])[0] == "A"  # 同じ出典は 1 件
    assert grade_one(x, [gi(3.999, "s0"), gi(3.990, "s0")])[0] == "B"  # 自分と同じ出典は独立でない
    assert grade_one(replace(x, method="handbook"), [gi(3.999, "s1"), gi(3.990, "s2")])[0] == "A"  # 便覧は A まで


def test_a_needs_one_independent_within_one_percent():
    x = gi(2.33)
    assert grade_one(x, [gi(2.35, "s1")])[0] == "A"  # 0.86%
    assert grade_one(x, [gi(2.36, "s1")])[0] == "B"  # 1.3%
    assert grade_one(replace(x, method="calculation"), [gi(2.33, "s1")])[0] == "B"  # 計算値は B まで


def test_b_single_source_read_in_original():
    g, why = grade_one(gi(5.0), [])
    assert g == "B" and "原文" in why


def test_c_secondary_only_and_srim_default():
    assert grade_one(gi(5.0, verification="B"), [gi(5.0, "s1"), gi(5.0, "s2")])[0] == "C"
    g, why = grade_one(gi(5.0, method="srim_default"), [gi(5.0, "s1"), gi(5.0, "s2")])
    assert g == "C" and "SRIM" in why


def test_d_snippet_derived_unverified_and_far_from_room_temperature():
    assert grade_one(gi(5.0, verification="C"), [])[0] == "D"
    assert grade_one(gi(5.0, verification=""), [])[0] == "D"
    g, why = grade_one(gi(2.285, method="derived"), [])
    assert g == "D" and why == "文献の数値から換算した値"
    g, why = grade_one(gi(7.697, method="xray_calc", temperature_K=1189), [])
    assert g == "D" and "1189 K" in why
    assert grade_one(gi(5.0, temperature_K=298.15), [])[0] == "B"  # 室温付近は対象外


def test_f_contradicted_by_better_data_only_when_checked():
    peers = [gi(2.65, "hom"), gi(2.649, "hom")]
    g, why = grade_one(gi(2.32, "srim", check_wrong=True), peers)
    assert g == "F" and "2.6495" in why and "12%" in why
    assert grade_one(gi(2.32, "srim", check_wrong=False), peers)[0] == "B"  # E_d などは F を自動で付けない
    assert grade_one(gi(2.60, "x", check_wrong=True), peers)[0] == "B"  # 2% 差は F にしない
    # 確度 B だけの相手では F にしない
    assert grade_one(gi(2.32, "x", check_wrong=True), [gi(2.65, "y", verification="B")])[0] == "B"


def test_peers_exclude_srim_c_derived_and_hot_values():
    x = gi(3.21, method="evaluated")
    weak = [gi(3.21, "srim", method="srim_default"), gi(3.21, "c", verification="C"),
            gi(3.21, "d", method="derived"), gi(3.21, "hot", temperature_K=900)]
    assert grade_one(x, weak)[0] == "B"


def test_override_wins_with_reason():
    assert grade_one(gi(5.0, override="F", override_reason="誤り"), [gi(5.0, "s1"), gi(5.0, "s2")]) == ("F", "誤り")
    assert grade_one(gi(5.0, verification="C", override="B"), [])[0] == "B"
    assert grade_one(gi(5.0, override="Z"), [])[0] == "B"  # 知らない文字は無視


def test_grade_all_groups_by_key():
    a = GradeInput(("density", "SiO2", "alpha-quartz"), "s0", 2.65, "A", "evaluated")
    b = GradeInput(("density", "SiO2", "alpha-cristobalite"), "s1", 2.65, "A", "evaluated")
    assert grade_all([a, b]) == [grade_one(a, []), grade_one(b, [])]


# ---- 並びとおすすめ --------------------------------------------------------------------------
def prec(rid, value, grade_kw, method="handbook", note="default_phase", source="s0", phase="p"):
    return ParamRecord(rid, "density", None, "Zz", "相", "phase", "", value, "g/cm3", None, method, source, "", note,
                       "t", "", phase=phase, **grade_kw)


def test_param_order_grade_then_method_and_c_f_never_recommended():
    recs = assign_param_grades([
        prec("hand", 5.00, {"verification": "B"}, method="handbook"),
        prec("ev", 5.01, {"verification": "A"}, method="evaluated", source="s1"),
        prec("xr", 5.00, {"verification": "A"}, method="xray_calc", source="s2"),
        prec("snip", 5.0, {"verification": "C"}, method="evaluated", source="s3"),
        prec("bad", 9.0, {"verification": "A", "grade_override": "F"}, method="evaluated", source="s4")])
    g = {r.id: r.grade for r in recs}
    assert g == {"hand": "C", "ev": "S", "xr": "S", "snip": "D", "bad": "F"}
    order = [r.id for r in candidates("density", formula="Zz", records=recs, sources={})]
    assert order[:3] == ["ev", "xr", "hand"] and order[-2:] == ["snip", "bad"]
    rec, why = recommend_param("density", formula="Zz", records=recs, sources={})
    assert rec.id == "ev" and "おすすめ度 S・" in why
    only_bad = [r for r in recs if r.grade in ("D", "F")]
    rec, why = recommend_param("density", formula="Zz", records=only_bad, sources={})
    assert rec is None and "D・F" in why


def test_default_phase_still_beats_grade():
    """別の相（例 SiO2 のクリストバライト）を、おすすめ度が高いだけで選ばない。"""
    recs = assign_param_grades([
        prec("other", 2.33, {"verification": "A"}, method="evaluated", note="", phase="crist", source="s1"),
        prec("other2", 2.331, {"verification": "B"}, method="xray_calc", note="", phase="crist", source="s2"),
        prec("std", 2.65, {"verification": "A"}, phase="quartz", source="s3")])
    assert {r.id: r.grade for r in recs}["other"] == "A"
    assert recommend_param("density", formula="Zz", records=recs, sources={})[0].id == "std"


def test_ed_recommend_skips_c_and_f():
    recs, srcs = load_db(cache_path=NO_CACHE)
    fe = next(r for r in recs if r.id == "konobeyev2017-Fe")
    assert recommend({"Fe": 1}, recs, srcs)[0].record.id == fe.id
    demoted = assign_ed_grades([replace(r, grade_override="F", grade_override_reason="test") if r.id == fe.id else r
                                for r in recs])
    got = recommend({"Fe": 1}, demoted, srcs)[0]
    assert got.record is None or got.record.grade in RECOMMENDABLE


def test_no_recommendation_is_c_or_f_anywhere():
    recs, srcs = load_db(cache_path=NO_CACHE)
    precs, psrc = load_params(cache_path=NO_CACHE)
    hosts = {r.host_formula for r in precs if r.param == "density"}
    for h in hosts:
        rec, _ = recommend_param("density", formula=h, records=precs, sources=psrc)
        assert rec is None or rec.grade in RECOMMENDABLE, h
    for m in builtin_presets():
        for x in recommend(parse_formula(m.formula), recs, srcs, "auto"):
            assert x.record is None or x.record.grade in RECOMMENDABLE


# ---- データ（相別調査） ---------------------------------------------------------------------
def phase_recs():
    precs, psrc = load_params(cache_path=NO_CACHE)
    return [r for r in precs if r.added_by == "density phase study TM00_CS01"], precs, psrc


def test_phase_study_counts():
    new, _, _ = phase_recs()
    assert len(new) == 81  # data-ready 83 行 − check_only 1（ALD HfO2 の δ）− 絶対値なし 1（熱酸化膜 +3%）
    # 孫引き確認（2026-12-11）で原典を読んだ 13 件を B→A、2026-12-12 に本人取得の原典でさらに 22 件を B→A
    assert Counter(r.verification for r in new) == {"A": 57, "B": 23, "C": 1}
    assert Counter(r.grade for r in new) == {"S": 6, "A": 17, "B": 33, "C": 17, "D": 8}
    assert not [r for r in new if r.host_formula == "HfO2" and r.unit != "g/cm3"]
    assert {r.method for r in new} <= {"xray_calc", "experiment", "handbook", "spec", "derived", "calculation"}


def test_phase_study_c_records_and_reasons():
    new, _, _ = phase_recs()
    c = {(r.host_formula, r.phase): r for r in new if r.grade == "D"}
    assert set(c) == {("SiO2", "beta-quartz"), ("SiO2", "beta-cristobalite"), ("SiO2", "high tridymite"),
                      ("SiC", "amorphous"), ("Si", "amorphous"), ("Fe", "gamma-Fe (fcc)"), ("Zr", "beta-Zr (bcc)"),
                      ("W", "beta-W (A15) film")}   # 4H-SiC は 2026-12-12 に帰属の誤りと決着し hidden（D から外れた）
    assert all(not r.hidden for r in c.values())
    assert c[("Si", "amorphous")].value == 2.285 and c[("Si", "amorphous")].grade_reason == "文献の数値から換算した値"
    assert c[("SiC", "amorphous")].value == 2.88 and c[("SiC", "amorphous")].method == "derived"
    assert c[("Fe", "gamma-Fe (fcc)")].temperature_K == 1189
    assert c[("W", "beta-W (A15) film")].verification == "C"


def test_sio2_dictionary_value_is_f_and_cristobalite_stands_alone():
    _, precs, _ = phase_recs()
    d = next(r for r in precs if r.id == "density.SiO2.srim-dict")
    assert d.grade == "F" and "α 石英" in d.grade_reason and d.phase == "alpha-quartz"
    # 手の上書きが無くても、規則だけで F になる
    assert next(r for r in assign_param_grades([replace(r, grade_override="") for r in precs])
                if r.id == d.id).grade == "F"
    crist = [r for r in precs if r.host_formula == "SiO2" and r.phase == "alpha-cristobalite"]
    assert len(crist) == 3 and all(r.grade in RECOMMENDABLE for r in crist)


def test_phase_study_sources_deduplicated():
    new, _, psrc = phase_recs()
    by_src = Counter(r.source_id for r in new)
    assert by_src["wyckoff1963"] == 6 and by_src["peterson1991"] == 2 and by_src["burchell2009ornl"] == 5
    assert {r.locator for r in new if r.source_id == "peterson1991"} == {"Table 2 p.1456"}
    assert {r.via_locator for r in new if r.source_id == "peterson1991"} == {
        "COD 9001364（格子定数から計算）", "COD 9001365（格子定数から計算）"}
    for r in new:
        s = psrc[r.source_id]
        assert s.doi or s.isbn or s.doc_id or s.url, r.id
        assert s.authors and s.journal and s.year
    dois = [s.doi.lower() for s in psrc.values() if s.doi]
    assert len(dois) == len(set(dois))
    raw = json.loads((DATA / "ed/data/sources.json").read_text(encoding="utf-8"))
    used = set()
    for f in ("params/data/phase2026_density.json", "params/data/literature2026_density.json",
              "params/data/density.json", "ed/data/literature2026_ed.json", "ed/data/srim_usage.json"):
        used |= {r[k] for r in json.loads((DATA / f).read_text(encoding="utf-8"))
                 for k in ("source_id", "via_source_id") if r.get(k)}  # 孫引きの経路の二次文献も使っている
    lib = json.loads((DATA / "data/library.json").read_text(encoding="utf-8"))["entries"]
    comp_ids = {e["composition"][k] for e in lib for k in ("source_id", "via_source_id") if e["composition"].get(k)}
    assert comp_ids <= {s["id"] for s in raw}  # ライブラリの組成の出典（ジルカロイ・A533B・K3・K4）
    used |= comp_ids
    new_ids = {s["id"] for s in raw} - {s["id"] for s in raw[:52]}
    assert new_ids <= used  # 使わない出典を足していない


def test_same_cell_is_not_counted_as_agreement():
    _, precs, _ = phase_recs()
    m = next(r for r in precs if r.id == "density.ZrO2.monoclinic.xray")
    assert m.grade == "A" and "1 件" in m.grade_reason  # Howard 1988 は同じセル。Suzuki-Muresan 2010 だけ数える


def test_316l_entered_by_name():
    new, _, _ = phase_recs()
    r = [x for x in new if x.host_formula == "316L"]
    assert len(r) == 2 and all("組成の出典" in x.note for x in r)


# ---- 移行 -----------------------------------------------------------------------------------
@pytest.mark.parametrize("name", ["ed/data/konobeyev2017_table4.json", "ed/data/zinkle1997_table3.json",
                                  "ed/data/literature2026_ed.json", "params/data/density.json",
                                  "params/data/binding.json", "params/data/mass.json",
                                  "params/data/literature2026_density.json", "params/data/phase2026_density.json"])
def test_confidence_migrated_to_verification(name):
    rows = json.loads((DATA / name).read_text(encoding="utf-8"))
    assert all("confidence" not in r for r in rows)
    assert all(r["verification"] in ("A", "B", "C") for r in rows)


def test_legacy_confidence_key_is_read():
    assert legacy_keys({"id": "x", "confidence": "B"}) == {"id": "x", "verification": "B"}
    assert legacy_keys({"id": "x", "confidence": "B", "verification": "A"})["verification"] == "A"
    r = EdRecord(**{k: v for k, v in legacy_keys({
        "id": "x", "element": "Fe", "value_eV": 40.0, "uncertainty_eV": None, "host_kind": "element",
        "host_formula": None, "method": "evaluated", "method_detail": "", "orientation": "averaged",
        "temperature_K": None, "source_id": "s", "locator": "", "note": "", "added_by": "", "added_on": "",
        "confidence": "B"}).items()})
    assert r.verification == "B"


def test_astm_chain_not_counted_as_independent():
    recs, _ = load_db(cache_path=NO_CACHE)
    fe = {r.id: r for r in recs}
    assert fe["konobeyev2017-Fe"].grade == "B" and "ASTM" in fe["konobeyev2017-Fe"].grade_reason


def test_existing_records_keep_their_verification():
    recs, _ = load_db(cache_path=NO_CACHE)
    assert {r.verification for r in recs if r.source_id in ("konobeyev2017", "zinkle1997")} == {"A"}
    assert all(r.grade in ("S", "A", "B") for r in recs if r.source_id in ("konobeyev2017", "zinkle1997"))
    precs, _ = load_params(cache_path=NO_CACHE)
    v = {r.id: r.verification for r in precs}
    assert v["density.W.pdg"] == "B" and v["density.V.pdg"] == "A" and v["density.8YSZ.ingel"] == "A"
    assert all(r.grade == "C" for r in precs if r.param in ("e_lattice", "e_surface", "ion_mass"))


def test_eurofer_composition_marked_assumed():
    p = next(m for m in builtin_presets() if m.name == "EUROFER97")
    assert p.note.startswith("組成のおすすめ度 D：V は仮定")
    raw = json.loads((DATA / "data/presets.json").read_text(encoding="utf-8"))
    e = next(x for x in raw if x["name"] == "EUROFER97")
    assert e["composition_grade"] == "D" and "V は仮定" in i18n.t("presetdata.material.EUROFER97.grade_reason")


def test_eurofer_assumption_reaches_the_inspector(backend):
    mid = next(m.id for m in backend.ws.materials.values() if m.name == "EUROFER97")
    backend.select("material", mid, "single")
    assert "V は仮定" in backend.inspector["note"]


# ---- R37: 6 段（S・A・B・C・D・F）への付け替え ------------------------------------------------
def test_legacy_grades_shift_one_step():
    from srim_studio.core.grades import GRADES, LEGACY_GRADES, NOT_RECOMMENDED, migrate_grade
    assert GRADES == ("S", "A", "B", "C", "D", "F")
    assert [migrate_grade(g) for g in ("SS", "S", "A", "B", "C", "F")] == ["S", "A", "B", "C", "D", "F"]
    assert migrate_grade("") == "" and migrate_grade("Z") == "Z"
    assert set(LEGACY_GRADES.values()) == set(GRADES)
    assert RECOMMENDABLE == {"S", "A", "B", "C"} and NOT_RECOMMENDED == {"D", "F"}


def test_bundled_data_uses_new_letters_only():
    from srim_studio.core.grades import GRADES
    for f in ("ed/data/konobeyev2017_table4.json", "ed/data/literature2026_ed.json", "ed/data/zinkle1997_table3.json",
              "params/data/density.json", "params/data/phase2026_density.json", "params/data/literature2026_density.json"):
        for r in json.loads((DATA / f).read_text(encoding="utf-8")):
            assert r.get("grade_override", "") in ("",) + GRADES and r.get("grade_override") != "SS", (f, r["id"])
    overrides = {r.id: r.grade for r in load_db(cache_path=NO_CACHE)[0] if r.grade_override}
    # 旧 A（ASTM の連鎖）→ B。D は h-BN 単層のスパッタしきい（バルクの E_d ではないので参考だけ）
    assert set(overrides.values()) == {"B", "D"}
    assert {i for i, g in overrides.items() if g == "D"} == {"lit.bn.N.kotakoski2010.monolayer-sputter"}
    precs, _ = load_params(cache_path=NO_CACHE)
    # SiO2 辞書値 F、β 石英 旧 C → D。C は W-1Re・W-5Ta の理想混合の目安（材料ライブラリ不足値の調査）
    assert {r.grade for r in precs if r.grade_override} == {"F", "D", "C"}
    assert {r.id for r in precs if r.grade_override == "C"} == {"density.w99-01re0-987.derived", "density.w95ta5.derived"}
