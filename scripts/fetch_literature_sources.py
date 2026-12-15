"""文献調査 2 本で使う出典の書誌（著者・年・題・雑誌・DOI）を Crossref から取り、scripts/data/literature_sources.json に保存する。
DOI の無い出典（製品資料・予稿・書籍・arXiv）は下の MANUAL に手で書く（Crossref に無いものは値を作らない）。
convert_literature_studies.py はこの JSON だけを読む（オフラインで再実行できる）。

    python scripts/fetch_literature_sources.py --ed-md <...> --params-md <...>
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import convert_literature_studies as C  # noqa: E402

ID_OVERRIDE = {"10.1038/s41467-018-03415-5": "nordlund2018natcommun", "10.1016/j.jnucmat.2018.10.027": "nordlund2018jnm"}
# Crossref が名の頭文字を落とした著者（調査本文の表記に合わせる）
AUTHORS_OVERRIDE = {"bhadeshia1997": "Bhadeshia, H. K. D. H.", "munro2000": "Munro, R. G.",
                    "barry1991": "Barry, A. L.; Lehmann, B.; Fritsch, D.; Bräunig, D."}
# Crossref の題でタグ除去により空白が落ちたもの
TITLE_OVERRIDE = {"lucas2005": "Ab initio molecular dynamics calculations of threshold displacement energies in silicon carbide",
                  "arnold1960": "Threshold energy for lattice displacement in alpha-Al2O3"}
JOURNAL_SHORT = {
    "Nuclear Instruments and Methods in Physics Research Section B: Beam Interactions with Materials and Atoms": "Nucl. Instrum. Methods B",
    "Journal of Nuclear Materials": "J. Nucl. Mater.", "Journal of Applied Physics": "J. Appl. Phys.",
    "The Journal of Chemical Physics": "J. Chem. Phys.", "Philosophical Magazine": "Philos. Mag.",
    "Philosophical Magazine A": "Philos. Mag. A", "Radiation Effects": "Radiat. Eff.", "Sci Rep": "Sci. Rep.",
    "Nat Commun": "Nat. Commun.", "Adv Eng Mater": "Adv. Eng. Mater.",
    "Materials Science and Engineering: A": "Mater. Sci. Eng. A"}
MANUAL = [
    {"id": "chun2015kns", "authors": "Chun, Y. B.; Lee, D. W.; Cho, S.; Rhee, C. K.", "year": 2015,
     "title": "Physical, thermal, magnetic and mechanical properties of ARAA",
     "journal": "Transactions of the Korean Nuclear Society Autumn Meeting, Gyeongju, Korea, 29-30 Oct 2015 (paper 15A-228)",
     "doi": "", "doc_id": "KNS 2015 15A-228"},
    {"id": "specialmetals2004", "authors": "Special Metals Corporation", "year": 2004, "title": "INCOLOY alloy MA956",
     "journal": "Special Metals data sheet, Publication Number SMC-008 (September 2004)", "doi": "", "doc_id": "SMC-008"},
    {"id": "gaganidze2023innumat", "authors": "Gaganidze, E.", "year": 2023,
     "title": "EUROfusion tungsten material property handbook (W MPH), baseline material (slide 17)",
     "journal": "INNUMAT Workshop, Madrid, 4 Dec 2023 (KIT presentation); cites Hirai et al., Fusion Eng. Des. 125 (2017)",
     "doi": "", "doc_id": "INNUMAT 2023-12-04 slide 17"},
    {"id": "nanmac2009", "authors": "Nanmac Corporation", "year": 2009, "title": "Tungsten-Rhenium Alloys Data Sheet",
     "journal": "Nanmac Corp. data sheet, Rev. 10-19-09", "doi": "", "doc_id": "Rev. 10-19-09"},
    {"id": "coorstek2024", "authors": "CoorsTek", "year": 2024, "title": "Silicon Carbide (material data sheet)",
     "journal": "CoorsTek data sheet, document 01024 J (2024)", "doi": "", "doc_id": "01024 J"},
    {"id": "nist_scdscs", "authors": "NIST Ceramics Data Portal", "year": 2026,
     "title": "Property Data Summary: Silicon Carbide (sintered alpha-SiC reference material)",
     "journal": "NIST Ceramics Data Portal, Pds/Scdscs (web page, accessed 2026-12; publication year not stated)", "doi": "", "doc_id": "Pds/Scdscs",
     "url": "https://srdata.nist.gov/CeramicDataPortal/Pds/Scdscs"},
    {"id": "iaea2022zr", "authors": "International Atomic Energy Agency", "year": 2022,
     "title": "The Metallurgy of Zirconium, Volume 1", "journal": "IAEA, Vienna (STI/PUB/1943)",
     "doi": "", "isbn": "978-92-0-109321-9"},
    {"id": "vajda2004", "authors": "Vajda, P.", "year": 2004,
     "title": "Comment on \"Molecular dynamics study of the threshold displacement energy in vanadium\"",
     "journal": "arXiv:cond-mat/0403275 (comment on Phys. Rev. B 67, 134114)", "doi": C.ED_VIA_VAJDA2004},
]


def ascii_surname(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]", "", s.lower())


def initials(given: str) -> str:
    return " ".join(p[0] + "." for p in re.split(r"[\s\-]+", given.strip()) if p)


def crossref(doi: str) -> dict:
    url = "https://api.crossref.org/works/" + urllib.parse.quote(doi)
    req = urllib.request.Request(url, headers={"User-Agent": "srim-studio-literature-script"})
    return json.loads(urllib.request.urlopen(req, timeout=30).read())["message"]


def entry(doi: str, used_ids: set[str]) -> dict:
    m = crossref(doi)
    auth = [f"{a.get('family', a.get('name', '?'))}, {initials(a.get('given', ''))}".rstrip(", ") for a in m.get("author", [])]
    year = (m.get("issued") or m.get("published") or {}).get("date-parts", [[0]])[0][0]
    cont = (m.get("container-title") or [""])[0]
    cont = JOURNAL_SHORT.get(cont) or (m.get("short-container-title") or [cont])[0]
    vol, page = m.get("volume", ""), m.get("page") or m.get("article-number") or ""
    journal = f"{cont} {vol} ({year}) {page}".strip().replace("  ", " ")
    sid = ID_OVERRIDE.get(doi) or f"{ascii_surname(m['author'][0].get('family', 'x'))}{year}"
    while sid in used_ids:
        sid += "b"
    used_ids.add(sid)
    return {"id": sid, "authors": AUTHORS_OVERRIDE.get(sid) or "; ".join(auth), "year": year, "title": TITLE_OVERRIDE.get(sid) or re.sub(r"<[^>]+>", "", m["title"][0]).replace("\u2010", "-").strip(),
            "journal": journal, "doi": doi, "citations": None, "citations_date": None}


def wanted_dois(ed_text: str, params_text: str) -> list[str]:
    out: list[str] = []
    for r in C.parse_ed_rows(ed_text):
        if C.conf_letter(r["conf"]) in ("A", "B") and not (r["host"] == "ZrO2-9.5Y2O3" and r["element"] == "Zr"):
            d, _ = C.ed_source_doi(r)
            if d:
                out.append(d)
    for r in C.parse_param_rows(params_text):
        if r["param"] != "density" or C.conf_letter(r["conf"]) not in ("A", "B"):
            continue
        if any(re.search(p, r["source"]) for p, _ in C.PARAM_SRC_RULES):
            continue
        d = C.doi_of(r["source"])
        if d:
            out.append(d)
    # 組成だけに使う出典（プリセットの note に DOI を書く）は記録に出ないので取らない
    seen, uniq = set(), []
    for d in out:
        if d.lower() not in seen:
            seen.add(d.lower())
            uniq.append(d)
    return uniq


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--ed-md", required=True)
    ap.add_argument("--params-md", required=True)
    a = ap.parse_args()
    existing = json.loads(C.SOURCES_JSON.read_text(encoding="utf-8"))
    have = {s["doi"].lower() for s in existing if s.get("doi")}
    used = {s["id"] for s in existing} | {m["id"] for m in MANUAL}
    dois = [d for d in wanted_dois(Path(a.ed_md).read_text(encoding="utf-8"), Path(a.params_md).read_text(encoding="utf-8"))
            if d.lower() not in have and d != C.ED_VIA_VAJDA2004]
    out = []
    for d in dois:
        e = entry(d, used)
        print(e["id"], d, "|", e["authors"][:40], "|", e["journal"])
        out.append(e)
    manual = [{**{"citations": None, "citations_date": None}, **m} for m in MANUAL]
    C.dump(C.SRC_JSON, out + manual)
    print(len(out), "crossref +", len(manual), "manual ->", C.SRC_JSON)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
