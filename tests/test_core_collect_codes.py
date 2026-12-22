"""Runner._collect・_dialog_value（SRIM なしで動く実物）、messages の落ちない表示、保存コードの固定。"""
import json
from pathlib import Path

import pytest

from srim_studio import i18n
from srim_studio.core.messages import CodedError, coded, msg, render, to_saved
from srim_studio.core.scheduler import Runner, _dialog_value


class _Run:
    """collect() が成功する偽の TrimRun。error_detail / error_text は本物の TrimRun と同じ名前。"""
    error_detail = None
    error_text = None

    def __init__(self, vacancy: bool = True, **kw):
        self._vacancy = vacancy
        self.__dict__.update(kw)

    def collect(self, dest: Path) -> None:
        dest.mkdir(parents=True, exist_ok=True)
        if self._vacancy:
            (dest / "VACANCY.txt").write_text("x", encoding="utf-8")


def test_collect_nonzero_exit_without_dialog_is_coded(tmp_path):
    v = Runner._collect(_Run(), tmp_path / "out", 3)
    assert v == {"code": "run.trim_exit", "params": {"code": 3}}
    old, new = to_saved(v)
    assert old == "TRIM が異常終了しました（終了コード 3）"      # 0.1.4 の _exit_reason(run, 3, "TRIM が異常終了しました") と同じ文
    assert new == v


def test_collect_nonzero_exit_follows_language_but_old_field_stays_japanese(tmp_path, en):
    v = Runner._collect(_Run(), tmp_path / "out", 3)
    assert render(v) == "TRIM terminated abnormally (exit code 3)"
    assert to_saved(v)[0] == "TRIM が異常終了しました（終了コード 3）"


def test_collect_nonzero_exit_with_dialog_detail_is_trim_error(tmp_path):
    v = Runner._collect(_Run(error_detail="Run-time error '62'"), tmp_path / "out", 1)
    assert v == {"code": "run.trim_error", "params": {"detail": "Run-time error '62'"}}
    assert to_saved(v)[0] == "TRIM がエラーを出しました：Run-time error '62'"       # 0.1.4 の error_text と同じ


def test_collect_zero_exit_ok_and_missing_vacancy(tmp_path):
    assert Runner._collect(_Run(), tmp_path / "a", 0) is None
    assert Runner._collect(_Run(vacancy=False), tmp_path / "b", 0) == {"code": "run.vacancy_missing", "params": {}}


def test_collect_oserror_is_coded(tmp_path):
    class Bad(_Run):
        def collect(self, dest):
            raise OSError("disk full")
    v = Runner._collect(Bad(), tmp_path / "o", 0)
    assert v["code"] == "run.collect_failed" and to_saved(v)[0] == "出力を集められませんでした（disk full）"


def test_dialog_value_cases():
    assert _dialog_value(_Run()) is None
    assert _dialog_value(_Run(error_detail="X")) == {"code": "run.trim_error", "params": {"detail": "X"}}
    assert _dialog_value(_Run(error_text="旧い文")) == "旧い文"       # error_detail の無い偽の run は文のまま
    assert _dialog_value(_Run(error_detail="X", error_text="Y")) == {"code": "run.trim_error", "params": {"detail": "X"}}


def test_params_named_code_do_not_collide():
    assert msg("run.trim_exit", code=3)["params"] == {"code": 3}
    assert coded("run.trim_error", detail="d").coded["params"] == {"detail": "d"}
    assert CodedError("run.trim_exit", code=3).msg["params"] == {"code": 3}


def test_render_plural_without_n_does_not_raise(en):
    v = {"code": "calc.err.deg_beam", "params": {}}
    assert render(v)
    i18n.set_language("ja")
    assert render(v)


def test_tn_in_rejects_n_param():
    with pytest.raises(TypeError):
        i18n.tn_in("ja", "run.exit_code", 1, n=2)


def test_coded_error_normalises_params_for_json(tmp_path):
    e = CodedError("run.collect_failed", error=tmp_path / "x")
    json.dumps(e.msg)                                                         # Path のままだと落ちる
    assert e.msg["params"]["error"] == str(tmp_path / "x")
    inner = coded("run.trim_error", detail="d")
    assert CodedError("run.chunk_failed", index=1, reason=inner).msg["params"]["reason"] == inner.coded


def test_estimate_cancelled_saved_as_code_old_field_japanese(en):
    v = msg("seq.estimate_cancelled")
    assert to_saved(v) == ("見積もりを中止しました", v)
    assert render(v) == "Estimate cancelled"


# 保存データのコード：改名しない（旧データを今の版が読めなくなる）。saved.* でない辞書キーそのものが保存される。
PERSISTED_PLAIN_KEYS = [
    "calc.err.busy_run", "calc.err.conditions", "calc.err.deg_beam",
    "calc.err.deg_busy", "calc.err.est_busy", "calc.err.missing",
    "calc.err.no_est_running", "calc.err.no_workdir", "calc.err.none_runnable",
    "calc.err.none_selected", "calc.err.run_start", "calc.err.srim_not_set",
    "cand.lib.missing_composition", "cand.lib.missing_density", "cand.lib.missing_ed",
    "cand.reason.agree", "cand.reason.checked", "cand.reason.derived",
    "cand.reason.far_temp", "cand.reason.needs_check", "cand.reason.override",
    "cand.reason.srim_default", "cand.reason.via_citation", "cand.reason.wrong",
    "cand.trace.grade_reason", "cand.usage.input_reason", "degrader.ed.kind.foil",
    "degrader.ed.kind.open", "degrader.ed.kind.shield", "degrader.err.atomdata",
    "degrader.err.calc_missing", "degrader.err.no_degrader_on_beam", "degrader.err.no_folders",
    "degrader.err.not_found", "degrader.err.not_runnable", "degrader.err.other_running",
    "degrader.err.percent", "degrader.err.start_failed", "degrader.judge.boundary_mixed",
    "degrader.judge.depth_mismatch", "degrader.judge.entry", "degrader.judge.foil_no_material",
    "degrader.judge.foil_thickness", "degrader.judge.fraction_total", "degrader.judge.fraction_zero",
    "degrader.judge.job_failed", "degrader.judge.kind_unknown", "degrader.judge.material_incomplete",
    "degrader.judge.mode_unknown", "degrader.judge.name.shield", "degrader.judge.name_empty",
    "degrader.judge.no_entries", "degrader.judge.not_finished", "degrader.judge.rounding",
    "degrader.judge.shield_only", "degrader.judge.shield_thickness", "degrader.judge.shield_unchecked",
    "degrader.judge.slot_bad_entry", "degrader.judge.slot_map_count", "degrader.judge.slots_min",
    "degrader.judge.slots_unassigned", "degrader.judge.unaligned", "degrader.judge.unused",
    "degrader.judge.window", "degrader.judge.zero_slots", "material.err.no_atomdata",
    "run.batch.atom_ed", "run.batch.atom_stoich", "run.batch.duplicate",
    "run.batch.empty", "run.batch.energy_positive", "run.batch.ions_min",
    "run.batch.job_name", "run.batch.layer_density", "run.batch.layer_name",
    "run.batch.layer_no_atoms", "run.batch.layer_unreadable", "run.batch.layer_width",
    "run.batch.named", "run.batch.no_layers", "run.batch.quote",
    "run.batch.unknown_ion", "run.batch.unknown_layer_atom", "run.config.not_ansi",
    "run.config.onedrive", "run.platform.atomdata_missing", "run.platform.setup_missing",
    "run.platform.trim_missing",
]


def test_persisted_plain_catalog_keys_are_pinned():
    ja, en = i18n.catalog("ja"), i18n.catalog("en")
    for k in PERSISTED_PLAIN_KEYS:
        assert k in ja and k in en, f"{k}: 保存データのコード。改名しない"
    # 保存される dict の code として通る（_known）こと
    from srim_studio.core.messages import _known
    for k in PERSISTED_PLAIN_KEYS:
        assert _known({"code": k}), k


def test_run_record_saves_estimate_cancelled_old_field_japanese(en):
    from srim_studio.core.sequence import RunRecord
    r = RunRecord("r1", "t", "2026-01-01T00:00:00", [], stopped_reason=msg("seq.estimate_cancelled"))
    d = r.to_dict()
    assert d["stopped_reason"] == "見積もりを中止しました"
    assert d["stopped_msg"] == {"code": "seq.estimate_cancelled", "params": {}}
    assert render(RunRecord.from_dict(d).stopped_reason) == "Estimate cancelled"
