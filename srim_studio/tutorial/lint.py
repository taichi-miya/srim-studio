"""チュートリアルの中身の検査（開発者向け。テストだけが呼ぶので文は日本語のまま）。
使わない言葉・初出の段・字数の上限は、言語ごとに locales/<言語>/style.json から読む。"""
from __future__ import annotations

import re

from . import cond, content as tc

CHECKS_MAX = 4
NOTES_MAX = 4             # 1 つの吹き出しの脚注（本文と「もっと読む」を合わせて。印は * から続けて数える）
TOTAL_MIN, TOTAL_MAX = 45.0, 58.0
QUIZ_COUNT = 13
_MARK = re.compile(r"(?<![*＊])(\*{1,4})(?![*＊])")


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


def problems(content: tc.Content | None = None, values: dict | None = None, lang: str = "ja") -> list[str]:
    """章・確認問題・目印の定義の誤り（日本語）。空なら問題なし。lang はその言語の中身と style.json。"""
    c = content or tc.load(lang)
    style = tc.texts(lang, "style")
    forbidden = [(re.compile(rx), word) for rx, word in style.get("forbidden", [])]
    limits = style.get("limits")
    out: list[str] = []
    seen_q = []
    order = [s["id"] for ch in c.chapters for s in ch["steps"]]
    op = c.opening
    for t in [op.get("title", ""), op.get("lead", ""), op.get("note", "")] + list(op.get("can", [])) + \
             [b.get("text", "") for b in op.get("boxes", [])]:
        for rx, word in forbidden:
            if rx.search(t or ""):
                out.append(f"序章: 使わない言葉「{word}」があります：{t[:30]}")
    for ch in c.chapters:
        for k in ("title", "goal", "learn", "done_line", "did", "badge", "badge_name"):
            if not ch.get(k):
                out.append(f"第 {ch['id']} 章: {k} がありません")
        for t in [ch.get(k, "") for k in ("title", "short", "badge_name", "goal", "done_line")] + \
                list(ch.get("learn", [])) + list(ch.get("did", [])):
            for rx, word in forbidden:
                if rx.search(t or ""):
                    out.append(f"第 {ch['id']} 章: 使わない言葉「{word}」があります：{t[:30]}")
        for s in ch["steps"]:
            sid = s["id"]
            kinds = [s] + list(s.get("variants", []))
            for v in kinds:
                where = sid + ("" if v is s else "（" + v.get("when", "") + "）")
                if s["kind"] in ("read", "operate"):
                    t = v.get("title", s.get("title", ""))
                    if not t:
                        out.append(f"{where}: 見出しがありません")
                    if limits and len(t) > limits["title"]:
                        out.append(f"{where}: 見出しが {len(t)} 字（{limits['title']} 字まで）")
                    body = v.get("body", s.get("body", ""))
                    if limits and len(body) > limits["body"] and not s.get("long"):
                        out.append(f"{where}: 本文が {len(body)} 字（{limits['body']} 字まで。長い段は long の印）")
                checks = v.get("checks", s.get("checks", []))
                if s["kind"] == "operate":
                    if not 1 <= len(checks) <= CHECKS_MAX:
                        out.append(f"{where}: ☐ が {len(checks)} 項目（1〜{CHECKS_MAX}）")
                    for ck in checks:
                        if not ck.get("cond"):
                            out.append(f"{where}: ☐「{ck.get('text')}」に条件がありません")
                        if limits and len(ck.get("text", "")) > limits["check"]:
                            out.append(f"{where}: ☐「{ck.get('text')}」が {len(ck['text'])} 字（{limits['check']} 字まで）")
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
                    if tc.anchor_parts(a)[0] not in c.anchors:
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
                for rx, word in forbidden:
                    if rx.search(t):
                        out.append(f"{sid}: 使わない言葉「{word}」があります：{t[:30]}")
            # 初出より前に出てはいけない言葉
            for word, first, rx in style.get("terms", []):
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
            for rx, word in forbidden:
                if rx.search(t or ""):
                    out.append(f"{qid}: 使わない言葉「{word}」があります")
        if len(q.get("hints", [])) != 2:
            out.append(f"{qid}: ヒントは 2 段")
        if values is not None:
            for t in texts:
                try:
                    tc.render(t, values)
                except KeyError as e:
                    out.append(f"{qid}: {e}")
            for p in q["parts"]:
                for m in p.get("mistakes", []):
                    if isinstance(m["value"], str) and m["value"] not in values:
                        out.append(f"{qid}.{p['id']}: 誤りの値 {m['value']} がありません")
                if p["type"] in ("number", "duration") and isinstance(p["answer"], str) and p["answer"] not in values:
                    out.append(f"{qid}.{p['id']}: 答えの値 {p['answer']} がありません")
    return out


# ---- 言語の文が構造と合うか ----
def _spots(text: str) -> set[tuple[str, str]]:
    return {(m.group(1), m.group(2) or "") for m in tc._PH.finditer(text)}


def _shape_value(where: str, key: str, value, ref, out: list[str]) -> None:
    """文の欄の 1 つの値を、基準（ja）の同じ欄と比べる。"""
    if type(value) is not type(ref):
        out.append(f"{where}: {key} の型が違います")
    elif isinstance(value, str):
        if _spots(value) != _spots(ref):
            out.append(f"{where}: {key} の差し込み（名前と書式）が違います（{sorted(_spots(value))}／{sorted(_spots(ref))}）")
    elif isinstance(value, list):
        if len(value) != len(ref):
            out.append(f"{where}: {key} の数が違います（{len(value)}／{len(ref)}）")
        else:
            for i, (v, r) in enumerate(zip(value, ref)):
                _shape_value(where, f"{key}[{i}]", v, r, out)
    elif isinstance(value, dict):
        for k, v in value.items():
            if k not in ref:
                out.append(f"{where}: {key} の番号 {k} は元の文にありません")
            else:
                _shape_value(where, f"{key}[{k}]", v, ref[k], out)


def _shape(where: str, text: dict, ref: dict, out: list[str]) -> None:
    """text の 1 かたまりを、ja を重ねた後の中身 ref と比べる。text に無い欄は数えない。"""
    for key, value in text.items():
        if key in tc.ID_LISTS:
            items = {x[tc.ID_LISTS[key]]: x for x in ref.get(key, [])}
            for i, t in value.items():
                if i not in items:
                    out.append(f"{where}: {key} の {i} は構造にありません")
                    continue
                name = i if key in ("chapters", "steps") else f"{where}.{i}"
                _shape(name, t, items[i], out)
        elif key in tc.POS_LISTS:
            items = ref.get(key, [])
            if len(value) != len(items):
                out.append(f"{where}: {key} の数が違います（{len(value)}／{len(items)}）")
                continue
            for i, (t, r) in enumerate(zip(value, items)):
                _shape(f"{where}.{key}[{i}]", t, r, out)
        elif key == "opening":
            _shape("opening", value, ref["opening"], out)
        elif key not in tc.TEXT_FIELDS or key not in ref:
            out.append(f"{where}: {key} は構造にありません")
        else:
            _shape_value(where, key, value, ref[key], out)
    if "body" in text or "more" in text:
        def marks(d: dict) -> set[str]:
            return set(_MARK.findall(str(d.get("body", "")) + "\n" + str(d.get("more", ""))))
        if marks({**ref, **text}) != marks(ref):
            out.append(f"{where}: 脚注の印が違います（{sorted(marks({**ref, **text}))}／{sorted(marks(ref))}）")


def text_shape_problems(lang: str, texts: dict | None = None) -> list[str]:
    """その言語の文のファイル（texts={"chapters": …, "quizzes": …} を渡せばそれ）が、構造と同じ id・リストの長さ・
    wrong の番号・差し込みの名前と書式・脚注の印を持つか。足りない文は数えない。"""
    ref = tc.load("ja")
    out: list[str] = []
    for name in ("chapters", "quizzes"):
        data = (texts or {}).get(name)
        if data is None:
            data = tc.texts(lang, name)
        if name == "chapters":
            _shape("chapters.json", data, {"opening": ref.opening, "chapters": ref.chapters}, out)
            continue
        for qid, q in data.items():
            if qid not in ref.quizzes:
                out.append(f"{qid}: 確認問題が構造にありません")
            else:
                _shape(qid, q, ref.quizzes[qid], out)
    return out
