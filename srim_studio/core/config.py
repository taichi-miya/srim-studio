"""利用者設定（%LOCALAPPDATA%\\SRIMStudio\\config.json）。"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .. import i18n
from .messages import coded
from ..i18n import LANGUAGES
from .appdata import APP_DIR_NAME, app_dir
from .platform import WorkDirError, default_work_dir, is_ansi_path, physical_cores

# SRIM の場所の環境変数
ENV_SRIM_DIR = "SRIM_STUDIO_SRIM_DIR"
PANE_WIDTH_MIN, PANE_WIDTH_MAX = 120, 1600   # 設定に残すペインの幅の範囲（画面では Theme の最小・最大と窓の幅でさらに絞る）


def config_dir() -> Path:
    return app_dir()


def env_srim_dir() -> str:
    """環境変数で指定された SRIM の場所。無ければ空。"""
    return os.environ.get(ENV_SRIM_DIR) or ""


def config_path() -> Path:
    return config_dir() / "config.json"


def _default_work_dir() -> str:
    try:
        return str(default_work_dir())
    except WorkDirError:
        return ""  # check / validate_work_dir が日本語で知らせる


def _default_out_dir() -> str:
    # Documents は OneDrive 配下のことがあるので使わない
    base = os.environ.get("USERPROFILE") or str(Path.home())
    return str(Path(base) / APP_DIR_NAME / "results")


def _default_workers() -> int:
    return max(1, physical_cores() - 1)


@dataclass
class Config:
    srim_dir: str = ""
    work_dir: str = field(default_factory=_default_work_dir)
    out_dir: str = field(default_factory=_default_out_dir)
    workers: int = field(default_factory=_default_workers)
    ed_policy: str = "element_only"
    theme: str = "system"  # "system" | "light" | "dark"
    palette: str = "cherenkov"   # 配色（遊び要素）：Theme の palettes.js の id か "cherenkov"（標準）
    left_collapsed: bool = False
    # 左（履歴）と右（インスペクター・参照の欄）の幅。つまみで変える。0 は既定（Theme の collectionWidth・inspectorWidth）
    left_pane_width: int = 0
    right_pane_width: int = 0
    # 動き："full"（動かす。既定）| "reduce"（減らす）。待ちの印は Windows の「アニメーション効果」に関係なく回す（本人 2026-12-15）。
    # 前の版の "system"（Windows どおり）は読み込むときに "full" にする（既定のまま保存された値と見分けられないため）
    motion: str = "full"
    no_draw: bool = True   # 描画を止めて高速化（R30）。自己確認で食い違えば自動で使わない
    srim_usage_tol_at_pct: float = 0.5   # 同じ組成で SRIM を使った論文（R37）と見なす、元素ごとの at% の差の上限
    # 合金の微量元素（この at% 以下で E_d の記録が無いもの）に母相のおすすめの E_d を流用する（本人決定 2026-12-11）。0 で使わない
    ed_trace_max_at_pct: float = 1.0
    # ビームの出力密度 P＝E·φ の目安 [W/cm²]。None（既定）なら比べない（研究室ではほとんど考えない。本人 2026-12-12）。
    # 入れたときだけ、照射の計画で「目安を超えています」を出す
    power_warn_W_cm2: float | None = None
    # 引用リストのソフトウェアの行（R37）。URL は公開時に確かめる（TODO: confirm at publication）
    software_credit: str = "SRIM Studio, https://github.com/taichi-miya/srim-studio"
    export_format: str = "excel_png"   # 分析の「書き出す」で最後に選んだ形式（core/export_set.FORMATS の id）
    language: str = ""   # 表示言語（"ja" | "en" | "ko" | "zh"）。空は未選択（設定ファイルが無い初回か、未選択のまま保存したもの）


def load_config() -> Config:
    try:
        data = json.loads(config_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Config()   # ファイルが無い＝初回（language は空）
    except (OSError, ValueError):
        data = None
    if not isinstance(data, dict):
        return Config(language="ja")   # ファイルはあるが壊れている＝既存の利用者
    kinds = {"srim_dir": str, "work_dir": str, "out_dir": str, "workers": int, "ed_policy": str, "theme": str, "palette": str,
             "left_collapsed": bool, "left_pane_width": int, "right_pane_width": int, "no_draw": bool, "motion": str, "srim_usage_tol_at_pct": (int, float), "software_credit": str, "export_format": str, "language": str,
             "ed_trace_max_at_pct": (int, float), "power_warn_W_cm2": (int, float)}
    kw = {k: v for k, v in data.items()
          if k in kinds and isinstance(v, kinds[k]) and (kinds[k] is bool or not isinstance(v, bool))}
    if kw.get("language") not in (*LANGUAGES, ""):
        kw["language"] = "ja"   # 既存の設定に language が無い・不正なら ja（初回の選択画面を出さない）
    # "" は未選択のまま（選択を隠していた版や、窓を出せなかった回に保存したもの。次に選択を出す版で初回の窓を出す）
    if kw.get("motion") == "system":
        kw["motion"] = "full"
    if kw.get("motion") not in (None, "reduce", "full"):
        kw.pop("motion")
    if kw.get("theme") not in (None, "system", "light", "dark"):
        kw.pop("theme")
    if "srim_usage_tol_at_pct" in kw:
        kw["srim_usage_tol_at_pct"] = float(kw["srim_usage_tol_at_pct"])
        if not 0 <= kw["srim_usage_tol_at_pct"] <= 10:
            kw.pop("srim_usage_tol_at_pct")
    if "ed_trace_max_at_pct" in kw:
        kw["ed_trace_max_at_pct"] = float(kw["ed_trace_max_at_pct"])
        if not 0 <= kw["ed_trace_max_at_pct"] <= 5:
            kw.pop("ed_trace_max_at_pct")
    if "power_warn_W_cm2" in kw:
        kw["power_warn_W_cm2"] = float(kw["power_warn_W_cm2"])
        if not (0 < kw["power_warn_W_cm2"] < 1e6):
            kw.pop("power_warn_W_cm2")
    for k in ("left_pane_width", "right_pane_width"):
        if k in kw and not (kw[k] == 0 or PANE_WIDTH_MIN <= kw[k] <= PANE_WIDTH_MAX):
            kw.pop(k)
    if kw.get("workers", 1) < 1:
        kw.pop("workers", None)
    return Config(**kw)


def unchosen_language() -> str:
    """言語をまだ選んでいない（language が空の）人の言語。アプリの初回の窓の初期選択と CLI が同じ物を使う。
    設定ファイルがある人は、選択を隠していた版を日本語で使ってきたので日本語。無ければ Windows の表示言語。隠した言語は返さない。"""
    return i18n.usable("ja" if config_path().exists() else i18n.detect_system_language())


def save_config(c: Config) -> None:
    p = config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(asdict(c), ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def default_srim_dir() -> Path | None:
    """「SRIM を取り込む」で写した SRIM（%LOCALAPPDATA%\\SRIMStudio\\SRIM-2013）。無ければ None。"""
    p = config_dir() / "SRIM-2013"
    return p if (p / "TRIM.exe").is_file() else None


def resolve_srim_dir(c: Config, arg: str | None = None) -> Path | None:
    """優先順位: 引数 > 環境変数 SRIM_STUDIO_SRIM_DIR > 設定 > 取り込んだ SRIM。
    どれも無ければ None。"""
    v = arg or env_srim_dir() or c.srim_dir
    return Path(v) if v else default_srim_dir()


def validate_work_dir(path) -> list[str]:
    """作業フォルダとして不適切な理由（日本語）。空なら問題なし。"""
    p = Path(path)
    out = []
    if not is_ansi_path(p):
        out.append(coded("run.config.not_ansi"))
    norm = os.path.normcase(os.path.abspath(p))
    roots = [os.path.normcase(os.path.abspath(r)) for r in
             (os.environ.get(k) for k in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")) if r]
    under = any(norm == r or norm.startswith(r + os.sep) for r in roots)
    if under or any(part.lower().startswith("onedrive") for part in p.parts):
        out.append(coded("run.config.onedrive"))
    return out
