"""並列実行した SRIM-2013 のチャンク出力を 1 組のファイルに合算する。"""
import math
import os
import re
import shutil
import threading
from pathlib import Path

import numpy as np

from srim_studio.core.messages import CodedError, msg
from srim_studio.core.srimtxt import fmt_sci, is_table_row, parse_table

CRLF = "\r\n"
EVENTS_ONLY_FILES = frozenset({"TRANSMIT.TXT", "BACKSCAT.TXT", "TDATA.TXT"})
EVENT_FILES = {"COLLISON.TXT", "EXYZ.TXT", "BACKSCAT.TXT", "TRANSMIT.TXT", "SPUTTER.TXT", "TRIMOUT.TXT", "RANGE_3D.TXT"}

# 「204347.E-01」「0000.00E+00」「1620」のような SRIM の数値表記
_NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
_RANGE_RE = re.compile(
    rf"^(\s*Ion\s+(?:Average|Lateral|Radial)\s+Range\s*=\s*)({_NUM})(\s*A\s+Straggling\s*=\s*)({_NUM})(\s*A.*)$"
)
_TOTAL_RE = re.compile(rf"^(\s*Total Ions calculated\s*=\s*)({_NUM})(.*)$")
# 1 イオンあたりの量。フルカスケードでは Displacements / Replacement Collisions も出るので同じくイオン数で重み付き平均
_PER_ION_NAMES = r"Total Target (?:Vacancies|Displacements|Replacement Collisions)"
_PER_ION_RE = re.compile(rf"^(\s*{_PER_ION_NAMES}\s*=\s*)({_NUM})(.*)$")
_SKEW_RE = re.compile(rf"^(\s*Range Skewne-\s*=\s*)({_NUM})(.*)$")
_KURT_RE = re.compile(rf"^(\s*Range Kurtosis\s*=\s*)({_NUM})(.*)$")
_LABELS = (
    (re.compile(r"\s*Total Ions calculated"), "total", _TOTAL_RE),
    (re.compile(rf"\s*{_PER_ION_NAMES}"), "vac", _PER_ION_RE),
    (re.compile(r"\s*Ion\s+(?:Average|Lateral|Radial)\s+Range"), "range", _RANGE_RE),
    (re.compile(r"\s*Range Skewne-"), "skew", _SKEW_RE),
    (re.compile(r"\s*Range Kurtosis"), "kurt", _KURT_RE),
)
_COUNT_RE = {
    label: re.compile(rf"({label} Ions =\s*)(\d+(?:\.\d+)?)?")
    for label in ("Transmitted", "Backscattered")
}
# LATERAL.txt の表: 深さ, 横方向射影飛程(平均), 射影 Straggling(RMS), 動径飛程(平均), 動径 Straggling(SD)
_LATERAL_MEAN_SD = ((1, 2), (3, 4))


class MergeError(CodedError):
    """合算できない。コード（saved.run.merge.*）と差し込みを運ぶ。文そのものを渡してもよい（そのまま出る）。"""


def _lines(text: str) -> list:
    """改行コードだけで分割する（SRIM の文字化け対策で str.splitlines は使わない）。"""
    parts = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if parts and parts[-1] == "":
        parts.pop()
    return parts


def _check_ions(texts: list, ions: list) -> None:
    if not texts or len(texts) != len(ions):
        raise MergeError("run.merge.count_mismatch")
    if any(n <= 0 for n in ions):
        raise MergeError("run.merge.ions_positive")


def pooled_moments(n: list, mean: list, sd: list) -> tuple:
    """チャンクごとの (重み, 平均, 標準偏差) から全体の (平均, 標準偏差) を求める。
    σ² = Σnᵢ(σᵢ²+μᵢ²)/N − μ²（桁落ちしない同値の形で計算）。"""
    if not n or not (len(n) == len(mean) == len(sd)):
        raise MergeError("run.merge.pooled_args")
    total = float(sum(n))
    if total <= 0:
        raise MergeError("run.merge.ions_zero")
    mu = sum(ni * m for ni, m in zip(n, mean)) / total
    var = sum(ni * (s * s + (m - mu) ** 2) for ni, m, s in zip(n, mean, sd)) / total
    return mu, math.sqrt(max(var, 0.0))


def _wmean(weights: list, values: list) -> float:
    return sum(w * v for w, v in zip(weights, values)) / float(sum(weights))


def _rms(weights: list, sds: list) -> float:
    return math.sqrt(sum(w * s * s for w, s in zip(weights, sds)) / float(sum(weights)))


def _fail(label: str, idx: int, chunk: int, line: str) -> MergeError:
    return MergeError("run.merge.bad_format", label=label, line_no=idx + 1, chunk=chunk, line=line.strip())


def _match_all(rx, lines: list, label: str, idx: int):
    ms = [rx.match(ln) for ln in lines]
    if any(m is None for m in ms):
        bad = ms.index(None)
        raise _fail(label, idx, bad + 1, lines[bad])
    return ms


def _skew_text(v: float) -> str:
    return ("-" if v < 0 else "") + f"{abs(v):08.4f}"


def _check_totals(chunks: list, ions: list, label: str) -> None:
    """各チャンクの Total Ions calculated が渡されたイオン数と合うか確かめる。"""
    for k, (c, n) in enumerate(zip(chunks, ions), start=1):
        for ln in c:
            if re.match(r"\s*Total Ions calculated", ln):
                m = _TOTAL_RE.match(ln)
                if m is None:
                    raise MergeError("run.merge.total_unreadable", label=label, chunk=k, line=ln.strip())
                if abs(float(m.group(2)) - n) > 0.5:
                    raise MergeError("run.merge.total_mismatch", label=label, chunk=k,
                                     total=f"{float(m.group(2)):g}", ions=n)
                break


def _strip_block(lines: list):
    """Transmitted/Backscattered の 3 行ブロックを取り除く。(残りの行, 位置, 取り除いた行, 透過数, 後方散乱数)。"""
    for i, ln in enumerate(lines):
        if re.match(r"\s*Transmitted Ions =", ln):
            end = i + 1
            if end < len(lines) and "These are not included" in lines[end]:
                end += 1
                if end < len(lines) and not lines[end].strip():
                    end += 1
            counts = []
            for lab in ("Transmitted", "Backscattered"):
                m = _COUNT_RE[lab].search(ln)
                counts.append(float(m.group(2)) if m and m.group(2) else 0.0)
            return lines[:i] + lines[end:], i, lines[i:end], counts[0], counts[1]
    return lines, None, [], 0.0, 0.0


def _set_count(line: str, lab: str, value: float) -> str:
    text = str(int(value)) if value == int(value) else str(value)
    return _COUNT_RE[lab].sub(lambda m: m.group(1) + text, line, count=1)


def _reinsert_block(out: list, blocks: list) -> list:
    """合計が 0 でなければ、最初にブロックを持っていたチャンクの位置に合計つきで戻す。"""
    trans = sum(b[3] for b in blocks)
    back = sum(b[4] for b in blocks)
    if trans + back <= 0:
        return out
    pos, block = next((b[1], b[2]) for b in blocks if b[1] is not None)
    block = list(block)
    if trans > 0:
        block[0] = _set_count(block[0], "Transmitted", trans)
    if back > 0:
        block[0] = _set_count(block[0], "Backscattered", back)
    return out[:pos] + block + out[pos:]


class _Table:
    """表のファイル 1 チャンク分を読んだもの（合算の前半。チャンクが終わるたびに作れる）。
    lines は全行、stripped は _strip_block の結果、flags・rows は stripped の各行が表の行か・その数値。"""
    __slots__ = ("lines", "sig", "stripped", "flags", "rows", "_tab", "_text")

    def __init__(self, text: str):
        self._text = text
        self.lines = _lines(text)
        self.sig = _signature(self.lines)
        self.stripped = _strip_block(self.lines)
        self.flags = [is_table_row(ln) for ln in self.stripped[0]]
        self.rows = [[float(t) for t in ln.split()] if f else None for ln, f in zip(self.stripped[0], self.flags)]
        self._tab = None

    def table(self) -> np.ndarray:
        """parse_table(本文)（LATERAL の重みに使う RANGE.txt の表）。"""
        if self._tab is None:
            self._tab = parse_table(self._text)
        return self._tab


def _merge_lines(chunks: list, ions: list, label: str, rows_fn) -> list:
    """先頭チャンクを雛形に行ごとに合算する。chunks は _Table のリスト。rows_fn(b, rows) は第 2 列以降の値のリストを返す。"""
    n_lines = len(chunks[0].stripped[0])
    for i, c in enumerate(chunks[1:], start=2):
        if len(c.stripped[0]) != n_lines:
            raise MergeError("run.merge.rows_differ", label=label, first=n_lines, chunk=i, other=len(c.stripped[0]))
    total = sum(ions)
    out = []
    b = 0
    for idx in range(n_lines):
        col = [c.stripped[0][idx] for c in chunks]
        flags = [c.flags[idx] for c in chunks]
        if all(flags):
            rows = [c.rows[idx] for c in chunks]
            width = len(rows[0])
            if any(len(r) != width for r in rows):
                raise MergeError("run.merge.cols_differ", label=label, line_no=idx + 1)
            if any(r[0] != rows[0][0] for r in rows):
                raise MergeError("run.merge.depth_differ", label=label, line_no=idx + 1)
            vals = [rows[0][0]] + list(rows_fn(b, rows))
            b += 1
            out.append("  ".join(fmt_sci(v).rjust(12) for v in vals))
            continue
        if any(flags):
            raise MergeError("run.merge.rowkind_differ", label=label, line_no=idx + 1)
        tmpl = col[0]
        kind = next(((k, rx) for pat, k, rx in _LABELS if pat.match(tmpl)), None)
        if kind is None:
            out.append(tmpl)
            continue
        k, rx = kind
        ms = _match_all(rx, col, label, idx)  # 書式が違えば例外（雛形のまま写さない）
        m0 = ms[0]
        if k == "total":
            out.append(f"{m0.group(1)}{total:.2f}{m0.group(3)}")
        elif k == "vac":
            names = [m.group(1).split("=")[0].strip() for m in ms]
            if any(nm != names[0] for nm in names):
                bad = next(i for i, nm in enumerate(names) if nm != names[0])
                raise _fail(label, idx, bad + 1, col[bad])
            v = _wmean(ions, [float(m.group(2)) for m in ms])
            out.append(f"{m0.group(1)}{v:.1f}{m0.group(3)}")
        elif k == "range":
            means = [float(m.group(2)) for m in ms]
            sds = [float(m.group(4)) for m in ms]
            mu, sd = pooled_moments(ions, means, sds)
            if re.search(r"Ion\s+Lateral", m0.group(1)):  # 横方向の Straggling は符号つき変位の RMS（平均まわりの SD ではない）
                sd = _rms(ions, sds)
            out.append(f"{m0.group(1).rstrip()}{fmt_sci(mu).rjust(12)}{m0.group(3).rstrip()}{fmt_sci(sd).rjust(12)}{m0.group(5)}")
        else:  # skew / kurt
            v = _wmean(ions, [float(m.group(2)) for m in ms])
            out.append(f"{m0.group(1)}{_skew_text(v)}{m0.group(3)} (averaged over runs)")
    return out


# 規則 7：ターゲット・ビームの違うチャンクを黙って合算しない。見出しのうち条件を表す行だけを比べる
# （合計値などチャンクごとに違ってよい行は比べない）。
_SIG_ION_RE = re.compile(r"^\s*Ion\s*=\s*(\S+)\s+Energy\s*=\s*(.+?)\s*$")
_SIG_CALC_RE = re.compile(r"TRIM Calc\.\s*=\s*(.+?)\s*=*\s*$")
_SIG_MODE_RE = re.compile(r"^\s*Recoil/Damage Calculations made with\s+(.+?)\s*$")
_SIG_LAYER_RE = re.compile(r"^\s*Layer\s+(\d+)\s*:\s*(.*?)\s*$")
_SIG_WIDTH_RE = re.compile(r"^\s*Layer Width\s*=\s*(.+?)\s*$")
_SIG_DENS_RE = re.compile(r"^\s*Layer\s*#\s*(\d+)-\s*Density\s*=\s*(.+?)\s*$")
_SIG_ELEM_RE = re.compile(r"^\s*Layer\s*#\s*(\d+)-\s*([A-Za-z]+)\s*=\s*(.+?Atomic Percent.*?)\s*$")


def _signature(lines: list) -> dict:
    """見出しのうちターゲット・ビームを表す行を {項目（コードのタプル）: 値} にする（表の行は見ない）。項目の名前は _item_label。"""
    sig = {}
    widths = 0
    for ln in lines:
        if is_table_row(ln):
            continue
        if m := _SIG_ION_RE.match(ln):
            sig[("ion",)], sig[("energy",)] = m.group(1), " ".join(m.group(2).split())
        elif m := _SIG_CALC_RE.search(ln):
            sig[("calc",)] = " ".join(m.group(1).split())
        elif m := _SIG_MODE_RE.match(ln):
            sig[("mode",)] = " ".join(m.group(1).split())
        elif m := _SIG_LAYER_RE.match(ln):
            sig[("layer_name", int(m.group(1)))] = m.group(2)
        elif m := _SIG_WIDTH_RE.match(ln):
            widths += 1
            sig[("layer_width", widths)] = " ".join(m.group(1).split())
        elif m := _SIG_DENS_RE.match(ln):
            sig[("layer_density", int(m.group(1)))] = " ".join(m.group(2).split())
        elif m := _SIG_ELEM_RE.match(ln):
            sig[("layer_elem", int(m.group(1)), m.group(2))] = " ".join(m.group(3).split())
    return sig


def _item_label(key: tuple) -> dict:
    """_signature の項目を、文に差し込む名前（コード）にする。"""
    code, *rest = key
    names = {"layer_name": "n", "layer_width": "n", "layer_density": "n"}
    if code == "layer_elem":
        return msg("run.merge.item.layer_elem", n=rest[0], elem=rest[1])
    return msg(f"run.merge.item.{code}", **({names[code]: rest[0]} if code in names else {}))


def _check_same_target(sigs: list, label: str) -> None:
    """sigs は各チャンクの _signature。"""
    ref = sigs[0]
    for k, mine in enumerate(sigs[1:], start=2):
        for key in list(ref) + [x for x in mine if x not in ref]:
            a, b = ref.get(key), mine.get(key)
            if a != b:
                raise MergeError("run.merge.sig_differs", label=label, chunk=k, item=_item_label(key),
                                 a=msg("run.merge.none") if a is None else a, b=msg("run.merge.none") if b is None else b)


_TRIM_IN_NAMED = {  # 行頭の見出し → 値の行の各欄の名前。None の欄（イオン数・種）はチャンクごとに違ってよい
    "Ion:": ("Z", "Mass [amu]", "Energy [keV]", "Angle [degrees]", None, "Bragg Corr", "AutoSave Number"),
    "Cascades": ("Cascades", None, "Reminders"),
}
_TRIM_IN_HEAD_RE = re.compile(r'^(?!Atom\b|Number\s|"|\d+\s+")(?=.*[A-Za-z]{4,})')


def check_trim_in(texts: list) -> None:
    """各チャンクの TRIM.IN が、イオン数と乱数の種のほかは同じか確かめる。違えば項目を名指しで MergeError。"""
    chunks = [[" ".join(ln.split()) for ln in _lines(t)] for t in texts]
    ref = chunks[0]
    for k, c in enumerate(chunks[1:], start=2):
        for i in range(max(len(ref), len(c))):
            a = ref[i] if i < len(ref) else msg("run.merge.none")
            b = c[i] if i < len(c) else msg("run.merge.none")
            head = next((ref[j] for j in range(min(i, len(ref)) - 1, -1, -1) if _TRIM_IN_HEAD_RE.match(ref[j])), None)
            names = next((v for p, v in _TRIM_IN_NAMED.items() if head and head.startswith(p)), None)
            if names and i < len(ref) and i < len(c) and ref[i - 1] == head:
                ta, tb = a.split(), b.split()
                if len(ta) == len(tb):
                    for j, (x, y) in enumerate(zip(ta, tb)):
                        if x != y and not (j < len(names) and names[j] is None):
                            name = names[j] if j < len(names) else msg("run.merge.field_n", n=j + 1)
                            raise MergeError("run.merge.trim_in_differs", chunk=k, item=name, a=x, b=y)
                    continue
            if a != b:
                name = head if head else msg("run.merge.line_n", n=i + 1)
                raise MergeError("run.merge.trim_in_differs", chunk=k, item=name, a=a, b=b)


def _prepare(tables: list, ions: list, label: str) -> list:
    """tables（_Table）の条件・イオン数を確かめる。表の行の合算は _merge_lines。"""
    _check_ions(tables, ions)
    _check_same_target([t.sig for t in tables], label)  # 行数・列数より先に（層や元素の数の違いを名指しするため）
    _check_totals([t.lines for t in tables], ions, label)
    return [t.stripped for t in tables]


def merge_file(texts: list, ions: list, name: str = "") -> str:
    """1 種類の出力ファイルを合算する。ヘッダーは先頭チャンクが雛形。"""
    _check_ions(texts, ions)
    return _merge_tables([_Table(t) for t in texts], ions, name)


def _merge_tables(tables: list, ions: list, name: str = "") -> str:
    label = name or msg("run.merge.label_file")
    blocks = _prepare(tables, ions, label)

    def weighted(_b, rows):
        return [_wmean(ions, [r[j] for r in rows]) for j in range(1, len(rows[0]))]

    out = _reinsert_block(_merge_lines(tables, ions, label, weighted), blocks)
    return CRLF.join(out) + CRLF


def _close(a: float, b: float) -> bool:
    """np.isclose(a, b, rtol=1e-5, atol=0) と同じ判定（スカラー。1 ビンずつ呼ぶので numpy を通さない）。"""
    return bool(a == b or abs(a - b) <= 1e-5 * abs(b))


def merge_lateral(lateral_texts: list, range_texts: list, ions: list, name: str = "LATERAL.txt") -> str:
    """LATERAL.txt の合算。表は『その深さに止まったイオン』の統計量なので、
    各チャンクの RANGE.txt のイオン分布（第 2 列）×イオン数を重みにして平均し、射影 Straggling（第 3 列）は変位 0 まわりの RMS √(Σw·σ²/Σw)、動径 Straggling（第 5 列）は pooled_moments で合成する。"""
    _check_ions(lateral_texts, ions)
    if len(range_texts) != len(lateral_texts):
        raise MergeError("run.merge.range_chunks", name=name)
    return _merge_lateral([_Table(t) for t in lateral_texts], [_Table(t) for t in range_texts], ions, name)


def _merge_lateral(laterals: list, range_tables: list, ions: list, name: str = "LATERAL.txt") -> str:
    _check_ions(laterals, ions)
    if len(range_tables) != len(laterals):
        raise MergeError("run.merge.range_chunks", name=name)
    _check_totals([t.lines for t in range_tables], ions, "RANGE.txt")
    blocks = _prepare(laterals, ions, name)
    ranges = []
    for k, rt in enumerate(range_tables, start=1):
        tab = rt.table()
        if tab.ndim != 2 or tab.shape[1] < 2:
            raise MergeError("run.merge.range_table", chunk=k)
        ranges.append(tab)

    def lateral_rows(b, rows):
        width = len(rows[0])
        if width != 5:
            raise MergeError("run.merge.lateral_cols", name=name, cols=width)
        w = []
        for k, tab in enumerate(ranges, start=1):
            if b >= len(tab):
                raise MergeError("run.merge.lateral_step", name=name, chunk=k)
            # RANGE.txt は深さを有効数字 6 桁、LATERAL.txt は 7 桁で書く（例 122609.E-01 と 1226088.E-02）。
            # 半端なビン幅では 1e-6 では合わないので、6 桁の丸めの幅（相対 5e-6）を許す
            if not _close(tab[b, 0], rows[0][0]):
                raise MergeError("run.merge.lateral_depth", name=name, n=b + 1, chunk=k)
            w.append(tab[b, 1] * ions[k - 1])
        vals = [0.0] * (width - 1)
        if sum(w) > 0:
            for mi, si in _LATERAL_MEAN_SD:
                mu, sd = pooled_moments(w, [r[mi] for r in rows], [r[si] for r in rows])
                if mi == 1:  # 射影 Straggling は変位 0 まわりの RMS: √(Σw·σ²/Σw)
                    sd = _rms(w, [r[si] for r in rows])
                vals[mi - 1], vals[si - 1] = mu, sd
        return vals

    out = _merge_lines(laterals, ions, name, lateral_rows)
    n_rows = sum(1 for ln in out if is_table_row(ln))
    for k, tab in enumerate(ranges, start=1):  # 表の行数も一致していること
        if n_rows != len(tab):
            raise MergeError("run.merge.lateral_rows", name=name, chunk=k)
    return CRLF.join(_reinsert_block(out, blocks)) + CRLF


# イオン番号の欄（実出力の書式。docs/notes_trim_behavior.md）。ファイルごとに、データ行の先頭の欄と、行の途中の欄。
# (正規表現, ゼロ詰めか)。group(1) は欄の前、group(2) が番号。
_RX_COLLISON = re.compile(r"^([3\xb3])(\d{5})(?=[3\xb3])")      # 区切り ³（CP932 では "3"）＋ 5 桁
_RX_STB = re.compile(r"^([STB]\s*)(\d+)(?=\s)")                 # BACKSCAT/TRANSMIT/TRIMOUT/SPUTTER：`T    2  2 ...`
_RX_ION7 = re.compile(r"^()(\d{7})(?=\s)")                       # RANGE_3D・EXYZ：`0000001   1.04E+02 ...`
_RX_ANY = re.compile(r"^(\s*)(\d+)(?=\s+\S)")                   # そのほか：イオン番号で始まる行
_EV_FORMATS = {
    # 名前: (データ行, ゼロ詰め, 行の途中の欄 [(正規表現, ゼロ詰め)])
    "COLLISON.TXT": (_RX_COLLISON, True, [(re.compile(r"^(- For Ion )(\d+)(?=:)"), True),      # イオンごとの集計
                                         (re.compile(r"(Ion Numb )(\d+)(?==)"), True)]),     # カスケードの見出し（反跳つき）
    "BACKSCAT.TXT": (_RX_STB, False, []), "TRANSMIT.TXT": (_RX_STB, False, []),
    "SPUTTER.TXT": (_RX_STB, False, []), "TRIMOUT.TXT": (_RX_STB, False, []),
    "RANGE_3D.TXT": (_RX_ION7, True, []), "EXYZ.TXT": (_RX_ION7, True, []),
}
_EV_DEFAULT = (_RX_ANY, False, [])
_DATE_RE = re.compile(r"Date\s*=")   # SPUTTER・EXYZ の見出しの計算日時（チャンクごとに違ってよい）


def _shift(line: str, m, zero: bool, offset: int) -> str:
    n = int(m.group(2)) + offset
    if zero:
        return line[: m.start(2)] + str(n).zfill(len(m.group(2))) + line[m.end(2):]
    head = m.group(1).rstrip()
    span = m.end(2) - m.start(1)
    return line[: m.start(1)] + head + str(n).rjust(span - len(head)) + line[m.end(2):]


def _renumber(line: str, offset: int, fmt) -> str:
    rx, zero, inner = fmt
    m = rx.match(line)
    if m:
        return _shift(line, m, zero, offset)
    for irx, izero in inner:
        m = irx.search(line)
        if m:
            return _shift(line, m, izero, offset)
    return line


def _same_header(a: list, b: list) -> bool:
    keep = lambda ls: [ln for ln in ls if not _DATE_RE.search(ln)]  # noqa: E731
    return keep(a) == keep(b)


def _trim_blank(lines: list) -> list:
    end = len(lines)
    while end and not lines[end - 1].strip():
        end -= 1
    return lines[:end]


def merge_events(texts: list, ions: list, name: str = "") -> str:
    """イベント系ファイル: 見出しは 1 回だけ残し、各チャンクの見出しより後ろをつなぐ（イオン番号は前チャンク分だけずらす）。
    出ていくイオンが無かったチャンク（TRANSMIT・BACKSCAT でふつう）は見出しだけなので、データ行のある
    チャンクの見出しと一致することを確かめて飛ばす。一致しない（読めない書式）ならそのチャンクを名指しで失敗にする。
    COLLISON の「For All Ions to date」の平均はチャンクごとの値のまま（合算の値は merged/ の表と TDATA を見る）。"""
    _check_ions(texts, ions)
    offsets = [sum(ions[:k]) for k in range(len(ions))]
    return _merge_events([_Events(t, name, off) for t, off in zip(texts, offsets)], ions, name)


def _ev_format(name: str):
    return _EV_FORMATS.get(Path(name).name.upper(), _EV_DEFAULT) if name else _EV_DEFAULT


class _Events:
    """イベント系ファイル 1 チャンク分を読んだもの。first はイオン番号で始まる最初の行（無ければ None）、
    tail はそこから後ろをイオン番号を offset だけずらしたもの。lines は見出しの部分（first より前。データ行が無ければ全部）。"""
    __slots__ = ("lines", "first", "tail")

    def __init__(self, text: str, name: str, offset: int):
        fmt = _ev_format(name)
        self.lines = _lines(text)
        self.first = next((i for i, ln in enumerate(self.lines) if fmt[0].match(ln)), None)
        self.tail = (None if self.first is None
                     else [_renumber(ln, offset, fmt) for ln in _trim_blank(self.lines[self.first:])])
        if self.first is not None:      # 見出しの部分だけ残す（大きなイベントファイルを 2 重に持たない）
            self.lines = self.lines[:self.first]


def _merge_events(parts: list, ions: list, name: str = "") -> str:
    _check_ions(parts, ions)
    label = name or msg("run.merge.label_events")
    chunks = [p.lines for p in parts]
    first = [p.first for p in parts]
    ref_k = next((k for k, f in enumerate(first) if f is not None), None)
    header = _trim_blank(chunks[ref_k][: first[ref_k]]) if ref_k is not None else _trim_blank(chunks[0])
    for k, (c, f) in enumerate(zip(chunks, first), start=1):
        mine = _trim_blank(c if f is None else c[:f])
        if not _same_header(mine, header):
            if f is None:
                raise MergeError("run.merge.events_nodata", label=label, chunk=k)
            raise MergeError("run.merge.events_header", label=label, chunk=k, ref=ref_k + 1)
    if ref_k is None:
        return CRLF.join(header) + CRLF
    out = list(chunks[ref_k][: first[ref_k]])
    for p in parts:
        if p.tail is not None:
            out.extend(p.tail)
    return CRLF.join(out) + CRLF


def _read(path: Path) -> str:
    return path.read_bytes().decode("latin-1")  # バイトを壊さない


def _write(path: Path, text: str) -> None:
    path.write_bytes(text.encode("latin-1"))


def merge_job(chunk_dirs: list, ions: list, dest: Path, only: set | frozenset | None = None) -> list:
    """各チャンクのフォルダにある *.txt を合算して dest に書く。書いたファイル名を返す。
    only（大文字のファイル名）を渡すと、その名前のファイルだけを扱う（イオンが突き抜けると TRIM は
    Total Ions calculated を端数で書くので、表のファイルは合算できない。透過だけを見るジョブ用）。
    中身は IncrementalMerge に全チャンクを順に足して finish するのと同じ（同じコードを通る）。"""
    _check_ions(chunk_dirs, ions)
    chunk_dirs = [Path(d) for d in chunk_dirs]
    m = IncrementalMerge(ions, only)
    for i, d in enumerate(chunk_dirs):
        m.add(i, d)
    return m.finish(dest, chunk_dirs)


class IncrementalMerge:
    """チャンクが終わるたびに add(i, フォルダ) で読み込み・数値化を済ませ、最後に finish(dest) で合算して書く（案 B）。
    重い読み込み（新しく書かれたファイルを開く・行に分ける・数値にする）を最後のチャンクの後から外す。
    合算の計算（重み平均・合成した標準偏差・番号のずらし）は finish がチャンクの順に行うので、足した順に関係なく
    merge_job とバイト単位で同じになる。add はスレッドから同時に呼んでよい。"""

    def __init__(self, ions: list, only: set | frozenset | None = None):
        if not ions:
            raise MergeError("run.merge.no_chunks")
        self.ions = list(ions)
        self.only = only
        self._offsets = [sum(self.ions[:k]) for k in range(len(self.ions))]
        self._parts: list[dict | None] = [None] * len(self.ions)
        self._lock = threading.Lock()

    def _wanted(self, up: str) -> bool:
        if self.only is None or up in self.only:
            return True
        return up == "RANGE.TXT" and "LATERAL.TXT" in self.only

    def add(self, i: int, chunk_dir) -> None:
        """i 番目（0 始まり）のチャンクを読んでおく。読めなければ例外（finish が読み直す）。"""
        d = Path(chunk_dir)
        txts = list(d.glob("*.txt"))
        part = {"files": {p.name.upper() for p in txts},
                "names": sorted(p.name for p in txts if self.only is None or p.name.upper() in self.only),
                "trim_in": None, "parsed": {}}
        tin = next((p for p in d.iterdir() if p.name.upper() == "TRIM.IN"), None)
        if tin is not None:
            part["trim_in"] = _read(tin)
        for p in txts:
            up = p.name.upper()
            if not self._wanted(up):
                continue
            text = _read(p)
            if up == "TDATA.TXT":
                part["parsed"][up] = text
            elif up in EVENT_FILES:
                part["parsed"][up] = _Events(text, p.name, self._offsets[i])
            else:
                part["parsed"][up] = _Table(text)
        with self._lock:
            self._parts[i] = part

    def missing(self) -> list[int]:
        with self._lock:
            return [i for i, p in enumerate(self._parts) if p is None]

    def finish(self, dest: Path, chunk_dirs: list | None = None) -> list:
        """まだ読んでいないチャンクを chunk_dirs から読み、合算して dest に書く。書いたファイル名を返す。"""
        for i in self.missing():
            if chunk_dirs is None:
                raise MergeError("run.merge.chunk_unread", chunk=i + 1)
            self.add(i, chunk_dirs[i])
        with self._lock:
            parts = list(self._parts)
        ions = self.ions
        dest = Path(dest)
        names = parts[0]["names"]
        for name in names:
            for k, part in enumerate(parts, start=1):
                if name.upper() not in part["files"]:
                    raise MergeError("run.merge.file_missing", name=name, chunk=k)
            if name.upper() == "LATERAL.TXT":
                for k, part in enumerate(parts, start=1):
                    if "RANGE.TXT" not in part["files"]:
                        raise MergeError("run.merge.lateral_needs_range", chunk=k)
        if all(part["trim_in"] is not None for part in parts):  # 使った TRIM.IN が全チャンクにあれば、条件が同じかを先に確かめる
            check_trim_in([part["trim_in"] for part in parts])
        # いったん dest の隣の .tmp に全部書き、全部できてから dest へ移す（途中で失敗しても半端な dest を残さない）
        tmp = dest.with_name(dest.name + ".tmp")
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True)
        written = []
        try:
            for name in names:
                up = name.upper()
                got = [part["parsed"][up] for part in parts]
                if up == "TDATA.TXT":
                    merged = f"(merged by SRIM Studio: {sum(ions)} ions in {len(ions)} runs){CRLF}" + got[0]
                elif up in EVENT_FILES:
                    merged = _merge_events(got, ions, name)
                elif up == "LATERAL.TXT":
                    merged = _merge_lateral(got, [part["parsed"]["RANGE.TXT"] for part in parts], ions, name)
                else:
                    merged = _merge_tables(got, ions, name)
                _write(tmp / name, merged)
                written.append(name)
            dest.mkdir(parents=True, exist_ok=True)
            for name in written:
                os.replace(tmp / name, dest / name)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        return written
