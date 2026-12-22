"""利用者に見える文に、だれがいつ決めたかの記録や開発中の調査の番号が無いこと。前の版の既定の文は、既定の出典として読むこと。"""
import json
import re
from pathlib import Path

import pytest
from test_app_analysis import backend_with_result  # noqa: F401

from srim_studio import i18n
from srim_studio.core import analysis
from srim_studio.core.analysis import load_rules, serialize_overrides, with_overrides

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "srim_studio"
RECORD = re.compile(
    r"本人決定|本人 ?20\d\d|本人の(写真|決定|指示|回答)|作者(の|が)?決定|調査 ?CS|(?<![A-Za-z0-9])(TM|CS)0\d"
    r"|app author|decided (by|20\d\d)|investigation CS"
    r"|제작자|본인 결정|(조사|검토) ?CS"
    r"|开发者|本应用作者|本人决定|调查 ?CS")
# 画面にも書き出しにも出ない、データの作り方の記録の欄（読む所が無いことは test_exempt_fields_are_never_read）
NEVER_SHOWN = {"added_by", "design", "_note", "about"}


def _texts(v, path=()):
    if isinstance(v, dict):
        for k, x in v.items():
            if k not in NEVER_SHOWN:
                yield from _texts(x, (*path, str(k)))
    elif isinstance(v, list):
        for i, x in enumerate(v):
            yield from _texts(x, (*path, str(i)))
    elif isinstance(v, str):
        yield ".".join(path), v


def test_no_internal_decision_records():
    """4 言語の辞書・チュートリアルと Tips の文・同梱の例題・文献データ。"""
    bad, files = [], 0
    for p in sorted(PKG.rglob("*")):
        rel = p.relative_to(ROOT).as_posix()
        if p.suffix == ".json":
            found = _texts(json.loads(p.read_text(encoding="utf-8")))
        elif p.suffix in (".txt", ".bib", ".csv", ".md") and not {"chunks", "merged"} & set(p.parts):
            found = [("", p.read_text(encoding="utf-8", errors="replace"))]
        else:
            continue
        files += 1
        bad += [f"{rel} {k}: …{t[max(0, m.start() - 20):m.end() + 20]}…" for k, t in found for m in [RECORD.search(t)] if m]
    assert files > 150
    assert not bad, "\n".join(bad)


def test_no_internal_records_in_user_documents():
    for name in ("README.md", "README.en.md", "CHANGELOG.md", "docs/material_library.md"):
        assert not (m := RECORD.search((ROOT / name).read_text(encoding="utf-8"))), (name, m)


def test_exempt_fields_are_never_read():
    """外した欄を、アプリのコードと QML が表示に使っていない（記録の型を写す所と、保存するファイルに書く所だけ）。"""
    ok = ("added_by=u.added_by", '"_note": "SRIM Studio の「設定')
    pat = re.compile(r"""\.added_by|\[?["'](added_by|design|_note|about)["']""")
    bad = []
    for p in [*PKG.rglob("*.py"), *PKG.rglob("*.qml")]:
        bad += [f"{p.relative_to(ROOT).as_posix()}: {x.strip()}" for x in p.read_text(encoding="utf-8").splitlines()
                if pat.search(x) and not x.strip().startswith(ok)]
    assert not bad, "\n".join(bad)


def test_rules_and_origin_of_the_wheel_are_kept():
    ja, en = i18n.catalog("ja"), i18n.catalog("en")
    assert ja["cand.trace.note"] == "微量元素は母相の値を流用" and en["cand.trace.note"] == "Trace elements: host value used"
    k = "analysis.ruledata.beam_power_warn_W_cm2.source"
    assert ja[k].startswith("既定は無し。") and en[k].startswith("None by default. ")
    k = "presetdata.degrader.kasada-18.note"
    assert "（写真と手描きの図から）" in ja[k] and "(from a photo and a hand drawing)" in en[k]


# 前の版の既定の出典。ja は 0.1.0〜0.1.7 の analysis_rules.json と同じ文
OLD_POWER_JA = "研究室ではほとんど考えないので既定は無し（本人 2026-12-12）。値は設定の「ビームの出力密度の目安」で入れる"
OLD_EDGE_JA = "文献に根拠なし。「分布の終わり」を数値にしたツールの約束（調査 CS01 §0）"
OLD = [("beam_power_warn_W_cm2", 10.0, s) for s in (
    OLD_POWER_JA,
    "None by default, because the app author’s lab hardly considers it (decided 2026-12-12). Enter the value in Settings under “Beam power density guideline (optional)”",
    "제작자의 연구실에서는 거의 고려하지 않으므로 기본값은 없음(제작자 본인 결정, 2026-12-12). 값은 설정의 ‘빔 출력 밀도의 기준값’에서 입력",
    "开发者所在课题组几乎不考虑该值，因此默认不设（开发者本人决定，2026-12-12）。值在设置的“束流功率密度的参考值”中填写")]
OLD += [("damage_edge_fraction", 0.05, s) for s in (
    OLD_EDGE_JA,
    "No basis in the literature. A tool convention that turns “the end of the distribution” into a number (investigation CS01 §0)",
    "문헌 근거 없음. ‘분포의 끝’을 수치로 나타내기 위해 이 도구에서 정한 규칙(문헌 검토 CS01 §0)",
    "无文献依据。这是将“分布的末端”数值化的本应用约定（调查 CS01 §0）")]


@pytest.fixture
def ja():
    yield
    i18n.set_language("ja")


@pytest.mark.parametrize("key, other, old", OLD)
def test_old_default_text_is_still_the_default(ja, key, other, old):
    k = f"analysis.ruledata.{key}.source"
    assert analysis.is_default_source(key, old) and not analysis.is_default_source(key, old + "。")
    for lang in i18n.LANGUAGES:
        i18n.set_language(lang)
        base = load_rules()
        for prov in (True, False):          # 既定と同じ値なら、きまりは既定のまま（仮の印も）
            same = with_overrides(base, {key: {"value": base[key].value, "source": old, "provisional": prov}})
            assert same[key] == base[key] and serialize_overrides(same, base) == {}
        r = with_overrides(base, {key: {"value": other, "source": old}})[key]      # 値だけ変えた：出典は今の既定の文
        assert r.value == other and r.source == i18n.t(k)
        for out in i18n.LANGUAGES:
            assert analysis.rule_source_text(r, out) == i18n.t_in(out, k)
        assert not any(RECORD.search(x) for x in analysis.rule_source_lines({key: r}, lang))


def test_saved_workspace_shows_current_default(backend_with_result, tmp_path):  # noqa: F811
    """0.1.x で保存した既定の文は、画面・引用文献・Excel・methods.txt のどこにも、手で入れた出典として出ない。"""
    openpyxl = pytest.importorskip("openpyxl")
    b = backend_with_result
    rid = b.results.ids()[0]
    b.select("result", rid, "single")
    a = b.analysis
    a.setPhi("1e16")
    b.ws.analyses[rid]["rules"] = {
        "beam_power_warn_W_cm2": {"value": 10.0, "source": OLD_POWER_JA, "provisional": False},
        "damage_edge_fraction": {"value": 0.01, "source": OLD_EDGE_JA, "provisional": False}}
    a.sync()
    assert a.valid, a.error
    shown = {r["key"]: r for r in a.rules}
    assert not [r for r in a.rules if RECORD.search(r["source"])]
    assert shown["beam_power_warn_W_cm2"]["value"] == 10.0
    assert shown["damage_edge_fraction"]["provisional"] is True
    assert b.exportReferences() == ""
    a.setExportFormat(1)
    a.exportTo(str(tmp_path / "a.xlsx"))
    cells = [c.value for ws in openpyxl.load_workbook(tmp_path / "a.xlsx") for row in ws.iter_rows() for c in row
             if isinstance(c.value, str)]
    folder = Path(b._results[rid].path)
    texts = cells + [f.read_text(encoding="utf-8") for f in folder.glob("references.*")]
    assert len(cells) > 50 and not [t for t in texts if RECORD.search(t)]
    # 値を変えた時の「出典を外しました」にも出ない
    assert a.setRule("beam_power_warn_W_cm2", "20", "") == ""
    assert not RECORD.search(b.notice["text"])
