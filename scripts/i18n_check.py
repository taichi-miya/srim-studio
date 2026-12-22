"""ja 以外の訳の検査（言語は引数。中国語でも同じものを使う）。

python scripts/i18n_check.py ko [ファイル名の幹 ...]      誤りを並べる（0 件なら終了コード 0）
python scripts/i18n_check.py ko --stamp                 今の ja の文を「訳した元」として記録する
"""
import hashlib
import json
import re
import sys
from pathlib import Path
from string import Formatter

ROOT = Path(__file__).resolve().parent.parent
LOC = ROOT / "srim_studio/i18n/locales"
KANA = re.compile(r"[぀-ヿ㐀-鿿]")
JA_MARKS = re.compile(r"[\u3040-\u30ff\u300c-\u300f]")   # 中国語で残っていたら日本語：かな・「」
MARKS = re.compile(r"(?<![*\w])\*{1,4}(?!\*)")


def load(lang, stems=()):
    out = {}
    for p in sorted((LOC / lang).glob("*.json")):
        if not stems or p.stem in stems:
            out.update(json.loads(p.read_text(encoding="utf-8")))
    return out


def has_japanese(text, lang):
    """訳に日本語が残っているか。中国語は漢字を使うので、かな・「」と、簡体字の表（GB2312）に無い漢字で見分ける。"""
    if lang != "zh":
        return bool(KANA.search(text))
    return bool(JA_MARKS.search(text)) or any(ch.encode("gb2312", "ignore") == b"" for ch in re.findall(r"[\u4e00-\u9fff]", text))


def strings(v):
    return list(v.values()) if isinstance(v, dict) else [v]


def names(v):
    return sorted({(n, spec) for s in strings(v) for _, n, spec, _ in Formatter().parse(s) if n})


def digest(v):
    return hashlib.sha1(json.dumps(v, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]


def missing_terms(ja, tr, terms, lang):
    out = []
    for t in sorted((t for t in terms if t["check"]), key=lambda t: -len(t["ja"])):
        if t["ja"] in ja:
            ja = ja.replace(t["ja"], "\0")
            if not any(w.lower() in tr.lower() for w in [t[lang], *t["variants"]]):
                out.append(f'{t["ja"]}→{t[lang]}')
    return out


def problems(lang, stems=()):
    ja, tr = load("ja", stems), load(lang, stems)
    g = json.loads((ROOT / f"docs/i18n/glossary.{lang}.json").read_text(encoding="utf-8"))
    exc = g["exceptions"]
    for k in sorted(set(ja) - set(tr)):
        yield k, "訳が無い"
    for k in sorted(set(tr) - set(ja)):
        yield k, "ja に無いキー"
    for k in ja.keys() & tr.keys():
        j, t = " ".join(strings(ja[k])), " ".join(strings(tr[k]))
        if not t.strip() and j.strip():
            yield k, "空"
        if names(ja[k]) != names(tr[k]):
            yield k, f"差し込みが違う ja={names(ja[k])} {lang}={names(tr[k])}"
        if sorted(MARKS.findall(j)) != sorted(MARKS.findall(t)):
            yield k, "脚注の印が違う"
        if j.count("\n") != t.count("\n"):
            yield k, "改行の数が違う"
        if has_japanese(t, lang) and k not in exc:
            yield k, f"日本語が残っている: {t!r}"
        for w, why in g["forbidden"].items():
            if w in t and k not in exc:
                yield k, f"使わない語 {w}（{why}）: {t!r}"
        if k not in exc and (m := missing_terms(j, t, g["terms"], lang)):
            yield k, f"用語 {', '.join(m)}: {j!r} → {t!r}"


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8")
    lang, *rest = argv
    stamp = ROOT / f"docs/i18n/source_hash.{lang}.json"
    if "--stamp" in rest:
        ja, tr = load("ja"), load(lang)
        stamp.write_text(json.dumps({k: digest(ja[k]) for k in sorted(ja.keys() & tr.keys())}, indent=0) + "\n", encoding="utf-8")
        print("記録:", len(ja.keys() & tr.keys()))
        return 0
    bad = sorted(problems(lang, rest))
    if stamp.exists():
        ja, h = load("ja", rest), json.loads(stamp.read_text(encoding="utf-8"))
        bad += [(k, "訳した後に ja の文が変わった") for k in sorted(ja) if k in h and h[k] != digest(ja[k])]
    for k, m in bad:
        print(f"{k}: {m}")
    print(f"{len(bad)} 件")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
