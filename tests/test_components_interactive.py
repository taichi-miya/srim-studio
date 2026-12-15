"""部品の操作（マウス・キーボード）。部品 1 つを 600x300 の窓に置き、QTest でイベントを送る。"""
import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from qt_helpers import _new_view, close_all, load_inline, render_mockup, wait

from srim_studio.app.qmlcheck import missing_glyphs

SIZE = (600, 300)


@pytest.fixture(autouse=True)
def no_qt_messages(qml_env):
    yield
    assert qml_env.messages == []


def make(body: str, signals, extra=""):
    """部品を載せた窓を作る。(部品, 窓, 信号の記録) を返す。記録は呼び出すとその時点の一覧を返す。"""
    names = ", ".join(f'"{s}"' for s in signals)
    src = f"""
import QtQuick
import components
Item {{
    id: w
    property var log: []
    property var target: c
    {extra}
    {body.replace("@", "id: c;", 1)}
    Component.onCompleted: {{
        var names = [{names}];
        names.forEach(function(n) {{
            c[n].connect(function() {{
                var l = w.log.slice(); l.push({{ n: n, a: Array.prototype.slice.call(arguments) }}); w.log = l;
            }});
        }});
    }}
}}
"""
    root = load_inline(src, SIZE)
    item = root.property("target")
    make.second = root.property("target2") if extra else None
    win = root.window()

    def log(name):
        return [e["a"] if len(e["a"]) != 1 else e["a"][0] for e in root.property("log").toVariant()
                if e["n"] == name] if hasattr(root.property("log"), "toVariant") else \
               [e["a"] if len(e["a"]) != 1 else e["a"][0] for e in root.property("log") if e["n"] == name]
    return item, win, log


def scene(item, x=0.0, y=0.0):
    return item.mapToScene(QPointF(x, y)).toPoint()


def click(item, win, mods=Qt.NoModifier, at=None):
    p = at if at is not None else scene(item, item.width() / 2, item.height() / 2)
    QTest.mouseClick(win, Qt.LeftButton, mods, p)
    wait(20)


def key(item, win, k, mods=Qt.NoModifier):
    QTest.keyClick(win, k, mods)
    wait(20)


def focus(item):
    item.forceActiveFocus()
    wait(20)


def type_text(win, s):
    for ch in s:
        QTest.keyClick(win, ch)
    wait(20)


def drag(win, start, end):
    QTest.mousePress(win, Qt.LeftButton, Qt.NoModifier, start)
    steps = 6
    for i in range(1, steps + 1):
        p = QPoint(start.x() + (end.x() - start.x()) * i // steps, start.y() + (end.y() - start.y()) * i // steps)
        QTest.mouseMove(win, p)
        wait(5)
    QTest.mouseRelease(win, Qt.LeftButton, Qt.NoModifier, end)
    wait(20)


# ---- NumberField ----
def test_number_field_enter_emits(qml_env):
    f, win, log = make('NumberField { @ value: "1.0"; width: 120 }', ["edited"])
    click(f, win)
    for _ in range(3):
        key(f, win, Qt.Key_Backspace)
    type_text(win, "42")
    key(f, win, Qt.Key_Return)
    assert log("edited") == ["42"]


def test_number_field_esc_reverts(qml_env):
    f, win, log = make('NumberField { @ value: "1.0"; width: 120 }', ["edited"])
    click(f, win)
    type_text(win, "99")
    key(f, win, Qt.Key_Escape)
    assert log("edited") == []
    assert f.property("shownText") == "1.0"


def test_number_field_focus_out_commits_once(qml_env):
    f, win, log = make('NumberField { @ value: "1.0"; width: 120 }  NumberField { y: 100; width: 120 }', ["edited"])
    click(f, win)
    type_text(win, "7")
    click(f, win, at=scene(f, 50, 110))
    assert log("edited") == ["7"]


def test_number_field_unchanged_emits_nothing(qml_env):
    f, win, log = make('NumberField { @ value: "1.0"; width: 120 }', ["edited"])
    click(f, win)
    key(f, win, Qt.Key_Return)
    assert log("edited") == []


def test_number_field_arrow_step(qml_env):
    f, win, log = make('NumberField { @ value: "10"; step: 1; width: 120 }', ["edited"])
    focus(f)
    key(f, win, Qt.Key_Up, Qt.ShiftModifier)
    key(f, win, Qt.Key_Down)
    assert log("edited") == ["20", "9"]


def test_number_field_no_step_ignores_arrows(qml_env):
    f, win, log = make('NumberField { @ value: "10"; width: 120 }', ["edited"])
    focus(f)
    key(f, win, Qt.Key_Up)
    assert log("edited") == []


def test_number_field_read_only(qml_env):
    f, win, log = make('NumberField { @ value: "1.0"; readOnly: true; width: 120 }', ["edited"])
    click(f, win)
    type_text(win, "5")
    key(f, win, Qt.Key_Return)
    assert log("edited") == []


# ---- ListRow ----
def test_list_row_ctrl_click(qml_env):
    r, win, log = make('ListRow { @ title: "SiO2"; width: 240 }', ["clicked", "activated"])
    click(r, win, Qt.ControlModifier)
    assert log("clicked") == [int(Qt.ControlModifier.value)]


def test_list_row_double_click_and_enter(qml_env):
    r, win, log = make('ListRow { @ title: "SiO2"; width: 240 }', ["clicked", "activated"])
    p = scene(r, 100, 20)
    QTest.mouseDClick(win, Qt.LeftButton, Qt.NoModifier, p)
    wait(20)
    assert len(log("activated")) == 1
    focus(r)
    key(r, win, Qt.Key_Return)
    assert len(log("activated")) == 2


def test_list_row_hover_action(qml_env):
    r, win, log = make('ListRow { @ title: "A"; hoverAction: "複製"; width: 240 }', ["hoverActionClicked", "clicked"])
    QTest.mouseMove(win, QPoint(550, 280))
    wait(40)
    assert r.property("hot") is False
    QTest.mouseMove(win, scene(r, 100, 20))
    wait(40)
    assert r.property("hot") is True
    click(r, win, at=scene(r, r.width() - 24, r.height() / 2))
    assert len(log("hoverActionClicked")) == 1
    assert log("clicked") == []


# ---- Segmented / Toggle ----
def test_segmented_click_and_arrows(qml_env):
    s, win, log = make('Segmented { @ model: ["A", "B", "C"]; width: 240 }', ["activated"])
    click(s, win, at=scene(s, 200, 15))
    assert log("activated") == [2]
    s.setProperty("currentIndex", 2)   # 状態は使う側が持つ
    key(s, win, Qt.Key_Left)
    assert log("activated") == [2, 1]


def test_toggle_click_and_space(qml_env):
    t, win, log = make("Toggle { @ checked: true }", ["toggled"])
    click(t, win)
    assert log("toggled") == [False]
    key(t, win, Qt.Key_Space)   # 押したあとはそのまま Space で操作できる
    assert log("toggled") == [False, False]  # 親が checked を更新しないので、状態は変わらず同じ要求が出る


def test_toggle_disabled(qml_env):
    t, win, log = make("Toggle { @ checked: true; enabled: false }", ["toggled"])
    click(t, win)
    assert log("toggled") == []


# ---- CoreSlider ----
def test_core_slider_drag(qml_env):
    s, win, log = make("CoreSlider { @ value: 16; physical: 16; logical: 32; width: 280 }", ["moved"])
    start = scene(s, 150, 12)
    drag(win, start, QPoint(590, start.y()))
    assert log("moved")[-1] == 32
    drag(win, start, QPoint(2, start.y()))
    assert log("moved")[-1] == 1


def test_core_slider_click_and_arrows(qml_env):
    s, win, log = make("CoreSlider { @ value: 16; physical: 16; logical: 32; width: 280 }", ["moved"])
    click(s, win, at=scene(s, 10, 12))
    assert log("moved")[-1] == 1
    focus(s)
    key(s, win, Qt.Key_Right)
    assert log("moved")[-1] == 17


# ---- SearchField ----
def test_search_field_text_and_esc(qml_env):
    f, win, log = make("SearchField { @ width: 240 }", ["textEdited"])
    click(f, win)
    type_text(win, "YAG")
    assert log("textEdited")[-1] == "YAG"
    key(f, win, Qt.Key_Escape)
    assert log("textEdited")[-1] == ""
    assert f.property("text") == ""


# ---- Section ----
def test_section_toggle(qml_env):
    s, win, log = make('Section { @ title: "基本"; width: 368; Item { width: 10; height: 20 } }', ["toggled"])
    click(s, win, at=scene(s, 100, 22 + 1))
    assert log("toggled") == [False]
    assert s.property("expanded") is False


# ---- AppButton ----
def test_app_button_keys_and_disabled(qml_env):
    b, win, log = make('AppButton { @ text: "実行" }', ["clicked"])
    focus(b)
    key(b, win, Qt.Key_Return)
    key(b, win, Qt.Key_Space)
    assert len(log("clicked")) == 2
    click(b, win)
    assert len(log("clicked")) == 3
    b.setProperty("enabled", False)
    click(b, win)
    assert len(log("clicked")) == 3


# ---- CommandPalette ----
PALETTE = ('CommandPalette { @ width: 600; height: 300; groups: [{ title: "移動", items: ['
           '{ id: "a", text: "材料" }, { id: "b", text: "ビーム" }, { id: "c", text: "計算" }] }] }')


def test_palette_keys(qml_env):
    p, win, log = make(PALETTE, ["triggered", "closed"])
    focus(p)
    key(p, win, Qt.Key_Down)
    key(p, win, Qt.Key_Down)
    key(p, win, Qt.Key_Return)
    assert log("triggered") == ["c"]
    key(p, win, Qt.Key_Escape)
    assert len(log("closed")) == 1


def test_palette_query_binds_and_clamps(qml_env):
    p, win, log = make(PALETTE, ["triggered"])
    focus(p)
    type_text(win, "ab")
    assert p.property("query") == "ab"
    for _ in range(10):
        key(p, win, Qt.Key_Down)
    key(p, win, Qt.Key_Return)
    assert log("triggered") == ["c"]


# ---- DepthPlot ----
BANDS = "DepthPlot { @ xMax: 3.0; width: 600; height: 300; bands: [{ from: 0.10, to: 0.60, selected: true }] }"


def x_for(p, um):
    return scene(p, p.property("leftPad") + p.property("plotW") * um / 3.0, 0).x()


def grip_pos(p, which):
    um = 0.10 if which == "from" else 0.60
    return QPoint(x_for(p, um), scene(p, 0, p.property("topPad") + p.property("plotH") / 2).y())


def test_depth_plot_drag_grip(qml_env):
    p, win, log = make(BANDS, ["bandDragged", "bandReleased", "bandClicked"])
    start = grip_pos(p, "from")
    drag(win, start, QPoint(x_for(p, 0.20), start.y()))
    i, a, b = log("bandReleased")[-1]
    assert i == 0 and a == pytest.approx(0.20, abs=0.02) and b == pytest.approx(0.60, abs=1e-6)
    assert len(log("bandDragged")) >= 3   # 動かしている間、続けて出る


def test_depth_plot_inverted_drag_swaps(qml_env):
    p, win, log = make(BANDS, ["bandReleased"])
    start = grip_pos(p, "from")
    drag(win, start, QPoint(x_for(p, 1.00), start.y()))
    _, a, b = log("bandReleased")[-1]
    assert a == pytest.approx(0.60, abs=1e-6) and b == pytest.approx(1.00, abs=0.02)


def test_depth_plot_clamped(qml_env):
    p, win, log = make(BANDS, ["bandReleased"])
    start = grip_pos(p, "from")
    drag(win, start, QPoint(5, start.y()))
    assert log("bandReleased")[-1][1] == pytest.approx(0.0, abs=1e-9)
    start = grip_pos(p, "to")
    drag(win, start, QPoint(win.width() - 2, start.y()))
    assert log("bandReleased")[-1][2] == pytest.approx(3.0, abs=1e-9)


def test_depth_plot_esc_cancels(qml_env):
    p, win, log = make(BANDS, ["bandDragged", "bandReleased", "bandDragCanceled"])
    start = grip_pos(p, "from")
    QTest.mousePress(win, Qt.LeftButton, Qt.NoModifier, start)
    QTest.mouseMove(win, QPoint(x_for(p, 0.30), start.y()))
    wait(20)
    key(p, win, Qt.Key_Escape)
    QTest.mouseRelease(win, Qt.LeftButton, Qt.NoModifier, QPoint(x_for(p, 0.30), start.y()))
    wait(20)
    assert log("bandDragCanceled") == [0]
    assert log("bandReleased") == []
    assert p.property("bands").toVariant()[0]["from"] == pytest.approx(0.10)


def test_depth_plot_band_click(qml_env):
    p, win, log = make(BANDS, ["bandClicked", "bandReleased"])
    click(p, win, at=QPoint(x_for(p, 0.35), grip_pos(p, "from").y() + 40))
    assert log("bandClicked") == [0]
    assert log("bandReleased") == []


def test_depth_plot_repaints_on_series_change(qml_env):
    p, win, log = make("DepthPlot { @ width: 600; height: 300 }", [])
    n0 = p.property("paintCount")
    p.setProperty("series", [{"x": [0, 1], "y": [0, 1]}])
    wait(100)
    assert p.property("paintCount") > n0


# ---- DataTable / LayerStack / FlowNode ----
def test_data_table_row_clicked(qml_env):
    t, win, log = make('DataTable { @ width: 500; columns: [{ title: "a", width: 0, align: "left" }];'
                       ' rows: [["x"], ["y"], ["z"]] }', ["rowClicked"])
    click(t, win, at=scene(t, 100, 32 + 36 + 18))
    assert log("rowClicked") == [1]


def test_layer_stack_layer_clicked(qml_env):
    s, win, log = make("LayerStack { @ width: 300; height: 300; layers: [{ formula: \"A\", thickness: 1.0 },"
                       " { formula: \"B\", thickness: 2.0 }] }", ["layerClicked"])
    y = s.property("topPad") + s.property("plotH") * 2 // 3
    click(s, win, at=scene(s, s.property("stackX") + 40, y))
    assert log("layerClicked") == [1]


def test_flow_node_activated(qml_env):
    n, win, log = make('FlowNode { @ name: "x"; kind: "input"; value: "1" }', ["activated"])
    click(n, win)
    assert len(log("activated")) == 1
    n2, win2, log2 = make('FlowNode { @ name: "x"; kind: "derived"; value: "1" }', ["activated"])
    click(n2, win2)
    assert log2("activated") == []


# ---- 見本が壊れていない ----
@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("screen", ["material", "estimate", "compare", "analysis", "palette", "compare_rail"])
def test_mockups_still_render(qml_env, theme, screen):
    view = render_mockup(theme, screen)
    assert qml_env.messages == [] and missing_glyphs(view.rootObject()) == []


# ---- fix round 1 ----
def test_number_field_arrow_updates_shown_text(qml_env):
    f, win, log = make('NumberField { @ value: "10"; step: 1; width: 120 }', ["edited"])
    focus(f)
    key(f, win, Qt.Key_Up)
    assert f.property("shownText") == "11"
    f.setProperty("value", "11")            # 使う側が値を更新
    key(f, win, Qt.Key_Return)
    assert log("edited") == ["11"]          # 古い基準と比べて二重に出さない


def test_tab_and_shift_tab_across_fields(qml_env):
    f, win, log = make('NumberField { @ value: "1"; width: 120 } NumberField { id: d; y: 100; width: 120; value: "2" }',
                       [], extra="property var target2: d")
    d = make.second
    def holds(item):
        return item.isAncestorOf(win.activeFocusItem())

    click(f, win)
    assert holds(f)
    key(f, win, Qt.Key_Tab)
    assert holds(d) and not holds(f)
    key(f, win, Qt.Key_Backtab, Qt.ShiftModifier)
    assert holds(f) and not holds(d)


def test_depth_plot_clamp_with_off_centre_grab(qml_env):
    p, win, log = make(BANDS, ["bandReleased"])
    g = grip_pos(p, "from")
    drag(win, QPoint(g.x() - 4, g.y()), QPoint(5, g.y()))
    assert log("bandReleased")[-1][1] == pytest.approx(0.0, abs=1e-9)
    g = grip_pos(p, "to")
    drag(win, QPoint(g.x() + 4, g.y()), QPoint(win.width() - 2, g.y()))
    assert log("bandReleased")[-1][2] == pytest.approx(3.0, abs=1e-9)


def test_depth_plot_narrow_band_picks_nearer_grip(qml_env):
    p, win, log = make("DepthPlot { @ xMax: 3.0; width: 600; height: 300; bands: [{ from: 0.10, to: 0.11, selected: true }] }",
                       ["bandReleased"])
    y = grip_pos(p, "from").y()
    drag(win, QPoint(x_for(p, 0.11) + 3, y), QPoint(x_for(p, 0.50), y))
    _, a, b = log("bandReleased")[-1]
    assert a == pytest.approx(0.10, abs=1e-9) and b == pytest.approx(0.50, abs=0.04)   # 押した位置のずれ（3 px）は保つ


def test_depth_plot_esc_restores_drawn_band(qml_env):
    p, win, log = make(BANDS, ["bandDragCanceled"])
    start = grip_pos(p, "from")
    QTest.mousePress(win, Qt.LeftButton, Qt.NoModifier, start)
    QTest.mouseMove(win, QPoint(x_for(p, 0.30), start.y()))
    wait(20)
    assert p.property("drawnBands").toVariant()[0]["from"] == pytest.approx(0.30, abs=0.02)
    key(p, win, Qt.Key_Escape)
    assert p.property("drawnBands").toVariant()[0]["from"] == pytest.approx(0.10, abs=1e-9)
    QTest.mouseRelease(win, Qt.LeftButton, Qt.NoModifier, QPoint(x_for(p, 0.30), start.y()))
