"""ツアーの「進む条件」の小さな式（docs/design/tutorial.md §3.3）。eval は使わず、比較・and・or・not・in・⊆ だけを読む。

書き方の例：
  practice.layers[0].thickness_um == 2.0 ± 0.0005 and practice.preview.ok
  analysis.phi == 1e16 ± 0.5%
  ui.inspector.focus == ["density", 0]
  {"peak", "damage_layer"} ⊆ analysis.regions_visited and analysis.selected_region == "damage_layer"
  "C" in practice.elements

値の道（practice.layers[0]）は dict・list をたどる。無い道は None。None との大小の比較は偽。
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

_TOKEN = re.compile(r"""
    (?P<ws>\s+)
  | (?P<num>[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)
  | (?P<str>"[^"]*"|'[^']*')
  | (?P<op>==|!=|<=|>=|<|>|±|⊆|%)
  | (?P<punct>[()\[\]{},.])
  | (?P<name>[A-Za-z_][A-Za-z0-9_\-]*)
""", re.X)
KEYWORDS = {"and", "or", "not", "in", "true", "false", "none"}


class CondError(ValueError):
    """式を読めない（章の定義の誤り）。"""


@dataclass(frozen=True)
class Tok:
    kind: str
    text: str


def tokenize(s: str) -> list[Tok]:
    out, pos = [], 0
    while pos < len(s):
        m = _TOKEN.match(s, pos)
        if not m:
            raise CondError(f"読めない文字: {s[pos:pos + 12]!r}")  # i18n: keep 開発者向け
        pos = m.end()
        kind = m.lastgroup
        if kind == "ws":
            continue
        text = m.group()
        if kind == "name" and text in KEYWORDS:
            kind = "kw"
        out.append(Tok(kind, text))
    return out


class _Parser:
    def __init__(self, toks: list[Tok]):
        self.t, self.i = toks, 0

    def peek(self, k: int = 0) -> Tok | None:
        j = self.i + k
        return self.t[j] if j < len(self.t) else None

    def take(self, text: str | None = None) -> Tok:
        tok = self.peek()
        if tok is None or (text is not None and tok.text != text):
            raise CondError(f"{text!r} が要ります（{tok.text if tok else '終わり'}）")  # i18n: keep 開発者向け
        self.i += 1
        return tok

    def at(self, text: str) -> bool:
        tok = self.peek()
        return tok is not None and tok.text == text

    def parse(self):
        node = self.or_()
        if self.peek() is not None:
            raise CondError(f"余分な語: {self.peek().text!r}")  # i18n: keep 開発者向け
        return node

    def or_(self):
        node = self.and_()
        while self.at("or"):
            self.take()
            node = ("or", node, self.and_())
        return node

    def and_(self):
        node = self.not_()
        while self.at("and"):
            self.take()
            node = ("and", node, self.not_())
        return node

    def not_(self):
        if self.at("not"):
            self.take()
            return ("not", self.not_())
        return self.cmp()

    def cmp(self):
        left = self.value()
        tok = self.peek()
        if tok is not None and tok.text in ("==", "!=", "<", "<=", ">", ">=", "in", "⊆"):
            op = self.take().text
            right = self.value()
            tol = None
            if self.at("±"):
                self.take()
                tv = self.value()
                pct = False
                if self.at("%"):
                    self.take()
                    pct = True
                tol = (tv, pct)
            return ("cmp", op, left, right, tol)
        return ("truth", left)

    def value(self):
        tok = self.peek()
        if tok is None:
            raise CondError("値がありません")  # i18n: keep 開発者向け
        if tok.kind == "num":
            self.take()
            return ("lit", float(tok.text))
        if tok.kind == "str":
            self.take()
            return ("lit", tok.text[1:-1])
        if tok.kind == "kw" and tok.text in ("true", "false", "none"):
            self.take()
            return ("lit", {"true": True, "false": False, "none": None}[tok.text])
        if tok.text == "(":
            self.take()
            node = self.or_()
            self.take(")")
            return node
        if tok.text in ("[", "{"):
            close = "]" if tok.text == "[" else "}"
            self.take()
            items = []
            while not self.at(close):
                items.append(self.value())
                if not self.at(close):
                    self.take(",")
            self.take(close)
            return ("list" if close == "]" else "set", items)
        if tok.kind == "name":
            return self.path()
        raise CondError(f"値として読めない: {tok.text!r}")  # i18n: keep 開発者向け

    def path(self):
        parts = [self.take().text]
        while True:
            if self.at("."):
                self.take()
                tok = self.take()
                if tok.kind not in ("name", "kw"):
                    raise CondError(f"道の名前が要ります: {tok.text!r}")  # i18n: keep 開発者向け
                parts.append(tok.text)
            elif self.at("["):
                self.take()
                tok = self.take()
                if tok.kind == "num":
                    parts.append(int(float(tok.text)))
                elif tok.kind == "str":
                    parts.append(tok.text[1:-1])
                else:
                    raise CondError(f"添字が読めない: {tok.text!r}")  # i18n: keep 開発者向け
                self.take("]")
            else:
                return ("path", tuple(parts))


def parse(text: str):
    """式を木にする。読めなければ CondError。"""
    return _Parser(tokenize(text)).parse()


def paths(node) -> list[tuple]:
    """式に出てくる道（状態のキー）の一覧（章の定義の検査用）。"""
    out = []
    if node[0] == "path":
        out.append(node[1])
    for x in node[1:]:
        if isinstance(x, tuple) and x and isinstance(x[0], str):
            out += paths(x)
        elif isinstance(x, list):
            for y in x:
                out += paths(y)
    return out


def lookup(state, parts: tuple):
    cur = state
    for p in parts:
        if isinstance(cur, dict):
            cur = cur.get(p) if not isinstance(p, int) else cur.get(p, cur.get(str(p)))
        elif isinstance(cur, (list, tuple)) and isinstance(p, int):
            cur = cur[p] if -len(cur) <= p < len(cur) else None
        else:
            return None
        if cur is None:
            return None
    return cur


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def _eq(a, b) -> bool:
    if _num(a) and _num(b):
        return float(a) == float(b)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_eq(x, y) for x, y in zip(a, b))
    return a == b


def _val(node, state):
    k = node[0]
    if k == "lit":
        return node[1]
    if k == "path":
        return lookup(state, node[1])
    if k == "list":
        return [_val(x, state) for x in node[1]]
    if k == "set":
        return [_val(x, state) for x in node[1]]
    return evaluate(node, state)


def evaluate(node, state) -> bool:
    k = node[0]
    if k == "or":
        return evaluate(node[1], state) or evaluate(node[2], state)
    if k == "and":
        return evaluate(node[1], state) and evaluate(node[2], state)
    if k == "not":
        return not evaluate(node[1], state)
    if k == "truth":
        return bool(_val(node[1], state))
    if k != "cmp":
        return bool(_val(node, state))
    _, op, ln, rn, tol = node
    a, b = _val(ln, state), _val(rn, state)
    if op == "in":
        return isinstance(b, (list, tuple, set, dict, str)) and a in b
    if op == "⊆":
        return isinstance(a, list) and isinstance(b, (list, tuple, set)) and all(x in b for x in a)
    if tol is not None:
        if not (_num(a) and _num(b)):
            return False
        tv = _val(tol[0], state)
        width = abs(float(b)) * float(tv) / 100 if tol[1] else float(tv)
        close = abs(float(a) - float(b)) <= width + 1e-12 * max(1.0, abs(float(b)))
        return close if op == "==" else (not close) if op == "!=" else False
    if op == "==":
        return _eq(a, b)
    if op == "!=":
        return not _eq(a, b)
    if not (_num(a) and _num(b)):
        return False
    a, b = float(a), float(b)
    return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]


def check(text: str, state) -> bool:
    """式 text を状態 state で評価する。"""
    return evaluate(parse(text), state)
