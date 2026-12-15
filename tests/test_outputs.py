import csv
import json
import shutil
from pathlib import Path

import numpy as np
import pytest

from srim_studio.core import outputs
from srim_studio.core.outputs import finalize_job, profile, summarize, write_batch_summary
from srim_studio.core.scheduler import Chunk, Job
from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput

FIX = Path(__file__).parent / "fixtures" / "chunkA"

VAC = """Total Ions calculated =100.00
   DEPTH   by IONS  by RECOILS
-----------  -----------  ------------
1000.E+00  1.0E-01  3.0E-01
2000.E+00  2.0E-01  2.0E-01
3000.E+00  1.0E-01  0.0E+00
"""
RNG = """Total Ions calculated =100.00
   DEPTH   IONS  RECOILS
-----------  -----------  ------------
1000.E+00  1.0E+20  0.0E+00
2000.E+00  3.0E+20  0.0E+00
3000.E+00  0.0E+00  0.0E+00
"""


def _merged(tmp_path, vac=VAC, rng=RNG):
    d = tmp_path / "merged"
    d.mkdir()
    (d / "VACANCY.txt").write_text(vac, encoding="utf-8")
    (d / "RANGE.txt").write_text(rng, encoding="utf-8")
    return d


# Full cascade の VACANCY.txt（実出力の見出しどおり）：2 列目は PKO の数で、空孔は 3 列目以降の元素ごとの列
VAC_FC = """ Total Ions calculated =100.00
 Total Target Vacancies     = 70.0 /Ion

!!!! NOTE : 2nd Column below is number of Primary Knock-Ons !!!!
           ( PKO are number of Target Atoms Recoiling from the Ion. )
   TARGET
   DEPTH         Si           Si            O
   (Ang.)     Knock-Ons    Vacancies    Vacancies
-----------  -----------  -----------  -----------
1000.E+00  1.0E-03  1.0E-02  2.0E-02
2000.E+00  1.0E-03  1.0E-02  1.0E-02
3000.E+00  1.0E-03  0.0E+00  0.0E+00
"""
# 元素が 1 つの標的の Full cascade は列が 3 つで、K-P と同じ形になる（見出しで見分ける）
VAC_FC_ONE = """ Total Ions calculated =100.00
!!!! NOTE : 2nd Column below is number of Primary Knock-Ons !!!!
   TARGET
   DEPTH         Si           Si
   (Ang.)     Knock-Ons    Vacancies
-----------  -----------  -----------
1000.E+00  1.0E-03  1.0E-02
2000.E+00  1.0E-03  1.0E-02
3000.E+00  1.0E-03  0.0E+00
"""


def test_full_cascade_vacancies_exclude_knock_ons(tmp_path):
    d = _merged(tmp_path, vac=VAC_FC)
    assert profile(d)["vac_per_A_ion"] == pytest.approx([0.03, 0.02, 0.0])
    assert summarize(d)["total_vac_per_ion"] == pytest.approx(50.0)


def test_full_cascade_single_element_target(tmp_path):
    lines = [ln for ln in VAC_FC_ONE.splitlines() if ln[:1].isdigit()]
    assert [len(ln.split()) for ln in lines] == [3, 3, 3]
    assert profile(_merged(tmp_path, vac=VAC_FC_ONE))["vac_per_A_ion"] == pytest.approx([0.01, 0.01, 0.0])


def test_profile_columns(tmp_path):
    p = profile(_merged(tmp_path))
    assert p["depth_um"] == pytest.approx([0.1, 0.2, 0.3])
    assert p["vac_per_A_ion"] == pytest.approx([0.4, 0.4, 0.1])
    assert p["ion_dist"] == pytest.approx([1e20, 3e20, 0])


def test_profile_single_vac_column(tmp_path):
    vac = VAC.replace("  3.0E-01", "").replace("  2.0E-01\n", "\n").replace("  0.0E+00\n", "\n")
    p = profile(_merged(tmp_path, vac=vac))
    assert p["vac_per_A_ion"] == pytest.approx([0.1, 0.2, 0.1])


def test_summarize_hand_computed(tmp_path):
    s = summarize(_merged(tmp_path))
    # total = sum(vac * step[A]) = 0.4*1000 + 0.4*1000 + 0.1*1000
    assert s["total_vac_per_ion"] == pytest.approx(900.0)
    assert s["peak_damage_um"] == pytest.approx(0.05)  # 最初の最大、ビン中心（上端 0.1 − 半ビン 0.05）
    mean = (0.05 * 1 + 0.15 * 3) / 4  # ビン中心
    var = (1 * (0.05 - mean) ** 2 + 3 * (0.15 - mean) ** 2) / 4
    assert s["mean_range_um"] == pytest.approx(mean)
    assert s["straggle_um"] == pytest.approx(var ** 0.5)
    assert s["contained"] is True


def test_not_contained(tmp_path):
    rng = RNG.replace("3000.E+00  0.0E+00", "3000.E+00  2.0E+20")
    assert summarize(_merged(tmp_path, rng=rng))["contained"] is False


def test_summarize_fixture(tmp_path):
    d = tmp_path / "m"
    d.mkdir()
    for n in ("VACANCY.txt", "RANGE.txt"):
        shutil.copy(FIX / n, d / n)
    s = summarize(d)
    assert s["total_vac_per_ion"] > 0 and s["mean_range_um"] > 0


def _job(n=400):
    atoms = [TargetAtom("Si", 14, 28.08, 1.0, 35.0, 0.0, 4.7, ed_source="Konobeyev")]
    inp = TrimInput(Beam("Si", 14, 28.08, 3000.0), [Layer("L1", 30000.0, 5e22, atoms)], n)
    return Job("j1", "demo", inp)


def _finalize(tmp_path, chunks):
    jd = tmp_path / "job"
    shutil.copytree(_merged(tmp_path), jd / "merged")
    return jd, finalize_job(_job(sum(c.n_ions for c in chunks)), chunks, jd, {"srim-studio": "0.1.0", "srim": "2013"})


def test_finalize_files(tmp_path):
    chunks = [Chunk("j1", 1, 100, 11), Chunk("j1", 2, 300, 12)]
    jd, s = _finalize(tmp_path, chunks)
    for n in ("profile.csv", "profile.png", "recipe.json", "methods.txt", "ed_sources.txt", "references.txt",
              "references.bib"):
        assert (jd / n).exists(), n
    assert (jd / "profile.png").stat().st_size > 10_000
    r = json.loads((jd / "recipe.json").read_text(encoding="utf-8"))
    assert [c["seed"] for c in r["chunks"]] == [11, 12]
    assert [c["n_ions"] for c in r["chunks"]] == [100, 300]
    assert r["trim_input"]["layers"][0]["atoms"][0]["ed_source"] == "Konobeyev"
    assert r["versions"]["srim"] == "2013"
    assert (jd / "methods.txt").read_text(encoding="utf-8").strip() == (
        "400 ions were simulated as 2 independent SRIM-2013 runs with different random seeds, and the per-ion "
        "depth profiles were averaged with ion-number weights (SRIM Studio 0.1.0). "
        "Displacement energies of 35 eV (Si) were taken from Konobeyev.\n\n"
        "References: SRIM [1] and the sources of the input values (1 reference) are listed in references.txt "
        "(BibTeX: references.bib). 1 value source(s) could not be matched to the database and are listed verbatim.")
    assert "Konobeyev" in (jd / "ed_sources.txt").read_text(encoding="utf-8")
    raw = (jd / "profile.csv").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    assert raw.decode("utf-8-sig").splitlines()[0] == "depth_um,vacancies_per_A_ion,ion_dist_(atoms/cm3)/(atoms/cm2)"
    assert s["total_vac_per_ion"] == pytest.approx(900.0)


def test_methods_single(tmp_path):
    jd, _ = _finalize(tmp_path, [Chunk("j1", 1, 50, 5)])
    assert (jd / "methods.txt").read_text(encoding="utf-8").strip() == (
        "50 ions were simulated in a single SRIM-2013 run (SRIM Studio 0.1.0). "
        "Displacement energies of 35 eV (Si) were taken from Konobeyev.\n\n"
        "References: SRIM [1] and the sources of the input values (1 reference) are listed in references.txt "
        "(BibTeX: references.bib). 1 value source(s) could not be matched to the database and are listed verbatim.")


def _ed_inp(*atoms_by_layer):
    layers = [Layer(name, 30000.0, 2.65, [TargetAtom(s, z, m, st, ed, 2.0, 4.7, ed_source=src)
                                          for s, z, m, st, ed, src in atoms])
              for name, atoms in atoms_by_layer]
    return TrimInput(Beam("Si", 14, 27.977, 3000.0), layers, 100)


def test_ed_sentence_two_sources():
    inp = _ed_inp(("SiO2", [("Si", 14, 28.0855, 1 / 3, 37.0, "Konobeyev 2017 Table 4"),
                            ("O", 8, 15.9994, 2 / 3, 50.0, "Zinkle & Kinoshita 1997 Table 3 (Al2O3)")]))
    assert outputs.ed_text(inp) == (
        "Displacement energies of 37 eV (Si) and 50 eV (O) were taken from "
        "Konobeyev 2017 Table 4 for Si and Zinkle & Kinoshita 1997 Table 3 (Al2O3) for O.")


def test_ed_sentence_manual_and_missing_sources_stay_english():
    inp = _ed_inp(("SiO2", [("Si", 14, 28.0855, 1 / 3, 37.0, "Konobeyev 2017 Table 4"),
                            ("O", 8, 15.9994, 2 / 3, 28.0, "手入力")]),
                  ("Al2O3", [("Al", 13, 26.98, 0.4, 25.0, None), ("O", 8, 15.9994, 0.6, 28.0, "手入力")]))
    t = outputs.ed_text(inp)
    assert t == ("Displacement energies of 37 eV (Si), 28 eV (O) and 25 eV (Al) were taken from "
                 "Konobeyev 2017 Table 4 for Si; the values for O and Al were set by the user.")
    assert t.isascii()


def test_ed_sentence_same_element_different_values_per_layer():
    inp = _ed_inp(("SiO2", [("O", 8, 15.9994, 1.0, 50.0, "Zinkle")]),
                  ("酸化アルミ", [("O", 8, 15.9994, 1.0, 28.0, "Zinkle")]))
    assert outputs.ed_text(inp) == (
        "Displacement energies of 50 eV (O in SiO2) and 28 eV (O in layer2) were taken from Zinkle.")


def test_ed_sentence_all_manual():
    inp = _ed_inp(("SiO2", [("Si", 14, 28.0855, 1.0, 37.0, None)]))
    assert outputs.ed_text(inp) == "Displacement energies of 37 eV (Si) were set by the user."


def test_batch_summary(tmp_path):
    rows = [{"job": "a", "n_ions": 10, "total_vac_per_ion": 1.5, "peak_damage_um": 0.1,
             "mean_range_um": 0.2, "straggle_um": 0.05, "contained": True}]
    p = write_batch_summary(tmp_path, rows)
    assert p.parent == tmp_path and p.name.startswith("summary_") and p.suffix == ".csv"
    got = list(csv.reader(p.read_text(encoding="utf-8-sig").splitlines()))
    assert got[0] == ["job", "n_ions", "total_vac_per_ion", "peak_damage_um", "mean_range_um", "straggle_um", "contained"]
    assert got[1][0] == "a"


def test_uneven_bins_use_centres(tmp_path):
    rng = RNG.replace("2000.E+00", "1500.E+00").replace("3000.E+00", "3500.E+00")
    vac = VAC.replace("2000.E+00", "1500.E+00").replace("3000.E+00", "3500.E+00")
    s = summarize(_merged(tmp_path, vac=vac, rng=rng))
    # 上端 1000/1500/3500 -> 刻み 1000/500/2000 -> 中心 500/1250/2500 Å
    assert s["mean_range_um"] == pytest.approx((0.05 * 1 + 0.125 * 3) / 4)
    assert s["peak_damage_um"] == pytest.approx(0.05)


def test_real_srim_mean_range(tmp_path, real_srim_dir):
    REAL = real_srim_dir / "20260928_SiO2_Si_3MeV"
    if not (REAL / "RANGE.txt").exists():
        pytest.skip("実 SRIM 出力が無い")
    d = tmp_path / "m"
    d.mkdir()
    for n in ("VACANCY.txt", "RANGE.txt"):
        shutil.copy(REAL / n, d / n)
    assert summarize(d)["mean_range_um"] == pytest.approx(2.043, rel=1e-3)


def test_write_png_from_threads_does_not_race(tmp_path):
    """Runner は合算後の処理（PNG を描く）をジョブごとのスレッドで走らせる。matplotlib の数式の解析が
    同時に走ると ParseException になっていた（ディグレーダーの実機テストで 1 回落ちた原因）。"""
    import threading

    from srim_studio.core import outputs
    p = {"depth_um": [0.1, 0.2], "vac_per_A_ion": [1e-3, 2e-3], "ion_dist": [1.0, 2.0]}
    errors = []

    def work(i):
        try:
            outputs._write_png(tmp_path / f"{i}.png", p)
        except Exception as e:  # noqa: BLE001
            errors.append(e)
    for r in range(3):
        ts = [threading.Thread(target=work, args=(f"{r}_{i}",)) for i in range(8)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
    assert not errors
