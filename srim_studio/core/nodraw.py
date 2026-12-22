"""TRIM の描画を止めて速くする（R30、Task 6c）。

TRIM（VB5）はイオンごとに窓を描き直し、その描画がセッション共有の win32k のロックを取り合うので、
何本並べても速くならない（docs/notes_trim_behavior.md）。自分で起動した TRIM.exe のメモリの中だけで、
32 ビットの win32u.dll の入口のうち、戻り値を TRIM が使わない 5 つの先頭 8 バイトを `mov eax,値 ; ret NN` に
置き換える。ディスク上のファイルは一切変えない。
  - 描画の 3 つ（NtGdiRectangle・NtUserInvalidateRect・NtGdiPolyPatBlt）→ 1（成功）
  - パレットの 2 つ（NtUserSelectPalette・NtUserRealizePalette）→ 0。VB がイオンごとの GetDC〜ReleaseDC の中で
    呼ぶ。どちらも画面のロックを取るので、16 本同時ではここで待たされる（16 本 × 625 イオンで 1 本 15.1 → 13.8 秒、
    2026-12-11）。戻り値 0 は「前のパレットなし・実現した色 0」で、VB は使わない（出力はバイト単位で同じ）。
  同じ形で止められそうに見えて止めてはいけないもの（試して確かめた）：NtUserGetDC（0 を返すと DLL の初期化か
  VB の AutoRedraw が失敗）・NtGdiExtGetObjectW（結果をバッファで返す。VB がエラー）・NtUserDestroyWindow（TRIM が
  終わらなくなる）。

- 置き換える前に、メモリの 16 バイトがディスクの win32u.dll と一致するかを確かめる（+6〜+9 は読み込み時に
  書き換わる番地なので除く）。違えば何も書かない。
- 途中で失敗したら書いた分を元に戻し、プロセスは必ず再開する。戻せない・再開できないときは NoDrawFatal
  （呼び出し側が TRIM を止めて、書き換えなしで起動し直す）。
- 計算結果が変わらないことは、PC・TRIM.exe・win32u.dll の組ごとに 1 回、同じ種の K-P を書き換えあり・なしで
  走らせて 7 つの出力をバイト単位で比べて確かめる（Runner が行い、判定をここに保存する）。
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import struct
import time
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

from srim_studio import i18n
from .platform import syswow64

# 止める入口 → 置き換えたあとに返す値（eax）
TARGETS: dict[str, int] = {"NtGdiRectangle": 1, "NtUserInvalidateRect": 1, "NtGdiPolyPatBlt": 1,
                           "NtUserSelectPalette": 0, "NtUserRealizePalette": 0}
COMPARE_FILES = ("RANGE", "VACANCY", "IONIZ", "PHONON", "E2RECOIL", "NOVAC", "LATERAL")
CHECK_FILE = "nodraw_check.json"
WAIT_MODULE_SEC = 5.0
WAIT_POLL_SEC = 0.001
CHECK_IONS = 200
CHECK_SEED = 4242


class NoDrawError(Exception):
    """書き換えなかった（プロセスは書き換えなしで動いている）。"""


class NoDrawFatal(NoDrawError):
    """プロセスを書き換えなしの状態に戻せなかった（止めて起動し直す必要がある）。"""


# ---- ディスクの win32u.dll ----

def pe_exports(data: bytes) -> tuple:
    """PE の export 表を読む。(rva → ファイル位置 の関数, {名前: rva})。"""
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        raise NoDrawError(i18n.t("run.nodraw.pe_format"))
    nsec = struct.unpack_from("<H", data, pe + 6)[0]
    optsz = struct.unpack_from("<H", data, pe + 20)[0]
    opt = pe + 24
    magic = struct.unpack_from("<H", data, opt)[0]
    erva, _ = struct.unpack_from("<II", data, opt + (96 if magic == 0x10B else 112))
    so = opt + optsz
    secs = [struct.unpack_from("<IIII", data, so + 40 * i + 8) for i in range(nsec)]  # vsize, va, rawsize, rawptr

    def off(rva: int) -> int:
        for vs, va, rs, rp in secs:
            if va <= rva < va + max(vs, rs):
                return rva - va + rp
        raise NoDrawError(i18n.t("run.nodraw.rva_unreadable", rva=f"{rva:#x}"))

    e = off(erva)
    _, nnames, afun, anames, aord = struct.unpack_from("<IIIII", data, e + 20)
    names = {}
    for i in range(nnames):
        o = off(struct.unpack_from("<I", data, off(anames) + 4 * i)[0])
        name = data[o:data.index(b"\0", o)].decode("ascii", "replace")
        ordi = struct.unpack_from("<H", data, off(aord) + 2 * i)[0]
        names[name] = struct.unpack_from("<I", data, off(afun) + 4 * ordi)[0]
    return off, names


def check_shape(name: str, b: bytes) -> None:
    """32 ビット win32u の入口の形：mov eax,id ; mov edx,addr ; call edx ; ret NN（NN < 256）。"""
    if len(b) < 16 or b[0] != 0xB8 or b[5] != 0xBA or b[10:12] != b"\xff\xd2" or b[12] != 0xC2 or b[14] != 0:
        raise NoDrawError(i18n.t("run.nodraw.stub_shape", name=name, hex=bytes(b[:16]).hex()))


def stubs_from_dll(data: bytes) -> dict[str, tuple[int, bytes]]:
    off, names = pe_exports(data)
    out = {}
    for n in TARGETS:
        if n not in names:
            raise NoDrawError(i18n.t("run.nodraw.export_missing", name=n))
        o = off(names[n])
        b = data[o:o + 16]
        check_shape(n, b)
        out[n] = (names[n], b)
    return out


_STUB_CACHE: dict = {}


def disk_stubs(path: Path | None = None) -> dict[str, tuple[int, bytes]]:
    """{関数名: (rva, ディスク上の先頭 16 バイト)}。読めない・形が違えば NoDrawError。"""
    p = Path(path) if path else syswow64("win32u.dll")
    try:
        st = p.stat()
        sig = (str(p), st.st_size, st.st_mtime_ns)
        if sig not in _STUB_CACHE:
            _STUB_CACHE[sig] = stubs_from_dll(p.read_bytes())
        return _STUB_CACHE[sig]
    except OSError as e:
        raise NoDrawError(i18n.t("run.nodraw.file_unreadable", name=p.name, error=e.strerror or e)) from e
    except (struct.error, ValueError, IndexError) as e:
        raise NoDrawError(i18n.t("run.nodraw.file_format", name=p.name)) from e


# ---- 照らし合わせと書き換えるバイト ----

def check_stub(name: str, mem: bytes, disk: bytes) -> None:
    """メモリの 16 バイトがディスクと同じ形か（+6〜+9 の edx の番地は読み込み時に変わるので除く）。"""
    if len(mem) != 16 or mem[:6] != disk[:6] or mem[10:16] != disk[10:16]:
        raise NoDrawError(i18n.t("run.nodraw.bytes_differ", name=name, hex=bytes(mem).hex()))


def patched_bytes(mem: bytes, ret: int = 1) -> bytes:
    """`mov eax,ret ; ret NN`（NN は元の関数の ret から写す。スタックの片付け量を合わせるため）。"""
    if mem[12] != 0xC2 or mem[14] != 0:
        raise NoDrawError(i18n.t("run.nodraw.ret_shape", hex=bytes(mem).hex()))
    return b"\xb8" + struct.pack("<I", ret & 0xFFFFFFFF) + b"\xc2" + bytes(mem[13:15])


def wait_module(mem, name: str, timeout: float = WAIT_MODULE_SEC) -> int:
    t0 = time.perf_counter()
    while True:
        base = mem.module_base(name)
        if base:
            return base
        if mem.exited():
            raise NoDrawError(i18n.t("run.nodraw.exited_early"))
        if time.perf_counter() - t0 > timeout:
            raise NoDrawError(i18n.t("run.nodraw.module_timeout", name=name, seconds=f"{timeout:g}"))
        time.sleep(WAIT_POLL_SEC)   # 0 秒の空回りはコアを 1 つ食い続ける


def apply_patch(mem, stubs: dict[str, tuple[int, bytes]], timeout: float = WAIT_MODULE_SEC) -> dict:
    """動き始めた TRIM（mem）で win32u.dll を待ち、全スレッドを止めて 3 つを照らし合わせ、全部合えば書き換える。
    戻り値は記録用の報告。書き換えなかったら NoDrawError（プロセスは動いている）、
    元に戻せない・再開できないときは NoDrawFatal。"""
    base = wait_module(mem, "win32u.dll", timeout)
    if not mem.suspend():
        raise NoDrawError(i18n.t("run.worker.pause_failed"))
    written: list[tuple[int, bytes]] = []
    report = {"stubs": {}}
    err: NoDrawError | None = None
    try:
        cur = {n: mem.read(base + rva, 16) for n, (rva, _) in stubs.items()}
        for n, (_, disk) in stubs.items():
            check_stub(n, cur[n], disk)
        for n, (rva, _) in stubs.items():
            a, new = base + rva, patched_bytes(cur[n], TARGETS.get(n, 1))
            written.append((a, cur[n][:8]))
            mem.write(a, new)
            after = mem.read(a, 16)
            if after[:8] != new or after[8:] != cur[n][8:]:
                raise NoDrawError(i18n.t("run.nodraw.readback_mismatch", name=n))
            report["stubs"][n] = {"before": cur[n].hex(), "after": after.hex()}
    except (NoDrawError, OSError) as e:
        err = e if isinstance(e, NoDrawError) else NoDrawError(i18n.t("run.nodraw.memory_access", error=e))
        for a, orig in reversed(written):
            try:
                mem.write(a, orig)
                if mem.read(a, 8) != orig:
                    raise OSError(i18n.t("run.nodraw.readback_short"))
            except OSError:
                err = NoDrawFatal(i18n.t("run.nodraw.revert_failed", reason=err))
    finally:
        if not mem.resume():
            err = NoDrawFatal(i18n.t("run.worker.resume_failed"))
    if err is not None:
        raise err
    return report


# ---- 本物のプロセス（ctypes） ----

_API = None


def _api():
    global _API
    if _API is None:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        ntdll = ctypes.WinDLL("ntdll")
        k32.K32EnumProcessModulesEx.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p), wintypes.DWORD,
                                                ctypes.POINTER(wintypes.DWORD), wintypes.DWORD]
        k32.K32EnumProcessModulesEx.restype = wintypes.BOOL
        k32.K32GetModuleBaseNameW.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.LPWSTR, wintypes.DWORD]
        k32.K32GetModuleBaseNameW.restype = wintypes.DWORD
        k32.ReadProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                          ctypes.POINTER(ctypes.c_size_t)]
        k32.ReadProcessMemory.restype = wintypes.BOOL
        k32.WriteProcessMemory.argtypes = k32.ReadProcessMemory.argtypes
        k32.WriteProcessMemory.restype = wintypes.BOOL
        k32.VirtualProtectEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD,
                                         ctypes.POINTER(wintypes.DWORD)]
        k32.VirtualProtectEx.restype = wintypes.BOOL
        k32.FlushInstructionCache.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t]
        k32.FlushInstructionCache.restype = wintypes.BOOL
        k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k32.WaitForSingleObject.restype = wintypes.DWORD
        ntdll.NtSuspendProcess.argtypes = [wintypes.HANDLE]
        ntdll.NtSuspendProcess.restype = ctypes.c_long
        ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
        ntdll.NtResumeProcess.restype = ctypes.c_long
        _API = (k32, ntdll)
    return _API


class ProcessMemory:
    """自分が起動した子プロセス（ハンドルは CreateProcess の全権）のメモリを読み書きする。"""

    def __init__(self, handle: int):
        self.h = handle
        self.k32, self.ntdll = _api()

    def exited(self) -> bool:
        return self.k32.WaitForSingleObject(self.h, 0) == 0

    def suspend(self) -> bool:
        return self.ntdll.NtSuspendProcess(self.h) >= 0

    def resume(self) -> bool:
        return self.ntdll.NtResumeProcess(self.h) >= 0

    def module_base(self, name: str) -> int | None:
        arr = (ctypes.c_void_p * 512)()
        need = wintypes.DWORD()
        if not self.k32.K32EnumProcessModulesEx(self.h, arr, ctypes.sizeof(arr), ctypes.byref(need), 0x1):
            return None   # LIST_MODULES_32BIT。読み込みの途中は失敗することがある（呼び出し側が繰り返す）
        buf = ctypes.create_unicode_buffer(260)
        for i in range(min(need.value // ctypes.sizeof(ctypes.c_void_p), 512)):
            if arr[i] and self.k32.K32GetModuleBaseNameW(self.h, arr[i], buf, 260) and buf.value.lower() == name:
                return arr[i]
        return None

    def read(self, addr: int, n: int) -> bytes:
        b = ctypes.create_string_buffer(n)
        got = ctypes.c_size_t()
        if not self.k32.ReadProcessMemory(self.h, addr, b, n, ctypes.byref(got)) or got.value != n:
            raise OSError(ctypes.get_last_error(), "ReadProcessMemory")
        return b.raw

    def write(self, addr: int, data: bytes) -> None:
        old = wintypes.DWORD()
        if not self.k32.VirtualProtectEx(self.h, addr, len(data), 0x40, ctypes.byref(old)):  # PAGE_EXECUTE_READWRITE
            raise OSError(ctypes.get_last_error(), "VirtualProtectEx")
        w = ctypes.c_size_t()
        ok = self.k32.WriteProcessMemory(self.h, addr, data, len(data), ctypes.byref(w))
        err = ctypes.get_last_error()
        self.k32.VirtualProtectEx(self.h, addr, len(data), old.value, ctypes.byref(wintypes.DWORD()))
        self.k32.FlushInstructionCache(self.h, addr, len(data))
        if not ok or w.value != len(data):
            raise OSError(err, "WriteProcessMemory")


def patch_new_process(handle: int, stubs: dict[str, tuple[int, bytes]], mem_factory=ProcessMemory) -> dict:
    """CREATE_SUSPENDED で起動した TRIM を再開し、書き換える。NoDrawError なら書き換えなしで動いている。
    NoDrawFatal なら呼び出し側が止めて起動し直す。"""
    mem = mem_factory(handle)
    if not mem.resume():
        raise NoDrawFatal(i18n.t("run.worker.resume_failed"))
    t0 = time.perf_counter()
    rep = apply_patch(mem, stubs)
    rep["ms"] = round((time.perf_counter() - t0) * 1e3, 1)
    return rep


# ---- 自己確認の判定（PC・TRIM.exe・win32u.dll の組ごと） ----

_HASH_CACHE: dict = {}


def file_sha256(p: Path) -> str:
    st = p.stat()
    sig = (str(p), st.st_size, st.st_mtime_ns)
    if sig not in _HASH_CACHE:
        _HASH_CACHE[sig] = hashlib.sha256(p.read_bytes()).hexdigest()
    return _HASH_CACHE[sig]


def identity(srim_dir, win32u: Path | None = None) -> dict | None:
    """この PC・TRIM.exe・win32u.dll・止める入口の組。読めなければ None（描画は止めない）。
    止める入口が変わったら判定も変わる（確かめ直す）。"""
    try:
        return {"pc": os.environ.get("COMPUTERNAME", ""),
                "targets": ",".join(f"{n}={v}" for n, v in sorted(TARGETS.items())),
                "trim_sha256": file_sha256(Path(srim_dir) / "TRIM.exe"),
                "win32u_sha256": file_sha256(Path(win32u) if win32u else syswow64("win32u.dll"))}
    except (OSError, TypeError):
        return None


def identity_key(ident: dict) -> str:
    return hashlib.sha256(json.dumps(ident, sort_keys=True).encode()).hexdigest()[:16]


def _load(path: Path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def load_verdict(path: Path, ident: dict) -> dict | None:
    v = _load(path).get(identity_key(ident))
    return v if isinstance(v, dict) and isinstance(v.get("ok"), bool) else None


def save_verdict(path: Path, ident: dict, ok: bool, reason: str = "", detail: dict | None = None) -> dict:
    v = {"ok": bool(ok), "reason": reason, "checked_at": datetime.now().isoformat(timespec="seconds"),
         **ident, **(detail or {})}
    data = _load(path)
    data[identity_key(ident)] = v
    p = Path(path)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass   # 保存できなくても計算は続ける（次回また確かめるだけ）
    return v


def forget_verdict(path: Path, ident: dict | None) -> None:
    if ident is None:
        return
    data = _load(path)
    if data.pop(identity_key(ident), None) is not None:
        try:
            Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass


def state(wanted: bool, srim_dir, verdict_path: Path) -> tuple[str, dict | None]:
    """("off" | "unavailable" | "unchecked" | "ok" | "failed", 判定)。"""
    if not wanted:
        return "off", None
    if not srim_dir:
        return "unavailable", None
    ident = identity(srim_dir)
    if ident is None:
        return "unavailable", None
    v = load_verdict(verdict_path, ident)
    if v is None:
        return "unchecked", None
    return ("ok" if v["ok"] else "failed"), v


def expected_active(wanted: bool, srim_dir, verdict_path: Path) -> bool:
    """次の実行で描画を止める見込みか（未確認なら確認に通る前提で True）。速さのファイルを選ぶのに使う。"""
    return state(wanted, srim_dir, verdict_path)[0] in ("ok", "unchecked")


def speeds_file(base: Path, active: bool) -> Path:
    """描画を止めたときの速さは別のファイルに保存する（止めない速さと混ぜない）。"""
    base = Path(base)
    return base.with_name(base.stem + "_nodraw" + base.suffix) if active else base


def ladder(physical: int) -> list[int]:
    """描画を止めたときの同時本数の試し撃ち：1・物理コアの半分・物理コア数（3 段で安く）。"""
    p = max(1, int(physical))
    return sorted({1, max(1, p // 2), p})


def compare_outputs(a: dict[str, bytes | None], b: dict[str, bytes | None]) -> str | None:
    """7 つの出力がバイト単位で同じなら None、違えば理由。"""
    for n in COMPARE_FILES:
        if a.get(n) is None or b.get(n) is None:
            return i18n.t("run.nodraw.output_missing", name=n)
        if a[n] != b[n]:
            return i18n.t("run.nodraw.output_differs", name=n)
    return None


def read_outputs(wdir: Path) -> dict[str, bytes | None]:
    out = {}
    for n in COMPARE_FILES:
        p = Path(wdir) / f"{n}.txt"
        out[n] = p.read_bytes() if p.is_file() else None
    return out
