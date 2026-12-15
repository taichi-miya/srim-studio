"""R41（見積もりの窓）：runctl に見積もりの見込みの秒（estimateExpectSec・estimateRemainingText）を足す。何度走らせても同じ結果。"""
from pathlib import Path

P = Path(__file__).resolve().parents[1] / "srim_studio" / "app" / "runctl.py"
s = P.read_text(encoding="utf-8")


def sub(old, new):
    global s
    if new in s:
        return
    assert s.count(old) == 1, old
    s = s.replace(old, new)


sub('''        self._est_count = 0                    # 見積もっているバッチの数（ステータスバーの模式図）
''', '''        self._est_count = 0                    # 見積もっているバッチの数（ステータスバーの模式図）
        # 見積もりの見込みの秒（見積もりの窓の残り）。速さを測る見積もり（full）と試し撃ちだけ（quick）で、1 バッチあたりの
        # 前回の秒を覚える（メモリだけ）。まだ無ければ目安（初めての条件は 30 秒〜1 分）
        self._est_kind = "full"
        self._est_units = 1
        self._est_last: dict[str, float] = {}
''')
sub('''    elapsedSec = Property(int, lambda s: int(s.clock() - s._t0) if s._state != "idle" and s._t0 else 0, notify=changed)
''', '''    elapsedSec = Property(int, lambda s: int(s.clock() - s._t0) if s._state != "idle" and s._t0 else 0, notify=changed)

    EST_GUESS = {"full": 45.0, "quick": 8.0}     # 前回の値が無いときの 1 バッチあたりの目安の秒

    def _expect_sec(self) -> float:
        per = self._est_last.get(self._est_kind, self.EST_GUESS[self._est_kind])
        return per * max(1, self._est_units)

    # 見積もりの見込み（秒）と、その残り。前回の値から（無ければ目安）。見込みを過ぎたら残りは 0
    estimateExpectSec = Property(int, lambda s: int(round(s._expect_sec())) if s._state == "estimating" else -1, notify=changed)
    estimateRemainingSec = Property(int, lambda s: max(0, int(math.ceil(s._expect_sec() - (s.clock() - s._t0))))
                                    if s._state == "estimating" else -1, notify=changed)
    estimateMeasured = Property(bool, lambda s: s._est_kind in s._est_last, notify=changed)   # 見込みは前回の値から
''')
sub('''        self._est_count = len(ids)
        self._set_state("estimating")''', '''        self._est_count = len(ids)
        missing = [j for j in jobs if speed_key(j.inp) not in before]
        self._est_kind = "full" if missing else "quick"
        self._est_units = len(missing) if missing else len(jobs)
        self._set_state("estimating")''')
sub('''        b._save()
        b._speeds_cache = None
        self._timer.stop()
        self._phase, self._ladder_conc = "", 0
        self._set_state("idle")
        b._refresh()
        if self._cancel_req''', '''        b._save()
        b._speeds_cache = None
        self._timer.stop()
        if not self._cancel_req and self._t0:
            self._est_last[self._est_kind] = max(1.0, (self.clock() - self._t0) / max(1, self._est_units))
        self._phase, self._ladder_conc = "", 0
        self._set_state("idle")
        b._refresh()
        if self._cancel_req''')
P.write_text(s, encoding="utf-8")
print("ok")
