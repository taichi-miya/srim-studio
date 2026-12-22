"""保存されるアプリの文：コード＋パラメータで保存し、旧い日本語の文字列もそのまま読む。"""
from srim_studio import i18n
from srim_studio.core.messages import msg, render
from srim_studio.core.sequence import RunRecord, SequenceQueue
from srim_studio.core.workspace import CalcObj, _calc_from
from dataclasses import asdict
import json

STOP_JA = "失敗したため、残りのバッチを止めました"


def test_render_legacy_text_passes_through():
    assert render(STOP_JA) == STOP_JA
    assert render(None) == "" and render("") == ""


def test_render_code():
    assert render(msg("seq.stopped_after_failure")) == STOP_JA
    for key, ja in i18n.catalog("ja").items():
        if key.startswith("saved."):
            assert render(msg(key[len("saved."):])) == ja


def test_render_unknown_code_and_params():
    assert render({"code": "x.unknown", "params": {}}) == "x.unknown"
    assert render({"code": "run.failed"}) == "失敗しました"


def _failed_queue():
    q = SequenceQueue([("a", "g", "stop"), ("b", "g", "continue")])
    q.mark("a", "failed")
    return q


def test_stopped_reason_saved_as_code():
    q = _failed_queue()
    assert q.stopped_reason == {"code": "seq.stopped_after_failure", "params": {}}
    r = RunRecord("r1", "t", "2026-01-01T00:00:00", ["a", "b"], stopped_reason=q.stopped_reason)
    back = RunRecord.from_dict(json.loads(json.dumps(r.to_dict())))
    assert back.stopped_reason == {"code": "seq.stopped_after_failure", "params": {}}
    assert render(back.stopped_reason) == STOP_JA


def test_legacy_stopped_reason_text():
    d = {"id": "r1", "title": "t", "started_at": "", "batch_ids": [], "stopped_reason": STOP_JA}
    r = RunRecord.from_dict(d)
    assert r.stopped_reason == STOP_JA and render(r.stopped_reason) == STOP_JA
    assert RunRecord.from_dict({"id": "r2"}).stopped_reason == ""


def test_calc_error_code_round_trip():
    base = {"id": "c1", "material_id": "m", "beam_id": "b"}
    for err in (msg("run.failed"), "TRIM がエラーを出しました：x", None):
        c = _calc_from({**base, "error": err})
        d = json.loads(json.dumps(asdict(c)))
        assert _calc_from(d).error == err
    assert render(_calc_from({**base, "error": msg("run.failed")}).error) == "失敗しました"
