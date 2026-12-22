"""SRIM の SR Module（SRModule.exe）で阻止能・飛程の表を作り、読む（Qt 非依存）。

ディグレーダーで使う：遮蔽（厚い Ta など）が本当にイオンを止めるかの確認（射影飛程＋縦の広がり × k と厚さの比較）と、
箔を抜けたあとのエネルギーの見積もり（CSDA：dx = dE / (S_e + S_n) を積分）。
SRModule.exe は TRIM と同じ VB5 の実行ファイルなので、作業フォルダに SR Module を写し、MSVBVM50.DLL を置いて走らせる。
"""
from __future__ import annotations

import re
import shutil
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .messages import CodedError
from .trimin import NL, ascii_name

SR_DIR = "SR Module"
OUT_NAME = "SR_OUT.txt"
TIMEOUT_S = 60
E_MIN_KEV = 10.0
_LOCK = threading.Lock()
_CACHE: dict[tuple, "StoppingTable"] = {}

_E_UNIT = {"eV": 1e-3, "keV": 1.0, "MeV": 1e3, "GeV": 1e6}
_L_UNIT = {"A": 1e-4, "um": 1.0, "mm": 1e3, "m": 1e6, "km": 1e9}
_ROW = re.compile(r"^\s*([\d.]+)\s+(eV|keV|MeV|GeV)\s+([\d.Ee+-]+)\s+([\d.Ee+-]+)\s+([\d.]+)\s+(A|um|mm|m|km)\s+"
                  r"([\d.]+)\s+(A|um|mm|m|km)\s+([\d.]+)\s+(A|um|mm|m|km)\s*$")


class SRModuleError(CodedError):
    """SR Module の失敗。コード（saved.run.sr.*）を運ぶ（ディグレーダーの計算の失敗として c.error に入る）。"""


@dataclass(frozen=True)
class StoppingTable:
    """SR Module の表。エネルギー [keV]、阻止能 [keV/µm]、長さ [µm]。"""
    energy_keV: np.ndarray
    se: np.ndarray
    sn: np.ndarray
    range_um: np.ndarray
    long_strag_um: np.ndarray
    lat_strag_um: np.ndarray

    def at(self, energy_keV: float, col: str) -> float:
        """対数エネルギーで線形補間（表の外は端の値）。"""
        y = getattr(self, col)
        return float(np.interp(np.log(energy_keV), np.log(self.energy_keV), y))

    def residual_energy(self, energy_keV: float, thickness_um: float) -> float:
        """厚さ thickness_um を直進したあとのエネルギー（CSDA）[keV]。止まれば 0。"""
        if thickness_um <= 0:
            return float(energy_keV)
        e = self.energy_keV[self.energy_keV <= energy_keV]
        e = np.append(e, energy_keV) if e.size == 0 or e[-1] < energy_keV else e
        if e.size < 2:
            return 0.0
        grid = np.unique(np.concatenate([np.geomspace(e[0], energy_keV, 2000), e]))
        s = np.array([self.at(x, "se") + self.at(x, "sn") for x in grid])
        inv = 1.0 / s
        path = np.concatenate([[0.0], np.cumsum((inv[1:] + inv[:-1]) / 2 * np.diff(grid))])   # L(E) − L(E_min) [µm]
        target = path[-1] - thickness_um
        if target <= 0:
            return 0.0
        return float(np.interp(target, path, grid))


def parse_output(text: str) -> StoppingTable:
    rows = []
    for ln in text.splitlines():
        m = _ROW.match(ln)
        if m:
            g = m.groups()
            rows.append((float(g[0]) * _E_UNIT[g[1]], float(g[2]), float(g[3]), float(g[4]) * _L_UNIT[g[5]],
                         float(g[6]) * _L_UNIT[g[7]], float(g[8]) * _L_UNIT[g[9]]))
    if len(rows) < 2:
        raise SRModuleError("run.sr.no_table")
    if not re.search(r"Stopping Units =\s*keV/micron", text):
        raise SRModuleError("run.sr.units")
    a = np.array(rows, dtype=float)
    return StoppingTable(*(a[:, i] for i in range(6)))


def sr_in(ion_z: int, ion_mass: float, density: float, atoms: list, e_max_keV: float, gas: bool = False) -> str:
    """atoms は TargetAtom の並び（stoich・mass・z・symbol を使う）。阻止能の単位は 2（keV/µm）、補正 1（なし）。"""
    lines = ["---Stopping/Range Input Data (Number-format: Period = Decimal Point)", "---Output File Name",
             f'"{OUT_NAME}"', "---Ion(Z), Ion Mass(u)", f"{ion_z}   {ion_mass!r}",
             "---Target Data: (Solid=0,Gas=1), Density(g/cm3), Compound Corr.",
             f"{1 if gas else 0}    {float(density)!r}    1", "---Number of Target Elements", f" {len(atoms)} ",
             "---Target Elements: (Z), Target name, Stoich, Target Mass(u)"]
    for a in atoms:
        lines.append(f'{a.z}   "{ascii_name(a.symbol, "X")}"   {float(a.stoich)!r}   {float(a.mass)!r}')
    lines += ["---Output Stopping Units (1-8)", " 2", "---Ion Energy : E-Min(keV), E-Max(keV)",
              f" {E_MIN_KEV:g}    {max(float(e_max_keV), E_MIN_KEV * 2):.6g}"]
    return NL.join(lines) + NL


def _key(ion_z, ion_mass, density, atoms, e_max_keV, gas) -> tuple:
    return (ion_z, round(ion_mass, 6), round(density, 6), gas, round(e_max_keV, 3),
            tuple((a.z, round(a.stoich, 9), round(a.mass, 6)) for a in atoms))


def stopping_table(srim_dir: Path, work_dir: Path, ion_z: int, ion_mass: float, density: float, atoms: list,
                   e_max_keV: float, gas: bool = False, runner=None) -> StoppingTable:
    """SR Module を走らせて表を返す（同じ条件は覚えておく）。runner は (exe, cwd, timeout) を受ける差し替え用。"""
    key = _key(ion_z, ion_mass, density, atoms, e_max_keV, gas)
    with _LOCK:
        if key in _CACHE:
            return _CACHE[key]
        src = Path(srim_dir) / SR_DIR
        if not (src / "SRModule.exe").is_file():
            raise SRModuleError("run.sr.not_found", path=str(src))
        w = Path(work_dir) / "_srmodule"
        if not (w / "SRModule.exe").is_file():
            shutil.copytree(src, w, dirs_exist_ok=True)
        if runner is None:
            from .worker import _sync, ensure_runtime
            _sync(ensure_runtime(Path(srim_dir), Path(work_dir)), w / "MSVBVM50.DLL")
        out = w / OUT_NAME
        out.unlink(missing_ok=True)
        (w / "SR.IN").write_bytes(sr_in(ion_z, ion_mass, density, atoms, e_max_keV, gas).encode("ascii", "replace"))
        (runner or _run)(w / "SRModule.exe", w, TIMEOUT_S)
        if not out.is_file():
            raise SRModuleError("run.sr.no_output")
        table = parse_output(out.read_bytes().decode("latin-1"))
        _CACHE[key] = table
        return table


def _run(exe: Path, cwd: Path, timeout: float) -> None:
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 7     # SW_SHOWMINNOACTIVE
    p = subprocess.Popen([str(exe)], cwd=str(cwd), startupinfo=si)
    try:
        p.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        p.kill()            # 自分で起こしたプロセスだけを止める
        p.wait(10)
        raise SRModuleError("run.sr.timeout", seconds=timeout) from None


def clear_cache() -> None:
    with _LOCK:
        _CACHE.clear()
