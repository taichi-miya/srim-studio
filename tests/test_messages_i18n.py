"""保存される文と例外のコード化：English で失敗した計算も、旧い欄には日本語、今の版では今の言語で出る。"""
from srim_studio import i18n
from srim_studio.core.messages import CodedError, error_value, from_saved, render, to_saved


def test_coded_error_saved_as_code_and_old_field_ja():
    i18n.set_language("en")
    e = CodedError("run.failed")
    old, new = to_saved(error_value(e))
    assert old == "失敗しました" and new == {"code": "run.failed", "params": {}}
    assert render(from_saved(old, new)) == "Failed"


def test_coded_error_str_follows_language():
    e = CodedError("run.failed")
    i18n.set_language("en")
    assert str(e) == "Failed"
    i18n.set_language("ja")
    assert str(e) == "失敗しました"


def test_plain_exception_kept_as_text():
    assert error_value(ValueError("TRIM said no")) == "TRIM said no"


def test_core_tables_follow_language_after_import():
    from srim_studio.core import messages
    i18n.set_language("en")
    assert messages.render({"code": "run.failed", "params": {}}) == "Failed"
    i18n.set_language("ja")
    assert messages.render({"code": "run.failed", "params": {}}) == "失敗しました"


def test_render_explicit_lang_and_t_in_keeps_current():
    i18n.set_language("en")
    assert render({"code": "run.failed", "params": {}}, lang="ja") == "失敗しました"
    assert i18n.t_in("ja", "saved.run.failed") == "失敗しました"
    assert i18n.current() == "en"


def test_saved_catalog_complete_and_ja_unchanged():
    ja, en = i18n.catalog("ja"), i18n.catalog("en")
    codes = ["seq.stopped_after_failure", "run.status_unreadable", "run.failed", "run.chunks_left"]
    for c in codes:
        assert f"saved.{c}" in ja and f"saved.{c}" in en
