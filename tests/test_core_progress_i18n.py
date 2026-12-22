"""見積もり・実行の一言・時間の書き方・試し撃ちの判定・履歴の日付の見出し・状態の名前が辞書を通る。"""
from dataclasses import asdict
from datetime import datetime

import pytest

from srim_studio import i18n
from srim_studio.core import activity, experiment, preview, workspace
from srim_studio.core.preview import Preview

from test_workspace import ws  # noqa: F401

NOW = datetime(2026, 12, 10, 14, 19)       # 木曜


def _pv(n=200, stopped=None, trans=0, back=0, max_stop=2.28, target=3.0, counted=True):
    stopped = n - trans - back if stopped is None else stopped
    stops = [max_stop or 0.0] * stopped
    return Preview(n, [], stops, trans, back, target, [], max_stop if stopped else None, True, counted)


def test_preview_verdict_english(en):
    s = preview.verdict(_pv(200))
    assert s.startswith("All 200 ions stopped inside the target")
    assert "deepest 2.28 µm / target 3.00 µm" in s
    i18n.set_language("ja")
    assert preview.verdict(_pv(200)) == "200 個すべてが標的の中で止まりました（最も深い 2.28 µm／標的 3.00 µm）"


def test_preview_verdict_one_ion(en):
    assert "1 ion " in preview.verdict(_pv(1))
    assert "1 ion " in preview.verdict(_pv(30, trans=1, stopped=29))
    assert "1 ions" not in preview.verdict(_pv(30, trans=1, stopped=29))
    assert "3 ions were transmitted" in preview.verdict(_pv(30, trans=3, stopped=27))


@pytest.mark.parametrize("kw,ja,en_start", [
    (dict(n=30, stopped=0), "止まったイオンも、突き抜けたイオンも確認できませんでした。出力を確かめてください（標的 3.00 µm）",
     "No stopped or transmitted ions were found."),
    (dict(n=30, trans=3, stopped=27, counted=False), "3 個が標的の中で止まりませんでした（突き抜けたか後方散乱）。標的を厚くしてください",
     "3 ions did not stop inside the target (transmitted or backscattered)."),
    (dict(n=30, trans=5, stopped=25), "5 個が標的を突き抜けました。標的を厚くしてください", "5 ions were transmitted through the target."),
    (dict(n=30, max_stop=2.85), "最も深い止まり位置が標的の底に近いです", "The deepest stopping position is close to the bottom of the target"),
    (dict(n=30, back=2, stopped=28), "30 個のうち 28 個が標的の中で止まり、2 個が後方散乱しました", "Of 30 ions, 28 stopped inside the target and 2 backscattered"),
])
def test_preview_verdict_branches_both_languages(kw, ja, en_start):
    pv = _pv(**kw)
    assert preview.verdict(pv).startswith(ja)
    i18n.set_language("en")
    assert preview.verdict(pv).startswith(en_start)


def test_preview_error_english(en, tmp_path):
    with pytest.raises(preview.PreviewError, match="^Could not read RANGE_3D.txt"):
        preview.build_preview(tmp_path, None)


def test_durations_english(en):
    assert activity.fmt_duration(192) == "3 min 12 s" and activity.fmt_duration(3900) == "1 h 5 min"
    assert activity.fmt_duration(40) == "40 s" and activity.fmt_duration(720) == "12 min"
    assert activity.fmt_remaining(192) == "3 min 12 s" and activity.fmt_remaining(3792) == "1 h 3 min 12 s"
    assert activity.fmt_remaining(42) == "42 s" and activity.fmt_remaining(65) == "1 min 05 s"
    assert activity.fmt_remaining(None) == "—"


def test_durations_japanese_unchanged():
    assert activity.fmt_duration(192) == "3 分 12 秒" and activity.fmt_duration(3900) == "1 時間 5 分"
    assert activity.fmt_remaining(3792) == "1 時間 3 分 12 秒" and activity.fmt_remaining(65) == "1 分 05 秒"


def test_plan_duration_english(en):
    assert experiment.format_duration(16021.8) == "4 h 27 min"
    assert experiment.format_duration(45) == "45 s" and experiment.format_duration(27 * 60) == "27 min"
    assert experiment.format_duration((2 * 1440 + 3 * 60) * 60) == "2 d 3 h"
    assert experiment.format_duration(float("inf")) == "—"


def test_status_bar_reserves_widest_english_form(en):
    """ステータスバーの幅の予約（shell.status.remaining_widest）が、English の最長の残り時間より狭くない。"""
    assert activity.fmt_remaining(59 * 60 + 59) == i18n.t("shell.status.remaining_widest") == "59 min 59 s"


def test_run_activity_english(en):
    assert activity.run_activity("estimating", phase="trial").startswith("Measuring the speed")
    assert activity.run_activity("estimating", phase="ladder", ladder_conc=8) == "Trying parallel runs (8 at a time)"
    assert activity.run_activity("estimating", phase="ladder") == "Trying parallel runs"
    assert activity.run_activity("estimating", phase="preview").startswith("Running the preview")
    assert activity.run_activity("estimating") == "Preparing the estimate"
    assert activity.run_activity("running", checking=True).startswith("Checking that results are the same")
    assert activity.run_activity("running", started=False) == "Checking the input and splitting it into chunks"
    jobs = [{"state": "running", "chunksDone": 1, "chunksTotal": 4}, {"state": "running", "chunksDone": 2, "chunksTotal": 4}]
    assert activity.run_activity("running", jobs=jobs) == "Running in chunks (3 / 8 chunks done)"
    assert activity.run_activity("running", jobs=[{"state": "merging"}]) == "Merging the chunks"
    assert activity.run_activity("running", jobs=[{"stage": "writing"}]).startswith("Exporting")
    assert activity.run_activity("running", jobs=[{"state": "running"}]) == "Running"
    assert activity.run_activity("idle") == ""


def test_tables_follow_language_after_import():
    assert i18n.t(activity.STEP_KEY[2]) == "計算の分け方を設定中"
    i18n.set_language("en")
    try:
        assert [i18n.t(activity.STEP_KEY[i]) for i in range(4)] == [
            "Setting up the material", "Setting up the beam", "Setting up how the calculation is split", "Building the sequence"]
        assert i18n.t(activity.ESTIMATE_PHASE_KEY["split"]) == "Measuring the start-up time"
    finally:
        i18n.set_language("ja")


@pytest.mark.parametrize("d,ja,en_", [
    (datetime(2026, 12, 10, 9), "今日", "Today"), (datetime(2026, 12, 9, 23), "昨日", "Yesterday"),
    (datetime(2026, 12, 8), "今週", "This week"), (datetime(2026, 12, 6), "2026年12月", "December 2026"),
    (datetime(2026, 9, 28), "2026年9月", "September 2026")])
def test_date_group_both_languages(d, ja, en_):
    assert workspace.date_group(d, NOW) == ja
    i18n.set_language("en")
    try:
        assert workspace.date_group(d, NOW) == en_
    finally:
        i18n.set_language("ja")


def test_date_group_english(en):
    assert workspace.date_group(datetime(2026, 12, 10, 9), NOW) == "Today"


def test_display_state_follows_language(en, ws, atom_mini):
    c = ws.calcs["c1"]
    assert workspace.display_state(c, {}, ws, atom_mini) == "Not estimated"
    c.state = "failed"
    assert workspace.display_state(c, {}, ws, atom_mini) == "Failed"
    i18n.set_language("ja")
    assert workspace.display_state(c, {}, ws, atom_mini) == "失敗"


def test_origin_label_is_made_in_creation_language_and_not_retranslated(ws):
    d = workspace.duplicate_calc(ws, "c1", NOW)
    assert d.origin_label == "12/8 の計算"                      # ja で作った名前
    i18n.set_language("en")
    try:
        assert d.origin_label == "12/8 の計算"                   # 後から言語を変えても、保存された値は訳さない
        e = workspace.duplicate_calc(ws, "c1", NOW)
        assert e.origin_label == "8 December calculation"
        c = ws.calcs["c1"]
        c.state = "done"
        c.snapshot = asdict(workspace.to_jobspec(c, ws, "SiO2_Si_3MeV"))
        ws.materials["m1"].layers[0].material.density = 9.99
        f = workspace.duplicate_calc(ws, "c1", NOW)
        assert ws.materials[f.material_id].name == "SiO2 (8 December conditions)"
    finally:
        i18n.set_language("ja")
