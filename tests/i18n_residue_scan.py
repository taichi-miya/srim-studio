"""ソースに残った日本語の表示文を拾う（i18n の歯止め）。

拾うのは文字列リテラルのうち、かな・漢字を含むもの。拾わないもの：
- コメント、Python の docstring（と式文だけの文字列）
- `# i18n: keep`（Python）・`// i18n: keep`（QML/JS）を付けた行（訳してはいけない日本語。理由を同じ行に書く）
- `print(...)`・ログ（logging・log.xxx）の引数、`console.log(...)` などの行
"""
from __future__ import annotations

import ast
import io
import re
import tokenize
from pathlib import Path

# かな（ひらがな・カタカナ・長音・半角カナ）と漢字（々を含む）
JAPANESE = re.compile(r"[\u3040-\u309f\u30a0-\u30ff\u3005\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff66-\uff9f]")

PY_KEEP = re.compile(r"#\s*i18n:\s*keep")
JS_KEEP = re.compile(r"//\s*i18n:\s*keep")
JS_LOG_LINE = re.compile(r"\bconsole\.(?:log|debug|info|warn|error|trace)\s*\(")

_LOG_NAMES = {"log", "logger", "logging", "_log", "_logger", "LOG"}
_LOG_METHODS = {"debug", "info", "warning", "warn", "error", "exception", "critical", "log"}


def has_japanese(s: str) -> bool:
    return JAPANESE.search(s) is not None


# 全角の記号（全角の英数字・括弧・コロンなどと、、。・「」『』【】〜・全角の空白）。ソースの歯止めは見ない。書き出した物と locator を調べる
FULLWIDTH_PUNCT = re.compile(r"[\u3000-\u3004\u3008-\u301f\u30fb\uff01-\uff65\uffe0-\uffe6]")


def has_fullwidth_punct(s: str) -> bool:
    return FULLWIDTH_PUNCT.search(s) is not None


# ---- Python ----

def _keep_lines(src: str) -> set[int]:
    out = set()
    for tok in tokenize.generate_tokens(io.StringIO(src).readline):
        if tok.type == tokenize.COMMENT and PY_KEEP.search(tok.string):
            out.add(tok.start[0])
    return out


def _is_log_call(call: ast.Call) -> bool:
    f = call.func
    if isinstance(f, ast.Name):
        return f.id == "print"
    if isinstance(f, ast.Attribute) and f.attr in _LOG_METHODS:
        v = f.value
        return isinstance(v, ast.Name) and v.id in _LOG_NAMES
    return False


def _literal_text(node: ast.AST) -> str:
    if isinstance(node, ast.Constant):
        return node.value
    # f 文字列：差し込み以外の部分（{...} は "{}" にする）
    return "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)


def scan_python(src: str) -> list[tuple[int, str]]:
    """(行, リテラルの中身) の一覧。"""
    tree = ast.parse(src)
    keep = _keep_lines(src)
    parent: dict[ast.AST, ast.AST] = {}
    for p in ast.walk(tree):
        for c in ast.iter_child_nodes(p):
            parent[c] = p

    def exempt(node: ast.AST) -> bool:
        p = parent.get(node)
        if isinstance(p, ast.Expr):                     # docstring・式文だけの文字列
            return True
        while p is not None:
            if isinstance(p, ast.Call) and _is_log_call(p):
                return True
            p = parent.get(p)
        return False

    hits = []
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            pass
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if isinstance(parent.get(node), (ast.JoinedStr, ast.FormattedValue)):
                continue                                 # f 文字列の部分は JoinedStr でまとめて見る
        else:
            continue
        text = _literal_text(node)
        if not has_japanese(text) or exempt(node):
            continue
        if keep & set(range(node.lineno, (node.end_lineno or node.lineno) + 1)):
            continue
        hits.append((node.lineno, text))
    return sorted(hits)


# ---- QML / JS ----

_REGEX_BEFORE = set("(,=:[!&|?{};+-*%<>~^")


def _js_literals(src: str) -> list[tuple[int, str]]:
    """コメントを除いた文字列リテラル（"…" '…' `…`）を (行, 中身) で返す。正規表現リテラルは飛ばす。"""
    out = []
    i, n, line = 0, len(src), 1
    prev = ""            # 直前の空白でない字（正規表現リテラルか割り算かの見分け）
    while i < n:
        c = src[i]
        if c == "\n":
            line += 1
            i += 1
            continue
        if c.isspace():
            i += 1
            continue
        if src.startswith("//", i):
            j = src.find("\n", i)
            i = n if j < 0 else j
            continue
        if src.startswith("/*", i):
            j = src.find("*/", i + 2)
            j = n if j < 0 else j + 2
            line += src.count("\n", i, j)
            i = j
            continue
        if c in "\"'`":
            start_line, j, buf = line, i + 1, []
            while j < n and src[j] != c:
                if src[j] == "\\" and j + 1 < n:
                    buf.append(src[j:j + 2])
                    j += 2
                    continue
                if src[j] == "\n":
                    line += 1
                buf.append(src[j])
                j += 1
            out.append((start_line, "".join(buf)))
            i, prev = j + 1, c
            continue
        if c == "/" and (prev == "" or prev in _REGEX_BEFORE):
            j, in_class = i + 1, False                  # 正規表現リテラル /…/flags
            while j < n and src[j] != "\n":
                if src[j] == "\\":
                    j += 2
                    continue
                if src[j] == "[":
                    in_class = True
                elif src[j] == "]":
                    in_class = False
                elif src[j] == "/" and not in_class:
                    break
                j += 1
            i, prev = j + 1, "/"
            continue
        prev = c
        i += 1
    return out


def scan_js(src: str) -> list[tuple[int, str]]:
    lines = src.splitlines()
    hits = []
    for ln, text in _js_literals(src):
        row = lines[ln - 1] if ln - 1 < len(lines) else ""
        if not has_japanese(text) or JS_KEEP.search(row) or JS_LOG_LINE.search(row):
            continue
        hits.append((ln, text))
    return hits


def scan_file(path: Path) -> list[tuple[int, str]]:
    src = Path(path).read_text(encoding="utf-8")
    if Path(path).suffix == ".py":
        return scan_python(src)
    if Path(path).suffix in (".qml", ".js"):
        return scan_js(src)
    raise ValueError(f"対象外のファイル: {path}")
