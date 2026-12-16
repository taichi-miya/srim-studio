"""保存される決まり文句（手入力・母相の流用）の印。

保存の形（印）：手入力は「手入力」、微量元素の流用は出典の末尾「（母相 Fe の値を流用）」。旧い版 0.1.4 と同じ文字列なので、
同じ workspace.json を旧い版で開いても同じ意味になる（印は画面にそのまま出さず、表示は display_ja を通す）。
この枝の途中の形："manual"、末尾 " (host Fe value)"。読めて、読み込みで保存の形に直る。どちらの形でも、出典 id・
「適用中」の候補・画面の表示・methods.txt の英文が同じになることを確かめる。
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from srim_studio.core.ed import load_db, recommend
from srim_studio.core.elements import parse_formula
from srim_studio.core.materials import _source_label
from srim_studio.core.outputs import ed_text
from srim_studio.core.references import collect, label_index, references_txt, resolve
from srim_studio.core.sources import (INTERIM_MANUAL, LEGACY_MANUAL, MANUAL_SOURCE, canonical, is_manual, same_source,
                                      split_trace, stored_form, trace_suffix)
from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput

NO_CACHE = Path("nonexistent")
F82H = "Fe89.95Cr8.51W0.607C0.42V0.209Si0.16Mn0.102N0.024Ni0.019Ta0.006"
LEGACY = "Konobeyev 2017 Table 4（母相 Fe の値を流用）"   # 保存の形（旧い版と同じ）
NEW = "Konobeyev 2017 Table 4 (host Fe value)"           # この枝の途中の形（読むだけ）
NOW_DT = datetime(2026, 12, 16, 10, 0)


@pytest.fixture(scope="module")
def db():
    return load_db(cache_path=NO_CACHE)


# ---- core/sources.py ----

def test_legacy_manual_source():
    assert is_manual("手入力") and is_manual("manual") and is_manual("")
    assert MANUAL_SOURCE == "手入力" and LEGACY_MANUAL == {"手入力"} and INTERIM_MANUAL == "manual"
    assert not is_manual("Konobeyev 2017 Table 4") and not is_manual("manual/unknown")


def test_legacy_trace_suffix():
    assert split_trace("Konobeyev 2017 Table 4（母相 Fe の値を流用）") == ("Konobeyev 2017 Table 4", "Fe")
    assert split_trace("Konobeyev 2017 Table 4 (host Fe value)") == ("Konobeyev 2017 Table 4", "Fe")
    assert split_trace("Konobeyev 2017 Table 4") == ("Konobeyev 2017 Table 4", None)
    assert trace_suffix("Al") == "（母相 Al の値を流用）"


def test_canonical_and_same_source():
    assert canonical(LEGACY) == canonical(NEW) == LEGACY
    assert canonical("手入力") == canonical("manual") == "手入力"
    assert canonical("") == ""                         # 出典なしは手入力と別（画面は「出典なし」）
    assert same_source(LEGACY, NEW) and same_source("手入力", "manual")
    assert not same_source("", "manual") and not same_source(LEGACY, "Konobeyev 2017 Table 4")
    assert not same_source(LEGACY, "Konobeyev 2017 Table 4 (host Cr value)")


def test_trace_label_uses_stored_token(db):
    recs, srcs = db
    d = next(r for r in recommend(parse_formula(F82H), recs, srcs, "element_only") if r.element == "N").record
    label = _source_label(d, srcs)
    assert label == "Konobeyev 2017 Table 4（母相 Fe の値を流用）" and "host" not in label


def test_stored_form_fixes_interim_forms_only():
    assert stored_form("manual") == "手入力" and stored_form(NEW) == LEGACY
    for s in ("手入力", LEGACY, "", None, "Zinkle 1997 Table 3", "manual/unknown"):
        assert stored_form(s) == s


# ---- 引用リスト（references.py）----

def _inp(*ed_sources: str) -> TrimInput:
    atoms = [TargetAtom("Fe", 26, 55.85, 0.99, 40.0, 1.2, 4.34, ed_source="Konobeyev 2017 Table 4")]
    atoms += [TargetAtom("N", 7, 14.0, 0.01, 40.0, 1.2, 4.9, ed_source=s) for s in ed_sources]
    return TrimInput(Beam("He", 2, 4.0, 3000.0), [Layer("F82H", 10000.0, 7.87, atoms)], 100)


def test_references_resolve_both_trace_forms(db):
    recs, srcs = db
    idx = label_index(recs, [], srcs)
    assert resolve(LEGACY, idx, srcs) == resolve(NEW, idx, srcs) == "konobeyev2017"
    old, new = collect(_inp(LEGACY), recs, [], srcs), collect(_inp(NEW), recs, [], srcs)
    assert references_txt(old) == references_txt(new)
    assert "E_d: N（F82H）（母相 Fe の値を流用）" in references_txt(new)    # 日本語の一覧の書き方は変えない
    assert not old.unresolved and not new.unresolved


def test_references_skip_manual_both_forms(db):
    recs, srcs = db
    for s in ("手入力", "manual"):
        refs = collect(_inp(s), recs, [], srcs)
        assert not refs.unresolved and all("N（" not in u for e in refs.entries for u in e.uses)


# ---- methods.txt（英文は変えない）----

def test_methods_text_same_for_both_forms():
    assert ed_text(_inp(LEGACY)) == ed_text(_inp(NEW))
    assert "Konobeyev 2017 Table 4_ Fe for N" in ed_text(_inp(NEW))      # 旧い形のときの英文そのまま（3 冊目で直す）
    assert ed_text(_inp("手入力")) == ed_text(_inp("manual"))
    assert "were set by the user" in ed_text(_inp("manual"))


# ---- 画面（Backend）----

def _atom(b, mid, sym):
    return next(a for a in b.ws.materials[mid].layers[0].material.atoms if a.symbol == sym)


def _atom_info(b, mid, sym):
    b._set_selection("material", [mid])
    b._sync_selection()
    return next(a for a in b.inspector["layers"][0]["atoms"] if a["symbol"] == sym)


def test_new_manual_saved_as_token(backend):
    mid = backend.create("material")
    assert backend.setLayerFormula(mid, 0, "Al2O3") == ""
    assert backend.setAtom(mid, 0, "O", "e_d", 48) == ""
    assert _atom(backend, mid, "O").ed_source == MANUAL_SOURCE == "手入力"   # 旧い版も読める印
    info = _atom_info(backend, mid, "O")
    assert info["source"] == "手入力" and info["tierLabel"] == "手入力"      # 日本語の画面は前と同じ


def test_empty_source_is_not_shown_as_manual(backend):
    mid = backend.create("material")
    assert backend.setLayerFormula(mid, 0, "Al2O3") == ""
    o = _atom(backend, mid, "O")
    o.e_d, o.ed_source = 48.0, ""
    info = _atom_info(backend, mid, "O")
    assert info["source"] == "" and info["tierLabel"] == "選んだ値"
    assert backend.sourceDisplay("") == "" and backend.sourceDisplay("manual") == "手入力"


def test_new_manual_density_saved_as_token(tb):
    """vol% の欄で文献に無い相の密度を手で入れると、相の密度の出典は手入力の印（画面は「手入力」）。"""
    m = tb.create("material")
    assert tb.setLayerVolume(m, 0, ["W", "WO3"], ["90", "10"], ["19.3", "7.16"]) == ""
    rows = tb.ws.ui["volumePhases"][f"{m}:0"]
    assert next(r for r in rows if r["formula"] == "WO3")["source"] == MANUAL_SOURCE
    d = tb.phaseDensity("WO3")
    assert d["source"] == MANUAL_SOURCE and tb.sourceDisplay(d["source"]) == "手入力"


def test_old_volume_rows_with_manual_still_read(tb):
    m = tb.create("material")
    assert tb.setLayerVolume(m, 0, ["W", "WO3"], ["90", "10"], ["19.3", "7.16"]) == ""
    for r in tb.ws.ui["volumePhases"][f"{m}:0"]:
        if r["formula"] == "WO3":
            r["source"] = "手入力"                               # 旧い版で保存した行
    seed = tb.volumeSeed(m, 0)
    assert tb.sourceDisplay(next(r for r in seed if r["formula"] == "WO3")["source"]) == "手入力"


def test_volume_mix_qml_writes_code():
    """QML の行は画面の中だけ（保存しない。VolumeMix.qml 冒頭）。途中の形 "manual" でも表示は sourceDisplay で「手入力」。"""
    qml = (Path(__file__).parents[1] / "srim_studio" / "qml" / "views" / "VolumeMix.qml").read_text(encoding="utf-8")
    assert '"source": "manual"' in qml and '"手入力"' not in qml
    assert "backend.sourceDisplay(" in qml


def test_borrowed_value_saved_as_token_and_shown_in_japanese(backend):
    mid = backend.create("material")
    assert backend.setLayerFormula(mid, 0, "Al98.5Y1O0.5") == ""
    o = _atom(backend, mid, "O")
    assert o.ed_source.endswith("（母相 Al の値を流用）")
    info = _atom_info(backend, mid, "O")
    assert info["source"].endswith("（母相 Al の値を流用）")
    top = backend.edCandidates(mid, 0, "O", "", "citations")[0]
    assert top["applied"] and top["citation"].endswith("（母相 Al の値を流用）")
    assert "host" not in top["citationLine"]


def test_interim_trace_form_is_still_applied(backend):
    """途中の形（" (host Al value)"）で保存された値も、同じ候補が「適用中」になり、表示は同じ日本語。"""
    mid = backend.create("material")
    assert backend.setLayerFormula(mid, 0, "Al98.5Y1O0.5") == ""
    o = _atom(backend, mid, "O")
    body, host = split_trace(o.ed_source)
    o.ed_source = f"{body}{' (host ' + host + ' value)'}"
    top = backend.edCandidates(mid, 0, "O", "", "citations")[0]
    assert top["id"].startswith("trace.O.from.") and top["applied"]
    assert _atom_info(backend, mid, "O")["source"] == f"{body}（母相 {host} の値を流用）"


def test_old_workspace_with_manual_loads(backend, tmp_path):
    """「手入力」と旧い流用の形を含む旧い workspace.json を読むと、画面の出典は前と同じ。"""
    from fakes import FakeRunner

    from srim_studio.app.backend import Backend
    from srim_studio.core.workspace import Workspace
    mid = backend.create("material")
    assert backend.setLayerFormula(mid, 0, "Al98.5Y1O0.5") == ""
    trace_body, host = split_trace(_atom(backend, mid, "O").ed_source)
    assert backend._save()
    path = backend.ws.path
    data = json.loads(path.read_text(encoding="utf-8"))
    for a in data["materials"][mid]["layers"][0]["material"]["atoms"]:
        if a["symbol"] == "Al":
            a["e_d"], a["ed_source"] = 1.0, "手入力"
        if a["symbol"] == "O":
            a["ed_source"] = f"{trace_body}（母相 {host} の値を流用）"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    ws = Workspace(path)
    assert ws.load() is None
    b2 = Backend(ws, backend._cfg, backend._atomdata, runner_factory=FakeRunner)
    try:
        assert _atom(b2, mid, "Al").ed_source == "手入力"                   # 読み込みで書き換えない
        al = _atom_info(b2, mid, "Al")
        assert al["source"] == "手入力" and al["tierLabel"] == "手入力"
        assert _atom_info(b2, mid, "O")["source"].endswith(f"（母相 {host} の値を流用）")
        assert b2.edCandidates(mid, 0, "O", "", "citations")[0]["applied"]
    finally:
        b2.run.shutdown(timeout=3)


@pytest.fixture
def tb(qapp, tmp_path, monkeypatch):
    import conftest
    from tutorial_helpers import atom_tutorial
    b = conftest._build_backend(tmp_path, monkeypatch, atom_tutorial(), "")
    yield b
    b.run.shutdown(timeout=3)


# ---- 実行した条件（snapshot・recipe.json）との「同じ材料か」 ----

def test_old_snapshot_with_legacy_phrases_is_same_material(tmp_path):
    """旧い版で実行した計算の条件（「手入力」・旧い流用の形）と、新しい形で入れ直した今の材料は同じ材料とみなす。"""
    from dataclasses import asdict

    from srim_studio.core.workspace import BeamObj, CalcObj, MaterialObj, Workspace, duplicate_calc, to_jobspec
    ws = Workspace(tmp_path / "w.json")
    ws.seed()
    sio2 = next(m for m in ws.materials.values() if m.name == "SiO2")
    ws.materials = {"m1": MaterialObj("m1", "SiO2", sio2.layers)}
    ws.beams = {"b1": BeamObj("b1", "Si", None, 3000.0)}
    cid = "c1"
    ws.calcs = {cid: CalcObj(cid, "m1", "b1", created_at="2026-12-08T10:00:00")}
    c = ws.calcs[cid]
    mat = ws.materials[c.material_id].layers[0].material
    mat.atoms[0].ed_source = "manual"
    mat.atoms[-1].ed_source = NEW
    c.state = "done"
    c.snapshot = asdict(to_jobspec(c, ws, "x"))
    atoms = c.snapshot["layers"][0]["material"]["atoms"]
    atoms[0]["ed_source"], atoms[-1]["ed_source"] = "手入力", LEGACY
    d = duplicate_calc(ws, cid, NOW_DT)
    assert d.material_id == c.material_id                   # 新しい材料「（… の条件）」を作らない
    atoms[0]["ed_source"] = "Konobeyev 2017 Table 4"        # 本当に違う出典なら別の材料
    assert duplicate_calc(ws, cid, NOW_DT).material_id != c.material_id


def test_material_inspector_shows_both_forms_in_japanese(backend):
    mid = backend.create("material")
    assert backend.setLayerFormula(mid, 0, "Al98.5Y1O0.5") == ""
    body, host = split_trace(_atom(backend, mid, "O").ed_source)
    ly = backend.ws.materials[mid].layers[0]
    for form in (f"{body}{trace_suffix(host)}", f"{body}（母相 {host} の値を流用）", "manual", "手入力"):
        _atom(backend, mid, "O").ed_source = form
        _atom(backend, mid, "Al").ed_source = form if is_manual(form) else _atom(backend, mid, "Al").ed_source
        ly.material.density_source = form
        info = backend._layer_info(mid, 0, ly)
        want = "手入力" if is_manual(form) else f"{body}（母相 {host} の値を流用）"
        assert next(a for a in info["atoms"] if a["symbol"] == "O")["source"] == want
        assert info["densitySource"] == want


def test_result_inspector_ed_source_display(backend):
    from types import SimpleNamespace
    atoms = [TargetAtom("N", 7, 14.0, 0.01, 40.0, 1.2, 4.9, ed_source=s) for s in (LEGACY, NEW, "手入力", "manual")]
    inp = TrimInput(Beam("He", 2, 4.0, 3000.0), [Layer("F82H", 10000.0, 7.87, atoms)], 100)
    r = SimpleNamespace(id="r1", title="t", created_at="", n_ions=100, summary={}, path=Path("."), methods="",
                        inp=inp, spec=None)
    backend._results["r1"] = r
    backend._result_details = lambda r: {}
    ed = backend._result_inspector("r1")["ed"]
    assert [e["source"] for e in ed] == [LEGACY, "手入力"]     # 旧い形・新しい形は同じ 1 行（日本語の画面は旧い形と同じ）


# ---- 人が読む出力ファイル（ed_sources.txt・references.txt の特定できなかった値）は日本語のまま ----

def test_display_ja_is_shared_with_app():
    from srim_studio.app.sourcetext import source_display
    from srim_studio.core.sources import display_ja
    for s in ("", "manual", "手入力", LEGACY, NEW, "Zinkle 1997 Table 3"):
        assert source_display(s) == display_ja(s)
    assert display_ja(NEW) == display_ja(LEGACY) == LEGACY and display_ja("manual") == "手入力"


def test_ed_sources_txt_same_for_both_forms():
    from srim_studio.core.outputs import ed_sources_text
    old, new = ed_sources_text(_inp(LEGACY, "手入力")), ed_sources_text(_inp(NEW, "manual"))
    assert old == new
    assert "\tKonobeyev 2017 Table 4（母相 Fe の値を流用）\n" in new and new.rstrip().endswith("\t手入力")
    assert ed_sources_text(_inp("")).rstrip().endswith("\tmanual/unknown")     # 出典なしは前と同じ


def test_references_unresolved_list_same_for_both_forms():
    """一覧から特定できなかった値（出典の表が空）も、旧い形・新しい形で同じ日本語になる。"""
    old, new = collect(_inp(LEGACY), [], [], {}), collect(_inp(NEW), [], [], {})
    assert old.unresolved and new.unresolved
    assert references_txt(old) == references_txt(new)
    assert "- E_d: N（F82H）（母相 Fe の値を流用）: Konobeyev 2017 Table 4（母相 Fe の値を流用）" in references_txt(new)
