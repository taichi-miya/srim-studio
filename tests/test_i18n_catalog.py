from string import Formatter

from srim_studio import i18n

ALLOWED_MISSING_EN: set[str] = set()


def _names(s: str) -> set[str]:
    return {n for _, n, _, _ in Formatter().parse(s) if n}


def _all_names(v) -> set[str]:
    if isinstance(v, dict):
        out: set[str] = set()
        for x in v.values():
            out |= _names(x)
        return out
    return _names(v)


def _strings(v):
    return list(v.values()) if isinstance(v, dict) else [v]


def test_en_keys_subset_of_ja():
    assert set(i18n.catalog("en")) - set(i18n.catalog("ja")) == set()


def test_no_empty_strings():
    for lang in i18n.LANGUAGES:
        for k, v in i18n.catalog(lang).items():
            assert all(isinstance(s, str) and s.strip() for s in _strings(v)), (lang, k)


def test_placeholders_match():
    ja, en = i18n.catalog("ja"), i18n.catalog("en")
    for k in set(ja) & set(en):
        assert _all_names(ja[k]) == _all_names(en[k]), k


def test_plural_entries_have_one_and_other():
    for k, v in i18n.catalog("en").items():
        if isinstance(v, dict):
            assert set(v) == {"one", "other"}, k


def test_plural_values_complete_in_every_catalog():
    for lang in i18n.LANGUAGES:
        for k, v in i18n.catalog(lang).items():
            if isinstance(v, dict):
                assert all(isinstance(v.get(f), str) and v[f].strip() for f in ("one", "other")), (lang, k)


def test_en_missing_keys_listed():
    missing = set(i18n.catalog("ja")) - set(i18n.catalog("en"))
    assert missing <= ALLOWED_MISSING_EN, sorted(missing - ALLOWED_MISSING_EN)
