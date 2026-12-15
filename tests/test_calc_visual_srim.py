"""本物の SRIM で 3 計算の待ちの表示を通す（@pytest.mark.srim。SRIM_STUDIO_SRIM_DIR に SRIM-2013 のフォルダ）。

見積もり：Runner が段（trial → ladder → preview）を知らせ、画面の一言と段の印がそれに付いてくる。経過の秒が進む。
実行：一言が「分割して実行中（チャンク i / k 完了）」と進み、残りは秒まで（例「12 秒」）。終わると「結果を見る」。
すすめる並列数：見積もりのあとは measured になり、小さいバッチほど少ない本数。
起動した TRIM は、このテストが作った Runner の cancel・wait で止める（ほかの TRIM.exe には触らない）。
"""
from __future__ import annotations

import json
import time

import pytest
from tutorial_helpers import until

pytestmark = pytest.mark.srim


def test_estimate_and_run_feedback_with_real_srim(srim_dir, tmp_path, monkeypatch, qapp, trim_processes, record_property):
    import conftest
    from srim_studio.core.elements import load_atomdata
    from srim_studio.core.scheduler import Runner
    before = trim_processes()
    b = conftest._build_backend(tmp_path, monkeypatch, load_atomdata(srim_dir / "Data" / "ATOMDATA"), str(srim_dir))
    b._cfg.workers = 4
    work = tmp_path / "trimwork"
    work.mkdir()
    b._cfg.work_dir = str(work)
    made = []

    def factory(*a, **k):
        r = Runner(*a, **k)
        made.append(r)
        return r
    b._runner_factory = factory
    try:
        mid = next(m.id for m in b.ws.materials.values() if m.name == "SiO2")
        cid = b.createCalcs([mid], [next(iter(b.ws.beams))])[0]
        assert b.edit("calc", [cid], "n_ions", "2000") == ""
        b.step = 2
        b.select("calc", cid, "single")
        assert b.run.concAdvice(cid)["state"] == "unmeasured"
        seen, words, t0 = [], [], time.monotonic()
        assert b.run.estimate([cid]) == "", b.notice

        def watch_est():
            ph, act = b.run.phase, b.run.activity
            if ph and (not seen or seen[-1] != ph):
                seen.append(ph)
            if act and (not words or words[-1] != act):
                words.append(act)
            return b.run.state == "idle"
        until(watch_est, 600000, 100)
        record_property("estimate_phases", json.dumps(seen))
        record_property("estimate_words", json.dumps(words, ensure_ascii=False))
        record_property("estimate_sec", round(time.monotonic() - t0, 1))
        assert "trial" in seen and "preview" in seen and seen.index("trial") < seen.index("preview")
        assert any(w.startswith("速さを測っています") for w in words) and any(w.startswith("試し撃ち") for w in words)
        adv = b.run.concAdvice(cid)
        record_property("advice", json.dumps({k: adv.get(k) for k in ("state", "best", "current")}))
        assert adv["state"] == "measured" and 1 <= adv["best"] <= 4

        assert b.edit("calc", [cid], "n_ions", "20000") == ""     # 1 列 1 回のチャンクでも、走っているあいだに進みが動くか
        run_words, remain, prog, lanes = [], [], [], []
        assert b.seq.runBatches([cid]) == ""

        def watch_run():
            act = b.run.activity
            if act and (not run_words or run_words[-1] != act):
                run_words.append(act)
            if b.run.remainingSec >= 0:
                remain.append(b.run.remainingText)
            if b.run.state == "running" and b.ws.calcs[cid].state == "running":
                prog.append(round(b.run.progress, 3))
                lp = b.run.lanePlan(cid)
                lanes.append([round(ln.get("progress", 0), 2) for ln in lp.get("lanes", [])])
            return b.ws.calcs[cid].state in ("done", "failed", "cancelled") and b.run.state == "idle"
        until(watch_run, 900000, 100)
        record_property("run_words", json.dumps(run_words, ensure_ascii=False))
        record_property("remaining_samples", json.dumps(remain[:5] + remain[-3:], ensure_ascii=False))
        mid = [p for p in prog if 0 < p < 1]
        record_property("progress_samples", json.dumps(prog[:: max(1, len(prog) // 8)]))
        record_property("lane_samples", json.dumps(lanes[:: max(1, len(lanes) // 6)]))
        assert mid, "走っているあいだ、進み具合が 0 のまま"
        assert any(0 < x < 1 for ls in lanes for x in ls), "走っているあいだ、列にイオンが積もらない"
        assert b.ws.calcs[cid].state == "done", b.ws.calcs[cid].error
        assert any("分割して実行中" in w or w == "実行中" for w in run_words)
        assert remain and all(r.endswith("秒") for r in remain)
    finally:
        for r in made:
            r.cancel()
            r.wait(30)
        b.run.shutdown(timeout=10)
    assert trim_processes() <= before
