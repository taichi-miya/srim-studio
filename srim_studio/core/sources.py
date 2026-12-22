"""材料に保存する出典の文字列の決まり文句（Qt 非依存）。

保存する形（身元の印）は「手入力」と、末尾「（母相 Fe の値を流用）」。言語に依らない印として扱い、たまたま旧い版と同じ
日本語の文字列にしている（同じ workspace.json を旧い版 0.1.4 も読むため。旧い版はこの文字列で手入力・流用を見分ける）。
印は画面や書き出したファイルにそのまま出さない。表示は display（言語を渡す。画面は app/sourcetext.py）。
この枝の途中で保存した形（"manual"、末尾 " (host Fe value)"）も同じ意味で読み、読み込みで保存の形に直す（stored_form）。
出典の文字列は保存した値の身元なので翻訳（t()）に通さない。
"""
from __future__ import annotations

import re
from functools import lru_cache

from srim_studio import i18n

MANUAL_SOURCE = "手入力"            # 手入力の印（保存の形。旧い版と同じ文字列）  # i18n: keep 保存データの出典の文字列
INTERIM_MANUAL = "manual"          # この枝の途中の保存の形（読むだけ）
MANUAL_FORMS = {MANUAL_SOURCE, INTERIM_MANUAL}
LEGACY_MANUAL = {MANUAL_SOURCE}    # 旧い版の形（= 保存の形）
TRACE_SUFFIX_FMT = "（母相 {host} の値を流用）"   # 流用の印（保存の形。旧い版と同じ文字列）  # i18n: keep 保存データの出典の文字列
TRACE_RE = r"（母相 (?P<host>[A-Z][a-z]?) の値を流用）$" # i18n: keep 保存データの出典の文字列を読む
LEGACY_TRACE_RE = TRACE_RE
INTERIM_TRACE_RE = r" \(host (?P<host>[A-Z][a-z]?) value\)$"   # この枝の途中の形（読むだけ）
MIXING_RE = re.compile(r"^混合則（vol% (?P<what>.*)・各相の密度から、気孔なし）$")   # i18n: keep vol% で組成を入れた層の密度の出典（保存の形。TRACE_RE と同じ保存された決まり文句）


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


# 日本語でない文（画面・書き出し・methods.txt）で英語にする、SRIM 使用例の標的の呼び名の断片と記号。上から順に置き換える
TARGET_NAMES_EN: dict[str, str] = {
    "V-4Cr-4Ti ほかの模型": "model for V-4Cr-4Ti and other alloys",   # i18n: keep 英語の文で英語にする同梱データの断片
    "ろう付け継手の W 側": "W side of a brazed joint",   # i18n: keep 英語の文で英語にする同梱データの断片
    "SiC として計算": "calculated as SiC",   # i18n: keep 英語の文で英語にする同梱データの断片
    "試料は ": "sample: ",   # i18n: keep 英語の文で英語にする同梱データの断片
    " 鋼": " steel",   # i18n: keep 英語の文で英語にする同梱データの断片
}
PUNCT_EN: dict[str, str] = {
    "（": " (",   # i18n: keep 英語の文で英語にする同梱データの断片
    "）": ")",   # i18n: keep 英語の文で英語にする同梱データの断片
    "：": ": ",   # i18n: keep 英語の文で英語にする同梱データの断片
    "・": ", ",   # i18n: keep 英語の文で英語にする同梱データの断片
}


@lru_cache(maxsize=1)
def _bundled_labels() -> frozenset[str]:
    """同梱の全記録から、アプリが材料に書く出典の文字列（今の形）。"""
    from srim_studio.core.references import default_db, label_index      # references がこのモジュールを使うので、ここで import する
    return frozenset(label_index(*default_db()))


def is_bundled(label: str) -> bool:
    try:
        return label in _bundled_labels()
    except (OSError, ValueError):      # 同梱のデータが読めない時は、利用者の出典と同じくそのまま書く
        return False


def replace_all(text: str, *tables: dict[str, str]) -> str:
    for table in tables:
        for old, new in table.items():
            text = text.replace(old, new)
    return text


def _shown_label(label: str, lang: str) -> str:
    """日本語でない表示では、同梱の出典の標的の呼び名を英語に（methods.txt と同じ表）。利用者が打った出典はそのまま。"""
    if lang == "ja" or label.isascii() or not is_bundled(label):
        return label
    return replace_all(label, TARGET_NAMES_EN, PUNCT_EN)


def display(source: str | None, lang: str) -> str:
    """表示の形（画面・ed_sources.txt・references.txt）。手入力の印・流用の末尾・混合則は lang の語（material.source.*）、
    それ以外は保存した文字列のまま（旧い日本語の locator を含むものだけ、候補の札と同じ今の文に直す。locator_alias。
    日本語でない時は、混合則の区切りの「・」と、SRIM 使用例の標的の呼び名も英語の形に）。
    出典なし "" は "" のまま。"""
    from srim_studio.core.locator_alias import modern_label      # locator_alias がこのモジュールを使うので、ここで import する
    s = (source or "").strip()
    if not s:
        return ""
    if is_manual(s):
        return i18n.t_in(lang, "material.source.manual")
    m = MIXING_RE.match(s)
    if m:
        what = m.group("what")
        return i18n.t_in(lang, "material.source.mixing", what=what if lang == "ja" else replace_all(what, PUNCT_EN))
    body, host = split_trace(s)
    if host:
        return _shown_label(modern_label(body), lang) + i18n.t_in(lang, "material.source.trace", host=host)
    return _shown_label(modern_label(source), lang)


def display_ja(source: str | None) -> str:
    """日本語の表示の形。"""
    return display(source, "ja")
