import importlib.resources
import re

import pytest
from qt_helpers import load_inline, render_mockup

from srim_studio.app.qmlcheck import QML_DIR, missing_glyphs

COMPONENT_NAMES = re.findall(r"^(\w+) \d", (QML_DIR / "components" / "qmldir").read_text(encoding="utf-8"), re.M)


def test_component_count():
    assert len(COMPONENT_NAMES) == 54      # + TaskStep（R41：計算・シーケンスのやることの段）・DegraderRing・FractionBar（R34）・ActionBar（下端の主ボタンの帯）・PaneSplitter・SourceNote（reel）・AppScrollBar・Popover・Dropdown（ビームの画面）・BusyMark・TipsCarousel（計算待ち）・MotionUse・EstimateSteps・BeamFlow（待ちの動き）


@pytest.mark.parametrize("name", COMPONENT_NAMES)
def test_component_instantiates_clean(qml_env, name):
    item = load_inline(f"import QtQuick\nimport components\n{name} {{ width: 400; height: 200 }}")
    assert qml_env.messages == [] and missing_glyphs(item) == []


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("screen", ["material", "estimate", "compare", "analysis", "palette", "compare_rail"])
def test_mockup_renders_clean(qml_env, theme, screen):
    view = render_mockup(theme, screen)
    assert qml_env.messages == [] and missing_glyphs(view.rootObject()) == []


def test_qml_is_package_data():
    assert importlib.resources.files("srim_studio").joinpath("qml/Theme/Theme.qml").is_file()


@pytest.mark.parametrize("name", ["DepthPlot", "FlowEdge", "LayerStack", "DegraderRing"])
def test_canvas_repaints_when_theme_changes(qml_env, name):
    """Canvas は色を描いた時点で焼き付けるので、テーマを切り替えたら描き直す（古い色の線が暗い地に残らない）。"""
    from PySide6.QtCore import QMetaObject
    from qt_helpers import wait

    from srim_studio.app.qmlcheck import walk
    root = load_inline("import QtQuick\nimport components\nimport Theme\n"
                       "Item { width: 600; height: 300\n"
                       "  function flip() { Theme.followSystem = false; Theme.manualDark = !Theme.dark }\n"
                       "  function reset() { Theme.followSystem = true; Theme.manualDark = false }\n"
                       f"  {name} {{ width: 600; height: 300 }} }}", size=(600, 300))
    canvases = [it for it in walk(root) if it.inherits("QQuickCanvasItem") and it.width() > 0 and it.isVisible()]
    assert canvases
    counts = [0] * len(canvases)
    for i, c in enumerate(canvases):
        c.painted.connect(lambda i=i: counts.__setitem__(i, counts[i] + 1))
    try:
        QMetaObject.invokeMethod(root, "flip")
        wait(200)
        assert all(n > 0 for n in counts), counts
    finally:
        QMetaObject.invokeMethod(root, "reset")
        wait(50)
    assert qml_env.messages == []
