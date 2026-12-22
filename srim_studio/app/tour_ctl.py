"""チュートリアルのツアー（docs/design/tutorial.md、設計 TM00_CS02）。QML から backend.tour として見える。

- 画面（screen）：opening（序章）→ intro（章の入口）→ step（段の吹き出し・確認問題）→ end（バッジと移り変わり）。
- 段は「読む」「操作」「確認問題」。操作の段は ☐ の項目ごとに条件を持ち、項目ごとに偽→真の変化で ✓ にする
  （"initial": true の項目だけ、入ったときに合っていれば最初から ✓）。✓ がそろっても勝手には進まない：〔次へ〕が押せるようになり、
  本人が押す（Enter でも）。指摘 32・33 の「急に次へ行った」「どう判定しているかわからない」をなくす。
- 出来事（ev.*）は段に入ってから画面が知らせたこと（i の札を開いた・周期表を開いた・計算モードを押した など）。
- 確認問題：予告 → 1 問ずつ。答えると固まり、まちがえた問は組の最後に（選択肢の順を入れ替えて）もう一度。
- 「この段を代わりにやる」は backend の同じ操作を呼ぶ。代わりにやった段は輪に数えず、本人がやり直すまでバッジは出ない。
- 練習は別の作業（練習用の workspace）で行い、本人の作業と結果には触らない（backend.enter_practice）。
"""
from __future__ import annotations

import copy
import os
import random
import re
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from srim_studio import i18n
from srim_studio.core.config import config_dir
from srim_studio.core.experiment import format_duration
from srim_studio.tutorial import cond, content as tc, sandbox
from srim_studio.tutorial.progress import CHAPTERS, TutorialStore, history_kind_label

PROMPT_ENV = "SRIM_STUDIO_TUTORIAL_PROMPT"     # "0" なら初回のダイアログを出さない（テスト用）
_ID_RE = re.compile(r"\{(id|result|run):([^}]+)\}")


def _dialog_save_at(title: str, start: str, name_filter: str) -> str:
    """保存のダイアログ（既定のファイル名つき）。テストでは差し替える。"""
    from PySide6.QtWidgets import QFileDialog
    Path(start).parent.mkdir(parents=True, exist_ok=True)
    return QFileDialog.getSaveFileName(None, title, start, name_filter)[0]


def _app_version() -> str:
    try:
        from importlib.metadata import version
        return version("srim-studio")
    except Exception:  # noqa: BLE001
        return "0.1.0"


class TourController(QObject):
    changed = Signal()          # 進み具合・バッジ・初回の答え
    stepChanged = Signal()      # 画面・いまの段（吹き出しの中身）
    checksChanged = Signal()    # ☐ の ✓（吹き出しの中だけ描き直す）
    quizChanged = Signal()
    awarded = Signal(str)       # バッジをもらった章（授与の動き）
    prepareRequested = Signal("QVariant")     # 画面だけで決まる準備（右の欄のタブ・節の開閉・スクロール）
    certificateRequested = Signal(str)        # 修了証を描いて、このパスに PNG で保存する

    def __init__(self, backend, store: TutorialStore | None = None):
        super().__init__(backend)
        self._b = backend
        self._store = store if store is not None else TutorialStore(config_dir() / "tutorial.json", self._c.version)
        self._values: dict | None = None
        self._active = False
        self._screen = ""             # opening・intro・step・end
        self._chapter = ""
        self._steps: list[dict] = []
        self._idx = 0
        self._redo = False            # 代わりにやった段だけのやり直し
        self._checks: list[dict] = []
        self._checked: list[bool] = []
        self._armed: list[bool] = []
        self._completed = False
        self._delegating = False
        self._reports: dict = {}
        self._visited: list[str] = []
        self._entry: dict = {"beams": set(), "calcs": set()}
        self._qz: dict = {}
        self._end: dict = {}
        self._prepared: list[str] = []
        self._message = ""
        self._auto_opened: set = set()
        self._eval_timer = QTimer(self)
        self._eval_timer.setSingleShot(True)
        self._eval_timer.setInterval(0)
        self._eval_timer.timeout.connect(self._evaluate)
        b = backend
        for sig in (b.selectionChanged, b.focusPathChanged, b.inspectorChanged, b.shellChanged, b.undoStateChanged,
                    b.resultsRefreshed, b._run.changed, b._run.previewsChanged, b._analysis.changed,
                    b._degraders.changed, b.currentKindChanged, b._seq.changed):
            sig.connect(self._schedule)
        b._analysis.changed.connect(self._track_region)
        self._was_busy = False
        b._run.changed.connect(self._busy_changed)
        b._seq.changed.connect(self._busy_changed)
        b.srimChanged.connect(self.changed)
        b._run.runFinished.connect(self._on_run_finished)
        b._run.estimateFailed.connect(lambda _code, msg: self._active and self.report("estimate_error", str(msg)))
        b._seq.changed.connect(self._on_seq_changed)

    @property
    def _c(self) -> tc.Content:
        """いまの言語の章と確認問題。"""
        return tc.load()

    # ---- 値 ----
    def values(self) -> dict:
        if self._values is None:
            from srim_studio.tutorial.answers import compute
            self._values = compute()
        return self._values

    def _live_values(self) -> dict:
        """吹き出しに差し込む、いまの画面の値（試し撃ちの突き抜けの数・並列数・所要時間 など）。"""
        v = dict(self.values())
        st = self.state()
        pv = st["practice"].get("preview") or {}
        v["pv_transmitted"] = float(pv.get("transmitted") or 0)
        c = st["practice"].get("calc") or {}
        v["threads"] = float(c.get("threads") or self._b._cfg.workers)
        v["eta"] = c.get("eta") or i18n.t("tour.eta_default")
        if not self._srim():
            v["why_no_mine"] = i18n.t("tour.why_no_srim")
        elif not st["tour"]["has_mine"]:
            v["why_no_mine"] = i18n.t("tour.why_no_calc")
        else:
            v["why_no_mine"] = ""
        return v

    @property
    def store(self) -> TutorialStore:
        return self._store

    def _srim(self) -> bool:
        b = self._b
        return bool(b._srim_ok and b._atomdata is not None)

    def _meta(self) -> dict:
        return (self._b.ws.ui.get("tutorial") or {}) if self._b.practice_active() else {}

    def _ids(self) -> dict:
        return self._meta().get("ids") or {}

    def _id(self, key: str) -> str:
        return self._ids().get(key, "")

    def _mine_rid(self) -> str:
        c = self._b.ws.calcs.get(self._id("mine_calc")) if self._b.practice_active() else None
        if c is None or c.state != "done" or not c.result_dir:
            return ""
        rid = sandbox.result_id(Path(c.result_dir))
        return rid if self._b._exists("result", rid) else ""

    def result_ids(self) -> dict[str, str]:
        out = {k: sandbox.result_id(Path(v)) for k, v in (self._meta().get("aliases") or {}).items()}
        mine = self._mine_rid()
        if mine:
            out["mine"] = mine
        out["main"] = mine or out.get("A.kp", "")
        return out

    def _alias_of(self, rid: str) -> str:
        ids = self.result_ids()
        if rid and rid == ids.get("mine"):
            return "mine"
        for k, v in ids.items():
            if v == rid and k not in ("main", "mine"):
                return k
        return rid

    # ---- 状態（条件の評価に使う。Qt 非依存の dict） ----
    def _needs(self) -> str:
        return " ".join(c.get("cond", "") for c in self._checks)

    def state(self) -> dict:
        b = self._b
        practice = b.practice_active()
        ids = self._ids()
        st: dict = {"sandbox": {"active": practice}, "srim": {"available": self._srim()},
                    "run": {"busy": self._busy(), "state": b._run.state},
                    "ui": {"mode": b._get_mode(), "setup_step": b._get_step(), "kind": b._kind,
                           "inspector": {"focus": self._focus()},
                           "current_beam": b._sel["beam"][-1] if b._sel["beam"] else ""},
                    "ev": copy.deepcopy(self._reports),
                    "tour": {"prepared_calc": bool(ids.get("prepared_calc")), "has_mine": bool(self._mine_rid())},
                    "practice": {}, "analysis": {}, "ed": {"recommendation": {}}}
        if not practice:
            return st
        ws = b.ws
        need = self._needs()
        pr = st["practice"]
        m = ws.materials.get(ids.get("mat", ""))
        if m is not None:
            mat = m.layers[0].material if m.layers else None
            pr["material"] = {"id": m.id, "library_id": mat.library_id if mat else "",
                              "density": mat.density if mat else None, "density_source": mat.density_source if mat else "",
                              "layers": [{"thickness_um": ly.width_um} for ly in m.layers]}
            if "density_pick" in need and mat is not None:
                rows = b.paramCandidates(m.id, 0, "density", "")
                hit = next((r for r in rows if r.get("applied")), None)
                pr["density_pick"] = {"value": hit["value"], "phase": hit["phase"]} if hit else {}
            if "ed.recommendation" in need and mat is not None and mat.atoms:
                try:
                    recs = b._recs(mat)
                    st["ed"]["recommendation"] = {k: {"tier": r.tier} for k, r in recs.items()}
                except Exception:  # noqa: BLE001
                    pass
        pr["selected_material"] = b._sel["material"][-1] if b._sel["material"] else ""
        pr["beams_new"] = len(set(ws.beams) - self._entry["beams"])
        sel_b = b._sel["beam"][-1] if b._sel["beam"] else ""
        bm = ws.beams.get(sel_b)
        if bm is not None:
            pr["beam"] = {"id": bm.id, "ion": bm.ion, "energy_keV": bm.energy_keV, "charge": bm.charge,
                          "is_new": bm.id not in self._entry["beams"]}
        pr["selected_beams"] = [i for i in b._sel["beam"] if i in ws.beams]
        pr["si_beam"] = {"id": ids.get("si_beam", "")}
        he = ws.beams.get(ids.get("he", ""))
        if he is not None:
            d = ws.degraders.get(he.degrader_id) if he.degrader_id else None
            pr["he_beam"] = {"id": he.id, "degrader_id": he.degrader_id, "preset_id": d.preset_id if d else ""}
        sel_c = b._sel["calc"][-1] if b._sel["calc"] else ""
        pr["selected_calc"] = sel_c
        nc = ws.calcs.get(sel_c)
        pr["new_calc"] = (sel_c if nc is not None and sel_c not in self._entry["calcs"] and nc.material_id == ids.get("mat")
                          and nc.beam_id == ids.get("si_beam") else None)
        c = ws.calcs.get(ids.get("calc", ""))
        if c is not None:
            ci = b._run.conc_of(c)        # 走らせる本数（分割の図と同じ。おまかせならすすめた本数）
            pr["calc"] = {"id": c.id, "mode": c.calc, "n_ions": c.n_ions, "state": c.state,
                          "threads": ci["conc"], "auto": ci["auto"], "split": c.split}
            if "eta" in str(self._step().get("body", "")):
                est = b._run.estimateFor([c.id], b._cfg.workers)
                pr["calc"]["eta"] = est.get("totalText") if est.get("totalMinutes", -1) >= 0 else ""
            pv = b._run.previewFor(c.id)
            pr["preview"] = {"exists": bool(pv) and not pv.get("error") and pv.get("paths") is not None,
                             "error": (pv.get("error") or "") if pv else (self._reports.get("estimate_error") or ""),
                             "ok": bool(pv.get("ok")) if pv else False,
                             "target_um": pv.get("targetUm") if pv else None,
                             "transmitted": pv.get("transmitted") if pv else None}
            if True:          # このPCに合う並列数（3-8 の条件。おまかせなら applied）
                adv = b._run.concAdvice(c.id)
                pr["advice"] = {"state": adv.get("state", "none"), "best": adv.get("best"), "applied": bool(adv.get("applied"))}
        an = b._analysis
        rid = an._rid or ""
        a = st["analysis"]
        a["result_id"] = self._alias_of(rid) if rid and len(b._sel["result"]) <= 1 else (None if not rid else "compare")
        sel_r = [x for x in b._sel["result"] if b._exists("result", x)]
        a["selection"] = [self._alias_of(x) for x in sel_r]
        a["selection_count"] = len(sel_r)
        if len(sel_r) == 1:
            a["result_id"] = self._alias_of(sel_r[0])
        a["phi"] = an._state["phi"] if an._valid else None
        a["selected_region"] = an._selected if an._valid else None
        a["regions_visited"] = list(self._visited)
        if an._valid:
            pl = an._state["plan"]
            a["plan"] = {k: pl.get(k) for k in ("mode", "target_dpa", "current_uA", "charge", "area_cm2")}
            po = an._v.get("planOut", {})
            a["planOut"] = {"time_s": po.get("timeS"), "region_id": po.get("regionId")}
        return st

    def _focus(self) -> list:
        b = self._b
        f = list(b._focus)
        if not b._focus_field or len(f) < 3:
            return []
        return [b._focus_field, f[3] if len(f) >= 4 else f[2]]

    def _busy(self) -> bool:
        b = self._b
        return b._run.state != "idle" or b._degraders.busy() or b._seq._queue is not None

    def _track_region(self) -> None:
        an = self._b._analysis
        if self._active and an._valid and an._selected and (not self._visited or self._visited[-1] != an._selected):
            self._visited.append(an._selected)

    def _busy_changed(self) -> None:
        busy = self._busy()
        if busy != self._was_busy:
            self._was_busy = busy
            self.changed.emit()

    def _on_seq_changed(self) -> None:
        if self._active and self._b._seq._queue is not None:
            if not self._reports.get("run_started"):
                self._reports["run_started"] = True
                self._schedule()

    @Slot()
    def showStoreNotice(self) -> None:
        """記録を読んだときの知らせ（壊れていて退避した・新しくなった）を一度だけ出す。"""
        if self._store.notice:
            self._b._notify(self._store.notice, self._store.notice_tone)
            self._store.notice = ""

    def _on_run_finished(self, info) -> None:
        if not self._b.practice_active():
            return
        c = self._b.ws.calcs.get(self._id("calc"))
        if c is not None and c.state == "done" and c.result_dir:
            self._ids()["mine_calc"] = c.id
            self._b._save()
        self._schedule()

    # ---- QML に見える値 ----
    def _step(self) -> dict:
        return self._steps[self._idx] if self._active and self._screen == "step" and 0 <= self._idx < len(self._steps) else {}

    def _variant(self, s: dict) -> dict:
        """差し替え（variants の when が真）を重ねた段。"""
        if not s:
            return {}
        out = dict(s)
        if s.get("variants"):
            st = self.state()
            for v in s["variants"]:
                if cond.check(v["when"], st):
                    out.update({k: val for k, val in v.items() if k != "when"})
                    break
        return out

    def _counter(self, s: dict) -> str:
        counted = self._c.counted_steps(self._chapter)
        if s.get("kind") == "quiz" or s.get("id") not in counted:
            return i18n.t("tour.counter.quiz", n=self._chapter)
        return i18n.t("tour.counter.step", n=self._chapter, i=counted.index(s["id"]) + 1, total=len(counted))

    def resolve_anchor(self, ref: str) -> str:
        name, arg = tc.anchor_parts(ref)
        a = self._c.anchors.get(name)
        if a is None:
            return ""
        ids = self.result_ids()

        def repl(m) -> str:
            kind, key = m.group(1), m.group(2)
            key = arg if key == "arg" else key
            if kind == "result":
                return ids.get(key, "")
            if kind == "run":
                cid = self._id(key)
                r = next((r for r in self._b.ws.runs.values() if cid in r.batch_ids), None) if cid else None
                return r.id if r else ""
            return self._id(key)
        out = []
        for on in [a["objectName"]] + ([a["alt"]] if a.get("alt") else []):
            on = _ID_RE.sub(repl, on).replace("{arg}", arg)
            if not on.endswith(".") and not on.endswith("_"):
                out.append(on)
        return "|".join(out)      # 「|」の後ろは同じ働きの別の部品（狭いとき・自分の結果が無いとき）

    def _render(self, text: str, vals: dict) -> str:
        try:
            return tc.render(text or "", vals)
        except (KeyError, ValueError):
            return text or ""

    def _notes(self, s: dict) -> list:
        return [{"mark": n["mark"], "text": n["text"], "doi": n.get("doi", ""),
                 "link": ("https://doi.org/" + n["doi"]) if n.get("doi") else
                         (("https://www.osti.gov/biblio/" + n["osti"]) if n.get("osti") else "")}
                for n in s.get("notes", [])]

    def _step_info(self) -> dict:
        if not self._active:
            return {}
        if self._screen != "step":
            return {"screen": self._screen, "chapterId": self._chapter}
        s = self._variant(self._step())
        if not s:
            return {}
        vals = self._live_values()
        anchors = [x for x in (self.resolve_anchor(a) for a in s.get("anchors", [])) if x]
        where = {}
        for a in s.get("anchors", []):
            where.update(self._c.anchors.get(tc.anchor_parts(a)[0], {}).get("where", {}))
        ch = self._c.chapter(self._chapter)
        info = {"screen": "step", "id": s["id"], "kind": s["kind"], "counter": self._counter(s),
                "index": self._idx, "count": len(self._steps), "chapterId": self._chapter, "chapterTitle": ch["title"],
                "badge": ch["badge"], "title": self._render(s.get("title", ""), vals),
                "body": self._render(s.get("body", ""), vals), "more": self._render(s.get("more", ""), vals),
                "look": [self._render(x, vals) for x in s.get("look", [])], "notes": self._notes(s),
                "figure": s.get("figure", ""), "busyStep": bool(s.get("busy")),
                "anchors": anchors, "where": where, "canBack": self._idx > 0 and not self._redo,
                "completed": self._completed, "prepared": list(self._prepared) if self._idx == self._first_idx() else [],
                "quiz": list(s.get("quiz", [])), "note": s.get("note", ""), "prepare": dict(s.get("prepare", {}))}
        return info

    def _first_idx(self) -> int:
        return 0

    def _check_info(self) -> list:
        if not self._active or self._screen != "step":
            return []
        st = self.state()
        out = []
        for i, ck in enumerate(self._checks):
            warn = ""
            if not self._checked[i]:
                for w in ck.get("warn", []):
                    if cond.check(w["cond"], st):
                        warn = w["text"]
            out.append({"text": ck["text"], "done": self._checked[i], "warn": warn, "enter": bool(ck.get("enter"))})
        return out

    def _ring(self, c: str) -> dict:
        return self._store.ring(c, self._c.counted_steps(c), self._c.quiz_ids(c))

    def _card_info(self) -> dict:
        """序章・章の入口・章の終わりのカードの中身。"""
        if not self._active or self._screen not in ("opening", "intro", "end"):
            return {}
        if self._screen == "opening":
            op = self._c.opening
            boxes = []
            for bx in op.get("boxes", []):
                ch = self._c.chapter(bx["chapter"])
                boxes.append({"chapter": bx["chapter"], "title": ch["title"], "text": bx["text"], "badge": ch["badge"],
                              "minutes": round(self._c.minutes(bx["chapter"]))})
            return {"screen": "opening", "title": op["title"], "lead": op["lead"], "boxes": boxes, "can": list(op["can"]),
                    "note": op["note"], "minutes": round(self._c.minutes())}
        ch = self._c.chapter(self._chapter)
        rec = self._store.chapter(self._chapter)
        base = {"screen": self._screen, "chapterId": self._chapter, "chapterJa": i18n.t("tour.chapter_n", n=self._chapter),
                "title": ch["title"], "badge": ch["badge"], "badgeName": ch["badge_name"], "ring": self._ring(self._chapter),
                "earnedAt": rec["badge"]["earned_at"] or ""}
        if self._screen == "intro":
            return {**base, "goal": ch["goal"], "learn": list(ch["learn"]), "minutes": round(self._c.minutes(self._chapter)),
                    "quizCount": len(self._c.quiz_ids(self._chapter)), "resume": rec["state"] == "in_progress" and bool(rec["step"]),
                    "prepared": list(self._prepared)}
        nxt = next((c for c in CHAPTERS if int(c) > int(self._chapter)), "")
        locked = bool(nxt) and bool(self._c.chapter(nxt).get("needs_srim")) and not self._srim()
        return {**base, "doneLine": ch["done_line"], "did": list(ch["did"]), "justEarned": bool(self._end.get("badge")),
                "certified": bool(self._end.get("certified")), "delegated": len(self._store.delegated_steps(self._chapter)),
                "quizLeft": sum(1 for q in self._c.quiz_ids(self._chapter) if not self._store.quiz(self._chapter, q)["solved"]),
                "next": nxt, "nextTitle": self._c.chapter(nxt)["title"] if nxt else "", "nextLocked": locked,
                "badgeCount": sum(1 for v in self._store.badges().values() if v),
                "certifiedAt": self._store.data["certification"]["issued_at"] or ""}

    active = Property(bool, lambda s: s._active, notify=stepChanged)
    screen = Property(str, lambda s: s._screen if s._active else "", notify=stepChanged)
    step = Property("QVariant", lambda s: s._step_info(), notify=stepChanged)
    card = Property("QVariant", lambda s: s._card_info(), notify=stepChanged)
    checks = Property("QVariantList", lambda s: s._check_info(), notify=checksChanged)
    message = Property(str, lambda s: s._message, notify=stepChanged)

    def _progress(self) -> dict:
        st = self._store
        chs = []
        for c in CHAPTERS:
            ch = st.chapter(c)
            meta = self._c.chapter(c)
            locked = bool(meta.get("needs_srim")) and not self._srim()
            label = ""
            if ch["state"] == "in_progress" and ch["step"]:
                try:
                    counted = self._c.counted_steps(c)
                    sid = ch["step"]
                    label = (i18n.t("tour.resume_label.step", n=c, i=counted.index(sid) + 1, total=len(counted))
                             if sid in counted else i18n.t("tour.resume_label.quiz", n=c))
                except ValueError:
                    label = ""
            r = self._ring(c)
            chs.append({"id": c, "title": meta["title"], "short": meta.get("short", ""), "badge": meta["badge"],
                        "badgeName": meta["badge_name"], "state": ch["state"], "earnedAt": ch["badge"]["earned_at"] or "",
                        "doneAt": ch["done_at"] or "", "label": label, "locked": locked,
                        "delegated": len(st.delegated_steps(c)), "minutes": round(self._c.minutes(c), 1),
                        "ringDone": r["done"], "ringTotal": r["total"],
                        "ring": (r["done"] / r["total"]) if r["total"] else 0.0,
                        "ringDelegated": (r["delegated"] / r["total"]) if r["total"] else 0.0})
        badges = sum(1 for x in chs if x["earnedAt"])
        cf = st.data["certification"]
        cur = next((x for x in chs if x["state"] == "in_progress"), None)
        return {"chapters": chs, "badges": badges, "certifiedAt": cf["issued_at"] or "",
                "history": [{**h, "kind": history_kind_label(h.get("kind", ""))} for h in cf["history"]],
                "dot": bool(st.data["dot"]), "firstAnswer": st.first_answer or "",
                "resumeLabel": cur["label"] if cur else "", "resumeChapter": cur["id"] if cur else "",
                "current": cur["id"] if cur else (self._chapter or ""),
                "name": st.data["certificate"]["name"], "affiliation": st.data["certificate"]["affiliation"],
                "srim": self._srim(), "notice": st.notice, "totalMinutes": round(self._c.minutes()),
                "appVersion": _app_version(), "contentVersion": self._c.version}

    progress = Property("QVariant", _progress, notify=changed)
    firstLaunchPending = Property(bool, lambda s: s._store.first_answer is None and os.environ.get(PROMPT_ENV, "1") != "0",
                                  notify=changed)
    srimAvailable = Property(bool, lambda s: s._srim(), notify=changed)
    busy = Property(bool, lambda s: s._busy(), notify=changed)

    def _rings(self) -> dict:
        return {c: self._ring(c) for c in CHAPTERS}

    def _save(self) -> None:
        try:
            self._store.save(self._rings())
        except OSError as e:
            self._b._notify(i18n.t("tour.err.save_failed", reason=e.strerror or e), "danger")
        self.changed.emit()

    # ---- 初回のダイアログ ----
    @Slot(str)
    def answerFirstLaunch(self, answer: str) -> None:
        if answer not in ("accepted", "later", "declined"):
            return
        self._store.set_first_answer(answer)
        self._save()
        if answer == "accepted":
            self.start("1")

    @Slot()
    def clearFirstLaunch(self) -> None:
        """設定の「初回の答えを戻す」：次の起動でまた聞く。"""
        self._store.data["first_launch"] = {"answer": None, "at": None}
        self._store.data["dot"] = False
        self._save()

    # ---- 始める・続ける・中断 ----
    def _enter(self) -> str:
        b = self._b
        if b.practice_active():
            return ""
        d = sandbox.sandbox_dir()
        try:
            ws, notice = sandbox.open_or_create(d / "workspace.json", d / "results", self._srim())
        except OSError as e:
            return i18n.t("tour.err.practice_failed", reason=e.strerror or e)
        reason = b.enter_practice(ws, str(d / "results"))
        if notice and not reason:
            b._notify(notice, "info")
        return reason

    @Slot(str, result=str)
    def start(self, chapter: str) -> str:
        """その章の入口を出す（途中なら続きから）。練習用の作業に入る。まだ第 1 章を始めていなければ、先に序章。"""
        return self._start(str(chapter), fresh=True)

    def _start(self, c: str, fresh: bool) -> str:
        if c not in CHAPTERS:
            return i18n.t("tour.err.no_chapter")
        if self._c.chapter(c).get("needs_srim") and not self._srim():
            msg = i18n.t("tour.err.needs_srim", chapter=i18n.t("tour.chapter_n", n=c))
            self._b._notify(msg, "info")
            return msg
        before = self._b._notice
        reason = self._enter()
        if reason:
            self._b._notify(reason, "info")
            return reason
        rec = self._store.chapter(c)
        self._prepared = []
        if rec["state"] != "in_progress":          # はじめから・もう一度：その章の用意（§8.2）
            self._prepared = self._rebuild(c, fresh)
        self._chapter, self._steps, self._redo = c, list(self._c.steps(c)), False
        self._active = True
        self._end = {}
        if c == "1" and rec["state"] == "not_started" and not self._store.data.get("opening_seen"):
            self._screen = "opening"
        else:
            self._screen = "intro"
        self._save()
        self.stepChanged.emit()
        self.checksChanged.emit()
        self.quizChanged.emit()
        self._notice_language(before)
        return ""

    def _notice_language(self, before: dict) -> None:
        """別の言語で作った練習用の作業を開いた：章の文と名前が合わないので、最初からにするよう勧める（自動では作り直さない）。
        作った言語といまの言語の組ごとに 1 回だけ。知らせた言語は練習用の作業の lang_notice に残す（作り直すと消える）。
        before はこの操作の前の知らせ。この操作でほかの知らせ（記録を保存できない・例題を写し直したなど）が出たか、
        保存の失敗を知らせている間は、それを残して何も書かない（次に開いた時に知らせる）。"""
        b = self._b
        if b._save_failed or (b._notice is not before and b._notice["text"]):
            return
        made = sandbox.other_language(b.ws)
        if made is None:
            return
        meta, lang = b.ws.ui["tutorial"], i18n.current()
        told = meta.get("lang_notice")
        told = told if isinstance(told, list) else []
        if lang in told:
            return
        meta["lang_notice"] = [*told, lang]
        if not b._save():              # 残せなければ、失敗の知らせを優先して次に開いた時にまた知らせる
            meta.pop("lang_notice")
            if told:
                meta["lang_notice"] = told
            return
        b._notify(i18n.t("tour.practice_other_language", language=i18n.LANGUAGE_NAMES[made]), "info", "practice_reset")

    @Slot()
    def begin(self) -> None:
        """序章・章の入口の〔始める〕。"""
        if not self._active:
            return
        if self._screen == "opening":
            self._store.data["opening_seen"] = True
            self._screen = "intro"
            self._save()
            self.stepChanged.emit()
            return
        if self._screen != "intro":
            return
        c = self._chapter
        rec = self._store.chapter(c)
        steps = self._steps
        start_id = rec["step"] if rec["state"] == "in_progress" and rec["step"] else steps[0]["id"]
        self._store.start_chapter(c, start_id)
        self._screen = "step"
        self._go(next((i for i, s in enumerate(steps) if s["id"] == start_id), 0))

    @Slot()
    def later(self) -> None:
        """序章・章の入口の〔あとで〕：初回のダイアログの「あとで」と同じ（札に点）。"""
        if self._screen == "opening" and self._store.first_answer in (None, "accepted"):
            self._store.data["dot"] = True
        self.suspend()

    @Slot(result=str)
    def resume(self) -> str:
        cur = next((c for c in CHAPTERS if self._store.chapter(c)["state"] == "in_progress"), None)
        if cur is None:
            cur = next((c for c in CHAPTERS if not self._store.chapter(c)["badge"]["earned_at"]
                        and not (self._c.chapter(c).get("needs_srim") and not self._srim())), "1")
        return self.start(cur)

    @Slot(result=str)
    def nextChapter(self) -> str:
        """章の終わりの〔第 N 章へ〕：前の章で本人が作った物を、そのまま使って続ける。"""
        nxt = next((c for c in CHAPTERS if int(c) > int(self._chapter or "0")), "")
        if not nxt:
            self.suspend()
            return ""
        return self._start(nxt, fresh=False)

    @Slot(str, result=str)
    def redoDelegated(self, chapter: str) -> str:
        """代わりにやった段だけを、本人がやり直す。"""
        c = str(chapter)
        ids = self._store.delegated_steps(c)
        if not ids:
            return i18n.t("tour.err.no_delegated")
        before = self._b._notice
        reason = self._enter()
        if reason:
            return reason
        self._chapter, self._redo = c, True
        self._steps = [s for s in self._c.steps(c) if s["id"] in ids]
        calc = self._b.ws.calcs.get(self._id("calc"))
        if c == "3" and (calc is None or calc.state != "draft"):
            # 実行済みのバッチは変えられない（§8.3）：新しい練習のバッチで、第 3 章の段を最初から自分でやり直す
            self._rebuild("3", fresh=True)
            self._steps = list(self._c.steps(c))
        self._active, self._screen, self._end, self._prepared = True, "step", {}, []
        self._go(0)
        self._notice_language(before)
        return ""

    def _rebuild(self, c: str, fresh: bool) -> list[str]:
        """その章の練習の物を用意する（計算中は作り直さない）。返り値は「用意したもの」の一言。"""
        b = self._b
        if b.busy_reason():
            return []
        said = sandbox.build_chapter(b.ws, c, self._srim(), fresh=fresh)
        if c in ("1", "3"):
            b._run._previews.clear()
        # 作り直した物に、前の章の「元に戻す」が効かないようにする（押すと用意した物を壊すため）
        b._undo.clear()
        b.undoStateChanged.emit()
        if b._notice.get("action"):
            b._notice = {"text": "", "tone": "info", "action": "", "actionLabel": "", "anchor": ""}
            b.noticeChanged.emit()
        b._save()
        b._refresh()
        b._degraders.changed.emit()
        b._seq.changed.emit()
        return said

    @Slot()
    def suspend(self) -> None:
        """中断：本人の作業に戻る。段は記録してあるので、次は同じ段から。"""
        self._active, self._screen = False, ""
        self._steps, self._qz, self._reports, self._checks, self._checked, self._armed = [], {}, {}, [], [], []
        self._b.leave_practice()
        if self._b._notice.get("action") == "practice_reset":      # 練習の外では意味がない
            self._b._notify("")
        self._update_blank()
        self._save()
        self.stepChanged.emit()
        self.checksChanged.emit()
        self.quizChanged.emit()

    @Slot()
    def finish(self) -> None:
        self.suspend()

    @Slot(result=str)
    def resetPractice(self) -> str:
        """「練習を最初からにする」：練習用の作業を作り直す（バッジと章の記録は消さない）。"""
        b = self._b
        was, chapter = self._active, self._chapter
        if b.practice_active():
            self.suspend()
        d = sandbox.sandbox_dir()
        try:
            sandbox.create(d / "workspace.json", d / "results", self._srim())
        except OSError as e:
            return i18n.t("tour.err.rebuild_failed", reason=e.strerror or e)
        b._notify(i18n.t("tour.practice_reset"), "success")
        if was and chapter:
            self._store.reset_chapter(chapter)
            return self.start(chapter)
        return ""

    @Slot(str)
    def resetChapter(self, chapter: str) -> None:
        c = str(chapter)
        if self._active and self._chapter == c:
            self.suspend()
        self._store.reset_chapter(c)
        self._save()

    @Slot()
    def resetAll(self) -> None:
        if self._active:
            self.suspend()
        self._store.reset_all()
        d = sandbox.sandbox_dir()
        if (d / "workspace.json").exists():
            try:
                sandbox.create(d / "workspace.json", d / "results", self._srim())
            except OSError:
                pass
        self._save()

    @Slot(str, str)
    def setCertificate(self, name: str, affiliation: str) -> None:
        self._store.data["certificate"] = {"name": str(name or "").strip()[:80],
                                           "affiliation": str(affiliation or "").strip()[:120]}
        self._save()

    @Slot(result=str)
    def certificateDefaultPath(self) -> str:
        """修了証の既定の書き出し先（%USERPROFILE%\\SRIMStudio。ドキュメントは OneDrive のことがあるので使わない）。"""
        base = os.environ.get("USERPROFILE") or str(Path.home())
        return str(Path(base) / "SRIMStudio" / "SRIMStudio_certificate.png")

    @Slot(result=str)
    def pickCertificatePath(self) -> str:
        return _dialog_save_at(i18n.t("tour.cert.dialog_title"), self.certificateDefaultPath(), i18n.t("tour.cert.png_filter")) or ""

    @Slot(str, result=str)
    def exportCertificate(self, path: str) -> str:
        """修了証を PNG で書き出す（画面が Certificate を描いて保存し、certificateSaved で知らせる）。path が空なら選ばせる。"""
        if not self._store.data["certification"]["issued_at"]:
            return i18n.t("tour.err.not_certified")
        p = path or self.pickCertificatePath()
        if not p:
            return ""
        if not p.lower().endswith(".png"):
            p += ".png"
        Path(p).parent.mkdir(parents=True, exist_ok=True)
        self.certificateRequested.emit(p)
        return ""

    @Slot(str, result=str)
    def certificateSaved(self, path: str) -> str:
        if path and Path(path).is_file():
            self._b._notify(i18n.t("tour.cert.exported", name=Path(path).name), "success")
            return ""
        self._b._notify(i18n.t("tour.cert.export_failed"), "danger")
        return i18n.t("tour.err.export_failed")

    # ---- 段の移動 ----
    def _go(self, i: int) -> None:
        self._completed = False
        self._delegating = False
        self._message = ""
        while 0 <= i < len(self._steps):
            s = self._steps[i]
            if s.get("when") and not cond.check(s["when"], self.state()):
                if not self._redo and s["kind"] != "quiz":
                    self._store.step_done(self._chapter, s["id"], False)      # 条件で飛ばした段は、やったことにする
                i += 1
                continue
            break
        if i >= len(self._steps):
            self._end_chapter()
            return
        self._idx = i
        raw = self._steps[i]
        if not self._redo:
            self._store.set_step(self._chapter, raw["id"])
        self._reports, self._visited, self._qz = {}, [], {}
        b = self._b
        self._entry = {"beams": set(b.ws.beams), "calcs": set(b.ws.calcs)}
        s = self._variant(raw)
        self._prepare(s)
        s = self._variant(raw)                      # 準備で状態が変わったら（結果を開いた など）選び直す
        self._checks = [dict(c) for c in s.get("checks", [])]
        self._checked = [False] * len(self._checks)
        self._armed = [False] * len(self._checks)
        if s["kind"] == "quiz":
            unsolved = [q for q in s.get("quiz", []) if not self._store.quiz(self._chapter, q)["solved"]]
            self._qz = {"phase": "intro" if unsolved else "done", "queue": unsolved, "pos": 0, "result": None,
                        "perm": {}, "retry": {}, "total": len(s.get("quiz", []))}
            self._completed = not unsolved
        self._update_blank()
        if s["kind"] == "operate":
            st = self.state()
            for k, ck in enumerate(self._checks):
                ok = cond.check(ck["cond"], st)
                if ok and ck.get("initial"):
                    self._checked[k] = True
                elif not ok:
                    self._armed[k] = True
            if self._checks and all(self._checked):
                self._complete(False)
        elif s["kind"] == "read":
            self._completed = True
        self._save()
        self.stepChanged.emit()
        self.checksChanged.emit()
        self.quizChanged.emit()
        self.prepareRequested.emit(dict(s.get("prepare", {})))

    def _end_chapter(self) -> None:
        c = self._chapter
        qids = self._c.quiz_ids(c)
        st = self._store
        if self._redo:
            earned = st.try_badge(c, qids)
        else:
            earned = st.finish_chapter(c, qids)
        certified = st.try_certify(_app_version())
        self._end = {"badge": earned, "certified": certified}
        self._screen = "end"
        self._steps, self._idx, self._qz = [], 0, {}
        self._checks, self._checked, self._armed = [], [], []
        self._update_blank()
        self._save()
        self.stepChanged.emit()
        self.checksChanged.emit()
        self.quizChanged.emit()
        if earned:
            self.awarded.emit(c)

    @Slot()
    def next(self) -> None:
        if self._screen in ("opening", "intro"):
            self.begin()
            return
        s = self._step()
        if not s:
            return
        if s["kind"] == "read":
            self._store.step_done(self._chapter, s["id"], False)
            self._go(self._idx + 1)
        elif self._completed:
            self._go(self._idx + 1)

    @Slot()
    def back(self) -> None:
        if self._active and self._screen == "step" and self._idx > 0 and not self._redo:
            self._go(self._idx - 1)

    @Slot()
    def reveal(self) -> None:
        """「ここへ移る」：段の場所（モード・段・選択・右の欄）に合わせ直す。"""
        s = self._variant(self._step())
        if s:
            self._prepare(s, resets=False)
            b = self._b
            w = next((x for x in reversed(self._wheres(s)) if x), {})
            if w.get("mode") and b._get_mode() != w["mode"]:
                b.mode = w["mode"]
            if "step" in w and b._get_mode() == "setup":
                b.step = int(w["step"])
            if w.get("inspector") and not b._get_insp():
                b.setInspectorShown(True)
            if any(x.get("pane") == "left" for x in self._wheres(s)):
                b.leftCollapsed = False
            self.prepareRequested.emit({**dict(s.get("prepare", {})), **({"refTab": w["refTab"]} if "refTab" in w else {})})

    # ---- 準備（段に入るとき） ----
    def _sel_target(self, key: str) -> tuple[str, str]:
        ids = self._ids()
        if key == "mat":
            return "material", ids.get("mat", "")
        if key in ("he", "si_beam"):
            return "beam", ids.get(key, "")
        if key == "calc":
            return "calc", ids.get("calc", "")
        return "", ""

    def _prepare(self, s: dict, resets: bool = True) -> None:
        b = self._b
        p = s.get("prepare", {})
        if resets:
            for r in s.get("reset", []):
                self._reset(r)
        want = [self.result_ids().get(tc.anchor_parts(a)[1], "") for a in s.get("anchors", [])
                if tc.anchor_parts(a)[0] == "history.item"]
        back = [rid for rid in want if rid and rid in b.ws.hidden_results]
        if back:          # 目印の例題を一覧から外していたら戻す（外したままだと選べず、段を進められない。指摘 31）
            b.ws.hidden_results = [h for h in b.ws.hidden_results if h not in back]
            b._save()
            b._refresh()
            b.resultsRefreshed.emit()
        if "mode" in p and b._get_mode() != p["mode"]:
            b.mode = p["mode"]
        if "select" in p:
            kind, oid = self._sel_target(p["select"])
            if oid and b._exists(kind, oid) and (b._sel[kind] != [oid] or b._kind != kind):
                b.select(kind, oid, "single")
        if p.get("result"):
            rid = self.result_ids().get(p["result"], "")
            if rid and b._exists("result", rid) and b._sel["result"] != [rid]:
                b.openResult(rid, 0)
        if "step" in p and p.get("mode", "setup") == "setup" and b._get_mode() == "setup":
            b.step = int(p["step"])
        if p.get("inspector"):
            b.setInspectorShown(True)
        if p.get("left") and b.leftCollapsed:
            b.leftCollapsed = False
        if p.get("focus"):
            f = p["focus"]
            mid = self._id("mat")
            path = ["material", mid, f[1]] if isinstance(f[1], int) else ["material", mid, 0, f[1]]
            b.setFocusField(path, f[0])
        wheres = self._wheres(s)
        for w in wheres:
            if w.get("inspector") and w.get("mode", b._get_mode()) == b._get_mode() and not b._get_insp():
                b.setInspectorShown(True)
        # 1440 px 未満では右の欄が中央に重なる：目印が中央にだけある段では閉じる（重なった欄が目印を隠して押せない、を作らない）
        if b._narrow and wheres and not p.get("inspector") and b._get_insp()                 and not any(w.get("inspector") for w in wheres)                 and not any(self._c.anchors.get(tc.anchor_parts(a)[0], {}).get("alt") for a in s.get("anchors", [])):
            b.setInspectorShown(False)
        if any(w.get("pane") == "left" for w in self._wheres(s)) and b.leftCollapsed:
            b.leftCollapsed = False
        if b._narrow and any(self._c.anchors.get(tc.anchor_parts(a)[0], {}).get("alt") for a in s.get("anchors", [])) \
                and not b._get_insp() and b._get_mode() == "setup":
            b.setInspectorShown(True)

    def _wheres(self, s: dict) -> list[dict]:
        return [self._c.anchors.get(tc.anchor_parts(a)[0], {}).get("where", {}) for a in s.get("anchors", [])]

    def _mat(self):
        m = self._b.ws.materials.get(self._id("mat"))
        return m

    def _reset(self, r: str) -> None:
        b = self._b
        ws = b.ws
        key, _, arg = r.partition(":")
        if key == "focus":
            mid = self._id("mat")
            if b._focus_field and mid in ws.materials:
                b.setFocusPath(["material", mid])
        elif key == "mat.empty":
            if self._srim():
                m = self._mat()
                if m is not None and m.layers and m.layers[0].material.atoms:
                    sandbox.build_chapter(ws, "1", True)
                    b._save()
                    b._refresh()
        elif key == "mat.densitySource":
            m = self._mat()
            if m is not None and m.layers:
                mat = m.layers[0].material
                src = self._ids().get("lib_density_source")
                if src and mat.density_source != src and abs((mat.density or 0) - 3.21) < 0.01:
                    mat.density, mat.density_source = 3.21, src
                    b._save()
                    b._refresh()
        elif key == "mat.thickness":
            m = self._mat()
            if m is not None and m.layers and abs(m.layers[0].width_um - float(arg)) > 1e-9:
                m.layers[0].width_um = float(arg)
                b._run._previews.pop(self._id("calc"), None)
                b._save()
                b._refresh()
        elif key == "he.detach":
            bm = ws.beams.get(self._id("he"))
            if bm is not None and bm.degrader_id:
                bm.degrader_id = ""
                b._save()
                b._refresh()
                b._degraders.changed.emit()
        elif key == "calc.ions":
            c = ws.calcs.get(self._id("calc"))
            if c is not None and c.state == "draft" and c.n_ions == 10000:
                c.n_ions = int(arg)
                b._save()
                b._refresh()
        elif key == "calc.preview":
            b._run._previews.pop(self._id("calc"), None)
            b._run.previewsChanged.emit()
        elif key in ("A.phi", "A.plan", "A.region"):
            rid = self.result_ids().get("A.kp", "")
            st = copy.deepcopy(ws.analyses.get(rid) or {})
            if key == "A.phi":
                st["phi"], st["phi_text"] = None, ""
            elif key == "A.plan":
                from .analysis_ctl import empty_state
                st["plan"] = empty_state()["plan"]
            ws.analyses[rid] = st
            b._save()
            b._analysis.sync()
            if key == "A.region" and b._analysis._valid:
                b._analysis.selectRegion("damage_layer")
        elif key == "visited":
            self._visited = []

    # ---- 条件の評価 ----
    def _schedule(self, *_a) -> None:
        if self._active:
            self._eval_timer.start()

    def _evaluate(self) -> None:
        if not self._active or self._screen != "step":
            return
        b = self._b
        if b._run.state == "estimating" and not self._reports.get("estimate_started"):
            self._reports["estimate_started"] = True
        if (b._run.state == "running" or b._seq._queue is not None) and not self._reports.get("run_started"):
            self._reports["run_started"] = True
        s = self._variant(self._step())
        if s:
            self._auto_open_inspector(s)
        if not s or s["kind"] != "operate":
            return
        st = self.state()
        changed = False
        for k, ck in enumerate(self._checks):
            if self._checked[k]:
                continue
            ok = cond.check(ck["cond"], st)
            if ok and (self._armed[k] or ck.get("initial")):
                self._checked[k] = True
                changed = True
            elif not ok:
                self._armed[k] = True
        if changed or any(ck.get("warn") for ck in self._checks):
            self.checksChanged.emit()
        if changed and all(self._checked) and not self._completed:
            self._complete(self._delegating)

    def _auto_open_inspector(self, s: dict) -> None:
        """段の途中で本人がモードを替え、次の目印が閉じた右の欄の中にあるとき（1440 px 未満）、その欄を 1 回だけ開く。"""
        b = self._b
        if not b._narrow or b._get_insp():
            return
        mode = b._get_mode()
        key = (s.get("id"), mode)
        if key in self._auto_opened:
            return
        if any(w.get("inspector") and w.get("mode") == mode for w in self._wheres(s)):
            self._auto_opened.add(key)
            b.setInspectorShown(True)

    def _capture(self, s: dict) -> None:
        cap = s.get("capture") or {}
        b = self._b
        ids = self._ids()
        for key, what in cap.items():
            if what == "beam" and b._sel["beam"]:
                ids[key] = b._sel["beam"][-1]
            elif what == "new_calc":
                nc = self.state()["practice"].get("new_calc")
                if nc:
                    ids[key] = nc
                    ids["prepared_calc"] = False
        if s.get("id") == "1-2":
            m = self._mat()
            if m is not None and m.layers:
                ids["lib_density_source"] = m.layers[0].material.density_source
        if cap or s.get("id") == "1-2":
            b._save()

    def _complete(self, delegated: bool) -> None:
        s = self._variant(self._step())
        self._capture(s)
        if not self._redo or True:
            self._store.step_done(self._chapter, s["id"], delegated)
        self._completed = True
        self._message = i18n.t("tour.done_for_you") if delegated else i18n.t("tour.done")
        self._save()
        self.stepChanged.emit()
        self.checksChanged.emit()
        if self._redo and self._idx == len(self._steps) - 1:
            pass

    @Slot(str, "QVariant")
    def report(self, event: str, value) -> None:
        """画面だけで決まる出来事（i の札・ライブラリの中身・周期表・計算モード・切り替え・参考文献 など）を知らせる。"""
        if hasattr(value, "toVariant"):
            value = value.toVariant()
        ev = str(event)
        if ev == "references_viewed" and isinstance(value, str):
            value = self._alias_of(value)
            if value == self.result_ids().get("main") or value == "main":
                value = "mine" if self.result_ids().get("mine") else "A.kp"
        if ev == "breakdown_basis":
            if int(value) == 1:
                self._reports["breakdown_own"] = True
            elif self._reports.get("breakdown_own"):
                self._reports["breakdown_back"] = True
        self._reports[ev] = value
        self._schedule()

    # ---- 代わりにやる ----
    @Slot(result=str)
    def delegate(self) -> str:
        s = self._variant(self._step())
        if not s or s["kind"] != "operate" or self._completed:
            return ""
        self._delegating = True
        self._armed = [True] * len(self._checks)
        b = self._b
        ids = self._ids()
        for op in s.get("delegate", []):
            name, args = op[0], op[1:]
            if name == "report":
                self.report(args[0], args[1])
            elif name == "useLibrary":
                b.library.fillLayer(ids.get("mat", ""), 0, "lib:" + args[0])
            elif name == "focus":
                mid = ids.get("mat", "")
                path = ["material", mid, args[1]] if isinstance(args[1], int) else ["material", mid, 0, args[1]]
                b.setFocusField(path, args[0])
            elif name == "pickDensity":
                rows = b.paramCandidates(ids.get("mat", ""), 0, "density", "")
                r = next((x for x in rows if args[0] in x["phase"] and abs(x["value"] - float(args[1])) < 5e-4), None)
                if r:
                    b.applyParamRecord(ids.get("mat", ""), 0, "density", "", r["id"])
            elif name == "thickness":
                b.edit("material", [ids.get("mat", "")], "layer0.width_um", float(args[0]))
            elif name == "goToBeams":
                b.select("material", ids.get("mat", ""), "single")
                b.goToBeams()
            elif name == "newBeamLine":
                bid = b.create("beam")
                if bid:
                    b.applyBeamLine(bid, args[0])
            elif name == "select":
                kind, key = args[0], args[1]
                oid = ids.get(key, key)
                if b._exists(kind, oid):
                    b.select(kind, oid, "single")
            elif name == "attachWheel":
                bid = ids.get("he", "")
                did = ids.get("wheelB") if not self._srim() else b.degraders.createFromPreset("kasada-18")
                if did:
                    b.degraders.attach(bid, did)
            elif name == "makeCalc":
                b.select("material", ids.get("mat", ""), "single")
                b.select("beam", ids.get("si_beam", ""), "single")
                b.createFlowCalcs()
                b.step = 2
            elif name == "calcMode":
                b.edit("calc", [ids.get("calc", "")], "calc", int(args[0]))
                self.report("calc_mode", int(args[0]))
            elif name == "ions":
                b.edit("calc", [ids.get("calc", "")], "n_ions", int(args[0]))
            elif name == "estimate":
                b.select("calc", ids.get("calc", ""), "single")
                b.run.estimate([ids.get("calc", "")])
            elif name == "thicken":
                b.focusLastLayerThickness(ids.get("calc", ""))
                b.step = 0
                self.report("thicken", True)
            elif name == "step":
                b.step = int(args[0])
            elif name == "applyAdvice":
                b.run.applyConcAdvice(ids.get("calc", ""))
            elif name == "run":
                b.seq.runBatches([ids.get("calc", "")])
            elif name == "mode":
                b.mode = args[0]
            elif name == "openResult":
                rid = self.result_ids().get(args[0], "")
                if rid:
                    b.openResult(rid, 0)
            elif name == "compareWithA":
                mine, a = self.result_ids().get("mine", ""), self.result_ids().get("A.kp", "")
                if mine and a:
                    b.openResult(mine, 0)
                    b.select("result", a, "toggle")
            elif name == "phi":
                b.analysis.setPhi(str(args[0]))
            elif name == "region":
                b.analysis.selectRegion(str(args[0]))
            elif name == "plan":
                b.analysis.setPlanMode(args[0])
                b.analysis.setPlanRegion("")
                for k, v in args[1].items():
                    b.analysis.setPlan(k, v)
        self._schedule()
        return ""

    # ---- 確認問題 ----
    def _perm(self, qid: str) -> list[list[int]]:
        """小問ごとの選択肢の並び（元の番号の列）。もう一度出すときは入れ替える。"""
        if qid not in self._qz.get("perm", {}):
            q = self._c.quizzes[qid]
            self._qz.setdefault("perm", {})[qid] = [list(range(len(p.get("options", [])))) for p in q["parts"]]
        return self._qz["perm"][qid]

    def _shuffle(self, qid: str) -> None:
        q = self._c.quizzes[qid]
        n = self._qz["retry"].get(qid, 0)
        rnd = random.Random(f"{qid}-{n}")
        out = []
        for p in q["parts"]:
            k = len(p.get("options", []))
            order = list(range(k))
            if k > 1:
                for _ in range(8):
                    rnd.shuffle(order)
                    if order != self._perm(qid)[len(out)]:
                        break
            out.append(order)
        self._qz["perm"][qid] = out

    def _quiz_info(self) -> dict:
        s = self._step()
        if not s or s.get("kind") != "quiz" or not self._qz:
            return {}
        z = self._qz
        vals = self.values()
        base = {"phase": z["phase"], "note": s.get("note", ""), "total": z["total"], "title": s.get("title", ""),
                "count": len(z["queue"]), "solvedCount": sum(1 for q in s.get("quiz", []) if self._store.quiz(self._chapter, q)["solved"])}
        if z["phase"] != "ask":
            return base
        qid = z["queue"][z["pos"]]
        q = self._c.quizzes[qid]
        rec = self._store.quiz(self._chapter, qid)
        res = z.get("result")
        perm = self._perm(qid)
        parts = []
        for i, p in enumerate(q["parts"]):
            pr = (res or {}).get("parts", [{}] * len(q["parts"]))[i] if res else {}
            opts = []
            for orig in perm[i]:
                st = ""
                if res and p["type"] != "number" and p["type"] != "duration":
                    chosen = pr.get("chosen")
                    picked = orig in chosen if isinstance(chosen, list) else orig == chosen
                    correct = orig in p["answer"] if isinstance(p["answer"], list) else orig == int(p["answer"])
                    st = ("right" if correct else "wrong") if picked else ("missed" if correct else "")
                opts.append({"text": tc.render(p.get("options", [])[orig], vals), "orig": orig, "state": st})
            parts.append({"id": p["id"], "type": p["type"], "label": tc.render(p.get("label", ""), vals),
                          "unit": p.get("unit", ""), "options": opts,
                          "ok": pr.get("ok") if res else None, "feedback": pr.get("feedback", "") if res else "",
                          "answerText": tc.answer_text(p, vals) if res else "",
                          "given": pr.get("given", "") if res else "",
                          "error": z.get("errors", {}).get(i, "") if not res else ""})
        hints_n = rec.get("hints", 0) if not res else rec.get("hints", 0)
        shown = min(z.setdefault("hints", {}).get(qid, 0), len(q.get("hints", [])))
        return {**base, "qid": qid, "pos": z["pos"] + 1, "retry": qid in z["queue"][:z["pos"]],
                "qtitle": q["title"], "prompt": tc.render(q["prompt"], vals), "parts": parts,
                "hints": [tc.render(h, vals) for h in q.get("hints", [])][:shown],
                "hintsLeft": len(q.get("hints", [])) - shown, "locked": res is not None,
                "ok": bool(res and res["ok"]), "explain": tc.render(q.get("explain", ""), vals) if res else "",
                "solution": tc.render(q.get("solution", ""), vals) if res else "", "hintsUsed": hints_n,
                "last": z["pos"] + 1 >= len(z["queue"]) and (res is None or res["ok"])}

    quiz = Property("QVariant", _quiz_info, notify=quizChanged)

    @Slot()
    def quizBegin(self) -> None:
        if self._qz.get("phase") == "intro" and self._qz["queue"]:
            self._qz.update(phase="ask", pos=0, result=None, errors={})
            self.quizChanged.emit()
            self.stepChanged.emit()

    @Slot(str, "QVariantList", result="QVariant")
    def answer(self, qid: str, answers: list) -> dict:
        """答えを採点して固める。answers は小問ごとの値（数値の欄は文字列、選ぶ問は元の番号、複数は元の番号のリスト）。
        読めない数値（error）は固めずに理由だけ返す。"""
        if hasattr(answers, "toVariant"):
            answers = answers.toVariant()
        z = self._qz
        q = self._c.quizzes.get(qid)
        if q is None or z.get("phase") != "ask" or z["queue"][z["pos"]] != qid or z.get("result") is not None:
            return {"ok": False, "locked": True}
        vals = self.values()
        results = []
        for i, p in enumerate(q["parts"]):
            a = answers[i] if i < len(answers) else None
            if hasattr(a, "toVariant"):
                a = a.toVariant()
            r = tc.check_part(p, a, vals)
            r["chosen"] = a
            r["given"] = str(a) if p["type"] in ("number", "duration") else ""
            results.append(r)
        errs = {i: r["error"] for i, r in enumerate(results) if r["error"]}
        if errs:
            z["errors"] = errs
            self.quizChanged.emit()
            return {"ok": False, "errors": [r["error"] for r in results]}
        ok = all(r["ok"] for r in results)
        rec = self._store.quiz(q["chapter"], qid)
        rec["tries"] += 1
        z["result"] = {"ok": ok, "parts": results}
        z["errors"] = {}
        if ok:
            rec["solved"] = True
            self._update_blank()
        else:
            rec["solution_viewed"] = True            # 解説を見た。組の最後にもう一度（本人の決定 4・5）
            z["queue"].append(qid)
            z["retry"][qid] = z["retry"].get(qid, 0) + 1
        self._save()
        self.quizChanged.emit()
        return {"ok": ok, "feedback": [r["feedback"] for r in results]}

    @Slot()
    def quizNext(self) -> None:
        z = self._qz
        if z.get("phase") != "ask" or z.get("result") is None:
            return
        z["pos"] += 1
        z["result"], z["errors"] = None, {}
        if z["pos"] >= len(z["queue"]):
            z["phase"] = "done"
            self._completed = True
            self._store.step_done(self._chapter, self._step()["id"], False)
            self._message = i18n.t("tour.quiz.all_passed")
            self._save()
            self.stepChanged.emit()
        else:
            qid = z["queue"][z["pos"]]
            if z["retry"].get(qid, 0) > 0:
                self._shuffle(qid)
        self.quizChanged.emit()

    @Slot(str)
    def hint(self, qid: str) -> None:
        q = self._c.quizzes.get(qid)
        z = self._qz
        if q is None or z.get("phase") != "ask" or z.get("result") is not None:
            return
        n = z.setdefault("hints", {}).get(qid, 0)
        if n < len(q.get("hints", [])):
            z["hints"][qid] = n + 1
            rec = self._store.quiz(q["chapter"], qid)
            rec["hints"] = max(rec.get("hints", 0), n + 1)
            self._save()
        self.quizChanged.emit()

    def _update_blank(self) -> None:
        """計算の流れの空欄（確認問題の段）：まだ解けていない問の箱だけ空にし、答えの数を隠す。"""
        s = self._step()
        blank = []
        if s and s.get("kind") == "quiz":
            blank = [n for n, q in zip(s.get("blank", []), s.get("quiz", []))
                     if not self._store.quiz(self._chapter, q)["solved"]]
        a = self._b._analysis
        mask = set(s.get("mask", [])) if s and s.get("kind") == "quiz" and blank else set()
        if blank != a.blank or mask != a.mask:
            a.blank, a.mask = blank, mask
            a.changed.emit()
            a.flowChanged.emit()

    # ---- 練習中の Tips・修了証のための補助 ----
    def practice_tips(self) -> list:
        from srim_studio.core import tips as T
        items, _ = T.load_tips(Path(tc.HERE) / "tips.json")
        return [{**t, "origin": "tutorial", "imageUrl": ""} for t in items]

    @Slot(result=str)
    def durationText(self) -> str:
        return format_duration(self._c.minutes() * 60)
