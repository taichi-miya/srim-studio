"""層の組成を「元素と比」で入れるための道具（周期表の配置、原子比 ⇄ at% ⇄ wt% ⇄ vol%）。

入れ方（basis）：
- at    原子比。入れた比をそのまま（例 Al 2・O 3）。
- atpct at%。原子の数の割合（合計 100 にそろえる）。原子比を合計 100 にしたもの。
- wt    wt%。n_i = w_i / M_i（M は原子量）。
- vol   vol%。純物質（元素・化合物の相）の密度 ρ と式量 M から、相 j の式単位の数 ∝ φ_j·ρ_j / M_j。
保存するのはいつも原子比（at 以外は合計 1 にそろえた割合）。
"""
from __future__ import annotations

from srim_studio import i18n

ORDER = ("H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr "
         "Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu "
         "Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U").split()   # SRIM の周期表と同じく U まで


def _position(z: int) -> tuple[int, int]:
    """(行, 列)。行 1〜7 が本体、8・9 がランタノイド・アクチノイド（SRIM の表と同じく下に分ける）。列は 1〜18。"""
    if z == 1:
        return 1, 1
    if z == 2:
        return 1, 18
    for start, period in ((3, 2), (11, 3)):
        if start <= z < start + 8:
            k = z - start
            return period, k + 1 if k < 2 else k + 11
    if 19 <= z <= 54:
        period, k = (4, z - 19) if z <= 36 else (5, z - 37)
        return period, k + 1
    if z in (55, 56, 57):
        return 6, z - 54
    if 58 <= z <= 71:
        return 8, z - 54
    if 72 <= z <= 86:
        return 6, z - 68
    if z in (87, 88, 89):
        return 7, z - 86
    return 9, z - 86          # Th・Pa・U


def periodic_table(available) -> list[dict]:
    av = set(available) if available is not None else set(ORDER)
    out = []
    for z, sym in enumerate(ORDER, 1):
        row, col = _position(z)
        out.append({"symbol": sym, "z": z, "row": row, "col": col, "available": sym in av,
                    "name": i18n.t("beam.element." + sym)})   # 元素名（ja は core/beamtext.py の NAMES_JA の先頭と同じ）
    return out


BASES = ("at", "wt", "atpct", "vol")


def to_atomic(values: list[float], masses: list[float], basis: str, densities: list[float] | None = None) -> list[float]:
    """入力の比を原子比にする。at はそのまま、ほかは合計 1 にそろえる。
    atpct：n_i ∝ x_i。wt：n_i ∝ w_i / M_i。vol：n_i ∝ φ_i·ρ_i / M_i（densities は純物質の密度 ρ_i）。"""
    if basis == "at":
        return [float(v) for v in values]
    if basis == "atpct":
        n = [float(v) for v in values]
    elif basis == "wt":
        n = [float(w) / m for w, m in zip(values, masses)]
    elif basis == "vol":
        if densities is None or len(densities) != len(values):
            raise ValueError(i18n.t("material.err.vol_needs_density"))
        n = [float(v) * float(r) / m for v, r, m in zip(values, densities, masses)]
    else:
        raise ValueError(i18n.t("material.err.unknown_basis_name", basis=basis))
    s = sum(n)
    return [x / s for x in n]


def from_atomic(stoich: list[float], masses: list[float], basis: str, densities: list[float] | None = None) -> list[float]:
    """原子比を basis の値にする（to_atomic の逆）。at はそのまま、ほかは合計 100 の %。
    wt：w_i ∝ n_i·M_i。vol：φ_i ∝ n_i·M_i / ρ_i。"""
    if basis == "at":
        return [float(n) for n in stoich]
    if basis == "atpct":
        w = [float(n) for n in stoich]
    elif basis == "wt":
        w = [n * m for n, m in zip(stoich, masses)]
    elif basis == "vol":
        if densities is None or len(densities) != len(stoich):
            raise ValueError(i18n.t("material.err.vol_needs_density"))
        w = [n * m / r for n, m, r in zip(stoich, masses, densities)]
    else:
        raise ValueError(i18n.t("material.err.unknown_basis_name", basis=basis))
    s = sum(w)
    return [100 * x / s for x in w] if s > 0 else [0.0] * len(w)


def formula_mass(comp: dict[str, float], masses: dict[str, float]) -> float:
    """式量 M = Σ c_k·M_k（comp は化学式の元素 → 数）。"""
    return sum(c * masses[el] for el, c in comp.items())


def phases_to_atomic(phases: list[dict[str, float]], molar: list[float], vols: list[float],
                     densities: list[float]) -> dict[str, float]:
    """相のvol% φ_j・密度 ρ_j・式量 M_j から、元素ごとの原子の割合（合計 1）。
    相 j の式単位の数 u_j ∝ φ_j·ρ_j / M_j、元素 k の原子の数 n_k ∝ Σ_j u_j·c_jk（c は化学式の数）。"""
    out: dict[str, float] = {}
    for comp, m, v, r in zip(phases, molar, vols, densities):
        u = float(v) * float(r) / float(m)
        for el, c in comp.items():
            out[el] = out.get(el, 0.0) + u * float(c)
    s = sum(out.values())
    return {k: x / s for k, x in out.items()}


def atomic_to_phases(stoich: dict[str, float], phases: list[dict[str, float]], molar: list[float],
                     densities: list[float]) -> list[float] | None:
    """原子の割合を、与えた相のvol%（合計 100）に分ける（phases_to_atomic の逆）。
    相の組み合わせで作れない組成（負の量が要る・元素が合わない）なら None。"""
    import numpy as np
    els = sorted(set(stoich) | {el for p in phases for el in p})
    a = np.array([[float(p.get(el, 0.0)) for p in phases] for el in els])
    b = np.array([float(stoich.get(el, 0.0)) for el in els])
    x, *_ = np.linalg.lstsq(a, b, rcond=None)
    if np.any(x < -1e-9 * max(1.0, float(np.abs(x).max()))) or np.linalg.norm(a @ x - b) > 1e-9 * max(1.0, float(np.linalg.norm(b))):
        return None
    vol = [max(0.0, float(xi)) * float(m) / float(r) for xi, m, r in zip(x, molar, densities)]
    s = sum(vol)
    return [100 * v / s for v in vol] if s > 0 else None


def mixture_density(vols: list[float], densities: list[float]) -> float:
    """気孔のない混合則の密度 ρ = Σ φ_j·ρ_j / Σ φ_j。"""
    s = sum(float(v) for v in vols)
    return sum(float(v) * float(r) for v, r in zip(vols, densities)) / s


def stack_layers(m) -> list[dict]:
    """断面図（LayerStack）に渡す層の並び。m は MaterialObj。"""
    return [{"formula": ly.material.formula, "name": ly.material.name or ly.material.formula,
             "thickness": ly.width_um, "density": ly.material.density,
             "empty": not ly.material.atoms} for ly in m.layers]


def weight_percent(stoich: list[float], masses: list[float]) -> list[float]:
    return from_atomic(stoich, masses, "wt")


def atomic_percent(stoich: list[float]) -> list[float]:
    return from_atomic(stoich, [1.0] * len(stoich), "atpct")
