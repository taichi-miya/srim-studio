"""文献データの決まった言葉・条件の語・相の名前・手で決めたおすすめ度の理由が辞書（litdata）を通る（4 冊目 Task 1）。

自由文のメモ（note・locator・dpa_definition・status["composition"] など）は訳さない（設計書 §2）。
保存する出典の文字列（_source_label・cite_param）は言語に依存しない（§6.8 の最後）。
"""
import json
import re
from pathlib import Path

import pytest

from srim_studio import i18n
from srim_studio.core import candinfo, grades
from srim_studio.core.ed.model import LITERAL_CODES, load_db
from srim_studio.core.ed.srim_usage import load_srim_usage, paper_values_text, status_text, usage_ed_records
from srim_studio.core.materials import _source_label
from srim_studio.core.params.model import conditions_label, load_params, phase_label
from srim_studio.core.params.recommend import cite_param, recommend_param

from i18n_later import FREE_TEXT_FIELDS
from i18n_residue_scan import has_japanese

ROOT = Path(__file__).resolve().parent.parent
CORE = ROOT / "srim_studio" / "core"
LOCALES = ROOT / "srim_studio" / "i18n" / "locales"
NO_CACHE = Path("nonexistent-citation-cache.json")
DATA_FILES = sorted([*(CORE / "ed" / "data").glob("*.json"), *(CORE / "params" / "data").glob("*.json")])
CODED_STATUS = ("ed", "srim_version", "lattice", "surface", "density", "srim_mode", "energy")
PAIRED = {"phase_ja"}      # 相の名前は phase_en と組（English は phase_en を出す）。自由文ではない


@pytest.fixture(scope="module")
def db():
    i18n.set_language("ja")
    recs, srcs = load_db(cache_path=NO_CACHE)
    precs, psrcs = load_params(cache_path=NO_CACHE)
    return recs, srcs, precs, psrcs, load_srim_usage()


def _usage(usages, pred):
    return next(u for u in usages if pred(u))


def _prec(precs, rid):
    return next(r for r in precs if r.id == rid)


def test_not_stated_english(db, en):
    *_, usages = db
    u = _usage(usages, lambda u: "lattice" in u.status)
    assert status_text(u, "lattice") == "Not stated"
    v = _usage(usages, lambda u: u.status.get("ed") == "litdata.unverified")
    assert status_text(v, "ed") == "Not checked"
    t = _usage(usages, lambda u: u.status.get("srim_version") == "litdata.version.trim_code")
    assert status_text(t, "srim_version") == "Not stated (TRIM code)"


def test_status_texts_japanese_unchanged(db):
    *_, usages = db
    u = _usage(usages, lambda u: "lattice" in u.status)
    assert status_text(u, "lattice") == "記載なし"
    for ja, key in LITERAL_CODES.items():          # ja の辞書の文は旧いデータの文と 1 文字も違わない
        assert i18n.t_in("ja", key) == ja, key


def test_status_codes_in_data_and_old_values_load(tmp_path):
    raw = json.loads((CORE / "ed" / "data" / "srim_usage.json").read_text(encoding="utf-8"))
    for r in raw:
        for k in CODED_STATUS:
            v = r.get("status", {}).get(k)
            assert v is None or v.startswith("litdata."), (r["id"], k, v)
    # 旧い形（日本語の決まった言葉）のデータも同じコードで読める
    old = dict(raw[0], status={"lattice": "記載なし", "ed": "未確認", "srim_version": "記載なし（TRIM code）",
                               "composition": "公称組成（論文に記載なし）。テスト"})
    old.pop("composition_kind", None)
    (tmp_path / "srim_usage.json").write_text(json.dumps([old], ensure_ascii=False), encoding="utf-8")
    u = load_srim_usage(tmp_path)[0]
    assert u.status["lattice"] == "litdata.not_stated" and u.status["ed"] == "litdata.unverified"
    assert u.status["srim_version"] == "litdata.version.trim_code"
    assert u.status["composition"].startswith("公称組成") and u.composition_kind == "nominal"


def test_nominal_composition_is_a_data_code():
    raw = json.loads((CORE / "ed" / "data" / "srim_usage.json").read_text(encoding="utf-8"))
    nominal = [r["id"] for r in raw if r.get("composition_kind") == "nominal"]
    assert nominal == ["usage.miyagishi2025.mullite-layer.si5100kev"]


def test_phase_label_english(db, en):
    _, _, precs, _, _ = db
    r = _prec(precs, "density.SiO2.quartz.hom-meas")
    assert phase_label(r) == "alpha-quartz"
    i18n.set_language("ja")
    assert phase_label(r) == "α 石英"


def test_conditions_label_both_languages(db):
    _, _, precs, _, _ = db
    r = _prec(precs, "density.SiO2.quartz.hom-meas")
    assert r.conditions == "litdata.cond.single_crystal_natural_rt"
    assert conditions_label(r) == "単結晶・天然、室温"
    free = next(x for x in precs if x.conditions == "theoretical")
    i18n.set_language("en")
    try:
        assert conditions_label(r) == "Single crystal, natural, room temperature"
        assert conditions_label(free) == "theoretical"          # 論文の書き方の自由文はそのまま
    finally:
        i18n.set_language("ja")


def test_conditions_temperature_in_both_languages(db):
    """「室温 20 °C、アルキメデス法」の温度の札は、条件を訳しても同じ。"""
    _, _, precs, psrcs, _ = db
    r = next(x for x in precs if x.conditions == "litdata.cond.rt20_archimedes")

    def temp():
        tag = next(t for t in candinfo.param_tags(r, psrcs.get(r.source_id)) if t["kind"] == "temperature")
        rows = {x["label"]: x["text"] for x in candinfo.param_info(r, psrcs.get(r.source_id))["rows"]}
        return tag["text"], rows

    ja_tag, ja_rows = temp()
    assert ja_tag == "293 K" and ja_rows["温度"] == "293.15 K（原文 20 °C）"
    i18n.set_language("en")
    try:
        en_tag, en_rows = temp()
    finally:
        i18n.set_language("ja")
    assert en_tag == "293 K" and en_rows["Temp."] == "293.15 K (original: 20 °C)"
    assert en_rows["Conditions"] == "Room temperature 20 °C, Archimedes method"


def test_param_cards_english(db, en):
    """相の札・条件・物質と相の行に日本語が残らない。自由文のメモの行（memoLabels。画面では candidateInfoMemo）だけ訳さない。"""
    _, _, precs, psrcs, _ = db
    memo = {"Location in the paper", "Note", "Needs checking", "Cited via"}
    bad = []
    for r in precs:
        src = psrcs.get(r.source_id)
        tags = [t["text"] for t in candinfo.param_tags(r, src)]
        card = candinfo.param_info(r, src, psrcs.get(r.via_source_id))
        info, memo_labels = card["rows"], set(card["memoLabels"])
        assert memo_labels == {x["label"] for x in info if x["label"] in memo}
        rows = [x["text"] for x in info if x["label"] not in memo_labels]
        bad += [(r.id, x) for x in tags + rows if has_japanese(x)]
    assert not bad, bad[:10]


def test_recommend_param_phase_english(db, en):
    _, _, precs, psrcs, _ = db
    rec, why = recommend_param("density", formula="SiO2", records=precs, sources=psrcs)
    assert rec.phase_en == "alpha-quartz" and "alpha-quartz" in why and not has_japanese(why), why


def test_override_reasons_follow_language(db):
    _, _, precs, _, _ = db
    r = _prec(precs, "density.SiO2.srim-dict")
    assert r.grade == "F" and r.grade_override_reason == "litdata.reason.density.SiO2.srim-dict"
    ja = grades.reason_text(r.grade_reason)
    assert ja.startswith("α 石英の値としては誤り（α 石英は 2.65）")
    i18n.set_language("en")
    try:
        en_ = grades.reason_text(r.grade_reason)
    finally:
        i18n.set_language("ja")
    assert en_.startswith("Wrong as an alpha-quartz value") and not has_japanese(en_), en_


def test_srim_usage_status_texts_english(db, en):
    *_, usages = db
    for u in usages:
        for k in CODED_STATUS:
            if k in u.status:
                assert not has_japanese(status_text(u, k)), (u.id, k, status_text(u, k))
        assert not has_japanese(paper_values_text(u)), (u.id, paper_values_text(u))


def test_saved_sources_language_independent(db, en):
    """保存する出典（_source_label・cite_param）は、相・条件の語を含む記録でも English と日本語で同じ。"""
    recs, srcs, precs, psrcs, usages = db
    with_words = [r for r in precs if r.phase_ja or r.conditions.startswith("litdata.")]
    assert len(with_words) > 100

    def snapshot():
        out = [_source_label(r, srcs) for r in recs]
        out += [_source_label(r, srcs) for u in usages for r in usage_ed_records(u)]
        out += [cite_param(r, psrcs) for r in precs]
        out += [cite_param(recommend_param("density", formula=f, records=precs, sources=psrcs)[0], psrcs)
                for f in ("SiO2", "Al2O3", "ZrO2", "SiC", "W")]
        return out

    en_ = snapshot()
    i18n.set_language("ja")
    assert snapshot() == en_


def test_litdata_keys_match_data():
    """データに出てくるキーと、ja・en の litdata の辞書のキーが過不足なく一致する。"""
    found = set()
    for f in DATA_FILES:
        data = json.loads(f.read_text(encoding="utf-8"))
        for r in data if isinstance(data, list) else []:
            vals = [r.get("conditions"), r.get("grade_override_reason"), *(r.get("status") or {}).values()]
            found |= {v for v in vals if isinstance(v, str) and v.startswith("litdata.")}
    ja = json.loads((LOCALES / "ja" / "litdata.json").read_text(encoding="utf-8"))
    en = json.loads((LOCALES / "en" / "litdata.json").read_text(encoding="utf-8"))
    assert set(ja) == found
    assert set(en) == set(ja)
    assert set(LITERAL_CODES.values()) <= found
    assert not [k for k, v in en.items() if has_japanese(v)]


def test_japanese_only_in_free_text_fields():
    """データの JSON に残る日本語は、訳さない自由文の欄（FREE_TEXT_FIELDS）と相の名前（phase_ja）だけ。"""
    bad = []
    for f in DATA_FILES:
        data = json.loads(f.read_text(encoding="utf-8"))
        rel = f.relative_to(ROOT).as_posix()
        free = set(FREE_TEXT_FIELDS.get(rel, ())) | PAIRED
        for r in data if isinstance(data, list) else []:
            for k, v in r.items():
                vals = v.items() if isinstance(v, dict) else [(None, v)]
                for kk, vv in vals:
                    name = k if kk is None else f"{k}.{kk}"
                    if isinstance(vv, str) and has_japanese(vv) and name not in free:
                        bad.append((rel, r.get("id"), name, vv[:40]))
    assert not bad, bad[:10]


def test_free_text_fields_listed_exist():
    """FREE_TEXT_FIELDS の欄はデータに実在し、日本語を含む値がある（使わない欄を許したままにしない）。"""
    for rel, names in FREE_TEXT_FIELDS.items():
        data = json.loads((ROOT / rel).read_text(encoding="utf-8"))
        for name in names:
            k, _, kk = name.partition(".")
            vals = [(r.get(k) or {}).get(kk) if kk else r.get(k) for r in data]
            assert any(isinstance(v, str) and has_japanese(v) for v in vals), (rel, name)


def test_volume_phase_display_and_saved(qapp, tmp_path, monkeypatch, en):
    """vol% の相の名前：画面は今の言語、保存（ws.ui["volumePhases"]）は言語に依らない名前（phase_ja）。"""
    import conftest
    from tutorial_helpers import atom_tutorial
    b = conftest._build_backend(tmp_path, monkeypatch, atom_tutorial(), "")
    try:
        d = b.phaseDensity("SiO2")
        assert d["found"] and d["phase"] == "alpha-quartz"
        m = b.create("material")
        assert b.setLayerVolume(m, 0, ["SiO2", "W"], ["80", "20"], [str(d["value"]), "19.3"]) == ""
        saved = b.ws.ui["volumePhases"][f"{m}:0"]
        assert saved[0]["phase"] == "α 石英"
        assert b.volumeSeed(m, 0)[0]["phase"] == "alpha-quartz"
    finally:
        b.run.shutdown(timeout=3)


def _free_texts(r, src) -> list[str]:
    """その記録の訳さない文：論文の場所・母材の呼び名（SRIM 使用例の標的）・注記・要確認の理由・経由の場所・書誌。"""
    out = [r.locator, getattr(r, "via_locator", ""), r.note, getattr(r, "needs_check", ""), r.host_formula or ""]
    if src is not None:
        out += [src.title, src.journal, *(a.strip() for a in re.split(r"[;,]", src.authors))]
    return sorted((t for t in out if t), key=len, reverse=True)


def test_english_candidate_parts_japanese_only_from_free_text(db, en):
    """English の候補の札・ⓘ・おすすめ度の理由・出典の行に残る日本語は、訳さない自由文（FREE_TEXT_FIELDS の欄と書誌）から来たものだけ。
    残る部品（出典の行の locator・SRIM 使用例の標的の名前、要確認の理由の札の説明とおすすめ度の行、日本語の書誌）は報告に書いた。"""
    recs, srcs, precs, psrcs, usages = db
    items = [(r, srcs, candinfo.ed_tags, candinfo.ed_info, _source_label) for r in recs]
    items += [(r, srcs, candinfo.ed_tags, candinfo.ed_info, _source_label) for u in usages for r in usage_ed_records(u)]
    items += [(r, psrcs, candinfo.param_tags, candinfo.param_info, cite_param) for r in precs]
    bad = []
    for r, ss, tags_fn, info_fn, cite_fn in items:
        src = ss.get(r.source_id)
        tags, info = tags_fn(r, src), info_fn(r, src)
        memo = set(info["memoLabels"])
        texts = [t["text"] for t in tags] + [t["tip"] for t in tags]
        texts += [x["text"] for x in info["rows"] if x["label"] not in memo]
        texts += [grades.reason_text(r.grade_reason), info["citation"], cite_fn(r, ss)]
        for t in texts:
            rest = t
            for f in _free_texts(r, src):
                rest = rest.replace(f, "")
            if has_japanese(rest):
                bad.append((r.id, t[:60]))
    assert not bad, bad[:10]
