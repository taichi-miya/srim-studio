"""情報設計 v2 の画面：上のタブ・モード・準備の段・部品棚・模式図の動き・インスペクターの開閉・シーケンス・履歴。"""
import pytest
from PySide6.QtCore import QObject, QPointF, Qt
from PySide6.QtTest import QTest
from qt_helpers import load_inline, wait
from test_ui_shell import app_window, click, find, find_all, key, no_qt_messages, open_app, process  # noqa: F401

from srim_studio.app.qmlcheck import missing_glyphs


def mid(b, name="SiO2"):
    return next(m.id for m in b.ws.materials.values() if m.name == name)


def calcs(b, n=2):
    bid = next(iter(b.ws.beams))
    return [b.createCalcs([mid(b)], [bid])[0] for _ in range(n)]


def visible(app, name):
    return any(it.isVisible() for it in find_all(app, name))


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_every_step_mode_and_settings_load_clean(app_window, qml_env, theme):
    b = app_window.backend
    b.themeMode = theme
    ids = calcs(b)
    for step in range(4):
        b.step = step
        if step >= 2:
            b.select("calc", ids[0], "single")
        process(80)
        assert qml_env.messages == [] and missing_glyphs(app_window.root) == []
    b.mode = "analysis"
    process(80)
    QTest.keyClick(app_window.win, Qt.Key_Comma, Qt.ControlModifier)
    process(80)
    assert find(app_window, "settingsView").isVisible()
    assert qml_env.messages == [] and missing_glyphs(app_window.root) == []


def test_mode_keys_and_step_keys(app_window):
    b = app_window.backend
    key(app_window, "Ctrl+2")
    assert b.mode == "analysis" and b.currentKind == "result" and not find(app_window, "setupFrame").isVisible()
    key(app_window, "Ctrl+1")
    assert b.mode == "setup" and find(app_window, "setupFrame").isVisible()
    for n, kind in ((2, "beam"), (3, "calc"), (4, "calc"), (1, "material")):
        key(app_window, f"Alt+{n}")
        assert b.step == n - 1 and b.currentKind == kind
    assert find(app_window, "explorer").property("kind") == "material"


def test_inspector_open_state_is_remembered_per_step(app_window):
    """design/reel：材料の段は右が参照の欄（ライブラリ・値の候補）なので既定で開く。ビーム・計算・シーケンスは閉じる。段ごとに覚える。"""
    b = app_window.backend
    insp = find(app_window, "inspector")
    assert b.step == 0 and insp.isVisible()
    b.step = 2
    process()
    assert not insp.isVisible()
    key(app_window, "Ctrl+I")
    assert insp.isVisible() and b.ws.ui["inspector"]["2"] is True
    b.step = 0
    process()
    assert insp.isVisible()
    click(app_window, find(app_window, "inspectorToggle"))
    assert not insp.isVisible() and b.ws.ui["inspector"]["0"] is False
    b.step = 2
    process()
    assert insp.isVisible()                                    # 段ごとに覚えている
    b.step = 0
    process()
    assert not insp.isVisible()
    center = find(app_window, "center")
    assert center.width() == 1440 - 272 - 1


def test_inspector_peeks_while_a_candidate_field_is_pressed(app_window):
    """閉じていても、文献の候補がある欄（密度など）や層・元素を押すと開き、段を移ると閉じる。手で閉じれば閉じる。"""
    b = app_window.backend
    b.select("material", mid(b), "single")
    process()
    b.setInspectorShown(False)                                  # design/reel：材料の段は既定で開くので、閉じてから確かめる
    process()
    insp = find(app_window, "inspector")
    assert not insp.isVisible()
    click(app_window, find(app_window, "material.density.0"))
    assert insp.isVisible() and b.ws.ui["inspector"]["0"] is False      # 一時的に開く（覚えた「閉じる」は変えない）
    click(app_window, find(app_window, "inspectorToggle"))
    assert not insp.isVisible()
    b.setInspectorShown(False)
    b.select("material", mid(b), "single")
    b.goToBeams()
    process()
    assert not insp.isVisible()
    from test_ui_calc import scroll_to
    scroll_to(app_window, find(app_window, "beam.mass"))       # 質量の欄は下のほう
    click(app_window, find(app_window, "beam.mass"))
    assert insp.isVisible()
    b.step = 0
    process()
    assert not insp.isVisible()


def test_explorer_view_mode_per_step(app_window):
    b = app_window.backend
    click(app_window, find(app_window, "view.details"))
    assert b.explorerView == "details" and find(app_window, "list").isVisible()
    b.step = 1
    process()
    assert b.explorerView == "icons" and find(app_window, "explorerGrid").isVisible()
    b.step = 0
    process()
    assert b.explorerView == "details"


def test_explorer_tile_click_selects_and_preset_applies(app_window):
    b = app_window.backend
    m = b.materials.row(1)["id"]                               # 1 段目の札
    click(app_window, find(app_window, "row." + m))
    assert b.selection == [m]
    ids = calcs(b, 1)
    b.step = 2
    b.select("calc", ids[0], "single")
    process()
    click(app_window, find(app_window, "preset.fc"))
    assert b.ws.calcs[ids[0]].calc == 2 and b.ws.calcs[ids[0]].n_ions == 5000


def _scene(n0=4, reduce=False):
    return load_inline("import QtQuick\nimport components\nimport Theme\n"
                       "Item { width: 700; height: 420\n"
                       f"  Component.onCompleted: Theme.reduceMotion = {'true' if reduce else 'false'}\n"
                       f"  Scene {{ objectName: \"sc\"; anchors.fill: parent; compact: false; stage: 3; n: {n0}; showLaneLabels: true; totalIons: 30000;\n"
                       "    layers: [{ \"formula\": \"SiO2\", \"thickness\": 3, \"density\": 2.65 }] } }", size=(700, 420))


def _find_sc(root):
    from srim_studio.app.qmlcheck import walk
    return next(it for it in walk(root) if it.objectName() == "sc")


def test_split_animates_220ms_outcubic(qml_env):
    root = _scene()
    sc = _find_sc(root)
    sc.setProperty("n", 16)
    wait(110)
    mid_n = sc.property("n")
    assert 8 < mid_n < 16                                      # 途中（OutCubic で前半に大きく動く）
    wait(250)
    assert sc.property("n") == pytest.approx(16)
    assert qml_env.messages == []


def test_split_jumps_when_motion_reduced(qml_env):
    root = _scene(reduce=True)
    sc = _find_sc(root)
    try:
        sc.setProperty("n", 16)
        wait(20)
        assert sc.property("n") == pytest.approx(16)
    finally:
        load_inline("import QtQuick\nimport Theme\nItem { Component.onCompleted: Theme.reduceMotion = false }")


def test_threads_slider_sets_batch_threads_and_scene_follows(app_window):
    b = app_window.backend
    ids = calcs(b, 1)
    b.step = 2
    b.select("calc", ids[0], "single")
    process()
    b.seq.setThreads(ids, 4)
    process(400)
    assert b.ws.calcs[ids[0]].threads == 4
    sc = find(app_window, "calc.lanes")
    lp = b.run.lanePlan(ids[0])
    # 絵は選んだ並列数で分けたもの（見積もる前でもスライダーに付いてくる。修正点 52）。走る本数は lanes（スケジューラ）
    assert sc.property("n") == pytest.approx(lp["view"]["lanes"]) and lp["view"]["lanes"] == 4
    QTest.keyClick(app_window.win, Qt.Key_BracketRight)
    process()
    assert b.ws.calcs[ids[0]].threads == 5


def test_add_to_sequence_and_sequence_view(app_window):
    b = app_window.backend
    ids = calcs(b, 2)
    b.step = 2
    b.select("calc", ids[0], "single")
    process()
    click(app_window, find(app_window, "calc.addToSequence"))
    assert b.step == 3 and b.seq.current().order() == [ids[0]]
    assert find(app_window, "seq.row." + ids[0]).isVisible() and visible(app_window, "seq.unplaced." + ids[1])
    click(app_window, find(app_window, "seq.place." + ids[1]))
    assert b.seq.current().order() == ids
    b.select("calc", ids[1], "single")
    key(app_window, "Alt+Up")
    assert b.seq.current().order() == [ids[1], ids[0]]
    key(app_window, "Ctrl+G")
    assert len(b.seq.current().groups) == 2


def test_run_all_from_sequence_view_and_history_opens_result(app_window, qtbot):
    b = app_window.backend
    ids = calcs(b, 2)
    b.seq.addToSequence(ids)
    b.step = 3
    process()
    click(app_window, find(app_window, "seq.runAll"))
    qtbot.waitUntil(lambda: b.seq.history and b.seq.history[0]["state"] == "done", timeout=20000)
    process(100)
    rid = b.seq.history[0]["id"]
    assert find(app_window, "run." + rid).isVisible()
    b.mode = "analysis"
    process()
    run_row = find(app_window, "run." + rid)
    p0 = run_row.mapToScene(QPointF(40, 40)).toPoint()           # 行の左下（右上は「複製」のボタン）
    QTest.mouseClick(app_window.win, Qt.LeftButton, Qt.NoModifier, p0)
    process()                                                  # 開く
    item = find(app_window, "runBatch." + ids[0])
    click(app_window, item)
    rid0 = b.seq.history[0]["batches"][0]["resultId"]
    assert b.selection == [rid0] and [t["id"] for t in b.analysisTabs] == [rid0]
    assert find(app_window, "tab." + rid0).isVisible() and find(app_window, "resultView").isVisible()
    item2 = find(app_window, "runBatch." + ids[1])
    p = item2.mapToScene(QPointF(item2.width() / 2, item2.height() / 2)).toPoint()
    QTest.mouseClick(app_window.win, Qt.LeftButton, Qt.ControlModifier, p)
    process()
    assert len(b.selection) == 2 and find(app_window, "tab.compare").isVisible()


def test_tabs_new_switch_close(app_window):
    b = app_window.backend
    first = b.seq.currentId
    click(app_window, find(app_window, "tabAdd"))
    second = b.seq.currentId
    assert second != first and b.step == 0
    click(app_window, find(app_window, "tab." + first))
    assert b.seq.currentId == first
    key(app_window, "Ctrl+Tab")
    assert b.seq.currentId == second
    key(app_window, "Ctrl+W")
    assert [t["id"] for t in b.seq.tabs] == [first]


def test_settings_tab_and_close(app_window):
    click(app_window, find(app_window, "settingsButton"))
    assert find(app_window, "settingsView").isVisible() and find(app_window, "tab.settings").isVisible()
    assert not find(app_window, "inspector").isVisible()
    key(app_window, "Ctrl+W")
    assert not find_all(app_window, "tab.settings") or not find(app_window, "tab.settings").isVisible()


def test_motion_setting_drives_theme(app_window):
    b = app_window.backend
    assert b.setSetting("motion", "reduce") == []
    process()
    assert app_window.engine.singletonInstance("Theme", "Theme").property("reduceMotion") is True
    assert b.setSetting("motion", "full") == [] and b.reduceMotion is False
    assert b.setSetting("motion", "bogus")
    assert b.setSetting("motion", "system")          # 「Windows に合わせる」は無くした（R41）


def test_motion_default_spins_regardless_of_windows(monkeypatch):
    """R41：動きの既定は「動かす」。前の版で保存された "system"（Windows どおり）も「動かす」として読む。"""
    import json

    from srim_studio.core.config import Config, config_path, load_config, save_config
    assert Config().motion == "full"
    save_config(Config())
    assert load_config().motion == "full"
    data = json.loads(config_path().read_text(encoding="utf-8"))
    data["motion"] = "system"
    config_path().write_text(json.dumps(data), encoding="utf-8")
    assert load_config().motion == "full"
    data["motion"] = "reduce"
    config_path().write_text(json.dumps(data), encoding="utf-8")
    assert load_config().motion == "reduce"


def test_history_collapsed_rail(app_window):
    key(app_window, "Ctrl+B")
    assert find(app_window, "rail").isVisible() and not find(app_window, "history").isVisible()
    key(app_window, "Ctrl+B")
    assert find(app_window, "history").isVisible() and find(app_window, "history").width() == 272


def _seq_with_rows(b, n=3):
    ids = calcs(b, n)
    b.seq.addToSequence(ids)
    b.step = 3
    b.select("calc", ids[0], "single")
    process(200)
    return ids


@pytest.mark.parametrize("size", [(1440, 900), (1280, 800)])
def test_sequence_and_calc_fit_with_inspector_open(app_window, size):
    """インスペクターはどの段でも開ける。開いた狭い中央でも、バッチ名の列と計画の文が潰れない。"""
    b, w = app_window.backend, app_window.win
    w.resize(*size)
    ids = _seq_with_rows(b)
    b.setInspectorShown(True)
    process(300)
    from srim_studio.app.qmlcheck import walk
    row = find(app_window, "seq.row." + ids[0])
    title = next(it for it in walk(row) if it.inherits("QQuickText") and "MeV" in str(it.property("text")))
    assert title.width() > 150 or title.implicitWidth() < 150
    if size[0] >= 1440:
        assert find(app_window, "center").width() < 1000             # 横に並べる（中央が狭くなる）
    else:                                                           # 1440 未満は中央に重ねる（中央は狭くならない）
        assert find(app_window, "center").width() == size[0] - 272 - 1 and find(app_window, "inspectorCard").isVisible()
    b.step = 2
    b.setInspectorShown(True)                          # 段ごとに覚えるので、3 計算でも開く
    process(300)
    plan = find(app_window, "calc.planText")
    assert plan.isVisible() and plan.width() > 150
    assert find(app_window, "calc.narrowStats").isVisible()
    w.resize(1440, 900)
    process()


def test_rename_sequence_by_button_and_f2(app_window):
    b = app_window.backend
    _seq_with_rows(b, 1)
    from test_ui_shell import set_text
    click(app_window, find(app_window, "seq.rename"))
    set_text(app_window, find(app_window, "seq.titleField"), "厚さ比較")
    assert b.seq.current().title == "厚さ比較"
    find(app_window, "center").forceActiveFocus()
    process()
    QTest.keyClick(app_window.win, Qt.Key_F2)
    process()
    assert find(app_window, "seq.titleField").isVisible()
    assert [t["title"] for t in b.seq.tabs] == ["厚さ比較"]


def test_material_library_and_my_materials(app_window):
    """design/reel：材料ライブラリは右の欄（参照）。行の「入れる」で中央の選んでいる層に写し、＋ で新しい材料として足す。"""
    b = app_window.backend
    n = len(b.ws.materials)
    b.select("material", mid(b), "single")
    process(200)
    assert find(app_window, "inspector").isVisible() and find(app_window, "libraryPanel").isVisible()   # 材料の段では既定で開く
    assert "SiO2" in str(find(app_window, "library.target").property("text"))
    click(app_window, find(app_window, "library.category.steel"))
    names = [e["name"] for e in b.libraryItems("library", "steel", "")]
    assert "F82H（低放射化フェライト鋼）" in names and not any(n_.startswith("SiO2") for n_ in names)
    f82h = next(e for e in b.libraryItems("library", "steel", "") if e["entryId"] == "f82h")
    assert f82h["status"] == "complete"   # 微量の N は母相 Fe の値を流用（本人決定 2026-12-11）
    k3 = next(e for e in b.libraryItems("library", "steel", "") if e["entryId"] == "k3-ods")
    assert k3["status"] == "needs_input" and k3["missing"] == ["密度"]
    row = find(app_window, "library.row.lib:k3-ods")
    assert any("要入力" in str(t.property("text")) for t in find_all_in(row))
    click(app_window, find(app_window, "library.category.oxide"))      # テストの原子データ（H・O・Al・Si・Y）で作れるもの
    # 入れる：中央で選んでいる SiO2 の層 1 を、サファイアの組成・密度（出典つき）に置き換える。厚さはそのまま
    sio2 = b.ws.materials[mid(b)]
    width = sio2.layers[0].width_um
    click(app_window, find(app_window, "library.fill.lib:al2o3-sapphire"))
    ly = b.ws.materials[mid(b)].layers[0]
    assert ly.material.library_id == "al2o3-sapphire" and ly.material.density_source and ly.width_um == width
    assert len(b.ws.materials) == n
    b.undo()
    assert b.ws.materials[mid(b)].layers[0].material.library_id != "al2o3-sapphire"
    # ＋：新しい材料としてこの作業に足す
    click(app_window, find(app_window, "library.add.lib:al2o3-sapphire"))
    assert len(b.ws.materials) == n + 1
    new = b.selection[0]
    m = b.ws.materials[new]
    assert m.name == "Al2O3（サファイア・α-アルミナ）" and m.layers[0].material.density_source
    assert m.layers[0].material.library_id == "al2o3-sapphire" and m.layers[0].width_um == 3.0
    b.edit("material", [new], "name", "サファイア 試験片")
    process()
    click(app_window, find(app_window, "material.saveMine"))
    mine = b.libraryItems("mine", "", "")
    assert [e["name"] for e in mine] == ["サファイア 試験片"] and mine[0]["libraryId"] == "al2o3-sapphire"
    seg = find(app_window, "library.source")
    p = seg.mapToScene(QPointF(seg.width() * 0.75, seg.height() / 2)).toPoint()
    QTest.mouseClick(app_window.win, Qt.LeftButton, Qt.NoModifier, p)     # マイ材料
    process(80)
    assert find(app_window, "library.row.my:サファイア 試験片").isVisible()
    grades = [e["grade"] for e in b.libraryItems("library", "", "quartz")]
    assert grades == ["B"]                                               # 密度のおすすめ度（GradeLetter）
    assert {e["entryId"] for e in b.libraryItems("library", "refractory", "W")} >= {"w", "w-3re", "w-5ta"}   # 元素で絞る
    assert all("ODS" in e["tags"] for e in b.libraryItems("library", "", "ODS"))
    mid2 = b.useLibraryItem("my:サファイア 試験片")
    assert b.ws.materials[mid2].name == "サファイア 試験片 (2)"


def find_all_in(item):
    from srim_studio.app.qmlcheck import walk
    return [t for t in walk(item) if t.inherits("QQuickText") and t.isVisible()]


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_library_shelf_loads_clean(app_window, qml_env, theme):
    """右の欄の材料ライブラリ（全分類・要入力・おすすめ度の文字）とマイ材料を両テーマで開いて、警告・欠けた字が無い。"""
    b = app_window.backend
    b.themeMode = theme
    b.step = 0
    b.select("material", mid(b), "single")
    process(120)
    for c in ["all"] + [c["id"] for c in b.libraryCategories()]:
        click(app_window, find(app_window, "library.category." + c))
        process(40)
        assert qml_env.messages == [] and missing_glyphs(app_window.root) == []
    seg = find(app_window, "library.source")
    p = seg.mapToScene(QPointF(seg.width() * 0.75, seg.height() / 2)).toPoint()
    QTest.mouseClick(app_window.win, Qt.LeftButton, Qt.NoModifier, p)
    process(80)
    assert qml_env.messages == [] and missing_glyphs(app_window.root) == []
