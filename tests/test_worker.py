import ctypes
import hashlib
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from srim_studio.core import worker
from srim_studio.core.srimtxt import read_total_ions
from srim_studio.core.worker import (OCX_NAMES, RuntimeError_, TrimRun, ensure_runtime,
                                     prepare_worker)


def _fake_srim(src):
    (src / "Data").mkdir(parents=True)
    (src / "SRIM Tutorials").mkdir()
    (src / "SRIM Tutorials" / "a.txt").write_text("x")
    (src / "SRIM-Setup").mkdir()
    (src / "TRIM.exe").write_bytes(b"x" * 100)
    (src / "Data" / "ATOMDATA").write_text("x")
    (src / "doc.pdf").write_text("x")
    (src / "doc.rtf").write_text("x")
    for n in OCX_NAMES:
        (src / "SRIM-Setup" / n).write_bytes(n.encode())


def test_prepare_worker_fake_srim(tmp_path):
    src = tmp_path / "SRIM"
    _fake_srim(src)
    rt = tmp_path / "MSVBVM50.DLL"
    rt.write_bytes(b"dll")
    w = prepare_worker(src, tmp_path / "work", 3, runtime_dll=rt)
    assert w.name == "w03" and (w / "TRIM.exe").exists()
    assert not (w / "SRIM Tutorials").exists() and not list(w.glob("*.pdf")) and not list(w.glob("*.rtf"))
    assert not (w / "SRIM-Setup").exists()
    assert (w / "SRIM Outputs").is_dir() and (w / "SRIM Restore").is_dir()
    assert (w / "MSVBVM50.DLL").read_bytes() == b"dll" and (w / "COMDLG32.OCX").read_bytes() == b"ComDlg32.ocx"
    assert b"comClass" in (w / "TRIM.exe.manifest").read_bytes()
    (w / "marker").write_text("m")
    prepare_worker(src, tmp_path / "work", 3, runtime_dll=rt)  # 内容が同じなら再コピーしない
    assert (w / "marker").exists()


def test_prepare_worker_recopies_tampered_files(tmp_path):
    src = tmp_path / "SRIM"
    _fake_srim(src)
    rt = tmp_path / "MSVBVM50.DLL"
    rt.write_bytes(b"dll")
    w = prepare_worker(src, tmp_path / "work", 1, runtime_dll=rt)
    (w / "MSVBVM50.DLL").write_bytes(b"evil")
    (w / "RICHTX32.OCX").write_bytes(b"evil")
    (w / "TRIM.exe.manifest").write_bytes(b"evil")
    (w / "TRIM.exe").write_bytes(b"y" * 100)  # サイズは同じで中身だけ違う
    (w / "marker").write_text("m")
    w = prepare_worker(src, tmp_path / "work", 1, runtime_dll=rt)
    assert (w / "MSVBVM50.DLL").read_bytes() == b"dll"
    assert (w / "RICHTX32.OCX").read_bytes() == b"RichTx32.ocx"
    assert b"comClass" in (w / "TRIM.exe.manifest").read_bytes()
    assert (w / "TRIM.exe").read_bytes() == b"x" * 100


def test_ensure_runtime_refuses_unsigned(tmp_path):
    src = tmp_path / "SRIM"
    _fake_srim(src)
    (src / "SRIM-Setup" / "MSVBvm50.exe").write_bytes(b"not signed")
    with pytest.raises(RuntimeError_, match="署名"):
        ensure_runtime(src, tmp_path / "work")


class _FakeProc:
    pid, _handle = 4242, 777

    def __init__(self, *a, **k):
        self.args, self.kwargs = a, k

    def poll(self):
        return 0


def _fake_k32(result, calls):
    class K32:
        def SetProcessInformation(self, handle, cls, info, size):
            st = ctypes.cast(info, ctypes.POINTER(worker._PowerThrottlingState)).contents
            calls.append((handle, cls, st.Version, st.ControlMask, st.StateMask, size))
            if isinstance(result, Exception):
                raise result
            return result
    return K32()


@pytest.mark.parametrize("result", [1, 0, OSError("no such function")])
def test_power_throttling_call_failure_ignored(monkeypatch, tmp_path, sio2_input, result):
    calls = []
    monkeypatch.setattr(worker.subprocess, "Popen", _FakeProc)
    monkeypatch.setattr(worker, "_kernel32", lambda: _fake_k32(result, calls))
    run = TrimRun(tmp_path, sio2_input(n_ions=5, seed=1))
    run.start()                                              # 0 が返っても例外でも起動は続ける
    assert run.poll() == 0 and (tmp_path / "TRIM.IN").is_file()
    st_size = ctypes.sizeof(worker._PowerThrottlingState)
    assert calls == [(777, 4, 1, 0x1, 0, st_size)]           # ProcessPowerThrottling, EXECUTION_SPEED を切る
    assert run._proc.kwargs["startupinfo"].wShowWindow == 6  # 窓は今のまま最小化（SW_HIDE にしない）


def test_trimrun_puts_process_in_job(monkeypatch, tmp_path, sio2_input):
    assigned = []

    class Job:
        def assign(self, handle):
            assigned.append(handle)
            return False                                      # 入れられなくても（入れ子のジョブなど）続ける
    monkeypatch.setattr(worker.subprocess, "Popen", _FakeProc)
    monkeypatch.setattr(worker, "_kernel32", lambda: _fake_k32(1, []))
    run = TrimRun(tmp_path, sio2_input(n_ions=5, seed=1), job=Job())
    run.start()
    assert assigned == [777] and run.poll() == 0


def test_job_object_kills_children_on_close():
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        job = worker.JobObject()
        assert job.assign(int(proc._handle))
        job.close()
        assert proc.wait(timeout=10) is not None              # KILL_ON_JOB_CLOSE で OS が止める
        job.close()                                           # 二度目は何もしない
        assert not job.assign(int(proc._handle))
    finally:
        if proc.poll() is None:
            proc.kill()


def test_job_object_bad_handle_is_ignored():
    job = worker.JobObject()
    assert job.assign(0) is False
    job.close()


@pytest.mark.srim
def test_prepare_worker_from_real_srim(srim_dir, tmp_path):
    w = prepare_worker(srim_dir, tmp_path / "work", 3)
    assert w.name == "w03" and (w / "TRIM.exe").stat().st_size > 100_000 and (w / "Data" / "ATOMDATA").exists()
    assert not (w / "SRIM Tutorials").exists() and not list(w.glob("*.pdf")) and (w / "SRIM Outputs").is_dir()


@pytest.mark.srim
def test_real_trim_run(srim_dir, sio2_input, tmp_path):
    w = prepare_worker(srim_dir, tmp_path / "work", 1)
    run = TrimRun(w, sio2_input(n_ions=20, seed=7))
    run.start()
    t0 = time.time()
    while run.poll() is None:
        assert time.time() - t0 < 120
        time.sleep(0.2)
    run.collect(tmp_path / "c1")
    assert read_total_ions((tmp_path / "c1" / "VACANCY.txt").read_text()) == 20
    assert "37.0 50.0" in (tmp_path / "c1" / "TRIM.IN").read_text()


@pytest.mark.srim
def test_real_kill_leaves_no_process(srim_dir, sio2_input, trim_processes, tmp_path):
    before = trim_processes()
    temp = Path(os.environ.get("TEMP") or os.environ.get("TMP"))
    temps_before = {p.name for p in temp.glob("~DF*.TMP")}
    run = TrimRun(prepare_worker(srim_dir, tmp_path / "work", 1), sio2_input(n_ions=100000, seed=1))
    run.start()
    time.sleep(2)
    run.kill()
    time.sleep(1)
    assert run.poll() is not None and trim_processes() == before
    assert {p.name for p in temp.glob("~DF*.TMP")} <= temps_before   # 止めた TRIM の一時ファイルは消した


@pytest.mark.srim
def test_real_collect_includes_disk_option_files(srim_dir, sio2_input, tmp_path):
    w = prepare_worker(srim_dir, tmp_path / "work", 1)
    inp = sio2_input(n_ions=20, seed=3)
    inp.disk = (1, 1, 1, 0, 1, 0)
    run = TrimRun(w, inp)
    run.start()
    t0 = time.time()
    while run.poll() is None:
        assert time.time() - t0 < 120
        time.sleep(0.2)
    run.collect(tmp_path / "c")
    names = {p.name for p in (tmp_path / "c").iterdir()}
    assert "COLLISON.txt" in names and "VACANCY.txt" in names and "TRIM.IN" in names
    assert not list((w / "SRIM Outputs").glob("*.txt"))


@pytest.mark.srim
def test_real_parallel_prepare_cold_cache(srim_dir, tmp_path):
    work = tmp_path / "work"
    errors, ws = [], {}

    def go(i):
        try:
            ws[i] = prepare_worker(srim_dir, work, i)
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    ts = [threading.Thread(target=go, args=(i,)) for i in range(1, 6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errors
    hashes = {hashlib.sha256((w / "MSVBVM50.DLL").read_bytes()).hexdigest() for w in ws.values()}
    assert len(ws) == 5 and len(hashes) == 1
    cache = work / "_runtime"
    assert (cache / "MSVBVM50.DLL.sha256").read_text().strip() == hashes.pop()
    assert sorted(p.name for p in cache.iterdir()) == ["MSVBVM50.DLL", "MSVBVM50.DLL.sha256"]


@pytest.mark.srim
def test_real_run_in_japanese_path(srim_dir, sio2_input, tmp_path):
    w = prepare_worker(srim_dir, tmp_path / "日本語テスト", 1)
    run = TrimRun(w, sio2_input(n_ions=20, seed=7))
    run.start()
    t0 = time.time()
    while run.poll() is None:
        assert time.time() - t0 < 120
        time.sleep(0.2)
    assert run.poll() == 0
    run.collect(tmp_path / "c")
    assert read_total_ions((tmp_path / "c" / "VACANCY.txt").read_text()) == 20


# ---- 見えないデスクトップ（R32） ----

class _FakeDesktop:
    ok, handle, path, reason = True, 4242, "WinSta0\\SRIMStudio-test", ""


def test_trimrun_launches_on_hidden_desktop(monkeypatch, tmp_path, sio2_input):
    spawned = []

    def spawn(exe, cwd, path, flags=0):
        spawned.append((exe.name, path, flags))
        return _FakeProc()
    monkeypatch.setattr(worker, "spawn_on_desktop", spawn)
    monkeypatch.setattr(worker.subprocess, "Popen", lambda *a, **k: pytest.fail("最小化で起動した"))
    monkeypatch.setattr(worker, "_kernel32", lambda: _fake_k32(1, []))
    run = TrimRun(tmp_path, sio2_input(n_ions=5, seed=1), desktop=_FakeDesktop())
    run.start()
    assert spawned == [("TRIM.exe", "WinSta0\\SRIMStudio-test", 0)] and run.hidden and run.desktop_reason == ""


def test_trimrun_falls_back_to_minimized_when_desktop_launch_fails(monkeypatch, tmp_path, sio2_input):
    def spawn(*a, **k):
        raise OSError(8, "CreateProcessW")
    monkeypatch.setattr(worker, "spawn_on_desktop", spawn)
    monkeypatch.setattr(worker.subprocess, "Popen", _FakeProc)
    monkeypatch.setattr(worker, "_kernel32", lambda: _fake_k32(1, []))
    run = TrimRun(tmp_path, sio2_input(n_ions=5, seed=1), desktop=_FakeDesktop())
    run.start()
    assert not run.hidden and "見えないデスクトップで起動できませんでした" in run.desktop_reason
    assert run._proc.kwargs["startupinfo"].wShowWindow == 6


def test_trimrun_ignores_desktop_that_could_not_be_created(monkeypatch, tmp_path, sio2_input):
    bad = _FakeDesktop()
    bad.ok = False
    monkeypatch.setattr(worker.subprocess, "Popen", _FakeProc)
    monkeypatch.setattr(worker, "_kernel32", lambda: _fake_k32(1, []))
    run = TrimRun(tmp_path, sio2_input(n_ions=5, seed=1), desktop=bad)
    run.start()
    assert not run.hidden and run.desktop is None


def test_check_dialog_kills_and_reports(monkeypatch, tmp_path, sio2_input):
    class Proc(_FakeProc):
        pid = 99
        code = None

        def poll(self):
            return self.code
    killed, seen = [], []
    monkeypatch.setattr(worker.subprocess, "Popen", Proc)
    monkeypatch.setattr(worker, "_kernel32", lambda: _fake_k32(1, []))
    monkeypatch.setattr(worker, "find_dialogs", lambda desk, pid: seen.append((desk, pid)) or
                        ["Run-time error '62': Input past end of file（TRIM）"])
    run = TrimRun(tmp_path, sio2_input(n_ions=5, seed=1))
    run.start()
    monkeypatch.setattr(run, "kill", lambda: killed.append(1))
    text = run.check_dialog()
    assert text == "TRIM がエラーを出しました：Run-time error '62': Input past end of file（TRIM）"
    assert seen == [(None, 99)] and killed == [1]
    assert run.check_dialog() == text and len(seen) == 1          # 2 回目は探さない


def test_hidden_desktop_spawn_and_dialog_watch(tmp_path):
    """本物の見えないデスクトップに、メッセージボックスを出すだけのプロセスを起動し、文面を読んで止める。"""
    d = worker.hidden_desktop()
    assert d.ok, d.reason
    script = tmp_path / "mbox.py"
    script.write_text("import ctypes\nctypes.windll.user32.MessageBoxW(None, 'Run-time error 62:\\nInput past end', "
                      "'TRIM', 0x10)\n")
    k32, _ = worker._desk_api()
    si = worker._StartupInfoW()
    si.cb, si.lpDesktop = ctypes.sizeof(si), d.path
    pi = worker._ProcessInformation()
    exe = getattr(sys, "_base_executable", sys.executable)           # venv の python.exe は子を作るので本体を使う
    cmd = ctypes.create_unicode_buffer(subprocess.list2cmdline([exe, "-I", str(script)]))
    assert k32.CreateProcessW(exe, cmd, None, None, False, 0, None, None, ctypes.byref(si), ctypes.byref(pi))
    proc = worker.WinProcess(pi.hProcess, pi.dwProcessId)
    k32.CloseHandle(pi.hThread)
    try:
        texts, t0 = [], time.time()
        while not texts and time.time() - t0 < 20:
            time.sleep(0.2)
            texts = worker.find_dialogs(d.handle, proc.pid)
        assert texts == ["Run-time error 62: Input past end（TRIM）"]
        assert worker.windows_of(proc.pid) == []                      # 今のデスクトップには窓が無い
    finally:
        proc.kill()
    assert proc.wait(10) == 1 and proc.poll() == 1


@pytest.mark.srim
def test_real_trim_hidden_desktop_same_output_and_no_window(srim_dir, sio2_input, tmp_path):
    """見えないデスクトップで走らせても出力はバイト単位で同じ。走っている間、今のデスクトップに TRIM の窓は無い。"""
    from srim_studio.core import nodraw
    w = prepare_worker(srim_dir, tmp_path / "work", 1)
    d = worker.hidden_desktop()
    job = worker.JobObject()
    outs = {}
    try:
        for desk in (d, None):
            run = TrimRun(w, sio2_input(n_ions=100, seed=31), job=job, no_draw=True, desktop=desk)
            run.start()
            assert run.hidden is (desk is not None)
            t0, default_wins = time.time(), set()
            while run.poll() is None:
                assert time.time() - t0 < 120
                if desk is not None:
                    default_wins.update(worker.windows_of(run._proc.pid))
                assert run.check_dialog() is None
                time.sleep(0.1)
            assert run.poll() == 0 and default_wins == set()
            outs[desk is not None] = nodraw.read_outputs(w)
    finally:
        job.close()
    assert nodraw.compare_outputs(outs[False], outs[True]) is None


@pytest.mark.srim
def test_real_trim_error_dialog_is_reported(srim_dir, sio2_input, tmp_path, monkeypatch):
    w = prepare_worker(srim_dir, tmp_path / "work", 1)
    monkeypatch.setattr(worker, "write_trim_in", lambda inp: "garbage\r\n")
    run = TrimRun(w, sio2_input(n_ions=10, seed=1), desktop=worker.hidden_desktop())
    run.start()
    t0 = time.time()
    while run.poll() is None and not run.check_dialog():
        assert time.time() - t0 < 60
        time.sleep(0.3)
    run.kill()
    assert run.error_text and run.error_text.startswith("TRIM がエラーを出しました：Run-time error")
