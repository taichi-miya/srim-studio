"""合算後のジョブフォルダから、プロファイル・要約・レシピ・方法文を作る。"""
from __future__ import annotations

import csv
import re
import threading
import json
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import numpy as np  # noqa: E402

from srim_studio import i18n  # noqa: E402

from .scheduler import Chunk, Job  # noqa: E402
from .locator_alias import CAUTION_LOCATORS, modern_label  # noqa: E402
from .sources import (MIXING_RE, PUNCT_EN, TARGET_NAMES_EN, display, is_bundled, is_manual,  # noqa: E402
                      replace_all, split_trace)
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


# ---- methods.txt の出典（画面の言語に関係なく英語。辞書は使わない。標的の呼び名と記号の表は sources.py）----
METHODS_AUTHORS_EN: dict[str, str] = {
    "芝 清之": "Shiba",   # i18n: keep methods.txt だけで英語にする同梱の書誌の著者
}
SET_BY_USER = "set by the user"
_KANA_KANJI = re.compile(r"[\u3041-\u3096\u30a1-\u30fa\u30fc-\u30ff\u3005\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff66-\uff9f]")


def methods_source(source: str | None) -> str | None:
    """methods.txt に書く出典（英語）。手入力・出典なしは None。同梱のデータの出典と決まり文句（流用・混合則）だけを英語にし、
    同梱の出典の注意書き（原典未確認など）は括弧に入れる。利用者が打った出典は 1 文字も変えない。"""
    if is_manual(source):
        return None
    cur = modern_label(source)
    body, host = split_trace(cur)
    caution = next((c for c in CAUTION_LOCATORS if c in body), None)
    m = MIXING_RE.match(body)
    if m:
        body = f"mixing rule (vol% {replace_all(m.group('what'), PUNCT_EN)}, from the phase densities, no porosity)"
    elif (caution or not body.isascii()) and is_bundled(body):      # 注意書きの無い ASCII の出典は直す所が無い（データを読まない）
        body = replace_all(body, METHODS_AUTHORS_EN, TARGET_NAMES_EN, PUNCT_EN)
        if caution:
            body = body.replace(caution, CAUTION_LOCATORS[caution])
    elif not host:
        return cur
    return f"{body} (host {host} value)" if host else body


def input_sources_text(inp: TrimInput) -> str:
    """出典のある入力値（質量・密度・結合エネルギー）の一文。無ければ空。名前を変えていないライブラリの材料は英語の名前で書く。"""
    from .library import english_name
    def cited(source: str) -> str:
        return methods_source(source) or SET_BY_USER
    parts = []
    if inp.beam.mass_source:
        parts.append(f"Ion mass: {inp.beam.mass:g} u ({cited(inp.beam.mass_source)}).")
    dens = [f"{english_name(lay.name)} {lay.density:g} g/cm3 ({cited(lay.density_source)})" for lay in inp.layers if lay.density_source]
    if dens:
        parts.append("Target densities: " + "; ".join(dens) + ".")
    for label, attr in (("Lattice binding energies", "lattice"), ("Surface binding energies", "surface")):
        vals = [f"{english_name(lay.name)} {a.symbol} {getattr(a, attr):g} eV ({cited(getattr(a, attr + '_source'))})"
                for lay in inp.layers for a in lay.atoms if getattr(a, attr + "_source")]
        if vals:
            parts.append(f"{label}: " + "; ".join(vals) + ".")
    return " ".join(parts)


def _join_and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def ed_text(inp: TrimInput) -> str:
    """使った E_d と出典の英文 1 文（論文の方法の節に貼る）。手入力・出典なしは "set by the user"。"""
    from .library import english_name
    items = []   # (symbol, layer label, e_d, source or None)
    for i, lay in enumerate(inp.layers, 1):
        for a in lay.atoms:
            src = methods_source((a.ed_source or "").strip())
            if src and _KANA_KANJI.search(src):      # 利用者が日本語で打った出典
                src = ascii_name(src, "a user-specified source")
            it = (a.symbol, english_name(lay.name) or f"layer{i}", float(a.e_d), src)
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


def ed_sources_text(inp: TrimInput, lang: str | None = None) -> str:
    """ed_sources.txt（人が読む）。出典は lang（None は今の画面の言語）の表示の形。出典なしは manual/unknown。"""
    lang = lang or i18n.current()
    lines = [f"{layer.name}\t{a.symbol}\tE_d = {a.e_d} eV\t{display(a.ed_source, lang) or 'manual/unknown'}"
             for layer in inp.layers for a in layer.atoms]
    return "\n".join(lines) + "\n"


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
    """profile.png：空孔数とイオン分布（研究の流儀・論文用の大きさ）。深さはビンの中心で描く。"""
    from .figures import FigureData, draw_profile, save
    hi = np.asarray(p["depth_um"], dtype=float)
    centre = (np.concatenate(([0.0], hi[:-1])) + hi) / 2
    data = FigureData(centre, np.asarray(p["vac_per_A_ion"], dtype=float), np.asarray(p["ion_dist"], dtype=float),
                      None, None, "")
    save(draw_profile(data, "paper"), path, "paper")


def _methods_input(job: Job) -> TrimInput:
    """methods.txt に書く入力。箔つきの TRIM のジョブ（degrader.plan_jobs）では、アプリが付けた層の名前「材料名 foil」の
    材料名もライブラリの英語の名前にする。TRIM.IN・recipe.json に使う job.inp は変えない。"""
    layers = job.inp.layers
    if "__deg_foil" not in job.id or not layers or not layers[0].name.endswith(" foil"):
        return job.inp
    from .library import english_name
    foil = replace(layers[0], name=english_name(layers[0].name.removesuffix(" foil")) + " foil")
    return replace(job.inp, layers=[foil, *layers[1:]])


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
    text = methods_text(n_total, len(chunks), _version(versions), _methods_input(job))
    from .cautions import dpa_caution_en
    if dpa_caution_en(job.inp.calc):   # Full cascade：空孔数が多めに出る注意（1 段落目＝論文の 1 文とは分ける）
        text += "\n\n" + dpa_caution_en(job.inp.calc)
    try:   # 引用リスト（R37）。書けなくても計算の結果は残す
        from .references import methods_sentence, write_references
        text += "\n\n" + methods_sentence(write_references(job_dir, job.inp, db=references_db))
    except OSError:
        pass
    (job_dir / "methods.txt").write_text(text + "\n", encoding="utf-8")
    (job_dir / "ed_sources.txt").write_text(ed_sources_text(job.inp), encoding="utf-8")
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
