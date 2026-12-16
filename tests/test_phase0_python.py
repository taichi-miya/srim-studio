"""段 0（Task 9）：Python に残っていた日本語の判定を、コードと別のデータ項目に置き換えた。"""
import json

from test_app_analysis import a, backend_with_result  # noqa: F401  fixtures
from test_app_sequence import make  # noqa: F401

from srim_studio.core.ed.srim_usage import load_srim_usage, paper_values_body, paper_values_text
from srim_studio.core.library import LibraryContext, load_library, resolve_all
from srim_studio.core.sequence import Sequence, new_sequence
from srim_studio.core.workspace import (MIGRATED_TITLES, CalcObj, Workspace, migrate_sequences)


def test_new_sequence_numbers_without_title_parsing(backend_fake):
    s = backend_fake.seq
    ids = [s.currentId]
    ids.append(s.newSequence())
    ws = backend_fake.ws
    assert ws.sequences[ids[1]].title == "新しいシーケンス 2"
    for i in ids:
        ws.sequences[i].title = "xyz"                 # 題を書き換えても番号は数え直さない
    ids.append(s.newSequence())
    assert ws.sequences[ids[2]].title == "新しいシーケンス 3" and ws.ui["seq_counter"] == 3


def test_new_sequence_counter_from_legacy_titles(backend_fake):
    b = backend_fake
    b.ws.ui.pop("seq_counter", None)                   # 旧いファイル：数えは既存の題から
    n = len(b.ws.sequences)
    sid = b.seq.newSequence()
    assert b.ws.ui["seq_counter"] == n + 1
    assert b.ws.sequences[sid].title == f"新しいシーケンス {n + 1}"


def test_migrated_title_legacy(tmp_path):
    ws = Workspace(tmp_path / "w.json")
    ws.seed()
    mid, bid = next(iter(ws.materials)), next(iter(ws.beams))
    old = new_sequence(MIGRATED_TITLES[0])             # 旧い題・tag なし
    ws.sequences[old.id] = old
    ws.calcs["d1"] = CalcObj("d1", mid, bid, created_at="2026-12-10T10:00:00")
    ws.save()
    d = json.loads((tmp_path / "w.json").read_text(encoding="utf-8"))
    d["sequences"][old.id].pop("tag")
    (tmp_path / "w.json").write_text(json.dumps(d), encoding="utf-8")
    ws2 = Workspace(tmp_path / "w.json")
    assert ws2.load() is None and ws2.sequences[old.id].tag == ""
    assert migrate_sequences(ws2)
    assert list(ws2.sequences) == [old.id] and ws2.sequences[old.id].order() == ["d1"]


def test_migrated_tag_survives_rename(tmp_path):
    ws = Workspace(tmp_path / "w.json")
    ws.seed()
    mid, bid = next(iter(ws.materials)), next(iter(ws.beams))
    ws.calcs["d1"] = CalcObj("d1", mid, bid, created_at="2026-12-10T10:00:00")
    migrate_sequences(ws)
    (s,) = ws.sequences.values()
    assert s.tag == "migrated"
    assert Sequence.from_dict(s.to_dict()).tag == "migrated"
    s.title = "名前を変えた"
    ws.calcs["d2"] = CalcObj("d2", mid, bid, created_at="2026-12-10T11:00:00")
    migrate_sequences(ws)
    assert len(ws.sequences) == 1 and s.order() == ["d1", "d2"]


def test_needs_input_is_code():
    cats, entries = load_library()
    ctx = LibraryContext.bundled()
    res = {r["id"]: r for r in resolve_all(entries, ctx, cats)}
    assert res["sic-sic"]["density"]["status"] == "needs_input"
    assert res["sic-sic"]["status"] == "needs_input"


def test_library_title_subtitle_are_data():
    cats, entries = load_library()
    res = {r["id"]: r for r in resolve_all(entries, LibraryContext.bundled(), cats)}
    assert (res["sio2-quartz"]["title"], res["sio2-quartz"]["subtitle"]) == ("SiO2", "α-石英")
    assert res["sio2-quartz"]["name"] == "SiO2（α-石英）"


def test_dpa_ratio_infinite_flag(a):  # noqa: F811
    assert a.pillar["dpaRatioInfinite"] is True and a.pillar["dpaRatio"] is None


def test_paper_values_body_has_no_prefix():
    usages = load_srim_usage()
    u = next(x for x in usages if x.ed_eV)
    body = paper_values_body(u)
    assert not body.startswith("論文にある値") and paper_values_text(u) == "論文にある値: " + body


def test_srim_usage_composition_kind():
    usages = {u.id: u for u in load_srim_usage()}
    assert usages["usage.miyagishi2025.mullite-layer.si5100kev"].composition_kind == "nominal"
    assert any(u.composition_kind == "" for u in usages.values())
    nominal = [u for u in usages.values() if u.composition_kind == "nominal"]
    assert all(u.status["composition"].startswith("公称組成") for u in nominal)
    assert "組成は公称組成で、論文に記載なし" in paper_values_body(usages["usage.miyagishi2025.mullite-layer.si5100kev"])
