import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from srim_studio.core import scheduler
from srim_studio.core.preview import (PREVIEW_IONS, PREVIEW_MAX_PATHS, Preview, PreviewError, build_preview,
                                      preview_input, read_collisions, read_range_3d)
from srim_studio.core.scheduler import Job, Runner
from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput

FIX = Path(__file__).parent / "fixtures" / "preview"
R3D_HEAD = (FIX / "RANGE_3D.txt").read_bytes().split(b"0000001")[0]


def _inp(width_A: float = 30000.0, seed: int = 0, n: int = PREVIEW_IONS) -> TrimInput:
    si = TargetAtom("Si", 14, 28.0855, 1 / 3, 37.0, 2.0, 4.7)
    o = TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
    return TrimInput(Beam("Si", 14, 27.977, 3000.0), [Layer("SiO2", width_A, 2.65, [si, o])], n, calc=1, seed=seed)


def _out(tmp_path: Path, depths_A: list[float], collison: bool = True, tdata: str | None = None) -> Path:
    """本物の見出しに、指定した深さの止まり位置を並べた RANGE_3D.txt を置いたフォルダ。"""
    d = tmp_path / "out"
    d.mkdir()
    rows = "".join(f"{i:07d}   {a:.4E} -1.0000E+03  2.0000E+03\r\n" for i, a in enumerate(depths_A, 1))
    (d / "RANGE_3D.txt").write_bytes(R3D_HEAD + rows.encode("latin-1"))
    if collison:
        shutil.copy(FIX / "COLLISON.txt", d / "COLLISON.txt")
    if tdata is not None:
        (d / "TDATA.txt").write_text(tdata)
    return d


def test_read_range_3d_fixture():
    pts = read_range_3d((FIX / "RANGE_3D.txt").read_bytes().decode("latin-1"))
    assert len(pts) == 30 and all(p[0] >= 0 for p in pts)
    assert pts[0] == (21906.0, -1972.6, -477.49)


def test_read_range_3d_header_only():
    assert read_range_3d((FIX / "RANGE_3D_thin.txt").read_bytes().decode("latin-1")) == []


def test_read_collisions_groups_by_ion():
    paths = read_collisions((FIX / "COLLISON.txt").read_bytes().decode("latin-1"))
    assert [p.ion for p in paths] == [1, 2, 3]
    assert len({p.ion for p in paths}) == len(paths) and all(len(p.depth_um) >= 1 for p in paths)
    assert len(paths[0].depth_um) == len(paths[0].lateral_um) == 4
    assert paths[0].depth_um[0] == pytest.approx(0.07204) and paths[0].lateral_um[0] == pytest.approx(-1.862e-4)
    assert paths[0].depth_um[-1] == pytest.approx(2.19)                 # 最後の行は RANGE_3D の 21906 Å にほぼ一致


def test_read_collisions_separator_may_be_box_char():
    text = (FIX / "COLLISON.txt").read_bytes().decode("latin-1")
    rows = [ln for ln in text.splitlines() if ln.startswith("3") and len(ln) == 102]
    boxed = text
    for ln in rows:   # 区切りの位置だけを ³（0xB3）に置き換えた版でも同じ結果になる
        b = list(ln)
        for c in (0, 6, 16, 27, 38, 49, 57, 62, 73, 87, 94, 101):
            b[c] = "\xb3"
        boxed = boxed.replace(ln, "".join(b))
    assert boxed != text and read_collisions(boxed) == read_collisions(text)


def test_read_garbage_never_crashes():
    assert read_collisions("\x00\xff garbage\n3 short\n" + "3" + "x" * 101) == []
    assert read_range_3d("not a file") == []


def test_preview_input_sets_disk_and_new_seed():
    p = preview_input(_inp(seed=7, n=100000))
    assert p.disk[0] == 1 and p.disk[4] == 1 and p.disk[1:4] == (0, 0, 0) and p.disk[5] == 0
    assert p.seed != 7 and 1 <= p.seed <= 99999 and p.n_ions == 30 and p.autosave == 0
    assert preview_input(_inp(seed=p.seed)).seed != p.seed
    assert preview_input(_inp(), n_ions=5).n_ions == 5


def test_verdict_all_stopped(tmp_path):
    d = tmp_path / "out"
    d.mkdir()
    shutil.copy(FIX / "RANGE_3D.txt", d)
    shutil.copy(FIX / "COLLISON.txt", d)
    shutil.copy(FIX / "TDATA.txt", d)
    pv = build_preview(d, _inp())
    assert pv.ok and "すべて" in pv.verdict_ja and pv.transmitted == 0 and pv.backscattered == 0
    assert pv.n_ions == 30 and len(pv.stop_depth_um) == 30 and pv.target_um == pytest.approx(3.0)
    assert pv.max_stop_um == pytest.approx(2.2788) and "2.28" in pv.verdict_ja and "3.00" in pv.verdict_ja
    assert pv.layer_edges_um == []


def test_paths_start_at_surface_and_end_at_stop(tmp_path):
    d = tmp_path / "out"
    d.mkdir()
    shutil.copy(FIX / "RANGE_3D.txt", d)
    shutil.copy(FIX / "COLLISON.txt", d)
    pv = build_preview(d, _inp())
    assert [p.ion for p in pv.paths] == [1, 2, 3] and pv.paths[0].depth_um[0] == 0.0
    assert pv.paths[0].depth_um[-1] == pytest.approx(2.1906) and pv.paths[0].lateral_um[-1] == pytest.approx(-0.19726)
    assert all(a <= b for a, b in zip(pv.paths[0].depth_um, pv.paths[0].depth_um[1:]))


def test_verdict_transmitted_from_tdata(tmp_path):
    d = tmp_path / "out"
    d.mkdir()
    for n in ("RANGE_3D_thin.txt", "COLLISON.txt", "TDATA_thin.txt"):
        shutil.copy(FIX / n, d / n.replace("_thin", ""))
    pv = build_preview(d, _inp(width_A=5000.0))                  # 本物の出力：標的 0.5 µm、30 個とも突き抜け
    assert not pv.ok and pv.transmitted == 30 and "突き抜け" in pv.verdict_ja and "厚く" in pv.verdict_ja
    assert pv.max_stop_um is None and pv.stop_depth_um == [] and pv.target_um == pytest.approx(0.5)


def test_verdict_transmitted_derived_without_tdata(tmp_path):
    pv = build_preview(_out(tmp_path, [4000.0] * 27), _inp(width_A=5000.0))   # 合成：30 個のうち 27 個だけ止まった
    assert pv.transmitted == 3 and not pv.ok and "3 個が標的の中で止まりませんでした" in pv.verdict_ja
    assert "後方散乱" in pv.verdict_ja


def test_verdict_near_bottom(tmp_path):
    pv = build_preview(_out(tmp_path, [20000.0] * 29 + [28500.0]), _inp())   # 最も深い 2.85 µm ＝ 標的の 95 %
    assert not pv.ok and pv.transmitted == 0 and "標的の底に近い" in pv.verdict_ja


def test_ok_threshold_is_90_percent(tmp_path):
    assert build_preview(_out(tmp_path, [27000.0] * 30), _inp()).ok          # ちょうど 90 %
    d = tmp_path / "b"
    d.mkdir()
    assert not build_preview(_out(d, [27100.0] * 30), _inp()).ok


def test_backscattered_is_not_a_failure(tmp_path):
    tdata = "Total Backscattered Ions=  2 \nTotal Transmitted Ions  =  0 \n"
    pv = build_preview(_out(tmp_path, [20000.0] * 28, tdata=tdata), _inp())
    assert pv.ok and pv.backscattered == 2 and pv.transmitted == 0 and "後方散乱" in pv.verdict_ja


def test_layer_edges_and_target(tmp_path):
    inp = _inp()
    inp = replace(inp, layers=[Layer("A", 10000.0, 2.0, inp.layers[0].atoms), Layer("B", 20000.0, 2.65, inp.layers[0].atoms)])
    pv = build_preview(_out(tmp_path, [15000.0] * 30), inp)
    assert pv.layer_edges_um == [1.0] and pv.target_um == pytest.approx(3.0)


def test_paths_capped(tmp_path, monkeypatch):
    monkeypatch.setattr("srim_studio.core.preview.PREVIEW_MAX_PATHS", 2)
    pv = build_preview(_out(tmp_path, [20000.0] * 30), _inp())
    assert [p.ion for p in pv.paths] == [1, 2] and PREVIEW_MAX_PATHS == 30


@pytest.mark.parametrize("missing", ["RANGE_3D.txt", "COLLISON.txt"])
def test_missing_or_unreadable_files_raise(tmp_path, missing):
    d = _out(tmp_path, [20000.0] * 30)
    (d / missing).unlink()
    with pytest.raises(PreviewError):
        build_preview(d, _inp())


def test_garbage_range_file_raises(tmp_path):
    d = _out(tmp_path, [20000.0] * 30)
    (d / "RANGE_3D.txt").write_bytes(b"\xff\xfe\x00 nonsense")
    with pytest.raises(PreviewError):
        build_preview(d, _inp())


# ---- Runner.estimate() への組み込み（TRIM は差し替え） ----

def _runner(tmp_path, monkeypatch):
    monkeypatch.setattr(Runner, "_measure", lambda self, todo: self._speeds.update(
        {k: {"sec_per_ion": 0.02, "overhead_sec": 0.5, "best_conc": 1, "curve": {"1": 50.0}} for k in todo}))
    monkeypatch.setattr(scheduler, "ensure_runtime", lambda *a: tmp_path / "MSVBVM50.DLL")
    monkeypatch.setattr(scheduler, "prepare_worker", lambda srim, work, slot, runtime_dll=None: _wdir(tmp_path, slot))
    return Runner(tmp_path, tmp_path / "w", tmp_path / "o", 1, speeds_path=tmp_path / "speeds.json")


def _wdir(tmp_path, slot):
    w = tmp_path / "w" / f"w{slot:02d}"
    (w / "SRIM Outputs").mkdir(parents=True, exist_ok=True)
    return w


class _FakeRun:
    """TrimRun の代わり：起動すると COLLISON/RANGE_3D を置いて終了コード 0（ora 失敗は code で指定）。"""
    code = 0
    started: list = []

    def __init__(self, wdir, inp, job=None, no_draw=False, **kw):
        self.wdir, self.inp = wdir, inp

    def start(self):
        _FakeRun.started.append(self.inp)
        shutil.copy(FIX / "COLLISON.txt", self.wdir / "SRIM Outputs" / "COLLISON.txt")
        shutil.copy(FIX / "RANGE_3D.txt", self.wdir / "SRIM Outputs" / "RANGE_3D.txt")

    def poll(self):
        return _FakeRun.code

    def kill(self):
        pass

    def collect(self, dest):
        dest.mkdir(parents=True, exist_ok=True)
        for f in (self.wdir / "SRIM Outputs").glob("*.txt"):
            shutil.move(str(f), dest / f.name)


@pytest.fixture
def fake_run(monkeypatch):
    _FakeRun.code, _FakeRun.started = 0, []
    monkeypatch.setattr(scheduler, "TrimRun", _FakeRun)
    return _FakeRun


def _job(i="A", width=30000.0):
    return Job(i, i, _inp(width_A=width, seed=7, n=5000))


def test_estimate_runs_one_preview_per_job(tmp_path, monkeypatch, fake_run):
    r = _runner(tmp_path, monkeypatch)
    est = r.estimate([_job("A"), _job("B")])
    assert est == {"A": 0.02, "B": 0.02}                           # 試し撃ちの時間は速さに入れない
    assert set(r.previews) == {"A", "B"} and isinstance(r.previews["A"], Preview) and r.preview_errors == {}
    assert [(i.n_ions, i.disk[0], i.disk[4]) for i in fake_run.started] == [(30, 1, 1)] * 2
    assert (tmp_path / "w" / "_preview" / "A" / "RANGE_3D.txt").is_file()
    assert r.status()["state"] == "idle" and r.speeds[next(iter(r.speeds))]["sec_per_ion"] == 0.02


def test_preview_failure_does_not_fail_estimate(tmp_path, monkeypatch, fake_run):
    fake_run.code = 3
    r = _runner(tmp_path, monkeypatch)
    assert r.estimate([_job("A")]) == {"A": 0.02}
    assert r.previews == {} and "終了コード 3" in r.preview_errors["A"] and r.status()["state"] == "idle"


def test_preview_unreadable_output_is_recorded(tmp_path, monkeypatch, fake_run):
    monkeypatch.setattr(_FakeRun, "start", lambda self: None)       # 何も出力しない
    r = _runner(tmp_path, monkeypatch)
    r.estimate([_job("A")])
    assert r.previews == {} and r.preview_errors["A"]


def test_preview_cancel_ends_cancelled(tmp_path, monkeypatch, fake_run):
    r = _runner(tmp_path, monkeypatch)
    orig = _FakeRun.start

    def start(self):
        orig(self)
        r.cancel()
    monkeypatch.setattr(_FakeRun, "start", start)
    r.estimate([_job("A"), _job("B")])
    assert r.status()["state"] == "cancelled" and len(fake_run.started) == 1 and "B" not in r.previews


def test_preview_overwritten_and_stale_removed(tmp_path, monkeypatch, fake_run):
    r = _runner(tmp_path, monkeypatch)
    r.estimate([_job("A")])
    stale = tmp_path / "w" / "_preview" / "A" / "stale.txt"
    stale.write_text("x")
    r.estimate([_job("A")])
    assert not stale.exists() and "A" in r.previews
    fake_run.code = 1
    r.estimate([_job("A")])
    assert r.previews == {} and not (tmp_path / "w" / "_preview" / "A").exists()


def test_preview_dir_name_is_ascii_safe(tmp_path, monkeypatch, fake_run):
    r = _runner(tmp_path, monkeypatch)
    r.estimate([Job("実験/1", "x", _inp(seed=7, n=100))])
    dirs = [p.name for p in (tmp_path / "w" / "_preview").iterdir()]
    assert len(dirs) == 1 and dirs[0].isascii() and "/" not in dirs[0] and "実験/1" in r.previews


@pytest.mark.srim
def test_real_preview(srim_dir, tmp_path, trim_processes):
    before = trim_processes()
    r = Runner(srim_dir, tmp_path / "w", tmp_path / "o", 2, speeds_path=tmp_path / "speeds.json")
    try:
        r.estimate([_job("A", 30000.0)])
    finally:
        r.cancel()
        r.wait()
    pv = r.previews["A"]
    assert pv.ok and 1.5 < pv.max_stop_um < 3.0 and pv.paths and pv.n_ions == 30 and trim_processes() == before
    assert r.preview_errors == {}


def test_preview_input_forces_kp():
    assert preview_input(replace(_inp(), calc=2)).calc == 1 and preview_input(replace(_inp(), calc=3)).calc == 1


def test_unreadable_tdata_falls_back(tmp_path, monkeypatch):
    from srim_studio.core import preview
    tdata = "Total Backscattered Ions=  0 \nTotal Transmitted Ions  =  30 \n"
    d = _out(tmp_path, [20000.0] * 30, tdata=tdata)                 # ファイルはあるが、読むと失敗する
    orig = preview._read

    def read(path):
        if path.name == "TDATA.txt":
            raise PreviewError("TDATA.txt を読めません")
        return orig(path)
    monkeypatch.setattr(preview, "_read", read)
    pv = build_preview(d, _inp())
    assert pv.ok and pv.transmitted == 0


def test_nothing_accounted_for_is_not_ok(tmp_path):
    tdata = "Total Backscattered Ions=  0 \nTotal Transmitted Ions  =  0 \n"
    pv = build_preview(_out(tmp_path, [],tdata=tdata), _inp())
    assert not pv.ok and pv.max_stop_um is None and "確認できませんでした" in pv.verdict_ja


def test_unexpected_error_in_one_job_is_recorded(tmp_path, monkeypatch, fake_run):
    r = _runner(tmp_path, monkeypatch)
    orig = scheduler.build_preview

    def boom(d, inp):
        if d.name == "A":
            raise ValueError("x")
        return orig(d, inp)
    monkeypatch.setattr(scheduler, "build_preview", boom)
    r.estimate([_job("A"), _job("B")])
    assert "予期しない" in r.preview_errors["A"] and "B" in r.previews
