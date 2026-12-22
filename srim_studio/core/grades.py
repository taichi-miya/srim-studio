"""引用つきの値のおすすめ度（S・A・B・C・D・F）を自動で決める（R36。R37 で 1 段ずらした）。E_d・密度・結合エネルギー・質量で共通。

確度とは別の軸。確度（verification）は「原文をどこまで確かめたか」（A 原文・B 信頼できる引用経由・C 抜粋だけ）、
おすすめ度は「値をどれだけ信じて使えるか」。判定の順（上で決まったら下は見ない）:
  要確認（needs_check：原典と食い違うなど）は D → 手での上書き（grade_override）→ 室温から遠い温度の値は D → 換算値は D → 確度 C は D
  → 同じ相の確かな値と 5% 以上違えば F（密度だけ）→ SRIM の既定値は C → 確度 B は C
  → 確度 A: 評価値・X 線密度で独立な 2 件以上と 0.5% 以内なら S、測定・便覧などで独立な 1 件以上と 1% 以内なら A、ほかは B。
D・F は候補一覧に出すが、おすすめにはしない。
旧版（R36）の文字は SS→S、S→A、A→B、B→C、C→D、F→F（migrate_grade）。同梱データは移行済み。
読み込み時には変換しない（新旧で同じ文字があり、二重にずれるため）。
"""
from __future__ import annotations

from dataclasses import dataclass
from statistics import median

from srim_studio import i18n
from srim_studio.core.messages import CodedStr, coded, coded_n, render

GRADES = ("S", "A", "B", "C", "D", "F")
GRADE_RANK = {g: i for i, g in enumerate(GRADES)}
RECOMMENDABLE = frozenset({"S", "A", "B", "C"})
NOT_RECOMMENDED = frozenset({"D", "F"})
# 表示の名前・基準は辞書のキー（表示する関数の中で t() する。import の時には呼ばない）
GRADE_KEY = {g: f"cand.grade.{g}" for g in GRADES}
# i の札の「おすすめ度の基準」（チュートリアル 1-4。判定の順は上の説明と _grade の決まり）
GRADE_CRITERIA_KEY = [(g, f"cand.criteria.{g}") for g in GRADES]
LEGACY_GRADES = {"SS": "S", "S": "A", "A": "B", "B": "C", "C": "D", "F": "F"}  # R36 → R37
VERIFICATIONS = ("A", "B", "C")

TOP_METHODS = frozenset({"evaluated", "xray_calc"})  # S になれる方法
A_METHODS = TOP_METHODS | {"handbook", "experiment", "spec"}  # A になれる方法（計算・論文での使用値は B まで）
SRIM_METHOD = "srim_default"
DERIVED_METHOD = "derived"
ROOM_K, ROOM_TOL_K = 296.0, 100.0
AGREE_S, AGREE_A, WRONG = 0.005, 0.01, 0.05


@dataclass(frozen=True)
class GradeInput:
    group: tuple  # 比べてよい値のまとまり（同じ物質・同じ相・同じ量）
    source: str  # 独立かどうかの鍵（同じ出典・同じデータからの値は独立でない）
    value: float
    verification: str
    method: str
    temperature_K: float | None = None
    override: str = ""
    override_reason: str = ""
    check_wrong: bool = False  # F の自動判定をするか（密度だけ）
    needs_check: str = ""  # 要確認の理由


def far_from_room(t: float | None) -> bool:
    return t is not None and abs(t - ROOM_K) > ROOM_TOL_K


def _peer_ok(p: GradeInput) -> bool:
    """一致の相手に数えてよい値（確かめた・室温付近・換算でない・SRIM の既定値でない・手で D/F にしていない）。"""
    return (p.verification in ("A", "B") and p.method not in (DERIVED_METHOD, SRIM_METHOD)
            and not far_from_room(p.temperature_K) and p.override not in NOT_RECOMMENDED and not p.needs_check)


def _rel(a: float, b: float) -> float:
    return abs(a - b) / abs(b) if b else float("inf")


def grade_one(x: GradeInput, peers: list[GradeInput]) -> tuple[str, str]:
    """peers は同じ group の（x 以外の）値。理由は今の言語の文で、コード（.coded）も持つ（表示は reason_text）。"""
    if x.needs_check:
        return "D", coded("cand.reason.needs_check", why=x.needs_check)
    if x.override in GRADES:
        return x.override, x.override_reason or coded("cand.reason.override")
    if far_from_room(x.temperature_K):
        return "D", coded("cand.reason.far_temp", t=f"{x.temperature_K:.0f}")
    if x.method == DERIVED_METHOD:
        return "D", coded("cand.reason.derived")
    if x.verification not in ("A", "B"):
        return "D", coded("cand.reason.excerpt" if x.verification == "C" else "cand.reason.no_verification")
    others = [p for p in peers if p.source != x.source and _peer_ok(p)]
    if x.check_wrong:
        refs = [p.value for p in others if p.verification == "A"]
        if refs:
            m = median(refs)
            d = _rel(x.value, m)
            if d > WRONG:
                return "F", coded("cand.reason.wrong", m=f"{m:g}", d=f"{d * 100:.0f}")
    if x.method == SRIM_METHOD:
        return "C", coded("cand.reason.srim_default")
    if x.verification == "B":
        return "C", coded("cand.reason.via_citation")
    n05 = len({p.source for p in others if _rel(p.value, x.value) <= AGREE_S})
    n1 = len({p.source for p in others if _rel(p.value, x.value) <= AGREE_A})
    if x.method in TOP_METHODS and n05 >= 2:
        return "S", coded_n("cand.reason.top_evaluated" if x.method == "evaluated" else "cand.reason.top_xray", n05)
    if x.method in A_METHODS and n1 >= 1:
        return "A", coded_n("cand.reason.agree", n1)
    return "B", coded("cand.reason.checked")


def grade_all(items: list[GradeInput]) -> list[tuple[str, str]]:
    by_group: dict[tuple, list[int]] = {}
    for i, x in enumerate(items):
        by_group.setdefault(x.group, []).append(i)
    return [grade_one(x, [items[j] for j in by_group[x.group] if j != i]) for i, x in enumerate(items)]


def migrate_grade(old: str) -> str:
    """旧版（R36: SS・S・A・B・C・F）の文字を今の文字にする。空や知らない文字はそのまま。"""
    return LEGACY_GRADES.get(old, old)


def label(grade: str) -> str:
    """おすすめ度の名前（今の言語）。知らない文字・空は空。"""
    return i18n.t(GRADE_KEY[grade]) if grade in GRADE_KEY else ""


def criteria() -> list[tuple[str, str]]:
    """おすすめ度の基準 [(文字, 文)]（今の言語）。"""
    return [(g, i18n.t(k)) for g, k in GRADE_CRITERIA_KEY]


def reason_text(reason) -> str:
    """おすすめ度の理由を今の言語で（読み込んだ時の言語で作った理由も、コードから作り直す）。データの文字列はそのまま。"""
    return render(reason.coded) if isinstance(reason, CodedStr) else str(reason or "")


def grade_badge(grade: str, reason) -> str:
    """読み上げ用の文。"""
    return i18n.t("cand.grade.badge", grade=grade, name=label(grade), reason=reason_text(reason))
