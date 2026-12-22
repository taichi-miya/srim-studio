"""材料ライブラリ（core/data/library.json）の公称組成の at% を入れ直し、docs/material_library.md を作り直す。

    python scripts/build_material_library.py [--atomdata <SRIM の Data/ATOMDATA>] [--check]

  * nominal（名前で決まる公称組成、wt%）の at_pct を ATOMDATA の天然原子量で計算して書く（何度実行しても同じ結果）。
  * ライブラリを同梱データだけで解決し（利用者の引用数キャッシュは重ねない・E_d の優先は Config の既定）、
    どの材料が出典つきの値で埋まり、どれが「要入力」かの一覧を docs/material_library.md に書く。
  * --check は書かずに、ファイルが最新かどうかだけ調べる（違えば終了コード 1）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from srim_studio import i18n  # noqa: E402
from srim_studio.core.ed.recommend import TRACE_MAX_AT_PCT  # noqa: E402
from srim_studio.core.elements import load_atomdata  # noqa: E402
from srim_studio.core.library import (LIBRARY_PATH, NEEDS_INPUT_LABEL, LibraryContext, load_library,  # noqa: E402
                                      resolve_all, wt_to_at_pct)

DOC = ROOT / "docs" / "material_library.md"
TIER_JA = {"srim_usage": "SRIM 使用例", "material": "この物質", "family": "同じ族の物質", "element": "元素の値", "trace_host": "母相の値を流用",
           "none": NEEDS_INPUT_LABEL}


def default_atomdata() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "SRIMStudio" / "SRIM-2013" / "Data" / "ATOMDATA"


def library_text(data: dict) -> str:
    """見出しは字下げ、材料は 1 件 1 行（差分が読みやすいように）。"""
    head = {k: v for k, v in data.items() if k != "entries"}
    body = json.dumps(head, ensure_ascii=False, indent=1)[:-2]
    lines = [json.dumps(e, ensure_ascii=False) for e in data["entries"]]
    return body + ',\n "entries": [\n  ' + ",\n  ".join(lines) + "\n ]\n}\n"


def fill_nominal(data: dict, weights: dict[str, float]) -> None:
    for e in data["entries"]:
        c = e["composition"]
        if c.get("kind") == "nominal" and c.get("basis") == "wt":
            c["at_pct"] = {k: round(v, 5) for k, v in wt_to_at_pct(c["values"], weights).items()}


def _ed_cell(r: dict) -> str:
    out = []
    for a in r["atoms"]:
        ed = a["ed"]
        if ed["status"] == "ok":
            out.append(f"{a['symbol']} {ed['value']:g}（{ed['grade']}・{TIER_JA[ed['tier']]}）")
        else:
            out.append(f"{a['symbol']} **{NEEDS_INPUT_LABEL}**")
    return "、".join(out) or "—"


def _density_cell(d: dict) -> str:
    if d["status"] != "ok":
        return f"**{NEEDS_INPUT_LABEL}**（{d['reason']}）"
    t = f"{d['temperature_K']:g} K" if d.get("temperature_K") else "温度の記載なし"
    g = f"・{d['grade']}" if d.get("grade") else ""
    return f"{d['value']:g}（{d['source']}{g}・{t}）"


def doc_text(cats, resolved: list[dict], policy: str) -> str:
    n = len(resolved)
    done = [r for r in resolved if r["status"] == "complete"]
    todo = [r for r in resolved if r["status"] != "complete"]
    tiers = Counter(a["ed"]["tier"] for r in resolved for a in r["atoms"])
    L = ["# 材料ライブラリ（R39）", "",
         "SRIM Studio に同梱する既製の材料の一覧。`scripts/build_material_library.py` が同梱の文献データから作る（手で直さない）。",
         "", "## きまり", "",
         "- `srim_studio/core/data/library.json` には **組成と、密度を選ぶ手がかり（相・物質名）だけ** を書く。密度・E_d・結合エネルギーの数値は書かない。",
         "- 値は開くたびに文献データ（`core/ed/data`・`core/params/data`・`srim_usage.json`）から、ふだんのおすすめと同じ道筋で引く。"
         "E_d は組成の合う SRIM 使用例が先、無ければ E_d の優先（この表は既定の `" + policy + "`）で選ぶ。データを直せばライブラリの値も変わる。",
         "- 密度は、相の指定があればその相の値（おすすめ度 S〜C）、無ければ組成の合う SRIM 使用例の密度、無ければ密度のおすすめ。",
         f"- 出典のある値が無いものは作らずに「{NEEDS_INPUT_LABEL}」とする（ATOMDATA の密度や SRIM の既定 E_d 25 eV では埋めない）。",
         "- 「埋まっている」＝組成・密度・全元素の E_d に出典がある。lattice・surface（結合エネルギー）は数えない"
         "（記録が無ければ SRIM の既定値・ATOMDATA を使う）。",
         "- 組成は、化学式・密度の記録の組成・SRIM 使用例の組成・wt% で与える組成（nominal）の 4 通りだけ。"
         "nominal は origin で、名前・規格範囲の中央の公称（V-4Cr-4Ti・ジルカロイ・A533B・K4）と論文の分析値（K3）を分ける。"
         "規格の範囲を覚えで書くことはしない（範囲の中央は出典つきの文献調査から。範囲は notes に残す）。",
         "- 水（H2O）・気体は入れていない（文献データに E_d・密度が無い）。",
         f"- 合金の微量元素（{TRACE_MAX_AT_PCT:g} at% 以下）で E_d の記録が無いもの（鋼の N・ODS 鋼の Y2O3 分の O など）は、"
         "母相（いちばん多い元素）のおすすめの値を流用する（「微量元素は母相の値を流用」）。"
         "数値は写さず、選ぶたびに母相の記録から作る。おすすめ度は C まで、出典は母相の記録のもの。主成分・化合物には使わない。", "",
         "## 数", "",
         f"- 全 {n} 件：埋まっている {len(done)} 件・要入力のあるもの {len(todo)} 件",
         "- E_d の出どころ（元素の数）: " + "、".join(f"{TIER_JA[k]} {v}" for k, v in sorted(tiers.items(), key=lambda t: -t[1])),
         "- 「同じ族の物質」は、この物質の値が無いので別の酸化物・炭化物などの値を借りたもの。次に調べる候補。", ""]
    causes = Counter()
    for r in todo:
        for m in r["missing"]:
            causes[m] += 1
    L += ["## 不足の種類ごと", "", "| 不足 | 件数 | 主な理由 |", "|---|---|---|"]
    why = {"E_d（N）": "N の E_d は化合物（GaN・AlN・ZrN・h-BN 単層）の候補専用の記録だけで、おすすめにしていない。"
                       f"合金の微量（{TRACE_MAX_AT_PCT:g} at% 以下）の N は母相の値を流用するので、ここに残るのは化合物の N か多めの N",
           "E_d（O）": f"O の E_d は酸化物の記録だけ。合金の微量（{TRACE_MAX_AT_PCT:g} at% 以下）の O は母相の値を流用するので、"
                       "ここに残るのは O がしきいより多い合金",
           "E_d（H）": "H の E_d は ZrH2 の計算値（候補専用）だけで、おすすめにしていない", "E_d（F）": "F の E_d の記録が無い",
           "密度": "その物質（相）の密度の記録が無い、または試料ごとに違う", "組成": "組成が文献データに無い（規格・試料の分析値を入れる）"}
    for k, v in sorted(causes.items(), key=lambda t: -t[1]):
        L.append(f"| {k} | {v} | {why.get(k, '')} |")
    only_no = [r["name"] for r in todo if all(m in ("E_d（N）", "E_d（O）") for m in r["missing"])]
    L += ["", f"N・O の元素の E_d だけが足りないもの（{len(only_no)} 件）: " + "、".join(only_no), ""]
    by_cat = {c.id: [r for r in resolved if r["category"] == c.id] for c in cats}
    L += ["## 分類ごとの一覧", ""]
    for c in cats:
        rows = by_cat[c.id]
        if not rows:
            continue
        L += [f"### {c.label_ja}（{len(rows)} 件）", "",
              "| 状態 | 名前 | 組成 | 密度 g/cm³（出典・おすすめ度・温度） | E_d eV（おすすめ度・出どころ） |",
              "|---|---|---|---|---|"]
        for r in rows:
            mark = "✓" if r["status"] == "complete" else NEEDS_INPUT_LABEL
            comp = r["composition"]
            ctext = (f"{comp['formula']}（{comp['source']}）" if comp["status"] == "ok"
                     else f"**{NEEDS_INPUT_LABEL}**（{comp.get('note') or '組成が文献データに無い'}）")
            L.append(f"| {mark} | {r['name']} | {ctext} | {_density_cell(r['density'])} | {_ed_cell(r)} |")
        L.append("")
    L += ["## 次に調べるもの（要入力）", "", "| 名前 | 要入力 | メモ |", "|---|---|---|"]
    for r in todo:
        L.append(f"| {r['name']} | {'・'.join(r['missing'])} | {r['notes'] or r['composition'].get('note', '')} |")
    fam = [(r["name"], a["symbol"]) for r in resolved for a in r["atoms"] if a["ed"]["tier"] == "family"]
    if fam:
        L += ["", "## E_d を同じ族の物質から借りているもの", "",
              "、".join(f"{name} の {sym}" for name, sym in fam)]
    trace = [(r["name"], a["symbol"], a["at_pct"], a["ed"]["borrowed_from"]) for r in resolved for a in r["atoms"]
             if a["ed"]["tier"] == "trace_host"]
    if trace:
        L += ["", "## 微量元素に母相の E_d を流用しているもの", "",
              "微量元素は母相の値を流用。値は表を作るときに母相の記録から引いたもの"
              "（おすすめ度は C まで）。その元素の文献値が入れば、そちらが先に選ばれる。", "",
              "| 名前 | 元素 | at% | 流用元（母相の記録） |", "|---|---|---|---|"]
        L += [f"| {name} | {sym} | {at:.3g} | {rid} |" for name, sym, at, rid in trace]
    return "\n".join(L) + "\n"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    i18n.set_language("ja")      # docs/material_library.md は日本語の表。表示の文は ja/libdata.json から（library.json には書かない）
    ap = argparse.ArgumentParser()
    ap.add_argument("--atomdata", default=str(default_atomdata()))
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    data = json.loads(LIBRARY_PATH.read_text(encoding="utf-8"))
    if Path(a.atomdata).exists():
        fill_nominal(data, {e.symbol: e.natural_weight for e in load_atomdata(Path(a.atomdata)).values()})
    else:
        print(f"ATOMDATA が無いので公称組成の at% はそのまま: {a.atomdata}")
    lib = library_text(data)
    stale = []
    if LIBRARY_PATH.read_text(encoding="utf-8") != lib:
        stale.append(LIBRARY_PATH)
        if not a.check:
            LIBRARY_PATH.write_text(lib, encoding="utf-8")
    ctx = LibraryContext.bundled(cache_path=ROOT / "scripts" / "data" / "_no_user_cache.json")
    cats, entries = load_library()
    resolved = resolve_all(entries, ctx, cats)
    doc = doc_text(cats, resolved, ctx.policy)
    if not DOC.exists() or DOC.read_text(encoding="utf-8") != doc:
        stale.append(DOC)
        if not a.check:
            DOC.write_text(doc, encoding="utf-8")
    done = sum(r["status"] == "complete" for r in resolved)
    print(f"{len(resolved)} 件：埋まっている {done}・要入力 {len(resolved) - done}")
    for p in stale:
        print(("古い: " if a.check else "書いた: ") + str(p.relative_to(ROOT)))
    return 1 if (a.check and stale) else 0


if __name__ == "__main__":
    sys.exit(main())
