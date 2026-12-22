"""SRIM ATOMDATA の読み込みと化学式の解析。"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from srim_studio import i18n

SYMBOLS = frozenset(
    "H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn "
    "Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba "
    "La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi "
    "Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr "
    "Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og".split()
)


@dataclass(frozen=True)
class Element:
    z: int
    symbol: str
    name: str
    mai_mass: float
    natural_weight: float
    density: float
    heat_subl: float


class FormulaError(ValueError):
    """化学式を解釈できないときの例外（メッセージは今の言語）。"""


def load_atomdata(path: Path) -> dict[str, Element]:
    """SRIM の Data/ATOMDATA を読む。先頭 2 行はヘッダー。"""
    elements: dict[str, Element] = {}
    lines = Path(path).read_text(encoding="ascii", errors="replace").splitlines()
    for line in lines[2:]:
        p = line.split()
        if len(p) < 10:
            continue
        # Nb, symbol, name, MAI Mass(整数), MAI Weight, Natural Weight, Density, AtomicDensity, Fermi, HeatSubl
        e = Element(
            z=int(p[0]), symbol=p[1], name=p[2], mai_mass=float(p[4]),
            natural_weight=float(p[5]), density=float(p[6]), heat_subl=float(p[9]),
        )
        elements[e.symbol] = e
    return elements


_TOKEN = re.compile(r"([A-Z][a-z]?)|(\d+(?:\.\d+)?|\.\d+)|([()])")


def parse_formula(formula: str) -> dict[str, float]:
    """化学式を {元素記号: 原子数} に変換する。括弧・小数に対応。"""
    s = unicodedata.normalize("NFKC", formula).strip()
    if not s:
        raise FormulaError(i18n.t("cand.formula.empty"))
    tokens: list[tuple[str, str]] = []
    pos = 0
    while pos < len(s):
        m = _TOKEN.match(s, pos)
        if not m:
            raise FormulaError(i18n.t("cand.formula.bad_char", ch=s[pos]))
        if m.group(1):
            tokens.append(("el", m.group(1)))
        elif m.group(2):
            tokens.append(("num", m.group(2)))
        else:
            tokens.append(("par", m.group(3)))
        pos = m.end()

    i = 0

    def number() -> float:
        nonlocal i
        if i < len(tokens) and tokens[i][0] == "num":
            i += 1
            return float(tokens[i - 1][1])
        return 1.0

    def group(depth: int) -> dict[str, float]:
        nonlocal i
        out: dict[str, float] = {}
        while i < len(tokens):
            kind, val = tokens[i]
            if kind == "el":
                if val not in SYMBOLS:
                    raise FormulaError(i18n.t("cand.formula.unknown_element", val=val))
                i += 1
                out[val] = out.get(val, 0.0) + number()
            elif val == "(":
                i += 1
                inner = group(depth + 1)
                mult = number()
                for k, v in inner.items():
                    out[k] = out.get(k, 0.0) + v * mult
            elif val == ")":
                if depth == 0:
                    raise FormulaError(i18n.t("cand.formula.unmatched_close"))
                i += 1
                return out
            else:
                raise FormulaError(i18n.t("cand.formula.bad_number"))
        if depth > 0:
            raise FormulaError(i18n.t("cand.formula.unclosed"))
        return out

    return group(0)
