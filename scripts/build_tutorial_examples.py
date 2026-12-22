"""チュートリアルの例題（docs/design/tutorial.md §2）を本物の SRIM-2013 で一度だけ作り、srim_studio/tutorial/examples に置く。

使い方（SRIM Studio の .venv の python。ほかの計算が走っていないときに）:
  python scripts/build_tutorial_examples.py <SRIM-2013 のフォルダ> [--scratch <空の作業フォルダ>] [--out <置き場>]
  python scripts/build_tutorial_examples.py --texts-only [--out <置き場>]

- --texts-only：SRIM を走らせず（ATOMDATA も読まず）、同梱の例題の文の欄だけを今の形にする。例題 B の degrader.json と
  各 recipe.json に注意のコード（adjustment_msgs・warning_msgs）と遮蔽の行のコード（label_msg・msg）を足し、ホイールの
  注記（example.json も）を今の辞書の文にし、例題 A の
  example.json のきまりの写しを値と仮の印だけにする。methods.txt（どの言語でも英語）の旧い日本語の locator と著者名を、
  今の methods.txt と同じ表で英語にし、ライブラリの材料の名前も英語にする。例題 B の「a 18-slot」の冠詞と、前の版が崩した
  流用の印（Table 4_ Fe）も今の書き方に直す。
  SRIM の出力（chunks・merged）には触らない。何度走らせても同じ。
- 例題に残す文（旧い欄）は日本語。言語は最初に ja に固定する（今の言語に依らない）。

- 例題 A：3 MeV Si → SiC（ライブラリ「sic-3c」、2 µm）。K-P 10,000 個・Full cascade 1,000 個（種 1）を、アプリの Runner で
  分割せずに TRIM 1 本ずつ。試し撃ち（30 個・種 4242・K-P）を 1.5／2.0／3.0 µm で撃ち、判定を example.json に残す。
- 例題 B：He 3 MeV ＋ 笠田研 18 穴ホイール → F82H。試料の厚さは、穴の種類（He がそのまま入る）の試し撃ちで ok になる
  最小の 2 µm 刻み。K-P・種類ごとに 5,000 個・種 7、分割なし。結果はアプリのディグレーダーと同じ形（combined／type_*／
  degrader.json）。degrader.json の folders は置き場からの相対パスに書き換える（入れるときにアプリが絶対パスに戻す）。
- 本物の利用者データに触らないよう、LOCALAPPDATA を作業フォルダに向けてから動かす。TRIM の作業フォルダも ASCII の場所に置く。
- 同梱するのは TRIM が書いた結果の表と、こちらで書いた TRIM.IN・recipe.json・methods.txt・references だけ（SRIM 本体・ATOMDATA は入れない）。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import time
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DESIGN = "2026-12-12_チュートリアル設計_TM00_CS01（本人の決定 2026-12-12 を含む）"
A_DIR, B_DIR = "A_si3000_sic2um", "B_he3000_kasada18_f82h"
A_THICK_UM, A_KP_IONS, A_FC_IONS, A_SEED = 2.0, 10000, 1000, 1
PREVIEW_THICK_UM = (1.5, 2.0, 3.0)
B_IONS, B_SEED, B_STEP_UM, B_MAX_UM = 5000, 7, 2.0, 30.0
KEEP_CHUNK_FILES = ("TRIM.IN", "VACANCY.txt", "RANGE.txt", "NOVAC.txt", "IONIZ.txt", "PHONON.txt", "E2RECOIL.txt",
                    "LATERAL.txt", "TDATA.txt")


def _library_material(atomdata, entry_id: str):
    from srim_studio.core.library import LibraryContext, load_library, resolve_entry, to_material
    _, entries = load_library()
    ctx = LibraryContext.bundled(atomdata=atomdata)
    res = resolve_entry(next(x for x in entries if x.id == entry_id), ctx)
    return to_material(res, atomdata), res


def _sample_input(atomdata, mat, ion: str, energy_keV: float, thick_um: float, n_ions: int, seed: int, calc: int,
                  title: str):
    from srim_studio.core.trimin import Beam, Layer, TrimInput
    el = atomdata[ion]
    layer = Layer(mat.name, thick_um * 1e4, mat.density, mat.atoms, density_source=mat.density_source or None)
    return TrimInput(Beam(ion, el.z, el.mai_mass, energy_keV), [layer], n_ions, calc=calc, seed=seed, title=title)


def _preview(srim: Path, work: Path, inp, dest: Path) -> dict:
    from srim_studio.core.preview import build_preview, preview_input, verdict
    from srim_studio.core.worker import TrimRun, hidden_desktop, prepare_worker
    p_inp = preview_input(inp)
    w = prepare_worker(srim, work, 9)
    r = TrimRun(w, p_inp, desktop=hidden_desktop())
    t0 = time.time()
    r.start()
    while r.poll() is None:
        if r.check_dialog():
            raise RuntimeError(r.error_text)
        r.finish_if_done()
        if time.time() - t0 > 600:
            r.kill()
            raise TimeoutError("preview")
        time.sleep(0.3)
    r.collect(dest)
    pv = build_preview(dest, p_inp)
    return {"thickness_um": round(sum(ly.width_A for ly in inp.layers) / 1e4, 6), "ions": p_inp.n_ions,
            "seed": p_inp.seed, "ok": pv.ok, "verdict": verdict(pv), "max_stop_um": None if pv.max_stop_um is None else round(pv.max_stop_um, 4),
            "stopped": len(pv.stop_depth_um), "transmitted": pv.transmitted, "backscattered": pv.backscattered}


def _runner(srim: Path, work: Path, out: Path, workers: int):
    from srim_studio.core.config import config_dir
    from srim_studio.core.scheduler import Runner
    return Runner(srim, work, out, workers, speeds_path=config_dir() / "speeds.json", no_draw=True)


def _run_jobs(runner, jobs) -> dict:
    t0 = time.time()
    runner.start(jobs)
    runner.wait()
    st = runner.status()
    bad = [j for j in st.get("jobs", []) if j["state"] != "done"]
    if st.get("state") != "done" or bad:
        raise RuntimeError(f"TRIM の実行が終わりませんでした: {st.get('error')} {bad}")
    return {"seconds": round(time.time() - t0, 1), "jobs": {j["id"]: j for j in st["jobs"]}}


def _copy_result(src: Path, dest: Path, chunks: bool) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for name in ("recipe.json", "methods.txt", "references.txt", "references.bib", "ed_sources.txt"):
        if (src / name).is_file():
            shutil.copy2(src / name, dest / name)
    shutil.copytree(src / "merged", dest / "merged")
    if chunks and (src / "chunks").is_dir():
        for c in sorted((src / "chunks").iterdir()):
            for f in KEEP_CHUNK_FILES:
                if (c / f).is_file():
                    (dest / "chunks" / c.name).mkdir(parents=True, exist_ok=True)
                    shutil.copy2(c / f, dest / "chunks" / c.name / f)


def _rules_snapshot() -> dict:
    """例題に残すきまり：値と仮の印だけ（単位・名前・出典は使う時に今の言語の辞書から。answers.rules_of）。"""
    from srim_studio.core.analysis import RULES_PATH
    raw = json.loads(RULES_PATH.read_text(encoding="utf-8"))
    return {k: {"value": v["value"], "provisional": v["provisional"]} for k, v in raw.items()}


def _no_table(_m):
    raise RuntimeError("SR Module は使わない（遮蔽は十分厚いと本人確認済み）")


def _example_b_codes(bdir: Path) -> tuple[list, list[dict]]:
    """同梱の例題 B のホイールと試料から、注意のコードと遮蔽の行（check_shields）を作り直す（SRIM は使わない）。"""
    from srim_studio.core import degrader as dg
    from srim_studio.core.scheduler import Job
    from srim_studio.core.workspace import _inp_from_dict
    ex = json.loads((bdir / "example.json").read_text(encoding="utf-8"))
    recipe = json.loads((bdir / "combined" / "recipe.json").read_text(encoding="utf-8"))
    sample = Job("B", "tutorial_B_F82H_He_3MeV", _inp_from_dict(recipe["trim_input"]), split=False)
    plan = dg.plan_jobs(dg.Degrader.from_dict(ex["wheel"]), sample)
    adj = [t.adjustment().coded for t in plan.types if t.adjustment()]
    return adj, dg.check_shields(plan.degrader, plan.sample.beam, _no_table)


def _put_codes(blk: dict, adj: list, checks: list[dict]) -> None:
    """degrader.json（か recipe.json の degrader）に、注意と遮蔽の行のコードを足す（_summary_block と同じ並び）。"""
    from srim_studio.core.messages import msg
    warns = [msg("degrader.judge.boundary_mixed", label=t["label"]) for t in blk.get("types", [])
             if t.get("stats", {}).get("boundary_bin_mixed")]
    new = {}
    for k, v in blk.items():
        if k in ("adjustment_msgs", "warning_msgs"):
            continue
        new[k] = v
        if k == "warnings":
            new["adjustment_msgs"], new["warning_msgs"] = adj, warns
    blk.clear()
    blk.update(new)
    rows = blk.get("shield_checks") or []
    if len(rows) != len(checks):
        raise RuntimeError(f"遮蔽の行の数が合いません: {len(rows)} != {len(checks)}")
    for row, c in zip(rows, checks):
        row["label_msg"], row["msg"] = c["label_msg"], c["msg"]


def _methods_in_english(path: Path) -> None:
    """methods.txt の中の旧い日本語の locator・同梱の著者名・例題の材料の名前だけを英語にし、ホイールの冠詞と、前の版が
    「（母相 Fe の値を流用）」を崩した「_ Fe」を直す（ほかの文字・改行はそのまま）。"""
    from srim_studio.core.library import display
    from srim_studio.core.degrader import wheel_text
    from srim_studio.core.locator_alias import LOCATOR_EN
    from srim_studio.core.outputs import METHODS_AUTHORS_EN
    from srim_studio.core.sources import replace_all
    raw = path.read_bytes()
    longest_first = {k: LOCATOR_EN[k] for k in sorted(LOCATOR_EN, key=len, reverse=True)}
    names = {display(i, "name", "ja"): display(i, "name", "en") for i in ("sic-3c", "f82h")}
    text = replace_all(raw.decode("utf-8"), longest_first, METHODS_AUTHORS_EN, names)
    text = re.sub(r"(Table 4)_ ([A-Z][a-z]?) for ", r"\1 (host \2 value) for ", text)
    new = re.sub(r"\ban? (\d+)-slot degrader wheel", lambda m: wheel_text(int(m[1])), text).encode("utf-8")
    if new != raw:
        path.write_bytes(new)


def _wheel_note(wheel: dict) -> None:
    """例題 B のホイールの注記を、今の辞書の日本語の文に。"""
    from srim_studio import i18n
    wheel["note"] = i18n.t_in("ja", f"presetdata.degrader.{wheel['preset_id']}.note")


def texts_only(out: Path) -> None:
    """SRIM を走らせずに、同梱の例題の文の欄だけを今の形にする（書き方は作ったときと同じ。何度走らせても同じ）。"""
    from srim_studio.core.degrader import DEGRADER_FILE
    a = out / A_DIR / "example.json"
    ex = json.loads(a.read_text(encoding="utf-8"))
    ex["rules"] = {k: {"value": v["value"], "provisional": v["provisional"]} for k, v in ex["rules"].items()}
    a.write_text(json.dumps(ex, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    bdir = out / B_DIR
    b = bdir / "example.json"
    exb = json.loads(b.read_text(encoding="utf-8"))
    _wheel_note(exb["wheel"])
    b.write_text(json.dumps(exb, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    adj, checks = _example_b_codes(bdir)
    for f in [bdir / DEGRADER_FILE, *sorted(bdir.glob("*/recipe.json"))]:
        d = json.loads(f.read_text(encoding="utf-8"))
        blk = d["degrader"] if f.name == "recipe.json" else d
        _put_codes(blk, adj, checks)
        _wheel_note(blk["degrader"])
        f.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    for f in sorted(out.rglob("methods.txt")):
        _methods_in_english(f)


def build_a(srim: Path, work: Path, tmp: Path, dest: Path, atomdata) -> None:
    from srim_studio.core.scheduler import Job
    mat, res = _library_material(atomdata, "sic-3c")
    previews = []
    for t in PREVIEW_THICK_UM:
        inp = _sample_input(atomdata, mat, "Si", 3000.0, t, 30, A_SEED, 1, "SiC preview")
        previews.append(_preview(srim, work, inp, tmp / f"A_preview_{t:g}um"))
        print("preview", previews[-1], flush=True)
    base = _sample_input(atomdata, mat, "Si", 3000.0, A_THICK_UM, A_KP_IONS, A_SEED, 1, "SiC_Si_3MeV")
    kp = Job("A_kp", "tutorial_A_SiC_Si_3MeV_KP", replace(base, title="tutorial A KP"), split=False)
    fc = Job("A_fc", "tutorial_A_SiC_Si_3MeV_FC",
             replace(base, n_ions=A_FC_IONS, calc=2, title="tutorial A FC"), split=False)
    run = _run_jobs(_runner(srim, work, tmp / "A_out", 2), [kp, fc])
    for key, job in (("kp", kp), ("fc", fc)):
        _copy_result(Path(run["jobs"][job.id]["out_dir"]), dest / key, chunks=True)
    ex = {"id": "A", "title": "3 MeV Si → SiC（3C）2 µm", "design": DESIGN,
          "generated_at": datetime.now().isoformat(timespec="seconds"), "srim": "SRIM-2013.00",
          "seconds": run["seconds"], "library_id": "sic-3c", "library_resolved": res,
          "beam": {"ion": "Si", "energy_keV": 3000.0, "mass": base.beam.mass, "angle_deg": 0.0},
          "target": {"thickness_um": A_THICK_UM, "density": mat.density,
                     "atoms": [asdict(a) for a in mat.atoms]},
          "runs": {"kp": {"n_ions": A_KP_IONS, "calc": 1, "seed": A_SEED, "split": False},
                   "fc": {"n_ions": A_FC_IONS, "calc": 2, "seed": A_SEED, "split": False}},
          "previews": previews, "rules": _rules_snapshot(),
          "plan": {"current_uA": 1.0, "charge": 2, "area_cm2": 1.0, "target_dpa": 1.0, "phi": 1.0e16}}
    (dest / "example.json").write_text(json.dumps(ex, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


def _resolver(atomdata):
    from srim_studio.core.ed import load_db
    from srim_studio.core.ed.srim_usage import load_srim_usage
    from srim_studio.core.materials import material_from_formula
    records, sources = load_db()
    usages = load_srim_usage()

    def resolve(formula: str):
        try:
            return material_from_formula(formula, formula, None, atomdata, records, sources, "element_only",
                                         usages=usages)
        except ValueError:
            el = atomdata.get(formula)
            if el is None or not el.density > 0:
                raise
            m = material_from_formula(formula, formula, el.density, atomdata, records, sources, "element_only",
                                      usages=usages)
            m.density_source = "SRIM-2013 ATOMDATA (element density)"
            return m
    return resolve, records, sources


def build_b(srim: Path, work: Path, tmp: Path, dest: Path, atomdata) -> None:
    from srim_studio.core import degrader as dg
    from srim_studio.core.ed.srim_usage import usage_ed_records, load_srim_usage
    from srim_studio.core.params.model import load_params
    from srim_studio.core.scheduler import Job
    mat, res = _library_material(atomdata, "f82h")
    thick, tries = None, []
    t = B_STEP_UM
    while t <= B_MAX_UM:
        inp = _sample_input(atomdata, mat, "He", 3000.0, t, 30, B_SEED, 1, "F82H preview")
        tries.append(_preview(srim, work, inp, tmp / f"B_preview_{t:g}um"))
        print("preview", tries[-1], flush=True)
        if tries[-1]["ok"]:
            thick = t
            break
        t += B_STEP_UM
    if thick is None:
        raise RuntimeError("試料の厚さが決まりません")
    resolve, records, sources = _resolver(atomdata)
    preset = next(p for p in dg.builtin_presets() if p["id"] == "kasada-18")
    wheel = dg.degrader_from_preset(preset, "dg-example-b", resolve=resolve)
    errs, _ = dg.validate(wheel)
    if errs:
        raise RuntimeError("\n".join(errs))
    sample_inp = _sample_input(atomdata, mat, "He", 3000.0, thick, B_IONS, B_SEED, 1, "tutorial B")
    sample = Job("B", "tutorial_B_F82H_He_3MeV", sample_inp, split=False)
    plan = dg.plan_jobs(wheel, sample)
    run = _run_jobs(_runner(srim, work, tmp / "B_raw", 4), plan.jobs())
    stack = {tp.key: Path(run["jobs"][tp.stack.id]["out_dir"]) for tp in plan.types}
    trans = {tp.key: Path(run["jobs"][tp.transmit.id]["out_dir"]) for tp in plan.types if tp.transmit is not None}
    bundle = tmp / "B_bundle"
    precs, psrc = load_params(atomdata=atomdata)
    usages = load_srim_usage()
    refs_db = (records + [x for u in usages for x in usage_ed_records(u)], precs, {**psrc, **sources})
    checks = dg.check_shields(plan.degrader, plan.sample.beam, _no_table)
    summary = dg.finish(plan, stack, trans, bundle, {"srim-studio": "tutorial-example", "SRIM": "SRIM-2013"},
                        checks, refs_db)
    dest.mkdir(parents=True, exist_ok=True)
    for name, folder in summary["folders"].items():
        src = Path(folder)
        shutil.copytree(src, dest / src.name, ignore=shutil.ignore_patterns("profile.png"))
    data = json.loads((bundle / dg.DEGRADER_FILE).read_text(encoding="utf-8"))
    data["folders"] = {k: Path(v).name for k, v in data["folders"].items()}      # 置き場からの相対（入れるときに戻す）
    (dest / dg.DEGRADER_FILE).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    shutil.copy2(bundle / "degrader_summary.csv", dest / "degrader_summary.csv")
    ex = {"id": "B", "title": "He 3 MeV ＋ 笠田研 18 穴 → F82H", "design": DESIGN,
          "generated_at": datetime.now().isoformat(timespec="seconds"), "srim": "SRIM-2013.00",
          "seconds": run["seconds"], "library_id": "f82h", "preset_id": "kasada-18",
          "thickness_um": thick, "thickness_rule": f"穴の種類の試し撃ちで ok になる最小の {B_STEP_UM:g} µm 刻み",
          "thickness_tries": tries, "n_ions_per_type": B_IONS, "seed": B_SEED, "split": False, "calc": 1,
          "wheel": plan.degrader.to_dict(), "duty": float(plan.duty)}
    (dest / "example.json").write_text(json.dumps(ex, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("srim", nargs="?", default="")
    ap.add_argument("--scratch", default="")
    ap.add_argument("--out", default=str(ROOT / "srim_studio" / "tutorial" / "examples"))
    ap.add_argument("--only", choices=("A", "B"), default="")
    ap.add_argument("--texts-only", action="store_true")
    a = ap.parse_args(argv)
    from srim_studio import i18n
    i18n.set_language("ja")          # 例題に残す旧い欄の文は日本語（今の言語に依らない）
    if a.texts_only:
        texts_only(Path(a.out))
        return 0
    if not a.srim:
        ap.error("SRIM-2013 のフォルダを指定してください（--texts-only のときだけ省けます）")
    sys.stdout.reconfigure(encoding="utf-8")
    scratch = Path(a.scratch or tempfile.mkdtemp(prefix="srim_tut_"))
    scratch.mkdir(parents=True, exist_ok=True)
    os.environ["LOCALAPPDATA"] = str(scratch / "localappdata")        # 本物の %LOCALAPPDATA%\SRIMStudio に触らない
    import srim_studio
    print("srim_studio:", srim_studio.__file__, flush=True)
    assert Path(srim_studio.__file__).resolve().parents[1] == ROOT, "このリポジトリの srim_studio を読んでいない"
    from srim_studio.core.elements import load_atomdata
    srim = Path(a.srim)
    atomdata = load_atomdata(srim / "Data" / "ATOMDATA")
    work, tmp, out = scratch / "work", scratch / "tmp", Path(a.out)
    for d in (work, tmp):
        d.mkdir(parents=True, exist_ok=True)
    if a.only in ("", "A"):
        shutil.rmtree(out / A_DIR, ignore_errors=True)
        build_a(srim, work, tmp, out / A_DIR, atomdata)
    if a.only in ("", "B"):
        shutil.rmtree(out / B_DIR, ignore_errors=True)
        build_b(srim, work, tmp, out / B_DIR, atomdata)
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"同梱の大きさ {size / 1e6:.2f} MB", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
