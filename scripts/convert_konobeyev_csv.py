"""Ed_Konobeyev2017_Table4.csv を E_d 記録の JSON に変換する。

使い方: python scripts/convert_konobeyev_csv.py <csv> <json>
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path


def convert(csv_path: Path) -> list[dict]:
    out = []
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            unc = row["uncertainty_eV"].strip()
            adopted = row["adopted_exp"].strip() == "A"
            out.append({
                "id": f"konobeyev2017-{row['element']}",
                "element": row["element"],
                "value_eV": float(row["Ed_eV"]),
                "uncertainty_eV": float(unc) if unc else None,
                "host_kind": "element",
                "host_formula": None,
                "method": "evaluated",
                "method_detail": "adopted from experiment" if adopted else "estimated from correlation",
                "orientation": "averaged",
                "temperature_K": None,
                "source_id": "konobeyev2017",
                "locator": "Table 4",
                "note": "",
                "added_by": "srim-studio",
                "added_on": "2026-12-10",
            })
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    records = convert(Path(argv[1]))
    Path(argv[2]).write_text(json.dumps(records, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(records)} records -> {argv[2]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
