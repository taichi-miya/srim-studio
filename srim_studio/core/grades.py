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

GRADES = ("S", "A", "B", "C", "D", "F")
GRADE_RANK = {g: i for i, g in enumerate(GRADES)}
RECOMMENDABLE = frozenset({"S", "A", "B", "C"})
NOT_RECOMMENDED = frozenset({"D", "F"})
GRADE_JA = {"S": "とてもおすすめ", "A": "おすすめ", "B": "使える", "C": "引用経由", "D": "参考", "F": "おすすめしない"}
# i の札の「おすすめ度の基準」（チュートリアル 1-4。判定の順は上の説明と _grade の決まり）
GRADE_CRITERIA_JA = [
    ("S", "原文で確かめた評価値・X 線密度で、ほかの独立な 2 件以上と 0.5 % 以内で合う"),
    ("A", "原文で確かめた測定値・便覧・製品の値で、ほかの独立な 1 件以上と 1 % 以内で合う"),
    ("B", "原文で確かめた値（上の一致は無い。計算値・論文で使われた値は B まで）"),
    ("C", "信頼できる引用を通して確かめた値、または SRIM の既定値"),
    ("D", "要確認・室温から遠い温度・換算した値・原文を確かめていない値"),
    ("F", "同じ相の確かな値と 5 % 以上違う密度"),
]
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
    """peers は同じ group の（x 以外の）値。"""
    if x.needs_check:
        return "D", f"要確認：{x.needs_check}"
    if x.override in GRADES:
        return x.override, x.override_reason or "手で決めたおすすめ度"
    if far_from_room(x.temperature_K):
        return "D", f"室温から遠い温度（{x.temperature_K:.0f} K）での値。室温の試料には使わない"
    if x.method == DERIVED_METHOD:
        return "D", "文献の数値から換算した値"
    if x.verification not in ("A", "B"):
        return "D", ("検索の抜粋だけで、原文を確かめていない値" if x.verification == "C"
                     else "確度が記録されていない値")
    others = [p for p in peers if p.source != x.source and _peer_ok(p)]
    if x.check_wrong:
        refs = [p.value for p in others if p.verification == "A"]
        if refs:
            m = median(refs)
            d = _rel(x.value, m)
            if d > WRONG:
                return "F", f"同じ相の確かな値（{m:g}）と {d * 100:.0f}% 違う"
    if x.method == SRIM_METHOD:
        return "C", "SRIM の既定値（値のもとの出典は SRIM に書かれていない）"
    if x.verification == "B":
        return "C", "原文は未確認で、信頼できる引用を経由して確かめた値"
    n05 = len({p.source for p in others if _rel(p.value, x.value) <= AGREE_S})
    n1 = len({p.source for p in others if _rel(p.value, x.value) <= AGREE_A})
    if x.method in TOP_METHODS and n05 >= 2:
        kind = "評価値" if x.method == "evaluated" else "精密な構造からの X 線密度"
        return "S", f"{kind}。原文で確かめ、独立な {n05} 件の値と 0.5% 以内で一致"
    if x.method in A_METHODS and n1 >= 1:
        return "A", f"原文で確かめ、独立な {n1} 件の値と 1% 以内で一致"
    return "B", "原文で確かめた値（独立な値との一致は確かめられない）"


def grade_all(items: list[GradeInput]) -> list[tuple[str, str]]:
    by_group: dict[tuple, list[int]] = {}
    for i, x in enumerate(items):
        by_group.setdefault(x.group, []).append(i)
    return [grade_one(x, [items[j] for j in by_group[x.group] if j != i]) for i, x in enumerate(items)]


def migrate_grade(old: str) -> str:
    """旧版（R36: SS・S・A・B・C・F）の文字を今の文字にする。空や知らない文字はそのまま。"""
    return LEGACY_GRADES.get(old, old)


def grade_badge_ja(grade: str, reason: str) -> str:
    """読み上げ用の文。"""
    return f"おすすめ度 {grade}（{GRADE_JA.get(grade, '')}）。{reason}"
