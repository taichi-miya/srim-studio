"""バッチ（ジョブ仕様）のモデル・エネルギー掃引・保存・検証。GUI と CLI で共有する。"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from srim_studio import i18n
from .messages import coded
from .elements import Element
from .materials import Material
from .scheduler import Job
from .trimin import Beam, Layer, TrimInput, read_trim_in

BATCH_VERSION = 1


@dataclass
class JobSpec:
    name: str
    ion: str
    ion_mass: float | None
    energy_keV: float
    angle_deg: float
    n_ions: int
    calc: int
    layers: list[dict]  # {"material": Material を dict 化したもの, "width_A": float}
    disk: list[int]
    split: bool = True
    ion_mass_source: str | None = None
    threads: int = 0

    @staticmethod
    def from_dict(d: dict) -> "JobSpec":
        """保存した写し（計算の snapshot・バッチの JSON）から。版の違いに強くする：
        知らない鍵は捨てて記録に一言残し、足りない鍵は既定値（threads など）にする。"""
        known = {f.name for f in fields(JobSpec)}
        extra = sorted(set(d) - known)
        if extra:
            logging.getLogger(__name__).info("JobSpec: 知らない鍵を読み飛ばしました: %s", ", ".join(extra))   # i18n: keep ログ
        return JobSpec(**{k: v for k, v in d.items() if k in known})


def to_job(spec: JobSpec, atomdata: dict[str, Element]) -> Job:
    ion = atomdata[spec.ion]
    mass = spec.ion_mass if spec.ion_mass is not None else ion.mai_mass
    layers = []
    for ly in spec.layers:
        m = Material.from_dict(ly["material"])
        layers.append(Layer(m.name, float(ly["width_A"]), m.density, m.atoms,
                       density_source=m.density_source or None))
    inp = TrimInput(Beam(ion.symbol, ion.z, mass, spec.energy_keV, spec.angle_deg,
                         mass_source=spec.ion_mass_source if spec.ion_mass is not None else None), layers, spec.n_ions,
                    calc=spec.calc, disk=tuple(spec.disk), title=spec.name)
    return Job(spec.name, spec.name, inp, split=spec.split, threads=int(spec.threads or 0))


def _energy_label(e: float) -> str:
    return f"{e / 1000:g}MeV" if e >= 1000 else f"{e:g}keV"


def sweep(materials: list[Material], ion: str, energies_keV: list[float], n_ions: int, calc: int,
          width_A: float) -> list[JobSpec]:
    return [JobSpec(f"{m.name}_{ion}_{_energy_label(e)}", ion, None, float(e), 0.0, n_ions, calc,
                    [{"material": m.to_dict(), "width_A": width_A}], [0] * 6)
            for m in materials for e in energies_keV]


def save_batch(path, specs: list[JobSpec]) -> None:
    data = {"version": BATCH_VERSION, "jobs": [asdict(s) for s in specs]}
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def load_batch(path) -> list[JobSpec]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    jobs = data["jobs"] if isinstance(data, dict) else data
    return [JobSpec.from_dict(j) for j in jobs]


def _formula_from_stoich(stoich: list[float], symbols: list[str]) -> str:
    for k in range(1, 25):
        scaled = [s * k for s in stoich]
        if all(abs(v - round(v)) < 1e-6 * max(1.0, v) and round(v) >= 1 for v in scaled):
            return "".join(f"{s}{'' if round(v) == 1 else round(v)}" for s, v in zip(symbols, scaled))
    return "".join(f"{s}{v:.4g}" for s, v in zip(symbols, stoich))


def spec_from_trim_in(text: str, atomdata: dict[str, Element]) -> JobSpec:
    inp = read_trim_in(text, atomdata)
    layers = []
    for lay in inp.layers:
        formula = _formula_from_stoich([a.stoich for a in lay.atoms], [a.symbol for a in lay.atoms])
        m = Material(lay.name, formula, lay.density, lay.atoms,
                     density_source=lay.density_source or "")
        layers.append({"material": m.to_dict(), "width_A": lay.width_A})
    b = inp.beam
    return JobSpec(inp.title.strip() or "imported", b.symbol, b.mass, b.energy_keV, b.angle_deg, inp.n_ions,
                   inp.calc, layers, list(inp.disk), ion_mass_source=b.mass_source)


def _ascii_problem(label: str, s: str) -> str | None:
    """日本語名は可（TRIM.IN へは write_trim_in が ASCII 化する）。空と二重引用符だけ拒否。"""
    if not s.strip():
        return coded("run.batch.empty", label=label)
    if '"' in s:
        return coded("run.batch.quote", label=label, value=s)
    return None


def validate(spec: JobSpec, atomdata: dict[str, Element]) -> list[str]:
    errs: list[str] = []
    p = _ascii_problem(coded("run.batch.job_name"), spec.name)
    if p:
        errs.append(p)
    if spec.n_ions < 1:
        errs.append(coded("run.batch.ions_min"))
    if not spec.energy_keV > 0:
        errs.append(coded("run.batch.energy_positive"))
    if spec.ion not in atomdata:
        errs.append(coded("run.batch.unknown_ion", symbol=spec.ion))
    if not spec.layers:
        errs.append(coded("run.batch.no_layers"))
    for i, ly in enumerate(spec.layers, 1):
        try:
            m = Material.from_dict(ly["material"])
            width = float(ly["width_A"])
        except (KeyError, TypeError, ValueError) as e:
            errs.append(coded("run.batch.layer_unreadable", n=i, error=repr(e)))
            continue
        p = _ascii_problem(coded("run.batch.layer_name", n=i), m.name)
        if p:
            errs.append(p)
        if not width > 0:
            errs.append(coded("run.batch.layer_width", n=i, name=m.name))
        if not m.density > 0:
            errs.append(coded("run.batch.layer_density", n=i, name=m.name))
        if not m.atoms:
            errs.append(coded("run.batch.layer_no_atoms", n=i, name=m.name))
        for a in m.atoms:
            if a.symbol not in atomdata:
                errs.append(coded("run.batch.unknown_layer_atom", n=i, name=m.name, symbol=a.symbol))
            if not a.stoich > 0:
                errs.append(coded("run.batch.atom_stoich", n=i, name=m.name, symbol=a.symbol))
            if not a.e_d > 0:
                errs.append(coded("run.batch.atom_ed", n=i, name=m.name, symbol=a.symbol))
    return errs


def validate_batch(specs: list[JobSpec], atomdata: dict[str, Element]) -> list[str]:
    """各ジョブの検証に加え、ジョブ名の重複（Job.id が衝突する）を日本語で報告する。"""
    errs: list[str] = []
    seen: set[str] = set()
    for s in specs:
        errs += [coded("run.batch.named", name=s.name, text=e) for e in validate(s, atomdata)]
        if s.name in seen:
            errs.append(coded("run.batch.named", name=s.name, text=coded("run.batch.duplicate")))
        seen.add(s.name)
    return errs
