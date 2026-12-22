"""QML から見える `backend`：オブジェクト（材料・ビーム・計算・結果）、選択、インスペクター、元に戻す、コマンド、設定。

実行・見積もり・中止は Task 16、結果の書き出しは Task 17 が `registry` にコマンドを足して受け持つ。"""
from __future__ import annotations

import json
import math
import os
import re
import sys
import unicodedata
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Property, QCoreApplication, QObject, QProcess, Qt, Signal, Slot
from PySide6.QtGui import QGuiApplication

from srim_studio import i18n
from srim_studio.core.analysis import atomic_density
from srim_studio.core.cautions import ed_spread, fc_mode_text
from srim_studio.core.batch import _formula_from_stoich, save_batch, spec_from_trim_in, validate_batch
from srim_studio.core.config import (Config, config_dir, default_srim_dir, load_config, resolve_srim_dir,
                                     save_config, validate_work_dir)
from srim_studio.core.ed import classify, load_db, recommend, search
from srim_studio.core.ed.citations import refresh_all
from srim_studio.core.ed.model import _norm_or_none
from srim_studio.core.beamtext import BeamLineError, parse_beam_line
from srim_studio.core.elements import SYMBOLS, FormulaError, load_atomdata, parse_formula
from srim_studio.core.experiment import parse_quantity
from srim_studio.core.flow import sci_parts
from srim_studio.core.locator_alias import modern_label, same_cited
from srim_studio.core.materials import DEFAULT_LATTICE, DEFAULT_SURFACE, Material, _source_label, material_from_formula
from srim_studio.core.params.model import conditions_label, load_params, phase_label
from srim_studio.core.grades import RECOMMENDABLE, criteria as grade_criteria, grade_badge, label as grade_label, reason_text
from srim_studio.core.candinfo import (ed_info, ed_tags, info_rows, memo_row, param_info, param_tags, srim_default_binding_info,
                                       srim_default_param_info, usage_ref_info, usage_ref_tags)
from srim_studio.core.citeformat import doi_url, format_citation
from srim_studio.core.ed.srim_usage import (energy_text as usage_energy_text, first_eligible, load_srim_usage, match_usage,
                                            paper_values_body, paper_values_text, status_text, tier_eligible,
                                            usage_ed_records)
from srim_studio.core.params.recommend import candidates as param_candidates, cite_param, method_label, recommend_param
from srim_studio.core import nodraw
from srim_studio.core.messages import coded, render
from srim_studio.core.platform import check_srim_dir, logical_cores, physical_cores
from srim_studio.core.scheduler import Runner, _valid_speed
from srim_studio.core.sources import MANUAL_SOURCE, canonical, is_manual
from srim_studio.core.srimimport import SrimImportError, find_candidates, import_srim, import_target
from srim_studio.core.workspace import (KINDS, BeamObj, CalcObj, LayerSpec, MaterialObj, Workspace, _now_iso,
                                        _parse_dt, calc_title,
                                        date_fields, delete_beam, delete_material, duplicate_calc,
                                        duplicate_from_result, energy_text, matches, new_id, scan_results,
                                        sort_rows, state_code, to_jobspec, unique_job_names)

from .analysis_ctl import CompareModel, ProfileCache, ResultAnalysis, register_commands as register_analysis_commands
from .asyncrun import AsyncRunner
from .commands import Command, CommandRegistry
from .library_ctl import MaterialLibrary
from .composition import (atomic_percent, atomic_to_phases, formula_mass, from_atomic, mixture_density, periodic_table,
                          phases_to_atomic, stack_layers, to_atomic, weight_percent)
from .models import ObjectListModel
from .qmlcheck import QML_DIR
from .degrader_ctl import DegraderController
from .runctl import RunController, mode_label
from .seqctl import SequenceController
from .sourcetext import manual_label, source_display
from .undo import SnapshotCommand, UndoStack

NOTICE_ACTIONS = {"undo": "shell.notice_action.undo", "open_result": "shell.notice_action.open_result",
                  "open_folder": "shell.notice_action.open_folder",
                  "practice_reset": "tour.menu.reset_practice"}   # 通知のボタン：コード→辞書のキー（表示する時に t()）
KIND_LABEL_KEYS = {"material": "calc.kind.material", "beam": "calc.kind.beam", "calc": "calc.kind.calc", "result": "calc.kind.result"}   # 種類 → 辞書のキー
PEEK_FIELDS = ("density", "e_d", "lattice", "surface", "mass")   # 押すとインスペクターに文献の候補が出る欄
FIELD_LABEL_KEYS = {"density": "material.field.label.density", "width": "material.field.label.width",
                    "formula": "material.field.label.formula", "stoich": "material.field.label.stoich"}   # コード → 辞書のキー
FIELD_LABELS = {"e_d": "E_d", "lattice": "lattice", "surface": "surface"}   # SRIM の項目名（訳さない）
EDITABLE_STATES = ("draft", "failed", "cancelled")
FLOW_IONS_DEFAULT = 30000      # ビームの画面のイオン数の既定（CalcObj の既定と同じ）
FLOW_IONS_MAX = 99_999_999     # 同じく上限（画面の int（32 bit）に収まる。保存した値がこれを超えていたら既定に戻す）
MAX_SUB_ELEMENTS = 4
MANUAL = MANUAL_SOURCE   # 手入力の出典の印（保存の形。画面は sourcetext.source_display を通す）
UNIT_DISPLAY = {"g/cm3": "g/cm³"}
ORIENTATION_KEYS = {"resolved": "material.orientation.resolved", "averaged": "material.orientation.averaged",
                    "minimum": "material.orientation.minimum", "unknown": "material.orientation.unknown"}   # コード → 辞書のキー


def no_atomdata() -> str:
    return coded("material.err.no_atomdata")


def _orientation(code: str) -> str:
    return i18n.t(ORIENTATION_KEYS[code]) if code in ORIENTATION_KEYS else ""


def _cite_line(citation: str, src) -> str:
    """「Zinkle & Kinoshita 1997 Table 3　引用 522（12/10 取得）」"""
    n = src.citations if src else None
    if n is None:
        return citation
    d = ""
    if src.citations_date:
        try:
            dt = datetime.fromisoformat(src.citations_date)
            d = i18n.t("material.cite.date", month=i18n.t(f"material.cite.month_{dt.month}"), day=dt.day)
        except ValueError:
            d = ""
    return i18n.t("material.cite.line", citation=citation, n=n, date=d)
SORTS = {"material": "recent", "beam": "energy", "calc": "new", "result": "new"}
def _spawn_restart(args: list[str]) -> bool:
    """同じ Python で画面を起こし直す（テストでは差し替える）。"""
    return QProcess.startDetached(sys.executable, args)


SETTING_KEYS = ("srim_dir", "work_dir", "out_dir", "theme", "ed_policy", "no_draw", "motion", "power_warn", "language")
MOTIONS = ("full", "reduce")
STEP_KIND = ("material", "beam", "calc", "calc")
THEMES = ("system", "light", "dark")


def _load_palettes() -> list:
    """配色の id と色（遊び要素）。標準の「チェレンコフ光の青」と、scripts/gen_palettes.py が書いた palettes.js の list。
    名前と出どころは辞書（palette_list）。"""
    std = [{"id": "cherenkov", "colors": ["#E6E8EB", "#15171A", "#2860EA"]}]
    try:
        s = (Path(__file__).resolve().parents[1] / "qml" / "Theme" / "palettes.js").read_text(encoding="utf-8")
        return std + json.loads(re.search(r"var list = (\[.*?\]);", s, re.S).group(1))
    except (OSError, AttributeError, ValueError):
        return std


PALETTES = _load_palettes()
PALETTE_IDS = tuple(p["id"] for p in PALETTES)


def palette_name(pid: str) -> str:
    return i18n.t("commands.view.palette_default") if pid == "cherenkov" else i18n.t(f"palette.{pid}.name")


def palette_source(pid: str) -> str:
    return "SRIM Studio" if pid == "cherenkov" else i18n.t(f"palette.{pid}.source")


def palette_list() -> list:
    """配色の一覧（今の言語の名前と出どころ）。"""
    return [{**p, "name": palette_name(p["id"]), "source": palette_source(p["id"])} for p in PALETTES]
POLICIES = ("element_only", "auto")


# テストで差し替える外部とのつなぎ目（エクスプローラ・ファイルダイアログ）
def _open_path(path: str) -> None:
    os.startfile(path)  # noqa: S606


def _open_url(url: str) -> None:
    """DOI などをふだんのブラウザで開く（Windows の既定。特定のブラウザは指定しない）。"""
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    QDesktopServices.openUrl(QUrl(url))


def _dialog_folder(title: str, start: str) -> str:
    from PySide6.QtWidgets import QFileDialog
    return QFileDialog.getExistingDirectory(None, title, start)


def _dialog_file(title: str, name_filter: str) -> str:
    from PySide6.QtWidgets import QFileDialog
    return QFileDialog.getOpenFileName(None, title, "", name_filter)[0]


def _dialog_save(title: str, name_filter: str, start: str = "") -> str:
    """Windows の保存の窓。start は最初のフォルダと名前（<フォルダ>/<名前>）。キャンセルなら空文字。
    拡張子を打たなかったときはフィルターの最初の拡張子を付ける（窓が上書きを確かめる名前と、書く名前をそろえる）。"""
    import re as _re
    from PySide6.QtWidgets import QApplication, QFileDialog
    dlg = QFileDialog(QApplication.activeWindow(), title, start, name_filter)
    dlg.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
    m = _re.search(r"\*\.(\w+)", name_filter)
    if m:
        dlg.setDefaultSuffix(m.group(1))
    if start:
        dlg.selectFile(start)
    return dlg.selectedFiles()[0] if dlg.exec() and dlg.selectedFiles() else ""


def _dialog_confirm(title: str, text: str) -> bool:
    """はい／いいえの確認の窓。"""
    from PySide6.QtWidgets import QApplication, QMessageBox
    r = QMessageBox.question(QApplication.activeWindow(), title, text,
                             QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                             QMessageBox.StandardButton.No)
    return r == QMessageBox.StandardButton.Yes


def _grade_fields(r) -> dict:
    """候補の行のおすすめ度（R36）。バッジの文字・理由（ホバー）・読み上げの文。"""
    return {"grade": r.grade, "gradeReason": reason_text(r.grade_reason), "gradeName": grade_label(r.grade),
            "gradeAccessible": grade_badge(r.grade, r.grade_reason), "verification": r.verification}

class _Reject(Exception):
    """入力の検査に落ちた（メッセージは日本語）。"""


def _float(v, msg: str) -> float:
    """欄の値を数にする。文字は整数・小数・「1e16」「1.0×10^16」・全角を読む（parse_quantity。指摘 1-12）。"""
    try:
        if isinstance(v, bool):
            raise ValueError
        x = parse_quantity(v) if isinstance(v, str) else float(v)
    except (TypeError, ValueError):
        raise _Reject(msg) from None
    if x != x or x in (float("inf"), float("-inf")):
        raise _Reject(msg)
    return x


def _int(v, msg: str) -> int:
    x = _float(v, msg)
    if x != int(x):
        raise _Reject(msg)
    return int(x)


def _named_text(v, empty_key: str, quote_key: str, **kw) -> str:
    """名前の欄の値（空と二重引用符は受けない）。メッセージは辞書のキーで渡す（{name} に入れた値が入る）。"""
    s = str(v if v is not None else "").strip()
    if not s:
        raise _Reject(i18n.t(empty_key, **kw))
    if '"' in s:
        raise _Reject(i18n.t(quote_key, name=s, **kw))
    return s


def _beam_after_line(b: BeamObj, bl) -> tuple:
    """1 行入力を入れた後の (ion, mass, mass_source, energy_keV, charge, angle_deg)。
    質量はイオンが替わったとき（または「28Si」と質量数を書いたとき）だけ既定（最多同位体）に戻す。同じイオンなら、
    出典つきで選んだ質量もそのまま（イオンの欄と同じ決まり）。価数は書いてあればそれ、なければ同じイオンのときだけ今のまま。
    入射角は書いてなければ今のまま。"""
    same = bl.ion == b.ion
    mass, src = (b.mass, b.mass_source) if same and bl.mass_number is None else (None, "")
    q = bl.charge if bl.charge is not None else (b.charge if same else None)
    return (bl.ion, mass, src, bl.energy_keV, q, bl.angle_deg if bl.angle_deg is not None else b.angle_deg)


def _mix(values: list):
    """複数選択の欄：全部同じなら値、違えば混在。"""
    first = values[0]
    if all(v == first for v in values):
        return {"value": first, "mixed": False}
    return {"value": None, "mixed": True}


class Backend(QObject):
    currentKindChanged = Signal()
    selectionChanged = Signal()
    focusPathChanged = Signal()
    inspectorChanged = Signal()
    leftCollapsedChanged = Signal()
    paneWidthsChanged = Signal()
    narrowChanged = Signal()
    themeModeChanged = Signal()
    paletteChanged = Signal()
    workersChanged = Signal()
    undoStateChanged = Signal()
    noticeChanged = Signal()
    srimChanged = Signal()
    settingsChanged = Signal()
    noDrawChanged = Signal()
    srimImportChanged = Signal()
    _importProgress = Signal(int, int)      # 取り込みのスレッドから GUI スレッドへ
    resultsRefreshed = Signal()
    resultsInfoChanged = Signal()           # 結果の数・いちばん新しい結果（分析の空の画面が使う）。一覧を作り直すたび
    citationsRefreshed = Signal(int)
    edPickerRequested = Signal(str)
    objectCreated = Signal(str, str)
    fieldFocusRequested = Signal(str)       # 画面の欄の objectName（材料の画面が開いたあとにフォーカスさせる）
    layerPickChanged = Signal()
    shellChanged = Signal()                 # モード・段・タブ・インスペクターの開閉・部品棚の表示
    motionChanged = Signal()
    settingsRequested = Signal()
    settingsScrollRequested = Signal(str)    # 設定が開いたあと、この欄（objectName）へ寄せる
    languagePendingChanged = Signal()
    libraryChanged = Signal()               # マイ材料を保存した（部品棚の一覧を読み直す）
    flowIonsChanged = Signal()              # ビームの画面のイオン数（次へ：計算 で作る計算に入れる）

    def __init__(self, workspace=None, config: Config | None = None, atomdata: dict | None = None,
                 runner_factory=Runner, parent=None, tutorial_store=None):
        super().__init__(parent)
        self._practice: dict | None = None      # チュートリアルの練習中：本人の作業・出力先などを預かる（docs/design/tutorial.md）
        from .tips_ctl import TipsController
        self._tipsctl = TipsController(self)   # 照射の Tips（同梱 ＋ 取り込んだ分）
        self._tipsctl.changed.connect(self.tipsChanged)
        self._cfg = config if config is not None else load_config()
        boot_notice = ""
        if workspace is None:
            workspace = Workspace()
            boot_notice = workspace.load() or ""
            workspace.seed()
        self.ws = workspace
        self._runner_factory = runner_factory
        self._srim_ok, self._srim_text = False, ""
        self._refresh_srim()
        self._atomdata = atomdata if atomdata is not None else self._try_load_atomdata()
        self._records, self._sources = load_db()
        self._usages = load_srim_usage()        # 同じ組成で SRIM を使った論文（R37）
        self._params = None
        self._async = AsyncRunner(self)
        self._run = RunController(self)
        self._undo = UndoStack()
        self._profiles = ProfileCache()
        self._analysis = ResultAnalysis(self)
        self._compare = CompareModel(self)
        self._degraders = DegraderController(self)
        self._degraders.runChanged.connect(self._run.changed)   # ステータスバーのいまの一言（run.activity）はディグレーダーも読む
        self._matlib = MaterialLibrary(self)    # 材料ライブラリ（R39）
        self._matlib.mineChanged.connect(self.libraryChanged)
        self._models = {k: ObjectListModel(self) for k in KINDS}
        self._results: dict = {}
        self._result_problems: list[str] = []
        self._scan_token = 0                    # refreshResults の通し番号（古い読み直しの結果を捨てる）
        self._scan_latest: dict[int, int] = {}  # 作業（id(ws)）ごとの最後の読み直しの番号
        self._kind = "material"
        self._sel: dict[str, list[str]] = {k: [] for k in KINDS}
        self._anchor: dict[str, str | None] = {k: None for k in KINDS}
        self._search = {k: "" for k in KINDS}
        self._sort = dict(SORTS)
        self._focus: list = []
        self._focus_field = ""              # 中央で押した欄（density・e_d・lattice・surface・stoich・mass・layer）
        self._insp_peek = False             # 文献の候補がある欄を押したあいだだけ、閉じているインスペクターを開く
        self._narrow = False                # 窓が 1440 px 未満（右の欄は中央に重ねて出し、既定では閉じる。Main.qml が入れる）
        self._narrow_open: dict[str, bool] = {}   # 狭い窓でその場で開いた欄（段ごと。保存しない。広い窓の開閉の記憶とは別）
        self._pick: dict | None = None      # 「この層に入れる材料を選ぶ」モード {"mid", "layer"}
        self._layer_errors: dict[tuple[str, int], str] = {}
        self._inspector: dict = {}
        self._notice = {"text": boot_notice, "tone": "danger" if boot_notice else "info", "action": "", "actionLabel": "", "anchor": ""}
        self._speeds_cache: tuple[float, dict] | None = None
        self._save_failed = False
        self._import = {"state": "idle", "text": "", "done": 0, "total": 0, "candidates": [],
                        "target": str(import_target())}
        self._importProgress.connect(self._on_import_progress, Qt.ConnectionType.QueuedConnection)
        self._find_candidates = find_candidates      # テストで差し替える（本物の Documents などを見ない）
        self.registry = CommandRegistry()
        self._register_commands()
        self._run.recover()
        self._seq = SequenceController(self)
        for sig in (self.selectionChanged, self.resultsRefreshed, self.undoStateChanged, self.workersChanged):
            sig.connect(self._seq.changed)
        from .tour_ctl import TourController
        self._tour = TourController(self, tutorial_store)
        self._refresh()

    # ---- Property ----

    def _get_kind(self) -> str:
        return self._kind

    def _set_kind(self, kind: str) -> None:
        if kind in KINDS and kind != self._kind:
            self._kind = kind
            self._focus = self._default_focus()
            self._focus_field = ""
            self._insp_peek = False
            self._end_pick()
            self._prune_selection()
            if kind == "calc" and STEP_KIND[self._get_step()] != "calc":
                self._ui()["step"] = 2                  # 段の印より先に、3 計算でバッチを選んでおく（修正点 22）
            if kind == "calc" and self._get_step() == 2:
                self._auto_pick_calc()
            self._inspector = self._build_inspector()   # 画面が読み込まれるときに、新しい種類のインスペクターにしておく
            self._sync_shell_to_kind()
            self.currentKindChanged.emit()
            self._sync_selection()

    currentKind = Property(str, _get_kind, _set_kind, notify=currentKindChanged)
    materials = Property(QObject, lambda s: s._models["material"], constant=True)
    beams = Property(QObject, lambda s: s._models["beam"], constant=True)
    calcs = Property(QObject, lambda s: s._models["calc"], constant=True)
    run = Property(QObject, lambda s: s._run, constant=True)
    seq = Property(QObject, lambda s: s._seq, constant=True)
    fcModeCaution = Property(str, lambda s: fc_mode_text(), constant=True)   # Full cascade を選んだときの出典つきの注意
    analysis = Property(QObject, lambda s: s._analysis, constant=True)
    compare = Property(QObject, lambda s: s._compare, constant=True)
    degraders = Property(QObject, lambda s: s._degraders, constant=True)   # ディグレーダー（R34）。docs/design/degrader.md
    library = Property(QObject, lambda s: s._matlib, constant=True)
    tour = Property(QObject, lambda s: s._tour, constant=True)      # チュートリアル（docs/design/tutorial.md）

    # 計算を待つ間の「照射の Tips」（同梱 ＋ 設定で貼り付けて取り込んだ分。docs/design/tips.md）。取り込むと tipsChanged
    tipsChanged = Signal()
    # 練習中に本人の Tips が 1 枚も無ければ、チュートリアルの「もっと読む」から作った 3 枚を出す（設計 TM00_CS02 §7.1）
    tips = Property("QVariantList", lambda s: s._tipsctl.items or (s._tour.practice_tips() if s._practice is not None else []),
                    notify=tipsChanged)
    tipStore = Property(QObject, lambda s: s._tipsctl, constant=True)
    practiceChanged = Signal()
    practice = Property(bool, lambda s: s._practice is not None, notify=practiceChanged)
    results = Property(QObject, lambda s: s._models["result"], constant=True)
    selection = Property("QVariantList", lambda s: list(s._sel[s._kind]), notify=selectionChanged)
    focusPath = Property("QVariantList", lambda s: list(s._focus), notify=focusPathChanged)
    focusField = Property(str, lambda s: s._focus_field, notify=focusPathChanged)
    flow = Property("QVariant", lambda s: s._flow_info(), notify=selectionChanged)
    flowIons = Property(int, lambda s: s._flow_ions(), notify=flowIonsChanged)
    layerPick = Property("QVariant", lambda s: dict(s._pick) if s._pick else {}, notify=layerPickChanged)
    inspector = Property("QVariant", lambda s: s._inspector, notify=inspectorChanged)
    canUndo = Property(bool, lambda s: s._undo.can_undo, notify=undoStateChanged)
    canRedo = Property(bool, lambda s: s._undo.can_redo, notify=undoStateChanged)
    undoText = Property(str, lambda s: s._undo.undo_text, notify=undoStateChanged)
    notice = Property("QVariant", lambda s: dict(s._notice), notify=noticeChanged)
    srimOk = Property(bool, lambda s: s._srim_ok, notify=srimChanged)
    srimText = Property(str, lambda s: s._srim_text, notify=srimChanged)
    physicalCores = Property(int, lambda s: physical_cores(), constant=True)
    logicalCores = Property(int, lambda s: logical_cores(), constant=True)

    def _get_left(self) -> bool:
        return self._cfg.left_collapsed

    def _set_left(self, v: bool) -> None:
        v = bool(v)
        if v != self._cfg.left_collapsed:
            self._cfg.left_collapsed = v
            self._save_config()
            self.leftCollapsedChanged.emit()

    leftCollapsed = Property(bool, _get_left, _set_left, notify=leftCollapsedChanged)

    # 左（履歴）と右（インスペクター・参照の欄）の幅。つまみで変え、設定に残す。0 は既定の幅（Theme）。
    # 窓の幅に合わせて絞るのは画面の側（保存した値は窓を狭めても書き換えない）
    leftPaneWidth = Property(int, lambda s: int(s._cfg.left_pane_width or 0), notify=paneWidthsChanged)
    rightPaneWidth = Property(int, lambda s: int(s._cfg.right_pane_width or 0), notify=paneWidthsChanged)

    @Slot(str, int)
    def setPaneWidth(self, pane: str, width: int) -> None:
        attr = {"left": "left_pane_width", "right": "right_pane_width"}.get(pane)
        if attr is None:
            return
        w = max(0, int(width))
        if getattr(self._cfg, attr) != w:
            setattr(self._cfg, attr, w)
            self._save_config()
            self.paneWidthsChanged.emit()

    @Slot(str)
    def resetPaneWidth(self, pane: str) -> None:
        self.setPaneWidth(pane, 0)

    def _get_narrow(self) -> bool:
        return self._narrow

    def _set_narrow(self, v: bool) -> None:
        v = bool(v)
        if v != self._narrow:
            before = self._get_insp()
            self._narrow = v
            self.narrowChanged.emit()
            if self._get_insp() != before:
                self.shellChanged.emit()

    narrow = Property(bool, _get_narrow, _set_narrow, notify=narrowChanged)

    # ---- 情報設計 v2：モード（準備／分析）・準備の段・タブ・インスペクターの開閉 ----

    def _ui(self) -> dict:
        return self.ws.ui

    def _sync_shell_to_kind(self) -> None:
        ui = self._ui()
        if self._kind == "result":
            ui["mode"] = "analysis"
        else:
            ui["mode"] = "setup"
            step = int(ui.get("step", 0) or 0)
            if not (self._kind == "calc" and step == 3):
                ui["step"] = STEP_KIND.index(self._kind)
        self.shellChanged.emit()

    def _get_mode(self) -> str:
        return "analysis" if self._kind == "result" else "setup"

    def _set_mode(self, v: str) -> None:
        if v == "analysis":
            self.currentKind = "result"
        elif v == "setup":
            self.currentKind = STEP_KIND[self._get_step()]
        self._save()

    mode = Property(str, _get_mode, _set_mode, notify=shellChanged)

    def _get_step(self) -> int:
        s = self._ui().get("step", 0)
        return s if isinstance(s, int) and 0 <= s <= 3 else 0

    def _set_step(self, v: int) -> None:
        v = max(0, min(3, int(v)))
        self._insp_peek = False
        self._ui()["step"] = v
        if self._kind == STEP_KIND[v]:
            self.shellChanged.emit()
        else:
            self.currentKind = STEP_KIND[v]
        if v == 2 and self._auto_pick_calc():
            self._sync_selection()
        if v == 3:
            self._seq.changed.emit()
        self._save()

    def _auto_pick_calc(self) -> bool:
        """3 計算をバッチを選ばずに開いたとき（行を押す前に「計算」を押した）：いまのタブのバッチを 1 つ選ぶ。
        未実行のものを並びの順に先に、無ければいちばん新しいもの。選んだら True（行き止まりを作らない。修正点 22）。"""
        if self._kind != "calc" or self._sel["calc"] or not hasattr(self, "_seq"):
            return False
        s = self._seq.current()
        if s is None:
            return False
        ids = [i for i in [*s.order(), *s.unplaced] if i in self.ws.calcs]
        if not ids:
            return False
        pick = next((i for i in ids if self.ws.calcs[i].state in EDITABLE_STATES),
                    max(ids, key=lambda i: self.ws.calcs[i].created_at or ""))
        self._sel["calc"], self._anchor["calc"] = [pick], pick
        self._focus = self._default_focus()
        return True

    step = Property(int, _get_step, _set_step, notify=shellChanged)

    def _panel_key(self) -> str:
        return "analysis" if self._kind == "result" else str(self._get_step())

    def _get_insp(self) -> bool:
        st = self._ui().get("inspector") or {}
        key = self._panel_key()
        # 既定：準備の 4 段では閉じる（中央と同じ中身を 2 度見せない）。文献の候補がある欄を押したあいだだけ開く
        # design/reel：材料の段は右が「参照の欄」（ライブラリ・値の候補）なので既定で開く。ビーム・計算・シーケンスは閉じる
        # 窓が 1440 px 未満では右の欄を中央に重ねる（本人決定 2026-12-12）。どの段も閉じておき、候補のある欄を押すか
        # Ctrl+I・開閉のボタンでその場だけ開く。広い窓での開閉の記憶は使わず、書き換えもしない
        if self._narrow:
            return self._narrow_open.get(key, False) or self._insp_peek
        return (bool(st[key]) if key in st else key not in ("1", "2", "3")) or self._insp_peek

    inspectorShown = Property(bool, _get_insp, notify=shellChanged)

    def _set_peek(self, v: bool) -> None:
        if v != self._insp_peek:
            before = self._get_insp()
            self._insp_peek = v
            if self._get_insp() != before:
                self.shellChanged.emit()

    @Slot()
    def toggleInspector(self) -> None:
        self.setInspectorShown(not self._get_insp())

    @Slot(bool)
    def setInspectorShown(self, v: bool) -> None:
        self._insp_peek = False
        if self._narrow:                    # 狭い窓：その場だけ（保存しない）
            self._narrow_open[self._panel_key()] = bool(v)
            self.shellChanged.emit()
            return
        st = self._ui().setdefault("inspector", {})
        st[self._panel_key()] = bool(v)
        self.shellChanged.emit()
        self._save()

    def _get_explorer_view(self) -> str:
        v = (self._ui().get("explorerView") or {}).get(str(self._get_step()), "icons")
        return v if v in ("icons", "details") else "icons"

    explorerView = Property(str, _get_explorer_view, notify=shellChanged)

    @Slot(str)
    def setExplorerView(self, v: str) -> None:
        if v in ("icons", "details"):
            self._ui().setdefault("explorerView", {})[str(self._get_step())] = v
            self.shellChanged.emit()
            self._save()

    def _analysis_tabs(self) -> list:
        ids = [i for i in self._ui().get("analysisTabs", []) if self._exists("result", i)]
        return [{"id": i, "title": self._results[i].title, "icon": "chart"} for i in ids]

    analysisTabs = Property("QVariantList", _analysis_tabs, notify=shellChanged)

    @Slot(str, int)
    def openResult(self, rid: str, modifiers: int = 0) -> None:
        """左の履歴で結果を押した：分析モードのタブで開く。Ctrl・Shift を押しながらなら、比べる結果に足す。"""
        if not self._exists("result", rid):
            return
        tabs = self._ui().setdefault("analysisTabs", [])
        if rid not in tabs:
            tabs.append(rid)
        add = bool(modifiers & (int(Qt.KeyboardModifier.ControlModifier.value) | int(Qt.KeyboardModifier.ShiftModifier.value)))
        if self._kind != "result":
            self.currentKind = "result"
        self.select("result", rid, "toggle" if add else "single")
        self.shellChanged.emit()
        self._save()

    def _latest_result_id(self) -> str:
        """いちばん新しい結果。隠したものと、ディグレーダーの種類ごとの結果（type_*。合成 combined から見る。履歴の
        「取り込んだ結果」と同じ決まり）は除く。無ければ空。"""
        skip = set(self.ws.hidden_results)
        for c in self.ws.calcs.values():
            rd = Path(c.result_dir) if c.result_dir else None
            if rd is not None and rd.name == "combined" and rd.parent.is_dir():
                skip.update(os.path.normcase(str(x.absolute())) for x in rd.parent.glob("type_*"))
        rs = [r for r in self._results.values() if r.id not in skip]
        return max(rs, key=lambda r: (r.created_at or "", r.id)).id if rs else ""

    def _get_latest_result(self) -> dict:
        rid = self._latest_result_id()
        return {"id": rid, "title": self._results[rid].title, "subtitle": i18n.tn("analysis.latest_sub", self._results[rid].n_ions, count=f"{self._results[rid].n_ions:,}")} if rid \
            else {"id": "", "title": "", "subtitle": ""}

    latestResult = Property("QVariant", _get_latest_result, notify=resultsInfoChanged)
    resultCount = Property(int, lambda s: sum(1 for i in s._results if i not in s.ws.hidden_results), notify=resultsInfoChanged)

    @Slot()
    def openLatestResult(self) -> None:
        """「結果を見る」：いちばん新しい結果を分析で開く（無ければ分析に切り替えるだけ）。"""
        rid = self._latest_result_id()
        if rid:
            self.openResult(rid, 0)
        else:
            self._set_mode("analysis")

    @Slot(str)
    def closeAnalysisTab(self, rid: str) -> None:
        tabs = self._ui().get("analysisTabs", [])
        if rid in tabs:
            i = tabs.index(rid)
            tabs.remove(rid)
            if rid in self._sel["result"]:
                rest = [t for t in tabs if self._exists("result", t)]
                nxt = rest[min(i, len(rest) - 1)] if rest else ""
                self._set_selection("result", [nxt] if nxt else [], remember=False)
            self.shellChanged.emit()
            self._save()

    @Slot(int)
    def cycleAnalysisTab(self, delta: int) -> None:
        tabs = [t["id"] for t in self._analysis_tabs()]
        if not tabs:
            return
        cur = self._sel["result"][-1] if self._sel["result"] else ""
        i = tabs.index(cur) if cur in tabs else -1
        self.select("result", tabs[(i + delta) % len(tabs)], "single")

    @Slot(result=str)
    def newSequence(self) -> str:
        sid = self._seq.newSequence()
        self._ui()["step"] = 0
        self.currentKind = "material"
        self.shellChanged.emit()
        self._refresh()
        return sid

    @Slot(str, str)
    def notifyText(self, text: str, tone: str) -> None:
        self._notify(text, tone or "info")

    def _reduce_motion(self) -> bool:
        """設定の「動き」が「減らす」のときだけ。Windows の「アニメーション効果」には従わない（R41、本人 2026-12-15）。"""
        return getattr(self._cfg, "motion", "full") == "reduce"

    reduceMotion = Property(bool, _reduce_motion, notify=motionChanged)

    def _get_theme(self) -> str:
        return self._cfg.theme

    def _set_theme(self, v: str) -> None:
        if v in THEMES and v != self._cfg.theme:
            self._cfg.theme = v
            self._save_config()
            self.themeModeChanged.emit()
            self.settingsChanged.emit()

    themeMode = Property(str, _get_theme, _set_theme, notify=themeModeChanged)

    def _get_palette(self) -> str:
        p = getattr(self._cfg, "palette", "cherenkov")
        return p if p in PALETTE_IDS else "cherenkov"

    @Slot(str)
    def setPalette(self, pid: str) -> None:
        """配色を替える（遊び要素。文字の読みやすさは配色ごとに確かめてある）。"""
        if pid in PALETTE_IDS and pid != self._get_palette():
            self._cfg.palette = pid
            self._save_config()
            self.paletteChanged.emit()

    @Slot()
    def nextPalette(self) -> None:
        i = PALETTE_IDS.index(self._get_palette())
        self.setPalette(PALETTE_IDS[(i + 1) % len(PALETTE_IDS)])
        p = PALETTES[(i + 1) % len(PALETTES)]
        self._notify(i18n.t("commands.view.palette", name=palette_name(p["id"])), "info")

    palette = Property(str, _get_palette, notify=paletteChanged)
    palettes = Property("QVariantList", lambda s: palette_list(), constant=True)
    # i の札の「おすすめ度の基準」（S〜F の意味と基準）
    gradeCriteria = Property("QVariantList", lambda s: [{"grade": g, "name": grade_label(g), "text": t} for g, t in grade_criteria()],
                             constant=True)

    def _get_workers(self) -> int:
        return self._cfg.workers

    def _set_workers(self, v: int) -> None:
        try:
            n = max(1, int(v))
        except (TypeError, ValueError):
            return
        if n != self._cfg.workers:
            self._cfg.workers = n
            self._save_config()
            self.workersChanged.emit()
            self._refresh()          # おまかせの本数の上限が変わる（部品棚・インスペクターの並列数）

    workers = Property(int, _get_workers, _set_workers, notify=workersChanged)

    def _settings(self) -> dict:
        c = self._cfg
        vals = {"srim_dir": c.srim_dir or str(default_srim_dir() or ""), "work_dir": c.work_dir, "out_dir": c.out_dir, "theme": c.theme,
                "ed_policy": c.ed_policy}
        out = {k: {"value": v, "problems": self._setting_problems(k, v, current=True)} for k, v in vals.items()}
        out["no_draw"] = {"value": bool(c.no_draw), "problems": []}
        out["motion"] = {"value": c.motion, "problems": []}
        pw = getattr(c, "power_warn_W_cm2", None)
        out["power_warn"] = {"value": "" if pw is None else f"{pw:g}", "problems": []}
        out["language"] = {"value": i18n.usable(c.language) or i18n.current(), "problems": []}
        return out

    settings = Property("QVariant", lambda s: s._settings(), notify=settingsChanged)

    def _no_draw_state(self) -> tuple[str, dict | None]:
        return nodraw.state(self._cfg.no_draw, resolve_srim_dir(self._cfg), config_dir() / nodraw.CHECK_FILE)

    def _no_draw(self) -> dict:
        """設定画面とステータスバー用：描画の停止の状態と 1 行の説明。"""
        st, v = self._no_draw_state()
        text = {
            "off": "",
            "unavailable": i18n.t("settings.no_draw.unavailable"),
            "unchecked": i18n.t("settings.no_draw.unchecked"),
            "ok": i18n.t("settings.no_draw.ok_date", date=v.get('checked_at', '')[:10]) if v else i18n.t("settings.no_draw.ok"),
            "failed": i18n.t("settings.no_draw.failed_reason", reason=v.get('reason')) if v and v.get("reason") else i18n.t("settings.no_draw.failed"),
        }[st]
        return {"state": st, "text": text}

    noDraw = Property("QVariant", lambda s: s._no_draw(), notify=noDrawChanged)

    # ---- 通知・保存 ----

    def _notify(self, text: str, tone: str = "info", action: str = "", anchor: str = "") -> None:
        if action and action not in NOTICE_ACTIONS:
            raise ValueError(f"unknown notice action: {action!r}")
        self._notice = {"text": text, "tone": tone, "action": action,
                        "actionLabel": i18n.t(NOTICE_ACTIONS[action]) if action else "", "anchor": anchor}
        self.noticeChanged.emit()

    @Slot()
    def runNoticeAction(self) -> None:
        """知らせのボタンを押したとき。フォルダはアプリ自身が知らせに付けた場所（保存の窓で選んだ所）なので、出力先の外でも開く。"""
        n = self._notice or {}
        a = n.get("action", "")
        if a == "undo":
            self.undo()
        elif a == "open_result":
            self.openLatestResult()
        elif a == "open_folder":
            folder = n.get("anchor", "")
            if not folder or not os.path.isdir(folder):
                self._notify(i18n.t("backend.folder.moved"), "danger")
                return
            try:
                _open_path(folder)
            except OSError as e:
                self._notify(i18n.t("backend.folder.open_failed", reason=e.strerror or e), "danger")
        elif a == "practice_reset":
            if (reason := self.busy_reason()):        # resetPractice は走っている計算を止めるので、計算中は断る
                self._notify(reason, "info")
            elif (reason := self._tour.resetPractice()):
                self._notify(reason, "danger")

    def _notify_ok(self, text: str, tone: str = "info", action: str = "", anchor: str = "") -> None:
        """成功の知らせ。直前の保存が失敗していたら、その危険の知らせを残す。"""
        if not self._save_failed:
            self._notify(text, tone, action, anchor)

    def _save(self) -> bool:
        try:
            self.ws.save()
            return True
        except OSError as e:
            self._save_failed = True
            self._notify(i18n.t("backend.save.failed", reason=e.strerror or e.__class__.__name__), "danger")
            return False

    def _cmd_language(self) -> str:
        self.settingsRequested.emit()
        self.settingsScrollRequested.emit("settings.language")
        return ""

    def _save_config(self) -> None:
        try:
            # 練習中は出力先を練習用に向けているので、保存するのは本人の出力先（練習の場所を設定に残さない）
            save_config(self._cfg if self._practice is None else replace(self._cfg, out_dir=self._practice["out_dir"]))
        except OSError as e:
            self._notify(i18n.t("backend.config.save_failed", reason=e.strerror or e.__class__.__name__), "danger")

    # ---- チュートリアルの練習用の作業（docs/design/tutorial.md §3.5） ----

    def practice_active(self) -> bool:
        return self._practice is not None

    def busy_reason(self) -> str:
        if self._run.state != "idle" or self._degraders.busy() or self._seq._queue is not None:
            return i18n.t("backend.practice.busy")
        return ""

    def enter_practice(self, ws, out_dir: str) -> str:
        """練習用の作業に切り替える。本人の作業は保存してから預かる（練習の間は読みも書きもしない）。"""
        if self._practice is not None:
            return ""
        if (reason := self.busy_reason()):
            return reason
        if not self._save():
            return i18n.t("settings.restart.save_failed")
        self._practice = {"ws": self.ws, "out_dir": self._cfg.out_dir, "results": self._results,
                          "problems": self._result_problems, "profiles": self._profiles, "undo": self._undo,
                          "sel": self._sel, "anchor": self._anchor, "kind": self._kind, "search": self._search,
                          "narrow_open": self._narrow_open}
        results, problems = scan_results([Path(out_dir), *map(Path, ws.result_dirs)], self._atomdata)
        kind = STEP_KIND[ws.ui.get("step", 0) if isinstance(ws.ui.get("step"), int) and 0 <= ws.ui["step"] <= 3 else 0]
        self._swap_in(ws, out_dir, {r.id: r for r in results}, problems, ProfileCache(), UndoStack(),
                      {k: [] for k in KINDS}, {k: None for k in KINDS}, kind, {k: "" for k in KINDS}, {})
        return ""

    def leave_practice(self) -> None:
        """本人の作業に戻す。練習中に始めた見積もり・計算は止める。"""
        if self._practice is None:
            return
        self._seq.shutdown()
        self._degraders.shutdown()
        self._run.shutdown()
        self._seq._queue, self._seq._waiting, self._seq._pending_start = None, [], False
        self._save()
        p, self._practice = self._practice, None
        self._swap_in(p["ws"], p["out_dir"], p["results"], p["problems"], p["profiles"], p["undo"], p["sel"],
                      p["anchor"], p["kind"], p["search"], p["narrow_open"])

    def _swap_in(self, ws, out_dir, results, problems, profiles, undo, sel, anchor, kind, search, narrow_open) -> None:
        self._end_pick()
        self.ws = ws
        self._cfg.out_dir = out_dir
        self._results, self._result_problems, self._profiles, self._undo = results, problems, profiles, undo
        self._sel, self._anchor, self._search, self._narrow_open = sel, anchor, search, narrow_open
        self._focus, self._focus_field, self._insp_peek = [], "", False
        self._layer_errors = {}
        self._run._previews.clear()
        self._degraders._checks = {}
        self._seq._ensure_tab()
        self._kind = kind
        self._prune_selection()
        self._focus = self._default_focus()
        self._inspector = self._build_inspector()
        self._refresh()
        self.practiceChanged.emit()
        self.tipsChanged.emit()
        self.currentKindChanged.emit()
        self.shellChanged.emit()
        self.flowIonsChanged.emit()
        self.resultsRefreshed.emit()
        self._run.previewsChanged.emit()
        self._run.changed.emit()
        self._degraders.checksChanged.emit()
        self._degraders.changed.emit()
        self._seq.changed.emit()
        self.libraryChanged.emit()

    @Slot(str, result="QVariantList")
    def referencesOf(self, rid: str) -> list:
        """結果の引用リスト（references.txt）の行。無ければ空（「引用リストを書き出す」で作れる）。"""
        r = self._results.get(str(rid))
        if r is None:
            return []
        try:
            text = (Path(r.path) / "references.txt").read_text(encoding="utf-8", errors="replace")
        except OSError:
            return []
        out: list[str] = []
        for ln in text.splitlines():
            if re.match(r"^\[\d+\]", ln):
                out.append(ln.strip())
            elif out and ln.startswith((" ", "\t")) and ln.strip():
                out[-1] += "\n" + ln.strip()
        return out

    # ---- SRIM・原子データ ----

    def _refresh_srim(self) -> None:
        p = resolve_srim_dir(self._cfg)
        if p is None:
            ok, text = False, coded("calc.err.srim_not_set")
        else:
            problems = check_srim_dir(p)
            ok, text = (not problems), (f"SRIM-2013: {p}" if not problems else problems[0])
        self._srim_ok, self._srim_text = ok, text
        self.srimChanged.emit()

    def _try_load_atomdata(self) -> dict | None:
        p = resolve_srim_dir(self._cfg)
        if p is None or not self._srim_ok:
            return None
        try:
            return load_atomdata(p / "Data" / "ATOMDATA")
        except (OSError, ValueError):
            return None

    def _param_db(self):
        if self._params is None:
            self._params = load_params(atomdata=self._atomdata)
        return self._params

    def _speeds(self) -> dict:
        """試走で測った速さ（Runner が speeds.json に保存したもの）。"""
        import json
        p = nodraw.speeds_file(config_dir() / "speeds.json",          # 描画を止めるときの速さは別のファイル
                               nodraw.expected_active(self._cfg.no_draw, resolve_srim_dir(self._cfg),
                                                      config_dir() / nodraw.CHECK_FILE))
        try:
            mtime = (str(p), p.stat().st_mtime)
        except OSError:
            return {}
        if self._speeds_cache and self._speeds_cache[0] == mtime:
            return self._speeds_cache[1]
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            data = {k: v for k, v in data.items() if _valid_speed(v)} if isinstance(data, dict) else {}
        except (OSError, ValueError):
            data = {}
        self._speeds_cache = (mtime, data)
        return data

    # ---- 一覧の行 ----

    def _state_code(self, c: CalcObj) -> str:
        if c.state == "draft" and hasattr(self, "_degraders") and self._degraders.is_degrader_calc(c):
            return "degrader"         # 試し撃ちはしない（種類ごとのジョブをまとめて走らせる）
        try:
            return state_code(c, self._speeds(), self.ws, self._atomdata)
        except Exception:  # noqa: BLE001  壊れた参照があっても一覧は出す
            return "not_estimated"

    def _state_label(self, c: CalcObj) -> str:
        return i18n.t(f"calc.state.{self._state_code(c)}")

    @staticmethod
    def _elements(m: Material) -> list[str]:
        return [a.symbol for a in m.atoms]

    def _rows(self, kind: str) -> list[dict]:
        ws, rows = self.ws, []
        if kind == "material":
            for m in ws.materials.values():
                pickable = len(m.layers) == 1 and bool(m.layers[0].material.atoms)   # 層に入れられる（1 層で組成あり）
                if self._pick is not None and (not pickable or m.id == self._pick["mid"]):
                    continue
                els = list(dict.fromkeys(s for ly in m.layers for s in self._elements(ly.material)))
                dens = m.layers[0].material.density if m.layers else 0
                total = sum(ly.width_um for ly in m.layers)
                shown = ', '.join(els[:MAX_SUB_ELEMENTS])
                if len(els) > MAX_SUB_ELEMENTS:
                    shown = i18n.t("shell.row.elements_more", shown=shown, n=len(els) - MAX_SUB_ELEMENTS)
                sub = f"{shown}  ·  {dens:g} g/cm³" if els else i18n.t("shell.row.no_elements")
                is_formula = any(ly.material.formula == m.name for ly in m.layers)   # 「F82H」のような鋼種名は化学式ではない
                rows.append({"id": m.id, "kind": kind, "title": m.name, "name": m.name, "used_at": m.used_at,
                             "subtitle": sub, "trailing": f"{total:g}", "trailingUnit": "µm", "titleIsFormula": is_formula,
                             "pickable": pickable, "thumb": {"layers": stack_layers(m)},
                             "detail": (i18n.tn("shell.row.layers_thick", len(m.layers), total=f"{total:g}") if len(m.layers) > 1 else f"{dens:g} g/cm³"),
                             "_fields": [m.name, *[ly.material.formula for ly in m.layers], *els]})
        elif kind == "beam":
            for b in ws.beams.values():
                title = f"{energy_text(b.energy_keV)} {b.ion}"
                mass = f"{b.mass:g} amu" if b.mass is not None else i18n.t("shell.row.default_mass")
                rows.append({"id": b.id, "kind": kind, "title": title, "name": title, "used_at": b.used_at,
                             "energy_keV": b.energy_keV, "subtitle": i18n.t("shell.row.beam_sub", angle=f"{b.angle_deg:g}", mass=mass),
                             "detail": (i18n.t("shell.row.angle_degrader", angle=f"{b.angle_deg:g}", name=self.ws.degraders[b.degrader_id].name)
                                        if b.degrader_id in self.ws.degraders else i18n.t("shell.row.angle", angle=f"{b.angle_deg:g}")),
                             "thumb": {"stop": max(0.15, min(0.9, 0.25 + 0.12 * math.log10(max(1.0, b.energy_keV) / 100)))},
                             "_fields": [title, b.ion, energy_text(b.energy_keV)]})
        elif kind == "calc":
            seq = self._seq.current() if hasattr(self, "_seq") else None
            for c in ws.calcs.values():
                if seq is not None and c.id not in seq:   # 部品棚はいまのタブのバッチだけ
                    continue
                m, b = ws.materials.get(c.material_id), ws.beams.get(c.beam_id)
                title = calc_title(m, b) if m and b else i18n.t("shell.row.calc_missing")
                code = self._state_code(c)
                state = i18n.t(f"calc.state.{code}")
                dt = c.created_at
                mode = mode_label(c.calc)
                fields = [title, state, *(date_fields(datetime.fromisoformat(dt)) if dt else [])]
                rows.append({"id": c.id, "kind": kind, "title": title, "name": title, "created_at": dt,
                             "state": state, "stateCode": code, "material": m.name if m else "", "subtitle": i18n.tn("shell.row.ions_mode", c.n_ions, count=f"{c.n_ions:,}", mode=mode),
                             "trailing": state, "subtrailing": render(c.error), "subtrailingAccent": c.state == "failed",
                             "thumb": {"layers": stack_layers(m) if m else [], "lanes": (cc := self._conc_shown(c))[0]},
                             "detail": i18n.tn("shell.row.unplaced_ions_conc" if seq is not None and c.id in seq.unplaced else "shell.row.ions_conc",
                                                 c.n_ions, count=f"{c.n_ions:,}", conc=cc[1]),
                             "_fields": fields})
        else:
            hidden = set(ws.hidden_results)
            for r in self._results.values():
                if r.id in hidden:
                    continue
                mant, exp = sci_parts(r.summary.get("total_vac_per_ion"))
                mats = "/".join(ly.name for ly in r.inp.layers)
                rows.append({"id": r.id, "kind": kind, "title": r.title, "name": r.title, "created_at": r.created_at,
                             "material": mats, "subtitle": i18n.tn("shell.row.ions_mode", r.n_ions, count=f"{r.n_ions:,}",
                                                    mode=mode_label(r.inp.calc)),
                             "trailing": mant,
                             "trailingUnit": exp, "subtrailing": i18n.t("shell.row.peak", value=f"{r.summary.get('peak_damage_um', 0):.2f}"),
                             "_fields": [r.title, mats, r.inp.beam.symbol, *date_fields(datetime.fromisoformat(r.created_at))]})
        q = self._search[kind]
        if q.strip():
            rows = [r for r in rows if matches(r["_fields"], q)]
        out = sort_rows(kind, rows, self._sort[kind])
        sel = set(self._sel[kind])
        for r in out:
            r["selected"] = r["id"] in sel
        return out

    def _rebuild_rows(self) -> None:
        for k in KINDS:
            self._models[k].set_rows(self._rows(k))
        self.resultsInfoChanged.emit()

    def _refresh(self) -> None:
        if hasattr(self, "_seq"):
            self._seq.reconcile()
        self._rebuild_rows()
        self._sync_selection()
        self.undoStateChanged.emit()
        self.settingsChanged.emit()

    # ---- 選択 ----

    def _exists(self, kind: str, id_: str) -> bool:
        if kind == "result":
            return id_ in self._results and id_ not in self.ws.hidden_results
        return id_ in getattr(self.ws, {"material": "materials", "beam": "beams", "calc": "calcs"}[kind])

    def _prune_selection(self) -> None:
        for k in KINDS:
            self._sel[k] = [i for i in self._sel[k] if self._exists(k, i)]
            if self._anchor[k] not in self._sel[k]:
                self._anchor[k] = self._sel[k][-1] if self._sel[k] else None

    def _default_focus(self) -> list:
        sel = self._sel[self._kind]
        if len(sel) == 1:
            return [self._kind, sel[0]]
        return [self._kind] if sel else []

    def _sync_selection(self) -> None:
        self._prune_selection()
        for k in KINDS:
            self._models[k].set_selection(self._sel[k])
        if not self._focus_valid():
            self._focus = self._default_focus()
            self._focus_field = ""
            self._insp_peek = False
        self._inspector = self._build_inspector()
        self._analysis.sync()
        self._compare.sync()
        self.selectionChanged.emit()
        self.focusPathChanged.emit()
        self.inspectorChanged.emit()

    def _focus_valid(self) -> bool:
        f, sel = self._focus, self._sel[self._kind]
        if f == self._default_focus():
            return True
        if len(f) < 3 or self._kind != "material" or f[0] != "material" or sel != [f[1]]:
            return False
        m = self.ws.materials.get(f[1])
        if m is None or not isinstance(f[2], int) or not 0 <= f[2] < len(m.layers):
            return False
        return len(f) == 3 or (len(f) == 4 and f[3] in self._elements(m.layers[f[2]].material))

    def _remember(self, kind: str, id_: str) -> None:
        ws = self.ws
        ws.recent = [r for r in ws.recent if r != [kind, id_]]
        ws.recent.insert(0, [kind, id_])
        del ws.recent[20:]

    def _set_selection(self, kind: str, ids: list[str], anchor: str | None = None, remember: bool = True) -> None:
        switched = kind != self._kind
        if switched or (kind == "material" and self._pick and list(ids) != [self._pick["mid"]]):
            self._end_pick()
        self._kind = kind
        self._sel[kind] = list(ids)
        self._anchor[kind] = anchor if anchor is not None else (ids[-1] if ids else None)
        self._focus = self._default_focus()
        self._focus_field = ""
        self._insp_peek = False
        if remember:
            for i in ids[-1:]:
                self._remember(kind, i)
        if switched:    # 種類の画面が読み込まれる前に、その種類のインスペクターにしておく
            self._inspector = self._build_inspector()
            self._sync_shell_to_kind()
            self.currentKindChanged.emit()
        self._sync_selection()

    @Slot(str, str, str)
    def select(self, kind: str, id: str, mode: str) -> None:
        if kind not in KINDS:
            return
        order = self._models[kind].ids()
        cur = list(self._sel[kind])
        anchor = self._anchor[kind]
        if mode == "all":
            new = list(order)
        elif mode == "toggle" and id in order:
            new = [i for i in cur if i != id] if id in cur else cur + [id]
            anchor = id if id not in cur else anchor
        elif mode == "range" and anchor in order and id in order:
            lo, hi = sorted((order.index(anchor), order.index(id)))
            new = order[lo:hi + 1]
        elif id in order or (mode == "single" and self._exists(kind, id)):   # 一覧に出ていない物（別のタブ・履歴のバッチ）も名指しなら選べる
            new, anchor = [id], id
        else:
            new = cur
        self._set_selection(kind, new, anchor=anchor if anchor in new else (new[-1] if new else None),
                            remember=mode == "single" and bool(new))

    @Slot(str, str)
    def setSearch(self, kind: str, text: str) -> None:
        if kind in KINDS:
            self._search[kind] = str(text)
            self._models[kind].set_rows(self._rows(kind))

    @Slot(str, str)
    def setSort(self, kind: str, key: str) -> None:
        if kind in KINDS:
            self._sort[kind] = str(key)
            self._models[kind].set_rows(self._rows(kind))

    @Slot("QVariantList")
    def setFocusPath(self, path: list) -> None:
        self._apply_focus(path, "")

    def _apply_focus(self, path: list, field: str) -> None:
        if hasattr(path, "toVariant"):
            path = path.toVariant()
        p = [int(x) if i == 2 and isinstance(x, (int, float)) and not isinstance(x, bool) else x
             for i, x in enumerate(path)]
        if not p or p[0] not in KINDS:
            return
        if len(p) >= 2:
            if not self._exists(p[0], str(p[1])):
                return
            if self._sel[p[0]] != [p[1]] or self._kind != p[0]:
                self._set_selection(p[0], [str(p[1])])
        elif p[0] != self._kind:
            self._kind = p[0]
            self._prune_selection()
            self._inspector = self._build_inspector()   # 画面が読み込まれる前に、その種類のインスペクターにしておく
            self._sync_shell_to_kind()
            self.currentKindChanged.emit()
        old, self._focus = self._focus, p
        if not self._focus_valid():
            self._focus = old
            return
        if p == old and field == self._focus_field:
            return
        self._focus_field = str(field or "")
        self._inspector = self._build_inspector()
        self._analysis.sync()
        self._compare.sync()
        self.focusPathChanged.emit()
        self.inspectorChanged.emit()
        # 層・元素（材料より深いところ）か、文献の候補がある欄を押したら、閉じていても開く
        # 狭い窓（重ねて出す）では、候補のある欄だけで開く（厚さ・化学式・層の帯で編集中の中央を覆わない）
        self._set_peek(self._focus_field in PEEK_FIELDS or (not self._narrow and p[0] == "material" and len(p) >= 3))

    # ---- インスペクター ----

    def _label_tier(self, tier: str) -> str:
        if tier == "element":
            return i18n.t("material.tier.element")
        if tier == "family":
            return i18n.t("material.tier.family_none") if self._cfg.ed_policy == "element_only" else i18n.t("material.tier.family")
        if tier == "material":
            return i18n.t("material.tier.material")
        if tier == "srim_usage":
            return i18n.t("material.tier.srim_usage")
        if tier == "trace_host":
            return i18n.t("material.tier.trace_host")
        return i18n.t("material.tier.none")

    def _recs(self, m: Material) -> dict:
        comp = {a.symbol: a.stoich for a in m.atoms}
        if not comp:
            return {}
        return {r.element: r for r in recommend(comp, self._records, self._sources, self._cfg.ed_policy,
                                                 self._usages, self._cfg.srim_usage_tol_at_pct,
                                                 self._cfg.ed_trace_max_at_pct)}

    def _layer_info(self, mid: str, i: int, ly: LayerSpec) -> dict:
        m = ly.material
        recs = self._recs(m)
        atoms = []
        for a in m.atoms:
            rec = recs.get(a.symbol)
            has = rec is not None and rec.record is not None
            is_rec = has and rec.record.value_eV == a.e_d
            if is_rec:
                label = self._label_tier(rec.tier)
            elif not has:
                label = i18n.t("material.tier.none")
            else:
                label = manual_label() if a.ed_source and is_manual(a.ed_source) else i18n.t("material.tier.chosen")
            atoms.append({"symbol": a.symbol, "stoich": a.stoich, "e_d": a.e_d, "lattice": a.lattice,
                          "surface": a.surface, "source": source_display(a.ed_source), "tierLabel": label,
                          "latticeSource": source_display(a.lattice_source), "surfaceSource": source_display(a.surface_source),
                          "latticeDefault": self._binding_default_info(a, "lattice"),
                          "surfaceDefault": self._binding_default_info(a, "surface"),
                          "reason": rec.reason if rec else "", "recommended": bool(is_rec)})
        for a, w, x in zip(atoms, weight_percent([a.stoich for a in m.atoms], [a.mass for a in m.atoms]),
                           atomic_percent([a.stoich for a in m.atoms])):
            a["wt"], a["atpct"] = w, x
        comp = {a.symbol: a.stoich for a in m.atoms}
        mant, exp = sci_parts(atomic_density(m.density, m.atoms)) if m.atoms else ("—", "")
        return {"formula": m.formula, "name": m.name, "density": m.density, "widthUm": ly.width_um,
                "densitySource": source_display(m.density_source), "classLabel": classify(comp).label if comp else "",
                "nAtoms": {"m": mant, "e": exp}, "error": self._layer_errors.get((mid, i), ""), "atoms": atoms}

    def _srim_default_binding(self, symbol: str, attr: str):
        """SRIM の既定の lattice・surface の (値, その記録, 出典の文字列)。元素の記録（method srim_default）があればそれ、
        無ければ lattice は 3 eV、surface は SRIM の原子データの昇華熱（材料を作るときに入れる値と同じ）。"""
        precs, psrc = self._param_db()
        rec = next((r for r in precs if r.param == "e_" + attr and r.element == symbol and r.method == "srim_default"), None)
        if rec is not None:
            return rec.value, rec, cite_param(rec, psrc)
        if attr == "lattice":
            return DEFAULT_LATTICE, None, ""
        el = self._atomdata.get(symbol) if self._atomdata else None
        return (el.heat_subl if el is not None and el.heat_subl else DEFAULT_SURFACE), None, ""

    def _binding_default_info(self, a, attr: str) -> dict:
        """いまの lattice・surface が SRIM の既定値なら、その ⓘ の札の中身（違えば空）。出典の文字列は変えない
        （引用リスト・方法の文はいままでどおり）。手で入れた値でも、既定と同じ値なら既定値と書く。"""
        value, rec, label = self._srim_default_binding(a.symbol, attr)
        src = (getattr(a, attr + "_source") or "").strip()
        if abs(float(getattr(a, attr)) - float(value)) > 1e-9 or (src and not same_cited(src, label)):
            return {}
        psrc = self._param_db()[1]
        return srim_default_binding_info(attr, a.symbol, float(value), rec.locator if rec else "",
                                         psrc.get(rec.source_id if rec else "ziegler2010"))

    def _used_by(self, mid: str) -> list[dict]:
        return [{"id": c.id, "title": self._calc_title(c), "stateLabel": self._state_label(c)}
                for c in self.ws.calcs.values() if c.material_id == mid]

    def _calc_title(self, c: CalcObj) -> str:
        m, b = self.ws.materials.get(c.material_id), self.ws.beams.get(c.beam_id)
        return calc_title(m, b) if m and b else i18n.t("shell.row.calc_missing")

    def _material_inspector(self, ids: list[str]) -> dict:
        ms = [self.ws.materials[i] for i in ids]
        if len(ms) > 1:
            return {"kind": "material", "ids": ids, "name": _mix([m.name for m in ms]),
                    "note": _mix([m.note for m in ms]),
                    "totalUm": _mix([sum(ly.width_um for ly in m.layers) for m in ms]),
                    "usedBy": [u for i in ids for u in self._used_by(i)]}
        m = ms[0]
        layers = [self._layer_info(m.id, i, ly) for i, ly in enumerate(m.layers)]
        first = next((ly for ly in layers if ly["atoms"]), None)
        cls = layers[0]["classLabel"] if len(layers) == 1 else (i18n.t("material.class_multi") if first else "")
        info = {"kind": "material", "id": m.id, "ids": [m.id], "name": m.name, "note": m.note, "classLabel": cls,
                "totalUm": sum(ly.width_um for ly in m.layers),
                "nAtoms": first["nAtoms"] if first else {"m": "—", "e": ""}, "layers": layers,
                "usedBy": self._used_by(m.id)}
        info["focus"] = self._focus_info()
        info["breadcrumb"] = self._breadcrumb(m)
        return info

    def _focus_info(self) -> dict:
        f = self._focus
        return {"layer": f[2] if len(f) >= 3 else None, "symbol": f[3] if len(f) >= 4 else None}

    def _breadcrumb(self, m: MaterialObj) -> list[dict]:
        f, out = self._focus, [{"label": m.name, "path": ["material", m.id]}]
        if len(f) >= 3:
            out.append({"label": i18n.t("material.breadcrumb.layer", layer=f[2] + 1), "path": ["material", m.id, f[2]]})
        if len(f) >= 4:
            out.append({"label": f[3], "path": list(f)})
        label = i18n.t(FIELD_LABEL_KEYS[self._focus_field]) if self._focus_field in FIELD_LABEL_KEYS else FIELD_LABELS.get(self._focus_field)
        if label and len(f) >= 3:
            out.append({"label": label, "path": list(f), "field": self._focus_field})
        return out

    def _wheel_of(self, b) -> list:
        """模式図に描くホイール：スロットの並びの種類（open／foil／shield／""）。割合で定義したときは割合を 36 個に配る。"""
        d = self.ws.degraders.get(b.degrader_id) if b.degrader_id else None
        if d is None:
            return []
        if d.mode == "slots":
            return [d.entries[v].kind if v is not None and v < len(d.entries) else "" for v in d.slot_map]
        tot = sum(max(0.0, e.percent) for e in d.entries)
        if tot <= 0:
            return []
        out = []
        for e in d.entries:
            out += [e.kind] * round(36 * max(0.0, e.percent) / tot)
        return out

    def _beam_inspector(self, ids: list[str]) -> dict:
        bs = [self.ws.beams[i] for i in ids]

        def f(get):
            vals = [get(b) for b in bs]
            return _mix(vals) if len(bs) > 1 else vals[0]
        dflt = self._atomdata.get(bs[0].ion) if len(bs) == 1 and self._atomdata else None
        return {"kind": "beam", "ids": ids, "ion": f(lambda b: b.ion), "mass": f(lambda b: b.mass),
                "massSource": f(lambda b: b.mass_source or ""), "massDefault": dflt.mai_mass if dflt else None,
                "energyKeV": f(lambda b: b.energy_keV), "energyText": f(lambda b: energy_text(b.energy_keV)),
                "angle": f(lambda b: b.angle_deg), "charge": f(lambda b: b.charge),
                "degraderId": f(lambda b: b.degrader_id if b.degrader_id in self.ws.degraders else "")}

    def _conc_shown(self, c: CalcObj) -> tuple[int, str]:
        """部品棚の小さな絵の列の数と「並列数 …」の文（3 計算の分割の図と同じ本数）。"""
        ci = self._run.conc_of(c)
        if ci["basis"] == "nosplit":
            return 1, i18n.t("calc.conc_shown.nosplit")
        if ci["basis"] == "unmeasured":
            return 1, i18n.t("calc.conc_shown.unmeasured")
        return ci["conc"], i18n.t("calc.conc_shown.auto" if ci["auto"] else "calc.conc_shown.manual", n=ci["conc"])

    @staticmethod
    def _lock_reason(c: CalcObj) -> str:
        if c.state in EDITABLE_STATES:
            return ""
        if c.state == "done":
            return i18n.t("calc.err.locked_done")
        return i18n.t("calc.err.locked_running")

    def _calc_inspector(self, ids: list[str]) -> dict:
        cs = [self.ws.calcs[i] for i in ids]

        def f(get):
            vals = [get(c) for c in cs]
            return _mix(vals) if len(cs) > 1 else vals[0]

        def name_of(c, coll):
            o = getattr(self.ws, coll).get(c.material_id if coll == "materials" else c.beam_id)
            return (o.name if coll == "materials" else f"{energy_text(o.energy_keV)} {o.ion}") if o else ""
        locks = [self._lock_reason(c) for c in cs]
        codes = {c.id: self._state_code(c) for c in cs}   # 行ごとに 1 回だけ判定
        info = {"kind": "calc", "ids": ids, "title": f(self._calc_title),
                "material": f(lambda c: name_of(c, "materials")), "beam": f(lambda c: name_of(c, "beams")),
                "materialId": f(lambda c: c.material_id), "beamId": f(lambda c: c.beam_id),
                "n_ions": f(lambda c: c.n_ions), "calc": f(lambda c: c.calc), "split": f(lambda c: c.split),
                # 並列数：走らせる本数（分割の図・実行と同じ。おまかせならすすめた本数）。threadsSet は保存した値（0 ＝ おまかせ）
                "threads": f(lambda c: self._run.conc_of(c)["conc"]), "threadsSet": f(lambda c: c.threads),
                "concAuto": f(lambda c: not c.threads),
                "disk": f(lambda c: list(c.disk)),
                "disk_names": ["Ranges", "Backscatt", "Transmit", "Sputtered", "Collisions", "EXYZ"],
                "stateLabel": f(lambda c: i18n.t(f"calc.state.{codes[c.id]}")), "stateCode": f(lambda c: codes[c.id]), "editable": not any(locks),
                "lockReason": next((x for x in locks if x), "")}
        c0 = cs[-1]
        parent = self.ws.calcs.get(c0.parent_id) if c0.parent_id else None
        info["origin"] = {"id": parent.id if parent else "", "label": c0.origin_label}
        today = datetime.now().date()

        def row(c: CalcObj) -> dict:
            made = _parse_dt(c.created_at)
            code = self._state_code(c)
            rdir = os.path.normcase(str(Path(c.result_dir).absolute())) if c.result_dir else ""
            return {"id": c.id, "title": self._calc_title(c), "n_ions": c.n_ions, "calc": c.calc,
                    "mode": mode_label(c.calc), "split": c.split, "state": c.state,
                    "stateLabel": i18n.t(f"calc.state.{code}"), "stateCode": code,
                    "estimated": code == "estimated", "past": made is not None and made.date() < today,
                    "resultId": rdir if rdir in self._results else "",
                    "degrader": self._degraders.is_degrader_calc(c),
                    "wheel": self._wheel_of(self.ws.beams[c.beam_id]) if c.beam_id in self.ws.beams else []}
        info["rows"] = [row(c) for c in cs]
        return info

    def _result_inspector(self, rid: str) -> dict:
        r = self._results[rid]
        seen, ed = set(), []
        for ly in r.inp.layers:
            for a in ly.atoms:
                key = (a.symbol, a.e_d, canonical(modern_label(a.ed_source)))
                if key not in seen:
                    seen.add(key)
                    ed.append({"symbol": a.symbol, "e_d": a.e_d, "source": source_display(a.ed_source)})
        return {"kind": "result", "id": r.id, "title": r.title, "created": r.created_at, "n_ions": r.n_ions,
                "summary": dict(r.summary), "folder": str(r.path), "methods": r.methods, "ed": ed,
                "details": self._result_details(r),
                "beamText": f"{energy_text(r.inp.beam.energy_keV)} {r.inp.beam.symbol}",
                "calcLabel": mode_label(r.inp.calc)}

    @staticmethod
    def _result_details(r) -> dict:
        """乱数の種と版（recipe.json にあるものだけ。旧形式の結果には無いので「—」）。"""
        out = {"seeds": [], "seedText": "—", "srim": "—", "studio": "—"}
        try:
            rec = json.loads((Path(r.path) / "recipe.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return out
        if not isinstance(rec, dict):
            return out
        seeds = [c["seed"] for c in rec.get("chunks") or [] if isinstance(c, dict) and isinstance(c.get("seed"), int)]
        if seeds:
            out["seeds"] = seeds
            out["seedText"] = i18n.tn("analysis.info.seed_text", len(seeds), seeds=i18n.t("analysis.info.seed_sep").join(map(str, seeds)))
        ver = rec.get("versions") if isinstance(rec.get("versions"), dict) else {}
        out["srim"] = str(ver.get("SRIM") or "—")
        out["studio"] = str(ver.get("srim-studio") or ver.get("srim_studio") or "—")
        return out

    def _build_inspector(self) -> dict:
        kind, sel = self._kind, [i for i in self._sel[self._kind] if self._exists(self._kind, i)]
        if not sel:
            return {}
        if kind == "material":
            return self._material_inspector(sel)
        if kind == "beam":
            return self._beam_inspector(sel)
        if kind == "calc":
            return self._calc_inspector(sel)
        return self._result_inspector(sel[-1])

    # ---- 変更の共通処理（1 回 = 1 つの元に戻す）----

    def _after_history(self) -> None:
        self._layer_errors.clear()
        self._save()
        self._refresh()

    def _commit(self, text: str, keys: list[tuple[str, str]], fn):
        """fn() を実行し、keys と新しくできた物の前後を 1 つの元に戻す単位にする。fn は検査を済ませてから呼ぶ。"""
        ws = self.ws
        self._save_failed = False
        bags = {"material": "materials", "beam": "beams", "calc": "calcs"}
        ids0 = {k: set(getattr(ws, b)) for k, b in bags.items()}
        before = {k: ws.get_raw(*k) for k in keys}
        out = fn()
        for k, b in bags.items():
            for i in set(getattr(ws, b)) - ids0[k]:
                before.setdefault((k, i), None)
        changes = [(k, i, before[(k, i)], ws.get_raw(k, i)) for (k, i) in before]
        changes = [c for c in changes if c[2] != c[3]]
        if changes:
            self._undo.push(SnapshotCommand(ws, changes, text, self._after_history))
            self._after_history()
        return out

    def _label_for(self, kind: str, id_: str) -> str:
        if kind == "material":
            return self.ws.materials[id_].name
        if kind == "beam":
            b = self.ws.beams[id_]
            return f"{energy_text(b.energy_keV)} {b.ion}"
        return self._calc_title(self.ws.calcs[id_])

    @Slot()
    def undo(self) -> None:
        self._save_failed = False
        self._end_pick()
        text = self._undo.undo()
        if text:
            self._notify_ok(i18n.t("backend.undo.done", text=text))

    @Slot()
    def redo(self) -> None:
        self._save_failed = False
        self._end_pick()
        text = self._undo.redo()
        if text:
            self._notify_ok(i18n.t("backend.redo.done", text=text))

    # ---- 作る・掃引・複製・削除 ----

    @Slot(str, result=str)
    def create(self, kind: str) -> str:
        ws = self.ws
        if kind == "material":
            mid = new_id("m")
            name0 = i18n.t("material.default_name")      # 作った時の言語の名前（そのあとは利用者のデータ）

            def fn():
                ws.materials[mid] = MaterialObj(mid, name0, [LayerSpec(Material(name0, "", 1.0, []), 1.0)],
                                                "", _now_iso())
            self._commit(i18n.t("material.history.create"), [("material", mid)], fn)
        elif kind == "beam":
            mid = new_id("b")
            self._commit(i18n.t("beam.history.create"), [("beam", mid)],
                         lambda: ws.beams.__setitem__(mid, BeamObj(mid, "Si", None, 3000.0, 0.0, _now_iso())))
        elif kind == "calc":
            m = next((i for i in self._sel["material"] if i in ws.materials), next(iter(ws.materials), None))
            b = next((i for i in self._sel["beam"] if i in ws.beams), next(iter(ws.beams), None))
            if m is None or b is None:
                self._notify(i18n.t("calc.err.need_one_each"), "danger")
                return ""
            out = self.createCalcs([m], [b])
            return out[0] if out else ""
        else:
            return ""
        self._search[kind] = ""
        self._set_selection(kind, [mid])
        self._rebuild_rows()
        self._sync_selection()
        self.objectCreated.emit(kind, mid)
        return mid

    # ---- 1 材料の部品棚：材料ライブラリ・マイ材料（app/library_ctl.py の MaterialLibrary 越し） ----

    @Slot(result="QVariantList")
    def libraryCategories(self) -> list:
        return self._matlib.categories()

    @Slot(str, str, str, result="QVariantList")
    def libraryItems(self, source: str, category: str, query: str) -> list:
        """source: "library"（材料ライブラリ）| "mine"（マイ材料）。query が元素記号ちょうどなら、その元素を含むものに絞る。"""
        return self._matlib.items(source, category, query)

    @Slot(str, result=str)
    def useLibraryItem(self, entry_id: str) -> str:
        """ライブラリ・マイ材料の札を押した：その材料をこの作業に写して選ぶ（あとは自由に直せる）。返り値は新しい材料の id。"""
        return self._matlib.use(entry_id)

    @Slot(str, result=str)
    def saveToMyMaterials(self, material_id: str) -> str:
        """この材料をマイ材料に保存（1 層で組成のある材料だけ。同じ名前は置き換える）。"""
        msg = self._matlib.saveToMine(material_id)
        if msg:
            self._notify(msg, "danger")
        return msg

    @Slot("QVariantList", "QVariantList", result="QVariantList")
    def createCalcs(self, material_ids: list, beam_ids: list, n_ions: int = 0) -> list:
        ws = self.ws
        ms, bs = [str(i) for i in material_ids], [str(i) for i in beam_ids]
        if not ms or not bs or any(i not in ws.materials for i in ms) or any(i not in ws.beams for i in bs):
            self._notify(i18n.t("calc.err.pick_both"), "danger")
            return []
        now = _now_iso()
        n = int(n_ions) if int(n_ions or 0) >= 1 else self._flow_ions()     # 既定はビームの画面のイオン数
        pairs = [(m, b) for m in ms for b in bs]
        new_ids = [new_id("c") for _ in pairs]

        def fn():
            for cid, (m, b) in zip(new_ids, pairs):
                ws.calcs[cid] = CalcObj(cid, m, b, n, created_at=now)
            for m in ms:
                ws.materials[m].used_at = now
            for b in bs:
                ws.beams[b].used_at = now
        self._commit(i18n.tn("calc.history.create_n", len(new_ids)), [("material", m) for m in ms] + [("beam", b) for b in bs], fn)
        self._search["calc"] = ""
        self._rebuild_rows()
        self._set_selection("calc", new_ids)
        return new_ids

    @Slot(str, result=str)
    def focusLastLayerThickness(self, calc_id: str) -> str:
        """試し撃ちの「標的を厚くする」：その計算の材料を選び、最後の層の厚さの欄にフォーカスさせる。"""
        c = self.ws.calcs.get(str(calc_id))
        m = self.ws.materials.get(c.material_id) if c else None
        if m is None or not m.layers:
            return i18n.t("material.err.no_material")
        last = len(m.layers) - 1
        self._set_selection("material", [m.id])
        self.currentKind = "material"
        self.setFocusPath(["material", m.id, last])
        self.fieldFocusRequested.emit(f"material.width.{last}")
        return ""

    @Slot(str, "QVariantList", result="QVariantList")
    def duplicate(self, kind: str, ids: list) -> list:
        ws, ids = self.ws, [str(i) for i in ids]
        now, new_ids = datetime.now(), []
        try:
            if kind in ("material", "beam"):
                keys, pre = [], []
                for i in ids:
                    if i in getattr(ws, "materials" if kind == "material" else "beams"):
                        pre.append((i, new_id("m" if kind == "material" else "b")))
                if not pre:
                    return []

                def fn():
                    for src, dst in pre:
                        if kind == "material":
                            d = asdict(ws.materials[src])
                            d["id"], d["name"], d["used_at"] = dst, i18n.t("material.copy_name", name=d["name"]), ""
                        else:
                            d = asdict(ws.beams[src])
                            d["id"], d["used_at"] = dst, ""
                        ws.put_raw(kind, dst, d)
                self._commit(i18n.t("calc.history.duplicate", kind=i18n.t(KIND_LABEL_KEYS[kind]).lower()), [(kind, d) for _, d in pre], fn)
                new_ids = [d for _, d in pre]
                self._set_selection(kind, new_ids)
                return new_ids
            if kind == "calc":
                srcs = [i for i in ids if i in ws.calcs]
                failed: list[str] = []

                def fn():
                    made = []
                    for i in srcs:
                        try:
                            made.append(duplicate_calc(ws, i, now).id)
                        except (TypeError, KeyError, ValueError, AttributeError):
                            failed.append(i)
                    return made
            elif kind == "result":
                rs = [self._results[i] for i in ids if i in self._results]

                def fn():
                    return [duplicate_from_result(ws, r, now, self._atomdata).id for r in rs]
            else:
                return []
            new_ids = self._commit(i18n.t("calc.history.duplicate_calc"), [], fn)
            if kind == "calc" and failed:
                self._notify(i18n.t("calc.notice.duplicate_failed_some"), "danger")
                if not new_ids:
                    return []
        except (TypeError, KeyError, ValueError, AttributeError):
            self._notify(i18n.t("calc.notice.duplicate_failed"), "danger")
            return []
        if not new_ids:
            return []
        self._search["calc"] = ""
        self._rebuild_rows()
        self._set_selection("calc", new_ids)
        label = ws.calcs[new_ids[0]].origin_label
        self._notify_ok(i18n.t("calc.notice.duplicated_from", label=label) if label else i18n.t("calc.notice.duplicated"), "info", "undo")
        self.objectCreated.emit("calc", new_ids[0])      # 複製した計算のイオン数の欄へフォーカス
        return new_ids

    @Slot(str, "QVariantList", result=str)
    def remove(self, kind: str, ids: list) -> str:
        ws, ids = self.ws, [str(i) for i in ids]
        reasons: list[str] = []
        if kind == "material":
            ok = [i for i in ids if i in ws.materials]

            def fn():
                reasons.extend(r for r in (delete_material(ws, i) for i in ok) if r)
        elif kind == "beam":
            ok = [i for i in ids if i in ws.beams]

            def fn():
                reasons.extend(r for r in (delete_beam(ws, i) for i in ok) if r)
        elif kind == "calc":
            ok = [i for i in ids if i in ws.calcs and ws.calcs[i].state != "running"]
            if any(i in ws.calcs and ws.calcs[i].state == "running" for i in ids):
                reasons.append(i18n.t("calc.err.running_delete"))
            fn = lambda: [ws.calcs.pop(i, None) for i in ok]  # noqa: E731
        elif kind == "result":
            ok = [i for i in ids if self._exists("result", i)]
            fn = lambda: ws.hidden_results.extend(ok)  # noqa: E731
        else:
            return ""
        if ok:
            what = self._results[ok[0]].title if kind == "result" else self._label_for(kind, ok[0])
            kind_text = i18n.t(KIND_LABEL_KEYS[kind]).lower()
            text = (i18n.t("calc.history.remove_one", kind=kind_text, what=what) if len(ok) == 1
                    else i18n.tn("calc.history.remove_n", len(ok), kind=kind_text))
            before = {k for k in ok}
            self._commit(text, [(kind, i) for i in ok], fn)
            removed = [i for i in before if not self._exists(kind, i)]
            if removed:
                self._notify_ok(i18n.t("calc.notice.result_hidden") if kind == "result"
                                else i18n.tn("calc.notice.removed", len(removed)), "info", "undo")
        if reasons:
            self._notify(reasons[0], "danger")
            return reasons[0]
        return ""

    # ---- 編集 ----

    @Slot(str, "QVariantList", str, "QVariant", result=str)
    def edit(self, kind: str, ids: list, key: str, value) -> str:
        ids = [str(i) for i in ids]
        if not ids:
            return ""
        try:
            plan = {"material": self._plan_material, "beam": self._plan_beam, "calc": self._plan_calc}[kind](
                ids, key, value)
        except KeyError:
            return i18n.t("material.err.not_editable")
        except _Reject as e:
            return str(e)
        keys, fn, text = plan
        self._commit(text, [(kind, i) for i in keys], fn)
        return ""

    def _objs(self, coll: str, ids: list[str], what: str) -> list:
        bag = getattr(self.ws, coll)
        if any(i not in bag for i in ids):
            raise _Reject(i18n.t("calc.err.not_found", what=what))
        return [bag[i] for i in ids]

    def _plan_material(self, ids, key, value):
        if any(i not in self.ws.materials for i in ids):
            raise _Reject(i18n.t("material.err.no_material"))
        ms = [self.ws.materials[i] for i in ids]
        if key in ("name", "note"):
            v = _named_text(value, "material.err.name_empty", "material.err.name_quote") if key == "name" else str(value if value is not None else "")

            def fn():
                for m in ms:
                    if key == "note":
                        m.note = v
                        continue
                    if len(m.layers) == 1 and m.layers[0].material.name == m.name:
                        m.layers[0].material.name = v
                    m.name = v
            return ids, fn, i18n.t("material.history.rename") if key == "name" else i18n.t("material.history.note")
        mt = re.fullmatch(r"layer(\d+)\.(density|width_um|name)", key)
        if not mt:
            raise KeyError(key)
        i, attr = int(mt.group(1)), mt.group(2)
        for m in ms:
            if i >= len(m.layers):
                raise _Reject(i18n.t("material.err.layer_missing", layer=i + 1))
        label = i18n.t("material.err.layer_label", layer=i + 1, name=ms[0].layers[i].material.name)
        if attr == "density":
            v = _float(value, i18n.t("material.err.density_positive", label=label))
            if not v > 0:
                raise _Reject(i18n.t("material.err.density_positive", label=label))
        elif attr == "width_um":
            v = _float(value, i18n.t("material.err.width_positive", label=label))
            if not v > 0:
                raise _Reject(i18n.t("material.err.width_positive", label=label))
        else:
            v = _named_text(value, "material.err.layer_name_empty", "material.err.layer_name_quote", layer=i + 1)

        def fn():
            for m in ms:
                ly = m.layers[i]
                if attr == "density":
                    ly.material.density, ly.material.density_source = v, ""
                elif attr == "width_um":
                    ly.width_um = v
                else:
                    ly.material.name = v
        return ids, fn, i18n.t({"density": "material.history.density", "width_um": "material.history.width", "name": "material.history.layer_name"}[attr])

    def _plan_beam(self, ids, key, value):
        if any(i not in self.ws.beams for i in ids):
            raise _Reject(i18n.t("beam.err.not_found"))
        bs = [self.ws.beams[i] for i in ids]
        if key == "ion":
            v = unicodedata.normalize("NFKC", _named_text(value, "beam.err.ion_empty", "beam.err.ion_quote"))
            known = self._atomdata if self._atomdata is not None else SYMBOLS
            if v not in known:
                raise _Reject(i18n.t("beam.err.unknown_ion", symbol=v))

            def fn():
                for b in bs:
                    if b.ion != v:
                        b.ion, b.mass, b.mass_source = v, None, ""
            return ids, fn, i18n.t("beam.history.ion")
        if key == "mass":
            v = None if value in (None, "") else _float(value, i18n.t("beam.err.mass"))
            if v is not None and not v > 0:
                raise _Reject(i18n.t("beam.err.mass"))
            
            def fn():
                for b in bs:
                    b.mass, b.mass_source = v, ""
            return ids, fn, i18n.t("beam.history.mass")
        if key == "energy_keV":
            v = _float(value, i18n.t("beam.err.energy"))
            if not v > 0:
                raise _Reject(i18n.t("beam.err.energy"))
            return ids, lambda: [setattr(b, "energy_keV", v) for b in bs], i18n.t("beam.history.energy")
        if key == "angle_deg":
            v = _float(value, i18n.t("beam.err.angle"))
            if not 0 <= v < 90:
                raise _Reject(i18n.t("beam.err.angle"))
            return ids, lambda: [setattr(b, "angle_deg", v) for b in bs], i18n.t("beam.history.angle")
        if key == "charge":       # 空なら未指定。「3+」「３＋」も受ける
            t = "" if value is None else unicodedata.normalize("NFKC", str(value)).strip().rstrip("+").strip()
            v = None if t == "" else _int(t, i18n.t("beam.err.charge"))
            if v is not None and v < 1:
                raise _Reject(i18n.t("beam.err.charge"))
            return ids, lambda: [setattr(b, "charge", v) for b in bs], i18n.t("beam.history.charge")
        raise KeyError(key)

    def _beam_charge_for_result(self, rid: str, r) -> int | None:
        """結果を作った計算のビームの価数（照射の計画の q の既定）。無い・たどれない・あとでイオンを替えたビームなら None。"""
        for c in self.ws.calcs.values():
            if c.result_dir and os.path.normcase(str(Path(c.result_dir).absolute())) == rid:
                b = self.ws.beams.get(c.beam_id)
                if b is not None and b.charge is not None and b.ion == r.inp.beam.symbol:
                    return b.charge
        return None

    # ---- ビームの 1 行入力（「Si 3 MeV」「Fe 6.4 MeV 3+」）----
    def _beam_line(self, bid: str, text: str):
        """1 行を読み、入射角・質量数の検査も済ませた BeamLine を返す。読めなければ _Reject（日本語の一言）。"""
        if bid not in self.ws.beams:
            raise _Reject(i18n.t("beam.err.not_found"))
        known = self._atomdata if self._atomdata is not None else SYMBOLS
        try:
            bl = parse_beam_line(text, known)
        except BeamLineError as e:
            raise _Reject(str(e)) from None
        if bl.angle_deg is not None and not 0 <= bl.angle_deg < 90:
            raise _Reject(i18n.t("beam.err.angle"))
        if bl.mass_number is not None:      # 質量数は既定（最多同位体）と同じときだけ受ける。ほかの同位体の質量は欄で
            d = self._atomdata.get(bl.ion) if self._atomdata else None
            if d is None or round(d.mai_mass) != bl.mass_number:
                raise _Reject(i18n.t("beam.err.mass_number", number=bl.mass_number, ion=bl.ion))
        return bl

    @Slot(str, str, result="QVariant")
    def parseBeamLine(self, bid: str, text: str) -> dict:
        """1 行入力のプレビュー（何も変えない）。state：empty・error・same・ok。text は欄の横に出す一言。"""
        if not (text or "").strip():
            return {"state": "empty", "text": i18n.t("beam.line.empty")}   # 名前の欄の使い方（空のとき。例の行は core/beamtext.py の EXAMPLES と同じ）
        try:
            bl = self._beam_line(bid, text)
        except _Reject as e:
            return {"state": "error", "text": str(e)}
        b = self.ws.beams[bid]
        after = _beam_after_line(b, bl)
        parts = [f"{energy_text(bl.energy_keV)} {bl.ion}"]
        if bl.charge is not None:
            parts.append(i18n.t("beam.line.charge", charge=bl.charge))
        elif after[4] is not None:
            parts.append(i18n.t("beam.line.charge_keep", charge=after[4]))
        elif b.charge is not None:
            parts.append(i18n.t("beam.line.charge_clear"))
        parts.append(i18n.t("beam.line.angle", angle=f"{bl.angle_deg:g}") if bl.angle_deg is not None
                     else i18n.t("beam.line.angle_keep", angle=f"{b.angle_deg:g}"))
        if b.mass is not None and after[1] is None:
            parts.append(i18n.t("beam.line.mass_reset"))
        same = after == (b.ion, b.mass, b.mass_source, b.energy_keV, b.charge, b.angle_deg)
        return {"state": "same" if same else "ok", "text": i18n.t("beam.line.sep").join(parts) + i18n.t("beam.line.same" if same else "beam.line.apply"),
                "ion": bl.ion, "energyKeV": bl.energy_keV, "charge": after[4], "angle": after[5]}

    @Slot(str, str, result=str)
    def applyBeamLine(self, bid: str, text: str) -> str:
        """1 行入力を入れる。イオン・エネルギーと、書いてあれば価数・入射角を、1 回の元に戻す単位で変える（質量は _beam_after_line）。"""
        try:
            bl = self._beam_line(bid, text)
        except _Reject as e:
            return str(e)
        b = self.ws.beams[bid]

        def fn():
            b.ion, b.mass, b.mass_source, b.energy_keV, b.charge, b.angle_deg = _beam_after_line(b, bl)
        self._commit(i18n.t("beam.history.line"), [("beam", bid)], fn)
        return ""

    def _plan_calc(self, ids, key, value):
        cs = self._objs("calcs", ids, i18n.t("calc.kind.calc"))
        for c in cs:
            if (r := self._lock_reason(c)):
                raise _Reject(r)
        if key in ("material_id", "beam_id"):
            v = str(value)
            if v not in (self.ws.materials if key == "material_id" else self.ws.beams):
                raise _Reject(i18n.t("material.err.no_material") if key == "material_id" else i18n.t("beam.err.not_found"))
            return ids, lambda: [setattr(c, key, v) for c in cs], i18n.t("calc.history.material" if key == "material_id" else "calc.history.beam")
        if key == "n_ions":
            v = _int(value, i18n.t("beam.err.ions_int"))
            if v < 1:
                raise _Reject(i18n.t("beam.err.ions_min"))
            return ids, lambda: [setattr(c, "n_ions", v) for c in cs], i18n.t("calc.history.ions")
        if key == "calc":
            v = _int(value, i18n.t("calc.err.mode_int"))
            if not 1 <= v <= 7:
                raise _Reject(i18n.t("calc.err.mode_range"))
            return ids, lambda: [setattr(c, "calc", v) for c in cs], i18n.t("calc.history.mode")
        if key == "split":
            if isinstance(value, str):
                value = value.strip().lower() in ("1", "true", "yes", "はい")   # i18n: keep 入力として受ける言葉（表示文ではない）
            v = bool(value)
            return ids, lambda: [setattr(c, "split", v) for c in cs], i18n.t("calc.history.split")
        if key == "disk":
            if hasattr(value, "toVariant"):      # QML の配列は QJSValue で届く
                value = value.toVariant()
            if not isinstance(value, (list, tuple)) or len(value) != 6:
                raise _Reject(i18n.t("calc.err.disk_six"))
            v = [_int(x, i18n.t("calc.err.disk_range")) for x in value]
            if any(not 0 <= x <= 2 for x in v):
                raise _Reject(i18n.t("calc.err.disk_range"))
            return ids, lambda: [setattr(c, "disk", list(v)) for c in cs], i18n.t("calc.history.disk")
        raise KeyError(key)

    # ---- 層・元素・E_d ----

    def _layer(self, mid: str, layer: int):
        m = self.ws.materials.get(mid)
        try:
            layer = int(layer)
        except (TypeError, ValueError):
            return None, None
        if m is None or not 0 <= layer < len(m.layers):
            return m, None
        return m, m.layers[layer]

    @Slot(str, int, str, result=str)
    def setLayerFormula(self, material_id: str, layer: int, formula: str) -> str:
        m, ly = self._layer(material_id, layer)
        if ly is None:
            return i18n.t("material.err.no_layer")
        key = (material_id, int(layer))
        f = unicodedata.normalize("NFKC", str(formula)).strip()
        try:
            parse_formula(f)
        except FormulaError as e:
            self._layer_errors[key] = f"{formula.strip()}：{e}"
            self._sync_selection()
            return self._layer_errors[key]
        if self._atomdata is None:
            self._layer_errors[key] = no_atomdata()
            self._sync_selection()
            return no_atomdata()
        cur = ly.material
        density, source = cur.density, cur.density_source
        if not cur.atoms:
            precs, psrc = self._param_db()
            rec, _ = recommend_param("density", formula=f, records=precs, sources=psrc)
            if rec is not None:
                density, source = rec.value, cite_param(rec, psrc)
            density, source = self._usage_density(f) or (density, source)
        try:
            new = material_from_formula(cur.name, f, density, self._atomdata, self._records, self._sources,
                                        self._cfg.ed_policy, usages=self._usages,
                                        tol_at_pct=self._cfg.srim_usage_tol_at_pct,
                                        trace_max_at_pct=self._cfg.ed_trace_max_at_pct)
        except ValueError as e:
            self._layer_errors[key] = str(e)
            self._sync_selection()
            return str(e)
        new.density_source, new.note = source, cur.note
        self._stamp_binding(new)
        self._layer_errors.pop(key, None)

        def fn():
            ly.material = new
        self._commit(i18n.t("material.history.formula"), [("material", material_id)], fn)
        return ""

    def _stamp_binding(self, mat: Material) -> None:
        """既定で入った lattice・surface の値が文献データの値と同じなら、その出典を付ける（違えば出典なし）。"""
        precs, psrc = self._param_db()
        for a in mat.atoms:
            for param, attr in (("e_lattice", "lattice"), ("e_surface", "surface")):
                hit = next((r for r in param_candidates(param, element=a.symbol, records=precs, sources=psrc)
                            if abs(r.value - getattr(a, attr)) < 1e-9), None)
                setattr(a, attr + "_source", cite_param(hit, psrc) if hit else None)

    @Slot(str, result=str)
    def addLayer(self, material_id: str) -> str:
        m = self.ws.materials.get(material_id)
        if m is None:
            return i18n.t("material.err.no_material")
        name = i18n.t("material.default_layer_name", layer=len(m.layers) + 1)
        self._commit(i18n.t("material.history.add_layer"), [("material", material_id)],
                     lambda: m.layers.append(LayerSpec(Material(name, "", 1.0, []), 1.0)))
        return ""

    @Slot(str, int, result=str)
    def removeLayer(self, material_id: str, layer: int) -> str:
        m, ly = self._layer(material_id, layer)
        if ly is None:
            return i18n.t("material.err.no_layer")
        if len(m.layers) == 1:
            return i18n.t("material.err.last_layer")
        self._end_pick()
        self._layer_errors = {k: v for k, v in self._layer_errors.items() if k[0] != material_id}
        self._commit(i18n.t("material.history.remove_layer"), [("material", material_id)], lambda: m.layers.pop(int(layer)))
        return ""

    @Slot(str, int, int, result=str)
    def moveLayer(self, material_id: str, layer: int, to: int) -> str:
        m, ly = self._layer(material_id, layer)
        if ly is None or not 0 <= int(to) < len(m.layers):
            return i18n.t("material.err.no_layer")
        self._end_pick()
        self._layer_errors = {k: v for k, v in self._layer_errors.items() if k[0] != material_id}
        self._commit(i18n.t("material.history.move_layer"), [("material", material_id)], lambda: m.layers.insert(int(to), m.layers.pop(int(layer))))
        return ""

    def _atom(self, mid: str, layer: int, symbol: str):
        m, ly = self._layer(mid, layer)
        if ly is None:
            return None, None
        return m, next((a for a in ly.material.atoms if a.symbol == symbol), None)

    @Slot(str, int, str, str, "QVariant", result=str)
    def setAtom(self, material_id: str, layer: int, symbol: str, key: str, value) -> str:
        m, atom = self._atom(material_id, layer, symbol)
        if atom is None:
            return i18n.t("material.err.no_atom")
        if key not in ("e_d", "lattice", "surface", "stoich"):
            return i18n.t("material.err.not_editable")
        name = i18n.t("material.stoich_name") if key == "stoich" else key if key != "e_d" else "E_d"
        try:
            v = _float(value, i18n.t("material.err.atom_nan", symbol=symbol, name=name))
        except _Reject as e:
            return str(e)
        if (key in ("e_d", "stoich") and not v > 0) or v < 0:
            return (i18n.t("material.err.atom_positive", symbol=symbol, name=name) if key in ("e_d", "stoich")
                    else i18n.t("material.err.atom_nonneg", symbol=symbol, name=name))
        ly = m.layers[int(layer)].material

        def fn():
            setattr(atom, key, v)
            if key == "e_d":
                atom.ed_source = MANUAL
            elif key == "lattice":
                atom.lattice_source = None
            elif key == "surface":
                atom.surface_source = None
            else:
                ly.formula = _formula_from_stoich([a.stoich for a in ly.atoms], [a.symbol for a in ly.atoms])
        self._commit(i18n.t("material.history.set_atom", symbol=symbol, name=name), [("material", material_id)], fn)
        return ""

    @Slot(str, int, str, str, str, result="QVariantList")
    def edCandidates(self, material_id: str, layer: int, symbol: str, method: str, sort: str) -> list:
        m, atom = self._atom(material_id, layer, symbol)
        if atom is None:
            return []
        rec = self._recs(m.layers[int(layer)].material).get(symbol)
        rec_id = rec.record.id if rec and rec.record else None
        hits = search(self._records, self._sources, element=symbol, method=method or None, sort=sort or "citations")
        if rec and rec.record and rec.record.borrowed_from and (not method or rec.record.method == method):
            hits = [rec.record] + hits   # 微量元素に母相の値を流用した派生の値（記録には無いので先頭に足す）
        out, applied = [], False
        for r in hits:
            src = self._sources.get(r.source_id)
            is_applied = (not applied and atom.e_d == r.value_eV and same_cited(atom.ed_source, _source_label(r, self._sources)))
            applied = applied or is_applied
            out.append({"id": r.id, "value": r.value_eV, "uncertainty": r.uncertainty_eV,
                        "host": r.host_formula or r.element, "hostKind": r.host_kind, "method": r.method,
                        "methodDetail": r.method_detail, "orientation": r.orientation,
                        "citation": source_display(_source_label(replace(r, host_kind="element"), self._sources)),
                        "year": (src.year or None) if src else None, "citations": src.citations if src else None,
                        "citationsDate": src.citations_date if src else None, "locator": r.locator, "note": r.note,
                        "recommended": r.id == rec_id, "applied": is_applied, "unit": "eV",
                        **_grade_fields(r),
                        "label": (i18n.t("material.cand.label_host", host=r.borrowed_host) if r.borrowed_host else
                                  i18n.t("material.cand.label_element") if r.host_kind == "element" else i18n.t("material.cand.label_in_host", host=r.host_formula or r.element)),
                        "methodLabel": method_label(r.method),
                        "detail": f"{method_label(r.method)}　{_orientation(r.orientation)}".strip(),
                        "citationLine": _cite_line(source_display(_source_label(replace(r, host_kind="element"), self._sources)), src),
                        "citationFull": format_citation(src) if src else "", "tags": ed_tags(r, src),
                        "info": ed_info(r, src, via_src=self._sources.get(r.via_source_id))})
        return out

    @Slot(str, result=str)
    def edSpreadNote(self, symbol: str) -> str:
        """文献の E_d の平均値に幅がある元素（W・Fe など）の出典つきの注意。無ければ空。"""
        return ed_spread(symbol, self._records, self._sources)

    @Slot(str, int, str, str, result=str)
    def applyEdRecord(self, material_id: str, layer: int, symbol: str, record_id: str) -> str:
        m, atom = self._atom(material_id, layer, symbol)
        r = next((x for x in self._records if x.id == record_id), None)
        if r is None and atom is not None:   # 母相の値を流用した派生の値は、そのときのおすすめから作り直す
            rec = self._recs(m.layers[int(layer)].material).get(symbol)
            r = rec.record if rec and rec.record and rec.record.id == record_id else None
        if atom is None or r is None or r.element != symbol:
            return i18n.t("material.err.cannot_apply")
        label = _source_label(r, self._sources)

        def fn():
            atom.e_d, atom.ed_source = r.value_eV, label
        self._commit(i18n.t("material.history.apply_ed", symbol=symbol), [("material", material_id)], fn)
        return ""

    def _param_rows(self, param: str, cands: list, rec, is_applied) -> list[dict]:
        psrc = self._param_db()[1]
        out, applied = [], False
        for r in cands:
            src = psrc.get(r.source_id)
            hit = not applied and is_applied(r)
            applied = applied or hit
            # lattice・surface の SRIM の既定値は、おすすめ度の文字を出さない（本人決定 2026-12-12。おすすめの選び方は変えない）
            default = r.method == "srim_default" and r.param in ("e_lattice", "e_surface")
            info = param_info(r, src, psrc.get(r.via_source_id))
            grade = ({"grade": "", "gradeReason": "", "gradeName": "", "verification": r.verification,
                      "gradeAccessible": i18n.t("material.cand.no_grade")} if default else _grade_fields(r))
            out.append({"id": r.id, "param": r.param, "value": r.value, "unit": UNIT_DISPLAY.get(r.unit, r.unit), "uncertainty": r.uncertainty,
                        "phase": r.phase_ja or "", "conditions": conditions_label(r), "method": r.method,   # phase は照合用（言語に依らない）
                        "methodLabel": method_label(r.method), "citation": cite_param(r, psrc),
                        "year": (src.year or None) if src else None, "citations": src.citations if src else None,
                        "citationsDate": src.citations_date if src else None, "locator": r.locator, "note": r.note,
                        "recommended": rec is not None and r.id == rec.id, "applied": hit,
                        **grade,
                        "label": phase_label(r) or i18n.t("material.cand.label_element") if r.element else (phase_label(r) or i18n.t("material.cand.label_default")),
                        "detail": f"{method_label(r.method)}　{conditions_label(r)}".strip(),
                        "citationLine": _cite_line(cite_param(r, psrc), src),
                        "citationFull": format_citation(src) if src else "", "tags": param_tags(r, src),
                        "info": srim_default_param_info(info, r.param[2:], r.locator) if default else info})
        return out

    @Slot(str, int, str, str, result="QVariantList")
    def paramCandidates(self, material_id: str, layer: int, param: str, symbol: str) -> list:
        """密度（その層の化学式）・lattice／surface（元素）の文献の候補。おすすめと適用中の印つき。"""
        m, ly = self._layer(material_id, layer)
        if ly is None or param not in ("density", "e_lattice", "e_surface"):
            return []
        precs, psrc = self._param_db()
        mat = ly.material
        if param == "density":
            if not mat.formula:            # 空の層：化学式が無いと全部の物質が候補に出てしまう
                return []
            kw, cur, cur_src = {"formula": mat.formula}, mat.density, mat.density_source
        else:
            atom = next((a for a in mat.atoms if a.symbol == symbol), None)
            if atom is None:
                return []
            attr = "lattice" if param == "e_lattice" else "surface"
            kw, cur, cur_src = {"element": symbol}, getattr(atom, attr), getattr(atom, attr + "_source")
        cands = param_candidates(param, records=precs, sources=psrc, **kw)
        rec, _ = recommend_param(param, records=precs, sources=psrc, **kw)
        if param == "density" and self._usage_recommended(mat) is not None:
            rec = None      # おすすめは上の「同じ組成で SRIM を使った論文」の組（R37）
        return self._param_rows(param, cands, rec, lambda r: r.value == cur and same_cited(cur_src, cite_param(r, psrc)))

    @Slot(str, int, str, str, str, result=str)
    def applyParamRecord(self, material_id: str, layer: int, param: str, symbol: str, record_id: str) -> str:
        m, ly = self._layer(material_id, layer)
        precs, psrc = self._param_db()
        r = next((x for x in precs if x.id == record_id), None)
        if ly is None or r is None or r.param != param or param not in ("density", "e_lattice", "e_surface"):
            return i18n.t("material.err.cannot_apply")
        label = cite_param(r, psrc)
        mat = ly.material
        if param == "density":
            def fn():
                mat.density, mat.density_source = r.value, label
            text = i18n.t("material.history.apply_density")
        else:
            atom = next((a for a in mat.atoms if a.symbol == symbol), None)
            if atom is None or r.element != symbol:
                return i18n.t("material.err.cannot_apply")
            attr = "lattice" if param == "e_lattice" else "surface"

            def fn():
                setattr(atom, attr, r.value)
                setattr(atom, attr + "_source", label)
            text = i18n.t("material.history.apply_param", symbol=symbol, attr=attr)
        self._commit(text, [("material", material_id)], fn)
        return ""

    @Slot(str, result="QVariantList")
    def massCandidates(self, beam_id: str) -> list:
        b = self.ws.beams.get(beam_id)
        if b is None:
            return []
        precs, psrc = self._param_db()
        cands = param_candidates("ion_mass", element=b.ion, records=precs, sources=psrc)
        rec, _ = recommend_param("ion_mass", element=b.ion, records=precs, sources=psrc)
        return self._param_rows("ion_mass", cands, rec,
                                lambda r: b.mass is not None and b.mass == r.value and same_cited(b.mass_source, cite_param(r, psrc)))

    @Slot(str, str, result=str)
    def applyMassRecord(self, beam_id: str, record_id: str) -> str:
        b = self.ws.beams.get(beam_id)
        precs, psrc = self._param_db()
        r = next((x for x in precs if x.id == record_id), None)
        if b is None or r is None or r.param != "ion_mass" or r.element != b.ion:
            return i18n.t("material.err.cannot_apply")
        label = cite_param(r, psrc)

        def fn():
            b.mass, b.mass_source = r.value, label
        self._commit(i18n.t("beam.history.mass_lit"), [("beam", beam_id)], fn)
        return ""

    @Slot(str, result=str)
    def applyRecommendations(self, material_id: str) -> str:
        m = self.ws.materials.get(material_id)
        if m is None:
            return i18n.t("material.err.no_material")
        todo, sets = [], []
        for ly in m.layers:
            recs = self._recs(ly.material)
            u = self._usage_recommended(ly.material)
            if u is not None:          # 論文の値の組は E_d だけでなく密度・結合エネルギーも一緒に入れる（R37）
                sets.append((ly.material, u))
            for a in ly.material.atoms:
                if u is not None and a.symbol in u.ed_eV:
                    continue           # 論文に E_d がある元素は組で入れる。無い元素はふだんのおすすめ
                rec = recs.get(a.symbol)
                if rec and rec.record is not None:
                    todo.append((a, rec.record.value_eV, _source_label(rec.record, self._sources)))

        def fn():
            for a, v, label in todo:
                a.e_d, a.ed_source = v, label
            for mat, u in sets:
                self._put_usage(mat, u)
        self._commit(i18n.t("material.history.apply_recommended"), [("material", material_id)], fn)
        return ""

    # ---- 同じ組成で SRIM を使った論文の値の組（R37）・リンク・引用リスト ----

    def _usage_recommended(self, mat: Material):
        """おすすめにする論文の組（標的の元素の E_d を書いた最初の一致で、E_d がおすすめ度 S〜C のもの）。無ければ None。"""
        u = first_eligible(self._usage_hits(mat))
        if u is None:
            return None
        recs = usage_ed_records(u)
        return u if recs and all(r.grade in RECOMMENDABLE for r in recs) else None

    def _usage_density(self, formula: str):
        """新しく化学式を入れたとき：組成が合う論文の密度とその出典（R37）。無ければ None。"""
        try:
            comp = parse_formula(formula)
        except (ValueError, FormulaError):
            return None
        u = first_eligible(match_usage(comp, self._usages, self._sources, self._cfg.srim_usage_tol_at_pct))
        if u is None or not u.density:
            return None
        recs = usage_ed_records(u)
        return (float(u.density), _source_label(recs[0], self._sources)) if recs else None

    def _put_usage(self, mat: Material, u) -> None:
        recs = usage_ed_records(u)
        label = _source_label(recs[0], self._sources) if recs else ""
        by = {a.symbol: a for a in mat.atoms}
        for r in recs:
            a = by.get(r.element)
            if a is not None:
                a.e_d, a.ed_source = r.value_eV, label
                if r.element in u.lattice_eV:
                    a.lattice, a.lattice_source = float(u.lattice_eV[r.element]), label
                if r.element in u.surface_eV:
                    a.surface, a.surface_source = float(u.surface_eV[r.element]), label
        if u.density:
            mat.density, mat.density_source = float(u.density), label

    def _usage_hits(self, mat: Material) -> list:
        comp = {a.symbol: a.stoich for a in mat.atoms}
        if not comp:
            return []
        return match_usage(comp, self._usages, self._sources, self._cfg.srim_usage_tol_at_pct)

    @Slot(str, int, result="QVariantList")
    def srimUsageSets(self, material_id: str, layer: int) -> list:
        """この層の組成に合う SRIM 使用例（差の小さい順）。先頭がおすすめ。全元素の E_d と密度を一度に入れる組。"""
        m, ly = self._layer(material_id, layer)
        if ly is None:
            return []
        mat = ly.material
        comp = [a.symbol for a in mat.atoms]
        rec_u = self._usage_recommended(mat)
        out = []
        for u in self._usage_hits(mat):
            src = self._sources.get(u.source_id)
            full = format_citation(src) if src else u.source_id
            not_stated = i18n.t("material.usage.not_stated")
            rows = [(i18n.t("material.usage.density"), f"{u.density:g} g/cm³" if u.density else status_text(u, "density")),
                    (i18n.t("material.usage.ion"), usage_energy_text(u)),
                    (i18n.t("material.usage.mode"), u.srim_mode or status_text(u, "srim_mode")),
                    (i18n.t("material.usage.version"), u.srim_version or status_text(u, "srim_version")),
                    # 論文の読み取りメモ（dpa の定義・標的の呼び名・組成の書き方・場所・注記）は訳さない（memo_row）
                    memo_row(i18n.t("material.usage.dpa_def"), u.dpa_definition) if u.dpa_definition else (i18n.t("material.usage.dpa_def"), not_stated),
                    memo_row(i18n.t("material.usage.target"), i18n.t("material.usage.target_value", name=u.target_name, comp=i18n.t("material.comma").join(f"{k} {v:.2f}" for k, v in u.composition_at_pct.items()))),
                    memo_row(i18n.t("material.usage.paper_comp"), u.composition_text or "—"),
                    memo_row(i18n.t("material.usage.locator"), u.locator or "—")] + ([memo_row(i18n.t("material.usage.note"), u.note)] if u.note else [])
            if not tier_eligible(u):   # E_d を書いていない論文：参考に並べるだけ（適用しない）
                if u.ed_all_eV is not None:   # 化合物で 1 値（どの元素の値か書かれていないので参考だけ）
                    why = i18n.t("material.usage.ed_all", value=f"{u.ed_all_eV:g}")
                    ref_rows = [("E_d", why), (i18n.t("material.usage.ed_how"), status_text(u, "ed", ""))]
                else:
                    why = i18n.t("material.usage.ed_status", status=status_text(u, "ed"))
                    ref_rows = [("E_d", why)]
                info = usage_ref_info(ref_rows + rows, src)
                out.append({"id": u.id, "recommended": False, "applied": False, "referenceOnly": True, "values": [],
                            "density": u.density, "title": i18n.t("material.usage.title", target=u.target_name, energy=usage_energy_text(u)),
                            "citation": full, "citationFull": full, "tags": usage_ref_tags(src), "info": info,
                            "valueText": why + (i18n.t("material.usage.density_part", value=f"{u.density:g}") if u.density else ""),
                            "label": i18n.t("material.usage.ref_label"), "applyText": "", "citationLine": full,
                            "reason": i18n.t("material.usage.ref_reason", full=full)})
                continue
            recs = [r for r in usage_ed_records(u) if r.element in comp]
            label = _source_label(recs[0], self._sources) if recs else ""
            by = {a.symbol: a for a in mat.atoms}
            applied = bool(recs) and all(r.element in by and by[r.element].e_d == r.value_eV
                                         and same_cited(by[r.element].ed_source, label) for r in recs) and (
                u.density is None or (mat.density == u.density and same_cited(mat.density_source, label)))
            values = [{"symbol": r.element, "e_d": r.value_eV} for r in recs]
            info = ed_info(recs[0], src, i18n.t("material.usage.input_values")) if recs else {}
            if info:
                ed_text = i18n.t("material.comma").join(f"{v['symbol']} {v['e_d']:g} eV" for v in values)
                info.update(info_rows([("E_d", ed_text), (i18n.t("material.usage.paper_values"), paper_values_body(u, comp))]
                                      + rows))
            out.append({"id": u.id, "recommended": u is rec_u, "applied": applied, "referenceOnly": False,
                        "values": values,
                        "density": u.density, "title": i18n.t("material.usage.title", target=u.target_name, energy=usage_energy_text(u)),
                        "citation": label, "citationFull": full,
                        "tags": ed_tags(recs[0], src) if recs else [], "info": info,
                        "valueText": i18n.t("material.usage.value_text", values=i18n.t("material.sep").join(f"{v['symbol']} {v['e_d']:g}" for v in values))
                                     + (i18n.t("material.usage.density_part", value=f"{u.density:g}") if u.density else ""),
                        "label": i18n.t("material.usage.set_label"), "applyText": i18n.t("material.usage.set_apply"), "citationLine": label,
                        **(_grade_fields(recs[0]) if recs else {}),
                        "reason": i18n.t("material.usage.set_reason", full=full, text=paper_values_text(u, comp))})
        return out

    @Slot(str, int, str, result=str)
    def applySrimUsageSet(self, material_id: str, layer: int, usage_id: str) -> str:
        """論文の値の組（全元素の E_d＋密度＋あれば lattice・surface）を 1 回の操作で入れる（元に戻せる）。"""
        m, ly = self._layer(material_id, layer)
        u = next((x for x in self._usages if x.id == usage_id), None)
        if ly is None or u is None:
            return i18n.t("material.err.set_cannot_apply")
        mat = ly.material
        if u not in self._usage_hits(mat):
            return i18n.t("material.err.usage_mismatch")
        if not tier_eligible(u):
            return i18n.t("material.err.usage_reference_only")

        def fn():
            self._put_usage(mat, u)
        self._commit(i18n.t("material.history.apply_usage"), [("material", material_id)], fn)
        return ""

    @Slot(str, result=str)
    def openLink(self, url: str) -> str:
        """DOI・出典の URL をふだんのブラウザで開く。https／http だけ（ファイルや別の形式は開かない）。"""
        u = (url or "").strip()
        if u.lower().startswith("doi:") or u.startswith("10."):
            u = doi_url(u)
        if not (u.startswith("https://") or u.startswith("http://")):
            return i18n.t("backend.link.scheme")
        try:
            _open_url(u)
        except Exception as e:  # noqa: BLE001
            return i18n.t("backend.link.open_failed", reason=e)
        return ""

    def _rule_sources(self, rid: str, lang: str) -> list[str]:
        """解析のきまりの根拠（lang の言語。その結果を分析したときだけ。仮の既定値でない、出典の書かれたもの）。"""
        if rid not in self.ws.analyses:
            return []
        from srim_studio.core.analysis import load_rules, rule_source_lines, with_overrides
        from .analysis_ctl import parse_state
        st = parse_state(self.ws.analyses.get(rid))
        return rule_source_lines(with_overrides(load_rules(), st["rules"]), lang)

    def _ask_save(self, title: str, name_filter: str, start: str = "") -> str:
        return _dialog_save(title, name_filter, start)

    def _ask_confirm(self, title: str, text: str) -> bool:
        return _dialog_confirm(title, text)

    def _references_db(self) -> tuple:
        precs, psrc = self._param_db()
        ed = self._records + [x for u in self._usages for x in usage_ed_records(u)]
        return ed, precs, {**psrc, **self._sources}

    @staticmethod
    def _degrader_block(r) -> dict | None:
        """ディグレーダーの結果なら recipe.json の degrader の欄、ちがえば None。旧い形の結果（recipe.json が無い）も None。
        読めなければ、ディグレーダーの結果かどうか分からないので OSError か ValueError。"""
        if r.legacy:
            return None
        recipe = json.loads((Path(r.path) / "recipe.json").read_text(encoding="utf-8"))
        if not isinstance(recipe, dict):
            raise ValueError("recipe.json")
        return recipe.get("degrader") or None

    def _references_for(self, r) -> tuple:
        """(今の画面の言語の References, None)。ディグレーダーの結果は (None, 計算時の references.txt の本文)：
        r.inp に箔は無いので、箔＋試料で作った計算時の一覧をそのまま使う（書き出しは saved_references_input で作り直す）。
        recipe.json が読めない結果も、箔があったかもしれないので同じ。"""
        from srim_studio.core.references import collect
        try:
            stored = bool(self._degrader_block(r))
        except (OSError, ValueError):
            stored = True
        if stored:
            try:
                return None, (Path(r.path) / "references.txt").read_text(encoding="utf-8")
            except OSError:
                pass
        ed, precs, src = self._references_db()
        lang = i18n.current()
        return collect(r.inp, ed, precs, src, self._rule_sources(r.id, lang), self._cfg.software_credit, lang), None

    @Slot(result=str)
    def exportReferences(self) -> str:
        """選んだ結果のフォルダに references.txt と references.bib を今の画面の言語で書き直す（解析のきまりの根拠も入れる）。
        ディグレーダーの結果は箔と遮蔽の材料の出典も入れる（r.inp は試料だけ）。作り直せなければ、計算時のファイルを残して知らせる。"""
        from srim_studio.core.degrader import DegraderError, saved_references_input
        from srim_studio.core.references import write_references
        ids = [i for i in self._sel["result"] if i in self._results]
        if not ids:
            return i18n.t("backend.refs.pick")
        r = self._results[ids[-1]]
        lang = i18n.current()
        try:
            block = self._degrader_block(r)
            inp = saved_references_input(block, r.inp) if block else r.inp
        except OSError as e:
            return i18n.t("backend.refs.export_failed", reason=e.strerror or e)
        except (DegraderError, ValueError, KeyError, TypeError, AttributeError) as e:
            return i18n.t("backend.refs.export_failed", reason=e)
        try:
            refs = write_references(Path(r.path), inp, self._rule_sources(r.id, lang), self._cfg.software_credit,
                                    db=self._references_db(), lang=lang)
        except OSError as e:
            return i18n.t("backend.refs.export_failed", reason=e.strerror or e)
        n = len(refs.entries)
        miss = i18n.t("backend.refs.unresolved", unresolved=len(refs.unresolved)) if refs.unresolved else ""
        self._notify(i18n.t("backend.refs.exported", count=n, note=miss), "success")
        return ""

    # ---- 導線（材料 → ビーム → 計算 → 結果）・押した欄・層に材料を入れる・元素と比 ----

    @Slot("QVariantList", str)
    def setFocusField(self, path: list, field: str) -> None:
        """中央の欄を押した・フォーカスした：インスペクターをその欄（密度・E_d・lattice など）の候補にする。"""
        self._apply_focus(path, field)

    def _flow_info(self) -> dict:
        ws = self.ws
        ms = [ws.materials[i] for i in self._sel["material"] if i in ws.materials]
        bs = [ws.beams[i] for i in self._sel["beam"] if i in ws.beams]
        return {"materials": [{"id": m.id, "name": m.name,
                               "isFormula": any(ly.material.formula == m.name for ly in m.layers),
                               "layers": stack_layers(m)} for m in ms],
                "beams": [{"id": b.id, "title": self._label_for("beam", b.id), "angle": b.angle_deg,
                           "energyKeV": b.energy_keV, "ion": b.ion, "wheel": self._wheel_of(b)} for b in bs],
                "calcs": len([i for i in self._sel["calc"] if i in ws.calcs]),
                "results": len([i for i in self._sel["result"] if self._exists("result", i)]),
                "pairs": len(ms) * len(bs)}

    @Slot()
    def goToBeams(self) -> None:
        """材料の画面の「ビームを選ぶ →」。ビームを 1 つも選んでいなければ、一覧の先頭を選んでおく。"""
        sel = [i for i in self._sel["beam"] if i in self.ws.beams]
        if not sel and self.ws.beams:
            self._set_selection("beam", self._models["beam"].ids()[:1] or [next(iter(self.ws.beams))], remember=False)
        else:
            self.currentKind = "beam"

    def _flow_ions(self) -> int:
        v = self.ws.ui.get("flowIons")
        return v if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= FLOW_IONS_MAX else FLOW_IONS_DEFAULT

    @Slot(str, result=str)
    def setFlowIons(self, text: str) -> str:
        """ビームの画面の「イオン数」。次へ：計算 で作る計算のイオン数（作った計算は計算の段で 1 件ずつ変えられる）。
        ワークスペースの ui に覚える（元に戻すの対象ではない：物は変えないので）。3 桁区切りの , と空白は読み飛ばす。"""
        s = unicodedata.normalize("NFKC", str(text or "")).replace(",", "").replace(" ", "").strip()
        try:
            v = _int(s, i18n.t("beam.err.ions_int"))
        except _Reject as e:
            return str(e)
        if v < 1:
            return i18n.t("beam.err.ions_min")
        if v > FLOW_IONS_MAX:
            return i18n.t("beam.err.ions_max", max=f"{FLOW_IONS_MAX:,}")
        if v != self._flow_ions():
            self.ws.ui["flowIons"] = v
            self._save()
            self.flowIonsChanged.emit()
        # 同じ数を 2 か所で違えない：いま選んでいる未実行のバッチのうち、ビームの画面で選んでいる材料 × ビームのものは、
        # そのイオン数もこの数にする（3 計算で変えると、こちらも 3 計算の側から同じ数になる：CalcView の calcView.ions）
        ms, bs = set(self._sel["material"]), set(self._sel["beam"])
        follow = [c.id for c in (self.ws.calcs.get(i) for i in self._sel["calc"]) if c is not None
                  and c.state in EDITABLE_STATES and c.material_id in ms and c.beam_id in bs and c.n_ions != v]
        if follow:
            return self.edit("calc", follow, "n_ions", str(v))
        return ""

    @Slot(result="QVariantList")
    def createFlowCalcs(self) -> list:
        """ビームの画面の主ボタン：選んだ材料 × 選んだビームの計算を作り、計算の画面へ。"""
        ms = [i for i in self._sel["material"] if i in self.ws.materials]
        bs = [i for i in self._sel["beam"] if i in self.ws.beams]
        if not ms:
            self._notify(i18n.t("beam.err.pick_material"), "danger")
            return []
        if not bs:
            self._notify(i18n.t("beam.err.pick_beam"), "danger")
            return []
        out = self.createCalcs(ms, bs)
        if out:
            self._notify_ok(i18n.tn("beam.created", len(out)), "info", "undo")
        return out

    def _end_pick(self) -> None:
        if self._pick is not None:
            self._pick = None
            self._models["material"].set_rows(self._rows("material"))
            self._models["material"].set_selection(self._sel["material"])
            self.layerPickChanged.emit()

    @Slot(str, int)
    def startLayerPick(self, material_id: str, layer: int) -> None:
        m, ly = self._layer(material_id, layer)
        if ly is None:
            return
        self._pick = {"mid": material_id, "layer": int(layer), "label": i18n.t("material.breadcrumb.layer", layer=int(layer) + 1)}
        self.leftCollapsed = False          # 選ぶ一覧が閉じていたら開く
        self._search["material"] = ""
        self._models["material"].set_rows(self._rows("material"))
        self._models["material"].set_selection(self._sel["material"])
        self.layerPickChanged.emit()
        self.setFocusField(["material", material_id, int(layer)], "layer")

    @Slot()
    def cancelLayerPick(self) -> None:
        self._end_pick()

    @Slot(str, int, str, result=str)
    def fillLayer(self, material_id: str, layer: int, source_id: str) -> str:
        """1 層の材料の組成・密度・E_d（出典ごと）を、別の材料の層に写す。厚さはその層のまま。"""
        m, ly = self._layer(material_id, layer)
        src = self.ws.materials.get(str(source_id))
        if ly is None:
            return i18n.t("material.err.no_layer")
        if src is None or len(src.layers) != 1 or not src.layers[0].material.atoms:
            return i18n.t("material.err.not_fillable")
        if src.id == material_id:
            return i18n.t("material.err.same_material")
        new = Material.from_dict(json.loads(json.dumps(src.layers[0].material.to_dict())))
        new.name = src.name
        i = int(layer)
        self._end_pick()
        self._layer_errors.pop((material_id, i), None)

        def fn():
            m.layers[i].material = new
        self._commit(i18n.t("material.history.fill", layer=i + 1, name=src.name), [("material", material_id)], fn)
        if self._kind == "material" and self._sel["material"] == [material_id]:
            self.setFocusField(["material", material_id, i], "layer")
        self._notify_ok(i18n.t("material.notice.filled", layer=i + 1, name=src.name), "info", "undo")
        return ""

    @Slot(result="QVariantList")
    def periodicTable(self) -> list:
        return periodic_table(self._atomdata.keys() if self._atomdata is not None else None)

    @Slot(str, int, "QVariantList", "QVariantList", str, result=str)
    def setLayerComposition(self, material_id: str, layer: int, symbols: list, values: list, basis: str) -> str:
        """元素と比で層の組成を入れる。basis は "at"（原子比）・"atpct"（at%。合計 100 にそろえる）・"wt"（wt%。
        原子量で原子比に直す）。vol% は setLayerVolume。残る元素の E_d・結合エネルギーと出典はそのまま。"""
        return self._set_composition(material_id, layer, symbols, values, basis)

    def _set_composition(self, material_id: str, layer: int, symbols: list, values: list, basis: str,
                         set_density: tuple[float, str] | None = None, what_done: str = "") -> str:
        """set_density=(値, 出典) を渡すと、層の密度もその値にする（vol% の混合則）。"""
        m, ly = self._layer(material_id, layer)
        if ly is None:
            return i18n.t("material.err.no_layer")
        if self._atomdata is None:
            return no_atomdata()
        what_done = what_done or i18n.t("material.history.composition")
        syms = [unicodedata.normalize("NFKC", str(s)).strip() for s in symbols]
        if not syms:
            return i18n.t("material.err.no_elements")
        if len(set(syms)) != len(syms):
            return i18n.t("material.err.no_elements_dup")
        unknown = [s for s in syms if s not in self._atomdata]
        if unknown:
            return i18n.t("material.err.unknown_element", symbols=', '.join(unknown))
        if basis not in ("at", "atpct", "wt"):
            return i18n.t("material.err.unknown_basis")
        what = {"wt": "wt%", "atpct": "at%"}.get(basis) or i18n.t("material.ratio_in_sentence")
        try:
            vals = [_float(v, i18n.t("material.err.ratio_num", symbol=s, what=what)) for s, v in zip(syms, values)]
        except _Reject as e:
            return str(e)
        if len(vals) != len(syms) or any(not v > 0 for v in vals):
            return i18n.t("material.err.ratio_positive", what=what)
        cur = ly.material
        # 原子量は、層にある元素はその値（画面のwt% と同じ）、新しい元素は SRIM の原子データの値。行き来しても値がずれない
        have = {a.symbol: a.mass for a in cur.atoms}
        stoich = to_atomic(vals, [have.get(s) or self._atomdata[s].natural_weight for s in syms], basis)
        formula = _formula_from_stoich(stoich, syms)
        density, source = cur.density, cur.density_source
        # 空の層か、まだ既定の 1.0（出典なし）のままなら、文献のおすすめの密度を入れる（周期表で 1:1 から始めて比を直す流れ）
        if not cur.atoms or (not cur.density_source and cur.density == 1.0):
            precs, psrc = self._param_db()
            rec, _ = recommend_param("density", formula=formula, records=precs, sources=psrc)
            if rec is not None:
                density, source = rec.value, cite_param(rec, psrc)
            density, source = self._usage_density(formula) or (density, source)
        try:
            new = material_from_formula(cur.name, formula, density, self._atomdata, self._records, self._sources,
                                        self._cfg.ed_policy, usages=self._usages,
                                        tol_at_pct=self._cfg.srim_usage_tol_at_pct,
                                        trace_max_at_pct=self._cfg.ed_trace_max_at_pct)
        except (ValueError, FormulaError) as e:
            return str(e)
        self._stamp_binding(new)
        made = {a.symbol: a for a in new.atoms}
        old = {a.symbol: a for a in cur.atoms}
        new.atoms = [replace(old.get(s, made[s]), stoich=n) for s, n in zip(syms, stoich)]
        new.density_source, new.note = source, cur.note
        if set_density is not None:
            new.density, new.density_source = set_density
        key = (material_id, int(layer))
        self._layer_errors.pop(key, None)

        def fn():
            ly.material = new
        self._commit(what_done, [("material", material_id)], fn)
        return ""

    # ---- vol%（純物質の相の体積の割合）----

    def _pure_density(self, formula: str) -> dict:
        """純物質（元素・化合物の相）の密度：文献のおすすめ（相・出典つき）。無ければ、前に本人が入れた値。どちらも無ければ found=False。"""
        precs, psrc = self._param_db()
        rec, _ = recommend_param("density", formula=formula, records=precs, sources=psrc)
        if rec is not None:
            # phase は画面の名前（今の言語）、phase_ja は保存する名前（言語に依らない。ws.ui["volumePhases"]）
            return {"value": float(rec.value), "source": cite_param(rec, psrc), "phase": phase_label(rec),
                    "phase_ja": rec.phase_ja or "", "found": True}
        mine = (self.ws.ui.get("pureDensity") or {}).get(formula)
        if mine:
            return {"value": float(mine), "source": MANUAL, "phase": "", "found": True}
        return {"value": None, "source": "", "phase": "", "found": False}

    def _phase_display(self, name: str, formula: str) -> str:
        """保存した相の名前（phase_ja）を今の言語の名前に（同じ化学式の密度の記録から）。文献の記録に無い名前はそのまま。"""
        host = _norm_or_none(formula)
        rec = next((r for r in self._param_db()[0] if name and r.param == "density" and r.phase_ja == name
                    and (_norm_or_none(r.host_formula) == host or r.element == formula)), None)
        return phase_label(rec) if rec is not None else (name or "")

    def _phase_comp(self, formula: str) -> dict[str, float]:
        f = unicodedata.normalize("NFKC", str(formula)).strip()
        comp = parse_formula(f)
        if self._atomdata is not None:
            unknown = [el for el in comp if el not in self._atomdata]
            if unknown:
                raise FormulaError(i18n.t("material.err.unknown_element", symbols=', '.join(unknown)))
        return comp

    @Slot(str, result=str)
    def sourceDisplay(self, source: str) -> str:
        """保存された出典の文字列の画面の形（"manual" →「手入力」など）。"""
        return source_display(source)

    @Slot(str, result="QVariant")
    def phaseDensity(self, formula: str) -> dict:
        """vol% の相（元素か化合物の化学式）の密度。{value, source, phase, found, error}。"""
        f = unicodedata.normalize("NFKC", str(formula or "")).strip()
        try:
            self._phase_comp(f)
        except (ValueError, FormulaError) as e:
            return {"value": None, "source": "", "phase": "", "found": False, "error": str(e)}
        return {**self._pure_density(f), "error": ""}

    @Slot(str, int, result="QVariantList")
    def volumeSeed(self, material_id: str, layer: int) -> list:
        """vol% の欄の最初の行。層そのものが文献に密度のある物質（SiC・Al2O3・鋼など）か、元素の密度がそろわなければ、
        層を 1 つの相（100 %・層の密度）にする。そうでなければ（純金属を混ぜた合金など）元素ごとの今のvol%。空の層は空。"""
        m, ly = self._layer(material_id, layer)
        if ly is None or not ly.material.atoms or self._atomdata is None:
            return []
        mat = ly.material
        # 前にvol% で入れた相があり、今の組成がその相で作れるなら、その相とvol%（atomic_to_phases で逆に戻す）
        saved = (self.ws.ui.get("volumePhases") or {}).get(f"{material_id}:{int(layer)}") or []
        if saved:
            try:
                comps = [self._phase_comp(r["formula"]) for r in saved]
                masses = {el: self._atomdata[el].natural_weight for c in comps for el in c}
                vols = atomic_to_phases({a.symbol: a.stoich for a in mat.atoms}, comps,
                                        [formula_mass(c, masses) for c in comps], [float(r["value"]) for r in saved])
            except (ValueError, FormulaError, KeyError, TypeError):
                vols = None
            if vols is not None:
                return [{**r, "phase": self._phase_display(r.get("phase", ""), r.get("formula", "")), "found": True, "vol": v}
                        for r, v in zip(saved, vols)]
        f = mat.formula or _formula_from_stoich([a.stoich for a in mat.atoms], [a.symbol for a in mat.atoms])
        known = self._pure_density(f)["found"]
        if len(mat.atoms) > 1 and not known:
            dens = [self._pure_density(a.symbol) for a in mat.atoms]
            if all(d["found"] for d in dens):
                vols = from_atomic([a.stoich for a in mat.atoms], [a.mass for a in mat.atoms], "vol",
                                   [d["value"] for d in dens])
                return [{**d, "formula": a.symbol, "vol": v} for a, d, v in zip(mat.atoms, dens, vols)]
        return [{"formula": f, "vol": 100.0, "value": float(mat.density), "source": mat.density_source or "",
                 "phase": "", "found": True}]

    @Slot(str, int, "QVariantList", "QVariantList", "QVariantList", result=str)
    def setLayerVolume(self, material_id: str, layer: int, formulas: list, vols: list, densities: list) -> str:
        """相（化学式）ごとのvol% と純物質の密度で層の組成を入れる。保存するのは原子比（phases_to_atomic）。
        層の密度は気孔のない混合則 Σφρ にする。文献に無い相に本人が入れた密度は覚えておく（次から聞かない）。"""
        if self._atomdata is None:
            return no_atomdata()
        fs = [unicodedata.normalize("NFKC", str(f or "")).strip() for f in formulas]
        if not fs or len(fs) != len(vols) or len(fs) != len(densities):
            return i18n.t("material.err.phases_none")
        if len(set(fs)) != len(fs):
            return i18n.t("material.err.phase_dup")
        try:
            comps = [self._phase_comp(f) for f in fs]
        except (ValueError, FormulaError) as e:
            return str(e)
        try:
            vs = [_float(v, i18n.t("material.err.vol_nan", formula=f)) for f, v in zip(fs, vols)]
            rs = [_float(r, i18n.t("material.err.vol_density", formula=f)) for f, r in zip(fs, densities)]
        except _Reject as e:
            return str(e)
        if any(not v > 0 for v in vs):
            return i18n.t("material.err.vol_positive")
        if any(not r > 0 for r in rs):
            return i18n.t("material.err.density_positive_plain")
        masses = {el: self._atomdata[el].natural_weight for c in comps for el in c}
        frac = phases_to_atomic(comps, [formula_mass(c, masses) for c in comps], vs, rs)
        syms = list(frac)
        rho = mixture_density(vs, rs)
        mine = self.ws.ui.setdefault("pureDensity", {})
        rows = []
        for f, r in zip(fs, rs):
            d = self._pure_density(f)
            if is_manual(d["source"]):
                mine[f] = r
            same = d["found"] and d["value"] == r            # 文献（または前に入れた）値のまま
            rows.append({"formula": f, "value": r, "source": d["source"] if same else MANUAL,
                         "phase": d.get("phase_ja", "") if same else ""})
        what = "・".join(f"{f} {v:g}" for f, v in zip(fs, vs))   # i18n: keep 保存される出典の文字列の一部
        reason = self._set_composition(material_id, layer, syms, [frac[s] for s in syms], "at",
                                       set_density=(rho, f"混合則（vol% {what}・各相の密度から、気孔なし）"),   # i18n: keep 保存される出典の文字列
                                       what_done=i18n.t("material.history.volume"))
        if not reason:
            self.ws.ui.setdefault("volumePhases", {})[f"{material_id}:{int(layer)}"] = rows   # 次に開いたとき同じ相で見せる
            self._save()
            self._notify_ok(i18n.t("material.notice.vol_applied", rho=f"{rho:.4g}"), "info", "undo")
        return reason

    # ---- 設定・フォルダ・ファイル ----

    def _setting_problems(self, key: str, value, current: bool = False) -> list[str]:
        v = str(value)
        if key == "srim_dir":
            return check_srim_dir(Path(v)) if v else []
        if key == "work_dir":
            return validate_work_dir(v) if v else [i18n.t("settings.err.work_dir_empty")]
        if key == "out_dir":
            if not v:
                return [i18n.t("settings.err.out_dir_empty")]
            return [i18n.t("settings.err.out_dir_not_folder")] if Path(v).exists() and not Path(v).is_dir() else []
        if key == "theme":
            return [] if v in THEMES else [i18n.t("settings.err.theme")]
        if key == "ed_policy":
            return [] if v in POLICIES else [i18n.t("settings.err.ed_policy")]
        if key == "no_draw":
            return [] if v.lower() in ("true", "false") else [i18n.t("settings.err.no_draw")]
        if key == "motion":
            return [] if v in MOTIONS else [i18n.t("settings.err.motion")]
        if key == "power_warn":
            if not v:
                return []
            try:
                x = _float(v, "")
            except _Reject:
                x = float("nan")
            return [] if x == x and 0 < x < 1e6 else [i18n.t("settings.err.power_warn")]
        return [i18n.t("settings.err.unchangeable")]

    @Slot(str, "QVariant", result="QVariantList")
    def setSetting(self, key: str, value) -> list:
        v = str(value if value is not None else "").strip()
        if key not in SETTING_KEYS:
            return [i18n.t("settings.err.unchangeable")]
        if key == "out_dir" and self._practice is not None:
            return [i18n.t("settings.err.out_dir_practice")]
        if key == "language":        # 画面の言語は再起動まで変えない（保存だけ）
            if v not in i18n.offered():
                return [i18n.t("settings.err.language")]
            self._cfg.language = v
            self._save_config()
            self.languagePendingChanged.emit()
            self.settingsChanged.emit()
            return []
        problems = self._setting_problems(key, v)
        if problems:
            return problems
        if key == "theme":
            self.themeMode = v
            return []
        if key == "power_warn":      # 空なら比べない（既定）。数を入れたときだけ「目安を超えています」を出す
            self._cfg.power_warn_W_cm2 = _float(v, "") if v else None
            self._save_config()
            self._analysis.sync()
            self._compare.sync()
            self.settingsChanged.emit()
            return []
        if key == "no_draw":
            on = v.lower() == "true"
            if on and not self._cfg.no_draw:   # 入れ直したら確かめ直す（前回の食い違いを持ち越さない）
                nodraw.forget_verdict(config_dir() / nodraw.CHECK_FILE, nodraw.identity(resolve_srim_dir(self._cfg)))
            self._cfg.no_draw = on
            self._save_config()
            self._speeds_cache = None
            self.noDrawChanged.emit()
            self._refresh()          # 見積もり済みかどうかは、止めたとき・止めないときの速さで変わる
            self._run.changed.emit()
            return []
        setattr(self._cfg, key, v)
        self._save_config()
        if key == "motion":
            self.motionChanged.emit()
        if key == "srim_dir":
            self._refresh_srim()
            self._atomdata = self._try_load_atomdata() or self._atomdata
            self._params = None
            self.refreshResults()
        elif key == "out_dir":
            self.refreshResults()
        elif key == "ed_policy":
            self._sync_selection()
        self.settingsChanged.emit()
        return []

    languagePending = Property(bool, lambda s: i18n.usable(s._cfg.language) not in ("", i18n.current()),
                               notify=languagePendingChanged)

    @Slot(result=str)
    def restartApp(self) -> str:
        """言語の切り替えのための再起動。計算中・練習中は断る。返り値は断る理由（成功は空）。"""
        if (reason := self.busy_reason()):
            return reason
        if self.practice_active():
            return i18n.t("settings.restart.practice")
        if not self._save():
            return i18n.t("settings.restart.save_failed")
        # -P：作業フォルダを sys.path の先頭に入れない（同名の srim_studio を読み込ませない）
        if not _spawn_restart(["-P", "-m", "srim_studio.cli", *sys.argv[1:]]):
            return i18n.t("settings.restart.failed")
        QCoreApplication.quit()
        return ""

    # ---- SRIM を取り込む（R31） ----

    srimImport = Property("QVariant", lambda s: dict(s._import), notify=srimImportChanged)

    def _set_import(self, **kw) -> None:
        self._import = {**self._import, **kw}
        self.srimImportChanged.emit()

    @Slot()
    def refreshSrimCandidates(self) -> None:
        try:
            cands = self._find_candidates()
        except Exception:  # noqa: BLE001  探せなくても、選ぶ…は使える
            cands = []
        self._set_import(candidates=cands)

    @Slot(str, result=str)
    def importSrim(self, path: str) -> str:
        """path（SRIM のフォルダか .zip）を取り込み、終わったら SRIM の場所をそこにする。結果は srimImport に出す。"""
        path = str(path or "").strip()
        if not path:
            return ""
        if self._import["state"] == "running":
            return i18n.t("settings.import.busy")
        if self._run._state != "idle":
            msg = i18n.t("settings.import.run_busy")
            self._set_import(state="failed", text=msg)
            return msg
        self._set_import(state="running", text=i18n.t("settings.import.running", path=path), done=0, total=0)
        self._async.submit(import_srim, path, lambda d, t: self._importProgress.emit(d, t),
                           on_done=self._import_done, on_error=self._import_failed)
        return ""

    def _on_import_progress(self, done: int, total: int) -> None:
        if self._import["state"] == "running":
            self._set_import(done=done, total=total)

    def _import_done(self, res: dict) -> None:
        problems = self.setSetting("srim_dir", res["path"])
        if problems:
            self._set_import(state="failed", text=i18n.t("settings.import.unusable", problems=" / ".join(problems)))
            return
        self._set_import(state="done", text=i18n.tn("settings.import.done", res["files"]))
        self.refreshSrimCandidates()

    def _import_failed(self, e) -> None:
        text = str(e) if isinstance(e, SrimImportError) else i18n.t("settings.import.failed", reason=e)
        self._set_import(state="failed", text=text)

    @Slot(str, str, result=str)
    def pickFolder(self, title: str, start: str) -> str:
        return _dialog_folder(title, start) or ""

    @Slot(str, str, result=str)
    def pickFile(self, title: str, name_filter: str) -> str:
        return _dialog_file(title, name_filter) or ""

    def _allowed_roots(self) -> list[str]:
        roots = [self._cfg.out_dir, *self.ws.result_dirs, *[str(r.path) for r in self._results.values()]]
        return [os.path.realpath(r) for r in roots if r]

    @staticmethod
    def _inside(path: str, root: str) -> bool:
        try:
            return os.path.commonpath([os.path.normcase(path), os.path.normcase(root)]) == os.path.normcase(root)
        except ValueError:     # 別のドライブ
            return False

    @Slot(str, result=str)
    def openFolder(self, path: str) -> str:
        if not path:
            return i18n.t("backend.folder.none")
        real = os.path.realpath(path)
        if not any(self._inside(real, r) for r in self._allowed_roots()):
            return i18n.t("backend.folder.outside")
        if not os.path.isdir(real):
            return i18n.t("backend.folder.not_found")
        try:
            _open_path(real)
        except OSError as e:
            return i18n.t("backend.folder.open_failed", reason=e.strerror or e)
        return ""

    @Slot(str)
    def copyText(self, text: str) -> None:
        if QGuiApplication.instance() is not None:
            QGuiApplication.clipboard().setText(text)

    # ---- TRIM.IN・バッチ ----

    @Slot(str, result=str)
    def importTrimIn(self, path: str) -> str:
        if self._atomdata is None:
            return i18n.t("calc.err.trim_in_needs_srim")
        try:
            text = Path(path).read_text(encoding="cp932", errors="replace")
            spec = spec_from_trim_in(text, self._atomdata)
        except OSError as e:
            return i18n.t("calc.err.trim_in_open", error=e.strerror or e)
        except (ValueError, KeyError) as e:
            return i18n.t("calc.err.trim_in_read", error=e)
        ws, now = self.ws, _now_iso()
        mid, bid, cid = new_id("m"), new_id("b"), new_id("c")
        layers = [LayerSpec(Material.from_dict(ly["material"]), float(ly["width_A"]) / 1e4) for ly in spec.layers]
        name = "/".join(ly.material.name for ly in layers)

        def fn():
            ws.materials[mid] = MaterialObj(mid, name, layers, "", now)
            ws.beams[bid] = BeamObj(bid, spec.ion, spec.ion_mass, spec.energy_keV, spec.angle_deg, now)
            ws.calcs[cid] = CalcObj(cid, mid, bid, spec.n_ions, spec.calc, list(spec.disk), spec.split, "draft", now,
                                    None, "TRIM.IN")
        self._commit(i18n.t("calc.history.import"), [], fn)
        self._search["calc"] = ""
        self._rebuild_rows()
        self._set_selection("calc", [cid])
        self._notify_ok(i18n.t("calc.notice.trim_in_done"), "success", "undo")
        return ""

    @Slot(str, "QVariantList", result=str)
    def exportBatch(self, path: str, calc_ids: list) -> str:
        ws = self.ws
        calcs = [ws.calcs[str(i)] for i in calc_ids if str(i) in ws.calcs]
        if not calcs:
            return i18n.t("calc.err.export_none")
        try:
            specs = [to_jobspec(c, ws, n) for c, n in zip(calcs, unique_job_names(calcs, ws))]
        except KeyError:
            return i18n.t("calc.err.missing")
        if self._atomdata is not None:
            errs = validate_batch(specs, self._atomdata)
            if errs:
                return "\n".join(errs)
        try:
            save_batch(path, specs)
        except OSError as e:
            return i18n.t("calc.err.export", error=e.strerror or e)
        self._notify(i18n.tn("calc.notice.exported", len(specs)), "success")
        return ""

    # ---- 非同期の更新 ----

    @Slot()
    def refreshResults(self) -> None:
        """出力先と取り込んだフォルダの結果を読み直す（別のスレッドで）。読み終わる前に作業が替わった（練習に入った・出た）
        ときは、読んだ結果をいまの作業に入れない（本人の結果は預かっている方へ入れる）。新しい読み直しを始めたら古い方は捨てる。"""
        dirs = [Path(self._cfg.out_dir), *map(Path, self.ws.result_dirs)] if self._cfg.out_dir else \
            list(map(Path, self.ws.result_dirs))
        ws = self.ws
        self._scan_token += 1
        token = self._scan_token
        self._scan_latest[id(ws)] = token

        def done(payload):
            results, problems = payload
            if self._scan_latest.get(id(ws)) != token:
                return                      # 同じ作業で、あとから始めた読み直しがある
            if ws is not self.ws:
                if self._practice is not None and self._practice["ws"] is ws:
                    self._practice["results"] = {r.id: r for r in results}
                    self._practice["problems"] = problems
                return
            self._results = {r.id: r for r in results}
            self._result_problems = problems
            self._rebuild_rows()
            self._sync_selection()
            if problems:
                self._notify(i18n.tn("backend.results.unreadable", len(problems), reason=problems[0]), "danger")
            self.resultsRefreshed.emit()

        def failed(e):
            self._notify(i18n.t("backend.results.folder_failed", reason=e), "danger")
            self.resultsRefreshed.emit()
        self._async.submit(scan_results, dirs, self._atomdata, on_done=done, on_error=failed)

    @Slot()
    def refreshCitations(self) -> None:
        subset = {k: v for k, v in self._sources.items() if v.doi}

        def done(out):
            n = sum(1 for k, v in out.items() if v is not subset[k])
            self._sources.update(out)
            if n:
                self._notify(i18n.tn("backend.citations.updated", n), "success")
            else:
                self._notify(i18n.t("backend.citations.none"), "danger")
            self._sync_selection()
            self.citationsRefreshed.emit(n)

        def failed(e):
            self._notify(i18n.t("backend.citations.failed", reason=e), "danger")
            self.citationsRefreshed.emit(0)
        self._notify(i18n.t("backend.citations.fetching"))
        self._async.submit(refresh_all, subset, on_done=done, on_error=failed)

    @Slot()
    def shutdown(self) -> None:
        """窓を閉じるとき。実行中なら止めて TRIM.exe を残さず、計算の状態を確定してから保存する。"""
        self._seq.shutdown()
        self._degraders.shutdown()
        self._run.shutdown()
        self._save()
        self._save_config()

    # ---- コマンド ----

    def _sel_ids(self) -> list[str]:
        return [i for i in self._sel[self._kind] if self._exists(self._kind, i)]

    def _sel_title(self) -> str:
        ids = self._sel_ids()
        if not ids:
            return ""
        if len(ids) > 1:
            return i18n.tn("commands.selected_count", len(ids))
        if self._kind == "result":
            return self._results[ids[0]].title
        return self._label_for(self._kind, ids[0])

    def _atom_focus(self):
        f = self._focus
        if self._kind == "material" and len(f) >= 4 and len(self._sel_ids()) == 1:
            return f[1], f[2], f[3]
        return None

    def _has_unapplied_rec(self) -> bool:
        ids = self._sel_ids()
        if self._kind != "material" or len(ids) != 1:
            return False
        for ly in self.ws.materials[ids[0]].layers:
            recs = self._recs(ly.material)
            for a in ly.material.atoms:
                r = recs.get(a.symbol)
                if r and r.record is not None and r.record.value_eV != a.e_d:
                    return True
        return False

    def _first_selected(self, kind: str) -> list[str]:
        ids = [i for i in self._sel[kind] if self._exists(kind, i)]
        if ids:
            return ids
        return [next(iter(getattr(self.ws, "materials" if kind == "material" else "beams")), "")][:1] \
            if getattr(self.ws, "materials" if kind == "material" else "beams") else []

    def _cmd_create_calcs(self) -> str:
        ms, bs = self._first_selected("material"), self._first_selected("beam")
        if not ms or not bs:
            return i18n.t("calc.err.need_both")
        return "" if self.createCalcs(ms, bs) else i18n.t("calc.err.create_failed")

    def _cmd_import(self) -> str:
        p = _dialog_file(i18n.t("calc.dialog.trim_in_title"), i18n.t("calc.dialog.trim_in_filter"))
        return self.importTrimIn(p) if p else ""

    def _cmd_export(self) -> str:
        p = _dialog_save(i18n.t("calc.dialog.batch_title"), i18n.t("calc.dialog.batch_filter"))
        return self.exportBatch(p, self._sel_ids()) if p else ""

    def _cmd_load_results(self) -> str:
        p = _dialog_folder(i18n.t("commands.result.load_title"), self._cfg.out_dir)
        if not p:
            return ""
        if p not in self.ws.result_dirs:
            self.ws.result_dirs.append(p)
            self._save()
        self.refreshResults()
        return ""

    def _cmd_folder_setting(self, key: str, title: str) -> str:
        p = _dialog_folder(title, getattr(self._cfg, key))
        return "\n".join(self.setSetting(key, p)) if p else ""

    def _cmd_toggle_theme(self) -> str:
        cur = self._cfg.theme
        if cur == "system":
            app = QGuiApplication.instance()
            from PySide6.QtCore import Qt
            dark = app is not None and app.styleHints().colorScheme() == Qt.ColorScheme.Dark
            cur = "dark" if dark else "light"
        self.themeMode = "light" if cur == "dark" else "dark"
        return ""

    def _cmd_pick_ed(self) -> str:
        a = self._atom_focus()
        if a:
            self.edPickerRequested.emit(a[2])
        return ""

    def _register_commands(self) -> None:
        R = self.registry.register
        T = i18n.t
        has_sel = lambda s: bool(s._sel_ids())  # noqa: E731
        sel_title = lambda s: s._sel_title()  # noqa: E731
        R(Command("sel.duplicate", T("commands.sel.duplicate"), "selection", ("Ctrl", "D")), has_sel,
          lambda: "" if self.duplicate(self._kind, self._sel_ids()) else T("commands.sel.duplicate_failed"),
          label=lambda s: T("commands.sel.duplicate_named", title=sel_title(s)) if s._kind in ("material", "beam") else T("commands.sel.duplicate_as_new"))
        R(Command("sel.createCalc", T("commands.sel.create_calc"), "selection"),
          lambda s: s._kind == "material" and has_sel(s), self._cmd_create_calcs)
        R(Command("sel.createCalcBeam", T("commands.sel.create_calc_beam"), "selection"),
          lambda s: s._kind == "beam" and has_sel(s), self._cmd_create_calcs)
        R(Command("sel.applyRec", T("commands.sel.apply_rec"), "selection"), lambda s: s._has_unapplied_rec(),
          lambda: self.applyRecommendations(self._sel_ids()[0]))
        R(Command("sel.pickEd", T("commands.sel.pick_ed"), "selection"), lambda s: s._atom_focus() is not None,
          self._cmd_pick_ed, label=lambda s: T("commands.sel.pick_ed_named", atom=s._atom_focus()[2]))
        R(Command("sel.delete", T("commands.sel.delete"), "selection", ("Delete",), danger=True), has_sel,
          lambda: self.remove(self._kind, self._sel_ids()),
          label=lambda s: (T("commands.sel.delete_named", title=sel_title(s)) if s._kind != "result" else T("commands.sel.remove_result", title=sel_title(s))))
        R(Command("run.estimate", T("commands.run.estimate"), "calc", hint=T("commands.run.estimate_hint")),
          lambda s: s._kind == "calc" and has_sel(s) and s._run.state == "idle",
          lambda: self._run.estimate(self._sel_ids()),     # 断られた理由も知らせる（Ctrl+E で黙って何も起きない、を作らない）
          label=lambda s: i18n.tn("commands.run.estimate_n", len(s._sel_ids())))
        R(Command("run.start", T("commands.run.start"), "calc", ("Ctrl", "Enter"), hint=T("commands.run.start_hint")),
          lambda s: s._kind == "calc" and has_sel(s) and (s._run.state == "idle" or s._seq._queue is not None),
          lambda: self._seq.runBatches(self._sel_ids()), label=lambda s: i18n.tn("commands.run.start_n", len(s._sel_ids())))
        R(Command("seq.runAll", T("commands.seq.run_all"), "calc", ("Ctrl", "R"), hint=T("commands.seq.run_all_hint")),
          lambda s: s._run.state == "idle" or s._seq._queue is not None, lambda: self._seq.runAll())
        R(Command("seq.estimate", T("commands.seq.estimate"), "calc", ("Ctrl", "E"), hint=T("commands.seq.estimate_hint")),
          lambda s: s._run.state == "idle", lambda: self._seq.estimateAll())
        R(Command("seq.new", T("commands.seq.new"), "create", ("Ctrl", "N")), lambda s: True,
          lambda: "" if self.newSequence() else T("commands.create_failed"))
        R(Command("seq.add", T("commands.seq.add"), "calc"),
          lambda s: s._kind == "calc" and has_sel(s), lambda: self._seq.addToSequence(self._sel_ids()) or "")
        R(Command("seq.group", T("commands.seq.group"), "calc", ("Ctrl", "G")),
          lambda s: s._kind == "calc" and has_sel(s), lambda: "" if self._seq.groupBatches(self._sel_ids()) else T("commands.seq.group_failed"))
        R(Command("run.cancel", T("commands.run.cancel"), "calc", danger=True, confirm=True), lambda s: s._run.state == "running",
          lambda: self._run.cancel() or "")
        R(Command("calc.export", T("commands.calc.export"), "calc", hint=T("commands.calc.export_hint")),
          lambda s: s._kind == "calc" and has_sel(s), self._cmd_export)
        R(Command("create.material", T("commands.create.material"), "create"), lambda s: True,
          lambda: "" if self.create("material") else T("commands.create_failed"))
        R(Command("create.beam", T("commands.create.beam"), "create"), lambda s: True,
          lambda: "" if self.create("beam") else T("commands.create_failed"))
        R(Command("create.calc", T("commands.create.calc"), "create"), lambda s: True, self._cmd_create_calcs)
        R(Command("create.import", T("commands.create.import"), "create"), lambda s: True, self._cmd_import)
        R(Command("result.load", T("commands.result.load"), "result"), lambda s: True, self._cmd_load_results)
        for n, k in enumerate(("material", "beam", "calc", "sequence")):
            R(Command(f"nav.{k}", T(f"commands.nav.{k}"), "nav", ("Alt", str(n + 1)), hint=T("commands.nav.step_hint")), lambda s: True,
              lambda n=n: setattr(self, "step", n) or "")
        R(Command("mode.setup", T("commands.mode.setup"), "nav", ("Ctrl", "1"), hint=T("commands.mode.hint")), lambda s: True,
          lambda: setattr(self, "mode", "setup") or "")
        R(Command("nav.result", T("commands.mode.analysis"), "nav", ("Ctrl", "2"), hint=T("commands.mode.hint")), lambda s: True,
          lambda: setattr(self, "mode", "analysis") or "")
        R(Command("view.inspector", T("commands.view.inspector"), "view", ("Ctrl", "I")), lambda s: True,
          lambda: self.toggleInspector() or "")
        R(Command("view.settings", T("commands.view.settings"), "settings", ("Ctrl", ",")), lambda s: True,
          lambda: self.settingsRequested.emit() or "")
        R(Command("settings.language", "Language / 言語", "settings"),  # i18n: keep 2 言語を並べた固定の名前。訳さない
          lambda s: i18n.choice_open(), self._cmd_language)
        R(Command("view.nextPalette", T("commands.view.next_palette"), "view", hint=T("commands.view.next_palette_hint")), lambda s: True,
          lambda: self.nextPalette() or "")
        for p in PALETTES:
            R(Command("view.palette." + p["id"], T("commands.view.palette", name=palette_name(p["id"])), "view", hint=palette_source(p["id"])), lambda s: True,
              lambda pid=p["id"]: self.setPalette(pid) or "")
        R(Command("view.toggleTheme", T("commands.view.toggle_theme"), "view", hint=T("commands.view.toggle_theme_hint")), lambda s: True,
          self._cmd_toggle_theme)
        R(Command("view.togglePane", T("commands.view.close_pane"), "view", ("Ctrl", "B")), lambda s: True,
          lambda: setattr(self, "leftCollapsed", not self.leftCollapsed) or "",
          label=lambda s: T("commands.view.open_pane") if s.leftCollapsed else T("commands.view.close_pane"))
        R(Command("settings.srim", T("commands.settings.srim"), "settings"), lambda s: True,
          lambda: self._cmd_folder_setting("srim_dir", T("commands.settings.srim_title")))
        R(Command("settings.out", T("commands.settings.out"), "settings"), lambda s: True,
          lambda: self._cmd_folder_setting("out_dir", T("commands.settings.out_title")))
        register_analysis_commands(self)
        R(Command("settings.citations", T("commands.settings.citations"), "settings", hint=T("commands.settings.citations_hint")),
          lambda s: True, lambda: self.refreshCitations() or "")
        # チュートリアル（docs/design/tutorial.md）。入り口は右上の札・設定・ここ
        R(Command("tutorial.resume", T("commands.tutorial.resume"), "settings", hint=T("commands.tutorial.resume_hint")),
          lambda s: not s._tour._active, lambda: self._tour.resume())
        R(Command("tutorial.suspend", T("commands.tutorial.suspend"), "settings", hint=T("commands.tutorial.suspend_hint")),
          lambda s: s._tour._active, lambda: self._tour.suspend() or "")

    def _titles(self, kind: str) -> list[tuple[str, str]]:
        ws = self.ws
        if kind == "material":
            return [(m.id, m.name) for m in ws.materials.values()]
        if kind == "beam":
            return [(b.id, self._label_for("beam", b.id)) for b in ws.beams.values()]
        if kind == "calc":
            return [(c.id, self._calc_title(c)) for c in ws.calcs.values()]
        return [(r.id, r.title) for r in self._results.values() if r.id not in ws.hidden_results]

    def _object_items(self, query: str, limit: int = 8) -> list[dict]:
        out = [{"id": f"open|{kind}|{i}", "text": i18n.t("commands.found.open", title=title), "keys": [],
                "hint": i18n.t(f"shell.kind.{kind}"), "danger": False, "confirm": False}
               for kind in KINDS for i, title in self._titles(kind) if matches([title], query)]
        out += [{"id": f"seqopen|{s.id}", "text": i18n.t("commands.found.open_sequence", title=s.title), "keys": [],
                 "hint": i18n.t("commands.found.sequence_kind"), "danger": False, "confirm": False}
                for s in self.ws.sequences.values() if matches([s.title, i18n.t("commands.found.sequence_kind")], query)]
        return out[:limit]

    def _recent_items(self) -> list[dict]:
        out = []
        for kind, i in self.ws.recent:
            if kind not in KINDS or not self._exists(kind, i):
                continue
            title = (self._results[i].title if kind == "result" else self._label_for(kind, i))
            if kind in ("calc", "result"):
                dt = (self.ws.calcs[i].created_at if kind == "calc" else self._results[i].created_at)
                try:
                    d = datetime.fromisoformat(dt)
                    stamp = i18n.t("commands.found.stamp", month=d.month, day=d.day)
                except ValueError:
                    stamp = ""
                out.append({"id": f"dup|{kind}|{i}", "text": i18n.t("commands.found.duplicate", title=title, stamp=stamp), "keys": [],
                            "hint": i18n.t(f"shell.kind.{kind}"), "danger": False, "confirm": False})
            else:
                out.append({"id": f"open|{kind}|{i}", "text": i18n.t("commands.found.open", title=title), "keys": [],
                            "hint": i18n.t(f"shell.kind.{kind}"), "danger": False, "confirm": False})
            if len(out) >= 5:
                break
        return out

    @Slot(str, result="QVariantList")
    def commands(self, query: str) -> list:
        return self.registry.available(self, query, selection_title=i18n.t("commands.selection_title", title=self._sel_title()) if self._sel_ids() else "",
                                       extra={"recent": self._recent_items(),
                                              "found": self._object_items(query) if query.strip() else []})

    @Slot(str, result=str)
    def runCommand(self, command_id: str) -> str:
        if command_id.startswith("seqopen|"):
            sid = command_id.split("|", 1)[1]
            reason = "" if sid in self.ws.sequences else i18n.t("commands.not_found")
            if not reason:
                self.mode = "setup"
                self._seq.openTab(sid)
        elif command_id.startswith(("open|", "dup|")):
            op, kind, id_ = command_id.split("|", 2)
            if kind not in KINDS or not self._exists(kind, id_):
                reason = i18n.t("commands.not_found")
            elif op == "open":
                self._search[kind] = ""
                self._rebuild_rows()
                self._set_selection(kind, [id_])
                reason = ""
            else:
                reason = "" if self.duplicate(kind, [id_]) else i18n.t("commands.sel.duplicate_failed")
        else:
            reason = self.registry.run(self, command_id)
        if reason:
            self._notify(reason, "danger")
        return reason

    @Slot(str, result=bool)
    def qmlExists(self, rel: str) -> bool:
        """QML ディレクトリの中にその QML があるか（Main.qml が、まだ無い種類の画面を空にするため）。"""
        p = (QML_DIR / rel).resolve()
        return p.is_file() and QML_DIR.resolve() in p.parents

    @Slot(str, result=str)
    def searchOf(self, kind: str) -> str:
        return self._search.get(kind, "")

    @Slot(str, result=str)
    def sortOf(self, kind: str) -> str:
        return self._sort.get(kind, "")
