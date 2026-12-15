"""1 つのファイルの変更のうち、選んだ塊（hunk）だけを git の index に入れる（git add -p の代わり。対話なしで使える）。

使い方: python scripts/git_stage_hunks.py <ファイル> <塊の番号（1 始まり、カンマ区切り）>
  例: python scripts/git_stage_hunks.py srim_studio/app/backend.py 1,2
  番号は `git diff <ファイル>` の @@ の順。--list で塊の見出しだけを出す。
"""
from __future__ import annotations

import subprocess
import sys


def hunks(path: str) -> tuple[list[str], list[list[str]]]:
    out = subprocess.run(["git", "diff", "-U3", "--", path], capture_output=True, text=True, encoding="utf-8",
                         check=True).stdout
    head, blocks = [], []
    for ln in out.splitlines(keepends=True):
        if ln.startswith("@@"):
            blocks.append([ln])
        elif blocks:
            blocks[-1].append(ln)
        else:
            head.append(ln)
    return head, blocks


def main() -> int:
    path = sys.argv[1]
    head, blocks = hunks(path)
    if sys.argv[2] == "--list":
        for i, b in enumerate(blocks, 1):
            print(i, b[0].rstrip())
        return 0
    want = [int(x) for x in sys.argv[2].split(",")]
    patch = "".join(head) + "".join("".join(blocks[i - 1]) for i in want)
    r = subprocess.run(["git", "apply", "--cached", "--recount", "-"], input=patch.encode("utf-8"))   # バイトで渡す（改行を CRLF にしない）
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
