"""同じ workspace.json を旧い版（0.1.4 = main 6db73b6）も読む：新しい保存を旧い版が同じ意味で読めること。

- 出典の印は旧い版と同じ「手入力」・末尾「（母相 Fe の値を流用）」で保存する（この枝の途中の "manual"・" (host Fe value)" は
  読み込みで直す）。
- アプリの文は旧い欄（error・stopped_reason）に日本語の文、コードは新しい欄（error_msg・stopped_msg）。旧い版は新しい欄を
  読み飛ばし、新しい版は新しい欄を優先する。
旧い版の読み込みは、6db73b6 の srim_studio を一時フォルダに取り出し、別のプロセスで本物のコードを動かして確かめる。
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import zipfile
from dataclasses import asdict
from pathlib import Path

import pytest

from srim_studio.core.messages import msg, render
from srim_studio.core.sequence import SequenceQueue, new_run
from srim_studio.core.sources import split_trace
from srim_studio.core.workspace import BeamObj, CalcObj, Workspace, to_jobspec

ROOT = Path(__file__).resolve().parents[1]
OLD_COMMIT = "6db73b6"
ALLOY = "Al98.5Y1O0.5"
STOP_JA = "失敗したため、残りのバッチを止めました"
FAILED_JA = "失敗しました"
SOURCE_KEYS = ("density_source", "ed_source", "lattice_source", "surface_source")

# 旧い版のコードで読む（別プロセス。引数：workspace.json, 材料 id, 計算 id, 実行 id, 合金の化学式）
OLD_READER = r'''
import json, re, sys
from pathlib import Path
import srim_studio
from srim_studio.core.batch import JobSpec
from srim_studio.core.ed import load_db, recommend
from srim_studio.core.ed.recommend import TRACE_LABEL_RE
from srim_studio.core.elements import parse_formula
from srim_studio.core.materials import _source_label
from srim_studio.core.outputs import MANUAL_SOURCES
from srim_studio.core.references import label_index, resolve
from srim_studio.core.workspace import Workspace, _same_layers
path, mid, cid, rid, alloy = sys.argv[1:6]
ws = Workspace(Path(path))
out = {"pkg": srim_studio.__file__, "load": ws.load(), "exists": Path(path).exists()}
c, r = ws.calcs[cid], ws.runs[rid]
out["error"], out["stopped"] = c.error, r.stopped_reason
atoms = {a.symbol: a.ed_source for a in ws.materials[mid].layers[0].material.atoms}
out["atoms"] = atoms
out["al_manual"] = atoms["Al"] in MANUAL_SOURCES
out["o_trace"] = re.search(TRACE_LABEL_RE, atoms["O"]) is not None
recs, srcs = load_db(cache_path=Path("nonexistent"))
o = next(x for x in recommend(parse_formula(alloy), recs, srcs, "element_only") if x.element == "O").record
out["o_applied"] = atoms["O"] == _source_label(o, srcs)          # 旧い版の「適用中」の判定と同じ比べ方
out["o_ref"] = resolve(atoms["O"], label_index(recs, [], srcs), srcs)
out["same_layers"] = _same_layers(ws.materials[c.material_id], JobSpec.from_dict(c.snapshot).layers)
ws.save()                                                         # 旧い版が保存し直す（新しい欄は落ちる）
print(json.dumps(out, ensure_ascii=False))
'''


@pytest.fixture
def tb(qapp, tmp_path, monkeypatch):
    import conftest
    from tutorial_helpers import atom_tutorial
    b = conftest._build_backend(tmp_path, monkeypatch, atom_tutorial(), "")
    yield b
    b.run.shutdown(timeout=3)


def _atom(ws, mid, sym):
    return next(a for a in ws.materials[mid].layers[0].material.atoms if a.symbol == sym)


def _make_workspace(b) -> dict:
    """本物の操作で、手入力・流用・vol% の手入力の密度・失敗の文・止めた理由を含む作業を作って保存する。"""
    mid = b.create("material")
    assert b.setLayerFormula(mid, 0, ALLOY) == ""                 # O は母相 Al の値を流用
    assert b.setAtom(mid, 0, "Al", "e_d", 30) == ""                # Al は手入力
    vm = b.create("material")
    assert b.setLayerVolume(vm, 0, ["W", "WO3"], ["90", "10"], ["19.3", "7.16"]) == ""   # WO3 の密度は手入力
    ws = b.ws
    ws.beams["b1"] = BeamObj("b1", "He", None, 3000.0)
    c1, c2 = CalcObj("c1", mid, "b1", created_at="2026-12-16T10:00:00"), CalcObj("c2", mid, "b1")
    ws.calcs.update({"c1": c1, "c2": c2})
    c1.snapshot = asdict(to_jobspec(c1, ws, "x"))
    c1.state, c1.error = "failed", msg("run.failed")
    q = SequenceQueue([("c1", "g", "stop"), ("c2", "g", "continue")])
    q.mark("c1", "failed")                                         # 止めた理由はコード
    r = new_run("t", ["c1", "c2"])
    r.state, r.stopped_reason = "failed", q.stopped_reason
    ws.runs[r.id] = r
    assert b._save()
    return {"mid": mid, "vm": vm, "cid": "c1", "rid": r.id}


def _sources(obj, keys=SOURCE_KEYS):
    """dict・list の中の出典の欄の値をすべて。"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in keys and isinstance(v, str):
                yield v
            else:
                yield from _sources(v, keys)
    elif isinstance(obj, list):
        for v in obj:
            yield from _sources(v, keys)


def _assert_old_shape(data: dict, ids: dict) -> None:
    """旧い版がそのまま読める形：旧い欄は日本語の文字列、出典は旧い版の形だけ。"""
    c, r = data["calcs"][ids["cid"]], data["runs"][ids["rid"]]
    assert c["error"] == FAILED_JA and c["error_msg"] == {"code": "run.failed", "params": {}}
    assert r["stopped_reason"] == STOP_JA and r["stopped_msg"] == {"code": "seq.stopped_after_failure", "params": {}}
    assert all(isinstance(x.get("error"), (str, type(None))) for x in data["calcs"].values())
    assert all(isinstance(x.get("stopped_reason"), str) for x in data["runs"].values())
    srcs = list(_sources(data)) + list(_sources(data["ui"].get("volumePhases"), ("source",)))
    assert srcs and not [s for s in srcs if s.strip() == "manual" or " value)" in s], srcs
    atoms = {a["symbol"]: a["ed_source"] for a in data["materials"][ids["mid"]]["layers"][0]["material"]["atoms"]}
    assert atoms["Al"] == "手入力" and atoms["O"].endswith("（母相 Al の値を流用）")
    snap = {a["symbol"]: a["ed_source"] for a in data["calcs"][ids["cid"]]["snapshot"]["layers"][0]["material"]["atoms"]}
    assert snap == atoms
    rows = data["ui"]["volumePhases"][f"{ids['vm']}:0"]
    assert next(x for x in rows if x["formula"] == "WO3")["source"] == "手入力"


def _old_app(tmp_path: Path) -> Path:
    """6db73b6 の srim_studio（core だけ）を取り出す。git か版が無ければ飛ばす。"""
    try:
        z = subprocess.run(["git", "archive", "--format=zip", OLD_COMMIT, "srim_studio/__init__.py", "srim_studio/core"],
                           cwd=ROOT, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        pytest.skip("git が使えない")
    if z.returncode != 0:
        pytest.skip(f"{OLD_COMMIT} が無い")
    old = tmp_path / "old_app"
    zipfile.ZipFile(io.BytesIO(z.stdout)).extractall(old)
    return old


def _run_old(old: Path, tmp_path: Path, path: Path, ids: dict) -> dict:
    env = {**os.environ, "PYTHONPATH": str(old), "PYTHONIOENCODING": "utf-8",
           "LOCALAPPDATA": str(tmp_path / "old_local"), "APPDATA": str(tmp_path / "old_roaming")}
    env.pop("SRIM_STUDIO_SRIM_DIR", None)
    p = subprocess.run([sys.executable, "-P", "-c", OLD_READER, str(path), ids["mid"], ids["cid"], ids["rid"], ALLOY],
                       cwd=old, env=env, capture_output=True, timeout=300)
    assert p.returncode == 0, p.stderr.decode("utf-8", "replace")
    out = json.loads(p.stdout.decode("utf-8").strip().splitlines()[-1])
    assert Path(out["pkg"]).resolve().is_relative_to(old.resolve())      # 本当に旧い版のコードで読んだ
    return out


def _assert_old_reads(out: dict) -> None:
    assert out["load"] is None and out["exists"]                  # .bad- に退避しない
    assert out["error"] == FAILED_JA and out["stopped"] == STOP_JA
    assert out["atoms"]["Al"] == "手入力" and out["al_manual"]
    assert out["o_trace"] and out["o_applied"] and out["o_ref"]
    assert out["same_layers"]                                     # 実行した条件と今の材料を同じとみなす


def _reload(b, path: Path):
    from fakes import FakeRunner

    from srim_studio.app.backend import Backend
    ws = Workspace(path)
    assert ws.load() is None
    return Backend(ws, b._cfg, b._atomdata, runner_factory=FakeRunner)


def _calc_row(b, cid: str) -> dict:
    """部品棚の計算の行（画面に出る文）。棚はいまのタブのバッチだけなので、無ければタブに入れる。"""
    seq = b._seq.current()
    if seq is not None and cid not in seq:
        seq.place(cid)
    return next(r for r in b._rows("calc") if r["id"] == cid)


# ---- (a) 新しい保存を旧い版が読む ----

def test_new_save_has_old_app_shape(tb):
    ids = _make_workspace(tb)
    _assert_old_shape(json.loads(tb.ws.path.read_text(encoding="utf-8")), ids)


def test_old_app_reads_new_save(tb, tmp_path):
    ids = _make_workspace(tb)
    old = _old_app(tmp_path)
    out = _run_old(old, tmp_path, tb.ws.path, ids)
    _assert_old_reads(out)
    # 旧い版が保存し直したあと（新しい欄が無い）も、新しい版は旧い欄の文で同じ表示
    data = json.loads(tb.ws.path.read_text(encoding="utf-8"))
    assert "error_msg" not in data["calcs"][ids["cid"]] and "stopped_msg" not in data["runs"][ids["rid"]]
    b2 = _reload(tb, tb.ws.path)
    try:
        assert render(b2.ws.calcs[ids["cid"]].error) == FAILED_JA
        assert render(b2.ws.runs[ids["rid"]].stopped_reason) == STOP_JA
    finally:
        b2.run.shutdown(timeout=3)


# ---- (b) 新しい版が自分の保存を同じに読む ----

def test_new_app_round_trip(tb):
    from srim_studio.core.ed import load_db
    from srim_studio.core.references import label_index, resolve
    ids = _make_workspace(tb)
    mid = ids["mid"]
    before = {a.symbol: (a.e_d, a.ed_source) for a in tb.ws.materials[mid].layers[0].material.atoms}
    top = tb.edCandidates(mid, 0, "O", "", "citations")[0]
    b2 = _reload(tb, tb.ws.path)
    try:
        ws = b2.ws
        assert {a.symbol: (a.e_d, a.ed_source) for a in ws.materials[mid].layers[0].material.atoms} == before
        top2 = b2.edCandidates(mid, 0, "O", "", "citations")[0]
        assert top2["applied"] and top2["id"] == top["id"] and top2["citation"] == top["citation"]
        recs, srcs = load_db(cache_path=Path("nonexistent"))
        o = _atom(ws, mid, "O").ed_source
        assert resolve(o, label_index(recs, [], srcs), srcs) is not None
        assert ws.calcs[ids["cid"]].state == "failed" and ws.calcs[ids["cid"]].error == msg("run.failed")
        assert ws.runs[ids["rid"]].stopped_reason == msg("seq.stopped_after_failure")
        row = _calc_row(b2, ids["cid"])
        assert row["subtrailing"] == FAILED_JA and row["stateCode"] == "failed"
        assert b2.sourceDisplay(_atom(ws, mid, "Al").ed_source) == "手入力"
        assert b2.phaseDensity("WO3")["source"] == "手入力"
    finally:
        b2.run.shutdown(timeout=3)


# ---- (c) この枝の途中の形で保存したファイルも読める（読み込みで直り、次の保存は旧い版の形） ----

def _to_interim(data: dict, ids: dict) -> None:
    def walk(obj, keys):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in keys and isinstance(v, str):
                    body, host = split_trace(v)
                    obj[k] = "manual" if v == "手入力" else (f"{body} (host {host} value)" if host else v)
                else:
                    walk(v, keys)
        elif isinstance(obj, list):
            for v in obj:
                walk(v, keys)
    walk(data["materials"], SOURCE_KEYS)
    walk(data["calcs"], SOURCE_KEYS)
    walk(data["ui"]["volumePhases"], ("source",))
    c, r = data["calcs"][ids["cid"]], data["runs"][ids["rid"]]
    c["error"], r["stopped_reason"] = c.pop("error_msg"), r.pop("stopped_msg")   # dict を旧い欄に


def test_interim_file_loads_and_resaves_in_old_shape(tb, tmp_path):
    ids = _make_workspace(tb)
    path = tb.ws.path
    data = json.loads(path.read_text(encoding="utf-8"))
    _to_interim(data, ids)
    assert "manual" in json.dumps(data["materials"]) and " (host Al value)" in json.dumps(data["materials"])
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    b2 = _reload(tb, path)
    try:
        ws = b2.ws
        assert _atom(ws, ids["mid"], "Al").ed_source == "手入力"
        assert _atom(ws, ids["mid"], "O").ed_source.endswith("（母相 Al の値を流用）")
        assert ws.calcs[ids["cid"]].error == msg("run.failed")
        assert ws.runs[ids["rid"]].stopped_reason == msg("seq.stopped_after_failure")
        assert b2.edCandidates(ids["mid"], 0, "O", "", "citations")[0]["applied"]
        assert _calc_row(b2, ids["cid"])["subtrailing"] == FAILED_JA
        assert b2._save()
    finally:
        b2.run.shutdown(timeout=3)
    _assert_old_shape(json.loads(path.read_text(encoding="utf-8")), ids)
    old = _old_app(tmp_path)
    _assert_old_reads(_run_old(old, tmp_path, path, ids))
