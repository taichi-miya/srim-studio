"""同梱の引用数（core/ed/data/citations.json）と、リリース用の取り直しスクリプト。ネットワークには出ない。"""
import importlib.util
import io
import json
import re
import shutil
from pathlib import Path

from srim_studio.core.candinfo import citations_tip
from srim_studio.core.ed.model import CITATIONS_FILE, DATA_DIR, load_sources

ROOT = Path(__file__).resolve().parents[1]
NO_CACHE = Path("nonexistent-cache.json")


def _script():
    spec = importlib.util.spec_from_file_location("update_citation_counts", ROOT / "scripts" / "update_citation_counts.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def _data_dir(tmp_path, bundle=None):
    d = tmp_path / "data"
    d.mkdir()
    (d / "sources.json").write_text(json.dumps([
        {"id": "a", "authors": "A", "year": 2000, "title": "t", "journal": "j", "doi": "10.1/A"},
        {"id": "b", "authors": "B", "year": 2001, "title": "t", "journal": "j", "doi": "10.1/b"},
        {"id": "c", "authors": "C", "year": 2002, "title": "t", "journal": "j", "doi": ""},
    ]), encoding="utf-8")
    if bundle is not None:
        (d / CITATIONS_FILE).write_text(json.dumps(bundle), encoding="utf-8")
    return d


def test_bundled_file_covers_every_doi_with_a_date():
    bundle = json.loads((DATA_DIR / CITATIONS_FILE).read_text(encoding="utf-8"))
    srcs = json.loads((DATA_DIR / "sources.json").read_text(encoding="utf-8"))
    want = {(s.get("doi") or "").strip().lower() for s in srcs} - {""}
    assert set(bundle) == want
    for doi, c in bundle.items():
        assert doi == doi.lower()
        assert isinstance(c["count"], int) and c["count"] >= 0
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", c["retrieved"])


def test_bundled_counts_are_shown_without_refresh():
    s = load_sources(cache_path=NO_CACHE)["zinkle1997"]
    assert s.citations is not None and s.citations > 0
    assert citations_tip(s) == f"OpenAlex, {s.citations_date} 時点"


def test_bundle_matches_doi_case_insensitively(tmp_path):
    d = _data_dir(tmp_path, {"10.1/a": {"count": 5, "retrieved": "2026-12-11"}})
    s = load_sources(d, cache_path=NO_CACHE)
    assert s["a"].citations == 5 and s["a"].citations_date == "2026-12-11"
    assert s["b"].citations is None and s["c"].citations is None


def test_missing_or_broken_bundle_is_a_no_op(tmp_path):
    d = _data_dir(tmp_path)
    assert load_sources(d, cache_path=NO_CACHE)["a"].citations is None
    (d / CITATIONS_FILE).write_text("not json", encoding="utf-8")
    assert load_sources(d, cache_path=NO_CACHE)["a"].citations is None


def test_user_refresh_overrides_only_when_not_older(tmp_path):
    d = _data_dir(tmp_path, {"10.1/a": {"count": 5, "retrieved": "2026-12-11"},
                             "10.1/b": {"count": 7, "retrieved": "2026-12-11"}})
    cache = tmp_path / "cache.json"
    cache.write_text(json.dumps({"a": {"citations": 9, "citations_date": "2027-01-05"},
                                 "b": {"citations": 1, "citations_date": "2026-06-01"},
                                 "c": {"citations": 3, "citations_date": "2026-06-01"}}), encoding="utf-8")
    s = load_sources(d, cache_path=cache)
    assert (s["a"].citations, s["a"].citations_date) == (9, "2027-01-05")  # アプリ内の更新が新しい
    assert (s["b"].citations, s["b"].citations_date) == (7, "2026-12-11")  # 古い更新は同梱に負ける
    assert s["c"].citations == 3  # 同梱に無いものは更新の値


def test_tip_without_date():
    from srim_studio.core.ed.model import Source
    assert citations_tip(Source("x", "A", 2000, "t", "j", "", citations=3)) == "OpenAlex"
    assert citations_tip(Source("x", "A", 2000, "t", "j", "")) == ""


def test_update_script_sends_only_dois_keeps_old_on_failure(tmp_path):
    d = _data_dir(tmp_path, {"10.1/b": {"count": 7, "retrieved": "2026-01-01"},
                             "10.9/gone": {"count": 1, "retrieved": "2026-01-01"}})
    calls = []

    def opener(req, timeout=None):
        calls.append(req)
        if req.full_url.endswith("10.1/b"):
            raise OSError("down")
        return FakeResp(json.dumps({"cited_by_count": 42}).encode())

    mod = _script()
    data, missed = mod.update(d, opener=opener, today="2027-02-03", pause=0)
    assert [r.full_url for r in calls] == ["https://api.openalex.org/works/doi:10.1/a",
                                           "https://api.openalex.org/works/doi:10.1/b"]
    assert all(r.data is None and r.get_header("User-agent") == "srim-studio" for r in calls)
    assert missed == ["10.1/b"]
    assert data == {"10.1/a": {"count": 42, "retrieved": "2027-02-03"},
                    "10.1/b": {"count": 7, "retrieved": "2026-01-01"}}  # DOI が無くなった文献は落とす
    path = mod.write(d, data)
    assert json.loads(path.read_text(encoding="utf-8")) == data
    assert load_sources(d, cache_path=NO_CACHE)["a"].citations == 42


def test_update_script_does_not_touch_repo_data_in_tests(tmp_path):
    # 取り直しは update(data_dir) で場所を受け取る（テストは同梱データを書き換えない）
    d = tmp_path / "copy"
    shutil.copytree(DATA_DIR, d)
    mod = _script()
    data, missed = mod.update(d, opener=lambda req, timeout=None: (_ for _ in ()).throw(OSError("x")),
                              today="2027-01-01", pause=0)
    assert missed and data == json.loads((DATA_DIR / CITATIONS_FILE).read_text(encoding="utf-8"))
