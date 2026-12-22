"""チュートリアルの中身の読み込み、文への数値の差し込み、確認問題の採点（設計 TM00_CS02 §3・§5）。Qt 非依存。
chapters.json・quizzes.json は判定の構造だけを持ち、文は locales/<言語>/ にある（無い文は ja）。中身の検査は lint.py。"""
from __future__ import annotations

import copy
import json
import math
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from srim_studio import i18n
from srim_studio.core.experiment import parse_quantity

HERE = Path(__file__).parent
LOCALES = HERE / "locales"      # 文の置き場（テストは差し替えて clear_cache()）
_PH = re.compile(r"\{([A-Za-z0-9_]+)(?::([^{}]+))?\}")

# 文の欄。構造のファイルには置かない
TEXT_FIELDS = frozenset({"title", "short", "badge_name", "goal", "learn", "done_line", "did", "lead", "note", "can", "body",
                         "more", "look", "text", "prompt", "hints", "explain", "solution", "label", "unit", "options", "wrong"})
ID_LISTS = {"chapters": "id", "steps": "id", "boxes": "chapter", "notes": "mark", "parts": "id"}   # 文は id をキーにした辞書
POS_LISTS = frozenset({"checks", "warn", "variants", "mistakes"})                                   # 文は位置で対応


@dataclass
class Content:
    version: str
    opening: dict
    chapters: list[dict]
    quizzes: dict[str, dict]
    anchors: dict[str, dict]

    def chapter(self, cid: str) -> dict:
        return next(c for c in self.chapters if c["id"] == str(cid))

    def steps(self, cid: str) -> list[dict]:
        return self.chapter(cid)["steps"]

    def step(self, sid: str) -> dict:
        for ch in self.chapters:
            for s in ch["steps"]:
                if s["id"] == sid:
                    return s
        raise KeyError(sid)

    def quiz_ids(self, cid: str) -> list[str]:
        return [q for s in self.steps(cid) for q in s.get("quiz", [])]

    def counted_steps(self, cid: str) -> list[str]:
        """「第 1 章 3 / 8」と輪に数える段（読む・操作。確認問題は別に数える）。"""
        return [s["id"] for s in self.steps(cid) if s["kind"] in ("read", "operate")]

    def minutes(self, cid: str | None = None) -> float:
        chs = [self.chapter(cid)] if cid else self.chapters
        total = 0.0 if cid else float(self.opening.get("minutes", 0))
        for ch in chs:
            total += float(ch.get("frame_minutes", 0))
            for s in ch["steps"]:
                total += float(s.get("minutes", 0) or 0)
                total += sum(float(self.quizzes[q].get("minutes", 0)) for q in s.get("quiz", []))
        return total


# ---- 読み込み ----
def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def texts(lang: str, name: str) -> dict:
    """その言語の文のファイル（name は chapters・quizzes・style）。無ければ空。"""
    path = LOCALES / lang / f"{name}.json"
    return _read(path) if path.is_file() else {}


def _pick_text(key: str, text: dict, fb: dict):
    """文の欄の値。リストは位置で、wrong は番号で、足りない分を fb で埋める。"""
    if key not in text:
        return copy.deepcopy(fb[key])
    v = text[key]
    if key in fb:
        if isinstance(v, list):
            return [copy.deepcopy(v[i] if i < len(v) else x) for i, x in enumerate(fb[key])]
        if isinstance(v, dict):
            return {k: v.get(k, x) for k, x in fb[key].items()}
    return copy.deepcopy(v)


def _merge(struct: dict, text: dict, fb: dict) -> dict:
    out = {}
    for k, v in struct.items():
        t, f = text.get(k), fb.get(k)
        if k in ID_LISTS:
            t, f = t or {}, f or {}
            out[k] = [_merge(x, t.get(x[ID_LISTS[k]], {}), f.get(x[ID_LISTS[k]], {})) for x in v]
        elif k in POS_LISTS:
            t, f = t or [], f or []
            out[k] = [_merge(x, t[i] if i < len(t) else {}, f[i] if i < len(f) else {}) for i, x in enumerate(v)]
        elif k == "opening":
            out[k] = _merge(v, t or {}, f or {})
        else:
            out[k] = copy.deepcopy(v)
    for k in TEXT_FIELDS:
        if k in text or k in fb:
            out[k] = _pick_text(k, text, fb)
    return out


def overlay(struct: dict, texts: dict, fallback: dict | None = None) -> dict:
    """文のファイルを構造に重ねる。texts に無い欄は fallback の文。chapters・quizzes のどちらのファイルにも使う。"""
    fallback = fallback or {}
    if "chapters" in struct:
        return _merge(struct, texts, fallback)
    return {k: copy.deepcopy(v) if k.startswith("_") else _merge(v, texts.get(k, {}), fallback.get(k, {}))
            for k, v in struct.items()}


@lru_cache(maxsize=None)
def _load(lang: str) -> Content:
    def read(name: str) -> dict:
        fb = None if lang == "ja" else texts("ja", name)
        return overlay(_read(HERE / f"{name}.json"), texts(lang, name), fb)

    ch = read("chapters")
    qz = {k: v for k, v in read("quizzes").items() if not k.startswith("_")}
    an = {k: v for k, v in _read(HERE / "anchors.json").items() if not k.startswith("_")}
    return Content(ch["content_version"], ch.get("opening", {}), ch["chapters"], qz, an)


def load(lang: str | None = None) -> Content:
    """その言語（None はいまの言語）の中身。言語ごとに一度だけ読む。"""
    return _load(lang or i18n.current())


def clear_cache() -> None:
    _load.cache_clear()


# ---- 文への差し込み ----
def render(text: str, values: dict) -> str:
    """「{rp_um:.3f}」のような印を、値で置き換える（値は例題 A から計算したもの・本人の結果）。"""
    from .answers import fmt

    def sub(m):
        key, spec = m.group(1), m.group(2) or "g"
        if key not in values:
            raise KeyError(f"答えの値に {key} がありません")  # i18n: keep 開発者向け
        v = values[key]
        return str(v) if isinstance(v, str) else fmt(v, spec)
    return _PH.sub(sub, text or "")


def anchor_parts(ref: str) -> tuple[str, str]:
    name, _, arg = ref.partition(":")
    return name, arg


# ---- 採点 ----
def _norm(text: str) -> str:
    s = unicodedata.normalize("NFKC", text or "").strip()
    s = s.replace("，", ",").replace("．", ".")
    if re.search(r"\d,\d{3}", s):          # 桁区切り（2,480）は読み飛ばす
        s = s.replace(",", "")
    return s


# 単位はどの言語の画面でも日本語・英語・韓国語・中国語を全部読む（倍・個・分・秒は日本語、배・개・분・초は韓国語、个・分钟は中国語の入力）
_UNITS = r"(at\s*\.?\s*%|%|µm|um|μm|nm|dpa|倍|個|分|秒|배|개|분|초|个|分钟|times|x|×|ions?|atoms?|eV|atoms/cm3|atoms/cm³|ions/\(cm2·s\)|ions/\(cm²·s\)|ions/cm2|ions/cm²|g/cm3|g/cm³)"  # i18n: keep 日本語の入力の解釈


def number_help() -> str:
    return i18n.t("tutorial.answer.not_number")


def parse_number(text: str) -> float:
    """整数・小数（.5 も）・桁区切り・指数（9.6e22・9.6×10^22・9.6 × 10²²）・全角を受ける。単位を書き添えてもよい。"""
    s = _norm(text)
    if not s:
        raise ValueError(i18n.t("tutorial.answer.empty_number"))
    s = re.sub(r"\s*" + _UNITS + r"\s*$", "", s, flags=re.IGNORECASE)
    if re.fullmatch(r"[+-]?\.\d+", s):
        s = s.replace(".", "0.", 1) if not s.startswith(("+", "-")) else s[0] + "0" + s[1:]
    try:
        return parse_quantity(s)
    except ValueError:
        raise ValueError(number_help()) from None


_DUR = re.compile(r"^(?:(?P<h>\d+(?:\.\d+)?)\s*(?:時間|시간|个?小时|hours?|hrs?|h))?\s*(?:(?P<m>\d+(?:\.\d+)?)\s*(?:分钟|分|분|minutes?|mins?|m)?)?\s*(?:(?P<s>\d+(?:\.\d+)?)\s*(?:秒|초|seconds?|secs?|s))?$")  # i18n: keep 日本語の入力の解釈


def parse_duration(text: str) -> float:
    """「36 分」「5 時間 20 分」「5:20」「320」「2480 秒」（36 min・5 h 20 min・2480 s も）を分にする。読めなければ ValueError。"""
    s = _norm(text).lower()
    if not s:
        raise ValueError(i18n.t("tutorial.answer.empty_duration"))
    m = re.match(r"^(\d+):(\d{1,2})$", s)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2))
    m = re.match(r"^(\d+(?:\.\d+)?)\s*(?:秒|초|seconds?|secs?|s)$", s)  # i18n: keep 日本語の入力の解釈
    if m:
        return float(m.group(1)) / 60
    m = _DUR.match(s)
    if not m or not any(m.group(k) for k in ("h", "m", "s")):
        raise ValueError(i18n.t("tutorial.answer.not_duration"))
    return float(m.group("h") or 0) * 60 + float(m.group("m") or 0) + float(m.group("s") or 0) / 60


def _close(x: float, target: float, tol: dict) -> bool:
    if tol.get("exact"):
        return abs(x - target) <= 1e-9 * max(1.0, abs(target))
    w = 0.0
    if "abs" in tol:
        w = max(w, float(tol["abs"]))
    if "rel" in tol:
        w = max(w, abs(target) * float(tol["rel"]))
    return abs(x - target) <= w + 1e-12 * max(1.0, abs(target))


def _value(ref, values: dict) -> float:
    if isinstance(ref, (int, float)):
        return float(ref)
    return float(values[ref])


def check_part(part: dict, answer, values: dict) -> dict:
    """1 つの小問を採点する。answer は数値の欄の文字列、選ぶ問は（元の並びの）番号、複数は番号のリスト。
    {"ok", "feedback", "error"}（error は読めなかったときの説明。答えとして数えない）。"""
    t = part["type"]
    if t in ("number", "duration"):
        try:
            x = parse_duration(str(answer)) if t == "duration" else parse_number(str(answer))
        except ValueError as e:
            return {"ok": False, "feedback": "", "error": str(e)}
        if not math.isfinite(x):
            return {"ok": False, "feedback": "", "error": number_help()}
        target = _value(part["answer"], values)
        if _close(x, target, part.get("tol", {"rel": 0.02})):
            return {"ok": True, "feedback": "", "error": ""}
        for mk in part.get("mistakes", []):
            mv = _value(mk["value"], values)
            tol = {k: mk[k] for k in ("abs", "rel") if k in mk} or {"rel": 0.02}
            if _close(x, mv, tol):
                return {"ok": False, "feedback": render(mk["text"], values), "error": ""}
        return {"ok": False, "feedback": "", "error": ""}
    if t == "choice":
        try:
            i = int(answer)
        except (TypeError, ValueError):
            return {"ok": False, "feedback": "", "error": i18n.t("tutorial.answer.pick_one")}
        if i < 0:
            return {"ok": False, "feedback": "", "error": i18n.t("tutorial.answer.pick_one")}
        if i == int(part["answer"]):
            return {"ok": True, "feedback": "", "error": ""}
        fb = (part.get("wrong") or {}).get(str(i))
        return {"ok": False, "feedback": render(fb, values) if fb else "", "error": ""}
    if t == "multi":
        try:
            got = sorted({int(x) for x in (answer or [])})
        except (TypeError, ValueError):
            got = []
        if not got:
            return {"ok": False, "feedback": "", "error": i18n.t("tutorial.answer.pick_some")}
        want = sorted(int(x) for x in part["answer"])
        if got == want:
            return {"ok": True, "feedback": "", "error": ""}
        fbs = [render(part["wrong"][str(i)], values) for i in got if i not in want and str(i) in (part.get("wrong") or {})]
        if not fbs and [i for i in want if i not in got]:
            fbs = [i18n.t("tutorial.answer.still_missing")]
        return {"ok": False, "feedback": "\n".join(fbs), "error": ""}
    raise ValueError(f"知らない問の型: {t}")  # i18n: keep 開発者向け


def answer_text(part: dict, values: dict) -> str:
    """正解の表示（数値は表示の書式と単位、選ぶ問は選択肢の文）。"""
    t = part["type"]
    if t in ("number", "duration"):
        shown = render(part.get("display") or "{" + str(part["answer"]) + "}", values)
        return shown + (" " + part["unit"] if part.get("unit") and t == "number" else "")
    if t == "choice":
        return render(part["options"][int(part["answer"])], values)
    return i18n.t("tutorial.answer.sep").join(render(part["options"][i], values) for i in part["answer"])
