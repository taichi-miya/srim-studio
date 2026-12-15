"""チュートリアルの中身（chapters.json・quizzes.json・anchors.json）の読み込み、文への数値の差し込み、確認問題の採点、
中身の検査（設計 TM00_CS02 §3・§5・T1・T11）。Qt 非依存。"""
from __future__ import annotations

import json
import math
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from srim_studio.core.experiment import parse_quantity

from . import cond

HERE = Path(__file__).parent
TITLE_MAX = 34            # 見出し（やること）
BODY_MAX = 140            # 本文（なぜ）。"long": true の段だけ超えてよい（中をスクロール）
CHECK_MAX = 36            # ☐ の 1 項目
CHECKS_MAX = 4
NOTES_MAX = 4             # 1 つの吹き出しの脚注（本文と「もっと読む」を合わせて。印は * から続けて数える）
TOTAL_MIN, TOTAL_MAX = 45.0, 58.0
QUIZ_COUNT = 13
NUMBER_HELP = "数値として読めません（例：1、0.34、9.6e22、9.6×10^22）"
GENERIC_WRONG = "まだ合っていません。解説を読んで、組の最後にもう一度答えましょう。"
_PH = re.compile(r"\{([A-Za-z0-9_]+)(?::([^{}]+))?\}")
_MARK = re.compile(r"(?<![*＊])(\*{1,4})(?![*＊])")

# 使わない言葉（T11）。「種類」「種ごと」は対象外
FORBIDDEN = [(re.compile(r"先輩"), "先輩"), (re.compile(r"(?<!シード（)乱数の種"), "乱数の種"), (re.compile(r"種\s*\d"), "種 4242"),
             (re.compile(r"(?<![種])種(?![類別])の?(?:が同じ|を)"), "種"), (re.compile(r"フォイル"), "フォイル"),
             (re.compile(r"らの要約"), "らの要約"), (re.compile(r"D・F は"), "D・F は"), (re.compile(r"1 行で入れる"), "1 行で入れる"),
             (re.compile(r"あなた"), "あなた"), (re.compile(r"入れないことが多い"), "入れないことが多い")]
# 初出の段より前に出てはいけない言葉（§3.6）。(語, 初出の段, 探す正規表現)
TERMS = [("E_d", "1-6", r"E_d"), ("K-P", "3-2", r"K-P|Kinchin"), ("Full cascade", "3-2", r"Full cascade"),
         ("シード", "3-5", r"シード"), ("チャンク", "3-8", r"チャンク"), ("並列数", "3-8", r"並列数"),
         ("R_p", "4-4", r"R_p"), ("照射量 Φ", "4-5", r"Φ"), ("塑性域", "4-9", r"塑性域"),
         ("ナノインデンテーション", "4-9", r"ナノインデンテーション"), ("ディグレーダー", "2-4", r"ディグレーダー"),
         ("価数", "2-2", r"価数")]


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


@lru_cache(maxsize=1)
def load() -> Content:
    ch = json.loads((HERE / "chapters.json").read_text(encoding="utf-8"))
    qz = {k: v for k, v in json.loads((HERE / "quizzes.json").read_text(encoding="utf-8")).items() if not k.startswith("_")}
    an = {k: v for k, v in json.loads((HERE / "anchors.json").read_text(encoding="utf-8")).items() if not k.startswith("_")}
    return Content(ch["content_version"], ch.get("opening", {}), ch["chapters"], qz, an)


# ---- 文への差し込み ----
def render(text: str, values: dict) -> str:
    """「{rp_um:.3f}」のような印を、値で置き換える（値は例題 A から計算したもの・本人の結果）。"""
    from .answers import fmt

    def sub(m):
        key, spec = m.group(1), m.group(2) or "g"
        if key not in values:
            raise KeyError(f"答えの値に {key} がありません")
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


_UNITS = r"(at\s*\.?\s*%|%|µm|um|μm|nm|dpa|倍|個|分|秒|eV|atoms/cm3|atoms/cm³|ions/\(cm2·s\)|ions/\(cm²·s\)|ions/cm2|ions/cm²|g/cm3|g/cm³)"


def parse_number(text: str) -> float:
    """整数・小数（.5 も）・桁区切り・指数（9.6e22・9.6×10^22・9.6 × 10²²）・全角を受ける。単位を書き添えてもよい。"""
    s = _norm(text)
    if not s:
        raise ValueError("数値を入れてください（例：1、0.34、9.6e22、9.6×10^22）")
    s = re.sub(r"\s*" + _UNITS + r"\s*$", "", s)
    if re.fullmatch(r"[+-]?\.\d+", s):
        s = s.replace(".", "0.", 1) if not s.startswith(("+", "-")) else s[0] + "0" + s[1:]
    try:
        return parse_quantity(s)
    except ValueError:
        raise ValueError(NUMBER_HELP) from None


_DUR = re.compile(r"^(?:(?P<h>\d+(?:\.\d+)?)\s*(?:時間|h|hr|hours?))?\s*(?:(?P<m>\d+(?:\.\d+)?)\s*(?:分|min|m)?)?\s*(?:(?P<s>\d+(?:\.\d+)?)\s*(?:秒|s|sec))?$")


def parse_duration(text: str) -> float:
    """「36 分」「5 時間 20 分」「5:20」「320」「2480 秒」を分にする。読めなければ ValueError。"""
    s = _norm(text).lower()
    if not s:
        raise ValueError("時間を入れてください（例「36 分」「5 時間 20 分」）")
    m = re.match(r"^(\d+):(\d{1,2})$", s)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2))
    m = re.match(r"^(\d+(?:\.\d+)?)\s*(?:秒|s|sec)$", s)
    if m:
        return float(m.group(1)) / 60
    m = _DUR.match(s)
    if not m or not any(m.group(k) for k in ("h", "m", "s")):
        raise ValueError("時間として読めません（例「36 分」「5 時間 20 分」「320」）")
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
            return {"ok": False, "feedback": "", "error": NUMBER_HELP}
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
            return {"ok": False, "feedback": "", "error": "どれか 1 つを選んでください"}
        if i < 0:
            return {"ok": False, "feedback": "", "error": "どれか 1 つを選んでください"}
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
            return {"ok": False, "feedback": "", "error": "当てはまるものを選んでください"}
        want = sorted(int(x) for x in part["answer"])
        if got == want:
            return {"ok": True, "feedback": "", "error": ""}
        fbs = [render(part["wrong"][str(i)], values) for i in got if i not in want and str(i) in (part.get("wrong") or {})]
        if not fbs and [i for i in want if i not in got]:
            fbs = ["選ぶべきものが、まだ残っています（緑の枠）。"]
        return {"ok": False, "feedback": "\n".join(fbs), "error": ""}
    raise ValueError(f"知らない問の型: {t}")


def answer_text(part: dict, values: dict) -> str:
    """正解の表示（数値は表示の書式と単位、選ぶ問は選択肢の文）。"""
    t = part["type"]
    if t in ("number", "duration"):
        shown = render(part.get("display") or "{" + str(part["answer"]) + "}", values)
        return shown + (" " + part["unit"] if part.get("unit") and t == "number" else "")
    if t == "choice":
        return render(part["options"][int(part["answer"])], values)
    return "、".join(render(part["options"][i], values) for i in part["answer"])


# ---- 中身の検査（テストが使う） ----
def _texts_of(s: dict) -> list[str]:
    out = [s.get("title", ""), s.get("body", ""), s.get("more", "")] + [c.get("text", "") for c in s.get("checks", [])] + list(s.get("look", []))
    for v in s.get("variants", []):
        out += [v.get("title", ""), v.get("body", "")] + [c.get("text", "") for c in v.get("checks", [])] + list(v.get("look", []))
    return [t for t in out if t]


def footnote_problems(where: str, s: dict) -> list[str]:
    """本文・もっと読むの *（印）と notes の書誌が 1 対 1 か。書誌に DOI か ISBN（同梱の説明書・採録原稿は例外）。"""
    out = []
    notes = s.get("notes", [])
    marks_used = set(_MARK.findall(s.get("body", "") + "\n" + s.get("more", "")))
    marks_have = [n["mark"] for n in notes]
    if len(marks_have) != len(set(marks_have)):
        out.append(f"{where}: 脚注の印が重なっています")
    if set(marks_have) != marks_used:
        out.append(f"{where}: 本文の印 {sorted(marks_used)} と脚注 {sorted(marks_have)} が合いません")
    if len(notes) > NOTES_MAX:
        out.append(f"{where}: 脚注が {len(notes)} 個（{NOTES_MAX} まで）")
    for n in notes:
        ok = n.get("doi") or n.get("isbn") or n.get("bundled") or n.get("osti")
        if not ok:
            out.append(f"{where}: 脚注 {n['mark']} に DOI か ISBN がありません")
    return out


def problems(content: Content | None = None, values: dict | None = None) -> list[str]:
    """章・確認問題・目印の定義の誤り（日本語）。空なら問題なし。"""
    c = content or load()
    out: list[str] = []
    seen_q = []
    order = [s["id"] for ch in c.chapters for s in ch["steps"]]
    for ch in c.chapters:
        for k in ("title", "goal", "learn", "done_line", "did", "badge", "badge_name"):
            if not ch.get(k):
                out.append(f"第 {ch['id']} 章: {k} がありません")
        for s in ch["steps"]:
            sid = s["id"]
            kinds = [s] + list(s.get("variants", []))
            for v in kinds:
                where = sid + ("" if v is s else "（" + v.get("when", "") + "）")
                if s["kind"] in ("read", "operate"):
                    t = v.get("title", s.get("title", ""))
                    if not t:
                        out.append(f"{where}: 見出しがありません")
                    if len(t) > TITLE_MAX:
                        out.append(f"{where}: 見出しが {len(t)} 字（{TITLE_MAX} 字まで）")
                    body = v.get("body", s.get("body", ""))
                    if len(body) > BODY_MAX and not s.get("long"):
                        out.append(f"{where}: 本文が {len(body)} 字（{BODY_MAX} 字まで。長い段は long の印）")
                checks = v.get("checks", s.get("checks", []))
                if s["kind"] == "operate":
                    if not 1 <= len(checks) <= CHECKS_MAX:
                        out.append(f"{where}: ☐ が {len(checks)} 項目（1〜{CHECKS_MAX}）")
                    for ck in checks:
                        if not ck.get("cond"):
                            out.append(f"{where}: ☐「{ck.get('text')}」に条件がありません")
                        if len(ck.get("text", "")) > CHECK_MAX:
                            out.append(f"{where}: ☐「{ck.get('text')}」が {len(ck['text'])} 字（{CHECK_MAX} 字まで）")
                elif checks:
                    out.append(f"{where}: 読む段に ☐ があります")
                for ck in checks:
                    for key in ("cond",):
                        try:
                            cond.parse(ck[key])
                        except (cond.CondError, KeyError) as e:
                            out.append(f"{where}: ☐ の条件を読めません（{e}）")
                    for w in ck.get("warn", []):
                        try:
                            cond.parse(w["cond"])
                        except cond.CondError as e:
                            out.append(f"{where}: 注意の条件を読めません（{e}）")
                if v is not s:
                    try:
                        cond.parse(v["when"])
                    except (cond.CondError, KeyError) as e:
                        out.append(f"{where}: 差し替えの条件を読めません（{e}）")
                out += footnote_problems(where, {**s, **v})
                for a in v.get("anchors", s.get("anchors", [])):
                    if anchor_parts(a)[0] not in c.anchors:
                        out.append(f"{where}: 目印 {a} が anchors.json にありません")
            if s.get("when"):
                try:
                    cond.parse(s["when"])
                except cond.CondError as e:
                    out.append(f"{sid}: when を読めません（{e}）")
            for q in s.get("quiz", []):
                if q not in c.quizzes:
                    out.append(f"{sid}: 確認問題 {q} がありません")
                seen_q.append(q)
            # 使わない言葉
            for t in _texts_of(s):
                for rx, word in FORBIDDEN:
                    if rx.search(t):
                        out.append(f"{sid}: 使わない言葉「{word}」があります：{t[:30]}")
            # 初出より前に出てはいけない言葉
            for word, first, rx in TERMS:
                if order.index(sid) < order.index(first):
                    for t in _texts_of(s):
                        if re.search(rx, t):
                            out.append(f"{sid}: 「{word}」は {first} で初めて説明します（それより前の段に出ています）")
    if sorted(seen_q) != sorted(c.quizzes):
        out.append(f"章に出てくる確認問題と quizzes.json が合いません: {sorted(set(c.quizzes) ^ set(seen_q))}")
    if len(c.quizzes) != QUIZ_COUNT:
        out.append(f"確認問題が {len(c.quizzes)} 問（{QUIZ_COUNT} 問）")
    if not TOTAL_MIN <= c.minutes() <= TOTAL_MAX:
        out.append(f"合計 {c.minutes():.1f} 分（{TOTAL_MIN:g}〜{TOTAL_MAX:g} 分）")
    for qid, q in c.quizzes.items():
        texts = [q.get("prompt", ""), q.get("explain", ""), q.get("solution", "")] + list(q.get("hints", []))
        for p in q["parts"]:
            texts += [p.get("label", "")] + list(p.get("options", [])) + list((p.get("wrong") or {}).values()) + \
                     [m["text"] for m in p.get("mistakes", [])]
        for t in texts:
            for rx, word in FORBIDDEN:
                if rx.search(t or ""):
                    out.append(f"{qid}: 使わない言葉「{word}」があります")
        if len(q.get("hints", [])) != 2:
            out.append(f"{qid}: ヒントは 2 段")
        if values is not None:
            for t in texts:
                try:
                    render(t, values)
                except KeyError as e:
                    out.append(f"{qid}: {e}")
            for p in q["parts"]:
                for m in p.get("mistakes", []):
                    if isinstance(m["value"], str) and m["value"] not in values:
                        out.append(f"{qid}.{p['id']}: 誤りの値 {m['value']} がありません")
                if p["type"] in ("number", "duration") and isinstance(p["answer"], str) and p["answer"] not in values:
                    out.append(f"{qid}.{p['id']}: 答えの値 {p['answer']} がありません")
    return out
