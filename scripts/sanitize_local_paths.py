"""公開前の掃除：文書の中のこの PC 固有の絶対パスを、置き換え用の目印に変える。

使い方:  python scripts/sanitize_local_paths.py <file> [<file> ...]
（docs/publication_checklist.md 参照。中身を見て直したうえでコミットする）
"""
import re
import sys
from pathlib import Path

REPO_NAME = Path(__file__).resolve().parents[1].name   # このリポジトリのフォルダ名
# 長いものから順に当てる。<作業ルート> はホームの直下のフォルダ（リポジトリの外）
RULES = [
    (re.compile(r"C:\\Users\\[^\\`\s]+\\[^`\s]*?\\" + re.escape(REPO_NAME) + r"(?=[`\s]|$)"), "<リポジトリ>"),
    (re.compile(r"C:\\Users\\[^\\`\s]+\\OneDrive\\[^\\`\s]+\\SRIM"), "<SRIM のフォルダ>"),
    (re.compile(r"C:\\Users\\[^\\`\s]+\\[^\\`\s]+"), "<作業ルート>"),
    (re.compile(r"C:/Users/[^/`\s]+/…"), "<実データの場所>"),
]


def sanitize(text: str) -> str:
    for pat, rep in RULES:
        text = pat.sub(lambda m: rep, text)
    return text


def main(paths: list[str]) -> None:
    for p in map(Path, paths):
        old = p.read_text(encoding="utf-8")
        new = sanitize(old)
        if new != old:
            p.write_text(new, encoding="utf-8", newline="")
            print("rewrote", p)


if __name__ == "__main__":
    main(sys.argv[1:])
