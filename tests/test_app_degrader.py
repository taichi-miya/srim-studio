"""backend.degraders（R34）：作る・編集・2 つの定義の切り替え・ビームに付ける・保存・実行（偽の Runner）。QML は無い。"""
import json
from pathlib import Path

import numpy as np
import pytest

from srim_studio.core.degrader import DEGRADER_FILE


def _kasada(b):
    did = b.degraders.createFromPreset("kasada-18")
    assert did.startswith("dg-")
    return did


def test_create_from_preset_and_detail(backend):
    did = _kasada(backend)
    d = backend.degraders.detail(did)
    assert d["name"] == "笠田研 18 穴ホイール" and d["mode"] == "slots" and d["nSlots"] == 18
    assert [e["slots"] for e in d["entries"]] == [3, 4, 4, 4, 3]
    assert [e["weightText"] for e in d["entries"]] == ["1/5", "4/15", "4/15", "4/15", "0"]
    assert d["dutyText"] == "5/6" and len(d["ring"]) == 18 and d["ring"][0]["name"] == "Al 5 µm" and d["ring"][14]["kind"] == "open"
    al = d["entries"][1]
    assert al["materialName"] == "Al" and al["thicknessUm"] == 5.0 and al["density"] == pytest.approx(2.699)  # PDG 2024（材料ライブラリ不足値の調査で追加）
    assert not d["errors"] and not d["warnings"] and "declaredStops" not in d["entries"][4]   # Ta は遮蔽：厚さが無くても止める扱い
    assert [x["id"] for x in backend.degraders.items] == [did]
    assert backend.degraders.presets[0]["nSlots"] == 18
    backend.undo()
    assert backend.degraders.items == []
    backend.redo()
    assert [x["id"] for x in backend.degraders.items] == [did]


def test_edit_entries_and_slots(backend):
    dg = backend.degraders
    did = _kasada(dg_backend := backend)
    assert dg.setEntry(did, 1, "thickness_um", 0) == "厚さは 0 より大きくしてください"
    assert dg.setEntry(did, 4, "thickness_um", 100) == ""
    assert dg.setEntry(did, 9, "label", "x") == "その種類はありません"
    assert dg.addEntry(did, "foil") == ""
    assert dg.setEntry(did, 5, "formula", "SiO2") == ""
    assert dg.setEntry(did, 5, "thickness_um", "2.5") == ""
    assert dg.assignSlots(did, [15, 16], 5) == ""           # 穴は 14〜16 番（0 始まり）＝ 15〜17（1 始まり）
    d = dg.detail(did)
    assert [e["slots"] for e in d["entries"]] == [1, 4, 4, 4, 3, 2]
    assert d["entries"][5]["name"] == "SiO2 2.5 µm" and d["entries"][5]["weightText"] == "2/15"
    assert dg.removeEntry(did, 0) == ""            # 穴を消すと、そのスロットは未割り当て
    d = dg.detail(did)
    assert any("割り当てていないスロットが 1 個" in e for e in d["errors"])
    assert dg.assignSlots(did, [17], 0) == "" and not dg.detail(did)["errors"]
    assert dg.setSlotCount(did, 20) == ""
    assert any("割り当てていないスロットが 2 個" in e for e in dg.detail(did)["errors"])
    assert dg.setSlotCount(did, 17) == "" and not dg.detail(did)["errors"] and dg.detail(did)["nSlots"] == 17
    assert dg.setCounts(did, [2, 2, 2, 1, 3]) == "" and dg.detail(did)["nSlots"] == 10
    assert dg.setField(did, "name", " ") == "名前が空です"
    assert dg.setField(did, "name", "私のホイール") == ""
    assert dg_backend.ws.degraders[did].name == "私のホイール"


def test_mode_switch_and_conversion(backend):
    dg = backend.degraders
    did = _kasada(backend)
    assert dg.setMode(did, "fractions") == ""
    d = dg.detail(did)
    assert d["mode"] == "fractions" and d["percentTotal"] == pytest.approx(100.0)
    assert d["entries"][0]["percent"] == pytest.approx(100 * 3 / 18) and d["dutyText"] == "83.33 %"
    assert dg.setEntry(did, 0, "percent", 30) == ""
    assert any("合計が" in w for w in dg.detail(did)["warnings"])     # 116.7 % → 正規化して使う
    pv = dg.previewSlots(did, 18)
    assert pv["error"] == "" and sum(r["slots"] for r in pv["report"]) == 18
    assert dg.detail(did)["mode"] == "fractions"                       # プレビューは書き換えない
    assert "convertToSlots" in dg.setMode(did, "slots")
    res = dg.convertToSlots(did, 18)
    assert res["error"] == "" and dg.detail(did)["mode"] == "slots" and dg.detail(did)["nSlots"] == 18
    backend.undo()
    assert dg.detail(did)["mode"] == "fractions"


def test_duplicate_attach_remove_and_persist(backend):
    dg = backend.degraders
    did = _kasada(backend)
    cp = dg.duplicate(did)
    assert cp != did and dg.detail(cp)["name"].endswith("のコピー") and dg.detail(cp)["presetId"] == "kasada-18"
    bid = next(iter(backend.ws.beams))
    assert dg.attach(bid, did) == "" and dg.degraderOfBeam(bid) == did
    assert "ビーム 1 件" in dg.remove(did)
    assert dg.remove(cp) == "" and cp not in backend.ws.degraders
    data = json.loads(backend.ws.path.read_text(encoding="utf-8"))
    assert did in data["degraders"] and data["beams"][bid]["degrader_id"] == did
    assert dg.attach(bid, "") == "" and dg.degraderOfBeam(bid) == ""
    assert dg.attach("nope", did) == "ビームが見つかりません"


def test_normal_run_rejects_degrader_calc(backend_fake):
    b = backend_fake
    did = _kasada(b)
    mid, bid = next(iter(b.ws.materials)), next(iter(b.ws.beams))
    cid = b.createCalcs([mid], [bid])[0]
    b.degraders.attach(bid, did)
    assert "ディグレーダーの計算として実行" in b.run._start([cid], False)     # 中の実行はディグレーダー付きを断る
    assert "見積もらずに実行" in b.run.estimate([cid])
    assert b.degraders.isDegraderCalc(cid)
    plan = b.degraders.planFor(cid)
    assert plan["error"] == "" and plan["dutyText"] == "5/6"
    assert [t["key"] for t in plan["types"]] == ["open", "foil1", "foil2", "foil3"]
    assert plan["types"][1]["layers"][0] == "Al foil" and plan["types"][1]["transmitIons"] > 0
    assert plan["types"][1]["aligned"] and all("深さの範囲" in a for a in plan["adjustments"])


class DegFakeRunner:
    """ディグレーダーの run_plan 用の偽の Runner。窓つきの表と、箔だけのジョブの TRANSMIT を書く。"""
    made = []

    def __init__(self, srim_dir, work_dir, out_dir, workers, speeds_path=None, no_draw=False, verdict_path=None):
        self.out_dir = Path(out_dir)
        self._jobs, self._state = [], "idle"
        DegFakeRunner.made.append(self)

    def start(self, jobs):
        self._state = "running"
        for j in jobs:
            d = self.out_dir / j.name
            m = d / "merged"
            m.mkdir(parents=True)
            if j.events_only:
                rows = "\r\n".join(f"T {i + 1:4d} 14 .2000000E+07 5E+04 0 0 1 0 0" for i in range(j.inp.n_ions))
                (m / "TRANSMIT.txt").write_bytes(("== T ==\r\n" + rows + "\r\n").encode("latin-1"))
                (m / "BACKSCAT.txt").write_bytes(b"== B ==\r\n")
            else:
                target = sum(ly.width_A for ly in j.inp.layers)
                hi = j.inp.plot_window_A[1] or target          # 表の深さの範囲（標的より深いことがある）
                z = np.arange(1, 101) * hi / 100
                f = np.clip((np.minimum(z, target) - (z - hi / 100)) / (hi / 100), 0.0, 1.0)   # 標的の中の割合
                v = "\r\n".join(f"{x:.6E} {1e-3 * a:.6E} {1e-3 * a:.6E}" for x, a in zip(z, f))
                r = "\r\n".join(f"{x:.6E} {1e3 * a:.6E} 0.0000E+00" for x, a in zip(z, f))
                (m / "VACANCY.txt").write_bytes(("x\r\n" + v + "\r\n").encode("latin-1"))
                (m / "RANGE.txt").write_bytes(("x\r\n" + r + "\r\n").encode("latin-1"))
            self._jobs.append({"id": j.id, "name": j.name, "state": "done", "out_dir": str(d), "error": None,
                               "total_ions": j.inp.n_ions, "done_ions": j.inp.n_ions})
        self._state = "done"

    def wait(self, timeout=None):
        pass

    def cancel(self):
        pass

    def status(self):
        return {"state": self._state, "jobs": list(self._jobs)}


def test_start_runs_and_registers_results(backend_fake, qtbot, monkeypatch):
    b = backend_fake
    b._runner_factory = DegFakeRunner
    did = _kasada(b)
    mid, bid = next(iter(b.ws.materials)), next(iter(b.ws.beams))
    cid = b.createCalcs([mid], [bid])[0]
    assert "ディグレーダーが付いていません" in b.degraders.start(cid)
    b.degraders.attach(bid, did)
    with qtbot.waitSignal(b.degraders.runFinished, timeout=20000) as sig:
        assert b.degraders.start(cid) == ""
    assert sig.args[0]["state"] == "done", sig.args[0]
    c = b.ws.calcs[cid]
    assert c.state == "done" and Path(c.result_dir).name == "combined"
    bundle = Path(c.result_dir).parent
    summary = json.loads((bundle / DEGRADER_FILE).read_text(encoding="utf-8"))
    assert summary["duty_text"] == "5/6" and len(summary["types"]) == 4
    sc = summary["shield_checks"][0]
    assert sc["stops"] is True and sc["range_um"] is None and "declared" not in sc   # 遮蔽なので止める扱い（厚さが無いので飛程とは比べない）
    assert "十分厚い" not in sc["text"] and "止める" in sc["text"]
    assert str(bundle) in b.ws.result_dirs
    ids = {Path(r.path).name for r in b._results.values()}
    assert {"combined", "type_open", "type_foil1"} <= ids
    assert b.degraders.run["state"] == "idle" and b.degraders.run["last"] == "done"
    prof = np.loadtxt(bundle / "combined" / "profile.csv", delimiter=",", skiprows=1, encoding="utf-8-sig")
    assert prof[:, 1] == pytest.approx(2e-3, rel=1e-5)                       # 各種類 2e-3（列 1＋2）× 重みの合計 1
    assert b.degraders.start(cid).startswith("完了済み")


def test_result_feeds_analysis_with_duty_and_duplicates(backend_fake, qtbot):
    b = backend_fake
    b._runner_factory = DegFakeRunner
    did = _kasada(b)
    mid, bid = next(iter(b.ws.materials)), next(iter(b.ws.beams))
    cid = b.createCalcs([mid], [bid])[0]
    b.degraders.attach(bid, did)
    with qtbot.waitSignal(b.degraders.runFinished, timeout=20000):
        b.degraders.start(cid)
    assert b.ws.calcs[cid].snapshot["degrader"]["id"] == did
    rid = {Path(r.path).name: r.id for r in b._results.values()}
    a = b.analysis
    b.select("result", rid["combined"], "single")
    assert a.valid, a.error
    a.setPhi("1e16")
    a.setPlan("current_uA", "0.20")
    a.setPlan("charge", "1")
    a.setPlan("area_cm2", "1")
    po = a.planOut
    assert po["duty"] == pytest.approx(5 / 6)
    flux = 0.20e-6 / 1.602176634e-19
    assert po["timeS"] == pytest.approx(1e16 / (flux * 5 / 6), rel=1e-6)     # 当たる時間 5/6 の分だけ長い
    b.select("result", rid["type_foil1"], "single")
    assert a.valid
    assert a.planOut["duty"] == pytest.approx(4 / 18)                       # 種類ごとはそのスロットの時間の割合
    # 完了した計算の複製は、ディグレーダー付きのビームのまま
    new = b.duplicate("calc", [cid])
    assert b.ws.beams[b.ws.calcs[new[0]].beam_id].degrader_id == did


def _mixed_factory(*a, **k):
    """ディグレーダーの実行（出力が <bundle>/raw）は DegFakeRunner、ふつうの実行は FakeRunner。"""
    from fakes import FakeRunner
    return DegFakeRunner(*a[:4]) if Path(a[2]).name == "raw" else FakeRunner(*a, **k)


def _two_beams(b):
    """seed のビーム（ディグレーダーなし）と、その複製にディグレーダーを付けたもの。"""
    bid = next(iter(b.ws.beams))
    bid2 = b.duplicate("beam", [bid])[0]
    did = _kasada(b)
    assert b.degraders.attach(bid2, did) == ""
    return bid, bid2


def test_run_start_routes_a_degrader_batch(backend_fake, qtbot):
    b = backend_fake
    b._runner_factory = _mixed_factory
    bid, bid2 = _two_beams(b)
    mid = next(iter(b.ws.materials))
    plain, deg = b.createCalcs([mid], [bid])[0], b.createCalcs([mid], [bid2])[0]
    assert "1 件ずつ" in b.run.start([plain, deg])               # まぜて実行はしない（シーケンスへ案内）
    with qtbot.waitSignal(b.degraders.runFinished, timeout=20000) as sig:
        assert b.run.start([deg]) == ""                         # 1 件ならディグレーダーの実行へ回す
    assert sig.args[0]["state"] == "done" and b.ws.calcs[deg].state == "done"


def test_sequence_runs_plain_and_degrader_batches_in_order(backend_fake, qtbot):
    b = backend_fake
    b._runner_factory = _mixed_factory
    bid, bid2 = _two_beams(b)
    mid = next(iter(b.ws.materials))
    ids = [b.createCalcs([mid], [bid2])[0], b.createCalcs([mid], [bid])[0]]
    b.seq.addToSequence(ids)
    secs = b.seq._seconds(ids)
    assert secs[ids[0]] is None                                   # 種類ごとのジョブの速さは未測定
    assert b.seq.runAll() == ""
    qtbot.waitUntil(lambda: all(b.ws.calcs[i].state == "done" for i in ids), timeout=30000)
    qtbot.waitUntil(lambda: b.seq.history[0]["state"] == "done", timeout=5000)
    assert Path(b.ws.calcs[ids[0]].result_dir).name == "combined"
    assert not b.degraders.busy() and b.degraders.quiet is False and b.run.quiet is False


def test_cancel_run_stops_a_degrader_batch(backend_fake, qtbot, monkeypatch):
    import threading
    b = backend_fake
    gate = threading.Event()

    class Slow(DegFakeRunner):
        cancelled = False

        def wait(self, timeout=None):
            gate.wait(10)

        def cancel(self):
            self.cancelled = True
            gate.set()

        def status(self):
            st = super().status()
            if self.cancelled:          # 書き終えたあとでも、中止を受けたら中止として返す
                st = {"state": "cancelled", "jobs": [{**j, "state": "cancelled"} for j in st["jobs"]]}
            return st
    b._runner_factory = lambda *a, **k: Slow(*a[:4])
    bid, bid2 = _two_beams(b)
    cid = b.createCalcs([next(iter(b.ws.materials))], [bid2])[0]
    b.seq.addToSequence([cid])
    assert b.seq.runAll() == ""
    qtbot.waitUntil(lambda: b.degraders.busy(), timeout=5000)
    run_id = b.seq.history[0]["id"]
    b.seq.cancelRun(run_id)
    qtbot.waitUntil(lambda: b.seq.history[0]["state"] == "canceled", timeout=10000)
    assert b.ws.calcs[cid].state == "cancelled" and not b.degraders.busy()


def test_breakdown_contributions_add_up_to_combined(backend_fake, qtbot):
    b = backend_fake
    b._runner_factory = DegFakeRunner
    did = _kasada(b)
    mid, bid = next(iter(b.ws.materials)), next(iter(b.ws.beams))
    cid = b.createCalcs([mid], [bid])[0]
    b.degraders.attach(bid, did)
    with qtbot.waitSignal(b.degraders.runFinished, timeout=20000):
        b.degraders.start(cid)
    rid = {Path(r.path).name: r.id for r in b._results.values()}
    assert b.degraders.breakdown(rid["type_open"]) == {}           # 種類ごとの結果は対象外
    b.select("result", rid["combined"], "single")
    b.analysis.setPhi("1e16")
    bd = b.degraders.breakdown(rid["combined"])
    assert bd["hasPhi"] and bd["dutyText"] == "5/6" and len(bd["types"]) == 4
    assert [t["weightText"] for t in bd["types"]] == ["1/5", "4/15", "4/15", "4/15"]
    assert bd["shields"][0]["text"] == "ビームを止める（遮蔽）"
    for what in ("dpa", "at"):
        ss = bd[what]["series"]
        assert ss[0]["key"] == "combined" and ss[0]["accent"] and len(ss) == 5
        total = np.sum([s["y"] for s in ss[1:]], axis=0)
        assert total == pytest.approx(np.asarray(ss[0]["y"]), rel=1e-5)    # 寄与（重み付き）を足すと合成
        assert ss[1]["yOwn"] == pytest.approx(np.asarray(ss[1]["y"]) * 5)  # 穴の重み 1/5
    t = bd["types"][1]
    assert t["transmitted"] == "100.0 %" and t["meanEnergy"] == "2" and t["resultId"] == rid["type_foil1"]


def test_sequence_queued_during_a_direct_degrader_run_starts_after_it(backend_fake, qtbot):
    import threading
    b = backend_fake
    gate = threading.Event()

    class Held(DegFakeRunner):
        def wait(self, timeout=None):
            gate.wait(10)

    def factory(*a, **k):
        from fakes import FakeRunner
        return Held(*a[:4]) if Path(a[2]).name == "raw" else FakeRunner(*a, **k)
    b._runner_factory = factory
    bid, bid2 = _two_beams(b)
    mid = next(iter(b.ws.materials))
    deg = b.createCalcs([mid], [bid2])[0]
    plain = b.createCalcs([mid], [bid])[0]
    b.seq.addToSequence([plain])
    assert b.run.start([deg]) == ""                       # 直接（シーケンスの外）
    qtbot.waitUntil(lambda: b.degraders.busy(), timeout=5000)
    assert b.seq.runAll() == ""                           # 待ちに並ぶ
    assert b.ws.calcs[plain].state == "draft"
    gate.set()
    qtbot.waitUntil(lambda: b.ws.calcs[deg].state == "done", timeout=20000)
    qtbot.waitUntil(lambda: b.ws.calcs[plain].state == "done", timeout=20000)
