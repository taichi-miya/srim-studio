"""English で開いた画面の歯止め：日本語の残り・はみ出し・書体、化学式の誤認。各画面のタスクが SCREENS に足していく。"""
import re
from dataclasses import replace
from pathlib import Path

import i18n_later
import pytest
from i18n_later import allowed
from i18n_residue_scan import has_japanese
from PySide6.QtCore import Q_ARG, Q_RETURN_ARG, QMetaObject, QPointF, Qt
from test_ui_shell import app_window, find, find_all, no_qt_messages, open_app, process  # noqa: F401

from srim_studio import i18n
from srim_studio.app.qmlcheck import missing_glyphs


class ScreenProblems(AssertionError):
    """English の画面に日本語・はみ出し・書体の問題がある（xfail はこれだけを予定どおりの失敗にする）。"""


@pytest.fixture
def backend_fake_en(request, qapp):
    """English の Backend。Backend が作る時に決める文（コマンドの登録など）があるので、作る前に en にする。"""
    i18n.set_language("en")
    b = request.getfixturevalue("backend_fake")
    yield b
    i18n.set_language("ja")


@pytest.fixture
def app_window_en(open_app, backend_fake_en):
    return open_app(backend_fake_en)     # 橋の lang も作った時に決まる


# ---- 画面：English の主窓を、その画面まで進めて、調べる根の項目を返す ----

_TIPS_SAMPLE = (
    "## {dup}\nBody of a card.\nSource: Book, 1.1\n\n"
    "## A new card\nBody of a new card.\nSource: Book, 1.2\n\n"
    "## A heading that is far too long to fit within thirty characters\nBody.\nSource: Book, 1.3\n\n"
    "## A card without a source\nBody only.")


def _settings_roots(app, *, candidates):
    """設定の全節（言語の再起動の行・SRIM の取り込み・Tips の貼り付け欄と読めたカード・実行と分割・チュートリアルと認定…）。"""
    b = app.backend
    b.setSetting("language", "ja")                          # 英語の画面で「再起動すると…」の行を出す
    b.setSetting("no_draw", True)                           # 描画の停止の状態の文
    b.tipStore.commit("## An imported card\nBody.\nSource: Book, 1.1", [])     # 「取り込んだ Tips を消す」を出す
    b.settingsRequested.emit()
    process(150)
    b._set_import(candidates=candidates, state="running", done=3, total=10,
                  text=i18n.t("settings.import.running", path="C:\\SRIM-download.zip"))   # 開いた時の探し直しを上書きする
    tips = find(app, "settings.tips")
    tips.setProperty("open", True)
    tips.setProperty("armedClear", True)
    find(app, "settings.tips.input").setProperty("text", _TIPS_SAMPLE.format(dup="An imported card"))
    process(600)
    content = find(app, "settingsClose").parentItem().parentItem()
    roots = []
    for sec in content.childItems():
        roots.append(sec)
    return [r for r in roots if r.isVisible()]


def _settings(app):
    return _settings_roots(app, candidates=[{"path": "D:\\Downloads\\SRIM-2013.zip", "kind": "zip"},
                                            {"path": "C:\\SRIM", "kind": "folder"}])


def _settings_no_candidates(app):
    return _settings_roots(app, candidates=[])


def _one_material(app):
    """空の作業：材料を SiO2 の 1 つだけにして選ぶ（ライブラリの材料名は 4 冊目の文）。"""
    b = app.backend
    keep = next(i for i, m in b.ws.materials.items() if m.name == "SiO2")
    for i in list(b.ws.materials):
        if i != keep:
            del b.ws.materials[i]
    b._refresh()
    b.select("material", keep, "single")
    process(150)


def _frame_parts(app):
    """主窓の枠（中央の各段の画面は含めない）：上のタブ・左の履歴・準備の枠・右の欄の切り替え・ステータスバー。"""
    parts = [find(app, n) for n in ("topTabs", "history", "setupFrame", "inspector.refTabs", "statusBar")]
    return [p for p in parts if p.isVisible()]       # 右の欄の切り替えは材料の段だけ


def _setup(app):
    _one_material(app)
    return _frame_parts(app)


def _setup_sort_menu(app):
    """部品棚の並べ替えの選択肢（押すと開く）。枠の根に含まれる。"""
    from test_ui_shell import click
    _one_material(app)
    click(app, find(app, "sortButton"))
    assert find(app, "sortMenu").isVisible()
    return _frame_parts(app)


def _setup_other_steps(app):
    """ビーム・計算・シーケンスの段の部品棚（見出し・新規・状態の文）。"""
    _one_material(app)
    app.backend.step = 1
    process(150)
    return _frame_parts(app)


def _palette(app):
    from test_ui_shell import key
    _one_material(app)
    key(app, "Ctrl+K")
    process(100)
    return [find(app, "palette")]


def _analysis(app):
    app.backend.mode = "analysis"
    process(150)
    return [find(app, n) for n in ("topTabs", "history", "statusBar")]


def _status_running(app):
    """ステータスバーの実行中の形：進み・見積もり・待ち・並列数・残り・終了予定・中止（一言の文は 7 冊目なので外す）。"""
    from fakes import FakeRunner
    from test_ui_shell import wait
    b = app.backend
    b._runner_factory = lambda *a, **k: FakeRunner(*a, step_sec=2.0, **k)
    mid = next(i for i, m in b.ws.materials.items() if m.name == "SiO2")
    cid = b.createCalcs([mid], [next(iter(b.ws.beams))])
    assert b.run.start(cid) == ""
    for _ in range(100):
        if b.run.runningCount:
            break
        wait(50)
    process(300)
    names = ("statusPipeline", "statusConcurrency", "statusRunning", "statusRemaining", "statusFinish", "statusCancel")
    return [find(app, n) for n in names]


def _library_material(app, *, layer=True):
    """ライブラリの石英（SiO2）を作業に足して選ぶ（材料名・分類名は 4 冊目の文）。layer なら層 1 を選んだ状態
    （右の欄は詳しい設定に替わる）。"""
    b = app.backend
    mid = b.library.createMaterial("sio2-quartz")
    assert mid
    assert b.edit("material", [mid], "name", "Quartz") == ""     # 作業の材料の名前は利用者のデータ（ライブラリの名前は 4 冊目）
    b.select("material", mid, "single")
    if layer:
        b.setFocusPath(["material", mid, 0])
    process(250)
    return mid


def _material_view(app):
    _library_material(app)
    return [find(app, "materialView")]


def _material_ratio(app):
    """「元素と比」：周期表で元素を選んでいる所と、wt% の入れ方の一言・元素表。"""
    _library_material(app)
    mv = find(app, "materialView")
    mv.setProperty("compMode", "ratio")
    process(150)
    mv.setProperty("basis", "wt")
    QMetaObject.invokeMethod(mv, "openPicker")
    process(250)
    return [mv]


def _material_vol(app):
    """vol% の相の欄（密度の出典の一言・換算の説明）。"""
    _library_material(app)
    mv = find(app, "materialView")
    mv.setProperty("compMode", "ratio")
    mv.setProperty("basis", "vol")
    process(300)
    return [mv]


def _material_two_layers(app):
    """層を足した 2 層の材料：空の層の案内・層の並べ替え・層を選ぶ案内・この材料を使う計算。"""
    b = app.backend
    mid = _library_material(app)
    b.createCalcs([mid], [next(iter(b.ws.beams))])
    b.addLayer(mid)
    b.startLayerPick(mid, 1)
    b.setFocusPath(["material", mid, 1])
    process(300)
    return [find(app, "materialView")]


def _expand(app, name):
    sec = find(app, name)
    if not sec.property("expanded"):
        QMetaObject.invokeMethod(sec, "_toggle")
    process(350)


def _open_info(app, prefix, rows):
    """先頭の候補の ⓘ（詳しい札）を開く。"""
    from test_ui_calc import scroll_to
    from test_ui_shell import click
    rid = rows[0]["id"]
    btn = find(app, f"{prefix}Info.{rid}")
    scroll_to(app, btn)
    click(app, btn)
    process(350)


def _material_inspector(app):
    """元素 Si の E_d の文献の候補を開いた所（絞り込み・並べ替え・おすすめ度・ⓘ の札まで）。"""
    mid = _library_material(app)
    app.backend.setFocusField(["material", mid, 0, "Si"], "e_d")
    process(400)
    _expand(app, "edSection")
    _open_info(app, "ed", app.backend.edCandidates(mid, 0, "Si", "", "citations"))
    return [find(app, "materialInspector")]


def _material_inspector_layer(app):
    """層を選んだ所：基本・密度の文献（同じ組成の SRIM の論文を含む）。"""
    mid = _library_material(app)
    app.backend.setFocusField(["material", mid, 0], "density")
    process(400)
    _expand(app, "densitySection")
    _open_info(app, "param", app.backend.paramCandidates(mid, 0, "density", ""))
    return [find(app, "materialInspector")]


def _material_inspector_binding(app):
    """lattice の欄を押した所（SRIM の既定値の札と、その ⓘ の説明）。"""
    from test_ui_shell import click
    mid = _library_material(app)
    app.backend.setFocusField(["material", mid, 0, "Si"], "lattice")
    process(400)
    click(app, find(app, "inspector.bindingSourceInfo"))
    process(300)
    assert find(app, "inspector.bindingSourceCard").isVisible()
    return [find(app, "materialInspector")]


def _material_manual(app):
    """手入力の値（E_d・密度）と、vol% で入れた組成（密度の出典は保存される混合則の文）、母相の値を流用した微量元素。"""
    b = app.backend
    mid = _library_material(app)
    assert b.setAtom(mid, 0, "Si", "e_d", "33") == ""
    assert b.edit("material", [mid], "layer0.density", "2.5") == ""
    process(200)
    roots = [find(app, "materialView")]
    assert b.setLayerVolume(mid, 0, ["SiO2"], [100], [2.65]) == ""
    b.setFocusPath(["material", mid, 0])
    process(350)
    return roots + [find(app, "materialView"), find(app, "materialInspector")]


def _material_multi(app):
    """材料を 2 つ選んだ所：選び方の案内・「N 件の材料」・「混在」。"""
    b = app.backend
    mid = _library_material(app, layer=False)
    other = next(i for i in b.ws.materials if i != mid)
    b.select("material", other, "toggle")
    process(300)
    assert sorted(b.inspector["ids"]) == sorted([mid, other]) and "layers" not in b.inspector, b.inspector
    find(app, "inspector").setProperty("refTab", 1)             # 右の欄は「値の候補」（材料の名前をまとめて直す欄）
    process(300)
    return [find(app, "materialView"), find(app, "materialInspector")]


def _library(app):
    """右の欄のライブラリ：材料の一覧・分類・検索（ホバーで出る「＋」「入れる」は行の中身と同じ文）。"""
    _library_material(app, layer=False)
    return [find(app, "libraryPanel")]


def _library_detail(app):
    """ライブラリの 1 件の中身（i）：組成・密度（おすすめ度）・元素ごとの E_d と理由。"""
    from test_ui_shell import click
    _library_material(app, layer=False)
    panel = find(app, "libraryPanel")
    panel.setProperty("query", "SiO2")
    process(250)
    click(app, find(app, "library.info.lib:sio2-quartz"))
    process(250)
    assert find(app, "library.detail").isVisible()
    return [panel]


def _library_mine(app):
    """マイ材料の一覧（空のときの案内）。"""
    _library_material(app, layer=False)
    panel = find(app, "libraryPanel")
    panel.setProperty("source", "mine")
    process(250)
    return [panel]


def _beam_open(app, *, inspector=True):
    """材料（SiO2）とビームを選んで 2 ビームを開いた所。右の欄はビームのインスペクター。"""
    _one_material(app)
    b = app.backend
    b.goToBeams()
    b.select("beam", next(iter(b.ws.beams)), "single")
    if inspector:
        b.setInspectorShown(True)
    process(250)


def _beam_roots(app):
    return [find(app, "beamView")] + [i for i in _all_items(find(app, "inspector")) if i.objectName() == "beamInspector" and i.isVisible()]


def _all_items(it):
    yield it
    for c in it.childItems():
        yield from _all_items(c)


def _beam(app):
    """ビームの画面と右のインスペクター（基本・質量の文献の候補）。"""
    _beam_open(app)
    return _beam_roots(app)


def _beam_quick(app):
    """名前の欄に打ったときの読み取り結果（直す点つき）。"""
    from test_ui_shell import type_into
    _beam_open(app)
    type_into(app, find(app, "beam.quick"), "Al 1.5 MeV 2+ 30 deg")
    process(200)
    return _beam_roots(app)


def _beam_quick_error(app):
    """名前の欄に読めない行を打ったときの一言（単位が無い・Backend が検査する入射角）。"""
    from test_ui_shell import type_into
    _beam_open(app)
    field = find(app, "beam.quick")
    type_into(app, field, "Si 3")                       # 単位が無い（core/beamtext.py の文）
    process(200)
    assert find(app, "beam.quick.preview").property("kind") == "error"
    type_into(app, field, " MeV 120 deg")               # 入射角（Backend の文）
    process(200)
    assert find(app, "beam.quick.preview").property("kind") == "error"
    return _beam_roots(app)


def _beam_errors(app):
    """欄の下に出る直し方の一言（イオン・エネルギー・入射角・価数・質量・イオン数）。"""
    _beam_open(app)
    b = app.backend
    bv = find(app, "beamView")
    ids = [next(iter(b.ws.beams))]
    bv.setProperty("ionHint", b.edit("beam", ids, "ion", "Zz"))
    bv.setProperty("energyHint", i18n.t("beam.err.energy_nan"))
    bv.setProperty("angleHint", b.edit("beam", ids, "angle_deg", "95"))
    bv.setProperty("chargeHint", b.edit("beam", ids, "charge", "0"))
    bv.setProperty("massHint", b.edit("beam", ids, "mass", "-1"))
    bv.setProperty("ionsHint", b.setFlowIons("0"))
    process(250)
    return _beam_roots(app)


def _beam_periodic(app):
    """周期表の浮く面（いまのイオンを強調・押した元素の名前と Z）。"""
    from test_ui_shell import click
    _beam_open(app)
    click(app, find(app, "beam.periodicButton"))
    assert find(app, "beam.ionPopup").property("open")
    process(250)
    return _beam_roots(app) + [find(app, "beam.ionPopup.box")]


def _beam_mass_candidates(app):
    """質量の欄を押した所：質量の文献の候補（右の欄）。"""
    _beam_open(app)
    b = app.backend
    bid = next(iter(b.ws.beams))
    b.setFocusPath(["beam", bid])
    b.setFocusField(["beam", bid], "mass")
    process(350)
    return _beam_roots(app)


def _beam_mass_manual(app):
    """質量を手で入れた所（出典なし）と、文献の候補を適用した所（出典は保存された文字列をそのまま出す）。"""
    _beam_open(app)
    b = app.backend
    bid = next(iter(b.ws.beams))
    assert b.edit("beam", [bid], "mass", "27.9") == ""
    b.setFocusField(["beam", bid], "mass")
    process(350)
    roots = _beam_roots(app)
    assert "No source" in [i.property("text") for i in _all_items(find(app, "beamView")) if i.objectName() == "beam.massSource"]
    row = b.massCandidates(bid)[0]
    assert b.applyMassRecord(bid, row["id"]) == "" and b.ws.beams[bid].mass_source
    process(350)
    return roots + _beam_roots(app)


def _beam_multi(app):
    """ビームを 2 つ選んだ所：「N beams」・混在（イオンもエネルギーも違う）・複数の計算を作る主ボタン。"""
    _beam_open(app)
    b = app.backend
    first = next(iter(b.ws.beams))
    b.create("beam")
    other = next(i for i in b.ws.beams if i != first)
    assert b.edit("beam", [other], "ion", "Al") == "" and b.edit("beam", [other], "energy_keV", "500") == ""
    b.select("beam", first, "single")
    b.select("beam", other, "toggle")
    process(300)
    return _beam_roots(app)


def _beam_none(app):
    """材料もビームも選んでいない所：「ビームを選ぶ」と、撃つ材料が無い案内。"""
    _beam_open(app)
    b = app.backend
    b.select("material", next(iter(b.ws.materials)), "toggle")
    b.select("beam", next(iter(b.ws.beams)), "toggle")
    process(300)
    return [find(app, "beamView")]


def _beam_no_beam(app):
    """材料だけ選んでいる所：撃つビームを選ぶ案内。"""
    _beam_open(app)
    app.backend.select("beam", next(iter(app.backend.ws.beams)), "toggle")
    process(300)
    return [find(app, "beamView")]


def _ptr(item):
    from shiboken6 import getCppPointer
    return getCppPointer(item)[0]


def _without(root, name):
    """root の中から objectName が name の項目（と中身）を外した、見えている根の並び（外す部品は別の冊の担当）。"""
    target = next(i for i in _all_items(root) if i.objectName() == name)
    chain, it = set(), target.parentItem()
    while it is not None:
        chain.add(_ptr(it))
        if _ptr(it) == _ptr(root):
            break
        it = it.parentItem()
    out = []

    def rec(node):
        for c in node.childItems():
            if _ptr(c) == _ptr(target) or not c.isVisible():
                continue
            if _ptr(c) in chain:
                rec(c)
            else:
                out.append(c)
    rec(root)
    return out


def _beam_degrader(app):
    """ディグレーダーを付けたビーム：トグル・「下で編集」・選ぶ欄（スロット 18・スロット 1・割合・未完成）・作る欄と、
    インスペクターの節（種類ごとの確認の一言：抜けたエネルギー・止まる・止まらない恐れ・未確認）。
    編集の部品 DegraderEditor は 9 冊目。"""
    _beam_open(app, inspector=False)
    b = app.backend
    bid = next(iter(b.ws.beams))
    did = b.degraders.createFromPreset("kasada-18")
    one_slot, fractions, bad = (b.degraders.createEmpty(m) for m in ("slots", "fractions", "fractions"))
    assert b.degraders.addEntry(bad, "foil") == ""     # 箔の材料が無い → 未完成
    for d, name in ((one_slot, "Wheel B"), (fractions, "Wheel C"), (bad, "Wheel D")):
        b.ws.degraders[d].name = name                  # 作った時の名前（既定の名前は 9 冊目）の代わりに、利用者が付けた名前
    b.degraders.changed.emit()
    b.degraders.attach(bid, did)
    entries = b.degraders.detail(did)["entries"]
    foils = [e["name"] for e in entries if e["kind"] == "foil"]
    shield = next(e["name"] for e in entries if e["kind"] == "shield")
    b.degraders._checks[bid] = {"state": "done", "error": "", "foils": [
        {"label": foils[0], "energy_out_keV": 2500.0}],
        "shields": [{"label": shield, "range_um": 3.0, "stops": True}]}
    b.degraders.checksChanged.emit()
    b.setInspectorShown(True)
    process(500)
    return _without(find(app, "beamView"), "beam.degraderEditor") + _beam_roots(app)[1:]


def _beam_degrader_unattached(app):
    """ディグレーダーのトグルを入れた直後で、まだ付けていない形（選ぶか新しく作る案内・作る欄）。"""
    _beam_open(app, inspector=False)
    b = app.backend
    for d in list(b.ws.degraders):
        del b.ws.degraders[d]
    bv = find(app, "beamView")
    bv.setProperty("degWanted", True)
    process(300)
    return _without(bv, "beam.degraderEditor")


def _beam_preview(app):
    """計算の画面の試し撃ち（見積もりのあと）：判定の行・飛跡の図の軸・止まった数・標的を厚くするリンク、
    止まらなかった数（突き抜けと後方散乱を分けられないとき）・飛跡を出せなかったとき。"""
    from fakes import FakeRunner
    from test_ui_shell import click, close_estimate_dialog, wait
    _one_material(app)
    b = app.backend
    b._runner_factory = lambda *a, **k: FakeRunner(*a, preview_ok=lambda i: i != 1, **k)
    mid = next(iter(b.ws.materials))
    first = next(iter(b.ws.beams))
    beams = [first]
    for _ in range(2):
        b.create("beam")
        beams.append(next(i for i in b.ws.beams if i not in beams))
    ids = b.createCalcs([mid], beams)
    b.currentKind = "calc"
    b.select("calc", ids[0], "single")
    for i in ids[1:]:
        b.select("calc", i, "toggle")
    process(250)
    click(app, find(app, "calc.reestimate"))
    for _ in range(100):
        if all(b.run.previewFor(i) for i in ids):
            break
        wait(50)
    process(400)
    close_estimate_dialog(app)
    b.run._previews[ids[1]]["data"]["counted"] = False       # 突き抜けと後方散乱を分けられない形
    b.run._previews[ids[2]].update(data=None, error="RANGE_3D.txt を読めません: x")
    b.run.previewsChanged.emit()
    process(400)
    panels = [i for i in _all_items(app.root) if i.objectName().startswith("previewPanel.") and i.isVisible()]
    assert len(panels) == 3
    return panels


def _calc_open(app, n=1, *, inspector=True, runner=None):
    """材料（SiO2）と n 本のビームで計算を n 件作り、3 計算を開いた所。右の欄は計算のインスペクター。"""
    from fakes import FakeRunner
    _one_material(app)
    b = app.backend
    kw = runner or {}
    b._runner_factory = lambda *a, **k: FakeRunner(*a, **k, **kw)
    mid = next(iter(b.ws.materials))
    beams = [next(iter(b.ws.beams))]
    for _ in range(n - 1):
        b.create("beam")
        beams.append(next(i for i in b.ws.beams if i not in beams))
    ids = b.createCalcs([mid], beams)
    b.currentKind = "calc"
    b.select("calc", ids[0], "single")
    for i in ids[1:]:
        b.select("calc", i, "toggle")
    b.step = 2
    if inspector:
        b.setInspectorShown(True)
    process(300)
    return ids


def _calc_roots(app):
    return [find(app, "calcView")] + [i for i in _all_items(find(app, "inspector")) if i.objectName() == "calcInspector" and i.isVisible()]


def _calc_wait_estimate(app, phase):
    from test_ui_shell import wait
    dlg = find(app, "estimateDialog")
    for _ in range(200):
        if dlg.property("phase") == phase:
            break
        wait(50)
    assert dlg.property("phase") == phase
    process(300)


def _calc(app):
    """未見積もりの計算 1 件：①〜④ の段・並列数のスライダー・下端の帯・インスペクター（出力ファイルと詳細の節も開く）。"""
    ids = _calc_open(app)
    b = app.backend
    assert b.edit("calc", ids, "disk", [1, 1, 1, 1, 1, 0]) == ""     # COLLISIONS をオンにした警告も出す
    for name in ("calc.diskSection", "calc.detailSection"):
        find(app, name).setProperty("expanded", True)
    find(app, "calc.splitMore").setProperty("open", True)
    process(300)
    return _calc_roots(app)


def _calc_modes(app):
    """計算モード：Full cascade（注意書き）と表面スパッタリング（モードの説明・「番号 3」）。"""
    ids = _calc_open(app)
    app.backend.edit("calc", ids, "calc", 2)
    process(250)
    roots = _calc_roots(app)
    return roots


def _calc_mode3(app):
    ids = _calc_open(app)
    app.backend.edit("calc", ids, "calc", 3)
    process(250)
    return _calc_roots(app)


def _calc_mode4(app):
    ids = _calc_open(app)
    app.backend.edit("calc", ids, "calc", 4)
    process(250)
    return _calc_roots(app)


def _calc_multi(app):
    """計算を 3 件選んだ所：混在・表（計算・所要・状態）・実行の順番と時刻。"""
    from test_ui_shell import click, close_estimate_dialog
    ids = _calc_open(app, 3)
    click(app, find(app, "calc.reestimate"))
    _calc_wait_estimate(app, "done")
    close_estimate_dialog(app)
    process(300)
    return _calc_roots(app)


def _calc_estimated(app):
    """見積もり済み：このPCに合う並列数（棒の図・理由・開いた理由の一覧）・分割実行の切り替え・見積もりの行。"""
    from test_ui_shell import click, close_estimate_dialog
    _calc_open(app)
    click(app, find(app, "calc.reestimate"))
    _calc_wait_estimate(app, "done")
    close_estimate_dialog(app)
    find(app, "calc.splitMore").setProperty("open", True)
    find(app, "calc.advice").setProperty("explain", True)
    process(400)
    return _calc_roots(app)


def _calc_estimated_manual(app):
    """見積もり済みで、並列数を手動にした所（「おまかせにする」・手動の注記）。"""
    from test_ui_shell import click, close_estimate_dialog
    ids = _calc_open(app)
    click(app, find(app, "calc.reestimate"))
    _calc_wait_estimate(app, "done")
    close_estimate_dialog(app)
    app.backend.seq.setThreads(ids, 3)
    process(400)
    return _calc_roots(app)


def _calc_dialog_running(app):
    """見積もりの窓（見積もっている間）：段の印・経過と残り・説明。一言（core/activity.py）は 3 冊目。"""
    from test_ui_shell import click
    _calc_open(app, runner={"step_sec": 3.0})
    click(app, find(app, "calc.reestimate"))
    _calc_wait_estimate(app, "running")
    return [find(app, "estimateDialog.card")]


def _calc_dialog_done(app):
    from test_ui_shell import click
    _calc_open(app)
    click(app, find(app, "calc.reestimate"))
    _calc_wait_estimate(app, "done")
    return [find(app, "estimateDialog.card")]


def _calc_dialog_done_multi(app):
    from test_ui_shell import click
    _calc_open(app, 2)
    click(app, find(app, "calc.reestimate"))
    _calc_wait_estimate(app, "done")
    return [find(app, "estimateDialog.card")]


def _calc_dialog_failed(app):
    from test_ui_shell import click
    from fakes import FakeRunner

    class Broken(FakeRunner):
        def estimate(self, jobs):
            raise RuntimeError("no SRIM")
    _calc_open(app)
    app.backend._runner_factory = lambda *a, **k: Broken(*a, **k)
    click(app, find(app, "calc.reestimate"))
    _calc_wait_estimate(app, "failed")
    return [find(app, "estimateDialog.card")]


def _calc_dialog_cancelled(app):
    from test_ui_shell import click
    _calc_open(app, runner={"step_sec": 3.0})
    click(app, find(app, "calc.reestimate"))
    _calc_wait_estimate(app, "running")
    click(app, find(app, "estimateDialog.cancel"))
    _calc_wait_estimate(app, "cancelled")
    return [find(app, "estimateDialog.card")]


def _calc_running(app):
    """実行中：進み具合・残り・終了予定・下端の帯。"""
    from test_ui_shell import wait
    ids = _calc_open(app, runner={"step_sec": 2.0})
    b = app.backend
    assert b.run.start(ids) == ""
    for _ in range(100):
        if b.run.runningCount:
            break
        wait(50)
    process(400)
    return _calc_roots(app)


def _calc_done(app):
    """実行が終わった計算：結果を見る・複製・照射時間の見積もり。"""
    from test_ui_shell import wait
    ids = _calc_open(app)
    b = app.backend
    assert b.run.start(ids) == ""
    for _ in range(300):
        if b.ws.calcs[ids[0]].state == "done" and b.run.state == "idle":
            break
        wait(50)
    assert b.ws.calcs[ids[0]].state == "done"
    process(500)
    return _calc_roots(app)


def _calc_failed(app):
    """失敗した計算 1 件と中止した計算 1 件（状態の札・もう一度実行・最初から実行）。"""
    ids = _calc_open(app, 2)
    b = app.backend
    b.ws.calcs[ids[0]].state, b.ws.calcs[ids[0]].error = "failed", "x"
    b.ws.calcs[ids[1]].state = "cancelled"
    b._refresh()
    b.select("calc", ids[0], "single")
    process(300)
    first = _calc_roots(app)
    return first


def _calc_cancelled(app):
    ids = _calc_open(app)
    b = app.backend
    b.ws.calcs[ids[0]].state = "cancelled"
    b._refresh()
    b.select("calc", ids[0], "single")
    process(300)
    return _calc_roots(app)


def _calc_empty(app):
    """バッチが 1 つも無いシーケンス。"""
    _one_material(app)
    b = app.backend
    b.currentKind = "calc"
    b.step = 2
    process(300)
    return [find(app, "calcView")]

def _seq_open(app, n=3, *, place=2, runner=None):
    """材料（SiO2）と n 本のビームで計算を n 件作り、先頭の place 件を並びに入れて 4 シーケンスを開いた所（残りは未配置）。"""
    from fakes import FakeRunner
    _one_material(app)
    b = app.backend
    kw = runner or {}
    b._runner_factory = lambda *a, **k: FakeRunner(*a, **k, **kw)
    mid = next(iter(b.ws.materials))
    beams = [next(iter(b.ws.beams))]
    for _ in range(n - 1):
        b.create("beam")
        beams.append(next(i for i in b.ws.beams if i not in beams))
    ids = b.createCalcs([mid], beams)
    b.seq.addToSequence(ids[:place])
    b.currentKind = "calc"
    b.step = 3
    process(300)
    return ids


def _sequence(app):
    """バッチ 2 つ（1 つは失敗）＋ 未配置 1 つ・2 つ目のグループ（失敗したら残りを止める）。"""
    ids = _seq_open(app)
    b = app.backend
    b.ws.calcs[ids[0]].state, b.ws.calcs[ids[0]].error = "failed", "x"
    gid = b.seq.groupBatches([ids[1]])
    b.seq.setOnFailure(gid, "stop")
    b._refresh()
    b.select("calc", ids[1], "single")
    process(300)
    return [find(app, "sequenceView")]


def _sequence_estimated(app):
    """見積もり済み：所要・時刻・時間の帯・合計・開始と終了予定・下端の帯。"""
    from test_ui_shell import click, close_estimate_dialog
    _seq_open(app, 3, place=3)
    click(app, find(app, "seq.estimate"))
    _calc_wait_estimate(app, "done")
    close_estimate_dialog(app)
    process(400)
    return [find(app, "sequenceView")]


def _sequence_running(app):
    """実行中：待ち・実行中の状態・進み・残り・下端の帯。"""
    from test_ui_shell import wait
    _seq_open(app, 2, place=2, runner={"step_sec": 2.0})
    b = app.backend
    assert b.seq.runAll() == ""
    for _ in range(100):
        if b.run.runningCount:
            break
        wait(50)
    process(400)
    return [find(app, "sequenceView")]


def _sequence_empty(app):
    """バッチが 1 つも無いシーケンス（並べる・見積もる・すべて実行の段）。"""
    _one_material(app)
    app.backend.step = 3
    process(300)
    return [find(app, "sequenceView")]


def _sequence_history(app):
    """左の履歴：失敗を含む実行・完了した実行・待ちの実行の状態の文（Backend 側 app/seqctl.py の文）。"""
    from test_ui_shell import wait
    ids = _seq_open(app, 2, place=2)
    b = app.backend
    b.ws.calcs[ids[0]].state, b.ws.calcs[ids[0]].error = "failed", "x"
    assert b.seq.runAll() == ""
    for _ in range(300):
        if b.seq._queue is None and b.run.state == "idle":
            break
        wait(50)
    b._refresh()
    process(400)
    return [find(app, "history")]


def _sequence_presets(app):
    """3 計算の「計算の設定」の部品棚（backend.seq.calcPresets の名前と説明）。"""
    _calc_open(app)
    process(300)
    return [find(app, "setupFrame")]


def _deg_open(app, *, checks=True):
    """カサダ研のホイールを付けたビームを開き、編集の部品（DegraderEditor）を根にして返す準備。
    利用者が付ける名前の代わりに、ビームの名前の欄は触らない（既定の名前は English で作られる）。"""
    _beam_open(app, inspector=False)
    b = app.backend
    bid = next(iter(b.ws.beams))
    did = b.degraders.createFromPreset("kasada-18")
    assert b.degraders.attach(bid, did) == ""
    entries = b.degraders.detail(did)["entries"]
    names = [e["name"] for e in entries]
    if checks:
        b.degraders._checks[bid] = {"state": "done", "error": "", "foils": [
            {"label": names[1], "thickness_um": 5.0, "energy_out_keV": 2500.0, "range_um": 11.0},
            {"label": names[2], "thickness_um": 5.5, "energy_out_keV": 0.0, "range_um": 11.0},
            {"label": names[3], "thickness_um": 6.0, "energy_out_keV": None, "range_um": 11.0}],
            "shields": [{"label": names[4], "thickness_um": 50.0, "range_um": 5.0, "straggle_um": 0.3, "stops": True}]}
        b.degraders.checksChanged.emit()
    process(400)
    return b, bid, did, names


def _deg_editor(app):
    return find(app, "beam.degraderEditor")


def _degrader_slots(app):
    """スロットで定義したホイール：リング・表・割合の帯・確かめた結果（抜けるエネルギー・ほぼ止まる・見積もれない・止まる）・
    リングを指しているときの真ん中の文。"""
    b, bid, did, names = _deg_open(app)
    ring = find(app, "degrader.ring")
    ring.setProperty("hoverSlot", 4)
    process(150)
    assert find(app, "degraderRingHover").property("text") == names[4]
    return [_deg_editor(app)]


def _degrader_may_not_stop(app):
    """遮蔽が止まらない恐れ・確かめている途中・材料を選ぶ一覧（開いた所）・並べ直しの知らせ（kind=info）。"""
    b, bid, did, names = _deg_open(app)
    b.degraders._checks[bid]["shields"][0].update(thickness_um=2.0, stops=False)
    b.degraders.checksChanged.emit()
    b.degraders.setEntry(did, 4, "thickness_um", 2)
    ed = _deg_editor(app)
    QMetaObject.invokeMethod(ed, "setCount", Qt.ConnectionType.DirectConnection, Q_ARG("QVariant", 0), Q_ARG("QVariant", 4))
    ed.setProperty("pickFor", "1")
    process(300)
    assert find(app, "degrader.lastError").property("text") == "Slots were regrouped in the order of the types (fix the actual layout on the ring)"
    assert find(app, "degrader.picker").isVisible()
    return [ed]


def _degrader_check_states(app):
    """確かめた結果の欄の別の形：確かめていない・確かめている・確かめられなかった。"""
    b, bid, did, names = _deg_open(app, checks=False)
    ed = _deg_editor(app)
    out = {}
    b.degraders._checks[bid] = {"state": "running", "error": "", "shields": [], "foils": []}
    b.degraders.checksChanged.emit()
    process(150)
    out["running"] = find(app, "degrader.checkState").property("text")
    b.degraders._checks[bid] = {"state": "failed", "error": i18n.t("degrader.err.no_srim_setup"), "shields": [], "foils": []}
    b.degraders.checksChanged.emit()
    process(150)
    out["failed"] = find(app, "degrader.checkState").property("text")
    assert out == {"running": "Checking…", "failed": "Could not check (SRIM or the work folder is not set)"}, out
    return [ed]


def _degrader_fractions(app):
    """割合で定義したホイール（表の割合の列・注意の文）と、スロットへ換算する欄（丸めの表・ずれの注意）。"""
    b, bid, did, names = _deg_open(app, checks=False)
    assert b.degraders.setMode(did, "fractions") == ""
    process(200)
    ed = _deg_editor(app)
    ed.setProperty("convN", 4)
    ed.setProperty("convOpen", True)
    QMetaObject.invokeMethod(ed, "reload", Qt.ConnectionType.DirectConnection)
    process(300)
    assert find(app, "degrader.convert").isVisible()
    return [ed]


def _degrader_incomplete(app):
    """作りかけのホイール（割合・箔の材料なし・厚さなし・割り当てていないスロットのエラーと注意）。"""
    b, bid, did, names = _deg_open(app, checks=False)
    new = b.degraders.createEmpty("slots")
    assert b.degraders.addEntry(new, "foil") == ""
    assert b.degraders.addEntry(new, "shield") == ""
    assert b.degraders.setSlotCount(new, 4) == ""
    assert b.degraders.attach(bid, new) == ""
    process(400)
    ed = _deg_editor(app)
    assert find(app, "degrader.error").isVisible()
    return [ed]


def _degrader_run(app, *, plan_only):
    from test_app_degrader import DegFakeRunner
    from test_ui_shell import wait
    _one_material(app)
    b = app.backend
    b._runner_factory = DegFakeRunner
    bid = next(iter(b.ws.beams))
    did = b.degraders.createFromPreset("kasada-18")
    assert b.degraders.attach(bid, did) == ""
    cid = b.createCalcs([next(iter(b.ws.materials))], [bid])[0]
    b.currentKind = "calc"
    b.select("calc", cid, "single")
    b.step = 2
    process(300)
    if plan_only:
        return b, bid, did, cid
    assert b.degraders.start(cid) == ""
    for _ in range(300):
        if b.degraders.run["state"] == "idle" and b.ws.calcs[cid].state == "done":
            break
        wait(50)
    assert b.ws.calcs[cid].state == "done"
    process(300)
    return b, bid, did, cid


def _degrader_plan(app):
    """計算の画面のディグレーダーの見込み（種類ごとのジョブの表・深さの範囲の注意・見積もりをしない説明）。"""
    _degrader_run(app, plan_only=True)
    plan = find(app, "degraderPlan")
    assert plan.isVisible() and find(app, "degraderPlan.table").isVisible()
    return [plan]


def _degrader_plan_running(app):
    """実行中：進み具合とジョブごとの状態（完了・実行中・待ち）。"""
    b, bid, did, cid = _degrader_run(app, plan_only=True)
    dg = b.degraders
    dg._run_state = {"state": "running", "calcId": cid, "progress": 0.4, "error": "", "bundle": "", "remainingSec": -1,
                     "remainingText": "—", "jobs": [
                         {"name": "type_open", "state": "done", "doneIons": 10, "totalIons": 10, "stage": ""},
                         {"name": "type_foil1", "state": "running", "doneIons": 4, "totalIons": 10, "stage": ""},
                         {"name": "type_foil2", "state": "pending", "doneIons": 0, "totalIons": 10, "stage": ""}]}
    dg.runChanged.emit()
    process(300)
    return [find(app, "degraderPlan")]


def _degrader_breakdown(app, *, own, stops):
    import json
    from pathlib import Path
    b, bid, did, cid = _degrader_run(app, plan_only=False)
    rid = {Path(r.path).name: r.id for r in b._results.values()}
    bundle = Path(b._results[rid["combined"]].path).parent
    summ = json.loads((bundle / "degrader.json").read_text(encoding="utf-8"))
    name = b.degraders.detail(did)["entries"][4]["name"]
    summ["shield_checks"] = [{"label": name, "thickness_um": 2.0 if not stops else 50.0, "range_um": 5.0, "straggle_um": 0.3, "stops": stops}]
    (bundle / "degrader.json").write_text(json.dumps(summ, ensure_ascii=False), encoding="utf-8")
    b.mode = "analysis"
    b.openResult(rid["combined"], 0)
    process(400)
    bd = find(app, "analysis.degrader")
    assert bd.isVisible()
    if own:
        bd.setProperty("own", True)
        process(200)
    return [bd]


def _degrader_breakdown_weighted(app):
    """分析：合成を開いたときの種類ごとの重ね描き（寄与・Φ 未入力の注意・種類ごとの表・遮蔽の判定の 1 行 = 止まる）。"""
    return _degrader_breakdown(app, own=False, stops=True)


def _degrader_breakdown_own(app):
    """同じ画面の「そのスロットだけ」と、遮蔽が止まらない恐れのとき。"""
    return _degrader_breakdown(app, own=True, stops=False)


def _results_open(app, n=1, *, select=True):
    """合成の結果フォルダを n 件作って読み込み、分析で開く（select なら 1 件目だけ選ぶ。n 件選ぶなら比較）。"""
    from pathlib import Path
    from fakes import write_result
    from test_ui_shell import wait
    from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput
    b = app.backend
    si = TargetAtom("Si", 14, 28.0855, 1 / 3, 37.0, 2.0, 4.7)
    o = TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
    inp = TrimInput(Beam("Si", 14, 27.977, 3000.0), [Layer("SiO2", 30000.0, 2.65, [si, o])], 30000, calc=1, seed=1)
    out = Path(b._cfg.out_dir)
    for i in range(n):
        d = write_result(out, f"2024092{8 + i}_SiO2_Si_3MeV", inp)
        (d / "methods.txt").write_text("Si ions of 3 MeV were calculated with SRIM-2013 (synthetic data).\n", encoding="utf-8")
    b.refreshResults()
    for _ in range(200):
        if len(b.results.ids()) == n:
            break
        wait(50)
    assert len(b.results.ids()) == n
    b.mode = "analysis"
    b.currentKind = "result"
    if select:
        ids = b.results.ids()
        b.select("result", ids[0], "single")
        for i in ids[1:]:
            b.select("result", i, "toggle")
    process(300)
    return b


def _analysis_roots(app):
    return [find(app, "analysisView"), find(app, "analysisInspector")]


def _analysis_empty(app):
    """結果が 1 件も無い所：案内・ボタン・右の欄の一言。"""
    app.backend.mode = "analysis"
    app.backend.currentKind = "result"
    process(300)
    return [find(app, "resultView"), find(app, "resultInspector")]


def _analysis_none_selected(app):
    """結果はあるが選んでいない所：手順・最新の結果へのボタン（左の一覧を畳んだ形の手順も）。"""
    _results_open(app, 1, select=False)
    app.backend.leftCollapsed = True
    process(200)
    return [find(app, "resultView"), find(app, "resultInspector")]


def _analysis_no_phi(app):
    """結果を 1 件開いた所（照射量 Φ はまだ入れていない）：見出し・図の案内・右の欄（計画・範囲・きまり）。"""
    _results_open(app, 1)
    return _analysis_roots(app)


def _analysis_phi(app):
    """Φ・計画（目標 dpa から）を入れた所：dpa の図・範囲の段・計算の流れ・照射の計画の出力・出力密度の目安。"""
    b = _results_open(app, 1)
    a = b.analysis
    a.setPhi("1e16")
    a.setPlan("current_uA", "0.20")
    a.setPlan("charge", "2")
    a.setPlan("area_cm2", "1")
    a.setPlan("target_dpa", "1")
    b._cfg.power_warn_W_cm2 = 5.0
    b.analysis.sync()
    process(300)
    _expand(app, "analysis.flowSection")
    _expand(app, "analysis.rulesSection")
    return _analysis_roots(app)


def _flow_overflows(app) -> list[str]:
    """計算の流れの箱（名前と記号・単位）と矢印の注で、箱・矢印の幅を超える文。"""
    out = []
    flow = app.backend.analysis.flow
    for name in [f"flow.{n['id']}" for n in flow["nodes"]] + [f"flowEdge.{e['id']}" for e in flow["edges"] if e["id"] != "join"]:
        box = find(app, name)
        assert box.isVisible() and box.width() > 0, name
        for it, kind in _visible_texts(box):
            left = it.mapToItem(box, QPointF(0, 0)).x()
            right = left + _painted_width(it, kind)
            if left < 0 or right > box.width() - 4:
                out.append(f"{name}: {it.property('text')!r} {left:.0f}〜{right:.0f} / {box.width():.0f}")
    return out


@pytest.mark.parametrize("width,node_w", [(1700, 128), (1440, 112)])
def test_flow_figure_labels_fit_their_boxes(app_window_en, width, node_w):
    """「Calculation flow」の図：どの深さの範囲でも、広い図でも狭い図でも、English が箱と矢印からはみ出さない。"""
    from srim_studio.core.flow import short_region
    app = app_window_en
    app.win.setWidth(width)
    app.win.setHeight(800)
    process(300)
    _analysis_phi(app)
    a = app.backend.analysis
    seen, bad = set(), []
    # 図の範囲は代表の範囲。目標 dpa からの計画のときだけ、計画で選んだ範囲
    for mode, pick in (("current", a.setRepresentative), ("dpa", a.setPlanRegion)):
        if mode == "dpa":
            a.setPlanMode("dpa")
        for r, name in [(r["id"], r["name"]) for r in a.regions]:
            assert pick(r) == ""
            process(200)
            assert find(app, "flow.n").width() == find(app, "flow.dpa").width() == node_w
            assert find(app, "flowEdge.vac-vac_cm").property("note") == f"{name} average"
            assert find(app, "flow.dpa").property("unit") == short_region(name)
            seen.add((mode, r))
            bad += [f"{mode} {r} {x}" for x in _flow_overflows(app)]
    assert {(m, r) for m in ("current", "dpa") for r in ("damage_layer", "indent", "pillar", "peak")} <= seen
    assert not bad, "\n".join(bad)


def _analysis_power_over(app):
    """出力密度の目安を超えた形（Exceeds guideline …）。"""
    b = _results_open(app, 1)
    a = b.analysis
    a.setPhi("1e16")
    a.setPlan("current_uA", "0.20")
    a.setPlan("charge", "2")
    a.setPlan("area_cm2", "1")
    a.setPlan("target_dpa", "1")
    b._cfg.power_warn_W_cm2 = 0.1
    a.sync()
    process(300)
    return _analysis_roots(app)


def _analysis_degrader(app):
    """ディグレーダーの結果の分析：計画の「当たる時間」の字（beam-on）。"""
    _degrader_breakdown(app, own=False, stops=True)
    a = app.backend.analysis
    a.setPhi("1e16")
    a.setPlan("current_uA", "0.20")
    a.setPlan("charge", "2")
    a.setPlan("area_cm2", "1")
    a.setPlan("target_dpa", "1")
    process(300)
    assert find(app, "planOut.duty").isVisible()
    return [find(app, "analysisInspector")]


def _analysis_time_mode(app):
    """計画の「時間から」と「Φ から」（入力欄の名前・求め方の字）。"""
    b = _results_open(app, 1)
    a = b.analysis
    a.setPhi("1e16")
    a.setPlanMode("time")
    a.setPlan("time_s", "3600")
    a.setPlan("current_uA", "0.2")
    process(300)
    return _analysis_roots(app)


def _analysis_indent(app):
    """押し込みの塑性域の帯を選んだ所：押し込みの上限 2 本（t/5・t/8.4）の名前・ⓘ の出典・ナノインデンテーションと
    マイクロピラーの節（t の決め方・安全側の線 t/10・ピラーの比）。"""
    b = _results_open(app, 1)
    a = b.analysis
    a.setPhi("1e16")
    a.selectRegion("indent")
    process(300)
    _expand(app, "analysis.indentSection")
    _expand(app, "analysis.pillarSection")
    info = find(app, "analysis.limitInfo.primary")
    from test_ui_shell import click
    click(app, info)
    process(300)
    return _analysis_roots(app)


def _analysis_indent_peak_mode(app):
    """t を「ピークの深さ」にした形（ラベルが切り替わる）。"""
    b = _results_open(app, 1)
    a = b.analysis
    a.setPhi("1e16")
    assert a.setRule("damage_edge_mode", "peak", "") == ""
    process(300)
    _expand(app, "analysis.indentSection")
    return _analysis_roots(app)


def _analysis_custom_region(app):
    """任意の範囲を足した所（消す・自動に戻す・プラトーの端）。"""
    b = _results_open(app, 1)
    a = b.analysis
    a.setPhi("1e16")
    a.addRegion()
    a.setRegionBounds("plateau", 0.0, 1.0, True)
    process(300)
    return _analysis_roots(app)


def _analysis_info(app):
    """結果の情報（基本・論文用の 1 文・引用文献を開いた所・使った E_d・詳細）。"""
    b = _results_open(app, 1)
    b.analysis.setPhi("1e16")
    process(200)
    _expand(app, "result.referencesSection")
    _expand(app, "result.detailSection")
    return _analysis_roots(app)


def _analysis_export_menu(app):
    """書き出す形式のプルダウンを開いた所（6 つの形式の名前）。"""
    from test_ui_shell import click
    _results_open(app, 1)
    dd = find(app, "analysis.exportFormat")
    click(app, dd)
    process(300)
    return [find(app, "analysis.exportFormat.popup"), dd]


def _compare(app):
    """結果を 2 件選んだ比較（損傷）・注入イオン。"""
    _results_open(app, 2)
    return [find(app, "compareView"), find(app, "resultInspector")]


def _compare_implant(app):
    _results_open(app, 2)
    app.backend.compare.mode = "implant"
    process(300)
    return [find(app, "compareView"), find(app, "resultInspector")]


# ---- チュートリアルの枠（12 冊目）。章・段・問の文（chapters.json・quizzes.json）は 5 冊目 ----

def _tour_start(app, chapter="1", *, begin=0):
    """第 1 章の SiC に要る元素を足した元素データで、章の入口（序章があればその先）を開く。begin 回〔始める〕を押す。"""
    from tutorial_helpers import atom_tutorial
    b = app.backend
    b._atomdata = atom_tutorial()
    assert b.tour.start(chapter) == ""
    for _ in range(begin):
        b.tour.begin()
    process(500)
    return b.tour


def _tour_goto(app, chapter, step_id):
    t = _tour_start(app, chapter, begin=2)
    t._go(next(i for i, s in enumerate(t._steps) if s["id"] == step_id))
    process(600)
    return t


def _tour_card(app):
    process(300)
    return [find(app, "tour.card")]


def _tour_opening(app):
    _tour_start(app)
    assert app.backend.tour.screen == "opening"
    titles = find_all(app, "tour.openingBoxTitle")
    assert len(titles) == 4
    over = [t.property("text") for t in titles if t.width() > t.parentItem().width()]
    assert not over, f"章の箱から見出しがはみ出す: {over}"
    return _tour_card(app)


def _tour_intro(app):
    t = _tour_start(app, begin=1)
    assert t.screen == "intro"
    return _tour_card(app)


def _tour_step_read(app):
    """読む段（見るところ・もっと読む・脚注）。「…」のメニューも開く。"""
    t = _tour_goto(app, "1", "1-7")
    ov = find(app, "tourOverlay")
    ov.setProperty("moreOpen", True)
    ov.setProperty("menuOpen", True)
    process(300)
    assert t.step["kind"] == "read"
    return _tour_card(app)


def _tour_step_operate(app):
    """操作の段（☐・見るところ・目印が見えないときの一言）。"""
    t = _tour_goto(app, "1", "1-3")
    assert t.step["kind"] == "operate"
    find(app, "tourOverlay").setProperty("menuOpen", True)
    process(300)
    return _tour_card(app)


def _tour_step_figure_wheel(app):
    _tour_goto(app, "2", "2-4")
    return _tour_card(app)


def _tour_step_figure_indent(app):
    _tour_goto(app, "4", "4-9")
    return _tour_card(app)


def _tour_quiz_intro(app):
    t = _tour_goto(app, "2", "2-q")
    assert t.quiz["phase"] == "intro"
    return _tour_card(app)


def _tour_quiz_wrong(app):
    """選ぶ問にまちがえて答えた所（印・解説・返事・次へ）。"""
    t = _tour_goto(app, "2", "2-q")
    t.quizBegin()
    process(200)
    qid = t.quiz["qid"]
    t.hint(qid)
    process(100)
    t.answer(qid, [next(i for i, p in enumerate(t.quiz["parts"][0]["options"]) if p["orig"] != 0)])
    process(300)
    assert t.quiz["locked"]
    return _tour_card(app)


def _tour_quiz_number(app):
    """数値の問（例の書き方の案内・ヒント・答える）と、まちがえたあとの「まちがい　正解は …」。"""
    t = _tour_goto(app, "3", "3-q")
    t.quizBegin()
    from tutorial_helpers import quiz_answers
    for qid in ("Q3-1", "Q3-2"):
        t.answer(qid, quiz_answers(app.backend, qid))
        t.quizNext()
    process(200)
    qid = t.quiz["qid"]
    assert qid == "Q3-3"
    t.hint(qid)
    process(300)
    return _tour_card(app)


def _tour_quiz_number_wrong(app):
    t = _tour_goto(app, "3", "3-q")
    t.quizBegin()
    from tutorial_helpers import quiz_answers
    for qid in ("Q3-1", "Q3-2"):
        t.answer(qid, quiz_answers(app.backend, qid))
        t.quizNext()
    t.answer("Q3-3", ["12345"])
    process(300)
    return _tour_card(app)


def _tour_quiz_done(app):
    from tutorial_helpers import quiz_answers
    t = _tour_goto(app, "2", "2-q")
    t.quizBegin()
    for _ in range(6):
        if t.quiz["phase"] == "done":
            break
        qid = t.quiz["qid"]
        t.answer(qid, quiz_answers(app.backend, qid))
        t.quizNext()
    process(300)
    assert t.quiz["phase"] == "done"
    return _tour_card(app)


def _tour_end_earned(app):
    """章の終わり（バッジをもらった）：最後の章ではないので次の章へ。"""
    t = _tour_start(app, begin=2)
    for q in t._c.quiz_ids("1"):
        t.store.quiz("1", q)["solved"] = True
    t._end_chapter()
    process(900)
    assert t.screen == "end" and t.card["justEarned"]
    return _tour_card(app)


def _tour_end_pending(app):
    """章の終わり（確認問題に合格していない）：代わりにやった段があるとき。"""
    t = _tour_start(app, begin=2)
    t.store.step_done("1", "1-2", True)
    t._end_chapter()
    process(500)
    assert t.screen == "end" and not t.card["earnedAt"]
    return _tour_card(app)


def _tour_end_locked(app):
    """章の終わり（次の章は SRIM が要る）。"""
    t = _tour_start(app, "2", begin=2)
    for q in t._c.quiz_ids("2"):
        t.store.quiz("2", q)["solved"] = True
    app.backend._srim_ok = False
    t._end_chapter()
    process(600)
    assert t.card["nextLocked"]
    return _tour_card(app)


def _tour_end_certified(app):
    """第 4 章の終わりで認定（4 つそろった）。"""
    t = _tour_start(app, "4", begin=2)
    for c in "123":
        t.store.chapter(c)["badge"]["earned_at"] = "2026-12-15"
    for q in t._c.quiz_ids("4"):
        t.store.quiz("4", q)["solved"] = True
    t._end_chapter()
    process(900)
    assert t.card["certified"]
    return _tour_card(app)


def _practice_open(app, alias):
    """English で作った練習用の作業で、例題の結果を分析で開く（引用文献・詳細の欄も開く）。"""
    b = app.backend
    t = _tour_start(app, "4", begin=2)
    assert b.practice_active() and b.ws.ui["tutorial"]["lang"] == "en"
    b.mode = "analysis"
    b.currentKind = "result"
    b.select("result", t.result_ids()[alias], "single")
    process(600)
    _expand(app, "result.referencesSection")
    _expand(app, "result.detailSection")
    return [find(app, "history"), *_analysis_roots(app)]


def _shown(roots) -> list[str]:
    return [it.property("text") or "" for r in roots for it, _k in _visible_texts(r)]


def _practice_history(app):
    """English で作った練習用の作業：左の履歴の一覧（例題 A・B の名前）と、例題 A の結果を開いた札。"""
    roots = _practice_open(app, "A.kp")
    shown = _shown(roots)
    assert any("Example A: SiC (3C, high-purity CVD)" in x for x in shown), shown
    assert any("Example B: F82H" in x for x in shown), shown
    assert find(app, "result.referencesSection").isVisible()
    return roots


def _practice_example_b(app):
    """同じ作業で例題 B（ディグレーダーの合成の結果）を開いた所：ホイールの名前・注意・遮蔽の行・種類の名前。"""
    roots = _practice_open(app, "B.combined")
    shown = _shown(roots)
    assert any("Thick Ta shield" in x for x in shown), shown
    return roots


def _tour_profile_card(app):
    """右上の札のカード：進み・やり直し中・代わりにやった段・まだ。"""
    from test_ui_shell import click
    b = app.backend
    st = b.tour.store
    st.chapter("1")["state"] = "done"
    st.chapter("1")["badge"]["earned_at"] = "2026-12-15"
    st.chapter("2")["state"] = "in_progress"
    st.chapter("2")["step"] = "2-3"
    st.step_done("3", "3-1", True)
    st.chapter("4")["state"] = "done"
    b.tour.changed.emit()
    process(100)
    click(app, find(app, "tour.profile"))
    process(300)
    assert find(app, "tour.profileCard").isVisible()
    return [find(app, "tour.profileCard")]


def _tour_profile_locked(app):
    """SRIM が無い PC の札のカード（第 3 章が受けられない）と、練習中の「練習を終える」。"""
    from test_ui_shell import click
    b = app.backend
    b._srim_ok = False
    b.srimChanged.emit()
    st = b.tour.store
    st.chapter("1")["state"] = "in_progress"
    st.chapter("1")["step"] = "1-q"
    b.tour.changed.emit()
    process(100)
    click(app, find(app, "tour.profile"))
    process(300)
    return [find(app, "tour.profileCard")]


def _tour_settings_certified(app):
    """設定の「チュートリアルと認定」（認定済み・名前と所属・前の版の認定・初回の答え）。"""
    b = app.backend
    st = b.tour.store
    for c in "1234":
        st.chapter(c)["state"] = "done"
        st.chapter(c)["badge"]["earned_at"] = "2026-12-15"
    st.try_certify("0.1.0")
    st.data["certification"]["history"] = [{"issued_at": "2026-11-01", "kind": "major"}]
    st.set_first_answer("later")
    b.tour.setCertificate("Taro Tester", "Example University")
    b.settingsRequested.emit()
    process(300)
    return [find(app, "settings.tutorialSection")]


def _tour_settings_plain(app):
    """設定の「チュートリアルと認定」（まだ受けていない：始める・記録・初回の答え）。"""
    b = app.backend
    st = b.tour.store
    st.chapter("2")["state"] = "in_progress"
    st.chapter("2")["step"] = "2-3"
    b.tour.changed.emit()
    b.settingsRequested.emit()
    process(300)
    return [find(app, "settings.tutorialSection")]


def _tour_first_launch(app, srim=True):
    from tutorial_helpers import atom_tutorial
    b = app.backend
    b._atomdata = atom_tutorial() if srim else None
    b.tour.changed.emit()
    dlg = find(app, "firstLaunch")
    dlg.setProperty("visible", True)
    process(300)
    return [find(app, "firstLaunch.card")]


def _tour_first_launch_no_srim(app):
    return _tour_first_launch(app, srim=False)


def _tour_certificate(app):
    """修了証（PNG に書き出す絵。窓の外に置かれる）：名前・所属つき。"""
    b = app.backend
    st = b.tour.store
    for c in "1234":
        st.chapter(c)["badge"]["earned_at"] = "2026-12-15"
    st.try_certify("0.1.0")
    b.tour.setCertificate("Taro Tester", "Example University")
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlComponent
    qml = Path(__file__).resolve().parent.parent / "srim_studio" / "qml" / "tutorial" / "Certificate.qml"
    comp = QQmlComponent(app.engine, QUrl.fromLocalFile(str(qml)))     # 書き出しと同じ部品を、画面の窓の外に作って描く
    cert = comp.create(app.engine.rootContext())
    assert cert is not None, comp.errors()
    cert.setParentItem(app.root)
    cert.setX(app.root.width() + 50)
    app._cert_keep = (comp, cert)
    process(600)
    return [cert]


def _tour_tips(app):
    """計算中の Tips の枠（見出し・前／次・止める）。カードの中身は 5 冊目。"""
    app.backend.tipStore.commit("## A tip\nA tip body.\nSource: Book, 1.1\n\n## Another tip\nAnother body.\nSource: Book, 1.2", [])   # 取り込んだ Tips（利用者のデータ）
    _calc_running(app)
    tips = find(app, "calc.tipsBelow")
    assert tips.isVisible(), "Tips の枠が出ていない"
    return [tips]


SCREENS = {
    "settings": _settings,
    "settings_no_candidates": _settings_no_candidates,
    "shell_status_running": _status_running,
    "shell_setup": _setup,
    "shell_setup_sort_menu": _setup_sort_menu,
    "shell_setup_beam_step": _setup_other_steps,
    "commands_palette": _palette,
    "shell_analysis": _analysis,
    "material": _material_view,
    "material_ratio": _material_ratio,
    "material_vol": _material_vol,
    "material_two_layers": _material_two_layers,
    "material_inspector": _material_inspector,
    "material_inspector_layer": _material_inspector_layer,
    "material_inspector_binding": _material_inspector_binding,
    "material_manual": _material_manual,
    "material_multi": _material_multi,
    "library": _library,
    "library_detail": _library_detail,
    "library_mine": _library_mine,
    "beam": _beam,
    "beam_quick": _beam_quick,
    "beam_quick_error": _beam_quick_error,
    "beam_errors": _beam_errors,
    "beam_periodic": _beam_periodic,
    "beam_mass_candidates": _beam_mass_candidates,
    "beam_mass_manual": _beam_mass_manual,
    "beam_multi": _beam_multi,
    "beam_none": _beam_none,
    "beam_no_beam": _beam_no_beam,
    "beam_degrader": _beam_degrader,
    "beam_degrader_unattached": _beam_degrader_unattached,
    "beam_preview": _beam_preview,
    "calc": _calc,
    "calc_modes": _calc_modes,
    "calc_mode3": _calc_mode3,
    "calc_mode4": _calc_mode4,
    "calc_multi": _calc_multi,
    "calc_estimated": _calc_estimated,
    "calc_estimated_manual": _calc_estimated_manual,
    "calc_dialog_running": _calc_dialog_running,
    "calc_dialog_done": _calc_dialog_done,
    "calc_dialog_done_multi": _calc_dialog_done_multi,
    "calc_dialog_failed": _calc_dialog_failed,
    "calc_dialog_cancelled": _calc_dialog_cancelled,
    "calc_running": _calc_running,
    "calc_done": _calc_done,
    "calc_failed": _calc_failed,
    "calc_cancelled": _calc_cancelled,
    "calc_empty": _calc_empty,
    "sequence": _sequence,
    "sequence_estimated": _sequence_estimated,
    "sequence_running": _sequence_running,
    "sequence_empty": _sequence_empty,
    "sequence_history": _sequence_history,
    "sequence_presets": _sequence_presets,
    "degrader_slots": _degrader_slots,
    "degrader_may_not_stop": _degrader_may_not_stop,
    "degrader_check_states": _degrader_check_states,
    "degrader_fractions": _degrader_fractions,
    "degrader_incomplete": _degrader_incomplete,
    "degrader_plan": _degrader_plan,
    "degrader_plan_running": _degrader_plan_running,
    "degrader_breakdown": _degrader_breakdown_weighted,
    "degrader_breakdown_own": _degrader_breakdown_own,
    "analysis_empty": _analysis_empty,
    "analysis_none_selected": _analysis_none_selected,
    "analysis_no_phi": _analysis_no_phi,
    "analysis_phi": _analysis_phi,
    "analysis_time_mode": _analysis_time_mode,
    "analysis_power_over": _analysis_power_over,
    "analysis_degrader": _analysis_degrader,
    "analysis_indent": _analysis_indent,
    "analysis_indent_peak_mode": _analysis_indent_peak_mode,
    "analysis_custom_region": _analysis_custom_region,
    "analysis_info": _analysis_info,
    "analysis_export_menu": _analysis_export_menu,
    "compare": _compare,
    "compare_implant": _compare_implant,
    "tour_opening": _tour_opening,
    "tour_intro": _tour_intro,
    "tour_step_read": _tour_step_read,
    "tour_step_operate": _tour_step_operate,
    "tour_step_figure_wheel": _tour_step_figure_wheel,
    "tour_step_figure_indent": _tour_step_figure_indent,
    "tour_quiz_intro": _tour_quiz_intro,
    "tour_quiz_wrong": _tour_quiz_wrong,
    "tour_quiz_number": _tour_quiz_number,
    "tour_quiz_number_wrong": _tour_quiz_number_wrong,
    "tour_quiz_done": _tour_quiz_done,
    "tour_end_earned": _tour_end_earned,
    "tour_end_pending": _tour_end_pending,
    "tour_end_locked": _tour_end_locked,
    "tour_end_certified": _tour_end_certified,
    "practice_history": _practice_history,
    "practice_example_b": _practice_example_b,
    "tour_profile_card": _tour_profile_card,
    "tour_profile_locked": _tour_profile_locked,
    "tour_settings_certified": _tour_settings_certified,
    "tour_settings_plain": _tour_settings_plain,
    "tour_first_launch": _tour_first_launch,
    "tour_first_launch_no_srim": _tour_first_launch_no_srim,
    "tour_certificate": _tour_certificate,
    "tour_tips": _tour_tips,
}

# まだ訳していない画面（そのタスクで外す）
XFAIL: dict[str, str] = {}


# ---- 検査 ----

def _is_mixed(it) -> bool:
    # 根が MixedText の部品（クラス名は部品の名前になる）も拾えるよう、MixedText だけが持つ性質で見分ける
    return it.property("formulas") is not None and it.property("underscores") is not None


def _where(it) -> str:
    names = []
    while it is not None:
        if it.objectName():
            names.append(it.objectName())
        it = it.parentItem()
    return " < ".join(names[:3]) or "(objectName なし)"


def _visible_texts(item):
    """見えている文の項目を (項目, 種類) で。MixedText は 1 つの文として扱い、中の断片は見ない。"""
    if not item.isVisible():
        return
    if _is_mixed(item):
        yield item, "mixed"
        return
    if item.inherits("QQuickText"):
        yield item, "text"
    elif item.inherits("QQuickTextInput") or item.inherits("QQuickTextEdit"):
        yield item, "input"
    for c in item.childItems():
        yield from _visible_texts(c)


def _painted_width(it, kind) -> float:
    """描いた文の幅。Text は contentWidth（wrapMode・elide の値は PySide から読めないため、描いた結果で見る）。"""
    if kind == "mixed":
        mw = it.property("maxWidth")
        return min(it.implicitWidth(), mw) if mw > 0 else it.implicitWidth()
    return it.property("contentWidth")


def _container(it, root):
    """文を収める箱：clip した最も近い祖先、無ければ画面の根。"""
    p = it.parentItem()
    while p is not None and p is not root:
        if p.clip():
            return p
        p = p.parentItem()
    return root


def _overflow(it, kind, root) -> str:
    """はみ出しの説明（無ければ ""）。1) 文の幅を超える 2) 収める箱（clip した祖先か画面の根）の右端を超える。"""
    if kind == "input":
        return ""                     # 入力欄は横に流れる
    pw, w = _painted_width(it, kind), it.width()
    if w > 0 and pw > w + 1:          # 折り返し・省略した文は幅に収まる。どちらも無い文は implicitWidth と同じ
        return f"幅 {w:.0f} < {pw:.0f} px"
    box = _container(it, root)
    right = it.mapToItem(box, QPointF(pw, 0)).x()
    if box.width() > 0 and right > box.width() + 1:
        return f"右端 {right:.0f} > 箱 {box.width():.0f} px（{box.objectName() or type(box).__name__}）"
    return ""


def english_problems(roots) -> list[str]:
    out = []
    for root in roots:
        for it, kind in _visible_texts(root):
            text = it.property("text") or ""
            if has_japanese(text) and not allowed(text, it):
                out.append(f"日本語: {text!r}  [{_where(it)}]")
            if over := _overflow(it, kind, root):
                out.append(f"はみ出し: {text!r} {over}  [{_where(it)}]")
        out += [f"書体: {p}" for p in missing_glyphs(root)]
    return out


# ---- English の主窓 ----

def test_english_app_opens(app_window_en):
    assert i18n.current() == "en"
    assert app_window_en.engine._i18n.lang == "en"
    assert app_window_en.root is not None


@pytest.mark.parametrize("name", [
    pytest.param(n, marks=pytest.mark.xfail(strict=True, raises=ScreenProblems, reason=XFAIL[n])) if n in XFAIL else n
    for n in SCREENS])
def test_english_screens(app_window_en, name):
    roots = SCREENS[name](app_window_en)
    assert roots and all(r.isVisible() for r in roots), f"{name} の画面が開いていない"
    problems = english_problems(roots)
    if problems:
        raise ScreenProblems(f"English の {name} の画面:\n" + "\n".join(problems))


def test_xfail_entries_are_screens():
    assert set(XFAIL) <= set(SCREENS)


# ---- 検査そのものの確かめ ----

CHECK_QML = '''import QtQuick
import components
Item {
    width: 600; height: 400
    component Wrapped: MixedText {}
    Column {
        UiText { objectName: "jp"; text: "照射量" }
        UiText { objectName: "en"; text: "Fluence" }
        UiText { objectName: "narrow"; width: 40; text: "A long English label" }
        UiText { objectName: "wrapped"; width: 40; wrapMode: Text.Wrap; text: "A long English label" }
        UiText { objectName: "elided"; width: 40; elide: Text.ElideRight; text: "A long English label" }
        MixedText { objectName: "mixed"; text: "3 MeV Si → 石英" }
        MixedText { objectName: "mixedNarrow"; width: 30; text: "Al2O3 target layer" }
        MixedText { objectName: "mixedElided"; maxWidth: 30; text: "Al2O3 target layer" }
        UiText { objectName: "hidden"; visible: false; text: "隠れた文" }
        TextInput { objectName: "input"; text: "入力" }
        UiText { objectName: "langName"; text: "日本語" }
        Wrapped { objectName: "wrappedMixed"; text: "石英 2 層" }
        Item {
            objectName: "clipBox"; width: 50; height: 20; clip: true
            UiText { objectName: "inClip"; text: "A long English label" }
        }
    }
}
'''


def _check_item(qml_env):
    from qt_helpers import load_inline
    return load_inline(CHECK_QML, size=(600, 400))


def test_checker_finds_japanese_and_overflow(qml_env):
    problems = english_problems([_check_item(qml_env)])
    got = sorted(re.search(r"\[(\w+)", p).group(1) + ":" + p.split(":")[0] for p in problems)
    assert got == ["inClip:はみ出し", "input:日本語", "jp:日本語", "mixed:日本語", "mixedNarrow:はみ出し",
                   "narrow:はみ出し", "wrappedMixed:日本語"], problems


def test_checker_honours_later_list(qml_env, monkeypatch):
    monkeypatch.setitem(i18n_later.LATER, "user_data", [re.compile(r"石英"), "jp", "input", "wrappedMixed"])
    problems = english_problems([_check_item(qml_env)])
    assert not [p for p in problems if p.startswith("日本語")], problems


def test_allowed_strips_only_the_matched_part(qml_env, monkeypatch):
    monkeypatch.setitem(i18n_later.LATER, "user_data", [re.compile(r"石英")])
    item = _check_item(qml_env)
    assert allowed("Material: 石英", item) and not allowed("石英 の計算", item)
    assert allowed("日本語", item)                     # 言語の名前はずっと残す


def test_checker_reports_missing_glyphs(qml_env):
    from qt_helpers import load_inline
    item = load_inline('import QtQuick\nimport components\nUiText { text: "Fluence \\u{1F600}" }')
    assert [p for p in english_problems([item]) if p.startswith("書体")]


# ---- 化学式の誤認：English の文が MixedText で下付きにならない ----

# 化学式に見える語を含むが、使う所で formulas: false にしている（か MixedText で出さない）キー：理由
FORMULAS_OFF: dict[str, str] = {}


@pytest.fixture
def subscripts(qml_env):
    from qt_helpers import load_inline
    mt = load_inline("import QtQuick\nimport components\nMixedText {}")

    def subs(s: str) -> list[str]:
        runs = QMetaObject.invokeMethod(mt, "runs", Qt.ConnectionType.DirectConnection,
                                        Q_RETURN_ARG("QVariant"), Q_ARG("QVariant", s))
        return [r["t"] for r in runs.toVariant() if r["k"] == "s"]
    return subs


def test_subscript_probe_works(subscripts):
    assert subscripts("Al2O3") == ["2", "3"]
    assert subscripts("No2") == ["2"]                    # 英語の No のあとに数字 → 下付きに誤認する形
    assert subscripts("In 3 layers") == [] and subscripts("Fluence 1e15 ions/cm2") == []


def _strings(v):
    return list(v.values()) if isinstance(v, dict) else [v]


def test_english_text_has_no_false_formulas(subscripts):
    ja, en = i18n.catalog("ja"), i18n.catalog("en")
    bad = []
    for k, v in en.items():
        if k in FORMULAS_OFF:
            continue
        ja_subs = sorted(s for x in _strings(ja.get(k, "")) for s in subscripts(x))
        for s in _strings(v):
            got = subscripts(s)
            if sorted(got) != ja_subs and got:      # ja と同じ化学式（例 Al2O3）の下付きは本物
                bad.append(f"{k}: {s!r} → 下付き {got}")
    assert not bad, ("English の文が化学式と誤認されて下付きになる（使う所に formulas: false を付けて"
                     " FORMULAS_OFF に書くか、言い回しを変える）:\n" + "\n".join(bad))


def test_formulas_off_keys_exist():
    assert set(FORMULAS_OFF) <= set(i18n.catalog("en"))


# ---- Ctrl+K のコマンド（English）----

def _command_texts(groups):
    for g in groups:
        yield g["title"]
        for it in g["items"]:
            yield it["text"]
            yield it["hint"]


def test_english_command_palette_groups(backend_fake_en):
    b = backend_fake_en
    sio2 = next(i for i, m in b.ws.materials.items() if m.name == "SiO2")
    for kind, ident in (("material", sio2), ("beam", next(iter(b.ws.beams)))):
        b.currentKind = kind
        b.select(kind, ident, "single")
        groups = b.commands("")
        texts = list(_command_texts(groups))
        assert not [t for t in texts if has_japanese(t)], texts
        assert groups[-1]["title"] == "View" and groups[0]["title"].startswith("For ")
    b.select("material", sio2, "single")
    titles = [g["title"] for g in b.commands("")]
    assert titles[:2] == ["For SiO2", "Calculation"] and "Recent" in titles
    assert [g["title"] for g in b.commands("yag")] == ["Matches"]
    assert any(i["text"] == "Open YAG" and i["hint"] == "Material" for g in b.commands("yag") for i in g["items"])
    assert b.registry.run(b, "nope.nothing") == "This command is not available"
    assert next(i["text"] for g in b.commands("") for i in g["items"] if i["id"] == "view.palette.cherenkov") \
        == "Colour scheme: Cherenkov blue (default)"


def test_english_chunks_caption_is_grammatical_for_any_count(backend_fake_en):
    for lanes, rounds in ((1, 3), (4, 1), (1, 1), (4, 3)):
        s = i18n.t("shell.setup.chunks", lanes=lanes, rounds=rounds, chunks=lanes * rounds + 1)
        assert s == f"{lanes} parallel × {rounds} sequential = {lanes * rounds + 1} chunks"
        assert "lane" not in s and "rounds" not in s


# ---- 設定の検査の文（English）----

def test_english_setting_validation_messages(backend_fake_en):
    b = backend_fake_en
    assert b.setSetting("theme", "pink") == ["The appearance setting must be “Match system”, “Light” or “Dark”."]
    assert b.setSetting("power_warn", "-3") == [
        "The power density guideline must be a number greater than 0 (W/cm²). If empty, nothing is compared."]
    assert b.setSetting("out_dir", "") == ["The output folder is empty. Choose a folder."]
    assert b.setSetting("nope", "x") == ["This setting cannot be changed"]
    assert b.setSetting("language", "fr") == ["This language cannot be selected"]
    assert not [m for k, v in (("motion", "x"), ("ed_policy", "x"), ("no_draw", "x")) for m in b.setSetting(k, v)
                if has_japanese(m)]


def test_english_restart_refusal_and_tips_messages(backend_fake_en, monkeypatch):
    b = backend_fake_en
    monkeypatch.setattr(b, "practice_active", lambda: True)
    assert b.restartApp() == "Leave practice before restarting"
    assert b.tipStore.commit("no cards here", [])["error"] == "There are no cards to import"
    n = {"added": 2, "replaced": 1, "skipped": 0}
    assert i18n.tn("settings.tips.imported", 1) == "Imported 1 Tips card"
    assert i18n.tn("settings.tips.imported", n["added"]) == "Imported 2 Tips cards"
    assert i18n.tn("settings.tips.clear_armed", 1) == "Press again to delete the 1 imported card"


# ---- 材料・層・元素・ライブラリの Backend の文（English）----

def test_english_material_backend_texts(backend_fake_en):
    """画面の callable で開かない失敗・確認の文と、元に戻すの見出し（backend.py は R1 で DONE_FILES に入れないので、ここで確かめる）。"""
    b = backend_fake_en
    mid = next(i for i, m in b.ws.materials.items() if m.name == "SiO2")
    def undo():
        return b._undo.undo_text
    seen = []

    def say(text):
        seen.append(text)
        return text

    assert say(b.edit("material", [mid], "layer0.density", "0")) == "The density of layer 1 (SiO2) must be greater than 0."
    assert say(b.edit("material", [mid], "layer0.width_um", "abc")) == "The thickness of layer 1 (SiO2) must be greater than 0."
    assert say(b.edit("material", [mid], "layer9.density", "1")) == "Layer 10 does not exist"
    assert say(b.edit("material", ["nope"], "name", "x")) == "Material not found"
    assert say(b.edit("material", [mid], "bogus", "x")) == "This item cannot be edited"
    assert say(b.setLayerFormula(mid, 9, "Al2O3")) == "Layer not found"
    assert say(b.setAtom(mid, 0, "Zz", "e_d", "1")) == "Element not found"
    assert say(b.setAtom(mid, 0, "Si", "e_d", "abc")) == "Si: enter E_d as a number."
    assert say(b.setAtom(mid, 0, "Si", "e_d", "-1")) == "Si: E_d must be greater than 0."
    assert say(b.setAtom(mid, 0, "Si", "lattice", "-1")) == "Si: lattice must be 0 or more."
    assert say(b.setAtom(mid, 0, "Si", "stoich", "abc")) == "Si: enter atomic ratio as a number."
    assert say(b.setAtom(mid, 0, "Si", "mass", "1")) == "This item cannot be edited"
    assert say(b.setLayerComposition(mid, 0, [], [], "at")) == "Choose at least one element"
    assert say(b.setLayerComposition(mid, 0, ["Si", "Si"], [1, 1], "at")) == "The same element appears twice"
    assert say(b.setLayerComposition(mid, 0, ["Zz"], [1], "at")) == "Not in the SRIM atomic data: Zz"
    assert say(b.setLayerComposition(mid, 0, ["Si"], [1], "x")) == "Unknown way of entering the composition"
    assert say(b.setLayerComposition(mid, 0, ["Si"], ["abc"], "wt")) == "Si: enter the wt% as a number."
    assert say(b.setLayerComposition(mid, 0, ["Si"], [0], "at")) == "The atomic ratio must be greater than 0."
    assert say(b.setLayerVolume(mid, 0, [], [], [])) == "Enter at least one phase"
    assert say(b.setLayerVolume(mid, 0, ["SiO2", "SiO2"], [50, 50], [2, 2])) == "The same phase appears twice"
    assert say(b.setLayerVolume(mid, 0, ["SiO2"], ["abc"], [2])) == "Enter the vol% of SiO2 as a number."
    assert say(b.setLayerVolume(mid, 0, ["SiO2"], [0], [2])) == "vol% must be greater than 0."
    assert say(b.fillLayer(mid, 0, mid)) == "A material cannot be put into itself"
    assert say(b.fillLayer(mid, 9, mid)) == "Layer not found"
    assert say(b.removeLayer(mid, 0)) == "The last remaining layer cannot be deleted"
    assert say(b.applyEdRecord(mid, 0, "Si", "nope")) == "This value cannot be applied"
    assert say(b.applySrimUsageSet(mid, 0, "nope")) == "This set of values cannot be applied"
    assert say(b.library.saveToMine("nope")) == "Material not found"
    assert say(b.library.deleteMine("nope")) == "No material with that name in My materials"
    assert say(b.library.fillLayer(mid, 9, "lib:sio2-quartz")) == "The target layer was not found"
    assert b.library.createMaterial("nope") == "" and b.notice["text"] == "That material is not in the library"
    assert b.library.createFromMine("nope") == "" and b.notice["text"] == "No material with that name in My materials"

    # 元に戻すの見出し
    assert b.edit("material", [mid], "name", "Quartz") == "" and undo() == "Rename material"
    assert b.edit("material", [mid], "note", "n") == "" and undo() == "Edit material note"
    assert b.edit("material", [mid], "layer0.density", "2.6") == "" and undo() == "Change density"
    assert b.edit("material", [mid], "layer0.width_um", "2") == "" and undo() == "Change thickness"
    assert b.setAtom(mid, 0, "Si", "e_d", "30") == "" and undo() == "Change E_d of Si"
    assert b.setAtom(mid, 0, "Si", "stoich", "2") == "" and undo() == "Change atomic ratio of Si"
    assert b.addLayer(mid) == "" and undo() == "Add layer"
    assert b.moveLayer(mid, 1, 0) == "" and undo() == "Move layer"
    assert b.removeLayer(mid, 0) == "" and undo() == "Delete layer"
    assert b.setLayerFormula(mid, 0, "SiO2") == "" and undo() == "Enter chemical formula"
    assert b.setLayerComposition(mid, 0, ["Si", "O"], [1, 3], "at") == "" and undo() == "Enter composition"
    assert b.setLayerVolume(mid, 0, ["SiO2"], [100], [2.65]) == "" and undo() == "Enter composition by vol%"
    assert b.notice["text"].startswith("Converted vol% to an atomic ratio. The density was also set to 2.65 g/cm³")
    b.setAtom(mid, 0, "Si", "e_d", "99")
    b.applyRecommendations(mid)
    assert undo() == "Apply recommended E_d values"
    # 層の名前の既定値（保存される）と、層に入れる・マイ材料の知らせ
    assert b.addLayer(mid) == ""
    assert b.ws.materials[mid].layers[-1].material.name == "Layer 2"
    new = b.create("material")
    assert b.ws.materials[new].name == "New material" and b.ws.materials[new].layers[0].material.name == "New material"
    assert b.library.fillLayer(mid, 1, "lib:al2o3-sapphire") == "" and undo().endswith(" in layer 2") and undo().startswith("Put ")
    assert b.notice["text"].startswith("Put ") and b.notice["text"].endswith(" in layer 2 (values come with sources)")
    assert b.library.saveToMine(mid) == "Only a single-layer material that has a composition can be saved to My materials"
    assert b.library.createMaterial("sio2-quartz")
    assert undo().startswith("Create material “")
    assert b.notice["text"].startswith("Added “") and b.notice["text"].endswith(" as a material (values come with sources; you can edit them here)")

    # 値の段階の札（微量元素に母相の値を流用した段階は、データによっては画面に出ないので直接）と、出典の表示の語
    assert [b._label_tier(t) for t in ("element", "family", "material", "srim_usage", "trace_host", "none")] == [
        "Element value", "Similar-material value (no element value)" if b._cfg.ed_policy == "element_only" else "Similar-material value",
        "This material's value", "Same-composition SRIM paper value", "Host value used (trace element)", "No value"]
    from srim_studio.app.sourcetext import source_display
    assert source_display("手入力") == source_display("manual") == "Manual entry" and source_display("") == ""
    assert source_display("Foo 2020（母相 Al の値を流用）") == "Foo 2020 (host Al value used)"
    assert source_display("Zinkle 1997 Table 3") == "Zinkle 1997 Table 3"
    # インスペクター：材料の分類・段階・パンくず・候補の行
    b.select("material", mid, "single")
    b.setFocusField(["material", mid, 0, "Si"], "e_d")
    insp = b.inspector
    assert [c["label"] for c in insp["breadcrumb"]][1:] == ["Layer 1", "Si", "E_d"]
    labels = [a["tierLabel"] for a in insp["layers"][0]["atoms"]]
    assert labels and not any(has_japanese(x) for x in labels), labels
    assert insp["classLabel"] == "Multi-layer"                                     # 2 層の材料（1 層の分類名は core/ が作る・3 冊目）
    rows = b.edCandidates(mid, 0, "Si", "", "citations")
    assert rows and not any(has_japanese(r["label"]) for r in rows), [r["label"] for r in rows]
    assert {r["label"] for r in rows} <= {"Element value"} | {f"Value in {r['host']}" for r in rows} | {f"Host {r['host']} value used" for r in rows}
    b._sources["zinkle1997"] = replace(b._sources["zinkle1997"], citations=405, citations_date="2026-12-10")
    line = next(r["citationLine"] for r in b.edCandidates(mid, 0, "Si", "", "citations") if r["id"].startswith("zinkle1997"))
    assert line.endswith("  Citations 405 (retrieved 10 Dec)"), line
    lat = b.paramCandidates(mid, 0, "e_lattice", "Si")
    default = [r for r in lat if r["method"] == "srim_default"]
    assert default and all(r["gradeAccessible"] == "No grade (SRIM default)" and r["grade"] == "" for r in default)
    dens = b.paramCandidates(mid, 0, "density", "")
    assert dens and not any(has_japanese(r["label"]) and not r["phase"] for r in dens)
    assert [c["label"] for c in b._breadcrumb(b.ws.materials[mid])][0] == "Quartz"
    # SRIM 使用例の組（見出し・適用ボタンの文）
    sets = b.srimUsageSets(mid, 1)             # 層 2 に入れたサファイア（Al2O3）
    assert sets, "Al2O3 に合う SRIM 使用例が 1 件も無い（データが変わった？）"
    for u in sets:
        assert u["label"] in ("Paper's value set", "Published SRIM setup (reference)"), u["label"]
        assert u["applyText"] in ("Apply set", ""), u["applyText"]
        assert u["title"].count(" · ") == 1
        assert u["valueText"].startswith("E_d "), u["valueText"]       # 続きの「記載なし」「帰属不明…」は data の status（4 冊目）
    # 日本語を英語の文に混ぜていない（core/・data の文と、ライブラリの材料名を除く）
    assert not [s for s in seen if has_japanese(s)], [s for s in seen if has_japanese(s)]


def test_japanese_default_names_and_saved_phrases(backend_fake):
    """日本語では作った時の既定の名前も、保存された出典の表示も今までどおり。"""
    from srim_studio.app.sourcetext import source_display
    b = backend_fake
    new = b.create("material")
    assert b.ws.materials[new].name == "新しい材料" and b.ws.materials[new].layers[0].material.name == "新しい材料"
    assert b.addLayer(new) == "" and b.ws.materials[new].layers[-1].material.name == "層 2"
    s = "混合則（vol% SiO2 100・各相の密度から、気孔なし）"
    assert source_display(s) == s


def test_english_saved_phrase_display_keeps_stored_form(backend_fake_en):
    from srim_studio.app.sourcetext import source_display
    s = "混合則（vol% SiO2 60・Al2O3 40・各相の密度から、気孔なし）"
    assert source_display(s) == "Mixing rule (vol% SiO2 60, Al2O3 40, pore-free, from each phase's density)"


# ---- ビームの Backend の文（English）----

def test_english_beam_backend_texts(backend_fake_en):
    """画面の callable で開かない失敗・読み取り・元に戻すの見出し（backend.py は R1 で DONE_FILES に入れないので、ここで確かめる）。"""
    from srim_studio.app.backend import FLOW_IONS_MAX
    b = backend_fake_en
    bid = next(iter(b.ws.beams))
    ids = [bid]
    seen = []

    def say(text):
        seen.append(text)
        return text

    def undo():
        return b._undo.undo_text

    assert say(b.edit("beam", ids, "ion", "Zz")) == "Unknown element (ion): Zz"
    assert say(b.edit("beam", ids, "ion", "")) == "The ion is empty."
    assert say(b.edit("beam", ids, "ion", 'S"i')) == "The ion “S\"i” cannot contain a double quote (\")."
    assert say(b.edit("beam", ["nope"], "ion", "Si")) == "Beam not found"
    assert say(b.edit("beam", ids, "mass", "-1")) == "The mass must be greater than 0."
    assert say(b.edit("beam", ids, "mass", "abc")) == "The mass must be greater than 0."
    assert say(b.edit("beam", ids, "energy_keV", "0")) == "The energy must be greater than 0."
    assert say(b.edit("beam", ids, "angle_deg", "95")) == "Angle: 0° or more, under 90°."
    assert say(b.edit("beam", ids, "charge", "0")) == "Charge: integer, 1 or more."
    assert say(b.edit("beam", ids, "bogus", "1")) != ""            # 知らない欄は KeyError ではなく Backend の既存の扱い
    assert say(b.setFlowIons("abc")) == "The number of ions must be an integer of 1 or more."
    assert say(b.setFlowIons("0")) == "The number of ions must be 1 or more."
    assert say(b.setFlowIons(str(FLOW_IONS_MAX + 1))) == f"The number of ions must be {FLOW_IONS_MAX:,} or less."

    # 元に戻すの見出し
    assert b.edit("beam", ids, "ion", "Al") == "" and undo() == "Change ion"
    assert b.edit("beam", ids, "mass", "26.98") == "" and undo() == "Change mass"
    assert b.edit("beam", ids, "energy_keV", "2000") == "" and undo() == "Change energy"
    assert b.edit("beam", ids, "angle_deg", "10") == "" and undo() == "Change incident angle"
    assert b.edit("beam", ids, "charge", "2") == "" and undo() == "Change charge state"
    assert b.applyBeamLine(bid, "Si 3 MeV") == "" and undo() == "Enter beam in one line"
    b.create("beam")
    assert undo() == "Create beam"

    # 名前の欄の読み取り（Si 3 MeV ・ 価数 2 ・ 入射角 10°）
    assert b.edit("beam", ids, "mass", "27.9") == "" and b.edit("beam", ids, "charge", "2") == ""
    p = b.parseBeamLine(bid, "")
    assert p == {"state": "empty", "text": "Press Enter to apply the values below at once. Examples: Si 3 MeV, He+ 1.5 MeV, Au 10 MeV 45°"}
    p = b.parseBeamLine(bid, "Si 4 MeV")
    assert (p["state"], p["text"]) == ("ok", "4 MeV Si · Charge state 2+ (unchanged) · Incident angle 10° (unchanged)  Press Enter to apply")
    p = b.parseBeamLine(bid, "Al 1.5 MeV 3+ 30 deg")
    assert (p["state"], p["text"]) == ("ok", "1.5 MeV Al · Charge state 3+ · Incident angle 30° · Mass reset to default  Press Enter to apply")
    p = b.parseBeamLine(bid, "Al 1.5 MeV")
    assert p["text"] == "1.5 MeV Al · Charge state cleared · Incident angle 10° (unchanged) · Mass reset to default  Press Enter to apply"
    same = b.parseBeamLine(bid, "Si 3000 keV 2+ 10 deg")
    assert (same["state"], same["text"]) == ("same", "3 MeV Si · Charge state 2+ · Incident angle 10°  Same as now"), same
    assert say(b.parseBeamLine(bid, "Si 3 MeV 120 deg")["text"]) == "Angle: 0° or more, under 90°."
    assert say(b.parseBeamLine(bid, "Si-30 3 MeV")["text"]) == "Mass number 30 of Si cannot be entered in one line (use the Mass field)"
    assert b.parseBeamLine("nope", "Si 3 MeV")["text"] == "Beam not found"

    # 周期表の元素名・主ボタンの知らせ
    names = {e["symbol"]: e["name"] for e in b.periodicTable()}
    assert names["Si"] == "Silicon" and names["Al"] == "Aluminium" and names["U"] == "Uranium" and len(names) == 92
    mid = next(i for i, m in b.ws.materials.items() if m.name == "SiO2")
    b.select("material", mid, "single")
    b.select("beam", bid, "single")
    b.select("beam", bid, "toggle")
    assert b.createFlowCalcs() == [] and b.notice["text"] == "Select at least one beam"
    b.select("beam", bid, "single")
    b.select("material", mid, "toggle")
    assert b.createFlowCalcs() == [] and b.notice["text"] == "Select a material first"
    b.select("material", mid, "single")
    out = b.createFlowCalcs()
    assert len(out) == 1 and b.notice["text"] == "Created 1 calculation"
    assert say(b.edit("calc", out, "beam_id", "nope")) == "Beam not found"      # 計算の欄の検査と同じ文（ビームの画面のイオン数は計算にも伝わる）
    assert say(b.edit("calc", out, "n_ions", "0")) == "The number of ions must be 1 or more."
    assert say(b.edit("calc", out, "n_ions", "abc")) == "The number of ions must be an integer of 1 or more."
    # 質量の文献を適用：出典は保存された文字列（訳さない）、元に戻すの見出しは訳す
    row = b.massCandidates(bid)[0]
    assert b.applyMassRecord(bid, row["id"]) == "" and undo() == "Set mass to the literature value"
    assert b.ws.beams[bid].mass_source == "Ziegler 2010 Data/ATOMDATA (MAI Weight)"
    assert not [s for s in seen if has_japanese(s)], [s for s in seen if has_japanese(s)]


def test_japanese_beam_texts_unchanged(backend_fake):
    """日本語では今までどおりの文（Enter の案内は core/beamtext.py の EXAMPLES と同じ行・元素名は NAMES_JA の先頭）。"""
    from srim_studio.core.beamtext import EXAMPLES, NAMES_JA
    b = backend_fake
    bid = next(iter(b.ws.beams))
    assert b.parseBeamLine(bid, "")["text"] == "Enter で下の値がまとめて変わります。" + EXAMPLES
    assert b.edit("beam", [bid], "ion", "Zz") == "未知の元素です（イオン）: Zz"
    assert b.edit("beam", [bid], "angle_deg", "95") == "入射角は 0° 以上 90° 未満にしてください。"
    assert b.parseBeamLine(bid, "Al 1.5 MeV 2+ 30 deg")["text"] == "1.5 MeV Al・価数 2+・入射角 30°　Enter で入れる"
    assert b.parseBeamLine(bid, "Si 3 MeV")["text"] == "3 MeV Si・入射角 0°（今のまま）　いまと同じです"
    assert b.setFlowIons("0") == "イオン数は 1 以上にしてください。"
    assert b.edit("beam", [bid], "energy_keV", "2000") == "" and b._undo.undo_text == "エネルギーを変える"
    assert {e["symbol"]: e["name"] for e in b.periodicTable()}["Si"] == NAMES_JA["Si"][0]
    assert all(e["name"] == NAMES_JA[e["symbol"]][0] for e in b.periodicTable())


def test_english_calc_backend_texts(backend_fake_en):
    """計算の状態・モード・作る／複製／削除・編集・見積もりと実行の通知（backend.py・runctl.py は DONE_FILES の外／R1 なのでここで確かめる）。"""
    from srim_studio.app.runctl import mode_label
    b = backend_fake_en
    mid = next(iter(b.ws.materials))
    bid = next(iter(b.ws.beams))
    undo = lambda: b._undo.undo_text   # noqa: E731

    # 状態・モードの名前
    assert [mode_label(n) for n in (1, 2, 3, 4, 5, 6, 7, 9)] == [
        "K-P quick", "Full cascade", "Surface sputtering", "TRIM.DAT incidence (K-P)", "TRIM.DAT incidence (Full)",
        "From recoils (K-P)", "From recoils (Full)", "Calculation mode 9"]
    (cid,) = b.createCalcs([mid], [bid])
    assert undo() == "Create 1 calculation"
    b.currentKind = "calc"
    b.select("calc", cid, "single")
    info = b.inspector
    assert info["rows"][0]["stateLabel"] == "Not estimated" and info["rows"][0]["stateCode"] == "not_estimated"
    assert info["rows"][0]["mode"] == "K-P quick" and info["stateLabel"] == "Not estimated"
    assert next(r for r in b._rows("calc") if r["id"] == cid)["state"] == "Not estimated"
    assert b._conc_shown(b.ws.calcs[cid])[1].startswith("Parallel runs")

    # 編集の失敗と元に戻すの見出し
    assert b.edit("calc", [cid], "calc", "x") != ""
    assert b.edit("calc", [cid], "calc", 9) == "The mode must be from 1 to 7."
    assert b.edit("calc", [cid], "disk", [1, 2]) == "Specify 6 numbers for the output files."
    assert b.edit("calc", [cid], "disk", [1, 2, 3, 0, 0, 0]) == "Each output file setting must be an integer from 0 to 2."
    assert b.edit("calc", ["nope"], "n_ions", 5) == "Calculation not found"
    assert b.edit("calc", [cid], "n_ions", 500) == "" and undo() == "Change number of ions"
    assert b.edit("calc", [cid], "calc", 2) == "" and undo() == "Change mode"
    assert b.edit("calc", [cid], "split", False) == "" and undo() == "Change split setting"
    assert b.edit("calc", [cid], "disk", [1, 1, 1, 1, 0, 0]) == "" and undo() == "Change output files"
    # 実行済み・実行中は変えられない
    b.ws.calcs[cid].state = "done"
    assert b.edit("calc", [cid], "n_ions", 5) == "A finished calculation cannot be changed. Duplicate it as a new one to run it again"
    b.ws.calcs[cid].state = "running"
    assert b.edit("calc", [cid], "n_ions", 5) == "It cannot be changed while running"
    assert b.remove("calc", [cid]) == "A running calculation cannot be deleted. Cancel it first."
    b.ws.calcs[cid].state = "draft"

    # 作る・複製・削除
    assert b.createCalcs([], []) == []
    assert b.createCalcs([mid], [bid, bid]) and undo() == "Create 2 calculations"
    new = b.duplicate("calc", [cid])
    assert new and undo() == "Duplicate calculation"
    assert b.duplicate("beam", [bid]) and undo() == "Duplicate beam"
    assert b.duplicate("material", [mid]) and undo() == "Duplicate material"
    assert next(m.name for m in b.ws.materials.values() if m.name.endswith(" (copy)"))
    assert b.remove("calc", new) == "" and undo().startswith("Delete calculation “")
    two = b.createCalcs([mid], [bid, bid])
    assert b.remove("calc", two) == "" and undo() == "Delete 2 items (calculation)"

    # 見積もり・実行の拒否
    assert b.run.estimate([]) in ("Select a calculation", b._srim_text, "The work folder is not set")
    r = b.run.start([])
    assert r and not any(ord(ch) > 0x3000 for ch in r if ch not in "“”–×→"), r
    # 見積もりの段・助言
    from srim_studio.app import runctl
    assert [i18n.t(k) for _, k in runctl.EST_STEPS] == ["Checking no-draw", "Measuring the speed", "Trying parallel runs", "Preview run"]
    assert i18n.tn("calc.trial", 1, ions=30, time="15:00") == "30-ion estimate run × 1 batch (15:00)"
    assert i18n.tn("calc.trial", 2, ions=30, time="15:00") == "30-ion estimate run × 2 batches (15:00)"
    assert i18n.tn("calc.advice.text", 1) == "On this PC, 1 run at a time looks best"
    assert i18n.tn("calc.advice.text", 3) == "On this PC, splitting into 3 parallel runs looks best"
    assert i18n.tn("calc.advice.reason_a", 4, ions="30,000", mode="K-P", best_time="2 m", top=16, top_time="3 m").startswith(
        "For 30,000 ions in K-P, 4 parallel runs take about 2 m;")
    assert i18n.t("calc.step.ladder_conc", label="Trying parallel runs", n=4) == "Trying parallel runs (4 at a time)"
    assert i18n.t("calc.run.auto_note_range", a=2, b=4) == ". The automatic number of parallel runs is 2–4"
    assert i18n.tn("calc.run.failed_first", 1, first="x") == "1 calculation failed (x)"
    assert i18n.tn("calc.run.failed", 3) == "3 calculations failed"
    assert i18n.t("calc.clock", m=2, s="05") == "2 m 05 s"


def test_later_run_activity_does_not_hide_other_text():
    """core の「いまの一言」の許可は文全体に一致するものだけ。ほかの項目の「実行中」（例 seqctl の状態）は残さず報告する。"""
    class Stub:
        def __init__(self, name):
            self._n = name

        def objectName(self):
            return self._n

        def parentItem(self):
            return None
    assert not allowed("分割して実行中（チャンク 0 / 4 完了）", Stub("x"))      # 3 冊目で訳した（許可から外した）
    assert not allowed("実行中", Stub("batchState"))
    assert not allowed("Running 実行中", Stub("batchState"))
    assert not allowed("実行中", Stub("statusActivity"))


def test_english_sequence_backend_texts(backend_fake_en):
    """シーケンスの既定の題・状態とモードの名前・計算の設定・履歴の状態の文・通知とエラー（app/seqctl.py。R9：題は作った時の言語）。"""
    from test_app_sequence import make

    from srim_studio.app import seqctl
    b = backend_fake_en
    seq = b.seq
    notice = lambda: b._notice["text"]   # noqa: E731

    # 既定の題（作った時の言語）・番号は seq_counter・旧い題（日本語・English どちらも）を数える
    first = seq.currentId
    assert b.ws.sequences[first].title == "New sequence" and b.ws.sequences[first].groups[0].title == "Group 1"
    sid = seq.newSequence()
    assert b.ws.sequences[sid].title == "New sequence 2" and b.ws.sequences[sid].groups[0].title == "Group 1"
    for s_, title in zip(b.ws.sequences.values(), ("新しいシーケンス", "新しいシーケンス 2")):
        s_.title = title
    sid_old = seq.newSequence()
    b.ws.sequences[sid_old].title = "New sequence 3"
    b.ws.ui.pop("seq_counter")          # 旧い題だけの保存：日本語 2 つ＋English 1 つ → 数えは 3、次は 4
    n = 3
    sid = seq.newSequence()
    assert b.ws.ui["seq_counter"] == 4 and b.ws.sequences[sid].title == "New sequence 4"
    seq.addGroup()
    assert seq.current().groups[-1].title == f"Group {len(seq.current().groups)}"

    # 状態・モード・所要
    ids = make(b, [1000, 2000, 3000])
    seq.addToSequence(ids[:2])
    assert notice() == "Added 2 batches to sequence “New sequence %d”" % 4
    seq.addToSequence(ids[:1])
    row = [r for g in seq.info["groups"] for r in g["rows"]][0]
    assert row["stateLabel"] == "Not estimated" and row["mode"] == "K-P quick" and row["durText"] == "—"
    b.edit("calc", ids[:1], "calc", 3)
    assert [r for g in seq.info["groups"] for r in g["rows"]][0]["mode"] == "Surface sputtering"
    b.edit("calc", ids[:1], "calc", 4)
    assert [r for g in seq.info["groups"] for r in g["rows"]][0]["mode"] == "Mode 4"
    assert [seqctl._dur(x) for x in (None, 20, 3600, 3900)] == ["—", "1 m", "1 h 0 m", "1 h 5 m"]
    assert [i18n.t(seqctl.BATCH_STATE[c]) for c in seqctl.BATCH_STATE] == [
        "Not run", "Running", "Done", "Failed", "Cancelled", "Skipped", "Queued"]

    # 計算の設定の部品棚
    presets = {p["id"]: p for p in seq.calcPresets()}
    assert presets["kp"]["name"] == "K-P quick" and presets["kp"]["detail"] == "Quick calculation of damage"
    assert presets["trial"]["name"] == "Few ions" and presets["kp_l"]["detail"] == ""
    assert presets["sp"]["name"] == "Surface sputtering" and presets["kp_s"]["name"] == "K-P quick, small"
    assert not [v for p in presets.values() for v in (p["name"], p["detail"]) if has_japanese(v)]

    # エラーと通知
    s0 = b.ws.sequences[seq.currentId]
    for c in s0.order():
        s0.detach(c)
    s0.unplaced = list(ids)
    assert seq.runAll() == "No batch is in the order yet. Use “Add to sequence” to put batches in order"
    s0.unplaced = []
    assert seq.estimateAll() == "There are no batches to estimate" and notice() == "There are no batches to estimate"
    assert seq.runAll() == "There are no batches to run (duplicate a finished batch to run it again)"
    seq.addToSequence(ids)
    assert not has_japanese(notice())
    sid2 = seq.sequenceFromRun("") or ""
    assert sid2 == ""

    # 履歴の状態の文・実行の通知（偽の Runner で 1 回流す）
    from fakes import FakeRunner
    from test_ui_shell import wait
    b._runner_factory = lambda *a, **k: FakeRunner(*a, **k)
    b.ws.calcs[ids[0]].state = "failed"
    assert seq.runAll() == ""
    for _ in range(300):
        if seq._queue is None and b.run.state == "idle":
            break
        wait(50)
    assert not has_japanese(notice()), notice()
    texts = [h["stateText"] for h in seq.history]
    assert texts and not [t for t in texts if has_japanese(t)], texts
    new = seq.sequenceFromRun(seq.history[0]["id"])
    assert notice() == f"Created a new sequence “{b.ws.sequences[new].title}”" and b.ws.sequences[new].title.endswith(" (copy)")
    assert i18n.tn("sequence.history.failed", 1) == "1 batch failed" and i18n.tn("sequence.history.failed", 2) == "2 batches failed"
    assert i18n.t("sequence.history.running", cur=1, n=2) == "Running 1/2"
    assert i18n.tn("sequence.run.done", 3, title="X") == "“X”: all 3 batches are done"
    assert i18n.t("sequence.run.failed", title="X", failed=1, done=2) == "“X”: 1 failed (2 done)"
    assert i18n.t("sequence.run.cancelled", title="X", done=2) == "“X” was cancelled (2 done)"
    assert i18n.t("sequence.queued_after", title="X") == "“X” will start after the current run"


def test_japanese_sequence_texts_unchanged(backend_fake):
    """日本語では今までどおりの文（既定の題・グループ名・状態・モード・時間・通知）。"""
    from test_app_sequence import make

    from srim_studio.app import seqctl
    b = backend_fake
    seq = b.seq
    assert b.ws.sequences[seq.currentId].title == "新しいシーケンス" and b.ws.sequences[seq.currentId].groups[0].title == "グループ 1"
    sid = seq.newSequence()
    assert b.ws.sequences[sid].title == "新しいシーケンス 2"
    for s_, title in zip(b.ws.sequences.values(), ("新しいシーケンス", "新しいシーケンス 2")):
        s_.title = title
    sid3 = seq.newSequence()
    b.ws.sequences[sid3].title = "New sequence 3"
    b.ws.ui.pop("seq_counter")             # 旧い題だけの保存：日本語 2 つ＋English 1 つ → 数えは 3、次は 4
    assert b.ws.sequences[seq.newSequence()].title == "新しいシーケンス 4" and b.ws.ui["seq_counter"] == 4
    seq.addGroup()
    assert seq.current().groups[-1].title == f"グループ {len(seq.current().groups)}"
    ids = make(b, [1000, 2000])
    seq.addToSequence(ids)
    assert b._notice["text"] == "シーケンス「新しいシーケンス 4」に 2 バッチを足しました"
    row = [r for g in seq.info["groups"] for r in g["rows"]][0]
    assert row["stateLabel"] == "未見積もり" and row["mode"] == "K-P quick" and row["durText"] == "—"
    b.edit("calc", ids[:1], "calc", 3)
    assert [r for g in seq.info["groups"] for r in g["rows"]][0]["mode"] == "表面スパッタ"
    b.edit("calc", ids[:1], "calc", 4)
    assert [r for g in seq.info["groups"] for r in g["rows"]][0]["mode"] == "モード 4"
    assert [seqctl._dur(x) for x in (None, 20, 3600, 3900)] == ["—", "1 分", "1 時間 0 分", "1 時間 5 分"]
    assert [i18n.t(seqctl.BATCH_STATE[c]) for c in seqctl.BATCH_STATE] == [
        "未実行", "実行中", "完了", "失敗", "中止", "飛ばした", "待ち"]
    presets = {p["id"]: p for p in seq.calcPresets()}
    assert [(p["name"], p["detail"]) for p in presets.values()] == [
        ("K-P quick", "損傷を簡易計算"), ("Full cascade", "反跳原子まで"), ("少数で確認", "動作の確認用"),
        ("K-P quick 大", ""), ("表面スパッタ", ""), ("K-P quick 小", "")]
    assert i18n.t("sequence.run.failed", title="X", failed=1, done=2) == "「X」：1 件が失敗しました（完了 2 件）"
    assert i18n.tn("sequence.history.failed", 2) == "2 件が失敗しました"
    assert i18n.t("sequence.err.start_failed", msg="x") == "バッチを始められませんでした（x）"


def test_english_degrader_backend_texts(backend_fake_en):
    """ディグレーダーの窓口（app/degrader_ctl.py）の文：既定の名前・複製の名前・元に戻すの名前・エラー・種類の名前・材料の分類・
    ビームの一行・遮蔽と合成の文・ステータスバーの一言・通知。遮蔽・突き抜けの判定の文は一語ずつ確かめる。"""
    from srim_studio.app import degrader_ctl
    b = backend_fake_en
    dg = b.degraders
    undo = lambda: b.undoText   # noqa: E731

    did = dg.createFromPreset("kasada-18")
    assert undo() == "Create from preset"
    new = dg.createEmpty("slots")
    assert b.ws.degraders[new].name == "New degrader" and undo() == "Create degrader"
    dup = dg.duplicate(new)
    assert b.ws.degraders[dup].name == "New degrader (copy)" and undo() == "Duplicate degrader"
    for call, label in [
            (lambda: dg.setField(new, "note", "x"), "Edit degrader"), (lambda: dg.addEntry(new, "foil"), "Add type"),
            (lambda: dg.setEntry(new, 1, "thickness_um", 5), "Edit type"), (lambda: dg.setSlotCount(new, 4), "Change number of slots"),
            (lambda: dg.assignSlots(new, [2], 1), "Assign to slots"), (lambda: dg.setCounts(new, [2, 2]), "Change slots per type"),
            (lambda: dg.setMode(new, "fractions"), "Define by fractions"), (lambda: dg.convertToSlots(new, 4), "Define by slots"),
            (lambda: dg.removeEntry(new, 1), "Delete type"), (lambda: dg.attach(next(iter(b.ws.beams)), did), "Attach degrader"),
            (lambda: dg.attach(next(iter(b.ws.beams)), ""), "Detach degrader"), (lambda: dg.remove(dup), "Delete degrader")]:
        call()
        assert undo() == label, label

    # 種類の名前・材料の分類
    assert [k["label"] for k in dg.kinds] == ["Open (pass-through)", "Foil", "Shield"]
    assert {c["group"] for c in dg.materialChoices("")} >= {"This workspace"}

    # エラー（返り値の文）
    assert dg.setField(did, "name", " ") == "The name is empty"
    assert dg.setField(did, "color", "x") == "This item cannot be edited"
    assert dg.addEntry(did, "x") == "The kind must be open, foil or shield"
    assert dg.removeEntry(did, 99) == "That type does not exist"
    assert dg.setEntry(did, 1, "thickness_um", 0) == "The thickness must be greater than 0"
    assert dg.setEntry(did, 1, "percent", -1) == "The fraction must be a number of 0 or more"
    assert dg.setEntry(did, 1, "formula", "") == "The chemical formula is empty"
    assert dg.setEntry(did, 1, "bogus", 1) == "This item cannot be edited"
    assert dg.setEntryMaterial(did, 0, "nope", 0) == "Material not found"
    assert dg.setEntryMaterialRef(did, 1, "lib:nope") == "That material is not in the library"
    assert dg.setEntryMaterialRef(did, 1, "my:nope") == "There is no such name in My materials"
    assert dg.setEntryMaterialRef(did, 1, "nope") == "Material not found"
    assert dg.setSlotCount(did, 0) == "The number of slots must be 1–1000"
    assert dg.assignSlots(did, [99], 0) == "Slot 99 does not exist"
    assert dg.assignSlots(did, [1], 99) == "That type does not exist"
    assert dg.setCounts(did, [1]) == "The counts per type do not match"
    assert dg.setCounts(did, [0, 0, 0, 0, 0]) == "The total number of slots must be 1–1000"
    assert dg.attach("nope", did) == "Beam not found"
    assert dg.attach(next(iter(b.ws.beams)), "nope") == "Degrader not found"
    assert dg.checkBeam("nope") == "Select a beam that has a degrader attached"
    assert dg.remove("nope") == "Degrader not found"
    assert dg.setMode(new, "slots") == ""
    fr = dg.createEmpty("fractions")
    assert dg.setMode(fr, "slots") == "To go from fractions to slots, set the number of slots and convert with convertToSlots"
    assert dg.setSlotCount(fr, 3) == "This can be changed only when defined by slots"
    assert dg.assignSlots(fr, [1], 0) == "This can be used only when defined by slots"
    # 計画の入口のエラー
    assert dg.planFor("nope") == {"error": "Calculation not found"}

    # ビームの一行（種類の名前は core の自動名。割合・つなぎ・括弧の中は English）
    s = dg.items[0]
    assert s["text"].endswith("(beam-on fraction 5/6)") and ", " in s["text"] and "（" not in s["text"]

    # 遮蔽・突き抜けの判定（結果の画面の 1 行）
    row = {"range_um": 5.0, "straggle_um": 0.3, "thickness_um": 50.0, "stops": True}
    assert degrader_ctl.shield_text(row) == "Stops the beam (projected range + 3σ = 5.9 µm, thickness 50 µm)"
    assert degrader_ctl.shield_text({**row, "thickness_um": 2.0, "stops": False}) == \
        "May not stop the beam (projected range + 3σ = 5.9 µm, thickness 2 µm)"
    assert degrader_ctl.shield_text({"range_um": None, "stops": True}) == "Stops the beam (shield)"
    assert degrader_ctl.shield_text({"range_um": 5.0, "stops": None}) == "Stops the beam (shield)"

    # ステータスバーの一言・通知
    assert dg.activity() == "Preparing the degrader calculation"
    dg._run_state["jobs"] = [{"state": "done"}, {"state": "running"}]
    assert dg.activity() == "Running the job for each degrader type (1 / 2 done)"
    dg._run_state["jobs"] = [{"state": "done", "stage": "writing"}, {"state": "running"}]
    assert dg.activity() == "Writing results (each type)"
    dg._run_state["jobs"] = [{"state": "merging"}, {"state": "running"}]
    assert dg.activity() == "Merging chunks (each type)"
    dg._run_state["jobs"] = [{"state": "done"}, {"state": "done"}]
    assert dg.activity() == "Combining the results of each type"
    dg._failed("x", RuntimeError("boom"))
    assert b._notice["text"] == "The degrader calculation failed (boom)"
    dg._failed("x", RuntimeError("cancelled"))
    assert b._notice["text"] == "The degrader calculation was cancelled"


def test_japanese_degrader_texts_unchanged(backend_fake):
    """日本語では今までどおりの文（既定の名前・元に戻すの名前・エラー・種類の名前・遮蔽の判定・ビームの一行・ステータスバーの一言）。"""
    from srim_studio.app import degrader_ctl
    b = backend_fake
    dg = b.degraders
    did = dg.createFromPreset("kasada-18")
    assert b.undoText == "プリセットから作る"
    new = dg.createEmpty("slots")
    assert b.ws.degraders[new].name == "新しいディグレーダー" and b.undoText == "ディグレーダーを作る"
    dup = dg.duplicate(new)
    assert b.ws.degraders[dup].name == "新しいディグレーダー のコピー" and b.undoText == "ディグレーダーを複製する"
    assert [k["label"] for k in dg.kinds] == ["穴（素通し）", "箔", "遮蔽"]
    assert dg.setField(did, "name", " ") == "名前が空です"
    assert dg.setSlotCount(did, 0) == "スロットの数は 1〜1000 にしてください"
    assert dg.assignSlots(did, [99], 0) == "スロット 99 はありません"
    assert dg.attach("nope", did) == "ビームが見つかりません"
    assert dg.planFor("nope") == {"error": "計算が見つかりません"}
    s = dg.items[0]
    assert s["text"].endswith("（ビームが当たる時間 5/6）") and s["text"].startswith("穴 1/5、Al 5 µm 4/15、")
    row = {"range_um": 5.0, "straggle_um": 0.3, "thickness_um": 50.0, "stops": True}
    assert degrader_ctl.shield_text(row) == "止まる（射影飛程＋3σ ＝ 5.9 µm、厚さ 50 µm）"
    assert degrader_ctl.shield_text({**row, "thickness_um": 2.0, "stops": False}) == "止まらない恐れ（射影飛程＋3σ ＝ 5.9 µm、厚さ 2 µm）"
    assert degrader_ctl.shield_text({"range_um": None, "stops": True}) == "ビームを止める（遮蔽）"
    assert dg.activity() == "ディグレーダーの計算を準備しています"
    dg._run_state["jobs"] = [{"state": "done"}, {"state": "running"}]
    assert dg.activity() == "ディグレーダーの種類ごとのジョブを実行中（1 / 2 本完了）"
    dg._failed("x", RuntimeError("boom"))
    assert b._notice["text"] == "ディグレーダーの計算が失敗しました（boom）"


def test_english_analysis_backend_texts(backend_fake_en, tmp_path, make_result_dir, qtbot):
    """分析・比較の状態・判定・失敗・元に戻すの見出し・コマンド・通知のボタン（analysis_ctl.py は DONE_FILES、backend.py の通知は R1 なのでここでも確かめる）。"""
    b = backend_fake_en
    for n in ("20240928_SiO2_Si_3MeV", "20240929_SiO2_Si_3MeV"):
        make_result_dir(tmp_path / "out", n)
    with qtbot.waitSignal(b.resultsRefreshed, timeout=10_000):
        b.refreshResults()
    ids = b.results.ids()
    undo = lambda: b._undo.undo_text   # noqa: E731
    b.currentKind = "result"

    # 比較（2 件）：見出しの行・失敗・コマンド・書き出しの失敗
    b.select("result", ids[0], "single")
    b.select("result", ids[1], "toggle")
    c = b.compare
    assert c.valid and [r["label"] for r in c.table["rows"]] == [
        "Total vacancies / ion", "Damage peak depth", "Projected range", "Range straggling (σ)", "Implanted ion peak"]
    assert b.analysis.exportTo(str(tmp_path / "x" / "r.xlsx")) == "Select exactly one result"
    b._cfg.out_dir = ""
    assert c.exportCompare() == "The output folder is not set"
    b._cfg.out_dir = str(tmp_path / "out")
    texts = [i["text"] for g in b.commands("compare") for i in g["items"]]
    assert "Compare the 2 selected results" in texts
    assert b.inspector["calcLabel"] == "K-P quick"
    assert i18n.tn("analysis.compare.title", 2) == "Comparing 2 results"
    assert b.latestResult["subtitle"] == "30,000 ions"

    # 1 件の分析：ヘッダ・判定（押し込みの上限 t/5・t/8.4・安全側 t/10・ピラー・出力密度）
    b.select("result", ids[0], "single")
    a = b.analysis
    assert a.valid and a.header["prompt"] == "Enter a fluence" and a.header["calcLabel"] == "K-P quick"
    assert a.setPhi("0") == "The fluence must be greater than 0" and a._phi_error == "The fluence must be greater than 0"
    assert a.setPhi("1e16") == "" and undo() == "Change fluence Φ"
    assert a.setPlan("area_cm2", "") == "Enter a value"
    assert a.setPlan("charge", "1.5") == "The charge state must be an integer"
    assert a.setPlan("charge", "0") == "The charge state must be an integer of 1 or more"
    assert a.setPlan("zzz", "1") == "That field does not exist"
    assert a.setPlan("current_uA", "0.2") == "" and undo() == "Change irradiation plan"
    assert a.setPlanMode("zzz") == "The mode must be one of “phi”, “time” or “dpa”"
    assert a.setPlanMode("time") == "" and undo() == "Change how the irradiation plan is set"
    assert a.setPlanRegion("nope") == "That region does not exist"
    assert a.setPlanRegion("plateau") == "" and undo() == "Change target dpa region"
    assert a.indent["limits"][1]["cite"] == "R = 3a (Geng 2024)" and a.pillar["dpaRatioText"] == "∞" and a.pillar["dpaRatioInfinite"]
    assert i18n.t("analysis.q_from_beam", charge=3) == "Beam charge state (3+)"
    assert a.indent["tLabel"].startswith("Damaged layer edge t: depth where damage falls to ")
    assert a.indent["tLabel"].endswith(" % of the peak")
    assert a.setRule("damage_edge_mode", "peak", "") == ""
    assert a.indent["tLabel"] == "Damaged layer edge t: peak depth"
    assert a.setRule("zzz", "1", "") == "That rule does not exist"
    assert a.setRule("indent_strict_factor", "10", "") == "" and "Change rule “" in undo()
    assert a.indent["limits"][0]["expr"] == "t/5" and a.indent["limits"][1]["expr"] == "t/10"
    assert a.setRule("indent_strict_factor", "8.4", "") == ""
    assert i18n.t("analysis.pillar.infinite") == "∞"
    assert i18n.t("analysis.indent.safe", k="10") == "Conservative limit t/10"
    assert i18n.t("analysis.indent.strict", k="8.4") == "Stricter limit t/8.4"
    assert i18n.t("analysis.plan.out.power_ok", limit="5") == "Below guideline 5"
    assert i18n.t("analysis.plan.out.power_over", limit="5") == "Over guideline 5 W/cm²"
    assert i18n.t("analysis.limit.card", expr="t/5", rule="x") == "h ≦ t/5: x"

    # 範囲の編集（失敗・元に戻す）
    new = a.addRegion()
    assert new and undo() == "Add region"
    assert a.removeRegion("nope") == "That region does not exist"
    assert a.removeRegion("plateau") == "Automatic regions cannot be deleted (use “Reset”)"
    assert a.resetRegion(new) == "Only automatic regions can be reset to auto"
    assert a.setRepresentative("nope") == "That region does not exist"
    assert a.setRepresentative("peak") == "" and undo().startswith("Set the representative region to “")
    assert a.removeRegion(new) == "" and undo().startswith("Delete region “")

    # 通知のボタン・書き出しのコマンド
    b._notify("x", "info", "open_result")
    assert b.notice["actionLabel"] == "Open result"
    b._notify("x", "info", "open_folder", str(tmp_path))
    assert b.notice["actionLabel"] == "Open folder"
    b._notify("x", "info", "undo")
    assert b.notice["actionLabel"] == "Undo"
    b._notify("x", "info")
    assert b.notice["actionLabel"] == ""
    shown = {i["id"]: i["text"] for g in b.commands("") for i in g["items"]}
    assert shown["result.export"] == "Export…" and shown["result.openFolder"] == "Open folder"
    assert shown["result.exportReferences"] == "Export references" and shown["result.copyMethods"] == "Copy the methods text"
    assert i18n.t("analysis.export.confirm_text", names="a.xlsx") == "a.xlsx will be overwritten. Continue?"
    assert i18n.t("analysis.err.export_failed", reason="x") == "Could not export (x)"
    for key in ("analysis.cmd.export", "analysis.cmd.export_refs.hint", "analysis.empty.text_pick", "analysis.indent.note"):
        assert not any(ord(ch) > 0x3000 for ch in i18n.t(key) if ch not in "“”–×→≦·÷°"), key


# ---- どの画面にも属さない通知（backend 領域） ----

def _generic_notices(b, monkeypatch, tmp_path):
    """取り消し・やり直し・保存の失敗・SRIM が無い・フォルダが開けない・リンク・引用文献・練習の待ち。通知の文を順に返す"""
    from pathlib import Path

    import srim_studio.app.backend as bmod
    out = {}
    mid = next(iter(b.ws.materials))
    bid = next(iter(b.ws.beams))
    b.createCalcs([mid], [bid])
    b.undo()
    out["undo"] = b.notice["text"]
    b.redo()
    out["redo"] = b.notice["text"]
    # 保存の失敗・設定の保存の失敗・SRIM が無い
    with monkeypatch.context() as m:
        m.setattr(b.ws, "save", lambda: (_ for _ in ()).throw(OSError(28, "No space left")))
        assert b._save() is False
        out["save"] = b.notice["text"]
    with monkeypatch.context() as m:
        m.setattr(bmod, "save_config", lambda c: (_ for _ in ()).throw(OSError(13, "Denied")))
        b._save_config()
        out["config"] = b.notice["text"]
    with monkeypatch.context() as m:
        m.setattr(bmod, "resolve_srim_dir", lambda cfg: None)
        b._refresh_srim()
        out["srim"] = b._srim_text
    # フォルダ
    out["folder_none"] = b.openFolder("")
    out["folder_outside"] = b.openFolder(str(tmp_path.parent))
    root = b._allowed_roots()[0]
    out["folder_missing"] = b.openFolder(str(Path(root) / "no_such_folder"))
    b._notice = {"action": "open_folder", "anchor": str(tmp_path / "gone")}
    b.runNoticeAction()
    out["folder_moved"] = b.notice["text"]
    # リンク・引用文献・練習
    out["link"] = b.openLink("ftp://example.org/x")
    b._sel["result"] = []
    out["refs_pick"] = b.exportReferences()
    b.nextPalette()
    out["palette"] = b.notice["text"]
    with monkeypatch.context() as m:
        m.setattr(type(b._run), "state", property(lambda s: "running"), raising=False)
        out["busy"] = b.busy_reason()
    return out


def test_english_generic_backend_notices(backend_fake_en, monkeypatch, tmp_path):
    """どの画面にも属さない通知（取り消し・保存の失敗・SRIM が無い・フォルダが開けない…）が English で出る。"""
    t = _generic_notices(backend_fake_en, monkeypatch, tmp_path)
    assert t["undo"].startswith("Undid “") and t["redo"].startswith("Redid “")
    assert t["save"] == "Could not save (No space left). Check free disk space and write permissions."
    assert t["config"] == "Could not save the settings (Denied)"
    assert t["srim"] == "The SRIM location is not set"
    assert t["folder_none"] == "No folder was specified"
    assert t["folder_outside"] == "Only the output folder, the result folder and folders inside them can be opened"
    assert t["folder_missing"] == "Folder not found"
    assert t["folder_moved"] == "Folder not found (it may have been moved or deleted)"
    assert t["link"] == "Only https and http links can be opened"
    assert t["refs_pick"] == "Select a result"
    assert t["palette"].startswith("Colour scheme: ")
    assert t["busy"] == "You can start this after the current calculation has finished. Try again once it is done"
    assert i18n.tn("backend.results.unreadable", 1, reason="x") == "Could not read 1 result (x)"
    assert i18n.tn("backend.results.unreadable", 2, reason="x") == "Could not read 2 results (x)"
    assert i18n.tn("backend.citations.updated", 1) == "Updated the citations for 1 reference"
    assert i18n.tn("backend.citations.updated", 3) == "Updated the citations for 3 references"
    assert i18n.t("backend.refs.exported", count=3, note=i18n.t("backend.refs.unresolved", unresolved=2)) == (
        "References exported (3): references.txt and references.bib. Values whose source could not be identified: 2 (written as plain text)")


def test_japanese_generic_backend_notices_unchanged(backend_fake, monkeypatch, tmp_path):
    t = _generic_notices(backend_fake, monkeypatch, tmp_path)
    assert t["undo"].startswith("「") and t["undo"].endswith("」を元に戻しました")
    assert t["redo"].startswith("「") and t["redo"].endswith("」をやり直しました")
    assert t["save"] == "保存できませんでした（No space left）。ディスクの空きと書き込み権限を確かめてください。"
    assert t["config"] == "設定を保存できませんでした（Denied）"
    assert t["srim"] == "SRIM の場所が設定されていません"
    assert t["folder_none"] == "フォルダが指定されていません"
    assert t["folder_outside"] == "出力先と結果のフォルダの中だけ開けます"
    assert t["folder_missing"] == "フォルダが見つかりません"
    assert t["folder_moved"] == "フォルダが見つかりません（移動か削除されたかもしれません）"
    assert t["link"] == "開けるのは https・http のリンクだけです"
    assert t["refs_pick"] == "結果を選んでください"
    assert t["palette"].startswith("配色：")
    assert t["busy"] == "いまの計算が終わってから始められます。終わったら、もう一度始めてください"
    assert i18n.tn("backend.results.unreadable", 2, reason="x") == "2 件の結果を読めませんでした（x）"
    assert i18n.tn("backend.citations.updated", 3) == "文献 3 件の引用数を更新しました"
    assert i18n.t("backend.refs.exported", count=3, note=i18n.t("backend.refs.unresolved", unresolved=2)) == (
        "引用文献（3 件）を書き出しました：references.txt・references.bib。出典を特定できなかった値が 2 件あります（文字のまま書きました）")


def test_rule_source_input_is_exempt_but_placeholder_is_checked(qml_env):
    """きまりの出典の欄：中の入力欄の中身だけ許し、同じ欄の案内文（placeholder）の日本語は落とす。"""
    from qt_helpers import load_inline
    item = load_inline('''import QtQuick
import components
Item {
    width: 600; height: 200
    TextField { objectName: "rule.plateau_factor.sourceField"; width: 300; value: "文献の出典"; placeholder: "出典を入れる" }
}''', size=(600, 200))
    field = next(i for i in _all_items(item) if i.objectName() == "rule.plateau_factor.sourceField")
    texts = [(i, i.property("text")) for i in _all_items(field) if i.property("text")]
    inputs = [i for i, t in texts if i.inherits("QQuickTextInput")]
    others = [(i, t) for i, t in texts if not i.inherits("QQuickTextInput") and has_japanese(t)]
    assert inputs and all(allowed(i.property("text"), i) for i in inputs)
    assert others and not any(allowed(t, i) for i, t in others)


def _unit_text(app, ions):
    from PySide6.QtCore import QObject
    app.backend.ws.ui["flowIons"] = ions
    app.backend.flowIonsChanged.emit()
    process(150)
    return find(app, "beam.ions").property("unit")


def test_english_every_step_fits(app_window_en):
    """1280×800 で、全部の章の読む段・操作の段（「もっと読む」と脚注も開いて）に日本語・はみ出し・書体の問題が無い。
    SRIM なしの差し替えの文も、SRIM を外してもう一度見る。"""
    app = app_window_en
    app.win.setWidth(1280)
    app.win.setHeight(800)
    b = app.backend
    out, seen = [], {}
    srim_ok = b._srim_ok
    for srim in (True, False):
        for chapter in "1234":
            b._srim_ok = srim_ok
            t = _tour_start(app, chapter, begin=2)
            if not srim:
                b._srim_ok = False
                b._atomdata = None
                b.srimChanged.emit()
            for i, s in enumerate(t._steps):
                if s["kind"] not in ("read", "operate"):
                    continue
                t._go(i)
                ov = find(app, "tourOverlay")
                ov.setProperty("moreOpen", True)
                process(250)
                shown = (t.step.get("title"), t.step.get("body"))
                if seen.get((s["id"], shown)):
                    continue
                seen[(s["id"], shown)] = True
                out += [f"{s['id']}{'' if srim else '（SRIM なし）'}: {p}" for p in english_problems([find(app, "tour.card")])]
            t.suspend()
            process(100)
    assert len(seen) >= 40, len(seen)           # 読む・操作の段 37 と、SRIM なしの差し替え
    assert not out, "\n".join(out)


def test_english_every_quiz_fits(app_window_en):
    """1280×800 で、4 章の確認問題の組を、各問をまずまちがえて（ヒントも全部開いて）返事・解説・正解の表示を出し、
    組の最後のやり直しで正しく答える。どの所にも日本語・はみ出し・書体の問題が無い。"""
    from tutorial_helpers import _wrong, quiz_answers
    app = app_window_en
    app.win.setWidth(1280)
    app.win.setHeight(800)
    b = app.backend
    out, asked = [], []
    for sid in ("1-q", "2-q", "3-q", "4-6", "4-q"):       # 4-6 は流れ図の空欄の組（Q4-1・Q4-2）
        chapter = sid[0]
        t = _tour_goto(app, chapter, sid)
        t.quizBegin()
        process(200)
        seen = set()
        for _ in range(20):
            if t.quiz["phase"] == "done":
                break
            qid = t.quiz["qid"]
            first = qid not in seen
            if first:
                for _ in range(len(t._c.quizzes[qid].get("hints", []))):
                    t.hint(qid)
                process(200)
                out += [f"{qid}（問・ヒント）: {p}" for p in english_problems([find(app, "tour.card")])]
            r = t.answer(qid, _wrong(b, qid) if first else quiz_answers(b, qid))
            assert "errors" not in r, (qid, r)
            process(300)
            assert t.quiz["ok"] is not first, qid
            out += [f"{qid}（{'まちがい' if first else '正解'}）: {p}" for p in english_problems([find(app, "tour.card")])]
            seen.add(qid)
            asked.append(qid)
            t.quizNext()
            process(150)
        assert t.quiz["phase"] == "done", sid
        t.suspend()
        process(100)
    assert sorted(set(asked)) == sorted(content_quiz_ids()) and len(asked) == 26
    assert not out, "\n".join(out)


def content_quiz_ids() -> list[str]:
    from srim_studio.tutorial import content
    return list(content.load("en").quizzes)


def test_beam_ion_unit_plural_en(app_window_en):
    _beam_open(app_window_en, inspector=False)
    assert _unit_text(app_window_en, 10000) == "ions"
    assert _unit_text(app_window_en, 1) == "ion"


def test_beam_ion_unit_ja(app_window):
    _beam_open(app_window, inspector=False)
    assert _unit_text(app_window, 10000) == "個"
    assert _unit_text(app_window, 1) == "個"


def test_library_detail_ed_text_ja(app_window):
    root = _library_detail(app_window)[0]
    texts = [str(i.property("text")) for i in _all_items(root) if i.property("text")]
    eds = [t for t in texts if "E_d " in t and " eV" in t]
    assert eds, texts
    assert not any(".0 eV" in t for t in eds), eds
