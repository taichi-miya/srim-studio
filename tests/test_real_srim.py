"""本物の TRIM.exe での受け入れ確認（Task 23 Step 1）。数値の比較は scripts/acceptance.py と docs/acceptance_*.md。"""
import itertools
import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import numpy as np
import pytest

from srim_studio.core.platform import powershell_exe, system32
from srim_studio.core.scheduler import Job, Runner
from srim_studio.core.srimtxt import parse_table, read_total_ions

ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.srim


@pytest.fixture
def runners():
    made = []

    def make(*a, **kw) -> Runner:
        r = Runner(*a, **kw)
        made.append(r)
        return r
    yield make
    for r in made:
        r.cancel()
        r.wait()


def _stop_trim_under(path: Path) -> None:
    """このテストが起動した TRIM.exe（path 配下の実行ファイル）だけを止める。"""
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='TRIM.exe'\" | Where-Object { $_.ExecutablePath "
          "-like ($env:SRIM_STUDIO_TEST_DIR + '*') } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }")
    subprocess.run([powershell_exe(), "-NoProfile", "-Command", ps], capture_output=True, timeout=60,
                   env={**os.environ, "SRIM_STUDIO_TEST_DIR": str(path)})


def test_uneven_jobs_400_and_100(srim_dir, tmp_path, sio2_input, runners):
    r = runners(srim_dir, tmp_path / "w", tmp_path / "o", workers=4)
    r.start([Job("A", "A", sio2_input(400, 0)), Job("B", "B", sio2_input(100, 0))])
    r.wait()
    st = r.status()
    assert st["state"] == "done", st
    assert [(j["state"], j["done_ions"]) for j in st["jobs"]] == [("done", 400), ("done", 100)]
    for j, n in zip(st["jobs"], (400, 100)):
        d = Path(j["out_dir"])
        assert read_total_ions((d / "merged" / "VACANCY.txt").read_text(encoding="latin-1")) == n
        chunks = r.chunks(j["id"])
        assert len(chunks) >= 2 and sum(c.n_ions for c in chunks) == n
        seeds = [c.seed for c in chunks]
        assert len(set(seeds)) == len(seeds)
        tables = [parse_table((d / "chunks" / f"c{c.index:03d}" / "VACANCY.txt").read_text(encoding="latin-1"))
                  for c in chunks]
        for a, b in itertools.combinations(tables, 2):
            assert not np.allclose(a, b)


def test_cancel_two_seconds_after_start(srim_dir, tmp_path, sio2_input, trim_processes, runners):
    before = trim_processes()
    r = runners(srim_dir, tmp_path / "w", tmp_path / "o", workers=4)
    r.start([Job("A", "A", sio2_input(200000, 0))])
    time.sleep(2)
    r.cancel()
    r.wait()
    time.sleep(1)
    st = r.status()
    assert st["state"] == "cancelled" and st["jobs"][0]["state"] == "cancelled"
    assert trim_processes() == before


def test_force_killed_python_leaves_no_trim(srim_dir, tmp_path, trim_processes):
    """アプリ（Python）を taskkill /F で落とす。/T（子プロセスごと）は付けない：TRIM を止めるのはジョブオブジェクト。"""
    before = trim_processes()
    code = textwrap.dedent(f"""
        import time
        from pathlib import Path
        from srim_studio.core.scheduler import Job, Runner
        from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput
        si = TargetAtom("Si", 14, 28.0855, 1 / 3, 37.0, 2.0, 4.7)
        o = TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
        inp = TrimInput(Beam("Si", 14, 27.977, 3000.0), [Layer("SiO2", 30000.0, 2.65, [si, o])], 200000)
        r = Runner(Path({str(srim_dir)!r}), Path({str(tmp_path / 'w')!r}), Path({str(tmp_path / 'o')!r}), 4)
        r.start([Job("A", "A", inp)])
        t0 = time.time()
        while r.status()["jobs"][0]["state"] != "running" and time.time() - t0 < 30:
            time.sleep(0.1)
        time.sleep(1)
        print(r.status()["jobs"][0]["state"], flush=True)
        time.sleep(120)
    """)
    p = subprocess.Popen([sys.executable, "-c", code], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True)
    try:
        line = p.stdout.readline().strip()
        running = trim_processes() - before
        kill = subprocess.run([system32("taskkill.exe"), "/F", "/PID", str(p.pid)], capture_output=True, text=True)
        p.wait(30)
        time.sleep(2)
        left = trim_processes()
    finally:
        if p.poll() is None:
            p.kill()
        _stop_trim_under(tmp_path)
    assert line == "running", p.stderr.read()
    assert kill.returncode == 0, kill.stderr
    assert running >= 1 and left == before
