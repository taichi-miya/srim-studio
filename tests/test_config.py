"""設定の language（空＝未選択・既存の設定は ja）。"""
import pytest

from srim_studio.core.config import config_path, load_config, save_config


def test_no_config_file_means_unselected():
    assert load_config().language == ""


def test_existing_config_without_language_is_ja():
    config_path().parent.mkdir(parents=True, exist_ok=True)
    config_path().write_text('{"theme": "dark"}', encoding="utf-8")
    assert load_config().language == "ja"


@pytest.mark.parametrize("bad", ['"fr"', '3', 'null'])
def test_invalid_language_falls_back_to_ja(bad):
    config_path().parent.mkdir(parents=True, exist_ok=True)
    config_path().write_text('{"language": %s}' % bad, encoding="utf-8")
    assert load_config().language == "ja"


def test_saved_empty_language_stays_unselected():
    """選択を隠していた版で保存した "" は未選択のまま（選択を出す版で初回の窓が出る）。"""
    save_config(load_config())
    assert '"language": ""' in config_path().read_text(encoding="utf-8").replace("\n", "")
    assert load_config().language == ""


def test_language_round_trip():
    c = load_config()
    c.language = "en"
    save_config(c)
    assert load_config().language == "en"


@pytest.mark.parametrize("bad", ["{", "[]", '"x"'])
def test_broken_config_file_is_ja(bad):
    config_path().parent.mkdir(parents=True, exist_ok=True)
    config_path().write_text(bad, encoding="utf-8")
    assert load_config().language == "ja"
