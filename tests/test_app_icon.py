"""アプリのアイコン（ロゴ）が同梱され、読めること。"""
import struct

from srim_studio.app import main as app_main


def test_icon_file_is_packaged_ico_with_small_and_large_sizes():
    data = app_main.ICON_PATH.read_bytes()
    reserved, kind, count = struct.unpack("<HHH", data[:6])
    assert (reserved, kind) == (0, 1)
    sizes = set()
    for i in range(count):
        w = data[6 + 16 * i]
        sizes.add(w or 256)
    assert {16, 32, 48, 256} <= sizes


def test_app_icon_loads(qapp):
    icon = app_main.app_icon()
    assert not icon.isNull()
    assert icon.pixmap(32, 32).width() == 32


def test_taskbar_identity_does_not_raise():
    app_main.set_taskbar_identity()
