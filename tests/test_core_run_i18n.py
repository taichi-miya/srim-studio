"""実行系のエラー（SRIM・TRIM の実行・合算・作業フォルダ・SRIM の取り込み・バッチの検査）が辞書を通る。"""
import re
from pathlib import Path

import pytest

from srim_studio import i18n
from srim_studio.core.messages import CodedError, error_value, from_saved, render, to_saved
from srim_studio.core.merge import MergeError, merge_file

CORE = Path(__file__).resolve().parent.parent / "srim_studio" / "core"


def test_exit_code_message_english(en):
    assert i18n.t("run.exit_code", code=3) == "(exit code 3)"


def test_exit_reason_english_and_japanese(en):
    from srim_studio.core import scheduler

    class R:
        error_text = None
    assert scheduler._exit_reason(R(), 3, i18n.t("run.what.estimate")) == "TRIM terminated abnormally during the estimate (exit code 3)"
    i18n.set_language("ja")
    assert scheduler._exit_reason(R(), 3, i18n.t("run.what.estimate")) == "見積もりで TRIM が異常終了しました（終了コード 3）"


def test_trim_error_keeps_trim_text(en):
    e = CodedError("run.trim_error", detail="Floating point error")
    assert str(e) == "TRIM reported an error: Floating point error"
    assert render(to_saved(error_value(e))[1], lang="ja") == "TRIM がエラーを出しました：Floating point error"


def test_batch_validation_english(en, sio2_input):
    from srim_studio.core.scheduler import Job, plan_chunks
    with pytest.raises(ValueError, match="^Number of ions must be 1 or more"):
        plan_chunks(Job("A", "A", sio2_input(0, 1), True), 2, None, 1)


def test_batch_validate_messages_english(en):
    from srim_studio.core.batch import JobSpec, validate
    spec = JobSpec("", "Si", None, 0.0, 0.0, 0, 1, [], [0] * 7)
    errs = validate(spec, {"Si": object()})
    assert errs[0] == "Job name is empty."
    assert "Number of ions must be 1 or more." in errs and "There are no layers. At least 1 layer is required." in errs


def test_chunk_failure_is_saved_as_code_with_nested_reason(en):
    reason = CodedError("run.trim_error", detail="Run-time error '62'").msg
    value = CodedError("run.chunk_failed", index=2, reason=reason).msg
    old, new = to_saved(value)
    assert old == "チャンク 2 でTRIM がエラーを出しました：Run-time error '62'"      # 0.1.4 が読む旧い欄は日本語
    assert render(from_saved(old, new)) == "Chunk 2: TRIM reported an error: Run-time error '62'"
    i18n.set_language("ja")
    assert render(from_saved(old, new)) == old


def test_trim_exit_reason_follows_language(en):
    v = {"code": "run.trim_exit", "params": {"code": 3}}
    assert render(v) == "TRIM terminated abnormally (exit code 3)"
    assert render(v, lang="ja") == "TRIM が異常終了しました（終了コード 3）"


def test_merge_error_carries_code_and_renders_both_languages(en):
    from test_merge import A_VAC, B_VAC
    old, new = "made with Kinchin-Pease Estimates", "made with Full Cascades"
    with pytest.raises(MergeError) as ei:
        merge_file([A_VAC, B_VAC.replace(old, new, 1)], [100, 300], "VACANCY.txt")
    e = ei.value
    assert str(e).startswith("VACANCY.txt: the calculation mode of chunk 2 differs from that of chunk 1")
    v = error_value(e)
    assert isinstance(v, dict) and v["code"] == "run.merge.sig_differs"
    assert render(v, lang="ja").startswith("VACANCY.txt: チャンク 2 の計算モードがチャンク 1 と違います")


def test_merge_error_with_plain_text_stays_text():
    assert error_value(MergeError("チャンク 1 の行数が違います（テスト）")) == "チャンク 1 の行数が違います（テスト）"


def test_default_label_is_translated_not_frozen(en):
    from srim_studio.core.merge import merge_file as mf
    with pytest.raises(MergeError) as ei:
        mf([], [])
    assert str(ei.value) == "The list of ions per chunk does not have one entry per chunk"


def test_srim_dir_messages_english(en, tmp_path):
    from srim_studio.core.platform import check_srim_dir
    msgs = check_srim_dir(tmp_path)
    assert msgs[0].startswith("TRIM.exe not found: ") and msgs[1].startswith("Data/ATOMDATA not found: ")
    assert "SRIM-Setup folder" in msgs[2] and "Missing: MSVBvm50.exe" in msgs[2]


def test_work_dir_and_import_messages_english(en, tmp_path):
    from srim_studio.core.srimimport import SrimImportError, import_srim
    with pytest.raises(SrimImportError, match="^Not found: "):
        import_srim(tmp_path / "nope", target=tmp_path / "t")
    f = tmp_path / "x.exe"
    f.write_bytes(b"")
    with pytest.raises(SrimImportError, match="^This format cannot be imported"):
        import_srim(f, target=tmp_path / "t")


def test_sequence_group_default_title_follows_language(en):
    from srim_studio.core.sequence import Sequence
    assert Sequence("s", "S").add_group().title == "Group 1"


def test_every_run_key_used_in_core_exists_in_both_catalogs():
    """core/ の文字列リテラルにある run.* のコードが、辞書（run.* か saved.run.*）に両方の言語である。"""
    used = set()
    for f in CORE.glob("*.py"):
        used |= set(re.findall(r'"(run\.[a-z_]+(?:\.[a-z_]+)*)"', f.read_text(encoding="utf-8")))
    used.discard("run.merge.item.")
    ja, en_ = i18n.catalog("ja"), i18n.catalog("en")
    missing = []
    for k in sorted(used):
        for lang, cat in (("ja", ja), ("en", en_)):
            if k not in cat and f"saved.{k}" not in cat:
                missing.append(f"{lang}: {k}")
    # 組み立てて作るコード（run.merge.item.<種類>）は種類ごとに確かめる
    for kind in ("ion", "energy", "calc", "mode", "layer_name", "layer_width", "layer_density", "layer_elem"):
        for cat in (ja, en_):
            assert f"saved.run.merge.item.{kind}" in cat
    assert not missing, missing


def test_run_wide_failure_keeps_code_and_old_field_is_japanese(en):
    """worker・TRIM を用意できない失敗（run 全体）は rec.error にコードで入り、English でも旧い欄は日本語。"""
    from srim_studio.core.scheduler import SchedulerError
    from srim_studio.core.worker import RuntimeError_
    inner = RuntimeError_("run.worker.vb5_unsigned")
    e = SchedulerError("run.sched.trim_prep", error=error_value(inner))
    assert str(e) == "Could not prepare to run TRIM: MSVBvm50.exe in SRIM-Setup is not used because it has no valid Microsoft signature."
    old, new = to_saved(error_value(e))
    assert old == "TRIM を動かす準備ができませんでした: SRIM-Setup の MSVBvm50.exe に有効な Microsoft の署名がないため使用しません。"
    assert new["code"] == "run.sched.trim_prep"
    assert render(from_saved(old, new)).startswith("Could not prepare to run TRIM")
    i18n.set_language("ja")
    assert render(from_saved(old, new)) == old


def test_finish_stores_fatal_as_code_and_summary_failure_as_code(en, tmp_path):
    from srim_studio.core import scheduler
    from srim_studio.core.scheduler import Chunk, Runner, SchedulerError
    r = Runner(tmp_path, tmp_path / "w", tmp_path / "o", 1)
    from test_scheduler import job
    jb = job()
    rec = scheduler._JobRec(jb, "k", [Chunk(jb.id, 1, 100, 1, "pending")], tmp_path, next_seed=2)
    r._recs = [rec]
    r._finish([SchedulerError("run.sched.worker_prep", slot=2, error="boom")])
    assert rec.state == "failed" and rec.error["code"] == "run.sched.worker_prep"
    assert to_saved(rec.error)[0] == "ワーカー 2 を準備できませんでした: boom"


def test_sr_module_error_is_coded(en):
    from srim_studio.core.srmodule import SRModuleError
    e = SRModuleError("run.sr.timeout", seconds=5)
    assert str(e) == "SR Module did not finish within 5 s"
    assert to_saved(error_value(e))[0] == "SR Module が 5 秒で終わりませんでした"


def test_refused_sequence_start_saves_code_old_field_japanese(en, backend_fake):
    """English で、シーケンスの開始を断られた計算の旧い欄（error）は日本語、新しい欄（error_msg）はコード。"""
    from test_app_sequence import make
    b = backend_fake
    ids = make(b, [1000])
    b._cfg.work_dir = ""                       # 作業フォルダ未設定で断られる
    b.seq.addToSequence(ids)
    b.seq.runAll()
    c = b.ws.calcs[ids[0]]
    assert isinstance(c.error, dict) and c.error["code"] == "calc.err.no_workdir"
    old, new = to_saved(c.error)
    assert old == "作業フォルダが設定されていません" and new["code"] == "calc.err.no_workdir"
    assert render(c.error) == "The work folder is not set"


def test_coded_validation_lists_join_and_nest(en):
    from srim_studio.core.batch import JobSpec, validate_batch
    from srim_studio.core.messages import coded_join, saved_value
    spec = JobSpec("A", "Si", None, 0.0, 0.0, 0, 1, [], [0] * 7)
    errs = validate_batch([spec, spec], {"Si": object()})
    v = saved_value(coded_join(errs))
    assert render(v, lang="ja").splitlines()[0] == "[A] イオン数は 1 以上にしてください。"
    assert render(v).splitlines()[0] == "[A] Number of ions must be 1 or more."
    assert "[A] Duplicate job name. Use a different name." in render(v).splitlines()
