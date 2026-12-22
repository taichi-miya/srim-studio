"""English の画面に出てよい日本語の許可リスト（test_ui_english.py が使う）。

欄ごとに「どの冊で消えるか／なぜ残るか」を分ける。後の冊は自分の欄を消していく。
各項目は次のどちらか：
- `re.compile(...)`：文の中のその部分を許す（許した部分を除いて、まだかな・漢字が残れば落ちる）
- 文字列：objectName。その項目か、その祖先にこの objectName があれば文ごと許す
"""
from __future__ import annotations

import re

from i18n_residue_scan import has_japanese

# 文献データの JSON で訳さない自由文の欄（設計書 §2：論文の読み取りメモ・書誌）。リポジトリからのパス → 欄の名前（status.composition は入れ子の欄）。
# 決まった言葉・条件の語・手で決めた理由は辞書（litdata）のキーにしてある。相の名前 phase_ja は phase_en と組（English は phase_en）。
# locator は英語（methods.txt に入る。§6.8。tests/test_locator_alias.py）。データの歯止め（test_data_json_has_no_display_text）がこの表を使う。
FREE_TEXT_FIELDS: dict[str, tuple[str, ...]] = {
    "srim_studio/core/ed/data/sources.json": ("title", "authors", "journal"),                       # 書誌（訳さない）
    "srim_studio/core/ed/data/literature2026_ed.json": ("note", "needs_check"),
    "srim_studio/core/ed/data/srim_usage.json": ("note", "dpa_definition", "composition_text", "target_name",
                                                "status.composition"),
    "srim_studio/core/params/data/binding.json": ("note",),
    "srim_studio/core/params/data/mass.json": ("note",),
    "srim_studio/core/params/data/density.json": ("note", "via_locator"),
    "srim_studio/core/params/data/literature2026_density.json": ("note", "via_locator"),
    "srim_studio/core/params/data/phase2026_density.json": ("note", "via_locator"),
}


LATER: dict[str, list] = {
    # 文献の自由文のメモ（FREE_TEXT_FIELDS の欄。設計書 §2 で訳さない）を出す部品。objectName だけで許す（文の中身では許さない）
    "untranslated_memo": [
        "candidateInfoMemo",    # 候補の ⓘ の札のメモの行（論文の場所・注記・経由・要確認の理由・SRIM 使用例の dpa の定義・標的・組成の書き方。core/candinfo.memo_row）
    ],
    # 日本語の報告書の書誌（著者・題。設計書 §2 で訳さない）。例題 B の引用文献に出るこの 1 件の、書誌の文そのものだけ
    "bibliography": [
        re.compile(re.escape(
            "芝 清之, 菱沼 章道, 遠山 晃, 正村 克身, 低放射化フェライト鋼 F82H IEA ヒート材の特性 "
            "-IEA ラウンドロビン試験中間報告(1)-, JAERI-Tech 97-038 (日本原子力研究所) (1997)")),
    ],
    # 利用者のデータ（材料名・題・メモ・フォルダ名）。訳さない
    "user_data": [],
    # ずっと残す日本語：言語の名前（各言語で書く）
    "keep": [
        re.compile(r"SRIM 化合物辞書「[^」]*」"),   # 出典の文字列（core/params/recommend.py の cite_param。保存データの決まり文句で訳さない）
        re.compile(r"日本語|简体中文"),
        re.compile(r"言語 / Language|再起動すると切り替わります / Restart to apply|再起動 / Restart"),   # 設定の言語の欄（2 言語の固定表記）
    ],
}


# user_data のうち、入力欄（TextInput）の中身だけを許すもの：利用者が設定で直した、きまりの出典（直していない出典は辞書の今の言語の文。
# tests/test_presetdata_i18n.py が確かめる）。名前は入力欄を包む TextField の objectName。包んだ欄の案内文（placeholder）・.hint は許さない
INPUT_OF = tuple(f"rule.{k}.sourceField" for k in (
    "damage_edge_fraction", "damage_smooth_bins", "plateau_factor", "plateau_surface_bins", "plateau_rp_cap",
    "plateau_min_width", "peak_fraction", "indent_plastic_factor", "indent_strict_factor", "indent_safe_divisor",
    "pillar_aspect", "pillar_height_fraction", "pillar_min_diameter_um", "pillar_uniform_ratio_max"))


def _is_input(item) -> bool:
    inherits = getattr(item, "inherits", None)
    return inherits is not None and (inherits("QQuickTextInput") or inherits("QQuickTextEdit"))


def allowed(text: str, item) -> bool:
    """English の画面で、この文の日本語を許すか。"""
    names = {e for v in LATER.values() for e in v if isinstance(e, str)}
    it = item
    while it is not None and names:
        if it.objectName() in names:
            return True
        it = it.parentItem()
    if _is_input(item):
        it = item.parentItem()
        while it is not None:
            if it.objectName() in INPUT_OF:
                return True
            it = it.parentItem()
    rest = text
    for v in LATER.values():
        for e in v:
            if isinstance(e, re.Pattern):
                rest = e.sub("", rest)
    return not has_japanese(rest)
