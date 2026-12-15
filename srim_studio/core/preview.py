"""試し撃ち：少数のイオンの飛跡（COLLISON.txt）と止まった位置（RANGE_3D.txt）を読み、
標的の深さが足りているかの助言文を作る。判定は助言にとどめ、実行は止めない。"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from pathlib import Path

from .trimin import TrimInput

PREVIEW_IONS = 30
PREVIEW_MAX_PATHS = 30
PREVIEW_SEED = 4242            # 試走（1, 2）・同時本数の試し撃ち（11〜）と別
OK_FRACTION = 0.9              # 最も深い止まり位置が標的の 90 % 以下なら ok
A_TO_UM = 1e-4

# COLLISON.txt の固定幅の欄（1 行 102 文字）。区切りは ³（0xB3）だが日本語 Windows では ASCII の '3' で書かれるので、
# 区切り文字ではなく位置で切る。
COL_LEN = 102
COL_ION, COL_DEPTH, COL_Y = slice(1, 6), slice(17, 27), slice(28, 38)
_SEPS = "3\xb3"
_R3D_ROW = re.compile(r"^\s*(\d+)\s+(\S+)\s+(\S+)\s+(\S+)\s*$")


class PreviewError(Exception):
    pass


@dataclass(frozen=True)
class IonPath:
    ion: int
    depth_um: list[float]       # 衝突点の深さ（表面 0 から）
    lateral_um: list[float]
    fate: str = "stopped"       # stopped（RANGE_3D に載った）・transmitted（突き抜け）・backscattered（後方散乱）


@dataclass(frozen=True)
class Preview:
    n_ions: int
    paths: list[IonPath]        # 描くのは最大 PREVIEW_MAX_PATHS 本。表面（0, 0）から始まり、止まった位置で終わる
    stop_depth_um: list[float]  # RANGE_3D の位置の深さ（標的内で止まったイオン）
    transmitted: int
    backscattered: int
    target_um: float            # 全層の厚さの合計
    layer_edges_um: list[float]  # 層どうしの境界（標的の底は含まない）
    max_stop_um: float | None
    verdict_ja: str
    ok: bool
    counted: bool = True        # TDATA で突き抜けと後方散乱を分けて数えられた（無いと transmitted に後方散乱も入る）


def preview_input(inp: TrimInput, n_ions: int = PREVIEW_IONS) -> TrimInput:
    """Ranges と Collisions だけをディスクに出す小さな試し撃ち。種は試走と別。計算方式は常に K-P（calc=1、R25）。"""
    seed = PREVIEW_SEED if inp.seed != PREVIEW_SEED else PREVIEW_SEED + 1
    return replace(inp, n_ions=n_ions, seed=seed, calc=1, disk=(1, 0, 0, 0, 1, 0), autosave=0)


def _num(s: str) -> float | None:
    try:
        v = float(s)
    except ValueError:
        return None
    return v if v == v and abs(v) != float("inf") else None


def _range_rows(text: str) -> list[tuple[int, float, float, float]]:
    rows = []
    for ln in text.replace("\xb3", " ").splitlines():
        m = _R3D_ROW.match(ln)
        if not m:
            continue
        vals = [_num(m.group(i)) for i in (2, 3, 4)]
        if None not in vals and "." in m.group(2):
            rows.append((int(m.group(1)), *vals))
    return rows


def read_range_3d(text: str) -> list[tuple[float, float, float]]:
    """(深さ Å, 横 y Å, 横 z Å) の列。標的の中で止まったイオンだけが載る。"""
    return [r[1:] for r in _range_rows(text)]


def read_collisions(text: str) -> list[IonPath]:
    """COLLISON.txt をイオン番号ごとにまとめる（単位は µm に直す）。読めない行は飛ばす。"""
    acc: dict[int, tuple[list[float], list[float]]] = {}
    for ln in text.splitlines():
        if len(ln) < COL_LEN or ln[0] not in _SEPS:
            continue
        ion, dep, y = ln[COL_ION].strip(), _num(ln[COL_DEPTH]), _num(ln[COL_Y])
        if not ion.isdigit() or dep is None or y is None:
            continue
        d, lat = acc.setdefault(int(ion), ([], []))
        d.append(dep * A_TO_UM)
        lat.append(y * A_TO_UM)
    return [IonPath(i, d, lat) for i, (d, lat) in acc.items()]


def _read(path: Path) -> str:
    try:
        return path.read_bytes().decode("latin-1")
    except OSError as e:
        raise PreviewError(f"{path.name} を読めません: {e}") from e


def _counts(out_dir: Path) -> tuple[int, int] | None:
    p = out_dir / "TDATA.txt"
    if not p.is_file():
        return None
    try:
        t = _read(p)
    except PreviewError:
        return None
    b, x = (re.search(rf"Total {w} Ions\s*=\s*(\d+)", t) for w in ("Backscattered", "Transmitted"))
    return (int(b.group(1)), int(x.group(1))) if b and x else None


def _verdict(n_ions: int, stopped: int, trans: int, back: int, max_stop: float | None, target: float,
             counted: bool = True) -> tuple[str, bool]:
    where = f"最も深い {max_stop:.2f} µm／標的 {target:.2f} µm" if max_stop is not None else f"標的 {target:.2f} µm"
    if not stopped and not trans and not back:
        return f"止まったイオンも、突き抜けたイオンも確認できませんでした。出力を確かめてください（標的 {target:.2f} µm）", False
    if trans and not counted:   # TDATA が無いと後方散乱と区別できない
        return f"{trans} 個が標的の中で止まりませんでした（突き抜けたか後方散乱）。標的を厚くしてください（{where}）", False
    if trans:
        return f"{trans} 個が標的を突き抜けました。標的を厚くしてください（{where}）", False
    if max_stop is not None and max_stop > OK_FRACTION * target:
        return f"最も深い止まり位置が標的の底に近いです（{where}）。標的を厚くすると安全です", False
    if back:
        return f"{n_ions} 個のうち {stopped} 個が標的の中で止まり、{back} 個が後方散乱しました（{where}）", True
    return f"{n_ions} 個すべてが標的の中で止まりました（{where}）", True


def build_preview(out_dir: Path, inp: TrimInput) -> Preview:
    """試し撃ちの出力フォルダ（RANGE_3D.txt・COLLISON.txt、あれば TDATA.txt）から Preview を作る。
    読めなければ PreviewError。"""
    out_dir = Path(out_dir)
    r3d, col = _read(out_dir / "RANGE_3D.txt"), _read(out_dir / "COLLISON.txt")
    if "Final Ion Positions" not in r3d:
        raise PreviewError("RANGE_3D.txt の形式が想定と違います")
    stops = _range_rows(r3d)
    stop_by_ion = {i: (d, y) for i, d, y, _ in stops}
    counts = _counts(out_dir)
    back, trans = counts if counts else (0, max(0, inp.n_ions - len(stops)))   # TDATA が無いと後方散乱も trans に入る
    widths = [ly.width_A * A_TO_UM for ly in inp.layers]
    edges = [sum(widths[:i]) for i in range(1, len(widths))]
    target = sum(widths)
    paths = []
    for p in read_collisions(col)[:PREVIEW_MAX_PATHS]:
        d, lat = [0.0, *p.depth_um], [0.0, *p.lateral_um]
        if p.ion in stop_by_ion:
            d.append(stop_by_ion[p.ion][0] * A_TO_UM)
            lat.append(stop_by_ion[p.ion][1] * A_TO_UM)
            fate = "stopped"
        else:   # RANGE_3D に無い：最後の衝突点が標的の半分より深ければ突き抜け、浅ければ後方散乱（チュートリアル T6）
            fate = "transmitted" if d[-1] > target / 2 else "backscattered"
        paths.append(IonPath(p.ion, d, lat, fate))
    depths = [s[1] * A_TO_UM for s in stops]
    max_stop = max(depths) if depths else None
    text, ok = _verdict(inp.n_ions, len(stops), trans, back, max_stop, target, counts is not None)
    return Preview(inp.n_ions, paths, depths, trans, back, target, edges, max_stop, text, ok, counts is not None)
