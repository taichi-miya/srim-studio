"""旧い日本語の locator（論文の中の場所）を含む出典の文字列を、今の英語の文字列と同じ出典として読む別名の表。

文献データの locator は英語に直した（論文用の英文 methods.txt に入るため）。材料・結果に保存済みの出典の文字列は書き換えず、
比べる時（same_cited）・出典 id に引き戻す時（references.resolve）・画面に出す時（sourcetext.source_display）だけ今の文に直す。
英訳を直すときは、前の英語も旧い側の行に足す（その文字列で保存した材料があるため）。
"""
from __future__ import annotations

from dataclasses import replace
from functools import lru_cache

from srim_studio.core.sources import same_source, split_trace, trace_suffix

LOCATOR_EN: dict[str, str] = {
    "SRIM 同梱デモ Trim.d09 (Ni: 25/3/4.46)": "SRIM bundled demo Trim.d09 (Ni: 25/3/4.46)",   # i18n: keep 旧い保存データの出典を読む別名
    "SRIM 同梱デモ Trim.d10 (Si: 15/2/4.7)": "SRIM bundled demo Trim.d10 (Si: 15/2/4.7)",   # i18n: keep 旧い保存データの出典を読む別名
    "Vol. II, Quartz, 格子定数 + CIAAW 原子量": "Vol. II, Quartz, lattice parameters + CIAAW atomic weights",   # i18n: keep 旧い保存データの出典を読む別名
    "Vol. III, Corundum, D(meas.) 3.98-4.10 の下限": "Vol. III, Corundum, lower end of D(meas.) 3.98-4.10",   # i18n: keep 旧い保存データの出典を読む別名
    "Vol. II, Mullite, セル + 3:2 組成": "Vol. II, Mullite, unit cell + 3:2 composition",   # i18n: keep 旧い保存データの出典を読む別名
    "Vol. III, Baddeleyite, 格子定数": "Vol. III, Baddeleyite, lattice parameters",   # i18n: keep 旧い保存データの出典を読む別名
    "4.2.1 節 密度 (p. 29)": "Sec. 4.2.1, density (p. 29)",   # i18n: keep 旧い保存データの出典を読む別名
    "原典未確認": "original not checked",   # i18n: keep 旧い保存データの出典を読む別名
    "原典未確認（温度は原典の題名から）": "original not checked (temperature from the title of the original)",   # i18n: keep 旧い保存データの出典を読む別名
    "Table 1 p.610（4H の行なし）": "Table 1 p.610 (no row for 4H)",   # i18n: keep 旧い保存データの出典を読む別名
    "Vol.1（COD の書誌では p.7＝章頭の可能性）・原典未確認": "Vol.1 (p.7 in the COD bibliography, possibly the chapter start); original not checked",   # i18n: keep 旧い保存データの出典を読む別名
    "Vol.1（COD 書誌 p.7）・原典未確認": "Vol.1 (COD bibliography p.7); original not checked",   # i18n: keep 旧い保存データの出典を読む別名
    "Vol.1（COD 書誌 p.85）・原典未確認": "Vol.1 (COD bibliography p.85); original not checked",   # i18n: keep 旧い保存データの出典を読む別名
    "原典の抄録に 19 eV なし（本文未確認）": "19 eV not in the abstract of the original (main text not checked)",   # i18n: keep 旧い保存データの出典を読む別名
    "Sec3 (XRD 議論)": "Sec3 (XRD discussion)",   # i18n: keep 旧い保存データの出典を読む別名
    "He 注入の節": "He implantation section",   # i18n: keep 旧い保存データの出典を読む別名
    "HIT の節": "HIT section",   # i18n: keep 旧い保存データの出典を読む別名
}


# 場所ではなく注意を言う locator → methods.txt での書き方（出典の名前の続きに見えないように括弧に入れる）。長い物が先。
# 材料に保存する文字列・references.txt・画面の表示はもとのまま
CAUTION_LOCATORS: dict[str, str] = {
    "Vol.1 (p.7 in the COD bibliography, possibly the chapter start); original not checked":
        "Vol.1 (p.7 in the COD bibliography, possibly the chapter start; original not checked)",
    "Vol.1 (COD bibliography p.7); original not checked": "Vol.1 (COD bibliography p.7; original not checked)",
    "Vol.1 (COD bibliography p.85); original not checked": "Vol.1 (COD bibliography p.85; original not checked)",
    "19 eV not in the abstract of the original (main text not checked)":
        "(19 eV not in the abstract of the original; main text not checked)",
    "original not checked (temperature from the title of the original)":
        "(original not checked; temperature from the title of the original)",
    "original not checked": "(original not checked)",
}


def english_locator(locator: str) -> str:
    """データを作るスクリプト用：表にあれば英語、無ければそのまま。"""
    return LOCATOR_EN.get(locator, locator)


@lru_cache(maxsize=1)
def legacy_label_map() -> dict[str, str]:
    """旧いラベル → 今のラベル。同梱の記録の locator を旧い文に差し替え、材料に書くのと同じ関数で作る（label_index と同じ形）。"""
    from srim_studio.core.materials import _source_label      # references もこのモジュールを使うので、ここで import する
    from srim_studio.core.params.recommend import cite_param
    from srim_studio.core.references import default_db
    old_of: dict[str, list[str]] = {}
    for old, new in LOCATOR_EN.items():
        old_of.setdefault(new, []).append(old)
    ed, params, sources = default_db()      # SRIM 使用例の E_d（usage_ed_records）も入っている
    out: dict[str, str] = {}
    for r in ed:
        for old in old_of.get(r.locator, ()):
            for x in (r, replace(r, host_kind="element")):
                out.setdefault(_source_label(replace(x, locator=old), sources), _source_label(x, sources))
    for r in params:
        for old in old_of.get(r.locator, ()):
            out.setdefault(cite_param(replace(r, locator=old), sources), cite_param(r, sources))
    return out


def modern_label(source: str | None) -> str:
    """旧い locator を含む出典の文字列を今の文字列に（流用の末尾は保存の形で戻す）。表に無ければそのまま。"""
    body, host = split_trace(source)
    if not any(old in body for old in LOCATOR_EN):      # ほとんどの出典はここで終わる（データを読まない）
        return source or ""
    try:
        new = legacy_label_map().get(body)
    except (OSError, ValueError):      # 同梱のデータが読めない・JSON が壊れている時は旧い文字列のまま（references.txt は書けるように）
        new = None
    if new is None:
        return source or ""
    return new + trace_suffix(host) if host else new


def same_cited(a: str | None, b: str | None) -> bool:
    """同じ出典か（旧い locator の文字列と今の文字列、保存の形と途中の形を同じとみなす）。"""
    return same_source(modern_label(a), modern_label(b))
