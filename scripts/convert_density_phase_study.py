"""密度の相別調査（2026-12-11_密度_相別調査_TM00_CS01.md）の data-ready 行を、引用つき密度の JSON に変換する（R36）。

    python scripts/convert_density_phase_study.py --md <相別調査.md> --fetch   # 出典の書誌を Crossref から取り scripts/data/phase_sources.json へ
    python scripts/convert_density_phase_study.py --md <相別調査.md> [--write]

--write なしは件数の報告だけ。--write で次を（再）生成する。何度実行しても同じ結果になる（--fetch の後はオフライン）。
  core/params/data/phase2026_density.json   密度記録（確度 C も入れる。C・F はおすすめにしない）
  core/ed/data/sources.json                  出典を追記（DOI が同じ出典は足さない）

方針
  * 1 行 1 記録。COD の番号は出典ではなく記録（locator）に書く（Wyckoff 1963 は 6 件、Peterson 1991 は 2 件で出典は 1 つ）。
  * DOI の無い論文は Crossref の書誌検索で巻・最初の頁・年が全部合うものだけ DOI と題を採る（合わなければ DOI なし）。
  * 方法: xray_calc（格子定数からの X 線密度）・derived（文献の数値から換算、おすすめ度 D）・measured→experiment・
    model→calculation・"-"（Ioffe の密度欄）→handbook。
  * 温度は条件の欄から読む（室温から 100 K 以上離れた値はおすすめ度 D）。β 石英は温度が未確認でも高温相なので手で D。
  * 入れない行: check_only（ALD HfO2 の δ）と、絶対値の無い行（熱酸化膜「+3%」）。316L は組成の出典が無いので、
    化学式の代わりに名前 "316L" で入れる（化学式の材料とは突き合わない）。
  * 標準の相（default_phase）: 既にある標準の相と同じ相の行と、新しい物質の常温安定相（ルチル・単斜 HfO2・h-BN・β-Ga2O3）。
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))
import migrate_grades as G  # noqa: E402

from srim_studio.core.locator_alias import english_locator  # noqa: E402

OUT = ROOT / "srim_studio/core/params/data/phase2026_density.json"
SOURCES_JSON = ROOT / "srim_studio/core/ed/data/sources.json"
FETCHED = HERE / "data" / "phase_sources.json"
ADDED_BY = "density phase study TM00_CS01"
ADDED_ON = "2026-12-11"
KEYS = ["param", "host", "phase_ja", "phase_en", "conditions", "value", "unit", "unc", "method", "source",
        "locator", "conf", "note"]
METHOD = {"xray_calc": "xray_calc", "measured": "experiment", "measured?": "experiment", "handbook": "handbook",
          "spec": "spec", "derived": "derived", "model": "calculation", "-": "handbook"}
HOST = {"YSZ": None, "316L": "316L"}  # YSZ は相の欄の mol% から
YSZ = {"3": "Zr0.97Y0.06O2.03", "4": "Zr0.96Y0.08O2.04", "5": "Zr0.95Y0.1O2.05"}  # (ZrO2)1-x(Y2O3)x
# 標準の相（既存の default_phase と同じ相、と新しい物質の常温安定相）
DEFAULT_PHASE = {"SiO2": "alpha-quartz", "Al2O3": "corundum", "ZrO2": "monoclinic", "UO2": "fluorite", "SiC": "3C",
                 "Fe": "alpha-Fe (bcc)", "W": "alpha-W (bcc)", "V": "bcc", "Cr": "bcc", "Zr": "alpha-Zr (hcp)",
                 "Si": "crystalline", "Ti": "alpha-Ti (hcp)", "TiO2": "rutile", "HfO2": "monoclinic", "BN": "hexagonal",
                 "Ga2O3": "beta-Ga2O3"}
PHASE = {  # phase_en → 相の鍵（migrate_grades.PHASE_BY_EN と同じ書き方）
    "beta-quartz": "beta-quartz", "alpha-cristobalite": "alpha-cristobalite", "beta-cristobalite": "beta-cristobalite",
    "low tridymite (mc)": "tridymite", "high tridymite (hp)": "high tridymite", "coesite": "coesite",
    "stishovite": "stishovite", "moganite": "moganite", "alpha-alumina (corundum)": "corundum",
    "alpha-alumina": "corundum", "sapphire single crystal": "corundum", "gamma-alumina (boehmite-derived)": "gamma-alumina",
    "theta-alumina": "theta-alumina", "kappa-alumina": "kappa-alumina", "kappa-alumina (cvd coating)": "kappa-alumina",
    "monoclinic zirconia": "monoclinic", "tetragonal zirconia (pure, nanocrystalline)": "tetragonal",
    "cubic zirconia (pure, metastable)": "cubic", "monoclinic hafnia": "monoclinic",
    "orthorhombic-i hafnia (hp quenched)": "orthorhombic-I", "3c-sic": "3C", "4h-sic": "4H",
    "6h-sic (moissanite single crystal)": "6H", "amorphous sic (ion-amorphized 6h, 295 k)": "amorphous",
    "diamond": "diamond", "lonsdaleite": "lonsdaleite", "crystalline silicon": "crystalline",
    "amorphous silicon (ion-implanted)": "amorphous", "alpha-iron (bcc)": "alpha-Fe (bcc)",
    "gamma-iron (fcc)": "gamma-Fe (fcc)", "austenitic stainless 316/316l": "316L", "alpha-tungsten (bcc)": "alpha-W (bcc)",
    "beta-tungsten (a15)": "beta-W (A15)", "beta-tungsten film (a15)": "beta-W (A15) film", "chromium (bcc)": "bcc",
    "vanadium (bcc)": "bcc", "alpha-zirconium (hcp)": "alpha-Zr (hcp)", "beta-zirconium (bcc)": "beta-Zr (bcc)",
    "alpha-titanium (hcp)": "alpha-Ti (hcp)", "beta-titanium (bcc)": "beta-Ti (bcc)",
    "yttria (c-type bixbyite)": "cubic (C-type)", "rutile": "rutile", "anatase": "anatase", "brookite": "brookite",
    "spinel": "spinel", "spinel (synthetic)": "spinel", "beta-ga2o3": "beta-Ga2O3",
    "alpha-ga2o3 (corundum-type)": "alpha-Ga2O3", "gan (wurtzite, bulk)": "wurtzite", "aln (wurtzite)": "wurtzite",
    "tin (osbornite)": "rock salt", "alpha-si3n4": "alpha-Si3N4", "alpha-si3n4 (nierite, synthetic)": "alpha-Si3N4",
    "beta-si3n4": "beta-Si3N4", "h-bn": "hexagonal", "c-bn": "cubic", "boron carbide (b12c3)": "B4C",
    "uo2 (fluorite)": "fluorite", **{f"{n} mol% y2o3 {ph}": ph for n in "345" for ph in ("tetragonal", "cubic")}, "tho2 (thorianite)": "fluorite", "ceria": "fluorite",
}
OVERRIDE = {"beta-quartz": "D"}   # 理由の文は ja/litdata.json の litdata.reason.<記録の id>
SAME_DATA = {("ZrO2", "monoclinic", 5.81): "density.ZrO2.monoclinic.xray"}  # 調査「前々回5.81と同じセル」

# 出典の欄（正規表現）→ 出典。著者は調査の本文の表記（姓だけ。DOI が見つかれば Crossref の著者を使う）。doi のあるものは Crossref、cite は Crossref の書誌検索、manual は手書き
REFS: list[tuple[str, dict]] = [
    (r"Handbook of Mineralogy", {"id": "hom2001"}),
    (r"HoM \"Anatase\"", {"id": "hom2001"}),  # 格子は Howard 1991 のもの。値は HoM の Cell Data から計算
    (r"Am\.Mineral\.76\(1991\)1455", {"cite": ("Peterson; Lager; Hitterman", 1991, "Am. Mineral.", "76", "1455")}),
    (r"Am\.Mineral\.79\(1994\)9", {"cite": ("Downs; Palmer", 1994, "Am. Mineral.", "79", "9")}),
    (r"Am\.Mineral\.84\(1999\)299", {"cite": ("Redfern et al.", 1999, "Am. Mineral.", "84", "299")}),
    (r"Am\.Mineral\.86\(2001\)1358", {"cite": ("Heaney; Post", 2001, "Am. Mineral.", "86", "1358")}),
    (r"Eur\.J\.Solid State", {"cite": ("Husson; Repelin", 1996, "Eur. J. Solid State Inorg. Chem.", "33", "1223")}),
    (r"Int\.J\.Inorg\.Mater", {"cite": ("Bouvier et al.", 2001, "Int. J. Inorg. Mater.", "3", "647")}),
    (r"J\.Am\.Ceram\.Soc\.54", {"cite": ("Katz", 1971, "J. Am. Ceram. Soc.", "54", "531")}),
    (r"J\.Am\.Chem\.Soc\.65", {"cite": ("Clark; Hoard", 1943, "J. Am. Chem. Soc.", "65", "2115")}),
    (r"J\.Chem\.Phys\.46", {"cite": ("Marezio; Remeika", 1967, "J. Chem. Phys.", "46", "1862")}),
    (r"J\.Metals 5", {"cite": ("Levinger", 1953, "J. Met.", "5", "195")}),
    (r"Jiang et al\. J\.Appl\.Phys\.95", {"cite": ("Jiang; Wang; Weber; Engelhard; Saraf", 2004, "J. Appl. Phys.", "95", "4687")}),
    (r"Leszczynski", {"cite": ("Leszczynski et al.", 1994, "J. Appl. Phys.", "76", "4909")}),
    (r"Mineral\.J\.13", {"cite": ("Sugiyama; Endo; Koto", 1987, "Mineral. J.", "13", "455")}),
    (r"Yogyo-Kyokai-Shi", {"cite": ("Suyama; Horiuchi; Kume", 1987, "Yogyo-Kyokai-Shi", "95", "567")}),
    (r"Z\.Kristallogr\.138", {"cite": ("Peacor", 1973, "Z. Kristallogr.", "138", "274")}),
    (r"Z\.Kristallogr\.177", {"cite": ("Kihara; Matsumoto; Imamura", 1986, "Z. Kristallogr.", "177", "27")}),
    (r"Z\.Kristallogr\.216", {"cite": ("Smrčok et al.", 2001, "Z. Kristallogr.", "216", "409")}),
    (r"Wyckoff", {"manual": {"id": "wyckoff1963", "authors": "Wyckoff", "year": 1963,
                             "title": "Crystal Structures, Vol. 1, 2nd ed.", "journal": "Interscience Publishers, New York (1963)",
                             "doi": "", "doc_id": "Wyckoff, Crystal Structures Vol. 1 (2nd ed., 1963)"}}),
    (r"Ioffe NSM", {"manual": {"id": "ioffe_sic", "authors": "Ioffe Institute", "year": 2026,
                               "title": "SiC - Silicon Carbide: Basic Parameters",
                               "journal": "Ioffe Institute, New Semiconductor Materials (NSM) archive (web page, accessed 2026-12; publication year not stated)",
                               "doi": "", "doc_id": "Ioffe NSM SiC basic"}}),
    (r"ORNL/TM-2009/025", {"manual": {"id": "burchell2009ornl", "authors": "Burchell; Nunn; Strizak; Williams",
                                      "year": 2009, "title": "AGC-1 Sister Specimen Testing Data Report",
                                      "journal": "Oak Ridge National Laboratory report ORNL/TM-2009/025 (2009)", "doi": "",
                                      "doc_id": "ORNL/TM-2009/025"}}),
    (r"SPI Supplies", {"manual": {"id": "spi_glassycarbon", "authors": "SPI Supplies", "year": 2026,
                                  "title": "Glassy (Vitreous) Carbon (table of HTW Sigradur grades)",
                                  "journal": "SPI Supplies product information (accessed 2026-12; publication year not stated)",
                                  "doi": "", "doc_id": "SPI Supplies Glassy Carbon info"}}),
    (r"Upmet", {"manual": {"id": "upmet_316l", "authors": "Upmet", "year": 2026, "title": "316/316L (data sheet)",
                           "journal": "Upmet data sheet (accessed 2026-12; publication year not stated)", "doi": "",
                           "doc_id": "Upmet 316/316L datasheet"}}),
    (r"Rolled Alloys", {"manual": {"id": "rolledalloys_316l", "authors": "Rolled Alloys", "year": 2026,
                                   "title": "316/316L (data sheet)",
                                   "journal": "Rolled Alloys data sheet (accessed 2026-12; publication year not stated)", "doi": "",
                                   "doc_id": "Rolled Alloys 316/316L datasheet"}}),
]
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s;]+")


def _doi(src: str) -> str:
    d = DOI_RE.search(src).group(0)
    while d.endswith(")") and d.count(")") > d.count("("):
        d = d[:-1]
    return d


def parse_rows(text: str) -> list[dict]:
    rows = [ln for ln in text.splitlines() if ln.startswith(("density |", "check_only |"))]
    return [dict(zip(KEYS, ([p.strip() for p in ln.split("|")] + [""] * 13)[:13])) for ln in rows]


def ref_of(src: str) -> dict:
    if 'HoM "' in src:  # アナターゼ: 格子は Howard 1991 だが、値は原文で読んだ HoM の Cell Data から計算（確度 A）
        return {"id": "hom2001"}
    if src.startswith("doi:") or src.startswith("search snippet"):
        return {"doi": _doi(src)}
    for pat, ref in REFS:
        if re.search(pat, src):
            return ref
    raise ValueError(f"出典が分からない: {src}")


def ref_key(ref: dict) -> str:
    if "doi" in ref:
        return "doi:" + ref["doi"].lower()
    if "cite" in ref:
        a, y, j, v, p = ref["cite"]
        return f"cite:{j} {v} ({y}) {p}"
    return "id:" + (ref.get("id") or ref["manual"]["id"])


# ---- Crossref ---------------------------------------------------------------------------------
def _get(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "srim-studio-literature-script"})
    return json.loads(urllib.request.urlopen(req, timeout=30).read())["message"]


def lookup_cite(cite: tuple) -> str | None:
    """巻・最初の頁・年が全部合う DOI だけ返す。"""
    authors, year, journal, vol, page = cite
    q = urllib.parse.urlencode({"query.bibliographic": f"{authors.split(',')[0]} {journal} {vol} {page} {year}",
                                "filter": f"from-pub-date:{year},until-pub-date:{year}", "rows": "10"})
    for it in _get("https://api.crossref.org/works?" + q).get("items", []):
        first = (it.get("page") or "").split("-")[0]
        y = (it.get("issued") or {}).get("date-parts", [[0]])[0][0]
        if it.get("volume") == vol and first == page and y == year:
            return it["DOI"]
    return None


def fetch(rows: list[dict]) -> None:
    import fetch_literature_sources as F
    existing = json.loads(SOURCES_JSON.read_text(encoding="utf-8"))
    by_doi = {s["doi"].lower(): s["id"] for s in existing if s.get("doi")}
    used = {s["id"] for s in existing}
    out: dict[str, dict] = {}
    for r in rows:
        if r["param"] != "density" or not re.fullmatch(r"[\d.]+", r["value"]):
            continue  # 入れない行（check_only・絶対値なし）の出典は取らない
        ref = ref_of(r["source"])
        k = ref_key(ref)
        if k in out or "id" in ref:
            continue
        if "manual" in ref:
            out[k] = {"citations": None, "citations_date": None, **ref["manual"]}
            used.add(ref["manual"]["id"])
            continue
        doi = ref.get("doi") or lookup_cite(ref["cite"])
        if doi and doi.lower() in by_doi:
            out[k] = {"existing": by_doi[doi.lower()]}
        elif doi:
            try:
                out[k] = F.entry(doi, used)
            except Exception as e:  # Crossref に無い DOI は、手で書く（MANUAL_DOI）
                raise SystemExit(f"Crossref で引けない DOI {doi} ({k}): {e}")
        else:
            a, y, j, v, p = ref["cite"]
            sid = F.ascii_surname(re.split(r"[,; ]", a)[0]) + str(y)
            while sid in used:
                sid += "b"
            used.add(sid)
            out[k] = {"id": sid, "authors": a, "year": y, "title": "", "journal": f"{j} {v} ({y}) {p}", "doi": "",
                      "doc_id": f"{j} {v} ({y}) {p}", "citations": None, "citations_date": None}
        print(k, "->", out[k].get("id") or out[k].get("existing"), out[k].get("doi", ""))
    FETCHED.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(len(out), "->", FETCHED)


# ---- 変換 ---------------------------------------------------------------------------------------
def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def _unc(s: str, value: float) -> tuple[float | None, str]:
    s = s.strip()
    if s in ("", "-"):
        return None, ""
    m = re.fullmatch(r"(?:\+-|±)?([\d.]+)(%)?(?: \(SD\))?", s)
    if m:
        u = float(m.group(1))
        return (round(value * u / 100, 5) if m.group(2) else u), ("standard deviation" if "SD" in s else "")
    return None, f"range {s}"


def _host(r: dict) -> str:
    if r["host"] == "YSZ":
        return YSZ[r["phase_en"][0]]
    return HOST.get(r["host"], r["host"])


def convert(rows: list[dict], src_of: dict[str, str]) -> tuple[list[dict], dict[str, list[str]]]:
    out, skipped = [], {"check_only": [], "no absolute value": []}
    used: dict[str, int] = {}
    for r in rows:
        label = f"{r['host']} {r['phase_en']} {r['value']}"
        if r["param"] == "check_only":
            skipped["check_only"].append(label)
            continue
        try:
            value = float(r["value"])
        except ValueError:
            skipped["no absolute value"].append(label)
            continue
        host = _host(r)
        phase = PHASE.get(r["phase_en"].lower(), r["phase_en"])  # 製品（原子炉黒鉛・ガラス状炭素）は名前がそのまま相
        conf = r["conf"].strip()[0]
        sid = src_of[ref_key(ref_of(r["source"]))]
        cod = re.search(r"COD (\d+)", r["source"])
        locator = r["locator"] if r["locator"] not in ("-", "") else "value"
        if sid == "hom2001":
            mineral = re.search(r'"([^"]+)"', r["source"]).group(1)
            locator = f"{mineral}, {locator}"
        if cod:
            locator += f" (COD {cod.group(1)})"
        if "via NIST" in r["source"]:
            locator += " (via NIST Ceramics Data Portal Z00623)"
        if sid == "ioffe_sic":
            locator += f" (attributed to {re.search(r'[(](.+)[)]', r['source']).group(1)})"
        unc, unc_note = _unc(r["unc"], value)
        notes = [f"[{conf}]"]
        if host in DEFAULT_PHASE and DEFAULT_PHASE[host] == phase:
            notes.insert(0, "default_phase")
        if unc_note:
            notes.append(unc_note)
        if r["note"]:
            notes.append(r["note"])
        if r["source"].startswith("search snippet"):
            notes.append("value from a search snippet; lattice parameter not checked in the original")
        if r["host"] == "316L":
            notes.append("組成の出典が無いので化学式の代わりに名前で登録（化学式の材料とは突き合わない）")
        base = f"density.{_slug(host)[:20]}.{_slug(phase)[:24]}.{sid}"
        used[base] = used.get(base, 0) + 1
        rid = base if used[base] == 1 else f"{base}.{used[base]}"
        rec = {"id": rid, "param": "density", "element": None, "host_formula": host, "phase_ja": r["phase_ja"],
               "phase_en": r["phase_en"], "conditions": r["conditions"], "value": value, "unit": "g/cm3",
               "uncertainty": unc, "method": METHOD[r["method"]], "source_id": sid, "locator": english_locator(locator),
               "note": "; ".join(notes), "added_by": ADDED_BY, "added_on": ADDED_ON, "verification": conf,
               "phase": phase, "temperature_K": G.temperature_from(r["conditions"])}
        if phase in OVERRIDE:
            rec["grade_override"], rec["grade_override_reason"] = OVERRIDE[phase], f"litdata.reason.{rid}"
        same = SAME_DATA.get((host, phase, round(value, 3)))
        if same:
            rec["same_data_as"] = same
        out.append(G.annotate_density(rec))
    return out, skipped


def _clean(s: dict) -> dict:
    """Crossref の題の HTML（&lt;sub&gt; など）・改行・脚注の * を落とす。"""
    if s.get("title"):
        t = re.sub(r"<[^>]+>", "", html.unescape(html.unescape(s["title"])))
        s = {**s, "title": re.sub(r"\s+", " ", t).strip().rstrip("*").strip()}
    return s


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", required=True)
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    rows = parse_rows(Path(a.md).read_text(encoding="utf-8"))
    assert len(rows) == 83, len(rows)
    if a.fetch:
        fetch(rows)
        return 0
    fetched = {k: _clean(v) for k, v in json.loads(FETCHED.read_text(encoding="utf-8")).items()}
    existing = json.loads(SOURCES_JSON.read_text(encoding="utf-8"))
    have = {s["id"] for s in existing}
    by_doi = {s["doi"].lower(): s["id"] for s in existing if s.get("doi")}
    src_of: dict[str, str] = {}
    new_sources = []
    for k, s in fetched.items():
        if "existing" in s:
            src_of[k] = s["existing"]
        elif s.get("doi") and s["doi"].lower() in by_doi:
            src_of[k] = by_doi[s["doi"].lower()]
        else:
            src_of[k] = s["id"]
            if s["id"] not in have:
                new_sources.append(s)
    for pat, ref in REFS:
        if "id" in ref:
            src_of[ref_key(ref)] = ref["id"]
    recs, skipped = convert(rows, src_of)
    used = {r["source_id"] for r in recs}
    new_sources = [s for s in new_sources if s["id"] in used]
    print(f"rows {len(rows)} -> entered {len(recs)}; skipped " + ", ".join(f"{k}={len(v)}" for k, v in skipped.items()))
    for k, v in skipped.items():
        for x in v:
            print(f"  skip [{k}] {x}")
    print(f"new sources {len(new_sources)}")
    if a.write:
        OUT.write_text(json.dumps(recs, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        SOURCES_JSON.write_text(json.dumps(existing + new_sources, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
