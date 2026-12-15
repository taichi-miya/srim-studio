"""OpenAlex から引用数を取得し、利用者フォルダにキャッシュする。"""
from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import replace
from datetime import date
from pathlib import Path
from urllib.parse import quote

from srim_studio.core.ed.model import Source, default_cache_path

OPENALEX_URL = "https://api.openalex.org/works/doi:"
USER_AGENT = "srim-studio"


def fetch_citations(doi: str, opener=urllib.request.urlopen, timeout: float = 10) -> int | None:
    """DOI から cited_by_count を返す。失敗は None。"""
    if not doi:
        return None
    req = urllib.request.Request(OPENALEX_URL + quote(doi, safe="/"),
                                 headers={"User-Agent": USER_AGENT})
    try:
        with opener(req, timeout=timeout) as resp:
            n = json.loads(resp.read().decode("utf-8")).get("cited_by_count")
    except Exception:
        return None
    return n if isinstance(n, int) and not isinstance(n, bool) else None


def refresh_all(sources: dict[str, Source], cache_path: Path | None = None,
                opener=urllib.request.urlopen) -> dict[str, Source]:
    """取得できた分だけ更新し、cache_path に保存して返す。"""
    cache_path = Path(cache_path) if cache_path else default_cache_path()
    today = date.today().isoformat()
    try:
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
        if not isinstance(cache, dict):
            cache = {}
    except (OSError, ValueError):
        cache = {}
    out = dict(sources)
    for sid, s in sources.items():
        n = fetch_citations(s.doi, opener=opener)
        if n is None:
            continue
        out[sid] = replace(s, citations=n, citations_date=today)
        cache[sid] = {"citations": n, "citations_date": today}
    tmp = cache_path.with_name(cache_path.name + ".tmp")
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, cache_path)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
    return out
