import pytest

from srim_studio import cli


def flat(groups):
    return [i for g in groups for i in g["items"]]


def mid_by_name(b, name):
    return next(m.id for m in b.ws.materials.values() if m.name == name)


@pytest.fixture
def sio2_selected(backend):
    mid = mid_by_name(backend, "SiO2")
    backend.select("material", mid, "single")
    return mid


def test_palette_empty_query_groups(backend, sio2_selected):
    g = backend.commands("")
    assert g[0]["title"] == "SiO2 に" and g[0]["items"][0]["keys"] == ["Ctrl", "D"]
    assert [x["title"] for x in g][-1] == "表示"


def test_palette_selection_commands_follow_selection(backend, sio2_selected):
    texts = [i["text"] for i in flat(backend.commands(""))]
    assert "SiO2 を複製" in texts and "SiO2 を削除" in texts and "この材料で計算を作る" in texts
    backend.currentKind = "beam"
    assert "SiO2 を複製" not in [i["text"] for i in flat(backend.commands(""))]


def test_palette_query_finds_object_and_theme(backend):
    assert any(i["text"] == "YAG を開く" for i in flat(backend.commands("yag")))
    assert flat(backend.commands("テーマ"))[0]["text"] == "テーマを切り替える"
    assert backend.commands("zzzzzz") == []


def test_open_object_command_selects_it(backend):
    item = next(i for i in flat(backend.commands("yag")) if i["text"] == "YAG を開く")
    assert backend.runCommand(item["id"]) == ""
    assert backend.currentKind == "material" and backend.selection == [mid_by_name(backend, "YAG")]


def test_run_theme_command(backend):
    backend.themeMode = "light"
    backend.runCommand("view.toggleTheme")
    assert backend.themeMode == "dark"
    backend.runCommand("view.toggleTheme")
    assert backend.themeMode == "light"


def test_pane_and_navigation_commands(backend):
    backend.runCommand("view.togglePane")
    assert backend.leftCollapsed is True
    backend.runCommand("nav.calc")
    assert backend.currentKind == "calc"


def test_delete_command_is_danger_and_undoable(backend, sio2_selected):
    item = next(i for i in flat(backend.commands("削除")) if i["text"] == "SiO2 を削除")
    assert item["danger"] is True
    assert backend.runCommand(item["id"]) == ""
    assert sio2_selected not in backend.materials.ids()
    assert backend.canUndo


def test_unknown_command_returns_reason(backend):
    assert backend.runCommand("no.such") != ""


def test_recent_group_lists_touched_objects(backend, sio2_selected):
    backend.select("material", mid_by_name(backend, "YAG"), "single")
    g = backend.commands("")
    recent = next(x for x in g if x["title"] == "最近")
    assert recent["items"][0]["text"] == "YAG を開く"


def test_registry_available_when_filter():
    from srim_studio.app.commands import Command, CommandRegistry
    r = CommandRegistry()
    r.register(Command("a", "出る", "view"), lambda ctx: True, lambda: "")
    r.register(Command("b", "出ない", "view"), lambda ctx: False, lambda: "")
    assert [i["text"] for g in r.available(None, "") for i in g["items"]] == ["出る"]


def test_cli_no_args_opens_app(monkeypatch):
    from srim_studio.app import main as app_main
    monkeypatch.setattr(app_main, "run", lambda: 7)
    assert cli.main([]) == 7


def test_main_run_without_main_qml_returns_1(qapp, monkeypatch, tmp_path, capsys):
    from srim_studio.app import main as app_main
    monkeypatch.setattr(app_main, "QML_DIR", tmp_path)
    monkeypatch.setattr(app_main, "load_fonts", lambda: None)
    assert app_main.run() == 1
    assert "Main.qml" in capsys.readouterr().out
