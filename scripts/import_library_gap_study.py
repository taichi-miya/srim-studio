"""材料ライブラリの不足値の文献調査（01_設計/2026-12-11_材料ライブラリ不足値_調査_TM00_CS01.md §7）を DB とライブラリに入れる。
何度流しても同じ結果になる（id で置き換える）。

    python scripts/import_library_gap_study.py [--md <調査.md>] [--dry-run]
    python scripts/build_material_library.py     # そのあと docs/material_library.md を作り直す

- §7.1 E_d 21 件 → ed/data/literature2026_ed.json。§7.2 密度 21 件 → params/data/literature2026_density.json。
  §7.4 出典 25 件 → ed/data/sources.json。確度（A/B/C）・recommendable=false・温度（K）は調査のまま。
- §7.3 組成 5 件（ジルカロイ-2/-4・A533B・K3・K4）→ core/data/library.json。kind は nominal（wt%）のまま、
  origin で規格範囲の中央・公称（nominal）と分析値（analysed）を分ける。範囲と出典は note・notes に残す。
- h-BN 単層の値（Kotakoski 2010）は面外スパッタのしきいで、バルクの E_d ではない。参考に残すだけで、
  おすすめ度は手で D（grade_override）にする。
- 鋼の微量 N・ODS の O は、母相の E_d を流用する規則（core/ed/recommend.py、本人決定 2026-12-11）で選ぶ。
  調査に元素・汎用の N・O の行があっても、数値を写した行は入れずに飛ばす（規則と二重にしない。止めはしない）。
- 出典表に無い via_source_id（V-4Cr-4Ti の ASM 1979）は外す。経路は注記に書いてある。密度の element は null（params の決まり）。
- 密度の host がライブラリの組成と字面で合わない 2 件（ジルカロイ-4・W-1Re）は、ライブラリの density.host で指す。
- DOI の無い出典には、§7 に書いてある雑誌・COD 番号・arXiv 番号・規格番号を doc_id として足す。
- 組成の出典は library.json の composition.source_id（K3 は Yutani 2007 を Hsiung 2010 経由で via_source_id）。
注意: scripts/convert_literature_studies.py・convert_density_phase_study.py を流し直すとこの記録は消える。流したあとにこれをもう一度流す。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT))
from build_material_library import default_atomdata, fill_nominal, library_text  # noqa: E402
from srim_studio.core.elements import load_atomdata  # noqa: E402

DATA = ROOT / "srim_studio" / "core"
DEFAULT_MD = ROOT.parent / "01_設計" / "2026-12-11_材料ライブラリ不足値_調査_TM00_CS01.md"
ED_FILE = DATA / "ed" / "data" / "literature2026_ed.json"
DENSITY_FILE = DATA / "params" / "data" / "literature2026_density.json"
SOURCES = DATA / "ed" / "data" / "sources.json"
LIBRARY = DATA / "data" / "library.json"
ADDED_BY = "library gap study TM00_CS01"

HBN_ID = "lit.bn.N.kotakoski2010.monolayer-sputter"
HBN_PATCH = {"recommendable": False, "grade_override": "D",
             "grade_override_reason": "h-BN 単層の面外スパッタ（電子線ノックオン）のしきい値で、バルクのフレンケル対の E_d ではない。"
                                      "参考に残すだけで、既定値・おすすめには使わない"}

ORIGIN = {"zircaloy-2": "nominal", "zircaloy-4": "nominal", "a533b": "nominal", "k3-ods": "analysed",
          "k4-ods": "nominal"}
ORIGIN_JA = {"nominal": "規格・公称", "analysed": "分析値"}
DENSITY_NOTE = {
    "zircaloy-2": "密度は出典のある値が無い（ATI・IAEA 2022 とも記載なし。理想混合の 6.52 は目安で入れていない）。",
    "zircaloy-4": "密度は ATI のデータシートの 6.55（グレードの値）。",
    "a533b": "密度は出典のある値が無い（要入力。Moen の NRC 資料は未確認）。",
    "k3-ods": "密度は出典のある値が無い（Al を含むので理想混合も不可。要入力）。",
    "k4-ods": "密度は出典のある値が無い（Al を含むので理想混合も不可。要入力）。",
}
COMP_SOURCE = {"zircaloy-2": {"source_id": "ati_zr2015"}, "zircaloy-4": {"source_id": "ati_zr2015"},
               "a533b": {"source_id": "astm_a533_16"},
               "k3-ods": {"source_id": "yutani2007", "via_source_id": "hsiung2010", "via_locator": "§2"},
               "k4-ods": {"source_id": "kasada2007"}}
SOURCE_DOC_ID = {"vanvechten1977": "IOP Conf. Ser. 31 (1977) p. 441", "ray1980": "COD 1525155",
                 "bowman1972": "COD 2107332", "blumenthal1949": "COD 1510857", "lityagina1992": "COD 1540309",
                 "jin2024arxiv": "arXiv:2407.14456", "bui2023arxiv": "arXiv:2303.00497",
                 "astm_a533_16": "ASTM A533/A533M-16"}
DENSITY_HINT = {"zircaloy-4": {"host": "Zr98.37Sn1.116Fe0.3435Cr0.1757", "phase": "zircaloy-4"},
                "w-1re": {"host": "W99.01Re0.9874"}}


def blocks(md: Path) -> dict[str, list]:
    """§7 の各小節（7.1〜7.4）の ```json ブロック。"""
    text = md.read_text(encoding="utf-8")
    sec = text.split("## 7. data-ready", 1)[1].split("\n## ", 1)[0]
    out = {}
    for m in re.finditer(r"### (7\.\d)[^\n]*\n+```json\n(.*?)\n```", sec, re.S):
        out[m.group(1)] = json.loads(m.group(2))
    return out


def load(p: Path):
    raw = p.read_bytes().decode("utf-8")
    nl = "\r\n" if "\r\n" in raw else "\n"
    data = json.loads(raw)
    assert dump(data, nl) == raw, f"{p.name}: 書式が json.dumps(indent=1) と合わない"
    return data, nl


def dump(data, nl: str) -> str:
    return json.dumps(data, ensure_ascii=False, indent=1).replace("\n", nl) + nl


def upsert(rows: list[dict], new: list[dict]) -> tuple[int, int]:
    idx = {r["id"]: i for i, r in enumerate(rows)}
    added = replaced = 0
    for r in new:
        if r["id"] in idx:
            replaced += rows[idx[r["id"]]] != r
            rows[idx[r["id"]]] = r
        else:
            idx[r["id"]] = len(rows)
            rows.append(r)
            added += 1
    return added, replaced


def prepare_ed(ed: list[dict]) -> list[dict]:
    out = []
    for r in ed:
        r = dict(r)
        assert r["added_by"] == ADDED_BY and r["verification"] in ("A", "B", "C"), r["id"]
        assert r["recommendable"] is False, r["id"]
        if r["element"] in ("N", "O") and r["host_kind"] != "compound":
            print(f"入れない（微量の N・O は母相の値を流用する規則で選ぶ。本人決定 2026-12-11）: {r['id']}")
            continue
        if r["id"] == HBN_ID:
            r.update(HBN_PATCH)
        out.append(r)
    assert any(r["id"] == HBN_ID for r in out)
    return out


def prepare_sources(src: list[dict]) -> list[dict]:
    out = []
    for s in src:
        s = dict(s)
        if s.get("year") is None:
            s["year"] = 0  # 年の分からない資料（既存の書き方に合わせる）
        if s["id"] in SOURCE_DOC_ID and not s.get("doi"):
            s["doc_id"] = SOURCE_DOC_ID[s["id"]]
        out.append(s)
    return out


def library_entry(e: dict, comp: dict) -> None:
    c = dict(comp["composition"])
    origin = ORIGIN[e["id"]]
    src_note = comp["notes"]
    e["composition"] = {"kind": "nominal", "basis": c["basis"], "origin": origin, **COMP_SOURCE[e["id"]],
                        "values": c["values"], "text": c["text"], "note": f"{ORIGIN_JA[origin]}（wt%）。{src_note}",
                        "at_pct": c["at_pct"]}
    e["notes"] = f"組成は{ORIGIN_JA[origin]}（{c['text']}）。{src_note}{DENSITY_NOTE[e['id']]}"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", type=Path, default=DEFAULT_MD)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    b = blocks(a.md)
    ed, dens, comps, srcs = b["7.1"], b["7.2"], b["7.3"], b["7.4"]
    assert (len(ed), len(dens), len(comps), len(srcs)) == (21, 21, 5, 25), (len(ed), len(dens), len(comps), len(srcs))
    ed, srcs = prepare_ed(ed), prepare_sources(srcs)

    sources, s_nl = load(SOURCES)
    upsert(sources, srcs)
    known = {s["id"] for s in sources}
    doi_of = {}
    for s in sources:
        d = (s.get("doi") or "").lower()
        if d:
            assert d not in doi_of, f"同じ DOI の出典が 2 つ: {doi_of[d]} と {s['id']}"
            doi_of[d] = s["id"]

    for cs in COMP_SOURCE.values():
        assert {cs["source_id"], cs.get("via_source_id", cs["source_id"])} <= known, cs
    dens = [dict(r) for r in dens]
    for r in dens:
        assert r["added_by"] == ADDED_BY and r["verification"] in ("A", "B", "C"), r["id"]
        if r["param"] == "density":  # 密度は物質の値（host_formula）。element は使わない（params の決まり）
            r["element"] = None
        if r.get("via_source_id") and r["via_source_id"] not in known:
            print(f"出典表に無い via_source_id を外す: {r['id']} ← {r['via_source_id']}")
            r.pop("via_source_id")
            r.pop("via_locator", None)
    ed_rows, e_nl = load(ED_FILE)
    dens_rows, d_nl = load(DENSITY_FILE)
    ed_ids = {r["id"] for r in ed_rows} | {r["id"] for r in ed}
    for r in ed + dens:
        assert r["source_id"] in known, f"{r['id']}: 出典 {r['source_id']} が無い"
        assert not r.get("via_source_id") or r["via_source_id"] in known, r["id"]
    for r in ed:
        assert not r.get("same_data_as") or r["same_data_as"] in ed_ids, r["id"]
    ed_stat, d_stat = upsert(ed_rows, ed), upsert(dens_rows, dens)

    lib, l_nl = load_library()
    by_id = {e["id"]: e for e in lib["entries"]}
    for c in comps:
        library_entry(by_id[c["id"]], c)
    for i, hint in DENSITY_HINT.items():
        by_id[i]["density"] = hint
    if default_atomdata().exists():  # build_material_library.py と同じ原子量で at% を入れ直す（どちらを先に流しても同じ）
        fill_nominal(lib, {e.symbol: e.natural_weight for e in load_atomdata(default_atomdata()).values()})
    lib["about"] = lib["about"].replace(
        "nominal（名前で決まる公称組成。",
        "nominal（wt% で与える組成。origin は nominal＝名前・規格範囲の中央の公称、analysed＝論文の分析値。")

    print(f"E_d: 追加 {ed_stat[0]}・置き換え {ed_stat[1]}　密度: 追加 {d_stat[0]}・置き換え {d_stat[1]}　"
          f"出典 {len(srcs)} 件・組成 {len(comps)} 件")
    if a.dry_run:
        return 0
    for p, data, nl in ((SOURCES, sources, s_nl), (ED_FILE, ed_rows, e_nl), (DENSITY_FILE, dens_rows, d_nl)):
        p.write_bytes(dump(data, nl).encode("utf-8"))
    LIBRARY.write_bytes(library_text(lib).replace("\n", l_nl).encode("utf-8"))
    return 0


def load_library():
    raw = LIBRARY.read_bytes().decode("utf-8")
    return json.loads(raw), ("\r\n" if "\r\n" in raw else "\n")


if __name__ == "__main__":
    sys.exit(main())
