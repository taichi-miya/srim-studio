"""材料に保存する出典の文字列の決まり文句（Qt 非依存）。

保存する形（身元の印）は「手入力」と、末尾「（母相 Fe の値を流用）」。言語に依らない印として扱い、たまたま旧い版と同じ
日本語の文字列にしている（同じ workspace.json を旧い版 0.1.4 も読むため。旧い版はこの文字列で手入力・流用を見分ける）。
印は画面にそのまま出さない。表示は display_ja（画面は app/sourcetext.py。2 冊目で t() に替える）。
この枝の途中で保存した形（"manual"、末尾 " (host Fe value)"）も同じ意味で読み、読み込みで保存の形に直す（stored_form）。
出典の文字列は保存した値の身元なので翻訳（t()）に通さない。
"""
from __future__ import annotations

import re

MANUAL_SOURCE = "手入力"            # 手入力の印（保存の形。旧い版と同じ文字列）
INTERIM_MANUAL = "manual"          # この枝の途中の保存の形（読むだけ）
MANUAL_FORMS = {MANUAL_SOURCE, INTERIM_MANUAL}
LEGACY_MANUAL = {MANUAL_SOURCE}    # 旧い版の形（= 保存の形）
TRACE_SUFFIX_FMT = "（母相 {host} の値を流用）"   # 流用の印（保存の形。旧い版と同じ文字列）
LEGACY_TRACE_FMT = TRACE_SUFFIX_FMT
MANUAL_JA = "手入力"   # 日本語の表示（画面・人が読む出力ファイル）。印と同じ文字列だが役目は別
TRACE_RE = r"（母相 (?P<host>[A-Z][a-z]?) の値を流用）$"
LEGACY_TRACE_RE = TRACE_RE
INTERIM_TRACE_RE = r" \(host (?P<host>[A-Z][a-z]?) value\)$"   # この枝の途中の形（読むだけ）


def is_manual(source: str | None) -> bool:
    """手入力か出典なし（""・「手入力」・"manual"）。"""
    s = (source or "").strip()
    return s == "" or s in MANUAL_FORMS


def trace_suffix(host: str) -> str:
    return TRACE_SUFFIX_FMT.format(host=host)


def split_trace(source: str | None) -> tuple[str, str | None]:
    """(本体, 母相の元素)。流用でなければ (本体, None)。保存の形・途中の形のどちらも受ける。"""
    s = (source or "").strip()
    for pat in (TRACE_RE, INTERIM_TRACE_RE):
        m = re.search(pat, s)
        if m:
            return s[:m.start()], m.group("host")
    return s, None


def canonical(source: str | None) -> str:
    """比べるための形（= 保存の形）。途中の形を保存の形に直す。出典なし "" は "" のまま（手入力とは別）。"""
    s = (source or "").strip()
    if s and is_manual(s):
        return MANUAL_SOURCE
    body, host = split_trace(s)
    return body + trace_suffix(host) if host else s


def stored_form(source):
    """読み込んだ出典を保存の形にする。途中の形（"manual"・" (host Fe value)"）だけ直し、他（None・文献名）はそのまま。"""
    if not isinstance(source, str):
        return source
    s = source.strip()
    if s == INTERIM_MANUAL:
        return MANUAL_SOURCE
    m = re.search(INTERIM_TRACE_RE, s)
    return s[:m.start()] + trace_suffix(m.group("host")) if m else source


def same_source(a: str | None, b: str | None) -> bool:
    """同じ出典か（保存の形と途中の形を同じとみなす）。"""
    return canonical(a) == canonical(b)


def legacy_form(source: str | None) -> str:
    """流用の末尾を旧い版の形にする（methods.txt の英文を旧い版と同じにするためだけ。3 冊目で直す）。"""
    s = (source or "").strip()
    body, host = split_trace(s)
    return body + LEGACY_TRACE_FMT.format(host=host) if host else s


def display_ja(source: str | None) -> str:
    """日本語の表示の形（画面・ed_sources.txt・references.txt）。手入力の印は「手入力」、流用の末尾は
    「（母相 Fe の値を流用）」。出典なし "" は "" のまま。それ以外は保存した文字列のまま。2 冊目で t() に替える。"""
    s = (source or "").strip()
    if not s:
        return ""
    if is_manual(s):
        return MANUAL_JA
    body, host = split_trace(s)
    return body + LEGACY_TRACE_FMT.format(host=host) if host else (source or "")
