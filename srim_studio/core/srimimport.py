"""SRIM を取り込む（R31）：利用者の SRIM フォルダか SRIM の .zip を、%LOCALAPPDATA%\\SRIMStudio\\SRIM-2013 に写す。

元のフォルダ・zip は読むだけで書き換えない。いったん隣の一時フォルダに写して check_srim_dir で確かめ、
通ってから今のフォルダと入れ替える（失敗しても今の SRIM は壊さない）。SRIM そのものは同梱しない（再配布は作者のもの）。
"""
from __future__ import annotations

import os
import shutil
import time
import zipfile
from pathlib import Path, PurePosixPath

from srim_studio import i18n
from .config import config_dir
from .platform import check_srim_dir

TARGET_NAME = "SRIM-2013"


class SrimImportError(Exception):
    """取り込めなかった（メッセージは日本語）。"""


def import_target() -> Path:
    return config_dir() / TARGET_NAME


# ---- 候補を探す ----

def default_roots() -> list[Path]:
    """SRIM がありそうな場所。各フォルダの直下の「SRIM」で始まるフォルダ・zip を見る。"""
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    roots = [home / "Documents", home / "ドキュメント", home / "Downloads", home / "Desktop"]   # i18n: keep Windows の日本語版のフォルダ名
    for k in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        if v := os.environ.get(k):
            roots += [Path(v) / "Documents", Path(v) / "ドキュメント", Path(v)]   # i18n: keep Windows の日本語版のフォルダ名
    roots += [home / "OneDrive" / "Documents", home / "OneDrive" / "ドキュメント"]   # i18n: keep Windows の日本語版のフォルダ名
    for k in ("ProgramFiles", "ProgramFiles(x86)"):
        if v := os.environ.get(k):
            roots.append(Path(v))
    roots.append(Path(os.environ.get("SystemDrive", "C:") + "\\"))
    return roots


def _same(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def find_candidates(roots: list[Path] | None = None, target: Path | None = None) -> list[dict]:
    """[{path, kind: "folder"|"zip", ok, note}]。フォルダ（使えるものだけ）が先。取り込み先そのものは除く。
    zip は名前だけで選ぶ（OneDrive のオンラインだけのファイルを開いてダウンロードさせない）。"""
    target = target or import_target()
    seen, out = set(), []
    for root in roots if roots is not None else default_roots():
        try:
            entries = list(Path(root).iterdir()) if Path(root).is_dir() else []
        except OSError:
            continue
        for e in entries:
            if not e.name.lower().startswith("srim"):
                continue
            key = os.path.normcase(os.path.abspath(e))
            if key in seen or _same(e, target):
                continue
            try:
                if e.is_dir():
                    seen.add(key)
                    if not check_srim_dir(e):       # 使えないフォルダ（SRIM Outputs など）は出さない
                        out.append({"path": str(e), "kind": "folder", "ok": True, "note": i18n.t("run.import.note_folder")})
                elif e.suffix.lower() == ".zip" and e.is_file():
                    seen.add(key)
                    out.append({"path": str(e), "kind": "zip", "ok": True, "note": i18n.t("run.import.note_zip")})
            except OSError:
                continue
    out.sort(key=lambda c: (c["kind"] != "folder", c["path"].lower()))
    return out


# ---- 取り込む ----

MAX_ZIP_ENTRIES = 20000
MAX_ZIP_BYTES = 2 * 1024 ** 3          # SRIM-2013 は展開して約 21 MB。zip 爆弾を防ぐ上限
_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def _bad_part(part: str) -> bool:
    """Windows で危ない・意味の変わる名前の部分（ADS の ':'、'\\'、予約名、末尾の点・空白、..）。"""
    return (part in ("", ".", "..") or ":" in part or "\\" in part or part[-1] in ". "
            or part.split(".")[0].strip().lower() in _RESERVED)


def _zip_root(names: list[str]) -> str:
    """TRIM.exe のある階層（zip の中の前置き。"" なら最上位）。危ないパスがあれば例外。"""
    roots = []
    for n in names:
        p = PurePosixPath(n.replace("\\", "/"))
        parts = [x for x in n.replace("\\", "/").split("/")]
        if n.endswith(("/", "\\")):
            parts = parts[:-1]
        if p.is_absolute() or n.startswith(("/", "\\")) or any(_bad_part(x) for x in parts):
            raise SrimImportError(i18n.t("run.import.zip_bad_name", name=n))
        if p.name.lower() == "trim.exe":
            roots.append(p.parent)
    if not roots:
        raise SrimImportError(i18n.t("run.import.zip_no_trim"))
    root = min(roots, key=lambda r: len(r.parts))
    return "" if str(root) == "." else str(root) + "/"


def _copy_folder(src: Path, dst: Path, progress) -> int:
    files = [p for p in src.rglob("*") if p.is_file()]
    total = len(files)
    for i, f in enumerate(files, 1):
        out = dst / f.relative_to(src)
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, out)
        if progress:
            progress(i, total)
    return total


def _extract_zip(src: Path, dst: Path, progress) -> int:
    try:
        zf = zipfile.ZipFile(src)
    except (zipfile.BadZipFile, OSError) as e:
        raise SrimImportError(i18n.t("run.import.zip_open", error=e)) from e
    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise SrimImportError(i18n.t("run.import.zip_too_many", count=len(infos), limit=MAX_ZIP_ENTRIES))
        root = _zip_root([i.filename for i in infos])
        todo = [i for i in infos if not i.is_dir() and i.filename.replace("\\", "/").startswith(root)]
        if sum(i.file_size for i in todo) > MAX_ZIP_BYTES:
            raise SrimImportError(i18n.t("run.import.zip_too_big"))
        dst.mkdir(parents=True, exist_ok=True)
        base = dst.resolve()
        written = 0
        for n, info in enumerate(todo, 1):
            rel = info.filename.replace("\\", "/")[len(root):]
            out = dst.joinpath(*PurePosixPath(rel).parts)
            if not out.resolve().is_relative_to(base):
                raise SrimImportError(i18n.t("run.import.zip_escape", name=info.filename))
            out.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as r, open(out, "wb") as w:
                while chunk := r.read(1 << 20):       # 書いた量でも数える（ヘッダーの大きさを偽った zip に備える）
                    written += len(chunk)
                    if written > MAX_ZIP_BYTES:
                        raise SrimImportError(i18n.t("run.import.zip_too_big"))
                    w.write(chunk)
            if progress:
                progress(n, len(todo))
        return len(todo)


def import_srim(src, progress=None, target: Path | None = None) -> dict:
    """src（フォルダか .zip）を target（既定は %LOCALAPPDATA%\\SRIMStudio\\SRIM-2013）に写し、
    {"path", "files"} を返す。progress(done, total) は別スレッドから呼ばれる。失敗は SrimImportError。"""
    src = Path(str(src).strip().strip('"'))
    target = Path(target) if target else import_target()
    if not src.exists():
        raise SrimImportError(i18n.t("run.import.not_found", path=src))
    sa, ta = os.path.normcase(os.path.abspath(src)), os.path.normcase(os.path.abspath(target))
    if sa == ta or sa.startswith(ta + os.sep):
        raise SrimImportError(i18n.t("run.import.already"))
    if ta.startswith(sa + os.sep):
        raise SrimImportError(i18n.t("run.import.target_inside"))
    if src.is_dir():
        problems = check_srim_dir(src)
        if problems:
            raise SrimImportError(i18n.t("run.import.folder_unusable", problems=" / ".join(problems)))
        copy = _copy_folder
    elif src.suffix.lower() == ".zip":
        copy = _extract_zip
    else:
        raise SrimImportError(i18n.t("run.import.not_supported"))
    target.parent.mkdir(parents=True, exist_ok=True)
    stage = target.with_name(f".{target.name}.importing-{os.getpid()}")
    shutil.rmtree(stage, ignore_errors=True)
    try:
        n = copy(src, stage, progress)
        problems = check_srim_dir(stage)
        if problems:
            raise SrimImportError(i18n.t("run.import.copied_unusable", problems=" / ".join(problems)))
        old = target.with_name(f".{target.name}.old-{int(time.time())}")
        if target.exists():
            os.replace(target, old)
        try:
            os.replace(stage, target)
        except OSError:
            if old.exists():
                os.replace(old, target)   # 元に戻す
            raise
        shutil.rmtree(old, ignore_errors=True)
    except SrimImportError:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    except OSError as e:
        shutil.rmtree(stage, ignore_errors=True)
        raise SrimImportError(i18n.t("run.import.copy_failed", error=e.strerror or e)) from e
    return {"path": str(target), "files": n}
