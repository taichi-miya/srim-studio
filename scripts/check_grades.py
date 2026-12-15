"""おすすめ度の分布と、推薦の基準（tests/fixtures/recommend_baseline.json）との差を表示する。

    python scripts/check_grades.py [--list]
"""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dump_recommend_baseline import build  # noqa: E402

from srim_studio.core.ed import load_db  # noqa: E402
from srim_studio.core.params import load_params  # noqa: E402

NO_CACHE = Path("nonexistent")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ed, _ = load_db(cache_path=NO_CACHE)
    pr, _ = load_params(cache_path=NO_CACHE)
    print("E_d", dict(Counter(r.grade for r in ed)))
    for p in ("density", "e_lattice", "e_surface", "ion_mass"):
        print(p, dict(Counter(r.grade for r in pr if r.param == p)))
    if "--list" in sys.argv:
        for r in pr:
            if r.param == "density":
                print(f"  {r.grade:2} {r.verification} {r.value:<8g} {r.host_formula[:14]:14} {r.phase[:28]:28} {r.id[:44]:44} {r.grade_reason_ja}")
    base = json.loads((Path(__file__).resolve().parent.parent / "tests/fixtures/recommend_baseline.json").read_text(encoding="utf-8"))
    now = build()
    for kind in ("ed", "density"):
        for k, v in base[kind].items():
            if now[kind].get(k) != v:
                print(f"CHANGED {kind} {k}: {v} -> {now[kind].get(k)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
