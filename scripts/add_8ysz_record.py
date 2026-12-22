"""8YSZ の密度の出典（Ingel & Lewis 1986）と密度レコードを文献データに足す（一度だけ実行）。"""
import json
from pathlib import Path

root = Path(__file__).resolve().parent.parent / "srim_studio" / "core"
sp = root / "ed" / "data" / "sources.json"
srcs = json.loads(sp.read_text(encoding="utf-8"))
if not any(s["id"] == "ingel1986" for s in srcs):
    srcs.append({"id": "ingel1986", "authors": "Ingel, R. P.; Lewis, D., III", "year": 1986,
                 "title": "Lattice Parameters and Density for Y2O3-Stabilized ZrO2",
                 "journal": "J. Am. Ceram. Soc. 69, 325-332", "doi": "10.1111/j.1151-2916.1986.tb04741.x",
                 "citations": None, "citations_date": None})
    sp.write_text(json.dumps(srcs, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
dp = root / "params" / "data" / "density.json"
recs = json.loads(dp.read_text(encoding="utf-8"))
rid = "density.8YSZ.ingel"
if not any(r["id"] == rid for r in recs):
    recs.append({"id": rid, "param": "density", "element": None, "host_formula": "O65.82Zr29.11Y5.06",
                 "phase_ja": "8 mol% Y2O3 安定化ジルコニア（8YSZ、立方晶）",
                 "phase_en": "8 mol% Y2O3-stabilized zirconia (8YSZ, cubic)",
                 "conditions": "litdata.cond.theoretical_8ysz",   # 文は ja/litdata.json（理論密度（格子定数モデル）…）
                 "value": 5.97, "unit": "g/cm3", "uncertainty": None, "method": "calculation",
                 "source_id": "ingel1986",
                 "locator": "(Ghazanfari et al., OSTI 1533618 が引用した値; 原表は未確認)",
                 "note": "default_phase; 文献の幅 5.90-5.99。信頼度 B（引用経由）",
                 "added_by": "literature study TM00_CS01", "added_on": "2026-12-11"})
    dp.write_text(json.dumps(recs, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
