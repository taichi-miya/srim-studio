"""README.md と README.en.md の対応、画面の語の引用、CHANGELOG.md の版。"""
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LOCALES = ROOT / "srim_studio" / "i18n" / "locales"
SUMMARY = "## English summary"
IMAGES = {"estimate.png", "material.png", "calc.png", "sequence.png", "analysis.png"}
JAPANESE = re.compile(r"[\u3000-\u30ff\u3400-\u9fff\uff00-\uffef]+")
# README.en.md が引用符で引く語のうち、英語の画面の辞書に無いもの
NOT_LABELS = {
    "Add python.exe to PATH",                                    # Python のインストーラー
    "言語 / Language", "Language / 言語",                          # 画面に 2 言語で固定
    "VACANCIES by IONS", "VACANCIES by RECOILS",                 # SRIM の列の名前
    "1=No;2=Full;3=Sputt;4-5=Ions;6-7=Neutrons",                 # TRIM の見出し
    "set by the user",                                           # methods.txt の文
    "Run (parallel runs N)",                                     # calc.plan.run と calc.plan.with_conc を組んだ語
    "The runs were executed in parallel with window-drawing calls disabled, and the outputs were confirmed to be "
    "byte-for-byte identical to those obtained without disabling them",      # 論文に添える文の例
    "Run-time error '62'",                                       # VB のダイアログ
    "git not found",                                             # pipx の症状
    "## Heading",                                                # Tips の書式
}


def _read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _ja() -> str:
    return _read("README.md").split(SUMMARY)[0]


def _summary() -> str:
    return _read("README.md").split(SUMMARY)[1]


def _no_code(text: str) -> str:
    return re.sub(r"^[ \t]*```.*?^[ \t]*```", "", text, flags=re.M | re.S)


def _levels(text: str) -> list[int]:
    return [len(m) for m in re.findall(r"^(#+) ", _no_code(text), re.M)]


def _catalog(lang: str) -> dict:
    out = {}
    for f in (LOCALES / lang).glob("*.json"):
        out.update(json.loads(f.read_text(encoding="utf-8")))
    return out


def _forms(v) -> list[str]:
    return list(v.values()) if isinstance(v, dict) else [v]


def _quoted(text: str) -> list[str]:
    return re.findall(r'"([^"\n]+)"', re.sub(r"`[^`\n]*`", "", re.sub(r"<[^<>\n]+>", "", _no_code(text))))


def _shape(text: str) -> list[tuple]:
    """見出しごとの (段, 表の行数, 番号つきの項目の数, コードの囲みの数)。"""
    parts = re.split(r"^(#+) .*$", re.sub(r"^[ \t]*```.*?^[ \t]*```", "@@code", text, flags=re.M | re.S), flags=re.M)
    return [(len(level), len(re.findall(r"^\|", body, re.M)), len(re.findall(r"^\d+\. ", body, re.M)), body.count("@@code"))
            for level, body in zip(parts[1::2], parts[2::2])]


def test_readme_en_covers_every_section():
    assert _levels(_read("README.en.md")) == _levels(_ja())
    assert _shape(_read("README.en.md")) == _shape(_ja())


def test_readme_en_has_no_stray_japanese():
    text = re.sub(r"\]\([^)\n]*\)", "]", _read("README.en.md"))          # リンク先は見ない
    assert [w for w in JAPANESE.findall(text) if w not in ("日本語", "言語")] == []


def test_readme_en_images_are_english_screens():
    used = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", _read("README.en.md"))
    assert {u.removeprefix("docs/images/en/") for u in used} == IMAGES and len(used) == len(IMAGES)
    assert all((ROOT / u).is_file() for u in used)


@pytest.mark.parametrize("name", ["README.md", "README.en.md", "CHANGELOG.md"])
def test_relative_links_exist(name):
    links = re.findall(r"\]\(([^)\s]+)\)", _read(name)) + re.findall(r'(?:src|srcset)="([^"]+)"', _read(name))
    assert [u for u in links if not u.startswith(("http", "#")) and not (ROOT / u.split("#")[0]).exists()] == []


def test_readme_en_quotes_real_labels():
    """README.md の「…」が画面の語なら、README.en.md に同じキーの英語の語が引用符つきである。"""
    ja, en, quoted = _catalog("ja"), _catalog("en"), set(_quoted(_read("README.en.md")))
    missing = {}
    for word in set(re.findall(r"「([^「」]+)」", _ja())):
        want = {en[k] for k, v in ja.items() if v == word}
        if want and not want & quoted:
            missing[word] = sorted(want)
    assert missing == {}


def test_readme_en_quotes_only_screen_words():
    """README.en.md が引用符で引く語は、英語の画面の辞書のどれかの文に、その並びのまま入っている。"""
    values = [f for v in _catalog("en").values() for f in _forms(v)]
    # 差し込みの所は、数なら N、文なら … と書いてよい（例 "Run all (N batches)"）
    values += [re.sub(r"\{\w+\}", x, v) for v in values if "{" in v for x in ("N", "…")]
    assert [q for q in _quoted(_read("README.en.md")) if q not in NOT_LABELS and not any(q in v for v in values)] == []


def test_summary_is_current():
    s = _summary()
    assert not any(w in s for w in ("Japanese UI", "parallel count", "methods sentence", "post-irradiation-testing", "取り込む"))
    assert "README.en.md" in s


@pytest.mark.parametrize("name", ["README.md", "README.en.md"])
def test_both_readmes_say_how_languages_work(name):
    text = _read(name)
    assert all(w in text for w in ("言語 / Language", "Language / 言語", "PYTHONIOENCODING", r"\uXXXX"))
    words = ("韓国語", "中国語", "母語話者") if name == "README.md" else ("Korean", "Chinese", "native speakers")
    assert all(w in text for w in words)


def test_readmes_link_each_other():
    assert "[English](README.en.md)" in _read("README.md")
    assert "[日本語](README.md)" in _read("README.en.md")


def test_changelog_has_current_version():
    version = re.search(r'^version = "([^"]+)"', _read("pyproject.toml"), re.M).group(1)
    assert re.search(rf"^## {re.escape(version)}\b", _read("CHANGELOG.md"), re.M)
