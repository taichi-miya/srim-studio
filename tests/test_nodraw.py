"""描画の停止（R30、Task 6c）。照らし合わせ・書き換えるバイト・失敗時の戻り方・判定の保存・設定・同時本数。
@pytest.mark.srim は本物の TRIM.exe（書き換えあり・なしで出力が同じ、8 本同時の伸び）。"""
import json
import subprocess
import time
from pathlib import Path

import pytest

from srim_studio.core import nodraw, scheduler, worker
from srim_studio.core.config import Config, load_config, save_config
from srim_studio.core.nodraw import NoDrawError, NoDrawFatal
from srim_studio.core.scheduler import Job, Runner, effective_conc, next_conc, speed_key
from srim_studio.core.worker import TrimRun, prepare_worker

RECT = bytes.fromhex("b888100000ba40700010ffd2c2140090")      # NtGdiRectangle（この PC の SysWOW64）
INV = bytes.fromhex("b803100c00ba40700010ffd2c20c0090")       # NtUserInvalidateRect
POLY = bytes.fromhex("b868100000ba40700010ffd2c2140090")      # NtGdiPolyPatBlt
STUBS = {"NtGdiRectangle": (0x1a10, RECT), "NtUserInvalidateRect": (0x11c0, INV), "NtGdiPolyPatBlt": (0x1810, POLY)}
BASE = 0x76500000


def _relocated(b: bytes) -> bytes:
    """読み込み時に +6〜+9（edx の番地）だけが変わった形。"""
    return b[:6] + b"\x40\x70\xbe\x76" + b[10:]


class FakeMem:
    """ProcessMemory の代わり。書き込み・止める・再開の回数を数える。"""

    def __init__(self, stubs=STUBS, base=BASE, appear_after=0, fail_write_at=None, fail_restore=False,
                 suspend_ok=True, resume_ok=True, exited=False):
        self.mem = {base + rva: bytearray(_relocated(b)) for rva, b in stubs.values()}
        self.base, self.appear_after, self.calls = base, appear_after, 0
        self.fail_write_at, self.fail_restore = fail_write_at, fail_restore
        self.suspend_ok, self.resume_ok, self._exited = suspend_ok, resume_ok, exited
        self.writes, self.suspended, self.resumed = [], 0, 0

    def module_base(self, name):
        self.calls += 1
        return self.base if name == "win32u.dll" and self.calls > self.appear_after else None

    def exited(self):
        return self._exited

    def suspend(self):
        self.suspended += 1
        return self.suspend_ok

    def resume(self):
        self.resumed += 1
        return self.resume_ok

    def read(self, addr, n):
        for a, b in self.mem.items():
            if a <= addr < a + 16:
                return bytes(b[addr - a:addr - a + n])
        raise OSError(299, "ReadProcessMemory")

    def write(self, addr, data):
        is_restore = any(w == addr for w, _ in self.writes)
        self.writes.append((addr, bytes(data)))
        if (self.fail_write_at is not None and len(self.writes) == self.fail_write_at) or \
                (is_restore and self.fail_restore):
            raise OSError(5, "WriteProcessMemory")
        self.mem[addr][:len(data)] = data


# ---- ディスクの win32u.dll と形 ----

def test_disk_stubs_from_real_win32u():
    if not nodraw.syswow64("win32u.dll").is_file():
        pytest.skip("SysWOW64 の win32u.dll が無い")
    stubs = nodraw.disk_stubs()
    assert set(stubs) == set(nodraw.TARGETS)
    for name, (rva, b) in stubs.items():
        nodraw.check_shape(name, b)
        assert rva > 0 and len(b) == 16


@pytest.mark.parametrize("bad", [
    "b988100000ba40700010ffd2c2140090",     # mov eax ではない
    "b888100000bb40700010ffd2c2140090",     # mov edx ではない
    "b888100000ba40700010ffd3c2140090",     # call edx ではない
    "b888100000ba40700010ffd2c3140090",     # ret NN ではない（ret）
    "b888100000ba40700010ffd2c2140190",     # ret の引数が 256 以上
    "b888100000ba4070",                     # 短い
])
def test_check_shape_rejects(bad):
    with pytest.raises(NoDrawError):
        nodraw.check_shape("x", bytes.fromhex(bad))


def test_disk_stubs_unreadable(tmp_path):
    with pytest.raises(NoDrawError):
        nodraw.disk_stubs(tmp_path / "missing.dll")
    (tmp_path / "bad.dll").write_bytes(b"MZ" + b"\0" * 100)
    with pytest.raises(NoDrawError):
        nodraw.disk_stubs(tmp_path / "bad.dll")


def test_check_stub_ignores_only_relocated_operand():
    nodraw.check_stub("r", _relocated(RECT), RECT)              # +6〜+9 だけ違うのは同じ形
    for i in (0, 1, 4, 5, 10, 11, 12, 13, 14, 15):
        m = bytearray(_relocated(RECT))
        m[i] ^= 0xFF
        with pytest.raises(NoDrawError):
            nodraw.check_stub("r", bytes(m), RECT)


def test_patched_bytes_copies_ret_operand():
    assert nodraw.patched_bytes(RECT) == bytes.fromhex("b801000000c21400")
    assert nodraw.patched_bytes(INV) == bytes.fromhex("b801000000c20c00")
    assert nodraw.patched_bytes(POLY) == bytes.fromhex("b801000000c21400")


def test_patched_bytes_return_value():
    sel = bytes.fromhex("b8c7100000ba40700010ffd2c20c0090")    # NtUserSelectPalette の形（引数 3 個）
    real = bytes.fromhex("b84f100000ba40700010ffd2c2040090")   # NtUserRealizePalette の形（引数 1 個）
    assert nodraw.patched_bytes(sel, 0) == bytes.fromhex("b800000000c20c00")
    assert nodraw.patched_bytes(real, 0) == bytes.fromhex("b800000000c20400")
    assert nodraw.patched_bytes(sel, -1) == bytes.fromhex("b8ffffffffc20c00")


def test_targets_are_result_ignoring_entries():
    """止める入口と戻り値（測って確かめた組だけ）。GetDC・ExtGetObjectW・DestroyWindow は止めると TRIM が壊れる。"""
    assert nodraw.TARGETS == {"NtGdiRectangle": 1, "NtUserInvalidateRect": 1, "NtGdiPolyPatBlt": 1,
                              "NtUserSelectPalette": 0, "NtUserRealizePalette": 0}
    for bad in ("NtUserGetDC", "NtUserReleaseDC", "NtGdiExtGetObjectW", "NtUserDestroyWindow"):
        assert bad not in nodraw.TARGETS


# ---- 書き換えと、途中で失敗したときの戻り方 ----

def test_apply_patch_success():
    mem = FakeMem(appear_after=3)
    rep = nodraw.apply_patch(mem, STUBS, timeout=1)
    assert mem.suspended == 1 and mem.resumed == 1 and len(mem.writes) == 3
    for name, (rva, disk) in STUBS.items():
        after = mem.read(BASE + rva, 16)
        assert after[:8] == nodraw.patched_bytes(disk) and after[8:] == _relocated(disk)[8:]
        assert rep["stubs"][name]["after"] == after.hex()


def test_apply_patch_mismatch_writes_nothing():
    mem = FakeMem()
    mem.mem[BASE + 0x11c0][0] = 0xE9           # 何かが先に書き換えている（フック）
    with pytest.raises(NoDrawError) as e:
        nodraw.apply_patch(mem, STUBS, timeout=1)
    assert not isinstance(e.value, NoDrawFatal) and mem.writes == [] and mem.resumed == 1


def test_apply_patch_write_failure_restores():
    mem = FakeMem(fail_write_at=2)
    with pytest.raises(NoDrawError) as e:
        nodraw.apply_patch(mem, STUBS, timeout=1)
    assert not isinstance(e.value, NoDrawFatal) and mem.resumed == 1
    for rva, disk in STUBS.values():                         # 書いた分は元に戻っている
        assert mem.read(BASE + rva, 16) == _relocated(disk)


def test_apply_patch_restore_failure_is_fatal():
    mem = FakeMem(fail_write_at=2, fail_restore=True)
    with pytest.raises(NoDrawFatal):
        nodraw.apply_patch(mem, STUBS, timeout=1)
    assert mem.resumed == 1


def test_apply_patch_resume_failure_is_fatal():
    with pytest.raises(NoDrawFatal):
        nodraw.apply_patch(FakeMem(resume_ok=False), STUBS, timeout=1)


def test_apply_patch_suspend_failure_writes_nothing():
    mem = FakeMem(suspend_ok=False)
    with pytest.raises(NoDrawError) as e:
        nodraw.apply_patch(mem, STUBS, timeout=1)
    assert not isinstance(e.value, NoDrawFatal) and mem.writes == []


def test_apply_patch_module_timeout_and_exit():
    mem = FakeMem(appear_after=10 ** 9)
    with pytest.raises(NoDrawError, match="読み込まれませんでした"):
        nodraw.apply_patch(mem, STUBS, timeout=0.05)
    assert mem.suspended == 0 and mem.writes == []
    with pytest.raises(NoDrawError, match="終了しました"):
        nodraw.apply_patch(FakeMem(appear_after=10 ** 9, exited=True), STUBS, timeout=5)


def test_patch_new_process_resume_failure_is_fatal():
    with pytest.raises(NoDrawFatal):
        nodraw.patch_new_process(1, STUBS, mem_factory=lambda h: FakeMem(resume_ok=False))


# ---- TrimRun：失敗したら書き換えなしで走る ----

class _Proc:
    launches: list = []
    pid, _handle = 4242, 777

    def __init__(self, *a, **k):
        self.kwargs = k
        _Proc.launches.append(k.get("creationflags", 0))

    def poll(self):
        return 0

    def wait(self, timeout=None):
        return 0


@pytest.fixture
def fake_launch(monkeypatch):
    _Proc.launches = []
    monkeypatch.setattr(worker.subprocess, "Popen", _Proc)
    monkeypatch.setattr(worker, "disable_power_throttling", lambda h: True)
    monkeypatch.setattr(nodraw, "disk_stubs", lambda path=None: STUBS)
    return _Proc.launches


def test_trimrun_patched(fake_launch, monkeypatch, tmp_path, sio2_input):
    monkeypatch.setattr(nodraw, "patch_new_process", lambda h, stubs: {"stubs": {}})
    run = TrimRun(tmp_path, sio2_input(5, 1), no_draw=True)
    run.start()
    assert fake_launch == [worker.CREATE_SUSPENDED] and run.no_draw_applied and run.no_draw_reason == ""


def test_trimrun_default_is_not_suspended(fake_launch, tmp_path, sio2_input):
    run = TrimRun(tmp_path, sio2_input(5, 1))
    run.start()
    assert fake_launch == [0] and not run.no_draw_applied


def test_trimrun_disk_mismatch_runs_unpatched(fake_launch, monkeypatch, tmp_path, sio2_input):
    def bad(path=None):
        raise NoDrawError("NtGdiRectangle の形が想定と違います")
    monkeypatch.setattr(nodraw, "disk_stubs", bad)
    run = TrimRun(tmp_path, sio2_input(5, 1), no_draw=True)
    run.start()
    assert fake_launch == [0] and not run.no_draw_applied and "形が想定と違います" in run.no_draw_reason


def test_trimrun_patch_refused_keeps_running(fake_launch, monkeypatch, tmp_path, sio2_input):
    def refuse(h, stubs):
        raise NoDrawError("メモリを読み書きできませんでした（[WinError 5] アクセスが拒否されました）")
    monkeypatch.setattr(nodraw, "patch_new_process", refuse)
    run = TrimRun(tmp_path, sio2_input(5, 1), no_draw=True)
    run.start()
    assert fake_launch == [worker.CREATE_SUSPENDED] and not run.no_draw_applied and "拒否" in run.no_draw_reason


@pytest.mark.parametrize("exc", [NoDrawFatal("TRIM を再開できませんでした"), RuntimeError("boom")])
def test_trimrun_fatal_relaunches_unpatched(fake_launch, monkeypatch, tmp_path, sio2_input, exc):
    killed = []

    def fatal(h, stubs):
        raise exc
    monkeypatch.setattr(nodraw, "patch_new_process", fatal)
    monkeypatch.setattr(TrimRun, "kill", lambda self: killed.append(self._proc))
    run = TrimRun(tmp_path, sio2_input(5, 1), no_draw=True)
    run.start()
    assert fake_launch == [worker.CREATE_SUSPENDED, 0] and len(killed) == 1 and not run.no_draw_applied
    assert run.no_draw_reason


class _Stubborn:
    """taskkill が効かない TRIM。TerminateProcess（kill）で初めて止まる。terminate_works=False なら止まらない。"""
    pid, _handle = 4343, 778

    def __init__(self, terminate_works=True):
        self.alive, self.terminated, self.works = True, 0, terminate_works

    def poll(self):
        return None if self.alive else 1

    def wait(self, timeout=None):
        if self.alive:
            raise worker.subprocess.TimeoutExpired("TRIM.exe", timeout)
        return 1

    def kill(self):
        self.terminated += 1
        if self.works:
            self.alive = False


class _Done:
    returncode = 128


def test_kill_falls_back_to_terminate_when_taskkill_fails(monkeypatch, tmp_path, sio2_input):
    monkeypatch.setattr(worker.subprocess, "run", lambda *a, **k: _Done())
    run = TrimRun(tmp_path, sio2_input(5, 1))
    run._proc = p = _Stubborn()
    run.kill(timeout=0.01)
    assert p.terminated == 1 and p.poll() is not None


def test_relaunch_refuses_while_old_trim_alive(fake_launch, monkeypatch, tmp_path, sio2_input):
    monkeypatch.setattr(worker.subprocess, "run", lambda *a, **k: _Done())
    run = TrimRun(tmp_path, sio2_input(5, 1), no_draw=True)
    run._proc = p = _Stubborn(terminate_works=False)
    with pytest.raises(RuntimeError, match="起動し直せません"):
        run._relaunch("再開できませんでした")
    assert p.terminated == 1 and fake_launch == []   # 同じフォルダで 2 本目を起動しない


# ---- 判定の保存・設定 ----

def _srim(tmp_path, content=b"trim-a") -> Path:
    d = tmp_path / "SRIM"
    d.mkdir(exist_ok=True)
    (d / "TRIM.exe").write_bytes(content)
    return d


def test_verdict_roundtrip_and_identity_change(tmp_path, monkeypatch):
    dll = tmp_path / "win32u.dll"
    dll.write_bytes(b"w1")
    srim, vp = _srim(tmp_path), tmp_path / "check.json"
    ident = nodraw.identity(srim, dll)
    assert nodraw.load_verdict(vp, ident) is None
    nodraw.save_verdict(vp, ident, False, "不一致", {"check": "x"})
    v = nodraw.load_verdict(vp, ident)
    assert v["ok"] is False and v["reason"] == "不一致" and v["trim_sha256"] == ident["trim_sha256"]
    time.sleep(0.01)
    (srim / "TRIM.exe").write_bytes(b"trim-b")                  # TRIM が変われば別の組（確かめ直す）
    assert nodraw.load_verdict(vp, nodraw.identity(srim, dll)) is None
    monkeypatch.setattr(nodraw, "TARGETS", {**nodraw.TARGETS, "NtUserDrawMenuBar": 1})
    assert ident["targets"] != nodraw.identity(srim, dll)["targets"]   # 止める入口が変われば確かめ直す
    nodraw.forget_verdict(vp, ident)
    assert nodraw.load_verdict(vp, ident) is None


def test_state_and_speeds_file(tmp_path, monkeypatch):
    vp = tmp_path / "check.json"
    srim = _srim(tmp_path)
    assert nodraw.state(False, srim, vp)[0] == "off"
    assert nodraw.state(True, tmp_path / "none", vp)[0] == "unavailable"
    assert nodraw.state(True, srim, vp)[0] == "unchecked" and nodraw.expected_active(True, srim, vp)
    nodraw.save_verdict(vp, nodraw.identity(srim), False, "x")
    assert nodraw.state(True, srim, vp)[0] == "failed" and not nodraw.expected_active(True, srim, vp)
    assert nodraw.speeds_file(tmp_path / "speeds.json", True).name == "speeds_nodraw.json"
    assert nodraw.speeds_file(tmp_path / "speeds.json", False).name == "speeds.json"


def test_compare_outputs():
    a = {n: n.encode() for n in nodraw.COMPARE_FILES}
    assert nodraw.compare_outputs(a, dict(a)) is None
    assert "VACANCY" in nodraw.compare_outputs(a, {**a, "VACANCY": b"x"})
    assert "出力されませんでした" in nodraw.compare_outputs(a, {**a, "NOVAC": None})


def test_config_no_draw_default_and_load():
    assert Config().no_draw is True and load_config().no_draw is True
    save_config(Config(no_draw=False))
    assert load_config().no_draw is False
    from srim_studio.core.config import config_path
    config_path().write_text(json.dumps({"no_draw": "yes"}), encoding="utf-8")   # 型が違えば既定
    assert load_config().no_draw is True


# ---- 同時本数（描画を止めたときは 1・半分・物理コア数） ----

def test_ladder_and_next_conc():
    assert nodraw.ladder(16) == [1, 8, 16] and nodraw.ladder(1) == [1] and nodraw.ladder(3) == [1, 3]
    lad = [1, 8, 16]
    assert next_conc({}, 15, lad) == 1 and next_conc({1: 100.0}, 15, lad) == 8
    assert next_conc({1: 100.0, 8: 700.0}, 15, lad) == 15                 # 上限で頭打ち
    assert next_conc({1: 100.0, 8: 700.0, 15: 1000.0}, 15, lad) is None
    assert next_conc({1: 100.0, 8: 700.0, 15: 1000.0}, 16, lad) == 16     # 上限を上げたら続きから
    assert next_conc({1: 100.0, 8: 100.0}, 15, lad) is None               # 伸びなければ止める


def test_effective_conc_with_ladder():
    e = {"sec_per_ion": 0.01, "overhead_sec": 1.0, "ladder": [1, 8, 16], "curve": {"1": 100.0, "8": 700.0, "15": 1000.0}}
    assert effective_conc(e, 1, 15) == (15, pytest.approx(15 / 1000.0))
    part = {**e, "curve": {"1": 100.0, "8": 700.0}}
    assert effective_conc(part, 1, 15)[0] == 8                            # 途中まででも初期値（2）より多い点
    assert scheduler._clean_speed({**e, "best_conc": 15})["ladder"] == [1, 8, 16]


# ---- Runner：自己確認と速さのファイル ----

def _job(n=100):
    si = scheduler.TargetAtom("Si", 14, 28.0855, 1 / 3, 37.0, 2.0, 4.7)
    o = scheduler.TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
    inp = scheduler.TrimInput(scheduler.Beam("Si", 14, 27.977, 3000.0),
                              [scheduler.Layer("SiO2", 30000.0, 2.65, [si, o])], n)
    return Job("A", "A", inp)


def _nd_runner(tmp_path, monkeypatch, result, workers=15, phys=16):
    checks = []

    def check(self):
        checks.append(1)
        return result
    monkeypatch.setattr(Runner, "_self_check", check)
    monkeypatch.setattr(scheduler, "physical_cores", lambda: phys)
    monkeypatch.setattr(Runner, "_shoot_previews", lambda self, jobs: None)
    srim = _srim(tmp_path)
    vp = tmp_path / "check.json"
    sp = tmp_path / "speeds.json"
    return lambda: Runner(srim, tmp_path / "w", tmp_path / "o", workers, speeds_path=sp, no_draw=True,
                          verdict_path=vp), checks, vp, sp


def _fake_trials(monkeypatch, tmp_path, curve):
    steps = []

    def measure(self, todo):
        for k in todo:
            self._speeds[k] = {"sec_per_ion": 0.01, "overhead_sec": 0.5,
                               **({"ladder": nodraw.ladder(scheduler.physical_cores())} if self._nd else {})}
        self._save_speeds()

    def step(self, inp, conc, n, runtime):
        steps.append(conc)
        return conc * n / curve(conc) + 0.5
    monkeypatch.setattr(Runner, "_measure", measure)
    monkeypatch.setattr(Runner, "_ladder_wall", step)
    monkeypatch.setattr(scheduler, "ensure_runtime", lambda *a: tmp_path / "MSVBVM50.DLL")
    return steps


def test_runner_self_check_ok_uses_nodraw_speeds_and_wide_ladder(tmp_path, monkeypatch):
    make, checks, vp, sp = _nd_runner(tmp_path, monkeypatch, (True, "", {"check": "x"}, True))
    steps = _fake_trials(monkeypatch, tmp_path, lambda c: 100.0 * c)      # 本数に比例して伸びる
    r = make()
    r.estimate([_job()])
    assert checks == [1] and r.no_draw_active and r.no_draw_notice is None
    assert steps == [1, 8, 15, 15]                                           # 1・半分・物理コア（上限 15 で頭打ち）、最後は起動秒を分ける小さい段
    saved = json.loads((tmp_path / "speeds_nodraw.json").read_text())
    assert saved[speed_key(_job().inp)]["best_conc"] == 15 and not sp.exists()
    assert nodraw.load_verdict(vp, nodraw.identity(tmp_path / "SRIM"))["ok"] is True
    r2 = make()
    r2.estimate([_job()])
    assert checks == [1]                                                  # 判定は保存済み（確かめ直さない）


def test_runner_self_check_mismatch_turns_off(tmp_path, monkeypatch):
    make, checks, vp, sp = _nd_runner(tmp_path, monkeypatch,
                                      (False, "確認で結果が一致しませんでした：VACANCY.txt が一致しませんでした",
                                       {}, True))
    steps = _fake_trials(monkeypatch, tmp_path, lambda c: {1: 50.0, 2: 70.0, 3: 66.0}.get(c, 40.0))
    r = make()
    r.estimate([_job()])
    assert not r.no_draw_active and "自動で切りました" in r.no_draw_notice and "\n" not in r.no_draw_notice
    assert steps == [1, 2, 3, 2] and sp.exists() and not (tmp_path / "speeds_nodraw.json").exists()
    assert r.status()["no_draw"] == {"active": False, "notice": r.no_draw_notice, "checking": False}
    assert nodraw.state(True, tmp_path / "SRIM", vp)[0] == "failed"
    assert not make().no_draw_active and checks == [1]


def test_runner_self_check_not_saved_when_control_fails(tmp_path, monkeypatch):
    make, checks, vp, _ = _nd_runner(tmp_path, monkeypatch, (False, "確認用の TRIM が異常終了しました", {}, False))
    _fake_trials(monkeypatch, tmp_path, lambda c: 10.0)
    r = make()
    r.estimate([_job()])
    assert not r.no_draw_active and r.no_draw_notice
    assert nodraw.state(True, tmp_path / "SRIM", vp)[0] == "unchecked"     # 次回また確かめる


class _UntilKilled:
    """kill されるまで走り続ける TRIM の代わり。"""
    runs: list = []

    def __init__(self, wdir, inp, job=None, no_draw=False, **kw):
        self.no_draw, self.no_draw_applied, self.no_draw_reason, self.no_draw_report = no_draw, no_draw, "", {}
        self.code = None
        _UntilKilled.runs.append(self)

    def start(self):
        pass

    def poll(self):
        return self.code

    def kill(self):
        self.code = 1


def test_cancel_during_start_self_check(tmp_path, monkeypatch):
    import threading
    _UntilKilled.runs = []
    monkeypatch.setattr(scheduler, "TrimRun", _UntilKilled)
    monkeypatch.setattr(scheduler, "ensure_runtime", lambda *a: tmp_path / "MSVBVM50.DLL")
    monkeypatch.setattr(scheduler, "prepare_worker", lambda s, w, i, runtime_dll=None: tmp_path / f"w{i:02d}")
    vp = tmp_path / "check.json"
    r = Runner(_srim(tmp_path), tmp_path / "w", tmp_path / "o", 2, speeds_path=tmp_path / "speeds.json",
               no_draw=True, verdict_path=vp)
    th = threading.Thread(target=r.start, args=([_job()],))
    th.start()
    deadline = time.perf_counter() + 5
    while not _UntilKilled.runs and time.perf_counter() < deadline:
        time.sleep(0.01)
    st = r.status()
    assert st["state"] == "running" and st["no_draw"]["checking"] is True
    t0 = time.perf_counter()
    r.cancel()
    th.join(5)
    r.wait(5)
    assert not th.is_alive() and time.perf_counter() - t0 < 2
    st = r.status()
    assert st["state"] == "cancelled" and st["no_draw"]["checking"] is False
    assert [j["state"] for j in st["jobs"]] == ["cancelled"]
    assert len(_UntilKilled.runs) == 1 and _UntilKilled.runs[0].code == 1   # 確認の TRIM を止めた
    assert not vp.exists() and not r._nd_settled                         # 判定は保存しない（次回また確かめる）


def test_runner_no_draw_off_skips_check(tmp_path, monkeypatch):
    make, checks, _, _ = _nd_runner(tmp_path, monkeypatch, (True, "", {}, True))
    _fake_trials(monkeypatch, tmp_path, lambda c: 10.0)
    r = Runner(_srim(tmp_path), tmp_path / "w", tmp_path / "o", 4, speeds_path=tmp_path / "speeds.json")
    r.estimate([_job()])
    assert checks == [] and not r.no_draw_active


def test_runner_records_no_draw_in_recipe(tmp_path, monkeypatch):
    make, _, _, _ = _nd_runner(tmp_path, monkeypatch, (True, "", {"check": "SiO2"}, True))
    r = make()
    r._settle_no_draw()
    ch = [scheduler.Chunk("A", 1, 50, 1, "done", True), scheduler.Chunk("A", 2, 50, 2, "done", False)]
    rec = scheduler._JobRec(_job(), "k", ch, tmp_path / "o", 3, nd_reasons={"win32u.dll が読み込まれませんでした"})
    out = r._no_draw_record(ch, rec)
    assert out["setting"] is True and out["used"] is True and out["chunks_no_draw"] == 1 and out["chunks_total"] == 2
    assert out["fallback_reasons"] == ["win32u.dll が読み込まれませんでした"]
    assert out["self_check"]["ok"] is True and out["self_check"]["check"] == "SiO2"
    from srim_studio.core.outputs import finalize_job
    import shutil
    from test_outputs import _merged
    jd = tmp_path / "job"
    shutil.copytree(_merged(tmp_path), jd / "merged")
    finalize_job(_job(), ch, jd, {}, no_draw=out)
    recipe = json.loads((jd / "recipe.json").read_text(encoding="utf-8"))
    assert recipe["no_draw"]["chunks_no_draw"] == 1 and recipe["chunks"][0]["no_draw"] is True
    assert "draw" not in (jd / "methods.txt").read_text(encoding="utf-8").lower()   # 物理は同じなので方法文は変えない


# ---- 本物の TRIM.exe ----

def _run_all(runs, timeout=600):
    for r in runs:
        r.start()
    t0 = time.perf_counter()
    try:
        while any(r.poll() is None for r in runs):
            assert time.perf_counter() - t0 < timeout
            time.sleep(0.05)
    finally:
        for r in runs:
            r.kill()
    return time.perf_counter() - t0


@pytest.mark.srim
@pytest.mark.parametrize("seed", [11, 303])
def test_real_patched_outputs_identical(srim_dir, sio2_input, tmp_path, trim_processes, seed):
    before = trim_processes()
    w = prepare_worker(srim_dir, tmp_path / "work", 1)
    outs = {}
    for patched in (False, True):
        run = TrimRun(w, sio2_input(200, seed), no_draw=patched)
        _run_all([run])
        assert run.poll() == 0 and run.no_draw_applied == patched, run.no_draw_reason
        outs[patched] = nodraw.read_outputs(w)
        if patched:
            for name, st in run.no_draw_report["stubs"].items():
                assert st["after"][:16] == nodraw.patched_bytes(bytes.fromhex(st["before"]), nodraw.TARGETS[name]).hex()
    assert nodraw.compare_outputs(outs[False], outs[True]) is None
    assert trim_processes() == before


@pytest.mark.srim
def test_real_scaling_1_vs_8(srim_dir, sio2_input, tmp_path, trim_processes):
    before = trim_processes()
    n = 1000
    ws = [prepare_worker(srim_dir, tmp_path / "work", i) for i in range(1, 9)]
    runs1 = [TrimRun(ws[0], sio2_input(n, 21), no_draw=True)]
    t1 = _run_all(runs1)
    runs8 = [TrimRun(w, sio2_input(n, 31 + i), no_draw=True) for i, w in enumerate(ws)]
    t8 = _run_all(runs8)
    assert all(r.no_draw_applied and r.poll() == 0 for r in runs1 + runs8)
    tp1, tp8 = n / t1, 8 * n / t8
    print(f"\nno-draw K-P {n} ions: 1 → {tp1:.0f} ions/s, 8 → {tp8:.0f} ions/s ({tp8 / tp1:.1f}x)")
    assert tp8 >= 4 * tp1
    assert trim_processes() == before


@pytest.mark.srim
def test_real_runner_self_check_and_run(srim_dir, sio2_input, tmp_path, trim_processes):
    before = trim_processes()
    vp, sp = tmp_path / "check.json", tmp_path / "speeds.json"
    r = Runner(srim_dir, tmp_path / "w", tmp_path / "o", 4, speeds_path=sp, no_draw=True, verdict_path=vp)
    try:
        r.start([Job("A", "A", sio2_input(400, 5))])
        r.wait()
        st = r.status()
        assert st["state"] == "done" and st["no_draw"]["active"], st
        v = nodraw.load_verdict(vp, nodraw.identity(srim_dir))
        assert v["ok"] is True and v["patch"]["stubs"]
        recipe = json.loads((Path(st["jobs"][0]["out_dir"]) / "recipe.json").read_text(encoding="utf-8"))
        assert recipe["no_draw"]["used"] and recipe["no_draw"]["chunks_no_draw"] == recipe["no_draw"]["chunks_total"]
        assert recipe["no_draw"]["self_check"]["ok"] is True
    finally:
        r.cancel()
        r.wait()
    assert trim_processes() == before


@pytest.mark.srim
def test_real_cancel_during_first_self_check(srim_dir, sio2_input, tmp_path, trim_processes):
    """初回の自己確認（約 10 秒）の 1 秒目に中止：すぐ止まり、TRIM を残さず、判定を保存しない。"""
    import threading
    before = trim_processes()
    vp = tmp_path / "check.json"
    r = Runner(srim_dir, tmp_path / "w", tmp_path / "o", 4, speeds_path=tmp_path / "speeds.json", no_draw=True,
               verdict_path=vp)
    th = threading.Thread(target=r.start, args=([Job("A", "A", sio2_input(20000, 5))],))
    try:
        th.start()
        time.sleep(1.0)
        assert r.status()["no_draw"]["checking"] is True
        t0 = time.perf_counter()
        r.cancel()
        th.join(15)
        r.wait(15)
        took = time.perf_counter() - t0
        st = r.status()
        assert not th.is_alive() and took < 5, took
        assert st["state"] == "cancelled" and [j["state"] for j in st["jobs"]] == ["cancelled"], st
        assert not vp.exists()
    finally:
        r.cancel()
        r.wait()
    time.sleep(0.5)
    assert trim_processes() == before
