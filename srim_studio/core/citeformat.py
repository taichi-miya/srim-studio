"""出典の書式（R37）：論文でふつうに使う 1 行の引用と BibTeX。

例: 「A. Yu. Konobeyev, U. Fischer, Yu. A. Korovin, S. P. Simakov, Nucl. Energy Technol. 3 (2017) 169–175.」
sources.json の journal は自由記述（「誌名 巻 (年) ページ」がほとんど。ほかに「誌名 巻, ページ」・書籍・資料番号）。
読めない形はそのまま使う（捨てない）。誌名の略称は ISO 4 の略で、データにある正式名だけを表で直す。
"""
from __future__ import annotations

import re

from srim_studio.core.ed.model import Source

# データにある正式名・略しきっていない名前 → ISO 4 の略
JOURNAL_ABBREV = {
    "Nuclear Energy and Technology": "Nucl. Energy Technol.",
    "Journal of Nuclear Materials": "J. Nucl. Mater.",
    "Journal of Solid State Chemistry": "J. Solid State Chem.",
    "Zeitschrift für Kristallographie": "Z. Kristallogr.",
    "Zeitschrift für Kristallographie - Crystalline Materials": "Z. Kristallogr. Cryst. Mater.",
    "Physics and Chemistry of Minerals": "Phys. Chem. Miner.",
    "Mineralogical Journal": "Mineral. J.",
    "American Mineralogist": "Am. Mineral.",
    "Ceramics International": "Ceram. Int.",
    "Journal of the American Ceramic Society": "J. Am. Ceram. Soc.",
    "Journal of the Ceramic Association, Japan": "J. Ceram. Assoc. Jpn.",
    "Applied Physics Letters": "Appl. Phys. Lett.",
    "Proceedings of the Royal Society of London. Series A. Mathematical and Physical Sciences": "Proc. R. Soc. Lond. A",
    "Materials Research Bulletin": "Mater. Res. Bull.",
    "Sci Rep": "Sci. Rep.",
    "Nat Commun": "Nat. Commun.",
    "Adv Eng Mater": "Adv. Eng. Mater.",
    "J Appl Crystallogr": "J. Appl. Crystallogr.",
    "Acta Crystallogr B Struct Sci": "Acta Crystallogr. B",
    "Acta Crystallogr B Struct Sci Cryst Eng Mater": "Acta Crystallogr. B",
    "Acta Crystallogr C Cryst Struct Commun": "Acta Crystallogr. C",
    "J Synchrotron Rad": "J. Synchrotron Radiat.",
    "Nucl. Instrum. Methods B": "Nucl. Instrum. Methods Phys. Res. B",
    "EPJ Nuclear Sci. Technol.": "EPJ Nucl. Sci. Technol.",
}

_ARTICLE = re.compile(r"^(?P<name>.+?)\s+(?P<vol>[A-Za-z]?\d+[A-Za-z]?(?:-\d+)?)\s*\((?P<year>\d{4})\)\s+(?P<pages>[A-Za-z]?\d+[A-Za-z]?(?:\s*[-–]\s*[A-Za-z]?\d+)?)$")
_ARTICLE_COMMA = re.compile(r"^(?P<name>.+?)\s+(?P<vol>\d+),\s*(?P<pages>\d+(?:\s*[-–]\s*\d+)?)$")


def parse_journal(journal: str, year: int | None = None) -> dict | None:
    """「誌名 巻 (年) ページ」「誌名 巻, ページ」を分ける。読めなければ None。"""
    j = (journal or "").strip()
    m = _ARTICLE.match(j)
    if m:
        d = m.groupdict()
    else:
        m = _ARTICLE_COMMA.match(j)
        if not m or not year:
            return None
        d = {**m.groupdict(), "year": str(year)}
    name = d["name"].strip().rstrip(",")
    return {"journal": JOURNAL_ABBREV.get(name, name), "journal_full": name, "volume": d["vol"],
            "year": int(d["year"]), "pages": re.sub(r"\s*[-–]\s*", "–", d["pages"])}


def _initials(given: str) -> str:
    """「A. Yu.」「H. K. D. H.」はそのまま、「Akira」は「A.」。"""
    parts = []
    for w in given.replace(".", ". ").split():
        if "-" in w and not w.endswith("."):
            parts.append("-".join(x[0] + "." for x in w.split("-") if x))
        elif w.endswith(".") or len(w) <= 2:
            parts.append(w if w.endswith(".") else w + ".")
        else:
            parts.append(w[0] + ".")
    return " ".join(parts)


def _surname(s: str) -> str:
    return s.title() if s.isupper() and len(s) > 1 else s


def split_authors(authors: str) -> tuple[list[tuple[str, str, str]], str]:
    """[(姓, 名の頭文字, 接尾辞)] と、末尾の注記（「(eds.)」「et al.」）。姓だけ・団体は (名前, "", "")。"""
    a = (authors or "").strip()
    tail = ""
    for t in ("(eds.)", "(ed.)", "et al."):
        if a.endswith(t):
            a, tail = a[: -len(t)].strip().rstrip(";,").strip(), t
    out = []
    for part in (p.strip() for p in a.split(";")):
        if not part:
            continue
        bits = [b.strip() for b in part.split(",")]
        if len(bits) == 1:
            out.append((part, "", ""))
        else:
            suffix = bits[2] if len(bits) > 2 else ""
            out.append((_surname(bits[0]), _initials(bits[1]), suffix))
    return out, tail


def format_authors(authors: str) -> str:
    """「Konobeyev, A. Yu.; Fischer, U.」→「A. Yu. Konobeyev, U. Fischer」。日本語名・団体名はそのまま。"""
    names, tail = split_authors(authors)
    shown = [" ".join(x for x in (given, sur, suf) if x) for sur, given, suf in names]
    text = ", ".join(shown)
    if tail == "et al.":
        text += " et al."
    elif tail:
        text += " (Eds.)" if tail == "(eds.)" else " (Ed.)"
    return text


def format_citation(s: Source) -> str:
    """論文でふつうに使う 1 行。論文は題を書かない（著者, 誌名 巻 (年) ページ.）。書籍・資料は題を入れる。"""
    who = format_authors(s.authors)
    art = parse_journal(s.journal, s.year)
    if art:
        body = f"{art['journal']} {art['volume']} ({art['year']}) {art['pages']}"
    else:
        where = (s.journal or "").strip()
        has_year = f"({s.year}" in where or f"{s.year})" in where
        body = ", ".join(x for x in (s.title, where) if x) + ("" if has_year or not s.year else f" ({s.year})")
    text = f"{who}, {body}" if who else body
    return text if text.endswith(".") else text + "."


def doi_url(doi: str) -> str:
    d = (doi or "").strip()
    if not d:
        return ""
    d = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", d, flags=re.I)
    return "https://doi.org/" + d


def _bib_escape(t: str) -> str:
    return (t or "").replace("\\", "\\textbackslash{}").replace("{", "\\{").replace("}", "\\}").replace("&", "\\&").replace("%", "\\%")


def bibtex_key(s: Source) -> str:
    return re.sub(r"[^A-Za-z0-9_:-]", "", s.id) or "ref"


def bibtex(s: Source) -> str:
    """1 件の BibTeX。論文は @article、DOI の無い書籍（ISBN）は @book、ほかは @misc。"""
    names, tail = split_authors(s.authors)
    authors = " and ".join((f"{sur}, {given}" + (f", {suf}" if suf else "")) if given else "{" + sur + "}"
                           for sur, given, suf in names)
    if tail == "et al.":
        authors += " and others"
    art = parse_journal(s.journal, s.year)
    fields: list[tuple[str, str]] = []
    if art:
        kind = "article"
        fields += [("author", authors), ("title", s.title), ("journal", art["journal"]), ("volume", art["volume"]),
                   ("year", str(art["year"])), ("pages", art["pages"].replace("–", "--"))]
    else:
        kind = "book" if s.isbn and not s.doi else "misc"
        key = "editor" if tail in ("(eds.)", "(ed.)") else "author"
        fields += [(key, authors), ("title", s.title), ("year", str(s.year) if s.year else "")]
        fields.append(("publisher" if kind == "book" else "howpublished", s.journal))
        if s.isbn:
            fields.append(("isbn", s.isbn))
        if s.doc_id:
            fields.append(("note", s.doc_id))
    if s.doi:
        fields.append(("doi", re.sub(r"^https?://(dx\.)?doi\.org/", "", s.doi)))
    if s.url:
        fields.append(("url", s.url))
    body = ",\n".join(f"  {k} = {{{v if k in ('author', 'editor') else _bib_escape(v)}}}" for k, v in fields if v)
    return f"@{kind}{{{bibtex_key(s)},\n{body}\n}}"
