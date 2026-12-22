"""環境の検査（SRIM フォルダ、作業フォルダ、CPU コア数）。"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path


SETUP_FILES = ["MSVBvm50.exe", "ComDlg32.ocx", "ComCtl32.ocx", "MSFlxGrd.ocx", "TabCtl32.ocx", "RichTx32.ocx"]


def check_srim_dir(path: Path) -> list[str]:
    msgs = []
    if not (path / "TRIM.exe").is_file():
        msgs.append(f"TRIM.exe が見つかりません: {path}")
    if not (path / "Data" / "ATOMDATA").is_file():
        msgs.append(f"Data/ATOMDATA が見つかりません: {path}")
    missing = [f for f in SETUP_FILES if not (path / "SRIM-Setup" / f).is_file()]
    if missing:
        msgs.append("SRIM-2013 の配布物一式（SRIM-Setup フォルダ）が見つかりません。"
                    f"不足: {', '.join(missing)}（TRIM を単体で動かすために必要です）")
    return msgs


def system32(*parts: str) -> str:
    """System32 配下の実行ファイルの絶対パス（PATH やカレントの偽物を避ける）。"""
    root = os.environ.get("SystemRoot") or r"C:\Windows"
    return str(Path(root, "System32", *parts))


def syswow64(*parts: str) -> Path:
    """SysWOW64（32 ビット用の System32）配下の絶対パス。"""
    root = os.environ.get("SystemRoot") or r"C:\Windows"
    return Path(root, "SysWOW64", *parts)


def powershell_exe() -> str:
    return system32("WindowsPowerShell", "v1.0", "powershell.exe")


def powershell_env(**extra: str) -> dict:
    """Windows PowerShell 5.1 に渡す環境。PowerShell 7 から起動されると PSModulePath に 7 用のモジュールが
    先に並び、5.1 が Get-AuthenticodeSignature などを読み込めず失敗するので、PSModulePath を外す
    （5.1 が自分の既定値を組み立て直す）。"""
    env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
    env.update(extra)
    return env


def _mbcs_encode(s: str) -> bytes:
    return s.encode("mbcs", "strict")


def is_ansi_path(path: Path, *, encode=_mbcs_encode) -> bool:
    """システムの ANSI コードページ（日本語 Windows なら CP932）で表せるパスか。
    TRIM（VB5）は ANSI API を使うため、これで足りる（日本語パスでの実機動作を確認済み）。"""
    try:
        encode(str(path))
    except UnicodeEncodeError:
        return False
    return True


class WorkDirError(Exception):
    pass


def _short_path(p: Path) -> Path:
    import ctypes
    buf = ctypes.create_unicode_buffer(1024)
    n = ctypes.windll.kernel32.GetShortPathNameW(str(p), buf, 1024)
    return Path(buf.value) if n else p


def default_work_dir(*, encode=_mbcs_encode, short_path=_short_path) -> Path:
    """ユーザー専用の作業フォルダ。ANSI で表せなければ 8.3 短縮名、それでも駄目なら例外。"""
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        raise WorkDirError("作業フォルダを決められません。設定で作業フォルダを選んでください。")
    p = Path(base) / "SRIMStudio" / "work"   # core/appdata.APP_DIR_NAME
    if is_ansi_path(p, encode=encode):
        return p
    p.mkdir(parents=True, exist_ok=True)
    short = short_path(p)
    if not is_ansi_path(short, encode=encode):
        raise WorkDirError("既定の作業フォルダのパスに、この PC の文字コードで表せない文字が含まれています。"
                           "設定で、日本語（や特殊文字）を含まない作業フォルダを選んでください。")
    return short


def logical_cores() -> int:
    return os.cpu_count() or 1


def count_core_records(buf: bytes) -> int:
    """GetLogicalProcessorInformationEx（RelationProcessorCore）の戻りの件数＝物理コア数。1 件の長さは先頭 +4。"""
    n = pos = 0
    while pos + 8 <= len(buf):
        size = int.from_bytes(buf[pos + 4:pos + 8], "little")
        if size == 0:
            break
        n, pos = n + 1, pos + size
    return n


def _core_records() -> bytes | None:
    """この PC の物理コアの一覧（生のバイト列）。取れなければ None。"""
    import ctypes
    from ctypes import wintypes
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        fn = k32.GetLogicalProcessorInformationEx
        fn.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
        fn.restype = wintypes.BOOL
        need = wintypes.DWORD(0)
        fn(0, None, ctypes.byref(need))          # 0 = RelationProcessorCore。まず長さを聞く
        buf = ctypes.create_string_buffer(need.value)
        if not need.value or not fn(0, buf, ctypes.byref(need)):
            return None
        return buf.raw[:need.value]
    except (OSError, AttributeError):
        return None


@lru_cache(maxsize=1)
def physical_cores() -> int:
    """物理コア数。取れなければ論理の半分（SMT とみなす）。PowerShell には聞かない（ARM の仮想環境で 23〜41 秒かかった）。"""
    n = count_core_records(_core_records() or b"")
    return min(n, logical_cores()) if n >= 1 else max(1, logical_cores() // 2)
