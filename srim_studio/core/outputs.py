"""合算後のジョブフォルダから、プロファイル・要約・レシピ・方法文を作る。"""
from __future__ import annotations

import csv
import threading
import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from .scheduler import Chunk, Job  # noqa: E402
from .srimtxt import parse_table, read_total_ions  # noqa: E402
from .trimin import TrimInput, ascii_name  # noqa: E402

CSV_HEADER = ["depth_um", "vacancies_per_A_ion", "ion_dist_(atoms/cm3)/(atoms/cm2)"]
SUMMARY_COLUMNS = ["job", "n_ions", "total_vac_per_ion", "peak_damage_um", "mean_range_um", "straggle_um", "contained"]
CONTAINED_FRACTION = 0.05


def _tables(merged_dir: Path) -> tuple[np.ndarray, np.ndarray]:
    """(VACANCY の表を [深さ, 空孔数の合計] の 2 列にしたもの, RANGE の表)。"""
    text = (merged_dir / "VACANCY.txt").read_text(encoding="utf-8", errors="replace")
    vac = parse_table(text)
    rng = parse_table((merged_dir / "RANGE.txt").read_text(encoding="utf-8", errors="replace"))
    return np.column_stack([vac[:, 0], _vac_column(vac, "Knock-Ons" in text)]), rng


def _vac_column(vac: np.ndarray, full_cascade: bool) -> np.ndarray:
    """K-P：イオンによる空孔＋反跳による空孔（列 1＋2）。Full cascade：列 1 は PKO の数（空孔ではない）なので、
    列 2 以降の元素ごとの空孔を足す（見出しに "Knock-Ons" がある。元素 1 つの標的では列の数だけでは見分けられない）。"""
    if full_cascade:
        return vac[:, 2:].sum(axis=1)
    return vac[:, 1] + vac[:, 2] if vac.shape[1] >= 3 else vac[:, 1]


def _steps(depth_A: np.ndarray) -> np.ndarray:
    return np.diff(depth_A, prepend=0.0)


def profile(merged_dir: Path) -> dict:
    vac, rng = _tables(Path(merged_dir))
    return {
        "depth_um": (vac[:, 0] / 1e4).tolist(),
        "vac_per_A_ion": vac[:, 1].tolist(),
        "ion_dist": rng[:, 1].tolist(),
    }


def summarize(merged_dir: Path) -> dict:
    vac, rng = _tables(Path(merged_dir))
    v = vac[:, 1]
    total = float(np.sum(v * _steps(vac[:, 0])))
    # SRIM の深さはビン上端。モーメントとピークはビン中心で取る
    peak = float((vac[int(np.argmax(v)), 0] - _steps(vac[:, 0])[int(np.argmax(v))] / 2) / 1e4)
    d, n = (rng[:, 0] - _steps(rng[:, 0]) / 2) / 1e4, rng[:, 1]
    w = float(n.sum())
    if w > 0:
        mean = float((d * n).sum() / w)
        straggle = float(np.sqrt(((d - mean) ** 2 * n).sum() / w))
    else:
        mean = straggle = float("nan")
    contained = bool(n[-1] < CONTAINED_FRACTION * n.max()) if n.max() > 0 else True
    return {"total_vac_per_ion": total, "peak_damage_um": peak, "mean_range_um": mean,
            "straggle_um": straggle, "contained": contained}


def _version(versions: dict) -> str:
    v = versions.get("srim-studio") or versions.get("srim_studio")
    if v:
        return str(v)
    try:
        from importlib.metadata import version
        return version("srim-studio")
    except Exception:  # noqa: BLE001
        return "unknown"


def input_sources_text(inp: TrimInput) -> str:
    """出典のある入力値（質量・密度・結合エネルギー）の一文。無ければ空。"""
    parts = []
    if inp.beam.mass_source:
        parts.append(f"Ion mass: {inp.beam.mass:g} u ({inp.beam.mass_source}).")
    dens = [f"{lay.name} {lay.density:g} g/cm3 ({lay.density_source})" for lay in inp.layers if lay.density_source]
    if dens:
        parts.append("Target densities: " + "; ".join(dens) + ".")
    for label, attr in (("Lattice binding energies", "lattice"), ("Surface binding energies", "surface")):
        vals = [f"{lay.name} {a.symbol} {getattr(a, attr):g} eV ({getattr(a, attr + '_source')})"
                for lay in inp.layers for a in lay.atoms if getattr(a, attr + "_source")]
        if vals:
            parts.append(f"{label}: " + "; ".join(vals) + ".")
    return " ".join(parts)


MANUAL_SOURCES = {"", "手入力"}


def _join_and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def ed_text(inp: TrimInput) -> str:
    """使った E_d と出典の英文 1 文（論文の方法の節に貼る）。手入力・出典なしは "set by the user"。"""
    items = []   # (symbol, layer label, e_d, source or None)
    for i, lay in enumerate(inp.layers, 1):
        for a in lay.atoms:
            src = (a.ed_source or "").strip()
            src = None if src in MANUAL_SOURCES else ascii_name(src, "a user-specified source")
            it = (a.symbol, ascii_name(lay.name, f"layer{i}"), float(a.e_d), src)
            if not any(x[0] == it[0] and x[2:] == it[2:] for x in items):
                items.append(it)
    if not items:
        return ""
    clash = {s for s, _, e, src in items if any(x[0] == s and x[2:] != (e, src) for x in items)}
    label = {it: f"{it[0]} in {it[1]}" if it[0] in clash else it[0] for it in items}
    values = _join_and([f"{it[2]:g} eV ({label[it]})" for it in items])
    known: dict[str, list[str]] = {}
    for it in items:
        if it[3] is not None:
            known.setdefault(it[3], []).append(label[it])
    manual = [label[it] for it in items if it[3] is None]
    if not known:
        return f"Displacement energies of {values} were set by the user."
    if len(known) == 1 and not manual:
        cited = next(iter(known))
    else:
        cited = _join_and([f"{src} for {_join_and(labs)}" for src, labs in known.items()])
    text = f"Displacement energies of {values} were taken from {cited}"
    return text + (f"; the values for {_join_and(manual)} were set by the user." if manual else ".")


def methods_text(n_ions: int, k: int, version: str, inp: TrimInput | None = None) -> str:
    if k >= 2:
        text = (f"{n_ions} ions were simulated as {k} independent SRIM-2013 runs with different random seeds, "
                f"and the per-ion depth profiles were averaged with ion-number weights (SRIM Studio {version}).")
    else:
        text = f"{n_ions} ions were simulated in a single SRIM-2013 run (SRIM Studio {version})."
    extra = " ".join(t for t in ((ed_text(inp), input_sources_text(inp)) if inp else ()) if t)
    return f"{text} {extra}" if extra else text


# matplotlib の数式（mathtext）の解析は pyparsing で、スレッドから同時に描くと ParseException になる
# （Runner はジョブごとの合算後の処理を別々のスレッドで走らせる）。図を描くところはこの鍵で 1 本ずつにする。
PLOT_LOCK = threading.RLock()


def _write_png(path: Path, p: dict) -> None:
    with PLOT_LOCK:
        _draw_png(path, p)


def _draw_png(path: Path, p: dict) -> None:
    fig, ax = plt.subplots(figsize=(6, 4), dpi=150)
    ax.plot(p["depth_um"], p["vac_per_A_ion"], color="black", linestyle="-", label="Vacancies")
    ax.set_xlabel("Depth [µm]")
    ax.set_ylabel("Vacancies [Å$^{-1}$ ion$^{-1}$]")
    ax2 = ax.twinx()
    ax2.plot(p["depth_um"], p["ion_dist"], color="black", linestyle="--", label="Ion distribution")
    ax2.set_ylabel("Ion distribution [(atoms/cm$^3$)/(atoms/cm$^2$)]")
    for a in (ax, ax2):
        a.grid(False)
        a.tick_params(direction="out", colors="black")
        for s in a.spines.values():
            s.set_color("black")
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, frameon=False, loc="upper right")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def finalize_job(job: Job, chunks: list[Chunk], job_dir: Path, versions: dict, no_draw: dict | None = None,
                 references_db: tuple | None = None) -> dict:
    job_dir = Path(job_dir)
    merged = job_dir / "merged"
    p = profile(merged)
    with open(job_dir / "profile.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(CSV_HEADER)
        for row in zip(p["depth_um"], p["vac_per_A_ion"], p["ion_dist"]):
            w.writerow(row)
    _write_png(job_dir / "profile.png", p)
    recipe = {
        "job": {"id": job.id, "name": job.name, "split": job.split},
        "trim_input": asdict(job.inp),
        "chunks": [{"index": c.index, "n_ions": c.n_ions, "seed": c.seed,
                    **({} if getattr(c, "no_draw", None) is None else {"no_draw": c.no_draw})} for c in chunks],
        "versions": dict(versions),
    }
    if no_draw is not None:   # 描画の停止（R30）。物理は同じなので methods.txt には書かない
        recipe["no_draw"] = dict(no_draw)
    (job_dir / "recipe.json").write_text(json.dumps(recipe, ensure_ascii=False, indent=2), encoding="utf-8")
    n_total = sum(c.n_ions for c in chunks) or job.inp.n_ions
    text = methods_text(n_total, len(chunks), _version(versions), job.inp)
    from .cautions import dpa_caution_en
    if dpa_caution_en(job.inp.calc):   # Full cascade：空孔数が多めに出る注意（1 段落目＝論文の 1 文とは分ける）
        text += "\n\n" + dpa_caution_en(job.inp.calc)
    try:   # 引用リスト（R37）。書けなくても計算の結果は残す
        from .references import methods_sentence, write_references
        text += "\n\n" + methods_sentence(write_references(job_dir, job.inp, db=references_db))
    except OSError:
        pass
    (job_dir / "methods.txt").write_text(text + "\n", encoding="utf-8")
    lines = [f"{layer.name}\t{a.symbol}\tE_d = {a.e_d} eV\t{a.ed_source or 'manual/unknown'}"
             for layer in job.inp.layers for a in layer.atoms]
    (job_dir / "ed_sources.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summarize(merged)


def _csv_safe(v):
    """Excel の数式として解釈されないよう、= + - @ TAB CR で始まる文字列の先頭に ' を付ける。"""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def write_batch_summary(out_dir: Path, rows: list[dict]) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"summary_{datetime.now():%Y%m%d_%H%M}.csv"
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=SUMMARY_COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows({k: _csv_safe(v) for k, v in r.items()} for r in rows)
    return path
