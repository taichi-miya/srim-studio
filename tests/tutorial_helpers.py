"""チュートリアルのテストの共通部品：元素データ（例題に要る元素を足したもの）と、ツアーを進める操作。

段は ☐ がそろっても勝手に進まない（設計 TM00_CS02 §3.3.1）。テストは「操作する → ☐ がそろうのを待つ → 〔次へ〕」の順に書く（act_next）。"""
from __future__ import annotations

from pathlib import Path

from qt_helpers import wait

from srim_studio.core.elements import Element, load_atomdata

FIX = Path(__file__).parent / "fixtures"

# 例題に要る元素（公開されている原子量・密度・昇華熱）。ATOMDATA_mini に無いものだけを足す
EXTRA = [Element(2, "He", "Helium", 4.003, 4.003, 0.1785, 0.0), Element(6, "C", "Carbon", 12.0, 12.011, 2.253, 7.41),
         Element(7, "N", "Nitrogen", 14.003, 14.007, 0.00125, 0.0), Element(22, "Ti", "Titanium", 47.948, 47.88, 4.519, 4.89),
         Element(23, "V", "Vanadium", 50.944, 50.941, 6.11, 5.31), Element(24, "Cr", "Chromium", 51.94, 51.996, 7.19, 4.12),
         Element(25, "Mn", "Manganese", 54.938, 54.938, 7.44, 2.98), Element(26, "Fe", "Iron", 55.935, 55.847, 7.866, 4.34),
         Element(73, "Ta", "Tantalum", 180.948, 180.948, 16.601, 8.1), Element(74, "W", "Tungsten", 183.951, 183.85, 19.35, 8.68)]


def atom_tutorial() -> dict:
    d = load_atomdata(FIX / "ATOMDATA_mini")
    d.update({e.symbol: e for e in EXTRA})
    return d


def settle(ms: int = 30) -> None:
    wait(ms)


def until(cond, timeout_ms: int = 5000, step_ms: int = 20, what="") -> None:
    """what は文か、落ちたときに呼ぶ関数（そのときの状態を書く）。"""
    t = 0
    while not cond():
        if t > timeout_ms:
            what = what() if callable(what) else what
            raise AssertionError("時間内に条件がそろわなかった" + (f"：{what}" if what else ""))
        wait(step_ms)
        t += step_ms


def step_id(b) -> str:
    st = b.tour.step
    return st.get("id", "") if st and st.get("screen") == "step" else (b.tour.screen or "")


def wait_step(b, sid: str, timeout_ms: int = 5000) -> None:
    until(lambda: step_id(b) == sid, timeout_ms, what=f"段 {sid}（いま {step_id(b)}）")


def checks(b) -> list[bool]:
    return [c["done"] for c in b.tour.checks]


def wait_done(b, timeout_ms: int = 5000) -> None:
    """いまの段の ☐ がすべて ✓ になるまで待つ（自動では進まないことも確かめる）。"""
    sid = step_id(b)
    until(lambda: b.tour.step.get("completed") is True, timeout_ms,
          what=lambda: f"段 {sid} の ☐ {checks(b)}（知らせ {b.tour.state()['ev']}）")
    assert step_id(b) == sid, "☐ がそろっただけで次の段へ進んだ"


def act_next(b, timeout_ms: int = 5000) -> None:
    """☐ がそろうのを待ってから〔次へ〕。"""
    wait_done(b, timeout_ms)
    b.tour.next()
    settle()


def begin_chapter(b, chapter: str) -> None:
    """章の入口（序章があれば序章も）を〔始める〕で抜けて、最初の段へ。"""
    assert b.tour.start(chapter) == ""
    if b.tour.screen == "opening":
        b.tour.begin()
    assert b.tour.screen == "intro", b.tour.screen
    b.tour.begin()
    settle()


def quiz_answers(b, qid: str) -> list:
    from srim_studio.tutorial import content
    vals = b.tour.values()
    q = content.load().quizzes[qid]
    ans = []
    for p in q["parts"]:
        if p["type"] in ("number", "duration"):
            v = vals[p["answer"]] if isinstance(p["answer"], str) else p["answer"]
            ans.append(repr(float(v)))
        elif p["type"] == "choice":
            ans.append(int(p["answer"]))
        else:
            ans.append(list(p["answer"]))
    return ans


def pass_quizzes(b, wrong_first: set[str] | None = None) -> None:
    """いまの段の確認問題の組に答えて〔次へ〕。wrong_first の問は、1 回目にわざとまちがえる（組の最後にもう一度出る）。"""
    wrong_first = set(wrong_first or ())
    if b.tour.quiz["phase"] == "done":         # もう合格している組（やり直し）は、そのまま〔次へ〕
        b.tour.next()
        settle()
        return
    assert b.tour.quiz["phase"] == "intro", b.tour.quiz
    b.tour.quizBegin()
    seen = set()
    for _ in range(40):
        q = b.tour.quiz
        if q["phase"] == "done":
            break
        qid = q["qid"]
        ans = quiz_answers(b, qid)
        if qid in wrong_first and qid not in seen:
            ans = _wrong(b, qid)
        seen.add(qid)
        r = b.tour.answer(qid, ans)
        assert "errors" not in r, r
        b.tour.quizNext()
        settle()
    assert b.tour.quiz["phase"] == "done"
    b.tour.next()
    settle()


def _wrong(b, qid: str) -> list:
    from srim_studio.tutorial import content
    q = content.load().quizzes[qid]
    out = []
    for p in q["parts"]:
        if p["type"] in ("number", "duration"):
            out.append("12345")
        elif p["type"] == "choice":
            out.append(next(i for i in range(len(p["options"])) if i != int(p["answer"])))
        else:
            out.append([i for i in range(len(p["options"])) if i not in p["answer"]][:1])
    return out
