"""材料ライブラリ不足値の文献調査（2026-12-11、scripts/import_library_gap_study.py）で足した記録の検証。

E_d 21・密度 21・出典 25・組成 5。確度（A/B/C）と recommendable=False は調査のまま。h-BN 単層の値は参考だけ。
鋼の微量 N・ODS の O の元素の E_d の行は入れていない（母相の値を流用する規則で選ぶ。本人決定 2026-12-11）。
"""
from collections import Counter
from pathlib import Path

from srim_studio.core.ed import load_db, recommend, search
from srim_studio.core.elements import parse_formula
from srim_studio.core.params import load_params

NO_CACHE = Path("nonexistent")
GAP = "library gap study TM00_CS01"
NEW_SOURCES = {"horita2021", "xiao2009", "ionascut2002", "nord2003", "hauck2024", "jin2024arxiv", "xi2018",
               "vanvechten1977", "rahman2021", "kotakoski2010", "bui2023arxiv", "wang2024cpb", "tanaka2021jcsj",
               "ray1980", "bowman1972", "blumenthal1949", "lityagina1992", "dorrian1969", "deng2015", "ati_316ln",
               "ati_zr2015", "astm_a533_16", "aries_vprop", "hsiung2010", "kasada2007"}


def test_counts_and_verification():
    recs, srcs = load_db(cache_path=NO_CACHE)
    precs, _ = load_params(cache_path=NO_CACHE)
    ed = [r for r in recs if r.added_by == GAP]
    dens = [r for r in precs if r.added_by == GAP]
    assert len(ed) == 21 and len(dens) == 21
    assert Counter(r.verification for r in ed) == {"A": 12, "B": 8, "C": 1}
    assert {r.verification for r in dens} <= {"A", "B"}
    assert NEW_SOURCES <= set(srcs) and len(NEW_SOURCES) == 25
    assert all(not r.recommendable for r in ed)
    assert all(r.temperature_K is None or r.temperature_K >= 0 for r in ed + dens)
    assert next(r for r in precs if r.id == "density.316ln.ati2014").temperature_K == 295.15


def test_no_element_n_or_o_for_steels():
    recs, _ = load_db(cache_path=NO_CACHE)
    assert not [r for r in recs if r.added_by == GAP and r.element in ("N", "O") and r.host_kind != "compound"]


def test_hbn_monolayer_is_reference_only():
    recs, srcs = load_db(cache_path=NO_CACHE)
    r = next(x for x in recs if x.id == "lit.bn.N.kotakoski2010.monolayer-sputter")
    assert not r.recommendable and r.grade == "D" and "バルク" in r.grade_reason_ja
    assert r in search(recs, srcs, element="N")           # 候補一覧には参考として出る
    for f in ("BN", "AlN", "GaN"):                        # 推薦には使わない（N は要入力のまま）
        n = next(x for x in recommend(parse_formula(f), recs, srcs, "auto") if x.element == "N")
        assert n.record is None or n.record.added_by != GAP


def test_duplicate_calculation_is_hidden():
    recs, srcs = load_db(cache_path=NO_CACHE)
    dup = next(x for x in recs if x.id == "lit.gan.N.xiao2009.minimum")
    assert dup.hidden and dup.same_data_as == "lit.gan.N.gao2011.minimum"
    ids = {x.id for x in search(recs, srcs, element="N")}
    assert "lit.gan.N.gao2011.minimum" in ids and dup.id not in ids


def test_density_grades():
    precs, _ = load_params(cache_path=NO_CACHE)
    by = {r.id: r for r in precs}
    assert by["density.w95ta5.derived"].grade == "C" and by["density.w99-01re0-987.derived"].grade == "C"
    assert by["density.zrh2.epsilon.lityagina1992"].grade == "C"   # 確度 B
    assert by["density.al.pdg2024"].verification == "A" and by["density.al.pdg2024"].grade in ("S", "A", "B")
    assert "via_source_id" not in vars(by["density.v-4cr-4ti.aries"]) or not by["density.v-4cr-4ti.aries"].via_source_id


def test_import_is_idempotent():
    """調査の md がある手元では、もう一度流しても何も足さない・置き換えない（--dry-run）。"""
    import subprocess
    import sys
    root = Path(__file__).resolve().parent.parent
    if not (root.parent / "01_設計" / "2026-12-11_材料ライブラリ不足値_調査_TM00_CS01.md").exists():
        import pytest
        pytest.skip("調査の md が無い")
    out = subprocess.run([sys.executable, str(root / "scripts" / "import_library_gap_study.py"), "--dry-run"],
                         capture_output=True, text=True, encoding="utf-8", check=True).stdout
    assert "E_d: 追加 0・置き換え 0" in out and "密度: 追加 0・置き換え 0" in out
