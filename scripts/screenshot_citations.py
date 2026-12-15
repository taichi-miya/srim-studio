"""R37 の画面（候補の札・おすすめ度の色・ⓘ の札・SRIM 使用例の組）のスクリーンショット。

    python scripts/screenshot_citations.py [出力フォルダ（既定 docs/screenshots）]

{light,dark}_r37_candidates.png・{light,dark}_r37_infocard.png・light_r37_usage_group.png を書く。
引用数は同梱の値（core/ed/data/citations.json、Zinkle 1997 = 522、2026-12-11 時点）。SRIM 使用例は見本用の架空の論文（Example 2099、同梱データには入れない）。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_SCALE_FACTOR", "2")

import pytest  # noqa: E402

if __name__ != "__main__":
    from test_ui_calc import scroll_to  # noqa: E402
    from test_ui_material import mid_of, settle  # noqa: E402
    from test_ui_shell import app_window, click, find, find_all, no_qt_messages, open_app, process  # noqa: E402,F401

THEMES = ["light", "dark"]


def _out() -> Path:
    p = Path(os.environ.get("SRIM_STUDIO_SHOT_DIR") or ROOT / "docs" / "screenshots")
    p.mkdir(parents=True, exist_ok=True)
    return p


def _shot(app, theme: str, name: str) -> None:
    app.backend.themeMode = theme
    process(500)
    assert app.win.grabWindow().save(str(_out() / f"{theme}_{name}.png"))


def _o(app, usage=False):
    from srim_studio.core.ed.srim_usage import SrimUsage
    b = app.backend
    if usage:
        from srim_studio.core.ed.model import Source
        b._sources["example2099"] = Source("example2099", "Example, A.; Sample, B.", 2099, "Sample only (not a real paper)",
                                            "Example J. 1 (2099) 1-2", "")
        b._usages = [SrimUsage(id="usage.sample", source_id="example2099", ion="Si", energy_MeV=3.0,
                               target_name="SiO2 glass", composition_at_pct={"Si": 33.33, "O": 66.67}, density=2.2,
                               ed_eV={"Si": 15.0, "O": 28.0}, locator="Table 1", srim_mode="K-P",
                               dpa_definition="NRT", verification="A")]
    mid = mid_of(b, "SiO2")
    b.select("material", mid, "single")
    process()
    b.setFocusPath(["material", mid, 0, "O"])
    process()
    settle(app)
    return b, mid


@pytest.mark.parametrize("theme", THEMES)
def test_candidates(app_window, theme):
    b, mid = _o(app_window)
    rid = next(r["id"] for r in b.edCandidates(mid, 0, "O", "", "citations") if r["id"].startswith("zinkle1997"))
    scroll_to(app_window, find(app_window, f"edCandidate.{rid}"))
    _shot(app_window, theme, "r37_candidates")


@pytest.mark.parametrize("theme", THEMES)
def test_infocard(app_window, theme):
    b, mid = _o(app_window)
    rid = next(r["id"] for r in b.edCandidates(mid, 0, "O", "", "citations") if r["id"].startswith("zinkle1997"))
    btn = find(app_window, f"edInfo.{rid}")
    scroll_to(app_window, btn)
    click(app_window, btn)
    settle(app_window)
    scroll_to(app_window, btn)
    _shot(app_window, theme, "r37_infocard")


def test_usage_group(app_window):
    _o(app_window, usage=True)
    _shot(app_window, "light", "r37_usage_group")


def main() -> int:
    if len(sys.argv) > 1:
        os.environ["SRIM_STUDIO_SHOT_DIR"] = str(Path(sys.argv[1]).resolve())
    os.chdir(ROOT)
    return pytest.main([__file__, "-q", "-p", "conftest", "-p", "no:cacheprovider",
                        "-o", "python_files=screenshot_citations.py", "--rootdir", str(ROOT)])


if __name__ == "__main__":
    sys.exit(main())
