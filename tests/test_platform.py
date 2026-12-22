from pathlib import Path

import pytest

from srim_studio.core import platform as plat
from srim_studio.core.platform import (check_srim_dir, default_work_dir, is_ansi_path,
                                       logical_cores, physical_cores)


def test_default_work_dir_ascii(monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", r"C:\Users\taro\AppData\Local")
    assert default_work_dir() == Path(r"C:\Users\taro\AppData\Local\SRIMStudio\work")


def _cp932_like(s: str) -> bytes:
    """日本語は表せるが、絵文字などは表せない ANSI の代役。"""
    return s.encode("cp932", "strict")


def test_default_work_dir_ansi_japanese_kept(monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", r"C:\Users\太郎\AppData\Local")
    assert default_work_dir(encode=_cp932_like) == Path(r"C:\Users\太郎\AppData\Local\SRIMStudio\work")


def test_default_work_dir_unencodable_uses_short_path(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "😀"))
    short = tmp_path / "SHORT~1" / "work"
    assert default_work_dir(encode=_cp932_like, short_path=lambda p: short) == short


def test_default_work_dir_unencodable_without_short_name(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "😀"))
    with pytest.raises(plat.WorkDirError, match="作業フォルダ"):
        default_work_dir(encode=_cp932_like, short_path=lambda p: p)


def test_is_ansi_path():
    assert is_ansi_path(Path(r"C:\abc\def"))
    assert is_ansi_path(Path(r"C:\ドキュメント\SRIM"), encode=_cp932_like)
    assert not is_ansi_path(Path(r"C:\ドキュメント\SRIM"), encode=lambda s: s.encode("ascii"))
    assert not is_ansi_path(Path("C:\\😀"), encode=_cp932_like)


def test_system_exe_paths_are_absolute(monkeypatch):
    monkeypatch.setenv("SystemRoot", r"D:\Win")
    assert plat.system32("taskkill.exe") == r"D:\Win\System32\taskkill.exe"
    assert plat.powershell_exe() == r"D:\Win\System32\WindowsPowerShell\v1.0\powershell.exe"
    monkeypatch.delenv("SystemRoot")
    assert plat.system32("expand.exe").startswith("C:\\Windows")


def test_check_srim_dir_missing(tmp_path):
    msgs = check_srim_dir(tmp_path)
    assert any("TRIM.exe" in m for m in msgs) and any("ATOMDATA" in m for m in msgs)


def _fake_srim(root):
    (root / "Data").mkdir(parents=True)
    (root / "SRIM-Setup").mkdir()
    (root / "TRIM.exe").write_bytes(b"x")
    (root / "Data" / "ATOMDATA").write_text("x")
    for f in plat.SETUP_FILES:
        (root / "SRIM-Setup" / f).write_bytes(b"x")


def test_check_srim_dir_ok(tmp_path):
    _fake_srim(tmp_path)
    assert check_srim_dir(tmp_path) == []


def test_check_srim_dir_missing_setup(tmp_path):
    _fake_srim(tmp_path)
    (tmp_path / "SRIM-Setup" / "ComDlg32.ocx").unlink()
    msgs = check_srim_dir(tmp_path)
    assert len(msgs) == 1 and "SRIM-Setup" in msgs[0] and "ComDlg32.ocx" in msgs[0]


def test_cores():
    assert logical_cores() >= 1
    assert 1 <= physical_cores() <= logical_cores()


def _core_records(*sizes):
    """GetLogicalProcessorInformationEx の戻り（1 コア 1 件。先頭に種類 0 と自分の長さ）。"""
    import struct
    return b"".join(struct.pack("<II", 0, s) + b"\0" * (s - 8) for s in sizes)


def test_count_core_records():
    assert plat.count_core_records(_core_records(48, 48, 48)) == 3
    assert plat.count_core_records(_core_records(48, 64)) == 2     # 長さは件ごとに違ってよい
    assert plat.count_core_records(b"") == 0
    assert plat.count_core_records(_core_records(48) + b"\0" * 8) == 1   # 長さ 0 で止まる（無限に回らない）


@pytest.mark.parametrize("api, logical, want", [(10, 10, 10), (8, 16, 8), (16, 4, 4), (None, 8, 4), (0, 8, 4)])
def test_physical_cores_from_api(monkeypatch, api, logical, want):
    """物理コア数は PowerShell に聞かない（遅い PC では 30 秒を超え、論理の半分に落ちていた。ARM の仮想環境、2026-12-22）。
    Mac の仮想環境（1 コア 1 スレッド）では論理と同じ数になる。"""
    monkeypatch.setattr(plat, "_core_records", lambda: None if api is None else _core_records(*[48] * api))
    monkeypatch.setattr(plat, "logical_cores", lambda: logical)
    monkeypatch.setattr("subprocess.run", lambda *a, **k: pytest.fail("PowerShell を呼んだ"))
    plat.physical_cores.cache_clear()
    try:
        assert plat.physical_cores() == want
    finally:
        plat.physical_cores.cache_clear()
