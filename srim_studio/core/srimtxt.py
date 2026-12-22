"""SRIM-2013 の出力テキスト（表）の読み取りと、数値の書き方。"""
import re

import numpy as np

from srim_studio import i18n

_SUP = str.maketrans("0123456789-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻")


def fmt_sci(value: float) -> str:
    """ファイル用: 普通の指数表記、有効数字 5 桁（例 3.5359E-03）。"""
    return f"{value:.4E}"


def fmt_display(value: float, digits: int = 3) -> str:
    """画面用: 3.10 × 10⁻³。指数 0〜3 は指数なし（3 桁区切り）。"""
    if value == 0:
        return "0"
    mant, exp_s = f"{value:.{digits - 1}e}".split("e")
    exp = int(exp_s)
    if 0 <= exp <= 3:
        decimals = max(digits - 1 - exp, 0)
        return f"{float(f'{value:.{digits - 1}e}'):,.{decimals}f}"
    return f"{mant} × 10{str(exp).translate(_SUP)}"


def is_table_row(line: str) -> bool:
    """空白区切りのトークンがすべて数値で 2 個以上なら表の行。"""
    tokens = line.split()
    if len(tokens) < 2:
        return False
    try:
        for t in tokens:
            float(t)
    except ValueError:
        return False
    return True


def parse_table(text: str) -> np.ndarray:
    """表の行だけを (行, 列) の配列にする。"""
    rows = [[float(t) for t in ln.split()] for ln in text.splitlines() if is_table_row(ln)]
    return np.array(rows, dtype=float)


def read_total_ions(text: str) -> float:
    """`Total Ions calculated =30000.00` の値。"""
    m = re.search(r"Total Ions calculated\s*=\s*([0-9.eE+-]+)", text)
    if not m:
        raise ValueError(i18n.t("run.srimtxt.total_missing"))
    return float(m.group(1))
