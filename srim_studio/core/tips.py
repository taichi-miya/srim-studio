"""計算を待つ間に見せる「照射の Tips」のカード（docs/design/tips.md）。Qt 非依存。

置き場は 2 つ：srim_studio/data/tips.json（同梱。環境変数 SRIM_STUDIO_TIPS で差し替えられる：試験・下書きの確認用）と、
本人が「設定 → Tips → 貼り付けて取り込む」で足した分（アプリのデータフォルダの tips.json。PC の中だけ）。
貼り付けは NotebookLM の出力の書式（「## 見出し」→ 本文 →「出典: …」、カードの間は空行）か、下の JSON の形（parse_pasted）。
形は {"version": 1, "tips": [{"id", "title", "body", "citation", "image"?}]}。title・body・citation は必須で、
欠けた・型の違うカードは捨てて理由を problems に残す（ファイルが無い・読めないときは空の一覧）。
image は JSON のファイルからの相対パス。ファイルが無ければ画像だけ外す（カードは残す）。
同梱のファイルは文を持たず（id と image だけ）、title・body・citation は隣の locales/<言語>/<同じ名前> の id の欄から埋める
（その言語に無ければ ja）。文を中に持つファイル（下書き・利用者の Tips）はそのまま読む（訳さない）。
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path

from srim_studio import i18n

TIPS_ENV = "SRIM_STUDIO_TIPS"
SCHEMA_VERSION = 1
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".svg")
_REQUIRED = ("title", "body", "citation")
USER_FILE = "tips.json"
TITLE_MAX = 30          # 見出しの字数の目安（超えたら注意して取り込む）
BODY_MAX = 120          # 本文の字数の目安（3 文くらいまで）


def default_path() -> Path:
    return Path(__file__).resolve().parent.parent / "data" / "tips.json"


def tips_path() -> Path:
    p = os.environ.get(TIPS_ENV)
    return Path(p) if p else default_path()


def _text(v) -> str:
    return v.strip() if isinstance(v, str) else ""


def _locale_texts(path: Path, lang: str) -> dict:
    """id → {title, body, citation}。path の隣の locales/ の文（ja に lang を重ねる）。無ければ空。"""
    out: dict = {}
    for code in dict.fromkeys(("ja", lang)):
        try:
            data = json.loads((path.parent / "locales" / code / path.name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        for tid, texts in data.items():
            if isinstance(texts, dict):
                out[tid] = {**out.get(tid, {}), **texts}
    return out


def load_tips(path: Path | None = None, lang: str | None = None) -> tuple[list[dict], list[str]]:
    """(カードの一覧, 捨てた理由)。カードは {id, title, body, citation, image}（image は絶対パスか空）。"""
    path = Path(path) if path is not None else tips_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return [], []
    except (OSError, ValueError) as e:
        return [], [i18n.t("tips.load.unreadable", name=path.name, error=e)]
    if not isinstance(data, dict) or not isinstance(data.get("tips"), list):
        return [], [i18n.t("tips.load.no_list", name=path.name)]
    if data.get("version", SCHEMA_VERSION) != SCHEMA_VERSION:
        return [], [i18n.t("tips.load.version", name=path.name, version=repr(data.get("version")), supported=SCHEMA_VERSION)]
    out, problems, seen = [], [], set()
    texts = _locale_texts(path, lang or i18n.current())
    sep = i18n.t("tips.sep")
    for i, raw in enumerate(data["tips"]):
        where = i18n.t("tips.card_n", n=i + 1)
        if not isinstance(raw, dict):
            problems.append(i18n.t("tips.load.wrong_shape", where=where))
            continue
        filled = {**texts.get(_text(raw.get("id")), {}), **raw}
        vals = {k: _text(filled.get(k)) for k in _REQUIRED}
        missing = [k for k in _REQUIRED if not vals[k]]
        if missing:
            problems.append(i18n.t("tips.load.missing", where=where, fields=sep.join(missing)))
            continue
        tid = _text(raw.get("id")) or f"tip-{i + 1}"
        if tid in seen:
            problems.append(i18n.t("tips.load.duplicate_id", where=where, id=repr(tid)))
            continue
        seen.add(tid)
        image = ""
        rel = _text(raw.get("image"))
        if rel:
            img = (path.parent / rel).resolve()
            if img.suffix.lower() not in IMAGE_EXT:
                problems.append(i18n.t("tips.load.image_format", where=where, image=rel, formats=sep.join(IMAGE_EXT)))
            elif not img.is_file():
                problems.append(i18n.t("tips.load.image_missing", where=where, image=rel))
            else:
                image = str(img)
        out.append({"id": tid, **vals, "image": image})
    return out, problems


# ---- 貼り付けて取り込む（NotebookLM の出力・JSON）----

_HEAD = re.compile(r"^\s{0,3}#{1,6}\s*(.+?)\s*#*\s*$")
_NUM = re.compile(r"^(?:第\s*)?[0-9０-９]+\s*(?:[.．)）、:：]|枚目)\s*")  # i18n: keep 貼り付けた日本語の見出しの番号を読む
_CITE = re.compile(r"^(?:出典|引用元|출처|出处|来源|Source|source)\s*[:：]\s*(.*)$")  # i18n: keep 貼り付けた日本語の出典の行を読む
_BULLET = re.compile(r"^\s*(?:[-*+・•●◦]|[0-9]+[.)])\s+")  # i18n: keep 貼り付けた文の箇条の印（・）を読む
_RULE = re.compile(r"^\s*([-*_=─━])(?:\s*\1){2,}\s*$")
_CJK = re.compile(r"[\u3000-\u30ff\u3400-\u9fff\uff00-\uffef]")


def _clean(line: str) -> str:
    """NotebookLM の癖をならす：右の空白、太字（** と __）、行頭の箇条の印、全角の空白。"""
    s = line.replace("\u3000", " ").rstrip()
    s = s.replace("**", "").replace("__", "")
    return s


def _join(lines: list[str]) -> str:
    """本文の行をつなぐ。日本語の行どうしは空白なし、英数字どうしは空白 1 つ。"""
    out = ""
    for ln in (x.strip() for x in lines):
        if not ln:
            continue
        if out and not (_CJK.search(out[-1]) or _CJK.search(ln[0])):
            out += " "
        out += ln
    return out


def _check(card: dict) -> list[str]:
    w = []
    if len(card["title"]) > TITLE_MAX:
        w.append(i18n.t("tips.check.title_long", max=TITLE_MAX, len=len(card["title"])))
    if len(card["body"]) > BODY_MAX:
        w.append(i18n.t("tips.check.body_long", max=BODY_MAX, len=len(card["body"])))
    return w


def _from_json(text: str) -> dict:
    try:
        data = json.loads(text)
    except ValueError as e:
        return {"format": "json", "cards": [],
                "rejected": [{"title": "", "reason": i18n.t("tips.reject.json", error=e.msg, line=e.lineno)}], "ignored": ""}
    raw = data.get("tips") if isinstance(data, dict) else data
    if not isinstance(raw, list):
        return {"format": "json", "cards": [], "rejected": [{"title": "", "reason": i18n.t("tips.reject.no_list")}], "ignored": ""}
    cards, rejected = [], []
    for i, t in enumerate(raw):
        if not isinstance(t, dict):
            rejected.append({"title": i18n.t("tips.card_n", n=i + 1), "reason": i18n.t("tips.reject.wrong_shape")})
            continue
        card = {k: _text(t.get(k)) for k in _REQUIRED}
        if not card["citation"]:
            rejected.append({"title": card["title"] or i18n.t("tips.card_n", n=i + 1), "reason": i18n.t("tips.reject.no_source")})
        elif not card["title"] or not card["body"]:
            rejected.append({"title": card["title"] or i18n.t("tips.card_n", n=i + 1),
                             "reason": i18n.t("tips.reject.no_title_or_body")})
        else:
            cards.append({**card, "warnings": _check(card)})
    return {"format": "json", "cards": cards, "rejected": rejected, "ignored": ""}


def parse_pasted(text: str) -> dict:
    """貼り付けた文から Tips のカードを読む。{"format": "markdown"|"json", "cards": [{title, body, citation, warnings}],
    "rejected": [{title, reason}], "ignored": 最初の見出しより前の文（前置き。取り込まない）}。
    書式は「## 見出し」→ 本文 →「出典: …」（1 枚ごと、間は空行）。出典の無いカードは取り込まない。
    NotebookLM の癖（** の太字・箇条の印・全角の「出典：」・行末の空白・「## 1. 見出し」の番号）は直して読む。"""
    text = (text or "").lstrip("\ufeff")
    if text.strip()[:1] in ("{", "["):
        return _from_json(text.strip())
    blocks: list[dict] = []
    pre: list[str] = []
    for raw in text.splitlines():
        if _RULE.match(raw):            # 区切りの線（--- など）は読み飛ばす
            continue
        line = _clean(raw)
        m = _HEAD.match(line)
        if m:
            title = _NUM.sub("", m.group(1).strip()).strip()
            blocks.append({"title": title, "lines": [], "cite": None})
            continue
        if not blocks:
            if line.strip():
                pre.append(line.strip())
            continue
        body = _BULLET.sub("", line).strip()
        c = _CITE.match(body)
        if c:
            blocks[-1]["cite"] = c.group(1).strip()
            continue
        blocks[-1]["lines"].append(body)
    cards, rejected = [], []
    for b in blocks:
        card = {"title": b["title"], "body": _join(b["lines"]), "citation": (b["cite"] or "").strip()}
        if not card["title"]:
            rejected.append({"title": i18n.t("tips.reject.untitled"), "reason": i18n.t("tips.reject.no_title")})
        elif not card["citation"]:
            rejected.append({"title": card["title"], "reason": i18n.t("tips.reject.no_source_line")})
        elif not card["body"]:
            rejected.append({"title": card["title"], "reason": i18n.t("tips.reject.no_body")})
        else:
            cards.append({**card, "warnings": _check(card)})
    return {"format": "markdown", "cards": cards, "rejected": rejected, "ignored": "\n".join(pre)}


def user_path() -> Path:
    """本人が取り込んだ Tips の置き場（アプリのデータフォルダ。%LOCALAPPDATA%\\SRIMStudio\\tips.json）。"""
    from .appdata import app_dir
    return app_dir() / USER_FILE


def load_user() -> tuple[list[dict], list[str]]:
    p = user_path()
    return load_tips(p) if p.is_file() else ([], [])


def merge_cards(existing: list[dict], new: list[dict], overwrite: set[str]) -> tuple[list[dict], dict]:
    """取り込んだ分（existing）に new を足す。同じ見出しは overwrite に入っていれば置き換え、無ければ飛ばす。
    (新しい一覧, {"added", "replaced", "skipped"})。"""
    out = [dict(t) for t in existing]
    at = {t["title"]: i for i, t in enumerate(out)}
    n = {"added": 0, "replaced": 0, "skipped": 0}
    stamp = datetime.now().isoformat(timespec="seconds")
    used = {t.get("id", "") for t in out}
    for c in new:
        card = {"title": c["title"], "body": c["body"], "citation": c["citation"], "imported_at": stamp}
        if c["title"] in at:
            if c["title"] in overwrite:
                old = out[at[c["title"]]]
                out[at[c["title"]]] = {"id": old.get("id") or _new_id(used), **card}
                n["replaced"] += 1
            else:
                n["skipped"] += 1
            continue
        tid = _new_id(used)
        used.add(tid)
        at[c["title"]] = len(out)
        out.append({"id": tid, **card})
        n["added"] += 1
    return out, n


def _new_id(used: set) -> str:
    i = len(used) + 1
    while f"user-{i}" in used:
        i += 1
    return f"user-{i}"


def save_user(tips: list[dict]) -> None:
    """取り込んだ Tips を書く（一時ファイルに書いてから置き換える）。"""
    p = user_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    body = {"version": SCHEMA_VERSION,
            "_note": "SRIM Studio の「設定 → Tips → 貼り付けて取り込む」で足した Tips（この PC の中だけ）",  # i18n: keep 保存するファイルの決まり文句
            "tips": [{k: t[k] for k in ("id", "title", "body", "citation", "imported_at") if k in t} for t in tips]}
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(body, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)
