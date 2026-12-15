"""ビームの画面の作り直し（2026-12-15、本人のチュートリアルの感想）：名前の直下の値・名前の欄の 1 行入力の案内・
周期表の浮く面・エネルギーの単位（eV〜GeV）・ディグレーダーのトグル（名前の横、入れたら節へ回す）・遮蔽の「十分厚い」の廃止・イオン数。"""
import pytest
from PySide6.QtCore import QPointF, Qt
from test_ui_material import beam_selected, mid_of  # noqa: F401
from test_ui_shell import (app_window, click, find, find_all, key, no_qt_messages, open_app, process, set_text,  # noqa: F401
                           text_of, theme)

from srim_studio.app.qmlcheck import missing_glyphs, walk


def the_beam(app):
    b = app.backend
    return b.ws.beams[b.selection[0]] if b.currentKind == "beam" and b.selection else next(iter(b.ws.beams.values()))


@pytest.fixture
def beam_page(app_window):
    """材料（SiO2）とビーム（3 MeV Si）を選んで 2 ビームを開いたところ。"""
    b = app_window.backend
    b.select("material", mid_of(b, "SiO2"), "single")
    b.goToBeams()
    b.select("beam", next(iter(b.ws.beams)), "single")
    process(100)
    return app_window


def flick_of(item):
    p = item.parentItem()
    while p is not None and p.property("contentY") is None:
        p = p.parentItem()
    return p


def in_viewport(item):
    """回せる面の中で、item の頭が見えている（上下にはみ出していない）。回さない所（上に残した名前の行）は窓の中か。"""
    f = flick_of(item)
    if f is None:
        top = item.mapToScene(QPointF(0, 0)).y()
        return item.isVisible() and 0 <= top and top + item.height() <= item.window().height()
    top = item.mapToItem(f, QPointF(0, 0)).y()
    return 0 <= top and top + min(item.height(), 40) <= f.height()


def scene_y(item):
    return item.mapToScene(QPointF(0, 0)).y()


def popup_open(app):
    return find(app, "beam.ionPopup").property("open")


# ---- 並び：名前の直下に値、材料の行と断面の絵は無い ----------------------------------------

def test_values_directly_under_the_name(beam_page):
    app = beam_page
    head, preview, values = find(app, "beam.head"), find(app, "beam.quick.preview"), find(app, "beam.values")
    assert scene_y(head) < scene_y(preview) < scene_y(values)
    assert scene_y(values) - (scene_y(preview) + preview.height()) <= theme(app).property("space5")     # 間に何も挟まない
    for gone in ("beam.target", "beam.changeMaterial", "beam.stack"):
        assert find_all(app, gone) == []
    for name in ("beam.ion", "beam.energy", "beam.angle", "beam.charge", "beam.mass", "beam.ions"):
        assert in_viewport(find(app, name)), name                                        # 回さずに見える


@pytest.mark.parametrize("size", [(1440, 900), (1280, 800)], ids=["1440", "1280"])
def test_header_fits_and_ion_count_visible(beam_page, size):
    app = beam_page
    app.win.setWidth(size[0])
    app.win.setHeight(size[1])
    process(250)
    head = find(app, "beam.head")
    toggle = find(app, "beam.useDegrader")
    right = toggle.mapToItem(head, QPointF(toggle.width(), 0)).x()
    assert right <= head.width()                                                         # トグルが右にはみ出さない
    assert in_viewport(find(app, "beam.ions")) and in_viewport(find(app, "beam.useDegrader"))


# ---- 名前の欄（1 行入力）の案内 ------------------------------------------------------------

def test_quick_entry_hint_explains_the_name_field(beam_page):
    app = beam_page
    field, preview = find(app, "beam.quick"), find(app, "beam.quick.preview")
    assert field.property("placeholder") == "Si 3 MeV 2+ のように名前を打つと値が入ります"
    placeholder = next(it for it in walk(field) if it.inherits("QQuickText") and it.property("text") == field.property("placeholder"))
    assert placeholder.isVisible()                                                        # 空のときは置き字が見える
    assert text_of(preview).startswith("Enter で下の値がまとめて変わります。例：Si 3 MeV")
    assert preview.property("shown") == text_of(preview)                                 # 省略されない
    set_text(app, field, "Al 1.5 MeV 2+")                                                # 試験の原子データは H・O・Al・Si・Y
    assert (the_beam(app).ion, the_beam(app).energy_keV, the_beam(app).charge) == ("Al", 1500.0, 2)
    assert find(app, "beam.ion").property("value") == "Al"


def test_new_beam_focuses_the_name_field(beam_page):
    app = beam_page
    click(app, find(app, "beam.new"))
    process(100)
    assert find(app, "beam.quick").property("activeFocus") or any(
        it.property("activeFocus") for it in walk(find(app, "beam.quick")) if it.inherits("QQuickTextInput"))


# ---- 周期表 --------------------------------------------------------------------------------

def test_periodic_table_popup_click_chooses_ion(beam_page):
    app = beam_page
    assert not popup_open(app)
    click(app, find(app, "beam.periodicButton"))
    assert popup_open(app)
    box = find(app, "beam.ionPopup.box")
    assert box.isVisible() and box.mapToScene(QPointF(0, 0)).y() >= 0
    assert box.mapToScene(QPointF(0, box.height())).y() <= app.win.height()              # 窓からはみ出さない
    si = find(app, "pt.Si")
    assert si.property("color") == theme(app).property("accent")                         # いまのイオンを強調
    assert "Si" in text_of(find(app, "beam.ionPopup.hot")) and "ケイ素" in text_of(find(app, "beam.ionPopup.hot"))
    click(app, find(app, "pt.Fe"))                                                      # 原子データに無い元素は押せない
    assert popup_open(app) and the_beam(app).ion == "Si"
    click(app, find(app, "pt.Al"))
    assert the_beam(app).ion == "Al" and not popup_open(app)
    assert find(app, "beam.periodicButton").property("activeFocus")                      # 閉じたらボタンに戻る
    app.backend.undo()
    process()
    assert the_beam(app).ion == "Si"


def test_periodic_table_keyboard_and_escape(beam_page):
    app = beam_page
    button = find(app, "beam.periodicButton")
    button.forceActiveFocus()
    process()
    key(app, Qt.Key_Return)                                                              # ボタンは Enter でも開く
    assert popup_open(app)
    pt = find(app, "beam.periodicTable")
    assert pt.property("activeFocus") and pt.property("cursor") == "Si"                  # 枠はいまのイオンから
    # 試験の原子データは H・O・Al・Si・Y だけ。押せない元素と空きは飛ばす
    key(app, Qt.Key_Right)
    assert pt.property("cursor") == "Si"                                                 # 右に押せる元素が無い
    key(app, Qt.Key_Left)
    assert pt.property("cursor") == "Al"
    key(app, Qt.Key_Up)
    assert pt.property("cursor") == "O"                                                  # 上の行のいちばん近い列
    key(app, Qt.Key_Up)
    assert pt.property("cursor") == "H"
    assert "水素" in text_of(find(app, "beam.ionPopup.hot"))                               # 枠の元素の名前と Z
    key(app, Qt.Key_Escape)
    assert not popup_open(app) and the_beam(app).ion == "Si"                            # Esc は何も変えずに閉じる
    assert button.property("activeFocus")
    key(app, Qt.Key_Space)
    assert popup_open(app)
    assert pt.property("cursor") == "Si"                                                 # 開き直すと、いまのイオンから
    key(app, Qt.Key_Down)                                                               # 4 行目は無く 5 行目の Y へ
    assert pt.property("cursor") == "Y"
    key(app, Qt.Key_Return)
    assert the_beam(app).ion == "Y" and not popup_open(app)
    key(app, Qt.Key_Space)
    assert popup_open(app)
    key(app, Qt.Key_Tab)                                                                 # Tab で外へ出ても取り残さない
    assert not popup_open(app)


def test_periodic_popup_escape_wins_over_overlaid_inspector(beam_page):
    """1280 で右の欄を重ねているとき、Esc は浮いている周期表だけを閉じる（窓の Esc＝右の欄を閉じる、より先）。"""
    app = beam_page
    app.win.setWidth(1280)
    app.win.setHeight(800)
    process(200)
    app.backend.setInspectorShown(True)
    process(200)
    assert app.backend.inspectorShown
    click(app, find(app, "beam.periodicButton"))
    assert popup_open(app)
    key(app, Qt.Key_Escape)
    assert not popup_open(app) and app.backend.inspectorShown


def test_click_outside_closes_popup(beam_page):
    from PySide6.QtTest import QTest
    app = beam_page
    click(app, find(app, "beam.periodicButton"))
    assert popup_open(app)
    QTest.mouseClick(app.win, Qt.LeftButton, Qt.NoModifier, app.win.contentItem().mapToScene(QPointF(5, 5)).toPoint())
    process()
    assert not popup_open(app) and the_beam(app).ion == "Si"


# ---- エネルギーの単位 ----------------------------------------------------------------------

def pick_unit(app, label):
    click(app, find(app, "beam.energyUnit"))
    click(app, find(app, "beam.energyUnit.opt." + label))


def unit_of(app):
    d = find(app, "beam.energyUnit")
    return d.property("model").toVariant()[d.property("currentIndex")] if hasattr(d.property("model"), "toVariant") \
        else d.property("model")[d.property("currentIndex")]


def test_energy_units_and_conversion(beam_page):
    app = beam_page
    energy = find(app, "beam.energy")
    assert unit_of(app) == "MeV" and energy.property("value") == "3"                     # 既定は MeV
    pick_unit(app, "keV")
    assert unit_of(app) == "keV" and energy.property("value") == "3000"                  # 同じエネルギーを換算して見せる
    assert the_beam(app).energy_keV == 3000
    pick_unit(app, "MeV")
    set_text(app, energy, "1.1")
    assert the_beam(app).energy_keV == 1100.0                                            # 1.1 × 1000 の端数を残さない
    pick_unit(app, "GeV")
    assert energy.property("value") == "0.0011"
    set_text(app, energy, "1.2")
    assert the_beam(app).energy_keV == 1200000.0
    pick_unit(app, "eV")
    set_text(app, energy, "500")
    assert the_beam(app).energy_keV == 0.5
    set_text(app, energy, "abc")
    assert "数で" in energy.property("hint") and the_beam(app).energy_keV == 0.5


def test_energy_unit_opens_in_natural_unit_and_keyboard(beam_page):
    app = beam_page
    b = app.backend
    first = b.selection[0]
    other = b.create("beam")
    b.edit("beam", [other], "energy_keV", "500")
    process()
    assert unit_of(app) == "MeV" and find(app, "beam.energy").property("value") == "0.5"   # 打った後に単位を勝手に替えない
    b.select("beam", first, "single")
    b.select("beam", other, "single")
    process(100)
    assert unit_of(app) == "keV" and find(app, "beam.energy").property("value") == "500"    # 1 MeV 未満は keV で開く
    dd = find(app, "beam.energyUnit")
    dd.forceActiveFocus()
    process()
    key(app, Qt.Key_Down)                                                               # 閉じたまま ↓ で次の単位
    assert unit_of(app) == "MeV" and find(app, "beam.energy").property("value") == "0.5"
    key(app, "Alt+Down")
    assert find(app, "beam.energyUnit.popup").property("open")
    key(app, Qt.Key_Up)
    key(app, Qt.Key_Up)
    key(app, Qt.Key_Return)
    assert unit_of(app) == "eV" and find(app, "beam.energy").property("value") == "500000"
    assert not find(app, "beam.energyUnit.popup").property("open") and dd.property("activeFocus")
    assert b.ws.beams[other].energy_keV == 500.0                                         # 単位を替えても値は変わらない


# ---- ディグレーダーのトグル（名前の横）と、節へ回す ---------------------------------------------

def test_degrader_toggle_next_to_name_jumps_to_editor(beam_page):
    app = beam_page
    b = app.backend
    toggle = find(app, "beam.useDegrader")
    assert toggle.parentItem().parentItem().objectName() == "beam.head"                  # 名前の行にある
    assert not find(app, "beam.degraderSection").isVisible()
    flick = flick_of(find(app, "beam.values"))
    assert flick_of(toggle) is None                                                      # 名前の行は回しても上に残る
    assert flick.property("contentY") == 0
    click(app, toggle)                                                                   # 1 つも無ければ笠田研から作って付ける
    process(450)
    bid = b.selection[0]
    assert b.ws.beams[bid].degrader_id and find(app, "beam.degraderEditor").isVisible()
    assert flick.property("contentY") > 0 and in_viewport(find(app, "beam.degraderSection"))
    assert in_viewport(toggle) and in_viewport(find(app, "beam.quick"))                   # 回してもトグルと名前の欄は見える
    assert in_viewport(find(app, "beam.degrader." + b.ws.beams[bid].degrader_id))
    flick.setProperty("contentY", 0)
    process()
    jump = find(app, "beam.degraderJump")
    assert jump.isVisible()
    click(app, jump)                                                                     # 「下で編集」でも同じ所へ
    process(450)
    assert in_viewport(find(app, "beam.degraderSection"))
    click(app, find(app, "degrader.detach"))                                             # 外すと節が閉じ、回しすぎを戻す
    process(100)
    assert b.ws.beams[bid].degrader_id == "" and not find(app, "beam.degraderSection").isVisible()
    assert flick.property("contentY") <= max(0.0, flick.property("contentHeight") - flick.height())
    assert not find(app, "beam.useDegrader").property("checked")


def test_mass_field_stays_put_when_inspector_opens(beam_page):
    """1440 で質量の欄を押すと右の欄が横に開いて中央が狭くなる。押した欄（と上の値の並び）が動かない。"""
    app = beam_page
    b = app.backend
    app.win.setWidth(1440)
    app.win.setHeight(900)
    process(200)
    assert not b.inspectorShown
    mass, ion = find(app, "beam.mass"), find(app, "beam.charge")
    m0, c0 = mass.mapToScene(QPointF(0, 0)), ion.mapToScene(QPointF(0, 0))
    click(app, mass)
    process(400)
    assert b.inspectorShown
    assert mass.mapToScene(QPointF(0, 0)) == m0 and ion.mapToScene(QPointF(0, 0)) == c0
    click(app, find(app, "beam.useDegrader"))                                         # 狭い中央でも名前の行に収まる
    process(450)
    flick_of(mass).setProperty("contentY", 0)
    process()
    head, jump = find(app, "beam.head"), find(app, "beam.degraderJump")
    assert jump.isVisible() and jump.mapToItem(head, QPointF(jump.width(), 0)).x() <= head.width()


def test_degrader_toggle_with_existing_wheels_shows_chooser(beam_page):
    app = beam_page
    b = app.backend
    did = b.degraders.createFromPreset("kasada-18")                                      # 作ってあるが、このビームには付けていない
    process()
    click(app, find(app, "beam.useDegrader"))
    process(450)
    bid = b.selection[0]
    assert b.ws.beams[bid].degrader_id == ""                                             # 勝手には付けない
    assert not find(app, "beam.degraderEditor").isVisible()
    chip = find(app, "beam.degrader." + did)
    assert chip.isVisible() and in_viewport(chip)
    click(app, chip)
    assert b.ws.beams[bid].degrader_id == did


def test_foil_is_called_haku(beam_page):
    app = beam_page
    b = app.backend
    click(app, find(app, "beam.useDegrader"))
    process(300)
    kinds = find(app, "degrader.kind.1").property("model")
    kinds = kinds.toVariant() if hasattr(kinds, "toVariant") else kinds
    assert kinds == ["穴", "箔", "遮蔽"] and text_of(find(app, "degrader.addFoil")) == "箔"
    assert all("フォイル" not in str(it.property("text")) for it in walk(app.root) if it.inherits("QQuickText"))
    did = b.ws.beams[b.selection[0]].degrader_id
    assert b.degraders.detail(did)["entries"][1]["kindLabel"] == "箔"


# ---- 遮蔽の「十分厚い（本人確認）」は無い ---------------------------------------------------------

def test_shield_status_removed_from_ui_and_backend(beam_page):
    app = beam_page
    b = app.backend
    click(app, find(app, "beam.useDegrader"))
    process(300)
    did = b.ws.beams[b.selection[0]].degrader_id
    ta = 4
    assert find_all(app, f"degrader.declared.{ta}") == []
    assert text_of(find(app, f"degrader.check.{ta}")) == "ビームを止める"
    assert "declaredStops" not in b.degraders.detail(did)["entries"][ta]
    assert b.degraders.setEntry(did, ta, "declared_stops", True) != ""                   # もう編集できる項目ではない
    b.degraders.setEntry(did, ta, "thickness_um", "")                                    # 厚さが無くても注意は出さない
    assert b.degraders.detail(did)["warnings"] == []
    assert all("十分厚い" not in str(it.property("text")) for it in walk(app.root) if it.inherits("QQuickText"))


def test_old_saved_shield_with_declared_stops_still_loads(tmp_path, qapp):
    """旧版のワークスペース（declared_stops つきの遮蔽）を読める。値は捨て、遮蔽は止める扱い。"""
    import json

    from srim_studio.app.degrader_ctl import shield_text
    from srim_studio.core.workspace import Workspace
    ws = Workspace(tmp_path / "workspace.json")
    ws.seed()
    ws.save()
    data = json.loads(ws.path.read_text(encoding="utf-8"))
    data["degraders"] = {"d-old": {"id": "d-old", "name": "旧", "mode": "fractions", "n_slots": 0, "slot_map": [],
                                   "entries": [{"kind": "open", "percent": 50.0},
                                               {"kind": "shield", "formula": "Ta", "thickness_um": None, "percent": 50.0,
                                                "label": "厚い Ta 遮蔽", "declared_stops": True}]}}
    ws.path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    ws2 = Workspace(ws.path)
    assert ws2.load() is None
    d = ws2.degraders["d-old"]
    assert d.entries[1].kind == "shield" and "declared_stops" not in d.entries[1].to_dict()
    from srim_studio.core.degrader import validate
    assert validate(d) == ([], [])
    assert shield_text({"label": "厚い Ta 遮蔽", "stops": True, "declared": True, "range_um": None}) == "ビームを止める（遮蔽）"
    assert shield_text({"label": "x", "stops": None, "range_um": None}) == "ビームを止める（遮蔽）"


# ---- イオン数 ----------------------------------------------------------------------------

def test_ion_count_on_beam_page_seeds_new_calcs(beam_page):
    app = beam_page
    b = app.backend
    ions = find(app, "beam.ions")
    assert ions.property("value") == "30000" and b.flowIons == 30000
    assert "30,000" in " ".join(str(it.property("text")) for it in walk(find(app, "actionBar")) if it.inherits("QQuickText"))
    set_text(app, ions, "abc")
    assert "整数" in ions.property("hint") and b.flowIons == 30000
    set_text(app, ions, "0")
    assert "1 以上" in ions.property("hint") and b.flowIons == 30000
    set_text(app, ions, "3000000000")                                                   # 上限（int に収まる 99,999,999）
    assert "以下" in ions.property("hint") and b.flowIons == 30000
    b.ws.ui["flowIons"] = 3_000_000_000                                                  # 壊れた保存でも既定に戻して読む
    assert b.flowIons == 30000
    set_text(app, ions, "5,000")
    assert b.flowIons == 5000 and ions.property("hint") == "" and b.ws.ui["flowIons"] == 5000
    assert "5,000" in " ".join(str(it.property("text")) for it in walk(find(app, "actionBar")) if it.inherits("QQuickText"))
    click(app, find(app, "beam.makeCalc"))
    assert b.currentKind == "calc" and b.selection
    assert all(b.ws.calcs[c].n_ions == 5000 for c in b.selection)
    other = b.createCalcs([mid_of(b, "SiO2")], [next(iter(b.ws.beams))], 700)            # 明示した数はそのまま
    assert b.ws.calcs[other[0]].n_ions == 700


# ---- テーマ・書体 ----------------------------------------------------------------------------

@pytest.mark.parametrize("mode", ["light", "dark"])
def test_beam_page_clean_in_both_themes_with_popups(beam_page, qml_env, mode):
    app = beam_page
    app.backend.themeMode = mode
    process(150)
    assert missing_glyphs(app.root) == []
    click(app, find(app, "beam.periodicButton"))
    key(app, Qt.Key_Right)
    assert missing_glyphs(app.root) == []
    key(app, Qt.Key_Escape)
    click(app, find(app, "beam.energyUnit"))
    assert missing_glyphs(app.root) == []
    key(app, Qt.Key_Escape)
    click(app, find(app, "beam.useDegrader"))
    process(300)
    assert missing_glyphs(app.root) == []
    assert qml_env.messages == []
