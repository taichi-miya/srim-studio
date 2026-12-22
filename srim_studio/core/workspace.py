"""ワークスペース（材料・ビーム・計算の保存、履歴の並び・日付グループ、結果フォルダの読み取り）。Qt には依存しない。"""
from __future__ import annotations

import copy
import json
import os
import re
import unicodedata
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from .batch import JobSpec, _energy_label, _formula_from_stoich, to_job
from srim_studio import i18n

from .config import config_dir
from .degrader import Degrader, recipe_duty
from .elements import Element
from .locator_alias import modern_label
from .materials import Material, builtin_presets, user_presets
from .outputs import summarize
from .scheduler import _valid_speed, speed_key
from .sequence import RunRecord, Sequence, new_run, new_sequence
from .messages import from_saved, to_saved
from .sources import canonical, stored_form
from .trimin import Beam, Layer, TargetAtom, TrimInput, read_trim_in

WS_VERSION = 1
KINDS = ("material", "beam", "calc", "result")
RECENT_MAX = 20
STATE_CODES = ("running", "estimated", "not_estimated", "failed", "cancelled", "done")   # 状態で並べる順


@dataclass
class LayerSpec:
    material: Material
    width_um: float


@dataclass
class MaterialObj:
    id: str
    name: str
    layers: list[LayerSpec]
    note: str = ""
    used_at: str = ""


@dataclass
class BeamObj:
    id: str
    ion: str
    mass: float | None
    energy_keV: float
    angle_deg: float = 0.0
    used_at: str = ""
    mass_source: str = ""
    degrader_id: str = ""     # 付けたディグレーダー（R34）。空ならなし
    charge: int | None = None  # 価数（照射の計画で電流から粒子束へ換算する q）。TRIM には渡さない。None は未指定


@dataclass
class CalcObj:
    id: str
    material_id: str
    beam_id: str
    n_ions: int = 30000
    calc: int = 1
    disk: list[int] = field(default_factory=lambda: [0] * 6)
    split: bool = True
    state: str = "draft"  # draft | running | done | failed | cancelled
    created_at: str = ""
    parent_id: str | None = None
    origin_label: str = ""
    snapshot: dict | None = None
    result_dir: str | None = None
    error: str | dict | None = None   # メモリはコード（messages.msg）か文字列（例外の文・旧データ）。保存は _calc_to
    threads: int = 0      # 並列数。0 ならおまかせ（このPCで測った速さから所要が一番短い本数）、1 以上なら手動でちょうどその本数


@dataclass
class ResultObj:
    id: str
    path: Path
    title: str
    created_at: str
    n_ions: int
    spec: JobSpec
    inp: TrimInput
    summary: dict
    methods: str
    legacy: bool
    duty: float = 1.0       # ディグレーダーの結果なら、ビームが試料に当たる時間の割合。inp と同じ読み取りで決め、後で recipe.json が読めなくなっても変わらない


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def energy_text(keV: float) -> str:
    return f"{keV / 1000:g} MeV" if keV >= 1000 else f"{keV:g} keV"


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ---- 保存形式 ----

def _material_from(d: dict) -> MaterialObj:
    return MaterialObj(d["id"], d["name"],
                       [LayerSpec(Material.from_dict(ly["material"]), float(ly["width_um"])) for ly in d["layers"]],
                       d.get("note", ""), d.get("used_at", ""))


def _beam_from(d: dict) -> BeamObj:
    mass, q = d.get("mass"), d.get("charge")
    return BeamObj(d["id"], d["ion"], None if mass is None else float(mass), float(d["energy_keV"]),
                   float(d.get("angle_deg", 0.0)), d.get("used_at", ""), d.get("mass_source") or "",
                   d.get("degrader_id") or "", int(q) if isinstance(q, (int, float)) and q >= 1 else None)


SOURCE_FIELDS = ("density_source", "ed_source", "lattice_source", "surface_source")


def _stored_sources(obj, keys=SOURCE_FIELDS):
    """dict・list の中の出典の欄を保存の形に直す（この枝の途中の "manual" など。条件の写し・画面の覚えに使う）。"""
    if isinstance(obj, dict):
        return {k: stored_form(v) if k in keys else _stored_sources(v, keys) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_stored_sources(v, keys) for v in obj]
    return obj


def _calc_from(d: dict) -> CalcObj:
    snap = d.get("snapshot")
    if snap is not None and not isinstance(snap, dict):
        raise TypeError("snapshot")
    return CalcObj(d["id"], d["material_id"], d["beam_id"], int(d.get("n_ions", 30000)), int(d.get("calc", 1)),
                   [int(x) for x in d.get("disk", [0] * 6)], bool(d.get("split", True)), d.get("state", "draft"),
                   d.get("created_at", ""), d.get("parent_id"), d.get("origin_label", ""), _stored_sources(snap),
                   d.get("result_dir"), from_saved(d.get("error"), d.get("error_msg")),
                   max(0, int(d.get("threads", 0) or 0)))


def _calc_to(c: CalcObj) -> dict:
    """保存の形：error は旧い版も出せる文（コードなら日本語にした文）、コードは error_msg（旧い版は読み飛ばす）。"""
    d = asdict(c)
    d["error"], d["error_msg"] = to_saved(c.error)
    return d


def _degrader_from(d: dict) -> Degrader:
    return Degrader.from_dict(d)


_FROM = {"material": _material_from, "beam": _beam_from, "calc": _calc_from, "degrader": _degrader_from}
_BAG = {"material": "materials", "beam": "beams", "calc": "calcs", "degrader": "degraders"}


# 読めなかったときの一言（退避した, 退避に失敗した）の辞書のキー
_LOAD_UNREADABLE = ("run.ws.load.unreadable_moved", "run.ws.load.unreadable_not_moved")
_LOAD_NEWER = ("run.ws.load.newer_moved", "run.ws.load.newer_not_moved")


class Workspace:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else config_dir() / "workspace.json"
        self._reset()

    def _reset(self) -> None:
        self.materials: dict[str, MaterialObj] = {}
        self.beams: dict[str, BeamObj] = {}
        self.calcs: dict[str, CalcObj] = {}
        self.degraders: dict[str, Degrader] = {}
        self.analyses: dict[str, dict] = {}
        self.trials: dict[str, str] = {}
        self.recent: list[list[str]] = []
        self.hidden_results: list[str] = []
        self.result_dirs: list[str] = []
        self.sequences: dict[str, Sequence] = {}
        self.runs: dict[str, RunRecord] = {}
        self.ui: dict = {}

    def _bad_path(self) -> Path:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        p = self.path.with_name(f"{self.path.name}.bad-{stamp}")
        n = 2
        while p.exists():
            p = self.path.with_name(f"{self.path.name}.bad-{stamp}-{n}")
            n += 1
        return p

    def load(self) -> str | None:
        """問題なければ None。壊れている・版が新しいときは退避して初期状態にし、日本語の 1 行を返す。"""
        self._reset()
        if not self.path.exists():
            return None
        reason = None
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not isinstance(data.get("version"), int):
                reason = _LOAD_UNREADABLE
            elif data["version"] > WS_VERSION:
                reason = _LOAD_NEWER
            else:
                self._fill(data)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            reason = _LOAD_UNREADABLE
        if reason is None:
            return None
        self._reset()
        bad = self._bad_path()
        try:
            os.replace(self.path, bad)
        except OSError:
            return i18n.t(reason[1])
        return i18n.t(reason[0], name=bad.name)

    def _fill(self, data: dict) -> None:
        for kind, bag in _BAG.items():
            setattr(self, bag, {k: _FROM[kind](v) for k, v in (data.get(bag) or {}).items()})
        analyses = data.get("analyses") or {}
        trials = data.get("trials") or {}
        if not isinstance(analyses, dict) or not isinstance(trials, dict):
            raise TypeError("analyses/trials")
        self.analyses, self.trials = dict(analyses), {str(k): str(v) for k, v in trials.items()}
        self.recent = [[str(a), str(b)] for a, b in (data.get("recent") or [])][:RECENT_MAX]
        self.hidden_results = [str(x) for x in (data.get("hidden_results") or [])]
        self.result_dirs = [str(x) for x in (data.get("result_dirs") or [])]
        self.sequences = {str(k): Sequence.from_dict(v) for k, v in (data.get("sequences") or {}).items()}
        self.runs = {str(k): RunRecord.from_dict(v) for k, v in (data.get("runs") or {}).items()}
        ui = data.get("ui") or {}
        self.ui = dict(ui) if isinstance(ui, dict) else {}
        if isinstance(self.ui.get("volumePhases"), dict):   # vol% の相の行の出典も保存の形に
            self.ui["volumePhases"] = _stored_sources(self.ui["volumePhases"], ("source",))

    def save(self) -> None:
        data = {"version": WS_VERSION,
                "materials": {k: asdict(v) for k, v in self.materials.items()},
                "beams": {k: asdict(v) for k, v in self.beams.items()},
                "calcs": {k: _calc_to(v) for k, v in self.calcs.items()},
                "degraders": {k: v.to_dict() for k, v in self.degraders.items()},
                "analyses": self.analyses, "trials": self.trials, "recent": self.recent,
                "hidden_results": self.hidden_results, "result_dirs": self.result_dirs,
                "sequences": {k: v.to_dict() for k, v in self.sequences.items()},
                "runs": {k: v.to_dict() for k, v in self.runs.items()}, "ui": self.ui}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        try:
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            tmp.unlink(missing_ok=True)      # 書けなかった .tmp は残さない（例外は呼び出し側へ）
            raise

    def seed(self) -> None:
        """空のときだけ、同梱・利用者のプリセットを 1 層 3.0 µm の材料に、ビーム「3 MeV Si」を 1 つ作る。"""
        if self.materials or self.beams or self.calcs:
            return
        seen: set[str] = set()
        for m in builtin_presets() + user_presets():
            if m.name in seen:
                continue
            seen.add(m.name)
            mid = new_id("m")
            self.materials[mid] = MaterialObj(mid, m.name, [LayerSpec(m, 3.0)], m.note)
        bid = new_id("b")
        self.beams[bid] = BeamObj(bid, "Si", None, 3000.0)

    def get_raw(self, kind: str, id: str) -> dict | None:
        """元に戻す用の丸ごとの写し。"""
        if kind == "analysis":
            v = self.analyses.get(id)
            return copy.deepcopy(v) if v is not None else None
        if kind == "result":
            return {"hidden": id in self.hidden_results}
        v = getattr(self, _BAG[kind]).get(id)
        return asdict(v) if v is not None else None

    def put_raw(self, kind: str, id: str, d: dict | None) -> None:
        if kind == "analysis":
            if d is None:
                self.analyses.pop(id, None)
            else:
                self.analyses[id] = copy.deepcopy(d)
        elif kind == "result":
            hidden = bool(d and d.get("hidden"))
            if hidden and id not in self.hidden_results:
                self.hidden_results.append(id)
            elif not hidden and id in self.hidden_results:
                self.hidden_results.remove(id)
        elif d is None:
            getattr(self, _BAG[kind]).pop(id, None)
        else:
            getattr(self, _BAG[kind])[id] = _FROM[kind](copy.deepcopy(d))

    def touch(self, kind: str, id: str) -> None:
        obj = getattr(self, _BAG[kind], {}).get(id) if kind in _BAG else None
        if obj is not None and hasattr(obj, "used_at"):
            obj.used_at = _now_iso()
        self.recent = [r for r in self.recent if r != [kind, id]]
        self.recent.insert(0, [kind, id])
        del self.recent[RECENT_MAX:]


# ---- シーケンス・実行の履歴（情報設計 v2） ----

MIGRATED_TITLE = "移した計算"          # 表示用の題  # i18n: keep 保存するシーケンスの題（旧版のファイルと同じ）
MIGRATED_TITLES = ("移した計算",)       # 旧いファイルの題（tag が無い）  # i18n: keep 旧いファイルの題を読む
MIGRATED_TAG = "migrated"


def sequence_of(ws: Workspace, calc_id: str) -> Sequence | None:
    return next((s for s in ws.sequences.values() if calc_id in s), None)


def run_of(ws: Workspace, calc_id: str) -> RunRecord | None:
    """そのバッチを含む一番新しい実行。"""
    rs = [r for r in ws.runs.values() if calc_id in r.batch_ids]
    return max(rs, key=lambda r: r.started_at) if rs else None


def migrate_sequences(ws: Workspace, now: datetime | None = None) -> bool:
    """v2 より前のワークスペース：どのシーケンスにも入っていない未実行の計算は「移した計算」のシーケンスへ、
    どの実行にも入っていない実行済みの計算は 1 件ずつ実行（1 バッチ）として履歴へ。消えた計算の id は除く。変えたら True。"""
    now = now or datetime.now()
    changed = False
    for s in ws.sequences.values():
        for b in list(s.all_ids()):
            if b not in ws.calcs:
                s.detach(b)
                changed = True
    for r in ws.runs.values():
        keep = [b for b in r.batch_ids if b in ws.calcs]
        if keep != r.batch_ids:
            r.batch_ids, changed = keep, True
    empty_runs = [k for k, r in ws.runs.items() if not r.batch_ids]
    for k in empty_runs:
        del ws.runs[k]
        changed = True
    orphans = [c for c in sorted(ws.calcs.values(), key=lambda c: c.created_at)
               if c.state in ("draft", "running") and sequence_of(ws, c.id) is None and run_of(ws, c.id) is None]
    if orphans:
        s = next((x for x in ws.sequences.values() if x.tag == MIGRATED_TAG or x.title in MIGRATED_TITLES), None)
        if s is None:
            s = new_sequence(MIGRATED_TITLE, now, MIGRATED_TAG)
            ws.sequences[s.id] = s
        for c in orphans:
            s.place(c.id)
        changed = True
    for c in sorted(ws.calcs.values(), key=lambda c: c.created_at):
        if c.state in ("done", "failed", "cancelled") and run_of(ws, c.id) is None:
            m, b = ws.materials.get(c.material_id), ws.beams.get(c.beam_id)
            r = new_run(calc_title(m, b) if m and b else c.id, [c.id], "", _parse_dt(c.created_at) or now)
            r.state = {"done": "done", "failed": "failed"}.get(c.state, "canceled")
            seq = sequence_of(ws, c.id)
            if seq is not None:
                r.sequence_id, r.title = seq.id, seq.title
            ws.runs[r.id] = r
            changed = True
    return changed


# ---- 名前・ジョブ仕様 ----

def calc_title(material: MaterialObj, beam: BeamObj) -> str:
    return _title(beam.ion, beam.energy_keV, [ly.material.name for ly in material.layers])


def _title(ion: str, energy_keV: float, layer_names: list[str]) -> str:
    return f"{energy_text(energy_keV)} {ion} → {'/'.join(layer_names)}"


def to_jobspec(calc: CalcObj, ws: Workspace, name: str) -> JobSpec:
    m, b = ws.materials[calc.material_id], ws.beams[calc.beam_id]
    layers = [{"material": ly.material.to_dict(), "width_A": ly.width_um * 1e4} for ly in m.layers]
    return JobSpec(name, b.ion, b.mass, b.energy_keV, b.angle_deg, calc.n_ions, calc.calc, layers,
                   list(calc.disk), calc.split, b.mass_source or None, calc.threads)


def unique_job_names(calcs: list[CalcObj], ws: Workspace) -> list[str]:
    """batch.sweep と同じ形。同じ名前が続けば 2 件目から _2, _3。"""
    out: list[str] = []
    used: set[str] = set()
    for c in calcs:
        m, b = ws.materials[c.material_id], ws.beams[c.beam_id]
        base = f"{m.name}_{b.ion}_{_energy_label(b.energy_keV)}"
        name, n = base, 1
        while name in used:
            n += 1
            name = f"{base}_{n}"
        used.add(name)
        out.append(name)
    return out


def references(ws: Workspace, material_id: str) -> list[CalcObj]:
    return [c for c in ws.calcs.values() if c.material_id == material_id]


def delete_material(ws: Workspace, material_id: str) -> str | None:
    """計算が使っている材料は消さない。消せないときは理由（日本語）を返し、消したら None。"""
    used = references(ws, material_id)
    if used:
        return i18n.tn("run.ws.delete.material_used", len(used))
    ws.materials.pop(material_id, None)
    return None


def delete_beam(ws: Workspace, beam_id: str) -> str | None:
    used = [c for c in ws.calcs.values() if c.beam_id == beam_id]
    if used:
        return i18n.tn("run.ws.delete.beam_used", len(used))
    ws.beams.pop(beam_id, None)
    return None


# ---- 複製 ----

def _parse_dt(s: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(s) if s else None
    except ValueError:
        return None


def _md(dt: datetime) -> str:
    return i18n.t(f"progress.date.md.{dt.month}", day=dt.day)


def _material_key(mat: Material) -> dict:
    """比べるための材料の中身。出典の文字列は途中の形（"manual"・" (host Fe value)"）を保存の形に、
    旧い locator の文字列を今の文字列に直して比べる。"""
    d = mat.to_dict()
    d["density_source"] = canonical(modern_label(d["density_source"])) if isinstance(d["density_source"], str) else d["density_source"]
    for a in d["atoms"]:
        for k in ("ed_source", "lattice_source", "surface_source"):
            if isinstance(a.get(k), str):
                a[k] = canonical(modern_label(a[k]))
    return d


def _same_layers(m: MaterialObj, layers: list[dict]) -> bool:
    if len(m.layers) != len(layers):
        return False
    for ly, sl in zip(m.layers, layers):
        if _material_key(ly.material) != _material_key(Material.from_dict(sl["material"])):
            return False
        if abs(ly.width_um * 1e4 - float(sl["width_A"])) > 1e-6 * max(1.0, abs(float(sl["width_A"]))):
            return False
    return True


def _same_beam(b: BeamObj, spec: JobSpec, atomdata: dict[str, Element] | None = None) -> bool:
    """質量が None（元素の既定）のビームは、atomdata があればその既定質量と比べる。"""
    def eff(mass, ion):
        return mass if mass is not None or not atomdata or ion not in atomdata else atomdata[ion].mai_mass
    return (b.ion == spec.ion and eff(b.mass, b.ion) == eff(spec.ion_mass, spec.ion) and b.energy_keV == spec.energy_keV
            and b.angle_deg == spec.angle_deg and (b.mass_source or "") == (spec.ion_mass_source or ""))


def _adopt(ws: Workspace, spec: JobSpec, label_md: str, mid: str | None, bid: str | None,
           atomdata: dict[str, Element] | None = None) -> tuple[str, str]:
    """spec（実行した条件）の材料・ビームの id。今のものと値まで同じならそれを、違えば新しく作る。"""
    cur = ws.materials.get(mid) if mid else None
    candidates = ([cur] if cur else []) + [m for m in ws.materials.values() if m is not cur]
    found = next((m for m in candidates if _same_layers(m, spec.layers)), None)
    if found:
        material_id = found.id
    else:
        material_id = new_id("m")
        base = cur.name if cur else "/".join(Material.from_dict(ly["material"]).name for ly in spec.layers)
        ws.materials[material_id] = MaterialObj(
            material_id, i18n.t("progress.origin.condition", base=base, date=label_md),
            [LayerSpec(Material.from_dict(ly["material"]), float(ly["width_A"]) / 1e4) for ly in spec.layers],
            cur.note if cur else "")
    curb = ws.beams.get(bid) if bid else None
    cands = ([curb] if curb else []) + [b for b in ws.beams.values() if b is not curb]
    fb = next((b for b in cands if _same_beam(b, spec, atomdata)), None)
    if fb:
        beam_id = fb.id
    else:
        beam_id = new_id("b")
        ws.beams[beam_id] = BeamObj(beam_id, spec.ion, spec.ion_mass, spec.energy_keV, spec.angle_deg,
                                    mass_source=spec.ion_mass_source or "")
    return material_id, beam_id


def duplicate_calc(ws: Workspace, calc_id: str, now: datetime) -> CalcObj:
    """計算を新しい下書きとして複製して ws に加える。実行済みなら、実行した条件のまま計算し直せるようにする。"""
    src = ws.calcs[calc_id]
    label_md = _md(_parse_dt(src.created_at) or now)
    if src.snapshot is None:
        mid, bid = src.material_id, src.beam_id
    else:
        spec = JobSpec.from_dict(src.snapshot)     # ディグレーダーの計算は "degrader" も持つ（読み飛ばす）
        mid, bid = _adopt(ws, spec, label_md, src.material_id, src.beam_id)
        if src.snapshot.get("degrader") and bid != src.beam_id and ws.beams.get(bid) is not None \
                and not ws.beams[bid].degrader_id:
            bid = src.beam_id      # ディグレーダー付きのビームを保つ（ホイールの中身はビームではなくディグレーダーに残る）
    d = CalcObj(new_id("c"), mid, bid, src.n_ions, src.calc, list(src.disk), src.split, "draft",
                now.isoformat(timespec="seconds"), src.id, i18n.t("progress.origin.calc", date=label_md), threads=src.threads)
    ws.calcs[d.id] = d
    return d


def duplicate_from_result(ws: Workspace, r: ResultObj, now: datetime,
                          atomdata: dict[str, Element] | None = None) -> CalcObj:
    label_md = _md(_parse_dt(r.created_at) or now)
    linked = next((c for c in ws.calcs.values() if c.result_dir and
                   os.path.normcase(str(Path(c.result_dir).absolute())) == r.id), None)
    mid, bid = _adopt(ws, r.spec, label_md, linked.material_id if linked else None,
                      linked.beam_id if linked else None, atomdata)
    d = CalcObj(new_id("c"), mid, bid, r.spec.n_ions, r.spec.calc, list(r.spec.disk), r.spec.split, "draft",
                now.isoformat(timespec="seconds"), None, i18n.t("progress.origin.result", date=label_md))
    ws.calcs[d.id] = d
    return d


# ---- 表示 ----

def state_code(calc: CalcObj, speeds: dict[str, dict], ws: Workspace, atomdata: dict | None) -> str:
    """状態のコード（STATE_CODES のどれか）。draft は見積もりの有無で estimated／not_estimated。"""
    if calc.state in ("running", "done", "failed", "cancelled"):
        return calc.state
    if atomdata is None:
        return "not_estimated"
    try:
        key = speed_key(to_job(to_jobspec(calc, ws, "x"), atomdata).inp)
    except (KeyError, ValueError, TypeError):
        return "not_estimated"
    return "estimated" if _valid_speed(speeds.get(key)) else "not_estimated"


def display_state(calc: CalcObj, speeds: dict[str, dict], ws: Workspace, atomdata: dict | None) -> str:
    return i18n.t("calc.state." + state_code(calc, speeds, ws, atomdata))


def date_group(dt: datetime, now: datetime) -> str:
    today = now.date()
    d = dt.date()
    if d >= today:
        return i18n.t("progress.date.today")
    if (today - d).days == 1:
        return i18n.t("progress.date.yesterday")
    if (today - d).days < 7 and d.isocalendar()[:2] == today.isocalendar()[:2]:
        return i18n.t("progress.date.this_week")
    return i18n.t("progress.date.month", year=d.year, month_name=i18n.t(f"progress.date.month_name.{d.month}"))


def date_fields(dt: datetime) -> list[str]:
    """検索用：「9/28」「9月」「2026-09-28」。"""
    return [f"{dt.month}/{dt.day}", f"{dt.month}月", dt.strftime("%Y-%m-%d")]  # i18n: keep 検索で打つ日本語の「9月」を拾う


def _norm(s: str) -> str:
    return unicodedata.normalize("NFKC", str(s)).casefold()


def matches(fields: list[str], query: str) -> bool:
    """NFKC で正規化し大文字小文字を無視した部分一致。空白で区切った語はすべて、どれかの欄に含まれること。"""
    terms = _norm(query).split()
    hay = [_norm(f) for f in fields]
    return all(any(t in h for h in hay) for t in terms)


def _row_dt(r: dict) -> datetime | None:
    v = r.get("created_at") or r.get("dt")
    return v if isinstance(v, datetime) else _parse_dt(v)


_SORT_KEYS = {"material": ("recent", "name"), "beam": ("energy", "recent"), "calc": ("new", "state"),
              "result": ("new", "material")}


def sort_rows(kind: str, rows: list[dict], key: str, now: datetime | None = None) -> list[dict]:
    """行（dict）を並べ替え、"group" を付けて返す。使う欄：name・used_at・energy_keV・created_at・state・material（無ければ title）。
    key が "new" のときだけ group に日付グループを入れ、ほかは ""。"""
    if key not in _SORT_KEYS.get(kind, ()):
        key = _SORT_KEYS[kind][0]
    now = now or datetime.now()
    out = [dict(r) for r in rows]

    def ts(r):  # 新しい順に並べるための数値（欠けていれば最後）
        dt = _row_dt(r)
        return -dt.timestamp() if dt else float("inf")

    def used(r):
        dt = _parse_dt(r.get("used_at"))
        return -dt.timestamp() if dt else float("inf")

    def name(r):
        return _norm(r.get("name") or r.get("title") or "")

    if kind == "material":
        out.sort(key=(lambda r: (used(r), name(r))) if key == "recent" else (lambda r: (name(r), used(r))))
    elif kind == "beam":
        out.sort(key=(lambda r: (r.get("energy_keV", 0.0), used(r))) if key == "energy"
                 else (lambda r: (used(r), r.get("energy_keV", 0.0))))
    elif kind == "calc":
        if key == "state":
            order = {s: i for i, s in enumerate(STATE_CODES)}
            out.sort(key=lambda r: (order.get(r.get("stateCode"), len(order)), ts(r)))
        else:
            out.sort(key=ts)
    else:
        if key == "material":
            out.sort(key=lambda r: (_norm(r.get("material") or r.get("title") or ""), ts(r)))
        else:
            out.sort(key=ts)
    for r in out:
        dt = _row_dt(r) if key == "new" else None
        r["group"] = date_group(dt, now) if dt else ""
    return out


# ---- 結果フォルダ ----

def _inp_from_dict(d: dict) -> TrimInput:
    layers = [Layer(ly["name"], float(ly["width_A"]), float(ly["density"]), [TargetAtom(**a) for a in ly["atoms"]],
                    bool(ly.get("gas", False)), float(ly.get("bragg", 1.0)), ly.get("density_source")) for ly in d["layers"]]
    return TrimInput(Beam(**d["beam"]), layers, int(d["n_ions"]), calc=int(d.get("calc", 1)), seed=int(d.get("seed", 0)),
                     title=d.get("title", ""), disk=tuple(int(x) for x in d.get("disk", [0] * 6)),
                     autosave=int(d.get("autosave", 0)),
                     plot_window_A=tuple(float(x) for x in d.get("plot_window_A", (0.0, 0.0))))


def _spec_from_inp(inp: TrimInput, name: str, split: bool) -> JobSpec:
    layers = []
    for lay in inp.layers:
        formula = _formula_from_stoich([a.stoich for a in lay.atoms], [a.symbol for a in lay.atoms])
        layers.append({"material": Material(lay.name, formula, lay.density, lay.atoms,
                                 density_source=lay.density_source or "").to_dict(),
                       "width_A": lay.width_A})
    b = inp.beam
    return JobSpec(name, b.symbol, b.mass, b.energy_keV, b.angle_deg, inp.n_ions, inp.calc, layers,
                   list(inp.disk), split, b.mass_source)


def _result(folder: Path, vac: Path, rng_dir: Path, inp: TrimInput, split: bool, legacy: bool,
            duty: float = 1.0) -> ResultObj:
    summary = summarize(rng_dir)
    spec = _spec_from_inp(inp, folder.name, split)
    try:
        # 1 段落目が論文用の 1 文。2 段落目以降（引用リストの案内、R37）は画面とコピーに出さない
        methods = (folder / "methods.txt").read_text(encoding="utf-8", errors="replace").strip().split("\n\n")[0].strip()
    except OSError:
        methods = ""
    created = datetime.fromtimestamp(vac.stat().st_mtime).isoformat(timespec="seconds")
    title = _title(inp.beam.symbol, inp.beam.energy_keV, [ly.name for ly in inp.layers])
    return ResultObj(os.path.normcase(str(folder.absolute())), folder, title, created, inp.n_ions, spec, inp,
                     summary, methods, legacy, duty)


def scan_results(dirs: list[Path], atomdata: dict[str, Element] | None) -> tuple[list[ResultObj], list[str]]:
    """dirs の直下のフォルダから結果を集める。読めないものは飛ばして、理由（日本語 1 行）を返す。"""
    results: list[ResultObj] = []
    problems: list[str] = []
    seen: set[str] = set()
    for base in dirs:
        try:
            subs = sorted(p for p in Path(base).iterdir() if p.is_dir())
        except OSError:
            continue
        for sub in subs:
            r = _scan_one(sub, atomdata, problems)
            if r and r.id not in seen:
                seen.add(r.id)
                results.append(r)
    return results, problems


def scan_result_dir(folder: Path, atomdata: dict[str, Element] | None) -> tuple[ResultObj | None, list[str]]:
    """結果フォルダ 1 つだけを読む（実行が終わったジョブを一覧へ足すとき）。"""
    problems: list[str] = []
    return _scan_one(Path(folder), atomdata, problems), problems


def _scan_one(sub: Path, atomdata: dict[str, Element] | None, problems: list[str]) -> ResultObj | None:
    name = sub.name
    try:
        if (sub / "recipe.json").exists() or (sub / "merged").is_dir() or (sub / "chunks").is_dir():
            return _scan_app(sub, name, problems)
        if all((sub / f).is_file() for f in ("VACANCY.txt", "RANGE.txt", "TRIM.IN")):
            return _scan_legacy(sub, name, atomdata, problems)
    except (ValueError, IndexError, KeyError, TypeError, OSError):
        problems.append(i18n.t("run.ws.scan.unreadable", name=name))
    return None


def _scan_app(sub: Path, name: str, problems: list[str]) -> ResultObj | None:
    merged = sub / "merged"
    if not (sub / "recipe.json").exists() and not merged.is_dir():
        problems.append(i18n.t("run.ws.scan.running", name=name))
        return None
    try:
        recipe = json.loads((sub / "recipe.json").read_text(encoding="utf-8"))
        inp = _inp_from_dict(recipe["trim_input"])
        split = bool((recipe.get("job") or {}).get("split", True))
        duty = recipe_duty(recipe)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        problems.append(i18n.t("run.ws.scan.recipe", name=name))
        return None
    if not merged.is_dir():
        problems.append(i18n.t("run.ws.scan.no_merged", name=name))
        return None
    if not (merged / "VACANCY.txt").is_file() or not (merged / "RANGE.txt").is_file():
        problems.append(i18n.t("run.ws.scan.incomplete", name=name))
        return None
    return _result(sub, merged / "VACANCY.txt", merged, inp, split, False, duty)


_FOLDER_RE = re.compile(r"^\d{8}_(.+)_[A-Za-z]{1,2}_[0-9.]+(?:MeV|keV)$")


def _legacy_names(inp: TrimInput, folder: str) -> None:
    """pysrim は層名に文字列 "None" を書く。フォルダ名の材料部分、無ければ組成式で置き換える。"""
    m = _FOLDER_RE.match(folder)
    for lay in inp.layers:
        if lay.name.strip() in ("", "None"):
            if m and len(inp.layers) == 1:
                lay.name = m.group(1)
            else:
                lay.name = _formula_from_stoich([a.stoich for a in lay.atoms], [a.symbol for a in lay.atoms])


def _scan_legacy(sub: Path, name: str, atomdata: dict[str, Element] | None, problems: list[str]) -> ResultObj | None:
    if atomdata is None:
        return None
    text = (sub / "TRIM.IN").read_text(encoding="cp932", errors="replace")
    absent = []
    for sym in re.findall(r"^\s*Atom\s+\d+\s*=\s*(\S+)\s*=", text, re.M):
        if sym not in atomdata and sym not in absent:
            absent.append(sym)
    if absent:
        problems.append(i18n.t("run.ws.scan.unknown_elements", name=name, elements=", ".join(absent)))
        return None
    try:
        inp = read_trim_in(text, atomdata)
    except ValueError:
        problems.append(i18n.t("run.ws.scan.trim_in", name=name))
        return None
    _legacy_names(inp, name)
    return _result(sub, sub / "VACANCY.txt", sub, inp, True, True)


def delete_degrader(ws: Workspace, degrader_id: str) -> str | None:
    """ビームに付いているディグレーダーは消さない。消せないときは理由（日本語）を返し、消したら None。"""
    used = [b for b in ws.beams.values() if b.degrader_id == degrader_id]
    if used:
        return i18n.tn("run.ws.delete.degrader_used", len(used))
    ws.degraders.pop(degrader_id, None)
    return None
