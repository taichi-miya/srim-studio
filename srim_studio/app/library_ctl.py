"""材料ライブラリ（R39）の画面向けの窓口。Backend.library として QML に出す。

値は core/library.py がいまの文献データから引く（Backend が持つ E_d・密度・SRIM 使用例の記録をそのまま使う）。
戻り値の約束は Backend と同じ：失敗の説明は文字列（成功は ""）、作ったものは id（失敗は "" と知らせ）。
"""
from __future__ import annotations

import json

from PySide6.QtCore import QObject, Signal, Slot

from srim_studio import i18n
from srim_studio.core.elements import SYMBOLS
from srim_studio.core.library import (LibraryContext, load_library, resolve_all, search as lib_search,
                                      tag_label, to_material)
from srim_studio.core.materials import Material, delete_user_preset, save_user_preset, user_presets
from srim_studio.core.workspace import LayerSpec, MaterialObj, _now_iso, new_id

LAYER_UM = 3.0          # 写した材料の層の厚さ（IA v2 の部品棚と同じ）


def _row(r: dict) -> dict:
    """一覧の 1 行（詳しくは entry()）。grade は密度のおすすめ度（論文の値の組なら空）。"""
    d = r["density"]
    formula = r["composition"].get("formula", "")
    title = r["title"]      # 札の 1 行目は短い名前、2 行目は subtitle（どちらも辞書の libdata）
    return {"id": "lib:" + r["id"], "entryId": r["id"], "isFormula": title == formula,
            "title": title.strip(), "subtitle": r["subtitle"],
            "grade": d.get("grade", "") if d["status"] == "ok" else "", "name": r["name"], "category": r["category"], "categoryLabel": r["categoryLabel"],
            "formula": r["composition"].get("formula", ""), "phase": r["phase"], "tags": r["tags"],
            "elements": [a["symbol"] for a in r["atoms"]], "status": r["status"], "missing": r["missing"],
            "density": d["value"] if d["status"] == "ok" else None,
            "densityText": f"{d['value']:g} g/cm³" if d["status"] == "ok" else i18n.t("cand.lib.needs_input")}


class MaterialLibrary(QObject):
    mineChanged = Signal()      # 「自分の材料」（利用者プリセット）が変わった

    def __init__(self, backend):
        super().__init__(backend)
        self._b = backend
        self._cats, self._entries = load_library()
        self._cache: tuple | None = None

    def _resolved(self) -> list[dict]:
        b = self._b
        precs, psrc = b._param_db()
        key = (i18n.current(), id(b._records), id(precs), id(b._usages), b._cfg.ed_policy, b._cfg.srim_usage_tol_at_pct,
               b._cfg.ed_trace_max_at_pct)
        if self._cache is None or self._cache[0] != key:
            ctx = LibraryContext(b._records, b._sources, precs, psrc, b._usages, b._cfg.ed_policy,
                                 b._cfg.srim_usage_tol_at_pct, b._cfg.ed_trace_max_at_pct)
            self._cache = (key, resolve_all(self._entries, ctx, self._cats))
        return self._cache[1]

    @Slot()
    def refresh(self) -> None:
        """引用数の更新などで、おすすめの順が変わったときに引き直す。"""
        self._cache = None

    @Slot(result="QVariantList")
    def categories(self) -> list:
        rs = self._resolved()
        return [{"id": c.id, "label": c.label, "count": sum(r["category"] == c.id for r in rs),
                 "complete": sum(r["category"] == c.id and r["status"] == "complete" for r in rs)}
                for c in self._cats]

    @Slot(result="QVariantList")
    def tags(self) -> list:
        return sorted({tag_label(t) for e in self._entries for t in e.tags})

    @Slot(str, str, str, str, result="QVariantList")
    def search(self, query: str, category: str, element: str, tag: str) -> list:
        """分類・元素・札で絞り、query で名前・化学式・別名を探す（空なら絞らない）。"""
        return [_row(r) for r in lib_search(self._resolved(), query, category, element, tag)]

    @Slot(str, str, str, result="QVariantList")
    def items(self, source: str, category: str, query: str) -> list:
        """部品棚の一覧。source が "mine" ならマイ材料。query が元素記号ちょうど（例「W」）なら、その元素を含むものに絞る。"""
        q = query.strip()
        if source == "mine":
            ql = q.lower()
            return [r for r in self._mine_rows() if not ql or ql in r["name"].lower() or ql in r["formula"].lower()
                    or q in r["elements"]]
        if q in SYMBOLS:
            return [_row(r) for r in lib_search(self._resolved(), "", category, q, "")]
        return [_row(r) for r in lib_search(self._resolved(), q, category, "", "")]

    def _mine_rows(self) -> list[dict]:
        cats = {r["id"]: r["category"] for r in self._resolved()}
        out = []
        for m in user_presets():
            ok = bool(m.density_source) and all(a.ed_source and "no record" not in a.ed_source for a in m.atoms)
            out.append({"id": "my:" + m.name, "name": m.name, "formula": m.formula, "density": m.density,
                        "densityText": f"{m.density:g} g/cm³", "category": cats.get(m.library_id, ""),
                        "elements": [a.symbol for a in m.atoms], "status": "complete" if ok else "needs_input",
                        "missing": [] if ok else [i18n.t("library.missing_source")], "grade": "", "isFormula": m.name == m.formula,
                        "libraryId": m.library_id, "tags": [], "title": m.name, "subtitle": ""})
        return out

    @Slot(str, result=str)
    def use(self, item_id: str) -> str:
        """部品棚の札（"lib:<id>" か "my:<名前>"）を押した：この作業に写す。"""
        if item_id.startswith("my:"):
            return self.createFromMine(item_id[3:])
        return self.createMaterial(item_id[4:] if item_id.startswith("lib:") else item_id)

    @Slot(str, result="QVariant")
    def entry(self, entry_id: str) -> dict:
        """1 件の中身：組成（出典）・密度（値・出典・おすすめ度・温度・理由）・元素ごとの E_d／lattice／surface（記録の id・理由）。"""
        r = next((x for x in self._resolved() if x["id"] == entry_id), None)
        return json.loads(json.dumps(r)) if r else {}

    def _add(self, mat: Material, name: str) -> str:
        b = self._b
        names = {x.name for x in b.ws.materials.values()}
        base, n = name, 2
        while name in names:
            name, n = f"{base} ({n})", n + 1
        mid = new_id("m")

        def fn():
            b.ws.materials[mid] = MaterialObj(mid, name, [LayerSpec(mat, LAYER_UM)], mat.note, _now_iso())
        b._commit(i18n.t("library.history.create", name=name), [("material", mid)], fn)
        b._search["material"] = ""
        b._set_selection("material", [mid])
        b._rebuild_rows()
        b._sync_selection()
        b.objectCreated.emit("material", mid)
        return mid

    @Slot(str, result=str)
    def createMaterial(self, entry_id: str) -> str:
        """ライブラリの材料を写して、作業用の材料を 1 つ作る（元に戻せる）。返り値は新しい材料の id（失敗は ""）。"""
        b = self._b
        r = next((x for x in self._resolved() if x["id"] == entry_id), None)
        if r is None:
            b._notify(i18n.t("library.err.no_entry"), "danger")
            return ""
        if b._atomdata is None:
            b._notify(i18n.t("library.err.no_atomdata"), "danger")
            return ""
        try:
            mat = to_material(r, b._atomdata)
        except ValueError as e:
            b._notify(str(e), "danger")
            return ""
        mid = self._add(mat, r["name"])
        name = b.ws.materials[mid].name
        if r["missing"]:
            b._notify_ok(i18n.t("library.notice.added_missing", name=name, items=i18n.t("library.sep").join(r["missing"])), "danger", "undo")
        else:
            b._notify_ok(i18n.t("library.notice.added", name=name), "success", "undo")
        return mid

    # ---- 自分の材料（利用者プリセット） ----

    @Slot(result="QVariantList")
    def mine(self) -> list:
        return [{"name": m.name, "formula": m.formula, "density": m.density, "densitySource": m.density_source,
                 "libraryId": m.library_id, "note": m.note} for m in user_presets()]

    @Slot(str, result=str)
    def saveToMine(self, material_id: str) -> str:
        """作業用の材料（1 層）を「自分の材料」に保存する。同じ名前があれば置き換える。"""
        m = self._b.ws.materials.get(str(material_id))
        if m is None:
            return i18n.t("library.err.no_material")
        if len(m.layers) != 1 or not m.layers[0].material.atoms:
            return i18n.t("library.err.save_one_layer")
        mat = Material.from_dict(json.loads(json.dumps(m.layers[0].material.to_dict())))
        mat.name = m.name
        if m.note and not mat.note:
            mat.note = m.note
        try:
            save_user_preset(mat)
        except OSError as e:
            return i18n.t("library.err.save_failed", reason=e.strerror or e)
        self.mineChanged.emit()
        self._b._notify_ok(i18n.t("library.notice.saved", name=m.name), "success")
        return ""

    @Slot(str, result=str)
    def createFromMine(self, name: str) -> str:
        m = next((x for x in user_presets() if x.name == name), None)
        if m is None:
            self._b._notify(i18n.t("library.err.no_mine"), "danger")
            return ""
        mid = self._add(m, m.name)
        self._b._notify_ok(i18n.t("library.notice.added_plain", name=self._b.ws.materials[mid].name), "success", "undo")
        return mid

    @Slot(str, int, str, result=str)
    def fillLayer(self, material_id: str, layer: int, item_id: str) -> str:
        """右の欄のライブラリ・マイ材料の行を、いま編集している材料の層に入れる（組成・密度・E_d を出典ごと。厚さはそのまま）。
        item_id は "lib:<id>" か "my:<名前>"。空なら成功、失敗は理由（知らせも出す）。"""
        b = self._b
        m, ly = b._layer(material_id, layer)
        if ly is None:
            msg = i18n.t("library.err.no_target")
            b._notify(msg, "danger")
            return msg
        missing: list = []
        if item_id.startswith("my:"):
            src = next((x for x in user_presets() if x.name == item_id[3:]), None)
            if src is None:
                msg = i18n.t("library.err.no_mine")
                b._notify(msg, "danger")
                return msg
            new = Material.from_dict(json.loads(json.dumps(src.to_dict())))
        else:
            eid = item_id[4:] if item_id.startswith("lib:") else item_id
            r = next((x for x in self._resolved() if x["id"] == eid), None)
            if r is None or b._atomdata is None:
                msg = i18n.t("library.err.no_entry") if r is None else i18n.t("library.err.no_atomdata")
                b._notify(msg, "danger")
                return msg
            try:
                new = to_material(r, b._atomdata)
            except ValueError as e:
                b._notify(str(e), "danger")
                return str(e)
            missing = list(r["missing"])
        i = int(layer)
        b._end_pick()
        b._layer_errors.pop((material_id, i), None)

        def fn():
            m.layers[i].material = new
        b._commit(i18n.t("library.history.fill", layer=i + 1, name=new.name), [("material", material_id)], fn)
        if missing:
            b._notify_ok(i18n.t("library.notice.filled_missing", layer=i + 1, name=new.name, items=i18n.t("library.sep").join(missing)), "danger", "undo")
        else:
            b._notify_ok(i18n.t("library.notice.filled", layer=i + 1, name=new.name), "success", "undo")
        return ""

    @Slot(str, result=str)
    def deleteMine(self, name: str) -> str:
        if not any(x.name == name for x in user_presets()):
            return i18n.t("library.err.no_mine")
        try:
            delete_user_preset(name)
        except OSError as e:
            return i18n.t("library.err.delete_failed", reason=e.strerror or e)
        self.mineChanged.emit()
        return ""
