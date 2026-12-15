"""計算のあとに書き出す引用リスト（R37）：references.txt（書式つき、日本語の見出し）と references.bib（BibTeX）。

中身：SRIM の論文（Ziegler, Ziegler & Biersack 2010、必ず入れる）＋使った値すべての出典（E_d・密度・結合エネルギー・
イオン質量。SRIM 使用例の値の組を使ったならその論文）を重複なく＋解析のきまりの根拠（使ったとき）＋このソフトの行。
入力値の出典は、材料に記録された出典の文字列（_source_label・cite_param の出力）から、同じ関数で作った表で
出典 id に戻す。古い結果（recipe.json）でも同じに働く。戻せなかった文字列は捨てず、そのまま一覧に書く。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from pathlib import Path

from srim_studio.core.citeformat import bibtex, doi_url, format_citation
from srim_studio.core.ed.model import EdRecord, Source
from srim_studio.core.trimin import TrimInput

SRIM_SOURCE_ID = "ziegler2010"
MANUAL_LABELS = {"", "手入力"}
# ソフトウェアの行の既定（Config.software_credit と同じ）。URL は公開時に確かめる — TODO: confirm at publication
DEFAULT_SOFTWARE_CREDIT = "SRIM Studio, https://github.com/taichi-miya/srim-studio"


@dataclass
class RefEntry:
    source: Source
    uses: list[str] = field(default_factory=list)  # 「E_d: Si（SiO2）」など、何に使ったか


@dataclass
class References:
    entries: list[RefEntry]
    unresolved: list[tuple[str, str]]  # (何の値か, 出典の文字列)
    rule_sources: list[str]
    credit: str


def label_index(ed_records: list[EdRecord], param_records: list, sources: dict[str, Source]) -> dict[str, str]:
    """出典の文字列 → 出典 id。アプリが材料に書く文字列と同じ関数で作る。"""
    from srim_studio.core.materials import _source_label
    from srim_studio.core.params.recommend import cite_param
    idx: dict[str, str] = {}
    for r in ed_records:
        idx.setdefault(_source_label(r, sources), r.source_id)
        idx.setdefault(_source_label(replace(r, host_kind="element"), sources), r.source_id)
    for r in param_records:
        idx.setdefault(cite_param(r, sources), r.source_id)
    return idx


def _surname(authors: str) -> str:
    return authors.split(";")[0].split(",")[0].strip().lower()


def resolve(label: str, idx: dict[str, str], sources: dict[str, Source]) -> str | None:
    """表に無ければ「第一著者（& 第二著者）年」で探す（1 件に決まるときだけ）。
    微量元素に母相の値を流用した値（末尾「（母相 Fe の値を流用）」）は、母相の記録の出典に戻す。"""
    from srim_studio.core.ed.recommend import TRACE_LABEL_RE
    lab = re.sub(TRACE_LABEL_RE, "", (label or "").strip())
    if lab in idx:
        return idx[lab]
    m = re.match(r"^(.+?)(?: & .+?)? ((?:19|20)\d\d)\b", lab)
    if not m:
        return None
    who, year = m.group(1).strip().lower(), int(m.group(2))
    hits = [sid for sid, s in sources.items() if s.year == year and _surname(s.authors) == who]
    return hits[0] if len(hits) == 1 else None


def _used_labels(inp: TrimInput) -> list[tuple[str, str]]:
    """(何の値か, 出典の文字列)。手入力・出典なしは入れない（引用するものが無い）。"""
    out: list[tuple[str, str]] = []
    if inp.beam.mass_source:
        out.append((f"イオン質量: {inp.beam.symbol}", inp.beam.mass_source))
    for i, lay in enumerate(inp.layers, 1):
        name = lay.name or f"層 {i}"
        if lay.density_source:
            out.append((f"密度: {name}", lay.density_source))
        for a in lay.atoms:
            for what, src in (("E_d", a.ed_source), ("lattice", a.lattice_source), ("surface", a.surface_source)):
                if src and src.strip() not in MANUAL_LABELS:
                    out.append((f"{what}: {a.symbol}（{name}）", src.strip()))
    return out


def collect(inp: TrimInput, ed_records: list[EdRecord], param_records: list, sources: dict[str, Source],
            rule_sources: list[str] | None = None, credit: str | None = None) -> References:
    idx = label_index(ed_records, param_records, sources)
    by_id: dict[str, RefEntry] = {}
    srim = sources.get(SRIM_SOURCE_ID) or Source(
        SRIM_SOURCE_ID, "Ziegler, J. F.; Ziegler, M. D.; Biersack, J. P.", 2010,
        "SRIM - The stopping and range of ions in matter (2010)",
        "Nucl. Instrum. Methods Phys. Res. B 268 (2010) 1818-1823", "10.1016/j.nimb.2010.02.091")
    by_id[SRIM_SOURCE_ID] = RefEntry(srim, ["SRIM-2013 による計算"])
    unresolved: list[tuple[str, str]] = []
    from srim_studio.core.ed.recommend import TRACE_LABEL_RE
    for what, label in _used_labels(inp):
        sid = resolve(label, idx, sources)
        borrowed = re.search(TRACE_LABEL_RE, label.strip())
        if borrowed:   # 何に使ったかに「母相の値を流用」と書く（引用は母相の記録の出典）
            what += borrowed.group(0)
        if sid is None or sid not in sources:
            if (what, label) not in unresolved:
                unresolved.append((what, label))
            continue
        e = by_id.setdefault(sid, RefEntry(sources[sid]))
        if what not in e.uses:
            e.uses.append(what)
    rules = []
    for s in rule_sources or []:
        s = (s or "").strip()
        if s and s not in rules:
            rules.append(s)
    return References(list(by_id.values()), unresolved, rules, (credit or DEFAULT_SOFTWARE_CREDIT).strip())


def references_txt(refs: References) -> str:
    lines = ["引用文献（SRIM Studio が書き出した一覧。SRIM の論文と、計算に使った値の出典）", ""]
    for i, e in enumerate(refs.entries, 1):
        doi = doi_url(e.source.doi)
        lines.append(f"[{i}] {format_citation(e.source)}" + (f" {doi}" if doi else (f" {e.source.url}" if e.source.url else "")))
        if e.uses:
            lines.append("    使った値: " + "、".join(e.uses))
    if refs.unresolved:
        lines += ["", "出典を一覧から特定できなかった値（記録された出典の文字のまま）:"]
        lines += [f"- {what}: {label}" for what, label in refs.unresolved]
    if refs.rule_sources:
        lines += ["", "解析のきまりの根拠（入力された文字のまま）:"]
        lines += [f"- {s}" for s in refs.rule_sources]
    lines += ["", "ソフトウェア（Software credit）:", refs.credit, ""]
    return "\n".join(lines)


def _credit_bib(credit: str) -> str:
    m = re.search(r"https?://\S+", credit)
    url = m.group(0).rstrip(".,") if m else ""
    title = credit[: m.start()].strip().rstrip(",") if m else credit
    body = [f"  title = {{{title}}}", "  note = {URL to be confirmed at publication}"]
    if url:
        body.insert(1, f"  url = {{{url}}}")
    return "@software{srim_studio,\n" + ",\n".join(body) + "\n}"


def references_bib(refs: References) -> str:
    return "\n\n".join([bibtex(e.source) for e in refs.entries] + [_credit_bib(refs.credit)]) + "\n"


def methods_sentence(refs: References) -> str:
    """methods.txt の 2 段落目（論文用の 1 文とは分ける。画面とコピーは 1 段落目だけ）。"""
    n = len(refs.entries)
    refs_word = "reference" if n == 1 else "references"
    miss = (f" {len(refs.unresolved)} value source(s) could not be matched to the database and are listed verbatim."
            if refs.unresolved else "")
    return (f"References: SRIM [1] and the sources of the input values ({n} {refs_word}) are listed in references.txt "
            f"(BibTeX: references.bib).{miss}")


def write_references(job_dir: Path, inp: TrimInput, rule_sources: list[str] | None = None,
                     credit: str | None = None, db: tuple | None = None) -> References:
    """job_dir に references.txt と references.bib を書く。db は (ed_records, param_records, sources)。"""
    if db is None:
        try:
            db = default_db()
        except Exception:  # noqa: BLE001  データが読めなくても SRIM の論文と出典の文字だけは書く
            db = ([], [], {})
    ed_records, param_records, sources = db
    if credit is None:
        try:
            from srim_studio.core.config import load_config
            credit = load_config().software_credit
        except Exception:  # noqa: BLE001
            credit = DEFAULT_SOFTWARE_CREDIT
    refs = collect(inp, ed_records, param_records, sources, rule_sources, credit)
    job_dir = Path(job_dir)
    (job_dir / "references.txt").write_text(references_txt(refs), encoding="utf-8")
    (job_dir / "references.bib").write_text(references_bib(refs), encoding="utf-8")
    return refs


def default_db() -> tuple:
    """同梱の E_d・入力値・SRIM 使用例。"""
    from srim_studio.core.ed import load_db
    from srim_studio.core.ed.srim_usage import load_srim_usage, usage_ed_records
    from srim_studio.core.params import load_params
    ed, sources = load_db()
    for u in load_srim_usage():
        ed = ed + usage_ed_records(u)
    params, psrc = load_params()
    return ed, params, {**psrc, **sources}
