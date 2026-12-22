import json
import shutil
from dataclasses import replace
from pathlib import Path

import pytest

import test_outputs
from srim_studio.core import config, materials, outputs, scheduler
from srim_studio.core.batch import JobSpec, load_batch, save_batch, spec_from_trim_in, sweep, to_job, validate, validate_batch
from srim_studio.core.ed.model import load_db
from srim_studio.core.messages import render
from srim_studio.core.elements import load_atomdata
from srim_studio.core.materials import Material, builtin_presets, material_from_formula
from srim_studio.core.scheduler import Chunk, Job, Runner
from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput, ascii_name, read_trim_in, write_trim_in

FIX = Path(__file__).parent / "fixtures"
ATOMDATA = load_atomdata(FIX / "ATOMDATA_mini")


def preset(name):
    return next(m for m in builtin_presets() if m.name == name)


def spec_of(**kw):
    base = dict(name="t", ion="Si", ion_mass=None, energy_keV=3000.0, angle_deg=0.0, n_ions=100, calc=1,
                layers=[{"material": __import__("dataclasses").asdict(preset("SiO2")), "width_A": 30000.0}],
                disk=[0] * 6)
    base.update(kw)
    return JobSpec(**base)


ORIGINAL_PRESETS = ["SiO2", "Al2O3", "YAG", "mullite", "8YSZ"]


def test_presets_values():
    ps = {m.name: m for m in builtin_presets() if m.name in ORIGINAL_PRESETS}
    assert list(ps) == ORIGINAL_PRESETS
    # 密度・E_d とその出典は材料ライブラリの値（tests/test_presets_library.py）。ここでは組成と結合エネルギーを見る
    assert [ps[n].density for n in ps] == [2.65, 3.987, 4.56, 3.2, 5.97]
    assert ps["YAG"].formula == "Y3Al5O12" and ps["8YSZ"].formula == "O65.82Zr29.11Y5.06"
    surf = {"Si": 4.7, "Al": 3.36, "Y": 4.24, "Zr": 6.33, "O": 2.0}
    for m in ps.values():
        for a in m.atoms:
            assert a.e_d > 0 and a.ed_source and a.surface == surf[a.symbol]
            assert a.lattice == (2.0 if a.symbol == "Si" else 3.0)
    assert [(a.symbol, a.stoich) for a in ps["mullite"].atoms] == [("Al", 6), ("Si", 2), ("O", 13)]


def test_sweep_names_and_count():
    ms = [preset("SiO2"), preset("Al2O3")]
    specs = sweep(ms, "Si", [500, 1500, 3000], 1000, 1, 30000.0)
    assert len(specs) == 6
    assert [s.name for s in specs] == ["SiO2_Si_500keV", "SiO2_Si_1.5MeV", "SiO2_Si_3MeV",
                                      "Al2O3_Si_500keV", "Al2O3_Si_1.5MeV", "Al2O3_Si_3MeV"]
    assert specs[2].energy_keV == 3000 and specs[2].n_ions == 1000 and specs[2].layers[0]["width_A"] == 30000.0


def test_save_load_roundtrip(tmp_path):
    specs = sweep([preset("SiO2"), preset("8YSZ")], "Si", [3000], 50, 2, 1000.0)
    p = tmp_path / "b.json"
    save_batch(p, specs)
    assert load_batch(p) == specs
    assert json.loads(p.read_text(encoding="utf-8"))


def test_to_job_ed_line():
    job = to_job(spec_of(), ATOMDATA)
    assert isinstance(job, Job) and job.name == "t"
    text = write_trim_in(job.inp)
    assert "\r\n 37.0 50.0\r\n" in text
    assert job.inp.beam.mass == ATOMDATA["Si"].mai_mass and job.inp.beam.z == 14
    assert to_job(spec_of(ion_mass=28.5), ATOMDATA).inp.beam.mass == 28.5


def test_material_from_formula_zinkle():
    db = load_db(cache_path=Path("nonexistent"))
    recs, srcs = db[0], db[1]
    m = material_from_formula("x", "Al2O3", 3.98, ATOMDATA, recs, srcs, "element_only")
    by = {a.symbol: a for a in m.atoms}
    assert by["O"].e_d == 50 and "Zinkle" in by["O"].ed_source
    assert by["Al"].lattice == 3.0 and by["Al"].surface == 3.36 and by["Al"].mass == ATOMDATA["Al"].natural_weight
    assert "Konobeyev" in by["Al"].ed_source


def test_material_from_formula_no_record_default():
    m = material_from_formula("x", "HAl", 1.0, ATOMDATA, [], {}, "auto")
    h = next(a for a in m.atoms if a.symbol == "H")
    assert h.e_d == 25.0 and h.ed_source == "SRIM default 25 eV (no record)"
    assert h.surface == 2.0  # H の heat_subl は 0


def test_user_presets(tmp_path):
    m = preset("SiO2")
    materials.save_user_preset(replace(m, name="mine"))
    assert [x.name for x in materials.user_presets()] == ["mine"]
    assert materials.user_presets()[0] == replace(m, name="mine")
    materials.delete_user_preset("mine")
    assert materials.user_presets() == []


@pytest.mark.parametrize("change,word", [
    (dict(n_ions=0), "イオン数"), (dict(energy_keV=0), "エネルギー"), (dict(layers=[]), "層"),
    (dict(ion="Xx"), "元素"),
])
def test_validate_errors(change, word):
    errs = validate(spec_of(**change), ATOMDATA)
    assert errs and any(word in e for e in errs)


def test_validate_ok_and_material_errors():
    assert validate(spec_of(), ATOMDATA) == []
    import dataclasses
    m = dataclasses.asdict(preset("SiO2"))
    assert any("密度" in e for e in validate(spec_of(layers=[{"material": {**m, "density": 0}, "width_A": 1.0}]), ATOMDATA))
    bad = {**m, "atoms": [{**m["atoms"][0], "e_d": 0}, m["atoms"][1]]}
    assert any("E_d" in e for e in validate(spec_of(layers=[{"material": bad, "width_A": 1.0}]), ATOMDATA))
    unk = {**m, "atoms": [{**m["atoms"][0], "symbol": "Qq"}, m["atoms"][1]]}
    assert any("元素" in e for e in validate(spec_of(layers=[{"material": unk, "width_A": 1.0}]), ATOMDATA))


def test_japanese_names_validate_and_trim_in_is_ascii():
    import dataclasses
    m = dataclasses.asdict(preset("SiO2"))
    sp = spec_of(name="石英", layers=[{"material": {**m, "name": "石英"}, "width_A": 1.0}])
    assert validate(sp, ATOMDATA) == []
    job = to_job(sp, ATOMDATA)
    assert job.name == "石英" and job.id == "石英"
    text = write_trim_in(job.inp)
    text.encode("ascii")
    assert '"srim-studio"' in text and '1 "layer1"' in text
    assert read_trim_in(text, ATOMDATA).layers[0].name == "layer1"


def test_ascii_name_sanitizer():
    assert ascii_name('SiO2 石英 "x"', "f") == "SiO2 _ _x"
    assert ascii_name("日本語", "f") == "f"
    assert ascii_name("a石英石英b", "f") == "a_b"


def test_validate_rejects_empty_and_quote_names():
    import dataclasses
    m = dataclasses.asdict(preset("SiO2"))
    assert any("空" in e for e in validate(spec_of(name=" "), ATOMDATA))
    assert any("引用符" in e for e in validate(spec_of(layers=[{"material": {**m, "name": 'a"b'}, "width_A": 1.0}]), ATOMDATA))


def test_validate_batch_duplicate_names():
    errs = validate_batch([spec_of(name="a"), spec_of(name="a")], ATOMDATA)
    assert len(errs) == 1 and "重複" in errs[0]
    assert validate_batch([spec_of(name="a"), spec_of(name="b")], ATOMDATA) == []


def test_claim_job_dir_ansi(tmp_path):
    d = scheduler.claim_job_dir(tmp_path, "石英\U0001F600x", "20260101")
    from srim_studio.core.platform import is_ansi_path
    assert is_ansi_path(d) and d.name.endswith("x")


def test_batch_summary_csv_injection(tmp_path):
    row = {"job": "=cmd|' /c calc'!A1", "n_ions": 1, "total_vac_per_ion": 1.0, "peak_damage_um": 1.0,
           "mean_range_um": 1.0, "straggle_um": 1.0, "contained": True}
    p = outputs.write_batch_summary(tmp_path, [row, {**row, "job": "@x"}, {**row, "job": "normal"}])
    lines = p.read_text(encoding="utf-8-sig").splitlines()
    assert lines[1].startswith("'=cmd") and lines[2].startswith("'@x") and lines[3].startswith("normal")


def test_spec_from_trim_in_roundtrip():
    text = (FIX / "TRIM_sio2.IN").read_text()
    spec = spec_from_trim_in(text, ATOMDATA)
    assert spec.ion == "Si" and spec.energy_keV == 3000.0 and spec.n_ions == 30000 and spec.calc == 1
    assert spec.layers[0]["material"]["formula"] == "SiO2"
    assert validate(spec, ATOMDATA) == []
    inp = to_job(spec, ATOMDATA).inp
    again = spec_from_trim_in(write_trim_in(inp), ATOMDATA)
    assert again == spec
    assert [a.e_d for a in inp.layers[0].atoms] == [37.0, 50.0]


# ---- config ----

def test_config_roundtrip_and_defaults(monkeypatch, tmp_path):
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "u"))
    c = config.Config()
    assert c.ed_policy == "element_only" and c.workers >= 1
    assert c.out_dir == str(tmp_path / "u" / "SRIMStudio" / "results")
    c.srim_dir, c.workers = "C:/x", 3
    config.save_config(c)
    assert config.load_config().srim_dir == "C:/x" and config.load_config().workers == 3
    (tmp_path / "localappdata" / "SRIMStudio" / "config.json").write_text("{broken", encoding="utf-8")
    assert config.load_config().srim_dir == ""


def test_resolve_srim_dir(monkeypatch):
    c = config.Config(srim_dir="C:/cfg")
    monkeypatch.delenv("SRIM_STUDIO_SRIM_DIR", raising=False)
    assert config.resolve_srim_dir(c) == Path("C:/cfg")
    monkeypatch.setenv("SRIM_STUDIO_SRIM_DIR", "C:/new")      # 設定より先
    assert config.resolve_srim_dir(c) == Path("C:/new")
    assert config.resolve_srim_dir(c, "C:/arg") == Path("C:/arg")


def test_validate_work_dir(monkeypatch, tmp_path):
    assert config.validate_work_dir(tmp_path / "w") == []
    assert any("OneDrive" in p for p in config.validate_work_dir(Path("C:/Users/x/OneDrive/work")))
    monkeypatch.setenv("OneDrive", str(tmp_path / "od"))
    assert config.validate_work_dir(tmp_path / "od" / "w")
    assert config.validate_work_dir(Path("C:/work/\u2603"))  # CP932 で表せない


# ---- scheduler wiring (R16) ----

def _job():
    si = TargetAtom("Si", 14, 28.0, 1.0, 37.0, 2.0, 4.7)
    return Job("j", "j", TrimInput(Beam("Si", 14, 28.0, 3000.0), [Layer("Si", 1000.0, 2.3, [si])], 100))


def _merged(tmp_path):
    jd = tmp_path / "out" / "20260101_j"
    (jd / "merged").mkdir(parents=True)
    (jd / "merged" / "VACANCY.txt").write_text(test_outputs.VAC, encoding="utf-8")
    (jd / "merged" / "RANGE.txt").write_text(test_outputs.RNG, encoding="utf-8")
    return jd


def test_on_job_merged_finalizes_and_writes_summary(tmp_path):
    r = Runner(tmp_path, tmp_path / "w", tmp_path / "out", 1)
    jd = _merged(tmp_path)
    chunks = [Chunk("j", 1, 100, 1, "done")]
    r._on_job_merged(_job(), chunks, jd)
    r._recs = [scheduler._JobRec(_job(), "k", chunks, jd, next_seed=2, state="done")]
    for f in ("profile.csv", "profile.png", "recipe.json", "methods.txt"):
        assert (jd / f).is_file()
    assert json.loads((jd / "recipe.json").read_text(encoding="utf-8"))["versions"]["SRIM"] == "SRIM-2013"
    r._finish([])
    assert r.summary_path is not None and r.summary_path.parent == tmp_path / "out"
    rows = r.summary_path.read_text(encoding="utf-8-sig").splitlines()
    assert rows[0].startswith("job,n_ions,total_vac_per_ion") and rows[1].startswith("j,100,")


def test_finalize_failure_fails_job_not_runner(tmp_path, monkeypatch):
    monkeypatch.setattr(scheduler, "merge_job", lambda *a, **k: None)
    r = Runner(tmp_path, tmp_path / "w", tmp_path / "out", 1)
    jd = tmp_path / "out" / "20260101_j"
    jd.mkdir(parents=True)
    rec = scheduler._JobRec(_job(), "k", [Chunk("j", 1, 100, 1, "done")], jd, next_seed=2)
    r._recs = [rec]
    r._merge(rec)
    assert rec.state == "failed" and "合算後" in render(rec.error)
    r._finish([])
    assert r.summary_path is None
