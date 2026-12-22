"""ワーカー（SRIM フォルダの専用コピー）と TRIM.exe の無人実行。

TRIM.exe はこの PC に VB5 ランタイムと OCX が登録されていなくても動くよう、
ワーカー内に MSVBVM50.DLL・OCX 5 個・マニフェスト（登録不要 COM）を置いて起動する。
管理者権限・レジストリ書き込みは要らない。詳細は docs/notes_trim_behavior.md。
"""
from __future__ import annotations

import ctypes
import hashlib
import os
import shutil
import struct
import subprocess
import tempfile
import threading
import weakref
from ctypes import wintypes
from pathlib import Path

from srim_studio import i18n
from . import finish, nodraw
from .messages import CodedError
from .platform import powershell_env, powershell_exe, system32
from .trimin import TrimInput, write_trim_in

EXCLUDE_DIRS = {"SRIM Tutorials", "SRIMHelp", "SRIM-Setup", "SRIMPICS", "Demo", "SRIM Tools"}
EXCLUDE_EXT = {".pdf", ".rtf"}
OCX_NAMES = ["ComDlg32.ocx", "ComCtl32.ocx", "MSFlxGrd.ocx", "TabCtl32.ocx", "RichTx32.ocx"]
OUTPUT_NAMES = ["TDATA", "RANGE", "VACANCY", "IONIZ", "PHONON", "E2RECOIL", "NOVAC", "LATERAL"]
MANIFEST = Path(__file__).parent / "data" / "TRIM.exe.manifest"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class RuntimeError_(CodedError):
    """SRIM のランタイムを用意できない。コード（saved.run.worker.*）を運ぶ（worker の準備の失敗として rec.error に入る）。"""


def _sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _same(a: Path, b: Path) -> bool:
    return a.is_file() and b.is_file() and a.stat().st_size == b.stat().st_size and _sha256(a) == _sha256(b)


def _sync(src: Path, dst: Path) -> bool:
    """内容（SHA-256）が違えばコピーする。コピーしたら True。"""
    if _same(src, dst):
        return False
    shutil.copyfile(src, dst)
    return True


def verify_microsoft_signature(exe: Path) -> bool:
    """Authenticode が Valid で、署名者が Microsoft Corporation か。"""
    ps = ('$s = Get-AuthenticodeSignature -LiteralPath $env:SRIM_STUDIO_EXE; '
          '"$($s.Status)|$($s.SignerCertificate.Subject)"')
    out = subprocess.run([powershell_exe(), "-NoProfile", "-Command", ps], capture_output=True, text=True,
                         env=powershell_env(SRIM_STUDIO_EXE=str(exe)), creationflags=NO_WINDOW,
                         timeout=180).stdout.strip()
    status, _, subject = out.partition("|")
    return status == "Valid" and "O=Microsoft Corporation" in subject


def _cut_cab(data: bytes) -> bytes:
    pos = 0
    while True:
        i = data.find(b"MSCF", pos)
        if i < 0:
            raise RuntimeError_("run.worker.cab_missing")
        size = struct.unpack_from("<I", data, i + 8)[0]
        if data[i + 4:i + 8] == b"\0\0\0\0" and 0 < size <= len(data) - i:
            return data[i:i + size]
        pos = i + 4


_RUNTIME_LOCK = threading.Lock()


def ensure_runtime(srim_dir: Path, work_dir: Path) -> Path:
    """MSVBVM50.DLL を <work_dir>/_runtime/ に用意して返す（署名検証つき・SHA-256 を記録）。
    スレッドから同時に呼ばれても安全（ロック＋一時ファイル＋os.replace、.sha256 は最後）。"""
    with _RUNTIME_LOCK:
        cache = work_dir / "_runtime"
        dll, rec = cache / "MSVBVM50.DLL", cache / "MSVBVM50.DLL.sha256"
        if dll.is_file() and rec.is_file() and rec.read_text().strip() == _sha256(dll):
            return dll
        cache.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            tmp = Path(tmp)
            exe = tmp / "MSVBvm50.exe"
            shutil.copyfile(srim_dir / "SRIM-Setup" / "MSVBvm50.exe", exe)  # 検証したものだけを読む
            if not verify_microsoft_signature(exe):
                raise RuntimeError_("run.worker.vb5_unsigned")
            cab = tmp / "vb5.cab"
            cab.write_bytes(_cut_cab(exe.read_bytes()))
            out = tmp / "out"
            out.mkdir()
            subprocess.run([system32("expand.exe"), "-F:MSVBVM50.DLL", str(cab), str(out)],
                           capture_output=True, creationflags=NO_WINDOW, timeout=60)
            got = out / "MSVBVM50.DLL"
            if not got.is_file():
                raise RuntimeError_("run.worker.vb5_extract")
            rec.unlink(missing_ok=True)
            os.replace(got, dll)
            rec.write_text(_sha256(dll))
        return dll


def _ignore(directory: str, names: list[str]) -> list[str]:
    return [n for n in names
            if n in EXCLUDE_DIRS or (Path(n).suffix.lower() in EXCLUDE_EXT)]


def prepare_worker(srim_dir: Path, work_dir: Path, index: int, *, runtime_dll: Path | None = None) -> Path:
    w = work_dir / f"w{index:02d}"
    if not _same(srim_dir / "TRIM.exe", w / "TRIM.exe"):
        shutil.copytree(srim_dir, w, ignore=_ignore, dirs_exist_ok=True)
    (w / "SRIM Outputs").mkdir(exist_ok=True)
    (w / "SRIM Restore").mkdir(exist_ok=True)
    dll = runtime_dll or ensure_runtime(srim_dir, work_dir)
    _sync(dll, w / "MSVBVM50.DLL")
    for name in OCX_NAMES:
        _sync(srim_dir / "SRIM-Setup" / name, w / (name[:-4].upper() + ".OCX"))
    changed = _sync(MANIFEST, w / "TRIM.exe.manifest")
    if changed:  # 起動前にマニフェストが要る。Windows は exe ごとに有効化コンテキストをキャッシュする
        os.utime(w / "TRIM.exe")
    return w


class _PowerThrottlingState(ctypes.Structure):  # PROCESS_POWER_THROTTLING_STATE
    _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]


_K32 = None


def _kernel32():
    """argtypes を他のモジュールと共有しないよう、専用の WinDLL を使う。"""
    global _K32
    if _K32 is None:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k32.SetProcessInformation.restype = wintypes.BOOL
        _K32 = k32
    return _K32


def disable_power_throttling(handle: int) -> bool:
    """EcoQoS（実行速度の省電力）を切る。最小化した TRIM が省電力扱いで遅くなるのを防ぐ（R15、+15〜25%）。
    管理者権限は不要。失敗しても計算はできるので False を返すだけ。"""
    try:
        st = _PowerThrottlingState(1, 0x1, 0)  # CURRENT_VERSION, EXECUTION_SPEED, StateMask=0（省電力しない）
        return bool(_kernel32().SetProcessInformation(handle, 4, ctypes.byref(st), ctypes.sizeof(st)))
    except (OSError, AttributeError):
        return False


class _IoCounters(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in ("ReadOps", "WriteOps", "OtherOps",
                                                  "ReadBytes", "WriteBytes", "OtherBytes")]


class _BasicLimit(ctypes.Structure):  # JOBOBJECT_BASIC_LIMIT_INFORMATION
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]


class _ExtendedLimit(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    _fields_ = [("BasicLimitInformation", _BasicLimit), ("IoInfo", _IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


_JOB_KILL_ON_CLOSE = 0x2000
_JOB_EXTENDED_LIMIT_INFO = 9
_JOB_K32 = None


def _job_kernel32():
    global _JOB_K32
    if _JOB_K32 is None:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k32.SetInformationJobObject.restype = wintypes.BOOL
        k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        k32.AssignProcessToJobObject.restype = wintypes.BOOL
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.CloseHandle.restype = wintypes.BOOL
        _JOB_K32 = k32
    return _JOB_K32


def _close_job(h: int) -> None:
    try:
        _job_kernel32().CloseHandle(h)
    except OSError:
        pass


class JobObject:
    """KILL_ON_JOB_CLOSE のジョブオブジェクト。入れたプロセスは、このハンドルが閉じると OS が止める。
    この Python が落ちても（taskkill の後片付けが走らなくても）TRIM.exe が残らない。
    作れない・入れられない（入れ子のジョブの制限など）ときは何もしない。後片付けは今の taskkill が受け持つ。"""

    def __init__(self):
        self._h: int | None = None
        try:
            k32 = _job_kernel32()
            h = k32.CreateJobObjectW(None, None)   # 継承しないハンドル（TRIM がハンドルを持ってジョブが閉じなくなるのを防ぐ）
            if not h:
                return
            info = _ExtendedLimit()
            info.BasicLimitInformation.LimitFlags = _JOB_KILL_ON_CLOSE
            if not k32.SetInformationJobObject(h, _JOB_EXTENDED_LIMIT_INFO, ctypes.byref(info), ctypes.sizeof(info)):
                _close_job(h)
                return
            self._h = h
            self._finalizer = weakref.finalize(self, _close_job, h)
        except (OSError, AttributeError):
            self._h = None

    def assign(self, process_handle: int) -> bool:
        if not self._h or not process_handle:
            return False
        try:
            return bool(_job_kernel32().AssignProcessToJobObject(self._h, process_handle))
        except OSError:
            return False

    def close(self) -> None:
        """閉じると、中に残っているプロセスは止まる。"""
        if self._h:
            self._h = None
            self._finalizer()


CREATE_SUSPENDED = 0x4
SW_MINIMIZE = 6
EARLY_EXIT_CODE = 0x48        # 出力を確かめてから自分で止めた TRIM の終了コード（poll() は 0 を返す）
EARLY_MAX_TRIES = 10          # 8 つの出力がそろってから確かめる回数の上限（超えたら終わるのを待つ）


# ---- 見えないデスクトップ（R32） ----
# TRIM を自分専用の見えないデスクトップで起動し、窓もタスクバーのボタンも出さない。
# そこに出たエラーのダイアログ（#32770）は、見張り（find_dialogs）が文面を読んで知らせる。

class _StartupInfoW(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
                ("lpTitle", wintypes.LPWSTR), ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
                ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD), ("dwXCountChars", wintypes.DWORD),
                ("dwYCountChars", wintypes.DWORD), ("dwFillAttribute", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD), ("lpReserved2", ctypes.c_void_p),
                ("hStdInput", wintypes.HANDLE), ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE)]


class _ProcessInformation(ctypes.Structure):
    _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
                ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD)]


_WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_DESK_API = None


def _desk_api():
    global _DESK_API
    if _DESK_API is None:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        k32.CreateProcessW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p,
                                       wintypes.BOOL, wintypes.DWORD, ctypes.c_void_p, wintypes.LPCWSTR,
                                       ctypes.POINTER(_StartupInfoW), ctypes.POINTER(_ProcessInformation)]
        k32.CreateProcessW.restype = wintypes.BOOL
        k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k32.WaitForSingleObject.restype = wintypes.DWORD
        k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        k32.GetExitCodeProcess.restype = wintypes.BOOL
        k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
        k32.TerminateProcess.restype = wintypes.BOOL
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.CloseHandle.restype = wintypes.BOOL
        u32.CreateDesktopW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p, wintypes.DWORD,
                                       wintypes.DWORD, ctypes.c_void_p]
        u32.CreateDesktopW.restype = wintypes.HANDLE
        u32.CloseDesktop.argtypes = [wintypes.HANDLE]
        u32.CloseDesktop.restype = wintypes.BOOL
        u32.GetProcessWindowStation.argtypes = []
        u32.GetProcessWindowStation.restype = wintypes.HANDLE
        u32.GetUserObjectInformationW.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                                  ctypes.POINTER(wintypes.DWORD)]
        u32.GetUserObjectInformationW.restype = wintypes.BOOL
        u32.EnumDesktopWindows.argtypes = [wintypes.HANDLE, _WNDENUMPROC, wintypes.LPARAM]
        u32.EnumDesktopWindows.restype = wintypes.BOOL
        u32.EnumWindows.argtypes = [_WNDENUMPROC, wintypes.LPARAM]
        u32.EnumWindows.restype = wintypes.BOOL
        u32.EnumChildWindows.argtypes = [wintypes.HWND, _WNDENUMPROC, wintypes.LPARAM]
        u32.EnumChildWindows.restype = wintypes.BOOL
        u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u32.GetWindowThreadProcessId.restype = wintypes.DWORD
        u32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u32.GetClassNameW.restype = ctypes.c_int
        u32.InternalGetWindowText.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u32.InternalGetWindowText.restype = ctypes.c_int
        u32.IsWindowVisible.argtypes = [wintypes.HWND]
        u32.IsWindowVisible.restype = wintypes.BOOL
        _DESK_API = (k32, u32)
    return _DESK_API


def _station_name() -> str:
    """このプロセスのウィンドウステーションの名前（ふつうは WinSta0）。"""
    try:
        _, u32 = _desk_api()
        buf = ctypes.create_unicode_buffer(256)
        if u32.GetUserObjectInformationW(u32.GetProcessWindowStation(), 2, buf, ctypes.sizeof(buf), None):
            return buf.value or "WinSta0"   # UOI_NAME
    except OSError:
        pass
    return "WinSta0"


class HiddenDesktop:
    """見えないデスクトップ。作れなければ ok=False と理由（reason、日本語）。閉じても、使っているプロセスが
    終わるまでは OS が残す。"""

    def __init__(self, name: str | None = None):
        self.name = name or f"SRIMStudio-{os.getpid()}"
        self.handle: int | None = None
        self.reason = ""
        try:
            _, u32 = _desk_api()
            h = u32.CreateDesktopW(self.name, None, None, 0, 0x10000000, None)   # GENERIC_ALL（自分だけの既定の DACL）
            if not h:
                self.reason = i18n.t("run.worker.desktop_error_code", code=ctypes.get_last_error())
                return
            self.handle = h
            self.path = f"{_station_name()}\\{self.name}"
        except (OSError, AttributeError) as e:
            self.reason = i18n.t("run.worker.desktop_error", error=e)

    @property
    def ok(self) -> bool:
        return self.handle is not None

    def close(self) -> None:
        h, self.handle = self.handle, None
        if h:
            try:
                _desk_api()[1].CloseDesktop(h)
            except OSError:
                pass


_DESKTOP: HiddenDesktop | None = None
_DESKTOP_LOCK = threading.Lock()


def hidden_desktop() -> HiddenDesktop:
    """このプロセスで 1 つだけの見えないデスクトップ（最初の呼び出しで作り、終了時に閉じる）。"""
    global _DESKTOP
    with _DESKTOP_LOCK:
        if _DESKTOP is None:
            _DESKTOP = HiddenDesktop()
            if _DESKTOP.ok:
                import atexit
                atexit.register(_DESKTOP.close)
        return _DESKTOP


class WinProcess:
    """CreateProcessW で起動したプロセス（subprocess.Popen と同じ使い方の poll/wait/kill/pid/_handle）。"""

    def __init__(self, handle: int, pid: int):
        self._handle, self.pid, self.returncode = handle, pid, None
        self._finalizer = weakref.finalize(self, _close_handle, handle)

    def poll(self) -> int | None:
        if self.returncode is None:
            k32, _ = _desk_api()
            if k32.WaitForSingleObject(self._handle, 0) == 0:
                code = wintypes.DWORD()
                k32.GetExitCodeProcess(self._handle, ctypes.byref(code))
                self.returncode = code.value
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        ms = 0xFFFFFFFF if timeout is None else max(0, int(timeout * 1000))
        if _desk_api()[0].WaitForSingleObject(self._handle, ms) != 0:
            raise subprocess.TimeoutExpired("TRIM.exe", timeout)
        return self.poll()

    def kill(self) -> None:
        if self.poll() is None:
            _desk_api()[0].TerminateProcess(self._handle, 1)


def _remove_files(paths) -> None:
    for p in paths:
        try:
            os.unlink(p)
        except OSError:
            pass


def _close_handle(h: int) -> None:
    try:
        _desk_api()[0].CloseHandle(h)
    except OSError:
        pass


def spawn_on_desktop(exe: Path, cwd: Path, desktop_path: str, flags: int = 0) -> WinProcess:
    """exe を desktop_path（"WinSta0\\名前"）のデスクトップで起動する。失敗したら OSError。"""
    k32, _ = _desk_api()
    si = _StartupInfoW()
    si.cb = ctypes.sizeof(si)
    si.lpDesktop = desktop_path
    si.dwFlags = 0x1                 # STARTF_USESHOWWINDOW
    si.wShowWindow = SW_MINIMIZE
    pi = _ProcessInformation()
    cmd = ctypes.create_unicode_buffer(subprocess.list2cmdline([str(exe)]))
    if not k32.CreateProcessW(str(exe), cmd, None, None, False, flags, None, str(cwd),
                              ctypes.byref(si), ctypes.byref(pi)):
        raise OSError(ctypes.get_last_error(), "CreateProcessW")
    k32.CloseHandle(pi.hThread)
    return WinProcess(pi.hProcess, pi.dwProcessId)


def _window_text(u32, hwnd) -> str:
    buf = ctypes.create_unicode_buffer(1024)
    n = u32.InternalGetWindowText(hwnd, buf, 1024)   # メッセージを送らずに読む（別のデスクトップの窓でも読める）
    return buf.value[:n].strip() if n > 0 else ""


def _class_name(u32, hwnd) -> str:
    buf = ctypes.create_unicode_buffer(64)
    return buf.value if u32.GetClassNameW(hwnd, buf, 64) else ""


def find_dialogs(desktop: int | None, pid: int) -> list[str]:
    """pid の見えているダイアログ（#32770）の文面（題名と本文）。desktop が None なら今のデスクトップを探す。"""
    try:
        _, u32 = _desk_api()
    except OSError:
        return []
    found: list[int] = []

    def top(hwnd, _):
        owner = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and u32.IsWindowVisible(hwnd) and _class_name(u32, hwnd) == "#32770":
            found.append(hwnd)
        return True

    cb = _WNDENUMPROC(top)
    if desktop is not None:
        u32.EnumDesktopWindows(desktop, cb, 0)
    else:
        u32.EnumWindows(cb, 0)
    out = []
    for hwnd in found:
        parts: list[str] = []

        def child(h, _):
            if _class_name(u32, h).lower() == "static" and (t := _window_text(u32, h)):
                parts.append(t)
            return True

        u32.EnumChildWindows(hwnd, _WNDENUMPROC(child), 0)
        title = _window_text(u32, hwnd)
        body = " ".join(" ".join(p.split()) for p in parts)
        out.append(f"{body}（{title}）" if body and title else body or title or i18n.t("run.worker.no_text"))
    return out


def windows_of(pid: int, desktop: int | None = None) -> list[str]:
    """pid の最上位の窓（見えないものも含む）のクラス名。確認用。"""
    _, u32 = _desk_api()
    names: list[str] = []

    def top(hwnd, _):
        owner = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid:
            names.append(_class_name(u32, hwnd))
        return True

    cb = _WNDENUMPROC(top)
    if desktop is not None:
        u32.EnumDesktopWindows(desktop, cb, 0)
    else:
        u32.EnumWindows(cb, 0)
    return names


class TrimRun:
    """TRIM.exe を 1 本走らせる。no_draw=True なら、起動した TRIM のメモリの中で描画を止める（nodraw.py）。
    止められなかったときは書き換えなしで走らせ、no_draw_applied=False と理由（no_draw_reason）を残す。"""

    def __init__(self, worker_dir: Path, inp: TrimInput, job: JobObject | None = None, no_draw: bool = False,
                 desktop: HiddenDesktop | None = None):
        self.worker_dir = worker_dir
        self.desktop = desktop if desktop is not None and desktop.ok else None
        self.hidden = False                  # 見えないデスクトップで起動できたか
        self.desktop_reason = ""             # できなかった理由（そのときは最小化で起動した）
        self.error_detail: str | None = None   # 同じダイアログの文面だけ（TRIM 自身の文。訳さない）
        self.error_text: str | None = None   # TRIM が出したエラーのダイアログ（見張りが読んだ文面）
        self.inp = inp
        self.job = job
        self.no_draw = bool(no_draw)
        self.no_draw_applied = False
        self.no_draw_reason = ""
        self.no_draw_report: dict | None = None
        self.finished_early = False          # 出力を確かめて、窓の後片付けを待たずに止めたか（案 H）
        self.early_reason = ""               # 最後に確かめて止めなかった理由
        self._early_tries = 0
        self._proc: subprocess.Popen | None = None

    def _outputs(self) -> list[Path]:
        return [self.worker_dir / f"{n}.txt" for n in OUTPUT_NAMES]

    def _launch(self, suspended: bool) -> int:
        w = self.worker_dir
        self._proc, self.hidden = None, False
        if self.desktop is not None:
            try:
                self._proc = spawn_on_desktop(w / "TRIM.exe", w, self.desktop.path,
                                              CREATE_SUSPENDED if suspended else 0)
                self.hidden = True
            except OSError as e:
                self.desktop_reason = i18n.t("run.worker.desktop_launch", error=e)
        if self._proc is None:
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = SW_MINIMIZE  # SW_HIDE は VB5 が無視して普通に表示し、2 倍遅い（R15）
            kw = {"creationflags": CREATE_SUSPENDED} if suspended else {}
            self._proc = subprocess.Popen([str(w / "TRIM.exe")], cwd=str(w), startupinfo=si, **kw)
        h = int(self._proc._handle)
        disable_power_throttling(h)          # 再開の前に、省電力の解除とジョブへの登録を済ませる
        if self.job is not None:
            self.job.assign(h)
        return h

    def start(self) -> None:
        w = self.worker_dir
        (w / "TRIM.IN").write_bytes(write_trim_in(self.inp).encode("latin-1"))
        (w / "TRIMAUTO").write_bytes(b"1\r\n")
        (w / "SRIM Outputs").mkdir(exist_ok=True)
        for f in self._outputs() + list((w / "SRIM Outputs").glob("*.txt")):
            f.unlink(missing_ok=True)
        if not self.no_draw:
            self._launch(False)
            return
        try:
            stubs = nodraw.disk_stubs()
        except nodraw.NoDrawError as e:
            self.no_draw_reason = str(e)
            self._launch(False)
            return
        h = self._launch(True)
        try:
            self.no_draw_report = nodraw.patch_new_process(h, stubs)
            self.no_draw_applied = True
        except nodraw.NoDrawFatal as e:
            self._relaunch(str(e))
        except nodraw.NoDrawError as e:
            self.no_draw_reason = str(e)       # 書き換えずに動いている
        except Exception as e:  # noqa: BLE001  想定外でも、止めて書き換えなしで起動し直す
            self._relaunch(i18n.t("run.worker.nodraw_unexpected", error=repr(e)))

    def _relaunch(self, reason: str) -> None:
        """書き換えなしの状態に戻せなかった TRIM を止め、書き換えなしで起動し直す。"""
        self.no_draw_applied, self.no_draw_reason = False, reason
        self.kill()
        if self._proc is not None and self._proc.poll() is None:   # 止まったのを確かめてから同じフォルダで起動する
            raise RuntimeError(i18n.t("run.worker.relaunch_failed", reason=reason))
        self._launch(False)

    def poll(self) -> int | None:
        if self._proc is None:
            return None
        code = self._proc.poll()
        return 0 if self.finished_early and code == EARLY_EXIT_CODE else code

    def finish_if_done(self) -> bool:
        """出力を全部書き終えて閉じたのを確かめたら、TRIM を（窓の後片付けを待たずに）自分のハンドルで止めて True（案 H）。
        確かめられなければ何もせず False（今までどおり終わるのを待つ）。止めたら、TRIM が開いていた VB の一時ファイル
        （%TEMP% の ~DF*.TMP。普通に終われば TRIM が消す）を消す。"""
        p = self._proc
        if (p is None or self.finished_early or self._early_tries >= EARLY_MAX_TRIES or self.inp.calc not in (1, 2)
                or self.error_text is not None):
            return False
        w = self.worker_dir
        if not all((w / f"{n}.txt").is_file() for n in OUTPUT_NAMES) or p.poll() is not None:
            return False
        self._early_tries += 1
        h = int(p._handle)
        mem = nodraw.ProcessMemory(h)
        if not mem.suspend():
            self.early_reason = i18n.t("run.worker.pause_failed")
            return False
        stopped = False
        try:
            why, temps = finish.verify_done(h, w, self.inp.n_ions, self.inp.calc, self.inp.disk)
            if why is None:
                self.finished_early = True
                if _desk_api()[0].TerminateProcess(h, EARLY_EXIT_CODE):
                    stopped = True
                else:
                    self.finished_early = False
                    why = i18n.t("run.worker.stop_failed")
            self.early_reason = why or ""
        except Exception as e:  # noqa: BLE001  確かめられなければ止めない
            self.early_reason = i18n.t("run.worker.verify_failed", error=repr(e))
        finally:
            if not stopped and not mem.resume():
                self.early_reason = i18n.t("run.worker.resume_failed")
                self.kill()          # 止まったままにしない（このチャンクは失敗として扱われ、種を変えてやり直す）
        if not stopped:
            return False
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            return True              # 止まりかけ。poll() が終わりを見る（一時ファイルは残る）
        _remove_files(temps)
        return True

    def check_dialog(self) -> str | None:
        """TRIM がエラーのダイアログを出していたら、文面を読んで TRIM を止め、日本語の理由を返す（R32）。
        見えないデスクトップではダイアログを閉じる人がいないので、放っておくと終わらない。"""
        if self._proc is None or self.error_text is not None or self._proc.poll() is not None:
            return self.error_text
        texts = find_dialogs(self.desktop.handle if self.hidden else None, self._proc.pid)
        if texts:
            self.error_detail = " / ".join(texts)    # TRIM 自身の文は訳さない。保存はコード＋この文面
            self.error_text = i18n.t("run.trim_error", detail=self.error_detail)
            self.kill()
        return self.error_text

    def kill(self, timeout: float = 10.0) -> None:
        """止めて、止まる前に TRIM が開いていた VB の一時ファイル（%TEMP% の ~DF*.TMP）を消す。
        ほかのプロセスや以前の実行が残した一時ファイルには触らない。"""
        if self._proc is None or self._proc.poll() is not None:
            return
        h = getattr(self._proc, "_handle", None)
        temps = finish.temp_files(int(h)) if h else []
        self._terminate(timeout)
        if self._proc.poll() is not None:
            _remove_files(temps)

    def _terminate(self, timeout: float) -> None:
        """taskkill で止める。効かなければ（失敗・起動できない）自分のハンドルで TerminateProcess して終了を待つ。"""
        try:
            ok = subprocess.run([system32("taskkill.exe"), "/F", "/T", "/PID", str(self._proc.pid)],
                                capture_output=True, creationflags=NO_WINDOW, timeout=timeout).returncode == 0
        except (OSError, subprocess.SubprocessError):
            ok = False
        if ok:
            try:
                self._proc.wait(timeout=timeout)
                return
            except subprocess.TimeoutExpired:
                pass
        try:
            self._proc.kill()          # Windows では TerminateProcess
        except OSError:
            pass
        try:
            self._proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            pass

    def collect(self, dest: Path) -> None:
        """TRIM は主な結果をワーカー直下に、ディスクオプションのファイル（COLLISON.txt など）を
        SRIM Outputs/ に書く。両方を dest に移す。"""
        dest.mkdir(parents=True, exist_ok=True)
        for f in self._outputs() + sorted((self.worker_dir / "SRIM Outputs").glob("*.txt")):
            if f.is_file():
                shutil.move(str(f), dest / f.name)
        shutil.copy2(self.worker_dir / "TRIM.IN", dest / "TRIM.IN")
