"""日本語の文字列に動きが依存する行を拾う（scripts/srim_i18n_inventory.py の判定を写したもの）。"""
import re
from pathlib import Path

JP_CH = "ぁ-んァ-ヶ一-龥（）「」、。・：；！？"


def jp_str(tag: str) -> str:
    """日本語を含む文字列リテラル。1 つの正規表現に複数回使うため、グループ名は tag で分ける。"""
    q = f"q{tag}"
    return rf"""(?P<{q}>["'])(?:(?!(?P={q})).)*[{JP_CH}](?:(?!(?P={q})).)*(?P={q})"""


def any_str(tag: str) -> str:
    q = f"a{tag}"
    return rf"""(?P<{q}>["'])(?:(?!(?P={q})).)*(?P={q})"""


def collection(tag: str) -> str:
    """日本語を 1 つ以上含む文字列の並び：["完了", "失敗"]・("完了",)・{"完了"}。"""
    def items(k: str) -> str:
        return rf"""\s*(?:{any_str(tag + k + 'a')}\s*,\s*)*{jp_str(tag + k + 'b')}(?:\s*,\s*{any_str(tag + k + 'c')})*\s*,?\s*"""
    return rf"(?:\[{items('1')}\]|\({items('2')}\)|\{{{items('3')}\}})"


PATTERNS = [
    ("比較 ==/!=/===", re.compile(rf"(?:===?|!==?)\s*{jp_str('r')}")),
    ("比較 ==/!=/=== （左辺が日本語）", re.compile(rf"{jp_str('l')}\s*(?:===?|!==?)")),
    ("in / not in 文字列", re.compile(rf"{jp_str('n')}\s+(?:not\s+)?in\b")),
    ("in / not in 集合", re.compile(rf"\b(?:not\s+)?in\s+{collection('m')}")),
    ("indexOf/includes", re.compile(rf"\.(?:indexOf|includes|lastIndexOf)\(\s*{jp_str('x')}")),
    ("split/replace", re.compile(rf"\.(?:split|replace|replaceAll|rsplit|partition|rpartition|strip|rstrip|lstrip)\(\s*{jp_str('s')}")),
    ("startswith/endswith/prefix", re.compile(rf"\.(?:startswith|endswith|startsWith|endsWith|removeprefix|removesuffix)\(\s*{jp_str('p')}")),
    ("startswith/endswith タプル", re.compile(rf"\.(?:startswith|endswith)\(\s*{collection('t')}")),
    ("re.* の日本語", re.compile(rf"re\.(?:compile|match|search|sub|fullmatch|findall|split)\(\s*[rRfFbBuU]*{jp_str('e')}")),
    ("日本語配列の indexOf", re.compile(rf"{collection('z')}\s*\.(?:indexOf|includes)\(")),
    ("case 日本語", re.compile(rf"^\s*case\s+{jp_str('c')}\s*:")),
]

SUFFIXES = (".py", ".qml", ".js")


def _is_comment(line: str, suffix: str) -> bool:
    s = line.strip()
    return s.startswith("#") if suffix == ".py" else s.startswith(("//", "*", "/*"))


def scan(root: Path) -> list[tuple[str, int, str]]:
    """root 以下の .py/.qml/.js を調べ、(root からの相対パス, 行, 行の中身) を返す。"""
    root = Path(root)
    hits: list[tuple[str, int, str]] = []
    for p in sorted(root.rglob("*")):
        if "__pycache__" in p.parts or p.suffix not in SUFFIXES or not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if _is_comment(line, p.suffix):
                continue
            if any(pat.search(line) for _, pat in PATTERNS):
                hits.append((rel, i, line.strip()))
    return hits
