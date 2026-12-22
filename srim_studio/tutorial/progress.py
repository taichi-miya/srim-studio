"""チュートリアルの記録（%LOCALAPPDATA%\\SRIMStudio\\tutorial.json、版 2）。Qt には依存しない。

この PC の中だけに置く（外へは送らない）。章ごとの段・確認問題の記録、章ごとのバッジ（ジムバッジ 4 つ）、認定、修了証の名前を持つ。
- バッジ：その章を最後まで進み、代わりにやった段が残っておらず、確認問題が全部合格したとき。最初にもらった日は消さない。
- 代わりにやった段（delegated）は、本人がやり直すまでバッジを出さない（本人の決定 2026-12-12）。
- まちがえた問は、組の最後にもう一度出し、自分で正解し直したら合格（記録に solution_viewed と回数）。
- 認定：4 つのバッジがそろった最初の日。章のやり直しで消さない。
- 版 1（バッジ 1 つ・判 4 つ）からの移り：中身が変わったので全章を「まだ」に戻し、旧版の認定は certification.history に残す。
"""
from __future__ import annotations

import copy
import json
import os
from datetime import date, datetime
from pathlib import Path

from srim_studio import i18n

STORE_VERSION = 2
CHAPTERS = ("1", "2", "3", "4")
ANSWERS = ("accepted", "later", "declined")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _today() -> str:
    return date.today().isoformat()


LEGACY_KINDS = {"旧版（バッジ 1 つ）": "v1"}    # i18n: keep 保存済みの決まり文句を読む


def history_kind_label(kind: str) -> str:
    """certification.history の kind の表示の文（保存の文は変えない）。知らない値はそのまま。"""
    code = LEGACY_KINDS.get(kind) if isinstance(kind, str) else None
    return i18n.t("tutorial.history_kind." + code) if code else kind


def empty_chapter() -> dict:
    return {"state": "not_started", "step": "", "started_at": None, "done_at": None,
            "steps": {}, "quiz": {}, "badge": {"earned_at": None}}


def empty(content_version: str) -> dict:
    return {"version": STORE_VERSION, "content_version": content_version,
            "first_launch": {"answer": None, "at": None}, "dot": False, "opening_seen": False,
            "chapters": {c: empty_chapter() for c in CHAPTERS},
            "certification": {"issued_at": None, "app_version": None, "content_version": None, "history": []},
            "certificate": {"name": "", "affiliation": ""}}


def _quiz_rec(v: dict) -> dict:
    return {"tries": int(v.get("tries", 0)), "solved": bool(v.get("solved")),
            "solution_viewed": bool(v.get("solution_viewed")), "hints": int(v.get("hints", 0))}


class TutorialStore:
    """tutorial.json の読み書き。書き込みは一時ファイル → os.replace。読めないときは .bak に退避して空から始める。"""

    def __init__(self, path: Path, content_version: str):
        self.path = Path(path)
        self.content_version = content_version
        self.notice_tone = "info"    # "danger"＝退避した／読めなかった、"info"＝新しくなった
        self.notice = ""             # 読み込みで起きたこと（壊れていた・新しくなった）。画面が一度だけ出す
        self.existed = self.path.exists()
        self.data = self._load()

    # ---- 読み書き ----
    def _load(self) -> dict:
        if not self.path.exists():
            return empty(self.content_version)
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or not isinstance(raw.get("version"), int) or raw["version"] > STORE_VERSION:
                raise ValueError("version")
            data = self._from_v1(raw) if raw["version"] == 1 else self._normalize(raw)
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            bak = self.path.with_name(self.path.name + ".bak")
            try:
                os.replace(self.path, bak)
                self.notice_tone = "danger"
                self.notice = i18n.t("tutorial.progress.unreadable_backed_up", name=self.path.name, bak=bak.name)
            except OSError:
                self.notice_tone = "danger"
                self.notice = i18n.t("tutorial.progress.unreadable_no_backup")
            return empty(self.content_version)
        if data.get("content_version") != self.content_version:
            moved = [c for c, ch in data["chapters"].items() if ch["state"] == "in_progress"]
            for c in moved:
                data["chapters"][c] = {**empty_chapter(), "badge": data["chapters"][c]["badge"]}
            data["content_version"] = self.content_version
            if moved and not self.notice:
                self.notice_tone = "info"
                names = i18n.t("tutorial.progress.sep").join(i18n.t("tutorial.progress.chapter_n", id=c) for c in moved)
                self.notice = i18n.t("tutorial.progress.content_changed", chapters=names)
        return data

    def _from_v1(self, raw: dict) -> dict:
        """版 1 → 版 2。初回の答え・修了証の名前は引き継ぎ、章は全部「まだ」。旧版の認定は history に残す。"""
        d = empty(self.content_version)
        fl = raw.get("first_launch") or {}
        if isinstance(fl, dict) and fl.get("answer") in ANSWERS:
            d["first_launch"] = {"answer": fl["answer"], "at": fl.get("at")}
        d["dot"] = bool(raw.get("dot", False))
        cert = raw.get("certificate") or {}
        if isinstance(cert, dict):
            d["certificate"] = {"name": str(cert.get("name") or "")[:80], "affiliation": str(cert.get("affiliation") or "")[:120]}
        b = raw.get("badge") or {}
        old = b.get("issued_at") if isinstance(b, dict) and isinstance(b.get("issued_at"), str) else None
        if old:
            d["certification"]["history"].append({"issued_at": old, "content_version": raw.get("content_version") or "2026.12-1",
                                                  "kind": "旧版（バッジ 1 つ）"})  # i18n: keep 保存済みの決まり文句
        touched = old or any(isinstance(ch, dict) and ch.get("state") in ("in_progress", "done")
                             for ch in (raw.get("chapters") or {}).values())
        if touched:
            self.notice_tone = "info"
            self.notice = i18n.t("tutorial.progress.updated")
        return d

    def _normalize(self, raw: dict) -> dict:
        d = empty(raw.get("content_version") or "")
        d["content_version"] = raw.get("content_version") or ""
        fl = raw.get("first_launch") or {}
        if isinstance(fl, dict) and fl.get("answer") in ANSWERS:
            d["first_launch"] = {"answer": fl["answer"], "at": fl.get("at")}
        d["dot"] = bool(raw.get("dot", False))
        d["opening_seen"] = bool(raw.get("opening_seen", False))
        for c in CHAPTERS:
            src = (raw.get("chapters") or {}).get(c)
            if not isinstance(src, dict):
                continue
            ch = empty_chapter()
            if src.get("state") in ("not_started", "in_progress", "done"):
                ch["state"] = src["state"]
            for k in ("step", "started_at", "done_at"):
                if isinstance(src.get(k), str):
                    ch[k] = src[k]
            ch["steps"] = {str(k): {"done": bool(v.get("done")), "delegated": bool(v.get("delegated"))}
                           for k, v in (src.get("steps") or {}).items() if isinstance(v, dict)}
            ch["quiz"] = {str(k): _quiz_rec(v) for k, v in (src.get("quiz") or {}).items() if isinstance(v, dict)}
            bd = src.get("badge") or {}
            if isinstance(bd, dict) and isinstance(bd.get("earned_at"), str):
                ch["badge"]["earned_at"] = bd["earned_at"]
            d["chapters"][c] = ch
        cf = raw.get("certification") or {}
        if isinstance(cf, dict):
            for k in ("issued_at", "app_version", "content_version"):
                if isinstance(cf.get(k), str):
                    d["certification"][k] = cf[k]
            d["certification"]["history"] = [x for x in (cf.get("history") or []) if isinstance(x, dict)]
        cert = raw.get("certificate") or {}
        if isinstance(cert, dict):
            d["certificate"] = {"name": str(cert.get("name") or "")[:80],
                                "affiliation": str(cert.get("affiliation") or "")[:120]}
        return d

    def save(self, rings: dict | None = None) -> None:
        """rings（章 → {done, total}）があれば、輪の進みも書いておく（読むときは中身から数え直す）。"""
        if rings:
            for c, r in rings.items():
                self.data["chapters"][c]["ring"] = dict(r)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        try:
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            tmp.unlink(missing_ok=True)
            raise
        self.existed = True

    # ---- 初回の答え・序章 ----
    @property
    def first_answer(self) -> str | None:
        return self.data["first_launch"]["answer"]

    def set_first_answer(self, answer: str) -> None:
        if answer not in ANSWERS:
            raise ValueError(answer)
        self.data["first_launch"] = {"answer": answer, "at": _now()}
        self.data["dot"] = answer == "later"

    # ---- 章 ----
    def chapter(self, c: str) -> dict:
        return self.data["chapters"][str(c)]

    def start_chapter(self, c: str, first_step: str) -> None:
        ch = self.chapter(c)
        if ch["state"] == "not_started":
            ch["state"], ch["started_at"], ch["step"] = "in_progress", _now(), first_step
        elif ch["state"] == "done":
            ch["state"], ch["step"] = "in_progress", first_step
        elif not ch["step"]:
            ch["step"] = first_step
        self.data["dot"] = False

    def set_step(self, c: str, step: str) -> None:
        self.chapter(c)["step"] = step

    def step_done(self, c: str, step: str, delegated: bool) -> None:
        rec = self.chapter(c)["steps"].setdefault(step, {"done": False, "delegated": False})
        rec.update(done=True, delegated=bool(delegated))      # 本人がやり直したら代わりの印は消える

    def delegated_steps(self, c: str) -> list[str]:
        return [k for k, v in self.chapter(c)["steps"].items() if v.get("delegated")]

    def quiz(self, c: str, qid: str) -> dict:
        return self.chapter(c)["quiz"].setdefault(qid, {"tries": 0, "solved": False, "solution_viewed": False, "hints": 0})

    def ring(self, c: str, step_ids: list[str], quiz_ids: list[str]) -> dict:
        """輪の進み：自分でやった段（代わりにやった段は数えない）と合格した問の数 / 段と問の数。"""
        ch = self.chapter(c)
        done = sum(1 for s in step_ids if ch["steps"].get(s, {}).get("done") and not ch["steps"][s].get("delegated"))
        done += sum(1 for q in quiz_ids if ch["quiz"].get(q, {}).get("solved"))
        return {"done": done, "total": len(step_ids) + len(quiz_ids), "delegated": len(self.delegated_steps(c))}

    def badge_ready(self, c: str, required_quiz: list[str]) -> bool:
        ch = self.chapter(c)
        return (ch["state"] == "done" and not self.delegated_steps(c)
                and all(ch["quiz"].get(q, {}).get("solved") for q in required_quiz))

    def finish_chapter(self, c: str, required_quiz: list[str]) -> bool:
        """最後まで進んだ。いまバッジをもらったら True（もらった日は最初の 1 回だけ書く）。"""
        ch = self.chapter(c)
        ch["state"], ch["done_at"], ch["step"] = "done", ch["done_at"] or _today(), ""
        return self.try_badge(c, required_quiz)

    def try_badge(self, c: str, required_quiz: list[str]) -> bool:
        ch = self.chapter(c)
        if ch["badge"]["earned_at"] is None and self.badge_ready(c, required_quiz):
            ch["badge"]["earned_at"] = _today()
            return True
        return False

    def badges(self) -> dict[str, str | None]:
        return {c: self.chapter(c)["badge"]["earned_at"] for c in CHAPTERS}

    def try_certify(self, app_version: str) -> bool:
        """4 つのバッジがそろったら認定（最初の 1 回だけ。認定の日は 4 つ目をもらった日）。"""
        b = self.badges()
        if not all(b.values()):
            return False
        cf = self.data["certification"]
        if cf["issued_at"] is None:
            cf.update(issued_at=max(b.values()), app_version=app_version, content_version=self.content_version)
            return True
        return False

    def reset_chapter(self, c: str) -> None:
        """その章の段と問の記録を消す。バッジともらった日は消さない。"""
        keep = copy.deepcopy(self.chapter(c)["badge"])
        self.data["chapters"][str(c)] = {**empty_chapter(), "badge": keep}

    def reset_all(self) -> None:
        for c in CHAPTERS:
            self.reset_chapter(c)
        self.data["opening_seen"] = False

    def snapshot(self) -> dict:
        return copy.deepcopy(self.data)
