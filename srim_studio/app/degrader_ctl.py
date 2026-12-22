"""ディグレーダー（R34）の画面用の窓口：backend.degraders。QML はまだ無い（ui-flow の作り直しのあとで足す）。

画面が見せるもの・呼ぶものは docs/design/degrader.md。編集は backend._commit を通すので「元に戻す」が効く。
戻り値の約束は backend と同じ：成功は ""（作る系は新しい id）、失敗は日本語の 1 行。
"""
from __future__ import annotations

import copy
import json
import math
import os
import threading
import time
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import numpy as np
from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from srim_studio import i18n
from srim_studio.core import srmodule
from srim_studio.core.activity import EtaSmoother, fmt_remaining
from srim_studio.core.analysis import dpa_per_fluence, nice_ticks
from srim_studio.core.batch import to_job, validate
from srim_studio.core.config import resolve_srim_dir
from srim_studio.core.degrader import (DEGRADER_FILE, KINDS, MODES, SHIELD_SIGMAS, Degrader, DegraderEntry, DegraderError, builtin_presets,
                                       check_shields, degrader_from_preset, finish, foil_estimates, frac_text, mix,
                                       plan_jobs, run_plan, safe_dir_name, to_fractions, to_slots)
from srim_studio.core.degrader import validate as validate_degrader
from srim_studio.core.experiment import parse_quantity
from srim_studio.core.messages import coded, coded_error, coded_join, error_value, render, saved_value
from srim_studio.core.materials import Material, material_from_formula
from srim_studio.core.workspace import _now_iso, delete_degrader, new_id, scan_result_dir, to_jobspec

MAX_SLOTS = 1000


def _num(v) -> float | None:
    try:
        x = parse_quantity(v) if isinstance(v, str) else float(v)    # 文字は全角・「1.0×10^16」も読む（指摘 1-12）
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


class DegraderController(QObject):
    changed = Signal()
    checksChanged = Signal()
    runChanged = Signal()
    runFinished = Signal("QVariant")

    def __init__(self, backend):
        super().__init__(backend)
        self._b = backend
        self._checks: dict[str, dict] = {}     # beam id -> {"state", "shields", "foils", "error"}
        self._run_state = {"state": "idle", "calcId": "", "progress": 0.0, "error": "", "bundle": "", "jobs": []}
        self._runner = None
        self.quiet = False                     # シーケンスの途中のバッチ：終わりの一言を出さない（runctl と同じ）
        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self._tick)
        self._eta = EtaSmoother()              # 残り時間（秒まで）。runctl と同じ（core/activity.py）
        backend.undoStateChanged.connect(self.changed)     # 元に戻す・やり直しで一覧を読み直させる

    # ---- 読み取り ----
    def _ws(self):
        return self._b.ws

    def _get(self, did: str) -> Degrader:
        d = self._ws().degraders.get(str(did))
        if d is None:
            raise DegraderError("degrader.err.not_found")
        return d

    def _summary(self, d: Degrader) -> dict:
        errs, warns = validate_degrader(d)
        used = [b.id for b in self._ws().beams.values() if b.degrader_id == d.id]
        out = {"id": d.id, "name": d.name, "mode": d.mode, "nSlots": d.n_slots, "presetId": d.preset_id,
               "note": d.note, "errors": [str(x) for x in errs], "warnings": [str(x) for x in warns], "usedByBeams": used, "duty": None,
               "dutyText": "", "text": ""}
        if not errs:
            m = mix(d)
            out["duty"], out["dutyText"] = float(m.duty), frac_text(m.duty)
            parts = [f"{e.name()} {frac_text(w)}" for e, w in zip(d.entries, m.weights) if w]
            out["text"] = i18n.t("degrader.summary", parts=i18n.t("degrader.summary.sep").join(parts), duty=frac_text(m.duty))
        return out

    items = Property("QVariantList", lambda s: [s._summary(d) for d in s._ws().degraders.values()], notify=changed)
    presets = Property("QVariantList", lambda s: [
        {"id": p["id"], "name": p["name"], "note": p.get("note", ""),
         "nSlots": len(p["slot_order"]) if "slot_order" in p else sum(int(g["count"]) for g in p["groups"])} for p in builtin_presets()], constant=True)
    kinds = Property("QVariantList", lambda s: [{"kind": k, "label": _kind_label(k)} for k in KINDS], constant=True)
    checks = Property("QVariant", lambda s: copy.deepcopy(s._checks), notify=checksChanged)
    run = Property("QVariant", lambda s: copy.deepcopy(s._run_state), notify=runChanged)

    @Slot(str, result="QVariant")
    def detail(self, did: str) -> dict:
        """表・リング・割合の帯に必要なものを 1 つの dict で。"""
        try:
            d = self._get(did)
        except DegraderError:
            return {}
        s = self._summary(d)
        counts = d.counts()
        weights = shares = None
        if not s["errors"]:
            m = mix(d)
            weights, shares = m.weights, m.shares
        entries = []
        for i, e in enumerate(d.entries):
            entries.append({
                "index": i, "kind": e.kind, "kindLabel": _kind_label(e.kind), "name": e.name(),
                "label": e.label, "materialName": e.material.name if e.material else "",
                "formula": e.material.formula if e.material else e.formula,
                "density": e.material.density if e.material else None,
                "densitySource": e.material.density_source if e.material else "",
                "thicknessUm": e.thickness_um, "slots": counts[i] if d.mode == "slots" else None,
                "percent": (100.0 * counts[i] / d.n_slots if d.mode == "slots" and d.n_slots else e.percent),
                "share": float(shares[i]) if shares else None, "shareText": frac_text(shares[i]) if shares else "",
                "weight": float(weights[i]) if weights else None, "weightText": frac_text(weights[i]) if weights else ""})
        ring = [{"slot": k + 1, "entry": v, "kind": d.entries[v].kind if v is not None and v < len(d.entries) else "",
                 "name": d.entries[v].name() if v is not None and v < len(d.entries) else ""}
                for k, v in enumerate(d.slot_map)] if d.mode == "slots" else []
        return {**s, "entries": entries, "ring": ring,
                "percentTotal": sum(x["percent"] or 0.0 for x in entries)}

    # ---- 作る・消す ----
    def _resolver(self):
        b = self._b

        def resolve(formula: str) -> Material:
            if b._atomdata is None:
                raise ValueError(i18n.t("degrader.err.atomdata"))
            try:
                return material_from_formula(formula, formula, None, b._atomdata, b._records, b._sources,
                                             b._cfg.ed_policy, usages=b._usages)
            except ValueError:
                el = b._atomdata.get(formula)
                if el is None or not el.density > 0:
                    raise
                # 元素の密度は SRIM の原子データの値（文献の密度が登録されていない元素）
                m = material_from_formula(formula, formula, el.density, b._atomdata, b._records, b._sources,
                                          b._cfg.ed_policy, usages=b._usages)
                m.density_source = "SRIM-2013 ATOMDATA (element density)"
                return m
        return resolve

    def _create(self, d: Degrader, text: str) -> str:
        def fn():
            self._ws().degraders[d.id] = d
        self._b._commit(text, [("degrader", d.id)], fn)
        self.changed.emit()
        return d.id

    @Slot(str, result=str)
    def createFromPreset(self, preset_id: str) -> str:
        p = next((x for x in builtin_presets() if x["id"] == preset_id), None)
        if p is None:
            return ""
        return self._create(degrader_from_preset(p, new_id("dg"), resolve=self._resolver()), i18n.t("degrader.undo.from_preset"))

    @Slot(str, result=str)
    def createEmpty(self, mode: str) -> str:
        mode = mode if mode in MODES else "slots"
        d = Degrader(new_id("dg"), i18n.t("degrader.new_name"), mode, 0, [DegraderEntry("open", percent=100.0)])
        if mode == "slots":
            d.n_slots, d.slot_map = 1, [0]
        return self._create(d, i18n.t("degrader.undo.create"))

    @Slot(str, result=str)
    def duplicate(self, did: str) -> str:
        try:
            d = copy.deepcopy(self._get(did))
        except DegraderError:
            return ""
        d.id, d.name, d.used_at = new_id("dg"), i18n.t("degrader.copy_name", name=d.name), ""
        return self._create(d, i18n.t("degrader.undo.duplicate"))

    @Slot(str, result=str)
    def remove(self, did: str) -> str:
        if did not in self._ws().degraders:
            return i18n.t("degrader.err.not_found")
        used = [b for b in self._ws().beams.values() if b.degrader_id == did]
        if used:
            return delete_degrader(self._ws(), did) or ""
        self._b._commit(i18n.t("degrader.undo.delete"), [("degrader", did)], lambda: delete_degrader(self._ws(), did))
        self.changed.emit()
        return ""

    # ---- 編集（1 回 = 1 つの元に戻す） ----
    def _edit(self, did: str, text: str, mutate, extra_keys=()) -> str:
        """mutate(コピー) が検査して書き換える。DegraderError なら何も変えずに理由を返す。"""
        try:
            cur = self._get(did)
            new = copy.deepcopy(cur)
            out = mutate(new)
        except DegraderError as e:
            return str(e)

        def fn():
            self._ws().degraders[did] = new
        self._b._commit(text, [("degrader", did), *extra_keys], fn)
        self.changed.emit()
        self._checks.clear()
        self.checksChanged.emit()
        return out if isinstance(out, str) else ""

    @Slot(str, str, "QVariant", result=str)
    def setField(self, did: str, key: str, value) -> str:
        """key: name / note。"""
        def m(d):
            if key == "name":
                v = str(value or "").strip()
                if not v:
                    raise DegraderError(i18n.t("degrader.err.name_empty"))
                d.name = v
            elif key == "note":
                d.note = str(value or "")
            else:
                raise DegraderError(i18n.t("degrader.err.field_readonly"))
        return self._edit(did, i18n.t("degrader.undo.edit"), m)

    @Slot(str, str, result=str)
    def addEntry(self, did: str, kind: str) -> str:
        """種類を足す（スロットには置かない。割合は 0 %）。返り値は ""（失敗は理由）。新しい行は末尾。"""
        if kind not in KINDS:
            return i18n.t("degrader.err.kind_invalid")

        def m(d):
            d.entries.append(DegraderEntry(kind))
        return self._edit(did, i18n.t("degrader.undo.add_entry"), m)

    @Slot(str, int, result=str)
    def removeEntry(self, did: str, index: int) -> str:
        """種類を消す。その種類を置いていたスロットは未割り当てになる。"""
        def m(d):
            if not 0 <= index < len(d.entries):
                raise DegraderError(i18n.t("degrader.err.entry_missing"))
            del d.entries[index]
            d.slot_map = [None if v == index else (v - 1 if v is not None and v > index else v) for v in d.slot_map]
        return self._edit(did, i18n.t("degrader.undo.remove_entry"), m)

    @Slot(str, int, str, "QVariant", result=str)
    def setEntry(self, did: str, index: int, key: str, value) -> str:
        """key: kind / label / thickness_um（空で未設定、遮蔽のみ）/ percent / formula（材料を化学式から作る）。
        遮蔽はビームを止める物として扱うので、旧版の「十分厚い（本人確認）」（declared_stops）は無い。"""
        def m(d):
            if not 0 <= index < len(d.entries):
                raise DegraderError(i18n.t("degrader.err.entry_missing"))
            e = d.entries[index]
            if key == "kind":
                if value not in KINDS:
                    raise DegraderError(i18n.t("degrader.err.kind_invalid"))
                e.kind = value
                if value == "open":
                    e.material, e.thickness_um, e.formula = None, None, ""
            elif key == "label":
                e.label = str(value or "").strip()
            elif key == "thickness_um":
                if value in (None, "") and e.kind == "shield":
                    e.thickness_um = None
                else:
                    v = _num(value)
                    if v is None or not v > 0:
                        raise DegraderError(i18n.t("degrader.err.thickness"))
                    e.thickness_um = v
            elif key == "percent":
                v = _num(value)
                if v is None or v < 0:
                    raise DegraderError(i18n.t("degrader.err.percent"))
                e.percent = v
            elif key == "formula":
                f = str(value or "").strip()
                if not f:
                    raise DegraderError(i18n.t("degrader.err.formula_empty"))
                try:
                    e.material, e.formula = self._resolver()(f), f
                except ValueError as ex:
                    raise DegraderError(str(ex)) from None
            else:
                raise DegraderError(i18n.t("degrader.err.field_readonly"))
        return self._edit(did, i18n.t("degrader.undo.edit_entry"), m)

    @Slot(str, int, str, int, result=str)
    def setEntryMaterial(self, did: str, index: int, material_id: str, layer: int) -> str:
        """材料の一覧の材料（の層）をそのまま写す。密度・E_d とその出典も一緒に写る。"""
        mo = self._ws().materials.get(material_id)
        if mo is None or not 0 <= layer < len(mo.layers):
            return i18n.t("degrader.err.material_missing")
        mat = copy.deepcopy(mo.layers[layer].material)

        def m(d):
            if not 0 <= index < len(d.entries):
                raise DegraderError(i18n.t("degrader.err.entry_missing"))
            e = d.entries[index]
            if e.kind == "open":
                raise DegraderError(i18n.t("degrader.err.open_no_material"))
            e.material, e.formula = mat, mat.formula
        return self._edit(did, i18n.t("degrader.undo.material"), m)

    def _material_of(self, ref: str) -> Material:
        """"lib:<id>"（材料ライブラリ）・"my:<名前>"（マイ材料）・"<材料 id>"（この作業の材料の 1 層目）。"""
        b = self._b
        ref = str(ref or "")
        if ref.startswith("lib:"):
            from srim_studio.core.library import to_material
            r = next((x for x in b._matlib._resolved() if x["id"] == ref[4:]), None)
            if r is None:
                raise DegraderError(i18n.t("degrader.err.library_missing"))
            if b._atomdata is None:
                raise DegraderError(i18n.t("degrader.err.atomdata"))
            try:
                return to_material(r, b._atomdata)
            except ValueError as e:
                raise DegraderError(str(e)) from None
        if ref.startswith("my:"):
            from srim_studio.core.materials import user_presets
            m = next((x for x in user_presets() if x.name == ref[3:]), None)
            if m is None:
                raise DegraderError(i18n.t("degrader.err.mine_missing"))
            return copy.deepcopy(m)
        mo = self._ws().materials.get(ref)
        if mo is None or not mo.layers:
            raise DegraderError(i18n.t("degrader.err.material_missing"))
        return copy.deepcopy(mo.layers[0].material)

    @Slot(str, result="QVariantList")
    def materialChoices(self, query: str) -> list:
        """箔・遮蔽の材料を選ぶ一覧：この作業の材料（1 層目）・マイ材料・材料ライブラリ。ref を setEntryMaterialRef へ。"""
        q = str(query or "").strip().lower()
        out = []

        def hit(*texts):
            return not q or any(q in str(t).lower() for t in texts)
        for mo in self._ws().materials.values():
            if mo.layers and hit(mo.name, mo.layers[0].material.formula):
                m = mo.layers[0].material
                out.append({"ref": mo.id, "group": i18n.t("degrader.group.workspace"), "name": mo.name, "formula": m.formula,
                            "isFormula": mo.name == m.formula, "densityText": f"{m.density:g} g/cm³"})
        try:
            lib = self._b._matlib
            for r in lib.items("mine", "", query):
                out.append({"ref": r["id"], "group": i18n.t("degrader.group.mine"), "name": r["name"], "formula": r["formula"],
                            "isFormula": r["isFormula"], "densityText": r["densityText"]})
            for r in lib.items("library", "", query)[:40]:
                out.append({"ref": r["id"], "group": i18n.t("degrader.group.library"), "name": r["title"], "formula": r["formula"],
                            "isFormula": r["isFormula"], "densityText": r.get("densityText", "")})
        except Exception:  # noqa: BLE001  ライブラリが読めなくても、この作業の材料は選べる
            pass
        return out

    @Slot(str, int, str, result=str)
    def setEntryMaterialRef(self, did: str, index: int, ref: str) -> str:
        """材料の一覧（ライブラリ・マイ材料・この作業の材料）から選んだ材料を置く。密度・E_d と出典ごと写す。"""
        try:
            mat = self._material_of(ref)
        except DegraderError as e:
            return str(e)

        def m(d):
            if not 0 <= index < len(d.entries):
                raise DegraderError(i18n.t("degrader.err.entry_missing"))
            e = d.entries[index]
            if e.kind == "open":
                raise DegraderError(i18n.t("degrader.err.open_no_material"))
            e.material, e.formula = mat, mat.formula
        return self._edit(did, i18n.t("degrader.undo.material"), m)

    @Slot(str, int, result=str)
    def setSlotCount(self, did: str, n: int) -> str:
        """スロットの数を変える。減らすと末尾のスロットを捨て、増やした分は未割り当て。"""
        def m(d):
            if d.mode != "slots":
                raise DegraderError(i18n.t("degrader.err.slots_only_change"))
            if not 1 <= n <= MAX_SLOTS:
                raise DegraderError(i18n.t("degrader.err.slot_count_range", max=MAX_SLOTS))
            d.slot_map = (d.slot_map + [None] * n)[:n]
            d.n_slots = n
        return self._edit(did, i18n.t("degrader.undo.slot_count"), m)

    @Slot(str, "QVariantList", int, result=str)
    def assignSlots(self, did: str, slots: list, entry: int) -> str:
        """スロット（1 始まりの番号の並び）に種類 entry を置く。entry = -1 で未割り当てに戻す。"""
        def m(d):
            if d.mode != "slots":
                raise DegraderError(i18n.t("degrader.err.slots_only_use"))
            if entry != -1 and not 0 <= entry < len(d.entries):
                raise DegraderError(i18n.t("degrader.err.entry_missing"))
            for s in slots:
                k = int(s) - 1
                if not 0 <= k < d.n_slots:
                    raise DegraderError(i18n.t("degrader.err.slot_missing", slot=s))
                d.slot_map[k] = None if entry == -1 else entry
        return self._edit(did, i18n.t("degrader.undo.assign"), m)

    @Slot(str, "QVariantList", result=str)
    def setCounts(self, did: str, counts: list) -> str:
        """種類ごとのスロットの数で置き直す（種類の順にまとめて並べる。合計がスロットの総数になる）。"""
        def m(d):
            if d.mode != "slots":
                raise DegraderError(i18n.t("degrader.err.slots_only_use"))
            cs = [int(c) for c in counts]
            if len(cs) != len(d.entries) or any(c < 0 for c in cs):
                raise DegraderError(i18n.t("degrader.err.counts_mismatch"))
            if not 1 <= sum(cs) <= MAX_SLOTS:
                raise DegraderError(i18n.t("degrader.err.slot_total_range", max=MAX_SLOTS))
            d.slot_map = [i for i, c in enumerate(cs) for _ in range(c)]
            d.n_slots = len(d.slot_map)
        return self._edit(did, i18n.t("degrader.undo.counts"), m)

    @Slot(str, str, result=str)
    def setMode(self, did: str, mode: str) -> str:
        """slots → fractions は正確に換算して切り替える。fractions → slots は convertToSlots（総数を決める）。"""
        def m(d):
            if mode == d.mode:
                return
            if mode != "fractions":
                raise DegraderError(i18n.t("degrader.err.to_slots_first"))
            new = to_fractions(d)
            d.mode, d.entries = new.mode, new.entries
        return self._edit(did, i18n.t("degrader.undo.to_fractions"), m)

    @Slot(str, int, result="QVariant")
    def previewSlots(self, did: str, n: int) -> dict:
        """割合 → スロット（n 個）の丸めの見込み（書き換えない）。"""
        try:
            _, report, warns = to_slots(self._get(did), int(n))
        except DegraderError as e:
            return {"error": str(e), "report": [], "warnings": []}
        return {"error": "", "report": report, "warnings": [str(x) for x in warns]}

    @Slot(str, int, result="QVariant")
    def convertToSlots(self, did: str, n: int) -> dict:
        res = {}

        def m(d):
            new, report, warns = to_slots(d, int(n))
            d.mode, d.n_slots, d.slot_map, d.entries = new.mode, new.n_slots, new.slot_map, new.entries
            res.update(report=report, warnings=warns)
        err = self._edit(did, i18n.t("degrader.undo.to_slots"), m)
        return {"error": err, "report": res.get("report", []), "warnings": res.get("warnings", [])}

    # ---- ビームに付ける ----
    @Slot(str, str, result=str)
    def attach(self, beam_id: str, did: str) -> str:
        """ビームにディグレーダーを付ける（did が空なら外す）。"""
        b = self._ws().beams.get(beam_id)
        if b is None:
            return i18n.t("degrader.err.beam_missing")
        if did and did not in self._ws().degraders:
            return i18n.t("degrader.err.not_found")
        busy = [c for c in self._ws().calcs.values() if c.beam_id == beam_id and c.state == "running"]
        if busy:
            return i18n.t("degrader.err.beam_busy")

        def fn():
            b.degrader_id = did
            if did:
                self._ws().degraders[did].used_at = _now_iso()
        self._b._commit(i18n.t("degrader.undo.attach") if did else i18n.t("degrader.undo.detach"),
                        [("beam", beam_id), *([("degrader", did)] if did else [])], fn)
        self.changed.emit()
        return ""

    @Slot(str, result=str)
    def degraderOfBeam(self, beam_id: str) -> str:
        b = self._ws().beams.get(beam_id)
        return b.degrader_id if b is not None and b.degrader_id in self._ws().degraders else ""

    # ---- 確かめる（SR Module：遮蔽が止めるか・箔を抜けたあとのエネルギー） ----
    def _table_for(self, beam_mass: float, beam_z: int, e_max: float):
        b = self._b
        srim = resolve_srim_dir(b._cfg)
        work = Path(b._cfg.work_dir) if b._cfg.work_dir else None
        if srim is None or work is None:
            raise srmodule.SRModuleError(i18n.t("degrader.err.no_srim_setup"))

        def table(mat: Material):
            return srmodule.stopping_table(srim, work, beam_z, beam_mass, mat.density, mat.atoms, e_max)
        return table

    @Slot(str, result=str)
    def checkBeam(self, beam_id: str) -> str:
        """ビームに付けたディグレーダーを SR Module で確かめる（別スレッド）。結果は checks[beam_id]。"""
        ws = self._ws()
        bm = ws.beams.get(beam_id)
        if bm is None or bm.degrader_id not in ws.degraders:
            return i18n.t("degrader.err.pick_beam")
        if self._b._atomdata is None or bm.ion not in self._b._atomdata:
            return i18n.t("degrader.err.atomdata")
        el = self._b._atomdata[bm.ion]
        from srim_studio.core.trimin import Beam
        beam = Beam(bm.ion, el.z, bm.mass or el.mai_mass, bm.energy_keV)
        d = copy.deepcopy(ws.degraders[bm.degrader_id])
        try:
            table = self._table_for(beam.mass, beam.z, beam.energy_keV * 1.05)
        except srmodule.SRModuleError as e:
            self._checks[beam_id] = {"state": "failed", "error": str(e), "shields": [], "foils": []}
            self.checksChanged.emit()
            return str(e)
        self._checks[beam_id] = {"state": "running", "error": "", "shields": [], "foils": []}
        self.checksChanged.emit()

        def work():
            return {"state": "done", "error": "", "shields": check_shields(d, beam, table),
                    "foils": foil_estimates(d, beam, table)}

        def done(res):
            self._checks[beam_id] = res
            self.checksChanged.emit()

        def failed(e):
            self._checks[beam_id] = {"state": "failed", "error": str(e), "shields": [], "foils": []}
            self.checksChanged.emit()
        self._b._async.submit(work, on_done=done, on_error=failed)
        return ""

    # ---- 計画と実行 ----
    def _plan(self, calc_id: str):
        b = self._b
        ws = self._ws()
        c = ws.calcs.get(calc_id)
        if c is None:
            raise DegraderError("degrader.err.calc_missing")
        bm = ws.beams.get(c.beam_id)
        if bm is None or bm.degrader_id not in ws.degraders:
            raise DegraderError("degrader.err.no_degrader_on_beam")
        if b._atomdata is None:
            raise DegraderError("degrader.err.atomdata")
        name = safe_dir_name(f"{ws.materials[c.material_id].name}_{bm.ion}_{bm.energy_keV:g}keV")
        spec = to_jobspec(c, ws, name)
        if (errs := validate(spec, b._atomdata)):
            raise DegraderError(saved_value(coded_join(errs)))   # コードのまま（c.error に保存される）
        return plan_jobs(ws.degraders[bm.degrader_id], to_job(spec, b._atomdata)), c, spec

    @Slot(str, result="QVariant")
    def planFor(self, calc_id: str) -> dict:
        """実行の前に見せる：種類ごとのジョブ（重み・層・イオン数）、duty、注意。"""
        try:
            plan, _, _ = self._plan(calc_id)
        except DegraderError as e:
            return {"error": str(e)}
        _, warns = validate_degrader(plan.degrader)
        d = plan.degrader
        counts = d.counts() if d.mode == "slots" else [0] * len(d.entries)
        shares = mix(d).shares

        def slots_of(idx) -> int:
            return sum(counts[i] for i in idx) if d.mode == "slots" else 0
        sh_idx = [i for i, e in enumerate(d.entries) if e.kind == "shield"]
        return {"error": "", "warnings": [str(x) for x in warns], "duty": float(plan.duty), "dutyText": frac_text(plan.duty),
                "types": [{"key": t.key, "label": _type_label(t.label, t.kind), "kind": t.kind, "thicknessUm": t.thickness_um,
                           "weight": float(t.weight), "weightText": frac_text(t.weight),
                           "share": float(t.share), "shareText": frac_text(t.share),
                           "density": float(t.material.density) if t.material is not None else 0.0,
                           "slots": slots_of(t.entries),
                           "layers": [ly.name for ly in t.stack.inp.layers], "windowA": t.window_A,
                           "aligned": t.aligned, "nIons": t.stack.inp.n_ions,
                           "transmitIons": t.transmit.inp.n_ions if t.transmit else 0} for t in plan.types],
                # 遮蔽（ジョブは無い。ビームが試料に当たらない時間）。3 計算の絵で、種類の列の最後に止まる列として描く
                "shields": [{"label": d.entries[i].name(), "kind": "shield", "share": float(shares[i]),
                             "shareText": frac_text(shares[i]), "slots": counts[i] if d.mode == "slots" else 0,
                             "density": float(d.entries[i].material.density) if d.entries[i].material is not None else 0.0}
                            for i in sh_idx if shares[i] > 0],
                "totalIons": sum(j.inp.n_ions for j in plan.jobs()),
                "adjustments": [str(t.adjustment()) for t in plan.types if t.adjustment()]}

    @Slot(str, result=str)
    def start(self, calc_id: str) -> str:
        b = self._b
        if self._run_state["state"] != "idle" or b._run.state != "idle":
            return coded("degrader.err.other_running")
        b._refresh_srim()
        if not b._srim_ok:
            return b._srim_text
        if not b._cfg.work_dir or not b._cfg.out_dir:
            return coded("degrader.err.no_folders")
        try:
            plan, calc, spec = self._plan(calc_id)
        except DegraderError as e:
            return coded_error(e)      # シーケンスが c.error に入れるとき、今の言語の文でなくコードを保存する
        if calc.state not in ("draft", "failed", "cancelled"):
            return coded("degrader.err.not_runnable")
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        bundle = Path(b._cfg.out_dir) / f"{stamp}_{plan.base_name}_degrader"
        try:
            runner = b._runner_factory(resolve_srim_dir(b._cfg), b._cfg.work_dir, bundle / "raw", b._cfg.workers,
                                       no_draw=b._cfg.no_draw)
        except Exception as e:  # noqa: BLE001
            return coded("degrader.err.start_failed", error=e)
        self._runner = runner
        calc.state, calc.error, calc.result_dir = "running", None, None
        calc.snapshot = {**asdict(spec), "degrader": plan.degrader.to_dict()}   # runctl と同じく実行時の条件を残す
        b._undo.clear()
        b._save()
        b._refresh()
        self._eta.reset()
        self._run_state = {"state": "running", "calcId": calc_id, "progress": 0.0, "error": "",
                           "bundle": str(bundle), "jobs": [], "remainingSec": -1, "remainingText": "—"}
        self.runChanged.emit()
        self._timer.start()
        bm = self._ws().beams[calc.beam_id]
        el = b._atomdata[bm.ion]
        try:
            table = self._table_for(bm.mass or el.mai_mass, el.z, bm.energy_keV * 1.05)
        except srmodule.SRModuleError:
            table = None
        versions = {"srim-studio": _version(), "SRIM": "SRIM-2013"}
        try:
            precs, psrc = b._param_db()
            refs_db = (b._records, precs, {**psrc, **b._sources})
        except Exception:  # noqa: BLE001  読めなければ references が同梱のデータを読む
            refs_db = None

        def work():
            stack, trans = run_plan(runner, plan)
            checks = check_shields(plan.degrader, plan.sample.beam, table) if table else []
            return finish(plan, stack, trans, bundle, versions, checks, refs_db)
        b._async.submit(work, on_done=lambda s: self._done(calc_id, bundle, s),
                        on_error=lambda e: self._failed(calc_id, e))
        return ""

    def _tick(self) -> None:
        r = self._runner
        if r is None:
            return
        st = r.status()
        jobs = st.get("jobs", [])
        tot = sum(j["total_ions"] for j in jobs) or 1
        now = time.monotonic()
        self._eta.feed(st.get("eta_sec"), now)
        rem = self._eta.remaining(now)
        self._run_state.update(progress=min(1.0, sum(j.get("est_ions", j["done_ions"]) for j in jobs) / tot),
                               remainingSec=-1 if rem is None else int(math.ceil(rem)), remainingText=fmt_remaining(rem),
                               jobs=[{"name": j["name"], "state": j["state"], "doneIons": j.get("est_ions", j["done_ions"]),
                                      "totalIons": j["total_ions"], "stage": j.get("stage") or ""} for j in jobs])
        self.runChanged.emit()

    def activity(self) -> str:
        """ステータスバーのいまの一言（ディグレーダーの計算）。種類ごとのジョブと透過のジョブを 1 つの列で走らせる。"""
        jobs = self._run_state.get("jobs") or []
        if not jobs:
            return i18n.t("degrader.act.prepare")
        if all(j["state"] == "done" for j in jobs):
            return i18n.t("degrader.act.combine")
        if any(j.get("stage") == "writing" for j in jobs):
            return i18n.t("degrader.act.write")
        if any(j["state"] == "merging" for j in jobs):
            return i18n.t("degrader.act.merge")
        done = sum(j["state"] == "done" for j in jobs)
        return i18n.t("degrader.act.run", done=done, total=len(jobs))

    def _end(self, state: str, error: str = "") -> None:
        self._timer.stop()
        self._runner = None
        self._run_state.update(state="idle", error=error, last=state)
        self.runChanged.emit()

    def _done(self, calc_id: str, bundle: Path, summary: dict) -> None:
        b = self._b
        c = self._ws().calcs.get(calc_id)
        combined = Path(summary["folders"]["combined"])
        if c is not None:
            c.state, c.result_dir, c.error = "done", str(combined), None
        if str(bundle) not in self._ws().result_dirs:
            self._ws().result_dirs.append(str(bundle))
        for folder in summary["folders"].values():
            r, problems = scan_result_dir(folder, b._atomdata)
            if r is not None:
                b._results[r.id] = r
            b._result_problems += problems
        b._save()
        b._refresh()
        b.resultsRefreshed.emit()
        self._end("done")
        if not self.quiet:
            b._notify_ok(i18n.t("degrader.notice.done"), "success", "open_result")
        self.runFinished.emit({"state": "done", "calcId": calc_id, "summary": summary})

    def _failed(self, calc_id: str, e) -> None:
        b = self._b
        c = self._ws().calcs.get(calc_id)
        # run_plan の失敗は印（cancelled）で分ける（文は今の言語なので見ない）。ほかの例外は今までどおり文の中の状態の語
        cancelled = e.cancelled if isinstance(e, DegraderError) and hasattr(e, "cancelled") else "cancelled" in str(e)
        if c is not None:
            c.state, c.error = ("cancelled", None) if cancelled else ("failed", error_value(e))
        b._save()
        b._refresh()
        self._end("cancelled" if cancelled else "failed", "" if cancelled else str(e))
        if not self.quiet or not cancelled:
            b._notify(i18n.t("degrader.notice.cancelled") if cancelled else i18n.t("degrader.notice.failed", error=e),
                      "info" if cancelled else "danger")
        self.runFinished.emit({"state": "cancelled" if cancelled else "failed", "calcId": calc_id, "error": str(e)})

    @Slot()
    def cancel(self) -> None:
        """ステータスバー・画面の「中止」：いまのディグレーダーの計算と、シーケンスの残り（待ちも）を止める。"""
        if getattr(self._b, "_seq", None) is not None and self.busy():
            self._b._seq.cancel_current()
        self.cancel_runner()

    def cancel_runner(self) -> None:
        r = self._runner
        if r is not None:
            self._b._notify(i18n.t("degrader.notice.cancelling"))
            threading.Thread(target=r.cancel, daemon=True).start()

    def busy(self) -> bool:
        return self._run_state["state"] != "idle"

    # ---- 結果：合成を開いたときの種類ごとの重ね描きと表 ----
    @Slot(str, result="QVariant")
    def breakdown(self, result_id: str) -> dict:
        """合成（combined）の結果なら、種類ごとの結果と一緒に描く線と表。合成でなければ {}。"""
        b = self._b
        r = b._results.get(str(result_id))
        if r is None or r.path is None:
            return {}
        path = Path(r.path)
        f = path.parent / DEGRADER_FILE
        if path.name != "combined" or not f.is_file():
            return {}
        try:
            summ = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        by_path = {_key(x.path): x for x in b._results.values() if x.path is not None}
        folders, profiles = {}, {}
        try:
            profiles["combined"] = b._profiles.get(r)
            for key, folder in summ.get("folders", {}).items():
                if key == "combined":
                    continue
                rr = by_path.get(_key(folder))
                if rr is not None:
                    folders[key] = rr.id
                    profiles[key] = b._profiles.get(rr)
        except Exception:  # noqa: BLE001  読めない種類があっても合成だけは出す
            pass
        from .analysis_ctl import parse_state
        phi = parse_state(b.ws.analyses.get(r.id))["phi"]
        out = breakdown_of(summ, folders, profiles, phi)
        checks = summ.get("shield_checks") or []
        out.update(dutyText=summ.get("duty_text", ""), duty=float(summ.get("duty", 1.0)),
                   name=(summ.get("degrader") or {}).get("name", ""),
                   adjustments=_saved_texts(summ, "adjustments"), warnings=_saved_texts(summ, "warnings"),
                   shields=[{"label": render(c["label_msg"]) if "label_msg" in c else c.get("label", ""), "text": shield_text(c),
                             "stops": c.get("stops")} for c in checks])
        return out

    def is_degrader_calc(self, calc) -> bool:
        """この計算のビームにディグレーダーが付いているか（付いていれば、ふつうの実行ではなく start で走らせる）。"""
        ws = self._ws()
        c = ws.calcs.get(calc) if isinstance(calc, str) else calc
        bm = ws.beams.get(c.beam_id) if c is not None else None
        return bm is not None and bool(bm.degrader_id) and bm.degrader_id in ws.degraders

    @Slot(str, result=bool)
    def isDegraderCalc(self, calc_id: str) -> bool:
        return self.is_degrader_calc(str(calc_id))

    def shutdown(self, timeout: float = 10.0) -> None:
        """窓を閉じるとき：走らせている TRIM を止めて待つ（計算は中止として確定する）。"""
        r = self._runner
        if r is None:
            return
        self._timer.stop()
        try:
            r.cancel()
            r.wait(timeout)
        except Exception:  # noqa: BLE001  閉じる途中なので、止められなかった理由は atexit の cancel に任せる
            pass
        c = self._ws().calcs.get(self._run_state.get("calcId", ""))
        if c is not None and c.state == "running":
            c.state = "cancelled"
        self._runner = None
        self._run_state.update(state="idle", last="cancelled")


def _key(path) -> str:
    return os.path.normcase(str(Path(path).absolute()))


def _type_label(label: str, kind: str) -> str:
    """種類のジョブの名前。穴は保存した名前（言語に依らない）でなく、今の言語の種類の名前。"""
    return i18n.t("degrader.ed.kind.open") if kind == "open" else label


def _saved_texts(summ: dict, field: str) -> list[str]:
    """結果の degrader.json の注意：コードの欄（*_msgs。この版から）があれば今の言語で、無ければ旧い欄の文のまま。"""
    msgs = summ.get({"adjustments": "adjustment_msgs", "warnings": "warning_msgs"}[field])
    if isinstance(msgs, list):
        return [render(m) for m in msgs]
    return list(summ.get(field, []))


def _kind_label(kind, default=None) -> str:
    """種類の名前（穴・箔・遮蔽）。コードから辞書へ。"""
    return i18n.t(f"degrader.kind_label.{kind}") if kind in KINDS else (kind if default is None else default)


def _pct(v) -> str:
    return "—" if v is None else f"{100 * float(v):.1f} %"


def shield_text(row: dict) -> str:
    """遮蔽の確認の 1 行。書体に無い記号（≤ ≥）を使わず、数値の欄から組み立てる。"""
    # 飛程と比べていない遮蔽（材料か厚さが無い・旧版の「十分厚い（本人確認）」= declared）は、止める物として扱う
    if row.get("range_um") is None or row.get("stops") is None:
        return i18n.t("degrader.shield.declared")
    need = (row.get("range_um") or 0.0) + SHIELD_SIGMAS * (row.get("straggle_um") or 0.0)
    key = "degrader.shield.stops" if row["stops"] else "degrader.shield.may_not_stop"
    return i18n.t(key, sigmas=f"{SHIELD_SIGMAS:g}", need=f"{need:.3g}", thickness=f"{row.get('thickness_um') or 0:g}")


def breakdown_of(bundle_summary: dict, folders: dict, profiles: dict, phi: float | None) -> dict:
    """合成と種類ごとの dpa・注入濃度（at.%）の線と、種類ごとの表。Qt に依存しない（試験しやすいように）。

    profiles は種類の key と "combined" → Profile。線は 2 通り：寄与（重み w × 種類のプロファイル。足すと合成）と、
    そのスロットだけ（重みを掛けない。同じ Φ がそのスロットを通ったときの値）。phi が無ければ Φ = 1 ions/cm² あたり。"""
    use_phi = float(phi) if phi else 1.0
    comb = profiles["combined"]
    x = ((comb.lo_um + comb.hi_um) / 2).tolist()
    n = comb.n

    def dpa_of(p):
        return dpa_per_fluence(p) * use_phi

    def at_of(p):
        return p.ion * use_phi / n * 100
    types = []
    for t in bundle_summary.get("types", []):
        st = t.get("stats", {})
        e = st.get("mean_energy_keV")
        sd = st.get("energy_sd_keV")
        types.append({
            "key": t["key"], "label": _type_label(t["label"], t.get("kind", "")), "kind": t.get("kind", ""), "kindLabel": _kind_label(t.get("kind", ""), ""),
            "weight": float(t.get("weight", 0.0)), "weightText": t.get("weight_text", ""),
            "shareText": t.get("share_text", ""),
            "transmitted": _pct(st.get("transmitted_fraction")),
            # ホイールでの損失は積層のジョブの勘定（箔で止まった＋後方散乱）。docs/design/degrader.md §1
            "loss": _pct((st.get("stopped_in_foil_fraction") or 0.0) + (st.get("backscattered_fraction_stack") or 0.0))
            if st.get("stopped_in_foil_fraction") is not None else _pct(st.get("loss_fraction")),
            "stoppedInFoil": _pct(st.get("stopped_in_foil_fraction")) if t.get("kind") == "foil" else "—",
            "inSample": _pct(st.get("stopped_in_sample_fraction")),
            "meanEnergy": "—" if e is None else f"{e / 1000:.3g}",
            "energySd": "—" if sd is None else f"{sd / 1000:.2g}",
            "vacPerIon": "—" if st.get("vac_per_ion_in_sample") is None else f"{st['vac_per_ion_in_sample']:.4g}",
            "resultId": folders.get(t["key"], "")})
    out = {"x": x, "hasPhi": bool(phi), "types": types}
    for what, fn in (("dpa", dpa_of), ("at", at_of)):
        series, top = [], 0.0
        yc = np.asarray(fn(comb), dtype=float)
        series.append({"key": "combined", "label": i18n.t("degrader.combined"), "accent": True, "y": yc.tolist(), "yOwn": yc.tolist()})
        top = float(yc.max()) if yc.size else 0.0
        for t in types:
            p = profiles.get(t["key"])
            if p is None:
                continue
            own = np.asarray(fn(p), dtype=float)
            contrib = own * t["weight"]
            series.append({"key": t["key"], "label": t["label"], "accent": False, "y": contrib.tolist(),
                           "yOwn": own.tolist()})
        own_top = max((max(s["yOwn"]) if s["yOwn"] else 0.0) for s in series)
        ymax, ticks = nice_ticks(top)
        omax, oticks = nice_ticks(max(top, own_top))
        out[what] = {"series": series, "yMax": ymax, "yTicks": ticks, "yMaxOwn": omax, "yTicksOwn": oticks}
    return out


def _version() -> str:
    try:
        from importlib.metadata import version
        return version("srim-studio")
    except Exception:  # noqa: BLE001
        return "unknown"
