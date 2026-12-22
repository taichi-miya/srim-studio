"""訳し終えたファイルに日本語の表示文を戻させない（i18n の歯止め）。各画面のタスクが DONE_FILES に足していく。"""
import json
from pathlib import Path

from i18n_residue_scan import has_japanese, scan_file, scan_js, scan_python

ROOT = Path(__file__).resolve().parent.parent

# 日本語の表示文が 0 であるべきファイル（リポの根からの相対パス）。訳し終えたら足す
DONE_FILES: tuple[str, ...] = (
    "srim_studio/core/messages.py",
    "srim_studio/core/scheduler.py",
    "srim_studio/core/worker.py",
    "srim_studio/core/nodraw.py",
    "srim_studio/core/finish.py",
    "srim_studio/core/merge.py",
    "srim_studio/core/batch.py",
    "srim_studio/core/srimtxt.py",
    "srim_studio/core/srmodule.py",
    "srim_studio/core/platform.py",
    "srim_studio/core/config.py",
    "srim_studio/core/srimimport.py",
    "srim_studio/core/trimin.py",
    "srim_studio/core/rawtables.py",
    "srim_studio/core/eta.py",
    "srim_studio/core/appdata.py",
    "srim_studio/core/sequence.py",
    "srim_studio/core/activity.py",
    "srim_studio/core/preview.py",
    "srim_studio/core/beamtext.py",
    "srim_studio/core/experiment.py",
    "srim_studio/core/flow.py",
    "srim_studio/core/elements.py",
    "srim_studio/core/candinfo.py",
    "srim_studio/core/grades.py",
    "srim_studio/core/cautions.py",
    "srim_studio/core/materials.py",
    "srim_studio/core/library.py",
    "srim_studio/core/sources.py",
    "srim_studio/core/ed/recommend.py",
    "srim_studio/core/ed/srim_usage.py",
    "srim_studio/core/ed/model.py",
    "srim_studio/core/params/recommend.py",
    "srim_studio/core/params/model.py",
    "srim_studio/core/degrader.py",
    "srim_studio/core/analysis.py",
    "srim_studio/core/tips.py",
    "srim_studio/core/export_set.py",
    "srim_studio/core/workspace.py",
    "srim_studio/core/figures.py",
    "srim_studio/core/figstyle.py",
    "srim_studio/core/outputs.py",
    "srim_studio/core/__init__.py",
    "srim_studio/core/ed/__init__.py",
    "srim_studio/core/ed/citations.py",
    "srim_studio/core/params/__init__.py",
    "srim_studio/cli.py",
    "srim_studio/qml/Main.qml",
    "srim_studio/qml/panes/AppStatusBar.qml",
    "srim_studio/qml/panes/ExplorerStrip.qml",
    "srim_studio/qml/panes/CollectionPane.qml",
    "srim_studio/qml/panes/SetupFrame.qml",
    "srim_studio/qml/panes/Rail.qml",
    "srim_studio/qml/panes/TopTabs.qml",
    "srim_studio/qml/panes/Inspector.qml",
    "srim_studio/qml/panes/HistoryPane.qml",
    "srim_studio/qml/components/AppScrollBar.qml",
    "srim_studio/qml/components/BusyMark.qml",
    "srim_studio/qml/components/CommandPalette.qml",
    "srim_studio/qml/components/Duration.qml",
    "srim_studio/qml/components/FlowSteps.qml",
    "srim_studio/qml/components/NumberField.qml",
    "srim_studio/qml/components/PaneSplitter.qml",
    "srim_studio/qml/components/SearchField.qml",
    "srim_studio/qml/components/StatusBar.qml",
    "srim_studio/app/commands.py",
    "srim_studio/app/tips_ctl.py",
    "srim_studio/qml/views/SettingsView.qml",
    "srim_studio/qml/views/TipsSettings.qml",
    "srim_studio/qml/views/MaterialView.qml",
    "srim_studio/qml/views/MaterialInspector.qml",
    "srim_studio/qml/views/LibraryPanel.qml",
    "srim_studio/qml/views/VolumeMix.qml",
    "srim_studio/qml/views/NumParts.qml",
    "srim_studio/qml/components/LayerStack.qml",
    "srim_studio/qml/components/CandidateRow.qml",
    "srim_studio/qml/components/SourceNote.qml",
    "srim_studio/app/library_ctl.py",
    "srim_studio/app/composition.py",
    "srim_studio/app/sourcetext.py",
    "srim_studio/qml/views/BeamView.qml",
    "srim_studio/qml/views/BeamInspector.qml",
    "srim_studio/qml/views/PreviewPanel.qml",
    "srim_studio/qml/views/CalcView.qml",
    "srim_studio/qml/views/CalcInspector.qml",
    "srim_studio/qml/views/ConcAdvice.qml",
    "srim_studio/qml/panes/EstimateDialog.qml",
    "srim_studio/qml/components/CoreSlider.qml",
    "srim_studio/qml/components/EstimateSteps.qml",
    "srim_studio/qml/components/EstimateTimeline.qml",
    "srim_studio/app/runctl.py",
    "srim_studio/app/asyncrun.py",
    "srim_studio/qml/components/Scene.qml",
    "srim_studio/qml/views/SequenceView.qml",
    "srim_studio/app/seqctl.py",
    "srim_studio/qml/views/DegraderEditor.qml",
    "srim_studio/qml/views/DegraderPlan.qml",
    "srim_studio/qml/views/DegraderBreakdown.qml",
    "srim_studio/qml/components/DegraderRing.qml",
    "srim_studio/qml/components/DegraderTone.js",
    "srim_studio/qml/components/FractionBar.qml",
    "srim_studio/app/degrader_ctl.py",
    "srim_studio/qml/views/AnalysisView.qml",
    "srim_studio/qml/views/AnalysisInspector.qml",
    "srim_studio/qml/views/CompareView.qml",
    "srim_studio/qml/views/ResultView.qml",
    "srim_studio/qml/views/ResultInspector.qml",
    "srim_studio/qml/views/ResultInfo.qml",
    "srim_studio/qml/views/PlotUtil.js",
    "srim_studio/app/analysis_ctl.py",
    "srim_studio/app/__init__.py",
    "srim_studio/app/backend.py",
    "srim_studio/app/i18n_bridge.py",
    "srim_studio/app/langpick.py",
    "srim_studio/app/main.py",
    "srim_studio/app/models.py",
    "srim_studio/app/qmlcheck.py",
    "srim_studio/app/undo.py",
    "srim_studio/qml/components/ActionBar.qml",
    "srim_studio/qml/components/AppButton.qml",
    "srim_studio/qml/components/BeamFlow.qml",
    "srim_studio/qml/components/DataTable.qml",
    "srim_studio/qml/components/DepthPlot.qml",
    "srim_studio/qml/components/Dropdown.qml",
    "srim_studio/qml/components/FlowEdge.qml",
    "srim_studio/qml/components/FlowNode.qml",
    "srim_studio/qml/components/FocusRing.qml",
    "srim_studio/qml/components/Glyph.qml",
    "srim_studio/qml/components/GradeLetter.qml",
    "srim_studio/qml/components/GroupHeader.qml",
    "srim_studio/qml/components/Icon.qml",
    "srim_studio/qml/components/InlineNotice.qml",
    "srim_studio/qml/components/Keycap.qml",
    "srim_studio/qml/components/LaneDiagram.qml",
    "srim_studio/qml/components/ListRow.qml",
    "srim_studio/qml/components/MixedText.qml",
    "srim_studio/qml/components/MotionUse.qml",
    "srim_studio/qml/components/PeriodicTable.qml",
    "srim_studio/qml/components/Popover.qml",
    "srim_studio/qml/components/ProgressBar.qml",
    "srim_studio/qml/components/PropRow.qml",
    "srim_studio/qml/components/Quantity.qml",
    "srim_studio/qml/components/SciNumber.qml",
    "srim_studio/qml/components/Section.qml",
    "srim_studio/qml/components/Segmented.qml",
    "srim_studio/qml/components/Shadow.qml",
    "srim_studio/qml/components/StatusItem.qml",
    "srim_studio/qml/components/Tag.qml",
    "srim_studio/qml/components/TaskStep.qml",
    "srim_studio/qml/components/TextField.qml",
    "srim_studio/qml/components/Thumb.qml",
    "srim_studio/qml/components/TipsCarousel.qml",
    "srim_studio/qml/components/Toggle.qml",
    "srim_studio/qml/components/UiText.qml",
    "srim_studio/qml/LanguagePicker.qml",
    "srim_studio/qml/Theme/Motion.qml",
    "srim_studio/qml/Theme/Theme.qml",
    "srim_studio/qml/Theme/palettes.js",
    "srim_studio/qml/tutorial/Certificate.qml",
    "srim_studio/qml/tutorial/FirstLaunchDialog.qml",
    "srim_studio/qml/tutorial/GymBadge.qml",
    "srim_studio/qml/tutorial/ProfileButton.qml",
    "srim_studio/qml/tutorial/QuizBlock.qml",
    "srim_studio/qml/tutorial/Rich.js",
    "srim_studio/qml/tutorial/Schematic.qml",
    "srim_studio/qml/tutorial/TourOverlay.qml",
    "srim_studio/qml/tutorial/TutorialPanel.qml",
    "srim_studio/app/tour_ctl.py",
    "srim_studio/tutorial/__init__.py",
    "srim_studio/tutorial/answers.py",
    "srim_studio/tutorial/cond.py",
    "srim_studio/tutorial/content.py",
    "srim_studio/tutorial/progress.py",
    "srim_studio/tutorial/sandbox.py",
)
# qml/ の全部が入っている


def test_done_files_have_no_japanese_literals():
    left = []
    for rel in DONE_FILES:
        left += [f"{rel}:{ln}: {text!r}" for ln, text in scan_file(ROOT / rel)]
    assert not left, ("訳し終えたファイルに日本語の文字列が残っています（t() に通すか、訳してはいけないなら"
                      "行に `# i18n: keep 理由` / `// i18n: keep 理由`）:\n" + "\n".join(left))


def test_tutorial_files_have_no_japanese_literals():
    """チュートリアルの Python は全部訳し終えた（開発者向けの検査 lint.py だけは日本語のまま）。"""
    files = sorted(p for p in (ROOT / "srim_studio" / "tutorial").rglob("*.py") if p.name != "lint.py")
    assert len(files) >= 6
    left = [f"{p.relative_to(ROOT).as_posix()}:{ln}: {text!r}" for p in files for ln, text in scan_file(p)]
    assert not left, "\n".join(left)


def test_done_files_exist_and_are_sources():
    for rel in DONE_FILES:
        p = ROOT / rel
        assert p.is_file() and p.suffix in (".py", ".qml", ".js"), rel
    assert len(set(DONE_FILES)) == len(DONE_FILES)


# ---- 検査そのものの確かめ（DONE_FILES が空でも走る）----

def test_has_japanese():
    assert has_japanese("照射量") and has_japanese("ビーム") and has_japanese("おすすめ") and has_japanese("々")
    assert not has_japanese("Fluence (Φ) 3 µm → Al2O3 ×")
    assert not has_japanese("「」、。")          # 記号だけは日本語の文ではない


PY_SAMPLE = '''"""モジュールの説明。"""
import logging
log = logging.getLogger(__name__)


def f(n):
    """関数の説明。"""
    # コメントの日本語
    x = "完了"
    y = f"{n} 個の計算"
    z = "Done"  # 日本語のコメントは見ない
    old = {"石英": "SiO2"}  # i18n: keep 旧データの別名
    print("デバッグ用")
    log.warning("ログの文 %s", n)
    s = ("複数行の"
         "文")
    return x, y, z, old, s
'''


def test_python_scanner():
    hits = scan_python(PY_SAMPLE)
    assert hits == [(9, "完了"), (10, "{} 個の計算"), (15, "複数行の文")], hits


def test_python_keep_marker_needs_the_line():
    src = 'A = "石英"\nB = "石英"  # i18n: keep 入力の表\n'
    assert scan_python(src) == [(1, "石英")]


JS_SAMPLE = '''import QtQuick
// コメントの日本語
/* 複数行の
   コメント "引用" */
Item {
    property string a: "実行"
    property string b: 'ビーム'
    property string c: `残り ${n} 件`
    property string url: "http://example.com/x"   // 「//」は文字列の中
    property var re: /[ぁ-ん]+/
    property real half: w / 2
    property string d: "English only"
    property string e: "日本語"   // i18n: keep 言語の名前は各言語で書く
    Component.onCompleted: console.log("デバッグ用")
    property string f: "a\\"引用\\"b"
}
'''


def test_js_scanner():
    hits = scan_js(JS_SAMPLE)
    assert hits == [(6, "実行"), (7, "ビーム"), (8, "残り ${n} 件"), (15, 'a\\"引用\\"b')], hits


def test_scan_file_by_suffix(tmp_path):
    (tmp_path / "a.py").write_text('X = "失敗"\n', encoding="utf-8")
    (tmp_path / "b.qml").write_text('Item { property string s: "失敗" }\n', encoding="utf-8")
    assert scan_file(tmp_path / "a.py") == [(1, "失敗")]
    assert scan_file(tmp_path / "b.qml") == [(1, "失敗")]


def test_core_files_have_no_japanese_literals():
    """srim_studio/core/ の全部と cli.py に日本語の表示文が 0。新しく足したファイルも見る。"""
    files = sorted((ROOT / "srim_studio" / "core").rglob("*.py")) + [ROOT / "srim_studio" / "cli.py"]
    left = []
    for p in files:
        rel = p.relative_to(ROOT).as_posix()
        left += [f"{rel}:{ln}: {text!r}" for ln, text in scan_file(p)]
    assert not left, ("core / cli.py に日本語の文字列が残っています（t() に通すか、訳してはいけないなら"
                      "行に `# i18n: keep 理由`）:\n" + "\n".join(left))


# 同梱データの JSON に残してよい日本語の欄（FREE_TEXT_FIELDS と about・_note の他）。欄の名前は入れ子を「.」でつなぐ
DATA_PAIRED = ("phase_ja",)      # phase_en と組（ja の文と照合に使う。English は phase_en）
DATA_PAIRED_DIR = "srim_studio/core/params/data/"      # 組の欄があるのは値の文献データだけ
DATA_EXTRA = {
    # 保存の出典の文字列（言語に依らない。設計書 §6.8。材料に写すのでこの文のまま）
    "srim_studio/core/data/presets.json": ("density_source", "atoms.ed_source"),
}


def _japanese_fields(node, path=()):
    if isinstance(node, dict):
        for k, v in node.items():
            if has_japanese(k):
                yield (*path, k)
            yield from _japanese_fields(v, (*path, k))
    elif isinstance(node, list):
        for v in node:
            yield from _japanese_fields(v, path)
    elif isinstance(node, str) and has_japanese(node):
        yield path


def test_data_json_has_no_display_text():
    """srim_studio/**/data/*.json の日本語は、訳さない自由文の欄・about・_note（と上の欄）だけ。"""
    from i18n_later import FREE_TEXT_FIELDS
    files = sorted((ROOT / "srim_studio").glob("**/data/*.json"))
    assert len(files) > 10
    bad = set()
    for p in files:
        rel = p.relative_to(ROOT).as_posix()
        free = FREE_TEXT_FIELDS.get(rel, ()) + DATA_EXTRA.get(rel, ())
        for path in _japanese_fields(json.loads(p.read_text(encoding="utf-8"))):
            field = ".".join(path)
            paired = path and path[-1] in DATA_PAIRED and rel.startswith(DATA_PAIRED_DIR)
            if {"about", "_note"} & set(path) or paired:
                continue
            if any(field == f or field.startswith(f + ".") or field.endswith("." + f) for f in free):
                continue
            bad.add(f"{rel}: {field}")
    assert not bad, "データの JSON に表示の日本語があります（辞書へ移す）:\n" + "\n".join(sorted(bad))
