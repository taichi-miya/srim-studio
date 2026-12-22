"""English の訳が用語集（docs/i18n/glossary.json）の語に従っているか。"""
import json
import re
from pathlib import Path

from srim_studio import i18n

GLOSSARY = json.loads((Path(__file__).resolve().parent.parent / "docs" / "i18n" / "glossary.json")
                      .read_text(encoding="utf-8"))
# 照合する語を長い順に（見つけた所は伏せて、短い語の判定に使わない）。check: false の語は参照用
TERMS = sorted((t for t in GLOSSARY["terms"] if t.get("check", True)), key=lambda t: -len(t["ja"]))
FORBIDDEN = GLOSSARY["forbidden_en"]
EXCEPTIONS = GLOSSARY["exceptions"]
TUTORIAL = Path(i18n.__file__).resolve().parent.parent / "tutorial" / "locales"


def _word(term: str) -> re.Pattern:
    return re.compile(r"(?<![A-Za-z])" + re.escape(term), re.IGNORECASE)


def missing_terms(ja: str, en: str) -> list[str]:
    """ja の文に出た用語のうち、en の文に英語の語（variants・short を含む）が無いもの。"""
    out = []
    for t in TERMS:
        if t["ja"] not in ja:
            continue
        ja = ja.replace(t["ja"], "\0")
        words = [t["en"], *t["variants"], *([t["short"]] if t["short"] else [])]
        if not any(_word(w).search(en) for w in words):
            out.append(f'{t["ja"]} → {t["en"]}')
    return out


def forbidden_in(en: str) -> list[str]:
    return [w for w in FORBIDDEN if re.search(rf"\b{re.escape(w)}\b", en, re.IGNORECASE)]


def _strings(v):
    return list(v.values()) if isinstance(v, dict) else [v]


def _pairs():
    ja, en = i18n.catalog("ja"), i18n.catalog("en")
    for k, v in en.items():
        yield k, " ".join(_strings(ja[k])), " ".join(_strings(v))


def _leaves(node, path=()):
    if isinstance(node, (dict, list)):
        for k, v in node.items() if isinstance(node, dict) else enumerate(node):
            yield from _leaves(v, (*path, str(k)))
    elif isinstance(node, str):
        yield path, node


def _tutorial_key(path) -> str:
    """tutorial:<段か問の id>.<欄>（章の欄は章の番号）。"""
    while path[0] in ("chapters", "steps") or (len(path) > 2 and path[1] == "steps"):
        path = path[1:]
    return "tutorial:" + ".".join(path)


def _tutorial_pairs():
    """チュートリアルの章・問・Tips の、同じ欄の ja と en の文。"""
    out = {}
    for name in ("chapters", "quizzes", "tips"):
        ja, en = (dict(_leaves(json.loads((TUTORIAL / lang / f"{name}.json").read_text(encoding="utf-8"))))
                  for lang in ("ja", "en"))
        assert ja.keys() == en.keys(), (name, ja.keys() ^ en.keys())
        for path, text in ja.items():
            key = _tutorial_key(path)
            assert key not in out, key
            out[key] = (text, en[path])
    return out


def test_glossary_shape():
    assert set(FORBIDDEN) == {"Dose", "Valence", "Sum", "Accuracy", "Analyze"}
    seen = set()
    for t in GLOSSARY["terms"]:
        assert {"ja", "en", "variants", "short"} <= set(t) <= {"ja", "en", "variants", "short", "check", "why"}, t
        assert t.get("check", True) or (t["check"] is False and t.get("why", "").strip()), t
        assert isinstance(t["ja"], str) and t["ja"].strip() and isinstance(t["en"], str) and t["en"].strip(), t
        assert isinstance(t["variants"], list) and all(isinstance(x, str) and x for x in t["variants"]), t
        assert t["short"] is None or (isinstance(t["short"], str) and t["short"]), t
        assert t["ja"] not in seen, t["ja"]
        seen.add(t["ja"])
    assert all(isinstance(r, str) and r.strip() for r in EXCEPTIONS.values())


def test_glossary_english_has_no_forbidden_words():
    for t in GLOSSARY["terms"]:
        for w in [t["en"], *t["variants"], t["short"] or ""]:
            assert not forbidden_in(w), (t["ja"], w)


def test_en_uses_glossary_terms():
    bad = [f"{k}: {', '.join(m)}  ({en!r})" for k, ja, en in _pairs()
           if k not in EXCEPTIONS and (m := missing_terms(ja, en))]
    assert not bad, ("用語集の英語の語が使われていない（訳を直すか、理由つきで glossary.json の exceptions へ）:\n"
                     + "\n".join(bad))


def test_en_has_no_forbidden_words():
    bad = [f"{k}: {forbidden_in(s)} ({s!r})" for k, v in i18n.catalog("en").items() for s in _strings(v) if forbidden_in(s)]
    assert not bad, "English の禁止語（用語集 §4）:\n" + "\n".join(bad)


def test_tutorial_en_uses_glossary_terms():
    pairs = _tutorial_pairs()
    assert len(pairs) > 300 and {"tutorial:1-3.body", "tutorial:Q2-1.prompt", "tutorial:1.goal", "tutorial:tut-dpa.body",
                                 "tutorial:opening.lead"} <= pairs.keys()
    bad = [f"{k}: {', '.join(m)}  ({en!r})" for k, (ja, en) in pairs.items()
           if k not in EXCEPTIONS and (m := missing_terms(ja, en))]
    assert not bad, ("用語集の英語の語が使われていない（訳を直すか、理由つきで glossary.json の exceptions へ）:\n"
                     + "\n".join(bad))


def test_tutorial_en_has_no_forbidden_words():
    bad = [f"{k}: {forbidden_in(en)} ({en!r})" for k, (_, en) in _tutorial_pairs().items() if forbidden_in(en)]
    assert not bad, "English の禁止語（用語集 §4）:\n" + "\n".join(bad)


def test_exceptions_are_still_needed():
    pairs = {k: (ja, en) for k, ja, en in _pairs()} | _tutorial_pairs()
    stale = [k for k in EXCEPTIONS if k not in pairs or not missing_terms(*pairs[k])]
    assert not stale, f"glossary.json の exceptions に、もう要らないキー: {stale}"


# ---- 照合そのものの確かめ ----

def test_matcher():
    assert missing_terms("照射量 Φ を入れる", "Dose Φ") == []                  # 短縮形でもよい
    assert missing_terms("照射量", "Dose") == ["照射量 → Fluence"]
    assert missing_terms("空孔の数", "Number of vacancies") == []              # variants
    assert missing_terms("損傷層の深さ t", "Damaged-layer depth (t)") == []     # 長い語が先。損傷層・層は見ない
    assert missing_terms("詳しい設定を開く", "Open details") == []              # 「設定」は「詳しい設定」の中
    assert missing_terms("計算", "Recalculation") == ["計算 → Calculation"]    # 語の途中は数えない
    assert missing_terms("すべて実行", "Run all") == [] and missing_terms("実行", "Start") == ["実行 → Run"]
    assert missing_terms("お待ちください", "Please wait") == []            # check: false の「待ち」は照合しない


def test_forbidden_matcher():
    assert forbidden_in("Dose rate") == ["Dose"] and forbidden_in("analyze it") == ["Analyze"]
    assert forbidden_in("Summary") == [] and forbidden_in("Analysed") == []
