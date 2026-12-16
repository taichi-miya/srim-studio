"""通知のボタンは言語に依らないコードで持ち、表示の文字は別に持つ。"""
import pytest


def test_notice_action_is_code(backend_fake):
    b = backend_fake
    mid = b.library.createMaterial("al2o3-sapphire")
    assert mid != ""
    assert b.notice["action"] == "undo"
    assert b.notice["actionLabel"] == "元に戻す"


def test_open_result_label(backend_fake):
    backend_fake._notify("done", "success", "open_result")
    assert backend_fake.notice["action"] == "open_result"
    assert backend_fake.notice["actionLabel"] == "結果を見る"


def test_no_action_has_empty_label(backend_fake):
    backend_fake._notify("x")
    assert backend_fake.notice["action"] == "" and backend_fake.notice["actionLabel"] == ""


def test_unknown_action_rejected(backend_fake):
    with pytest.raises(ValueError):
        backend_fake._notify("x", action="元に戻す")
