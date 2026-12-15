"""案 H（書き終えた TRIM を待たずに止める）と案 B（チャンクごとの足し込み）を本物の TRIM で確かめる。
同じ種で H・B あり／なしを走らせ、チャンクの出力も合算もバイト単位で同じこと、TRIM と一時ファイルが残らないこと。"""
import json
import os
import subprocess
from pathlib import Path

import pytest

from srim_studio.core import nodraw
from srim_studio.core.platform import powershell_exe
from srim_studio.core.scheduler import Job, Runner, speed_key
from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput

pytestmark = pytest.mark.srim
CONC = 16


def _sio2(n: int, calc: int, seed: int, disk=(0, 0, 0, 0, 0, 0)) -> TrimInput:
    si = TargetAtom("Si", 14, 28.0855, 1 / 3, 37.0, 2.0, 4.7)
    o = TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
    return TrimInput(Beam("Si", 14, 27.977, 3000.0), [Layer("SiO2", 30000.0, 2.65, [si, o])], n, calc=calc,
                     seed=seed, disk=disk)


def _speeds(tmp_path: Path, inp: TrimInput) -> Path:
    """同時 16 本と決めた速さ（試し撃ちを省き、両方の実行で同じ 16 チャンクにする）。"""
    curve = {"1": 100.0, "8": 700.0, "16": 1200.0}
    entry = {"sec_per_ion": 0.01, "overhead_sec": 0.3, "best_conc": 16, "curve": curve, "ladder": [1, 8, 16]}
    base = tmp_path / "speeds.json"
    for p in (base, nodraw.speeds_file(base, True)):
        p.write_text(json.dumps({speed_key(inp): entry}))
    return base


def _temp_files() -> set[str]:
    t = Path(os.environ.get("TEMP") or os.environ.get("TMP"))
    return {p.name for p in t.glob("~DF*.TMP")}


def _trim_count() -> int:
    ps = "(Get-Process TRIM -ErrorAction SilentlyContinue | Measure-Object).Count"
    out = subprocess.run([powershell_exe(), "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=60)
    return int(out.stdout.strip() or 0)


def _run(srim_dir, tmp_path, name, inp, fast: bool):
    speeds = _speeds(tmp_path, inp)
    r = Runner(srim_dir, tmp_path / f"work_{name}", tmp_path / f"out_{name}", CONC, speeds_path=speeds,
               no_draw=True, verdict_path=tmp_path / "verdict.json", fast_exit=fast, merge_as_you_go=fast)
    try:
        r.start([Job("J", "J", inp)])
        r.wait()
        st = r.status()
    finally:
        r.cancel()
        r.wait()
    assert st["state"] == "done", st
    assert st["jobs"][0]["state"] == "done", st
    assert st["jobs"][0]["chunks_total"] == CONC
    return Path(st["jobs"][0]["out_dir"]), r


def _files(d: Path) -> dict[str, bytes]:
    return {str(p.relative_to(d)): p.read_bytes() for p in sorted(d.rglob("*"))
            if p.is_file() and (p.parent.name == "merged" or p.parent.parent.name == "chunks")}


@pytest.mark.parametrize("calc,n,disk", [(1, 1600, (0, 0, 0, 0, 0, 0)), (2, 96, (0, 0, 0, 0, 0, 0)),
                                         (2, 64, (1, 1, 1, 0, 1, 0))], ids=["kp", "fc", "fc_disk"])
def test_fast_exit_and_incremental_merge_give_identical_results(srim_dir, tmp_path, calc, n, disk):
    assert _trim_count() == 0, "ほかの TRIM が動いています"
    before = _temp_files()
    inp = _sio2(n, calc, 321, disk)
    slow_dir, slow = _run(srim_dir, tmp_path, "slow", inp, False)
    fast_dir, fast = _run(srim_dir, tmp_path, "fast", inp, True)
    assert slow.early_exits == 0
    assert fast.early_exits >= CONC - 2    # ほぼ全部を確かめて止めた（後片付けが短く自分で先に終わる本もある）
    a, b = _files(slow_dir), _files(fast_dir)
    assert sorted(a) == sorted(b)
    assert len([k for k in a if k.startswith("merged")]) >= 8
    assert len([k for k in a if k.startswith("chunks")]) >= CONC * 9
    diff = [k for k in a if a[k] != b[k]]
    assert diff == []
    assert _trim_count() == 0
    assert _temp_files() - before == set(), "VB の一時ファイルが %TEMP% に残った"
