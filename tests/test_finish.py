"""案 H：TRIM の出力を書き終えたかの判定（本物の TRIM は使わない）。"""
import subprocess
import sys
import time
from pathlib import Path

import pytest

from srim_studio.core import finish

FIX = Path(__file__).parent / "fixtures"
PY = getattr(sys, "_base_executable", sys.executable)   # venv の python.exe は本体を子として起動する（ファイルを開くのは子）


def _table(name: str, n: int = 200, rows: int = 100) -> bytes:
    head = [f"  {name}  header", f" Total Ions calculated ={n:.2f}", "   DEPTH   A   B"]
    body = [f"{(i + 1) * 300}.E-01  1.0E-02  2.0E-03" for i in range(rows)]
    return ("\r\n".join(head + body) + "\r\n").encode("latin-1")


def _tdata(n: int = 200) -> bytes:
    return (f"TRIM\r\nTotal Ions calculated =  {n:06d}\r\n     LATERAL.txt  -- Lateral Spread of Ions\r\n"
            ).encode("latin-1")


def _novac_kp() -> bytes:
    return b"header\r\n There are NO Replacement Collisions calculated.\r\n"


def _worker(tmp_path, n=200, calc=1) -> Path:
    w = tmp_path / "w01"
    (w / "SRIM Outputs").mkdir(parents=True)
    (w / "TDATA.txt").write_bytes(_tdata(n))
    for name in finish.TABLE_FILES:
        (w / f"{name}.txt").write_bytes(_table(name, n))
    (w / "NOVAC.txt").write_bytes(_novac_kp() if calc == 1 else _table("NOVAC", n))
    return w


def test_complete_outputs_have_no_problem():
    for name in finish.TABLE_FILES:
        assert finish.output_problem(name, _table(name), 200, 1) is None
    assert finish.output_problem("TDATA", _tdata(), 200, 1) is None
    assert finish.output_problem("NOVAC", _novac_kp(), 200, 1) is None
    assert finish.output_problem("NOVAC", _table("NOVAC"), 200, 2) is None


def test_partially_written_file_is_not_complete():
    full = _table("VACANCY")
    for cut in (len(full) // 3, len(full) // 2, len(full) - 1, len(full) - 30):
        assert finish.output_problem("VACANCY", full[:cut], 200, 1) is not None
    assert finish.output_problem("TDATA", _tdata()[:-10], 200, 1) is not None
    assert finish.output_problem("VACANCY", _table("VACANCY", rows=99), 200, 1) is not None


def test_totals_must_equal_chunk_ions():
    assert "Total Ions" in finish.output_problem("RANGE", _table("RANGE", 199), 200, 1)
    assert finish.output_problem("TDATA", _tdata(199), 200, 1) is not None
    frac = _table("RANGE").replace(b"=200.00", b"=199.39")   # 突き抜けたイオンがあると端数になる → 待つ
    assert finish.output_problem("RANGE", frac, 200, 1) is not None
    assert finish.output_problem("NOVAC", b"something else\r\n", 200, 1) is not None


def test_real_fixture_vacancy_is_complete():
    data = (FIX / "vacancy_fc" / "VACANCY_c1.txt").read_bytes()
    n = int(float(finish._TOTAL_RE.search(data.decode("latin-1")).group(1)))
    assert finish.output_problem("VACANCY", data, n, 2) is None


def test_read_exclusive_fails_while_someone_has_the_file_open(tmp_path):
    p = tmp_path / "VACANCY.txt"
    p.write_bytes(_table("VACANCY"))
    with open(p, "rb"):
        with pytest.raises(OSError):
            finish.read_exclusive(p)
    assert finish.read_exclusive(p) == _table("VACANCY")


_HOLD = ("import sys, time\n"
         "f = open(sys.argv[1], 'ab')\n"
         "print('open', flush=True)\n"
         "sys.stdin.readline()\n"
         "f.close()\n"
         "print('closed', flush=True)\n"
         "sys.stdin.readline()\n")


@pytest.fixture
def holder(tmp_path):
    """子プロセスがファイルを開いたまま待つ（TRIM の代わり。自分が起動したプロセスのハンドル一覧を読む）。"""
    procs = []

    def start(path):
        p = subprocess.Popen([PY, "-c", _HOLD, str(path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             text=True)
        assert p.stdout.readline().strip() == "open"
        procs.append(p)
        return p
    yield start
    for p in procs:
        p.kill()
        p.wait()


def test_open_files_lists_the_childs_file(tmp_path, holder):
    p = tmp_path / "x.txt"
    p.write_bytes(b"a")
    child = holder(p)
    names = [Path(x).name for x in finish.open_files(int(child._handle))]
    assert "x.txt" in names
    child.stdin.write("\n")
    child.stdin.flush()
    assert child.stdout.readline().strip() == "closed"
    assert "x.txt" not in [Path(x).name for x in finish.open_files(int(child._handle))]


def test_verify_done_waits_for_a_file_the_process_still_has_open(tmp_path, holder):
    w = _worker(tmp_path)
    child = holder(w / "VACANCY.txt")
    why, _ = finish.verify_done(int(child._handle), w, 200, 1, (0,) * 6)
    assert why is not None and "VACANCY" in why
    child.stdin.write("\n")
    child.stdin.flush()
    assert child.stdout.readline().strip() == "closed"
    why, temps = finish.verify_done(int(child._handle), w, 200, 1, (0,) * 6)
    assert why is None and temps == []


def test_verify_done_refuses_a_file_locked_by_someone_else(tmp_path, holder):
    w = _worker(tmp_path)
    other = holder(tmp_path / "unrelated.txt")       # 判定する相手のプロセス（ワーカーのファイルは開いていない）
    with open(w / "RANGE.txt", "rb"):                  # ほかの誰かが開いている
        why, _ = finish.verify_done(int(other._handle), w, 200, 1, (0,) * 6)
    assert why is not None and "RANGE" in why
    assert finish.verify_done(int(other._handle), w, 200, 1, (0,) * 6)[0] is None


def test_verify_done_needs_every_output_and_requested_disk_file(tmp_path, holder):
    w = _worker(tmp_path, calc=2)
    other = holder(tmp_path / "unrelated.txt")
    h = int(other._handle)
    assert finish.verify_done(h, w, 200, 2, (0,) * 6)[0] is None
    assert finish.verify_done(h, w, 200, 2, (0, 0, 1, 0, 0, 0))[0] is not None     # TRANSMIT.txt が無い
    (w / "SRIM Outputs" / "TRANSMIT.txt").write_bytes(b"head\r\n")
    assert finish.verify_done(h, w, 200, 2, (0, 0, 1, 0, 0, 0))[0] is None
    (w / "PHONON.txt").write_bytes(_table("PHONON")[:-200])                        # 途中まで
    assert "PHONON" in finish.verify_done(h, w, 200, 2, (0,) * 6)[0]
    (w / "PHONON.txt").unlink()
    assert finish.verify_done(h, w, 200, 2, (0,) * 6)[0] is not None


def test_verify_done_reports_vb_temp_files_the_process_holds(tmp_path, holder):
    w = _worker(tmp_path)
    tmp = tmp_path / "~DF0123ABCD.TMP"
    tmp.write_bytes(b"x")
    child = holder(tmp)
    why, temps = finish.verify_done(int(child._handle), w, 200, 1, (0,) * 6)
    assert why is None and [Path(t).name for t in temps] == ["~DF0123ABCD.TMP"]


def test_trimrun_finish_if_done_skips_until_outputs_exist(tmp_path):
    from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput
    from srim_studio.core.worker import TrimRun
    si = TargetAtom("Si", 14, 28.0855, 1.0, 15.0, 2.0, 4.7)
    inp = TrimInput(Beam("Si", 14, 27.977, 3000.0), [Layer("Si", 30000.0, 2.33, [si])], 10, calc=1)
    run = TrimRun(tmp_path, inp)
    assert run.finish_if_done() is False                     # まだ起動していない

    class Fake:     # 動いているが出力がまだ無いプロセス
        _handle = 0

        def poll(self):
            return None
    run._proc = Fake()
    assert run.finish_if_done() is False and run._early_tries == 0
    t0 = time.perf_counter()
    for _ in range(50):
        run.finish_if_done()
    assert time.perf_counter() - t0 < 1.0


def test_kill_removes_only_the_vb_temp_files_the_process_held(tmp_path, holder, sio2_input):
    from srim_studio.core.worker import TrimRun
    held = tmp_path / "~DF0123ABCD.TMP"
    stale = tmp_path / "~DF89ABCDEF.TMP"            # 以前の実行やほかのプロセスが残したもの（触らない）
    held.write_bytes(b"x")
    stale.write_bytes(b"y")
    run = TrimRun(tmp_path / "w", sio2_input(5, 1))
    run._proc = holder(held)
    run.kill(timeout=10)
    assert run._proc.poll() is not None
    assert not held.exists() and stale.exists()
