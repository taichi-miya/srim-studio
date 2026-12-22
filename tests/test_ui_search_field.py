"""検索欄の中の薄い文（プレースホルダー）が、欄の右端と隣の部品に重ならないこと。4 言語・全部の検索欄。

SRIM_STUDIO_SHOT_DIR を付けると、各画面を PNG に残す（目で見て確かめる用）。
"""
import os
from pathlib import Path

import pytest
from PySide6.QtCore import QPointF
from qt_helpers import load_inline
from test_ui_shell import app_window, find, open_app, process, walk  # noqa: F401

from srim_studio import i18n


@pytest.fixture
def app_in(request, qapp, open_app, lang):  # noqa: F811
    i18n.set_language(lang)
    yield open_app(request.getfixturevalue("backend_fake"))
    i18n.set_language("ja")


def _placeholder(field):
    return next(i for i in walk(field) if i.inherits("QQuickText") and i.property("text") == field.property("placeholder"))


def _measure(field):
    """(描いた文の右端, 欄の幅)。"""
    ph = _placeholder(field)
    assert ph.isVisible() and ph.property("text")
    right = ph.mapToItem(field, QPointF(0, 0)).x() + ph.property("contentWidth")
    return right, field.width()


def _fields(app, inspector):
    """画面ごとに (場面の名前, 検索欄)。右の欄は、1280 では選び直すと閉じるので、選んだ後に開く。"""
    b = app.backend
    b.select("material", next(i for i, m in b.ws.materials.items() if m.name == "SiO2"), "single")
    b.setInspectorShown(inspector)
    process(250)
    find(app, "inspector").setProperty("refTab", 0)
    for step, kind in ((0, "material"), (1, "beam"), (3, "calc")):
        b.step = step
        process(250)
        yield kind, next(i for i in walk(find(app, "explorer")) if i.objectName() == "search")
        if step == 0:
            yield "history", find(app, "historySearch")
            lib = next((i for i in walk(app.root) if i.objectName() == "library.search" and i.isVisible()), None)
            if lib is not None:
                yield "library", lib
    b.step = 1
    bid = next(iter(b.ws.beams))
    b.select("beam", bid, "single")
    did = b.degraders.createFromPreset("kasada-18")
    b.degraders.attach(bid, did)
    process(400)
    ed = find(app, "beam.degraderEditor")
    ed.setProperty("pickFor", "1")
    process(250)
    yield "degrader", find(app, "degrader.pickSearch")


@pytest.mark.parametrize("inspector", [True, False])
@pytest.mark.parametrize("size", [(1280, 800), (1440, 900)])
@pytest.mark.parametrize("lang", list(i18n.LANGUAGES))
def test_placeholder_stays_inside(app_in, lang, size, inspector):
    app = app_in
    app.win.setWidth(size[0])
    app.win.setHeight(size[1])
    process(250)
    seen, bad = set(), []
    for name, field in _fields(app, inspector):
        right, width = _measure(field)
        seen.add(name)
        if d := os.environ.get("SRIM_STUDIO_SHOT_DIR"):
            Path(d).mkdir(parents=True, exist_ok=True)
            app.win.grabWindow().save(str(Path(d) / f"{lang}_{size[0]}_{int(inspector)}_{name}.png"))
        if right > width - 1:                 # 枠線の内側まで
            bad.append(f"{name}: 右端 {right:.1f} > 欄 {width:.0f}")
    assert seen >= {"material", "beam", "calc", "history", "degrader"} and (not inspector or "library" in seen), seen
    assert not bad, "\n".join(bad)


def test_placeholder_is_cut_before_the_keycaps(qml_env):
    """右端にキーの札がある欄では、札の手前で省略する。欄に収まる文は省略しない。"""
    f = load_inline('import QtQuick\nimport components\nSearchField { width: 200; keys: ["Ctrl", "F"]; '
                    'placeholder: "Search by name, formula or element symbol" }', (300, 100))
    process(50)
    ph = _placeholder(f)
    cap = min(i.mapToItem(f, QPointF(0, 0)).x() for i in walk(f) if i.property("key") in ("Ctrl", "F"))
    assert _measure(f)[0] <= cap and ph.property("truncated")
    f.setProperty("placeholder", "Search")
    process(50)
    assert not _placeholder(f).property("truncated")
