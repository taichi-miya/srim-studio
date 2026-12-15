"""いま何をしているかの一言と、残り時間（秒まで・なめらかに）。core/activity.py と RunController（チュートリアルを見ての修正点 29）。"""
from __future__ import annotations

import pytest

from srim_studio.core.activity import EtaSmoother, fmt_remaining, run_activity


@pytest.mark.parametrize("sec,text", [(None, "—"), (0, "0 秒"), (0.2, "1 秒"), (42, "42 秒"), (60, "1 分 00 秒"),
                                      (192, "3 分 12 秒"), (3600 + 185, "1 時間 3 分 05 秒"), (float("nan"), "—")])
def test_fmt_remaining(sec, text):
    assert fmt_remaining(sec) == text


def test_smoother_counts_down_between_updates_and_damps_jumps():
    e = EtaSmoother(alpha=0.25)
    assert e.remaining(0.0) is None
    e.feed(100.0, now=0.0)
    assert e.remaining(10.0) == pytest.approx(90.0)          # 見積もりが来ない間も 1 秒ずつ減る
    e.feed(130.0, now=10.0)                                   # Runner の見積もりが 40 秒跳ねた
    assert 90.0 < e.remaining(10.0) < 130.0                   # 一度には跳ねず、寄せる
    e.feed(5000.0, now=10.0)                                  # 大きく外れたら合わせる（バッチの切り替わり）
    assert e.remaining(10.0) == pytest.approx(5000.0)
    e.feed(None, now=11.0)
    assert e.remaining(12.0) == pytest.approx(4998.0)
    e.reset()
    assert e.remaining(12.0) is None


def test_smoother_keeps_ticking_when_runner_eta_stalls():
    """走っているチャンクが見込みを過ぎると Runner の残りは減らなくなる。それでも秒は 1 秒ずつ減り続け（止まって見せない）、
    見積もりの 8 割を割るところで止まる。見積もりが減っていれば、そのまま 1 秒ずつ減る。"""
    e = EtaSmoother(alpha=0.25)
    e.feed(100.0, now=0.0)
    shown = []
    for k in range(1, 41):                    # 0.5 秒ごとに、同じ 100 秒が 20 秒間届く
        t = k * 0.5
        e.feed(100.0, now=t)
        shown.append(e.remaining(t))
    assert all(b < a for a, b in zip(shown[:30], shown[1:31]))      # 15 秒間は毎回減る
    assert shown[0] == pytest.approx(99.5) and shown[29] == pytest.approx(85.0)
    assert min(shown) >= 80.0 - 1e-9                                 # 8 割より少なくは見せない
    f = EtaSmoother(alpha=0.25)
    f.feed(60.0, now=0.0)
    for k in range(1, 21):                    # Runner の残りが正しく減っていく
        f.feed(60.0 - k * 0.5, now=k * 0.5)
    assert f.remaining(10.0) == pytest.approx(50.0)


def test_run_activity_words():
    assert run_activity("idle") == ""
    assert run_activity("estimating", phase="trial").startswith("速さを測っています")
    assert run_activity("estimating", phase="ladder", ladder_conc=8) == "並列数を試しています（同時 8 本）"
    assert run_activity("estimating", phase="preview").startswith("試し撃ちしています")
    assert run_activity("estimating", phase="check").startswith("描画を止めても")
    assert run_activity("running", started=False) == "入力を確かめて、チャンクに分けています"
    jobs = [{"state": "running", "chunksDone": 3, "chunksTotal": 8}]
    assert run_activity("running", jobs=jobs) == "分割して実行中（チャンク 3 / 8 完了）"
    assert run_activity("running", jobs=[{"state": "merging", "chunksDone": 8, "chunksTotal": 8}]) == "チャンクを合算しています"
    assert run_activity("running", jobs=[{"state": "merging", "stage": "writing"}]).startswith("書き出しています")
    assert run_activity("running", checking=True).startswith("描画を止めても")


def test_controller_remaining_uses_smoothed_finish_and_queued_batches(backend_fake):
    """runctl：残りの秒は時計で 1 秒ずつ減り、シーケンスのあとのバッチの見積もりも足す。"""
    b = backend_fake
    run = b.run
    t = [100.0]
    run.clock = lambda: t[0]
    run._state = "running"
    run._eta.feed(200.0, t[0])
    b._seq.pending_seconds = lambda: 60.0
    assert run.remainingSec == 260 and run.remainingText == "4 分 20 秒"
    t[0] += 30
    assert run.remainingSec == 230
    run._state = "idle"
    assert run.remainingSec == -1 and run.remainingText == "—"


def test_idle_activity_follows_the_step(backend_fake):
    b = backend_fake
    assert b.run.activity == "材料を設定中"
    b.step = 1
    assert b.run.activity == "ビームを設定中"
    b.step = 3
    assert b.run.activity == "シーケンスを組み立て中"
    b.mode = "analysis"
    assert b.run.activity == "結果を分析中"
