"""利用者データの置き場（%LOCALAPPDATA%\\SRIMStudio）。一時フォルダだけを使う。"""
from srim_studio.core import appdata


def test_app_dir_is_under_localappdata(_isolated_localappdata):
    assert appdata.app_dir() == _isolated_localappdata / "SRIMStudio"
