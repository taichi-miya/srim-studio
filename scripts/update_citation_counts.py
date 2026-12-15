"""同梱の引用数（srim_studio/core/ed/data/citations.json）を OpenAlex から取り直す。リリースのたびに実行する。

    python scripts/update_citation_counts.py [--dry-run] [--only-missing]

sources.json のうち DOI のある文献だけを対象に、OpenAlex へ DOI だけを送る（ほかの情報は送らない）。
取れなかった DOI は前回の値を残し、最後に一覧を出す。出力は DOI（小文字）順で、差分が読みやすい形に保つ。
--only-missing は citations.json にまだ無い DOI（新しく足した文献）だけを取り、ほかは前回の値のまま残す。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from srim_studio.core.ed.citations import fetch_citations  # noqa: E402
from srim_studio.core.ed.model import CITATIONS_FILE, DATA_DIR  # noqa: E402


def dois(data_dir: Path) -> list[str]:
    out = {(s.get("doi") or "").strip().lower() for s in json.loads((data_dir / "sources.json").read_text(encoding="utf-8"))}
    out.discard("")
    return sorted(out)


def update(data_dir: Path = DATA_DIR, opener=urllib.request.urlopen, today: str | None = None,
           pause: float = 0.1, log=print, only_missing: bool = False) -> tuple[dict, list[str]]:
    """citations.json を更新して (新しい中身, 取れなかった DOI) を返す。only_missing なら前回の値がある DOI は取らない。"""
    path = data_dir / CITATIONS_FILE
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(old, dict):
            old = {}
    except (OSError, ValueError):
        old = {}
    today = today or date.today().isoformat()
    want = dois(data_dir)
    new, missed = {}, []
    if only_missing:
        new = {d: old[d] for d in want if d in old}
        want = [d for d in want if d not in old]
    for i, doi in enumerate(want):
        n = fetch_citations(doi, opener=opener)
        if n is None:
            missed.append(doi)
            if doi in old:
                new[doi] = old[doi]
        else:
            new[doi] = {"count": n, "retrieved": today}
        if pause and i + 1 < len(want):
            time.sleep(pause)
    return dict(sorted(new.items())), missed


def write(data_dir: Path, data: dict) -> Path:
    path = data_dir / CITATIONS_FILE
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="取得だけして書き込まない")
    ap.add_argument("--only-missing", action="store_true", help="citations.json にまだ無い DOI だけ取る")
    a = ap.parse_args(argv)
    data, missed = update(only_missing=a.only_missing)
    total = len(dois(DATA_DIR))
    print(f"DOI {total} 件中 {total - len(missed)} 件の値あり（取れなかった {len(missed)} 件）")
    if missed:
        print("取れなかった DOI（前回の値があれば残した）：")
        for d in missed:
            print("  " + d)
    if not a.dry_run:
        print(write(DATA_DIR, data))
    return 0


if __name__ == "__main__":
    sys.exit(main())
