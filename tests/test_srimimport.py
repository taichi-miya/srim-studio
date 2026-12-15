import zipfile

import pytest

from srim_studio.core import srimimport
from srim_studio.core.config import Config, default_srim_dir, resolve_srim_dir
from srim_studio.core.platform import SETUP_FILES
from srim_studio.core.srimimport import SrimImportError, find_candidates, import_srim, import_target


def _srim(p):
    (p / "Data").mkdir(parents=True)
    (p / "Data" / "ATOMDATA").write_text("atoms")
    (p / "SRIM-Setup").mkdir()
    for f in SETUP_FILES:
        (p / "SRIM-Setup" / f).write_bytes(f.encode())
    (p / "TRIM.exe").write_bytes(b"MZ" + b"x" * 100)
    return p


def _snapshot(p):
    return {str(f.relative_to(p)): (f.read_bytes(), f.stat().st_mtime_ns) for f in p.rglob("*") if f.is_file()}


def test_import_folder_copies_and_leaves_source_untouched(tmp_path, monkeypatch):
    monkeypatch.delenv("SRIM_STUDIO_SRIM_DIR", raising=False)   # 環境変数があると設定より優先される
    src = _srim(tmp_path / "OneDrive" / "SRIM")
    before = _snapshot(src)
    seen = []
    res = import_srim(src, progress=lambda d, t: seen.append((d, t)))
    tgt = import_target()
    assert res == {"path": str(tgt), "files": len(before)} and (tgt / "TRIM.exe").is_file()
    assert _snapshot(src) == before and seen[-1] == (len(before), len(before))
    assert default_srim_dir() == tgt and resolve_srim_dir(Config()) == tgt   # 設定が空なら取り込んだ SRIM


def test_import_replaces_existing_copy_only_after_check(tmp_path):
    tgt = import_target()
    _srim(tgt)
    (tgt / "old_marker").write_text("x")
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "TRIM.exe").write_bytes(b"x")
    with pytest.raises(SrimImportError, match="SRIM として使えません"):
        import_srim(bad)
    assert (tgt / "old_marker").is_file()                     # 失敗しても今の SRIM は残る
    import_srim(_srim(tmp_path / "new"))
    assert not (tgt / "old_marker").exists() and not list(tgt.parent.glob(".SRIM-2013.*"))


def test_import_refuses_the_target_itself(tmp_path):
    tgt = _srim(import_target())
    with pytest.raises(SrimImportError, match="すでに取り込んだ"):
        import_srim(tgt)
    with pytest.raises(SrimImportError, match="すでに取り込んだ"):
        import_srim(tgt / "Data")


def test_import_zip_with_nested_root(tmp_path):
    src = _srim(tmp_path / "unz" / "SRIM-2013")
    z = tmp_path / "SRIM-2013.zip"
    with zipfile.ZipFile(z, "w") as zf:
        for f in src.rglob("*"):
            if f.is_file():
                zf.write(f, "outer/" + str(f.relative_to(src.parent)).replace("\\", "/"))
        zf.writestr("outer/readme.txt", "not copied")
    res = import_srim(z)
    tgt = import_target()
    assert (tgt / "TRIM.exe").is_file() and (tgt / "SRIM-Setup" / "MSVBvm50.exe").is_file()
    assert not (tgt / "readme.txt").exists() and res["files"] == len(_snapshot(src))


@pytest.mark.parametrize("bad", ["../evil.txt", "/abs/TRIM.exe", "C:/x/TRIM.exe", "SRIM/a:b", "SRIM/Data/ATOMDATA:ads",
                                 "SRIM/CON.txt", "SRIM/nul", "SRIM/com1.dat", "SRIM/Data./x", "SRIM/x ", "SRIM\\..\\..\\evil"])
def test_import_zip_rejects_escaping_names(tmp_path, bad):
    z = tmp_path / "SRIM.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("SRIM/TRIM.exe", "x")
        zf.writestr(bad, "x")
    with pytest.raises(SrimImportError, match="外に出てしまう"):
        import_srim(z)
    assert not import_target().exists()


def test_import_zip_without_trim(tmp_path):
    z = tmp_path / "other.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("a.txt", "x")
    with pytest.raises(SrimImportError, match="TRIM.exe が見つかりません"):
        import_srim(z)


def test_import_other_format_explains(tmp_path):
    exe = tmp_path / "SRIM-2013-Std.exe"
    exe.write_bytes(b"MZ")
    with pytest.raises(SrimImportError, match="自己解凍形式"):
        import_srim(exe)
    with pytest.raises(SrimImportError, match="見つかりません"):
        import_srim(tmp_path / "nope")


def test_find_candidates(tmp_path):
    docs, dl = tmp_path / "Documents", tmp_path / "Downloads"
    _srim(docs / "SRIM")
    (docs / "SRIM Outputs").mkdir()                          # 使えないフォルダは出さない
    (docs / "notes").mkdir()
    dl.mkdir()
    (dl / "SRIM-2013.zip").write_bytes(b"PK")
    (dl / "srim.pdf").write_bytes(b"x")
    _srim(import_target())
    got = find_candidates([docs, dl, tmp_path / "missing", import_target().parent])
    assert [(c["path"], c["kind"]) for c in got] == [(str(docs / "SRIM"), "folder"),
                                                    (str(dl / "SRIM-2013.zip"), "zip")]


def test_default_roots_cover_common_places(monkeypatch, tmp_path):
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("OneDrive", str(tmp_path / "OneDrive"))
    roots = [str(r) for r in srimimport.default_roots()]
    for want in (tmp_path / "Documents", tmp_path / "Downloads", tmp_path / "OneDrive" / "ドキュメント"):
        assert str(want) in roots
    assert any(r.endswith(":\\") for r in roots)


def test_import_zip_rejects_oversized_and_too_many_entries(tmp_path, monkeypatch):
    src = _srim(tmp_path / "unz" / "SRIM")
    z = tmp_path / "SRIM.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in src.rglob("*"):
            if f.is_file():
                zf.write(f, str(f.relative_to(src.parent)).replace("\\", "/"))
        zf.writestr("SRIM/big.bin", b"\0" * 200_000)
    monkeypatch.setattr(srimimport, "MAX_ZIP_BYTES", 100_000)
    with pytest.raises(SrimImportError, match="大きすぎます"):
        import_srim(z)
    monkeypatch.setattr(srimimport, "MAX_ZIP_BYTES", 10 ** 9)
    monkeypatch.setattr(srimimport, "MAX_ZIP_ENTRIES", 3)
    with pytest.raises(SrimImportError, match="多すぎます"):
        import_srim(z)
    assert not import_target().exists() and not list(import_target().parent.glob(".SRIM-2013.*"))
