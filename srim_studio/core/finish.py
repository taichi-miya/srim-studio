"""TRIM が出力を書き終えたかの判定（案 H：窓の後片付けを待たずに止める）。

TRIM（TRIMAUTO=1）は計算の最後に出力を書いて閉じ、そのあと窓を壊して終わる。16 本同時ではこの後片付けが
画面のロックを取り合い、1 本あたり 0.5 秒以上かかる（2026-12-11 の抜き取り）。書き終わったのが確かなら、
自分で起動した TRIM をそこで止めてよい。確かめられなければ、今までどおり終わるのを待つ。
"""
from __future__ import annotations

import ctypes
import os
import re
from ctypes import wintypes
from pathlib import Path

from .srimtxt import is_table_row

# 判定の順（どれか 1 つでも外れたら止めずに、今までどおり終わるのを待つ）：
#  1. 8 つの出力が全部ある（起動前に消しているので、あれば今回書いたもの。TRIM は最後にまとめて書く）
#  2. TRIM を一時停止し、その間に：ワーカーの中のファイルを TRIM が 1 つも開いていない（ハンドルの一覧）、
#     期待するファイルを全部「共有なし」で開ける（ほかに開いている人がいない）、中身が終わりまである
#     （CRLF で終わる・Total Ions calculated がチャンクのイオン数と一致・表が 100 行）
#  3. 全部合えば、そのまま（一時停止のまま）自分のハンドルで止める。合わなければ再開する
TABLE_ROWS = 100                       # TRIM の深さの刻みは 100 個
TABLE_FILES = ("RANGE", "VACANCY", "IONIZ", "PHONON", "E2RECOIL", "LATERAL")
DISK_FILES = ("RANGE_3D", "BACKSCAT", "TRANSMIT", "SPUTTER", "COLLISON", "EXYZ")   # TrimInput.disk の順
_TOTAL_RE = re.compile(r"Total Ions calculated\s*=\s*([0-9.]+)")
_TEMP_RE = re.compile(r"^~DF[0-9A-F]+\.TMP$", re.IGNORECASE)   # VB/OLE の一時ファイル（止めると %TEMP% に残る）

_API = None
_PROCESS_HANDLE_INFORMATION = 51
_DUPLICATE_SAME_ACCESS = 0x2
_FILE_TYPE_DISK = 1
_STATUS_INFO_LENGTH_MISMATCH = 0xC0000004


class _HandleEntry(ctypes.Structure):   # PROCESS_HANDLE_TABLE_ENTRY_INFO
    _fields_ = [("HandleValue", wintypes.HANDLE), ("HandleCount", ctypes.c_size_t),
                ("PointerCount", ctypes.c_size_t), ("GrantedAccess", wintypes.ULONG),
                ("ObjectTypeIndex", wintypes.ULONG), ("HandleAttributes", wintypes.ULONG),
                ("Reserved", wintypes.ULONG)]


def _api():
    global _API
    if _API is None:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        ntdll = ctypes.WinDLL("ntdll")
        ntdll.NtQueryInformationProcess.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.ULONG,
                                                    ctypes.POINTER(wintypes.ULONG)]
        ntdll.NtQueryInformationProcess.restype = ctypes.c_ulong
        k32.GetCurrentProcess.argtypes = []
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.DuplicateHandle.argtypes = [wintypes.HANDLE, wintypes.HANDLE, wintypes.HANDLE,
                                        ctypes.POINTER(wintypes.HANDLE), wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.DuplicateHandle.restype = wintypes.BOOL
        k32.GetFileType.argtypes = [wintypes.HANDLE]
        k32.GetFileType.restype = wintypes.DWORD
        k32.GetFinalPathNameByHandleW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
        k32.GetFinalPathNameByHandleW.restype = wintypes.DWORD
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.CloseHandle.restype = wintypes.BOOL
        _API = (k32, ntdll)
    return _API


def open_files(process_handle: int) -> list[str]:
    """プロセスが今開いているディスク上のファイルのパス（自分が起動した子プロセスのハンドルで読む）。
    一覧を読めなければ OSError（呼び出し側は「書き終わったとは言えない」として扱う）。"""
    k32, ntdll = _api()
    size = 0x4000
    while True:
        buf = ctypes.create_string_buffer(size)
        need = wintypes.ULONG()
        st = ntdll.NtQueryInformationProcess(process_handle, _PROCESS_HANDLE_INFORMATION, buf, size,
                                             ctypes.byref(need))
        if st == _STATUS_INFO_LENGTH_MISMATCH and size < (1 << 24):
            size = max(size * 2, need.value + 0x1000)
            continue
        if st != 0:
            raise OSError(f"NtQueryInformationProcess 0x{st:08X}")
        break
    count = ctypes.c_size_t.from_buffer(buf, 0).value
    head = 2 * ctypes.sizeof(ctypes.c_size_t)
    if head + count * ctypes.sizeof(_HandleEntry) > size:
        raise OSError("ハンドルの一覧が壊れています")
    entries = (_HandleEntry * count).from_buffer(buf, head)
    me = k32.GetCurrentProcess()
    out = []
    pbuf = ctypes.create_unicode_buffer(1024)
    for e in entries:
        dup = wintypes.HANDLE()
        if not k32.DuplicateHandle(process_handle, e.HandleValue, me, ctypes.byref(dup), 0, False,
                                   _DUPLICATE_SAME_ACCESS):
            continue
        try:
            if k32.GetFileType(dup) != _FILE_TYPE_DISK:   # パイプ・イベントなどは見ない（名前を読むと止まることがある）
                continue
            n = k32.GetFinalPathNameByHandleW(dup, pbuf, 1024, 0)
            if 0 < n < 1024:
                p = pbuf.value
                out.append(p[4:] if p.startswith("\\\\?\\") else p)
        finally:
            k32.CloseHandle(dup)
    return out


def temp_files(process_handle: int) -> list[str]:
    """プロセスが今開いている VB の一時ファイル（~DF*.TMP）。読めなければ空（消さずに残すだけ）。"""
    try:
        return [p for p in open_files(process_handle) if _TEMP_RE.match(Path(p).name)]
    except OSError:
        return []


_GENERIC_READ = 0x80000000
_OPEN_EXISTING = 3
_INVALID = ctypes.c_void_p(-1).value
_FAPI = None


def _file_api():
    global _FAPI
    if _FAPI is None:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        k32.CreateFileW.restype = wintypes.HANDLE
        k32.ReadFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                                 ctypes.c_void_p]
        k32.ReadFile.restype = wintypes.BOOL
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.CloseHandle.restype = wintypes.BOOL
        _FAPI = k32
    return _FAPI


def read_exclusive(path, read: bool = True) -> bytes:
    """共有なし（ほかに誰も開いていないときだけ開ける）で開いて読む。開けなければ OSError。
    read=False なら開けるかだけを確かめる（大きなディスク出力用）。"""
    k32 = _file_api()
    h = k32.CreateFileW(str(path), _GENERIC_READ, 0, None, _OPEN_EXISTING, 0x80, None)
    if h is None or h == _INVALID:
        raise OSError(ctypes.get_last_error(), "共有なしで開けません", str(path))
    try:
        if not read:
            return b""
        chunks = []
        buf = ctypes.create_string_buffer(1 << 16)
        got = wintypes.DWORD()
        while True:
            if not k32.ReadFile(h, buf, len(buf), ctypes.byref(got), None):
                raise OSError(ctypes.get_last_error(), "ReadFile", str(path))
            if got.value == 0:
                return b"".join(chunks)
            chunks.append(buf.raw[:got.value])
    finally:
        k32.CloseHandle(h)


def output_problem(name: str, data: bytes, n_ions: int, calc: int) -> str | None:
    """出力 1 つの中身が終わりまであるか。あれば None、なければ理由。name は拡張子なしの大文字（RANGE など）。"""
    if not data.endswith(b"\r\n"):
        return f"{name}.txt が CRLF で終わっていません"
    text = data.decode("latin-1")
    m = _TOTAL_RE.search(text)
    if name == "TDATA":
        if m is None or not m.group(1).isdigit() or int(m.group(1)) != n_ions:
            return "TDATA.txt の Total Ions calculated がチャンクのイオン数と合いません"
        if "LATERAL.txt" not in text.rstrip().rsplit("\n", 1)[-1]:
            return "TDATA.txt の最後の行がありません"
        return None
    if name == "NOVAC" and calc == 1:
        return None if "NO Replacement Collisions" in text else "NOVAC.txt の中身が想定と違います"
    if m is None:
        return f"{name}.txt に Total Ions calculated がありません"
    try:
        total = float(m.group(1))
    except ValueError:
        return f"{name}.txt の Total Ions calculated を読めません"
    if total != n_ions:    # 突き抜けたイオンがあると端数になる。そのときは止めずに待つ
        return f"{name}.txt の Total Ions calculated（{m.group(1)}）がチャンクのイオン数と違います"
    rows = sum(1 for ln in text.split("\r\n") if is_table_row(ln))
    if rows != TABLE_ROWS:
        return f"{name}.txt の表が {rows} 行です"
    return None


def expected_files(worker_dir: Path, disk) -> list[Path]:
    w = Path(worker_dir)
    out = [w / f"{n}.txt" for n in ("TDATA", *TABLE_FILES, "NOVAC")]
    out += [w / "SRIM Outputs" / f"{n}.txt" for n, flag in zip(DISK_FILES, disk) if flag]
    return out


def _real(p) -> str:
    return os.path.normcase(os.path.realpath(str(p)))


def verify_done(process_handle: int, worker_dir: Path, n_ions: int, calc: int, disk) -> tuple[str | None, list[str]]:
    """一時停止した TRIM について、出力が書き終わって閉じているか。(理由 または None, 止めたあとに消す一時ファイル)。
    ワーカーの中で TRIM が開いているファイルがあれば、ほかを見ずに理由を返す。"""
    w = Path(worker_dir)
    try:
        opened = open_files(process_handle)
    except OSError as e:
        return f"TRIM が開いているファイルを読めません（{e}）", []
    root = _real(w)
    temps = []
    for p in opened:
        rp = _real(p)
        if rp == root or rp.startswith(root + os.sep):
            if not os.path.isdir(p):
                return f"TRIM がまだ {Path(p).name} を開いています", []
        elif _TEMP_RE.match(Path(p).name):
            temps.append(p)
    for p in sorted((w / "SRIM Outputs").glob("*.txt")) + expected_files(w, disk):
        if not p.is_file():
            return f"{p.name} がありません", []
    for p in expected_files(w, disk):
        main = p.parent == w
        try:
            data = read_exclusive(p, read=main)
        except OSError as e:
            return f"{p.name} を共有なしで開けません（{e}）", []
        if main and (why := output_problem(p.stem.upper(), data, n_ions, calc)):
            return why, []
    for p in sorted((w / "SRIM Outputs").glob("*.txt")):   # 期待していないディスク出力も閉じていること
        try:
            read_exclusive(p, read=False)
        except OSError as e:
            return f"{p.name} を共有なしで開けません（{e}）", []
    return None, temps
