"""srim_studio/core/data/presets.json の同梱プリセットの値を、材料ライブラリ（R39）の解決結果に合わせる。

ライブラリと同じ道筋（core/library.resolve_entry：E_d は recommend()、密度は相の指定 → SRIM 使用例 → recommend_param）
で引いた E_d・その出典・密度・その出典だけを書き換える。名前・組成・z/質量・格子/表面結合エネルギー・メモ・
EUROFER97 の追加の鍵はそのまま。利用者の引用数キャッシュは使わない（同梱データだけで決まる）。
データ（ed/data・params/data・srim_usage・library.json）を直したら作り直す（tests/test_presets_library.py が食い違いを見つける）。

    .venv/Scripts/python.exe scripts/gen_presets.py          # 書き換える
    .venv/Scripts/python.exe scripts/gen_presets.py --check  # 食い違いを表示するだけ
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from srim_studio.core.materials import PRESETS_PATH, PRESET_LIBRARY_IDS, preset_library_values  # noqa: E402


def main(check: bool) -> int:
    raw = json.loads(PRESETS_PATH.read_text(encoding="utf-8"))
    want = preset_library_values()
    diffs = []
    for p in raw:
        lid = PRESET_LIBRARY_IDS[p["name"]]
        w = want[p["name"]]
        if p.get("library_id") != lid:
            diffs.append(f"{p['name']}: library_id {p.get('library_id')!r} -> {lid!r}")
            p["library_id"] = lid
        for k in ("density", "density_source"):
            if p[k] != w[k]:
                diffs.append(f"{p['name']}: {k} {p[k]!r} -> {w[k]!r}")
                p[k] = w[k]
        for a in p["atoms"]:
            wa = w["atoms"][a["symbol"]]
            for k in ("e_d", "ed_source"):
                if a[k] != wa[k]:
                    diffs.append(f"{p['name']} {a['symbol']}: {k} {a[k]!r} -> {wa[k]!r}")
                    a[k] = wa[k]
    print("\n".join(diffs) or "presets.json はライブラリと一致しています")
    if not check and diffs:
        PRESETS_PATH.write_text(json.dumps(raw, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"書き換えました: {len(diffs)} 件")
    return 1 if (check and diffs) else 0


if __name__ == "__main__":
    sys.exit(main("--check" in sys.argv))
