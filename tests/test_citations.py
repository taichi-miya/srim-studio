import io
import json
from datetime import date

from srim_studio.core.ed.citations import fetch_citations, refresh_all
from srim_studio.core.ed.model import Source, load_db


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def make_opener(payload, calls):
    def opener(req, timeout=None):
        calls.append(req)
        return FakeResp(json.dumps(payload).encode())
    return opener


def boom(req, timeout=None):
    raise OSError("network down")


def test_fetch_ok_and_request_shape():
    calls = []
    assert fetch_citations("10.1016/j.nucet.2017.08.007", opener=make_opener({"cited_by_count": 123}, calls)) == 123
    req = calls[0]
    assert req.full_url == "https://api.openalex.org/works/doi:10.1016/j.nucet.2017.08.007"
    assert "?" not in req.full_url
    assert req.get_header("User-agent") == "srim-studio"


def test_fetch_quotes_doi():
    calls = []
    fetch_citations("10.1002/(SICI)1234 5<6>", opener=make_opener({"cited_by_count": 1}, calls))
    url = calls[0].full_url
    assert " " not in url and "<" not in url and "?" not in url and "#" not in url
    assert url.startswith("https://api.openalex.org/works/doi:10.1002/")


def test_fetch_failure_is_none():
    assert fetch_citations("10.1/x", opener=boom) is None
    assert fetch_citations("10.1/x", opener=make_opener({"foo": 1}, [])) is None
    assert fetch_citations("", opener=make_opener({"cited_by_count": 5}, [])) is None


def _src(i, doi):
    return Source(id=i, authors="A", year=2000, title="t", journal="j", doi=doi)


def test_refresh_all_and_load_db(tmp_path):
    cache = tmp_path / "sub" / "citations.json"
    sources = {"a": _src("a", "10.1/a"), "b": _src("b", "10.1/b")}

    def opener(req, timeout=None):
        if req.full_url.endswith("10.1/b"):
            raise OSError("x")
        return FakeResp(json.dumps({"cited_by_count": 123}).encode())

    out = refresh_all(sources, cache, opener=opener)
    today = date.today().isoformat()
    assert out["a"].citations == 123 and out["a"].citations_date == today
    assert out["b"].citations is None
    data = json.loads(cache.read_text(encoding="utf-8"))
    assert data["a"]["citations"] == 123 and data["a"]["citations_date"] == today
    assert "b" not in data


def test_load_db_applies_cache(tmp_path):
    _, base = load_db(cache_path=tmp_path / "none.json")
    sid = next(iter(base))
    cache = tmp_path / "c.json"
    cache.write_text(json.dumps({sid: {"citations": 777, "citations_date": "2099-01-02"}}), encoding="utf-8")
    _, srcs = load_db(cache_path=cache)
    assert srcs[sid].citations == 777 and srcs[sid].citations_date == "2099-01-02"


def test_load_db_bad_cache_ignored(tmp_path):
    cache = tmp_path / "c.json"
    cache.write_text("not json", encoding="utf-8")
    _, srcs = load_db(cache_path=cache)
    assert srcs


def test_bare_load_db_uses_isolated_default_cache(_isolated_localappdata):
    _, base = load_db()
    sid = next(iter(base))
    d = _isolated_localappdata / "SRIMStudio"
    d.mkdir()
    (d / "citations.json").write_text(
        json.dumps({sid: {"citations": 4242, "citations_date": "2099-01-02"}}), encoding="utf-8")
    _, srcs = load_db()
    assert srcs[sid].citations == 4242


def test_refresh_all_survives_unwritable_cache(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    cache = blocker / "citations.json"  # parent is a file -> mkdir/write fails
    out = refresh_all({"a": _src("a", "10.1/a")}, cache, opener=make_opener({"cited_by_count": 9}, []))
    assert out["a"].citations == 9
    assert not cache.exists()
