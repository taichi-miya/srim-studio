"""合算した SRIM の表（merged/）を、列の名前と単位つきで読む（Excel の書き出し用）。

SRIM の見出し行は列がずれて読みにくいので読まず、ファイルごとに決まった名前を付ける。値は丸めない。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .srimtxt import parse_table

RAW_FILES = ("VACANCY.txt", "RANGE.txt", "IONIZ.txt", "PHONON.txt", "E2RECOIL.txt", "NOVAC.txt", "LATERAL.txt")
PER_A_ION = "1/(Å·ion)"
EV_PER_A_ION = "eV/(Å·ion)"
ION_DIST = "(atoms/cm³)/(atoms/cm²)"


@dataclass
class RawTable:
    name: str            # ファイル名（例 "VACANCY.txt"）
    columns: list[str]
    units: list[str]
    data: np.ndarray     # SRIM の値そのもの。列 0 は深さ [Å]


def _labels(elements: list[str]) -> list[str]:
    """SRIM は同じ元素でも層ごとに別の列を出す。2 つ目からは「Si (2)」のように番号を付ける。"""
    seen: dict[str, int] = {}
    out = []
    for e in elements:
        seen[e] = seen.get(e, 0) + 1
        out.append(e if seen[e] == 1 else f"{e} ({seen[e]})")
    return out


def _names(fname: str, ncols: int, full_cascade: bool, elements: list[str], synthetic: bool = False) -> list[tuple[str, str]]:
    """SRIM の見出しどおりの名前。RANGE と E2RECOIL は、K-P では反跳の合計が 1 列、Full cascade では元素ごと
    （列の数で見分ける：深さ＋イオン＋1 列なら合計）。"""
    per_el = lambda label, unit: [(f"{label} {e}", unit) for e in _labels(elements)]  # noqa: E731
    total = ncols == 3
    if synthetic:     # ディグレーダーの合成した表（合計の 1 列と、使わない 0 の列）
        if fname == "VACANCY.txt":
            return [("Vacancies (total)", PER_A_ION), ("(unused)", "")]
        return [("Ions", ION_DIST), ("(unused)", "")]
    if fname == "VACANCY.txt":
        if full_cascade:
            return [("Knock-Ons", PER_A_ION), *per_el("Vacancies", PER_A_ION)]
        return [("Vacancies by ions", PER_A_ION), ("Vacancies by recoils", PER_A_ION)]
    if fname == "RANGE.txt":
        return [("Ions", ION_DIST), *([("Recoil distribution", ION_DIST)] if total else per_el("Target atoms", ION_DIST))]
    if fname in ("IONIZ.txt", "PHONON.txt"):
        return [("Ions", EV_PER_A_ION), ("Recoils", EV_PER_A_ION)]
    if fname == "E2RECOIL.txt":
        return [("Energy from ions", EV_PER_A_ION),
                *([("Energy absorbed by recoils", EV_PER_A_ION)] if total else per_el("Energy absorbed by", EV_PER_A_ION))]
    if fname == "NOVAC.txt":
        return [("Replacement collisions", PER_A_ION)]
    if fname == "LATERAL.txt":
        return [("Lateral projected range", "Å"), ("Projected straggling", "Å"), ("Lateral radial range", "Å"),
                ("Radial straggling", "Å")]
    return []


def read_raw_tables(folder: Path, elements: list[str]) -> list[RawTable]:
    out: list[RawTable] = []
    for fname in RAW_FILES:
        path = Path(folder) / fname
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
            data = parse_table(text)
        except (OSError, ValueError):
            continue
        if data.ndim != 2 or data.shape[0] == 0:
            continue
        named = [("Depth", "Å"), *_names(fname, data.shape[1], "Knock-Ons" in text, elements,
                                                   "SRIM Studio degrader" in text)]
        named = named[: data.shape[1]] + [(f"Column {i + 1}", "") for i in range(len(named), data.shape[1])]
        out.append(RawTable(fname, [n for n, _ in named], [u for _, u in named], data))
    return out


def is_full_cascade(table: RawTable) -> bool:
    return "Knock-Ons" in table.columns
