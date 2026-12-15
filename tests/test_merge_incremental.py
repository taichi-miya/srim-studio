"""案 B：チャンクが終わるたびに足し込む合算（IncrementalMerge）と、一括の merge_job が同じ結果になること。"""
import filecmp
import importlib.util
import random
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from srim_studio.core.merge import EVENTS_ONLY_FILES, IncrementalMerge, MergeError, merge_job
from srim_studio.core.srimtxt import is_table_row

FIX = Path(__file__).parent / "fixtures"
EVX = FIX / "events"
MAIN = "3facba3"   # 案 B を入れる前の main


def _perturb(text: str, rng: random.Random) -> str:
    """表の数値だけを少し変える（深さの列と行の形はそのまま）。"""
    out = []
    for ln in text.split("\r\n"):
        if is_table_row(ln):
            toks = ln.split()
            vals = [toks[0]] + [f"{float(t) * rng.uniform(0.5, 1.5):.4E}" for t in toks[1:]]
            ln = "  ".join(vals)
        out.append(ln)
    return "\r\n".join(out)


def _chunks(tmp_path: Path, k: int) -> tuple[list[Path], list[int]]:
    """chunkA（100 イオン）をもとに k チャンク。表の値はチャンクごとに違い、イベント・TDATA・TRIM.IN も付ける。"""
    dirs = []
    for i in range(k):
        d = tmp_path / "chunks" / f"c{i + 1:03d}"
        d.mkdir(parents=True)
        rng = random.Random(i)
        for name in ("RANGE.txt", "VACANCY.txt"):
            text = (FIX / "chunkA" / name).read_bytes().decode("latin-1")
            (d / name).write_bytes(_perturb(text, rng).encode("latin-1"))
        shutil.copy(EVX / ("TRANSMIT_c1.txt" if i % 2 else "TRANSMIT_c2.txt"), d / "TRANSMIT.txt")
        shutil.copy(EVX / ("BACKSCAT_c1.txt" if i % 3 == 1 else "BACKSCAT_c3_header_only.txt"), d / "BACKSCAT.txt")
        shutil.copy(EVX / ("RANGE_3D_c1.txt" if i % 2 else "RANGE_3D_c2.txt"), d / "RANGE_3D.txt")
        (d / "TDATA.txt").write_bytes(f"tdata of chunk {i + 1}\r\n".encode())
        tin = (FIX / "TRIM_sio2.IN").read_bytes()
        (d / "TRIM.IN").write_bytes(tin)
        dirs.append(d)
    return dirs, [100] * k


def _same_dirs(a: Path, b: Path) -> None:
    names = sorted(p.name for p in a.iterdir())
    assert names == sorted(p.name for p in b.iterdir())
    for n in names:
        assert filecmp.cmp(a / n, b / n, shallow=False), n


@pytest.mark.parametrize("k", [2, 5, 16])
def test_incremental_in_any_order_equals_batch(tmp_path, k):
    dirs, ions = _chunks(tmp_path, k)
    merge_job(dirs, ions, tmp_path / "batch")
    for seed in range(4):
        order = list(range(k))
        random.Random(seed).shuffle(order)
        m = IncrementalMerge(ions)
        for i in order:
            m.add(i, dirs[i])
        out = tmp_path / f"inc{seed}"
        m.finish(out)
        _same_dirs(tmp_path / "batch", out)


def test_unequal_chunk_sizes_and_events_only(tmp_path):
    dirs, _ = _chunks(tmp_path, 4)
    ions = [100, 100, 100, 100]
    m = IncrementalMerge(ions, EVENTS_ONLY_FILES)
    for i in (3, 0, 2, 1):
        m.add(i, dirs[i])
    m.finish(tmp_path / "inc")
    merge_job(dirs, ions, tmp_path / "batch", only=EVENTS_ONLY_FILES)
    _same_dirs(tmp_path / "batch", tmp_path / "inc")
    assert sorted(p.name for p in (tmp_path / "inc").iterdir()) == ["BACKSCAT.txt", "TDATA.txt", "TRANSMIT.txt"]


def test_adds_from_many_threads(tmp_path):
    dirs, ions = _chunks(tmp_path, 16)
    merge_job(dirs, ions, tmp_path / "batch")
    m = IncrementalMerge(ions)
    ts = [threading.Thread(target=m.add, args=(i, d)) for i, d in enumerate(dirs)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert m.missing() == []
    m.finish(tmp_path / "inc")
    _same_dirs(tmp_path / "batch", tmp_path / "inc")


def test_finish_reads_chunks_that_were_not_added(tmp_path):
    dirs, ions = _chunks(tmp_path, 5)
    merge_job(dirs, ions, tmp_path / "batch")
    m = IncrementalMerge(ions)
    m.add(4, dirs[4])
    m.add(1, dirs[1])
    assert m.missing() == [0, 2, 3]
    m.finish(tmp_path / "inc", dirs)
    _same_dirs(tmp_path / "batch", tmp_path / "inc")
    with pytest.raises(MergeError):
        IncrementalMerge(ions).finish(tmp_path / "x")      # フォルダを渡さなければ読み直せない


def test_errors_are_the_same_as_batch(tmp_path):
    dirs, ions = _chunks(tmp_path, 3)
    (dirs[2] / "VACANCY.txt").unlink()
    with pytest.raises(MergeError) as batch:
        merge_job(dirs, ions, tmp_path / "b")
    m = IncrementalMerge(ions)
    for i in (2, 1, 0):
        m.add(i, dirs[i])
    with pytest.raises(MergeError) as inc:
        m.finish(tmp_path / "i")
    assert str(batch.value) == str(inc.value)
    assert not (tmp_path / "i").exists() and not (tmp_path / "b").exists()
    with pytest.raises(MergeError) as wrong:          # イオン数が合わない（Total Ions calculated と違う）
        merge_job(dirs[:2], [100, 99], tmp_path / "c")
    m = IncrementalMerge([100, 99])
    m.add(1, dirs[1])
    m.add(0, dirs[0])
    with pytest.raises(MergeError) as wrong_inc:
        m.finish(tmp_path / "d")
    assert str(wrong.value) == str(wrong_inc.value)


def _main_merge():
    """案 B を入れる前（main）の merge.py。git が無ければ飛ばす。"""
    try:
        src = subprocess.run(["git", "show", f"{MAIN}:srim_studio/core/merge.py"], capture_output=True, text=True,
                             encoding="utf-8", cwd=Path(__file__).parent, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("main の merge.py を git から読めません")
    spec = importlib.util.spec_from_loader("merge_main", loader=None)
    mod = importlib.util.module_from_spec(spec)
    exec(compile(src, "merge_main.py", "exec"), mod.__dict__)
    return mod


def test_matches_main_batch_merge(tmp_path):
    old = _main_merge()
    dirs, ions = _chunks(tmp_path, 7)
    old.merge_job(dirs, ions, tmp_path / "old")
    m = IncrementalMerge(ions)
    for i in (6, 2, 0, 5, 1, 4, 3):
        m.add(i, dirs[i])
    m.finish(tmp_path / "new")
    _same_dirs(tmp_path / "old", tmp_path / "new")
    old.merge_job([FIX / "chunkA", FIX / "chunkB"], [100, 300], tmp_path / "old2")
    merge_job([FIX / "chunkA", FIX / "chunkB"], [100, 300], tmp_path / "new2")
    _same_dirs(tmp_path / "old2", tmp_path / "new2")
