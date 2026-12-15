"""measure_ui_metrics.py の metrics.json を画面ごとの表にする。

使い方: python scripts/summarize_ui_metrics.py metrics.json [画面名で詳しく]
"""
import json
import sys

d = json.load(open(sys.argv[1], encoding="utf-8"))
if sys.argv[1].endswith("klm.json"):
    for k, v in d.items():
        if "steps" not in v:
            continue
        print(f"\n== {k}: 手 {len(v['steps'])}（クリック {v['clicks']}・打鍵 {v['keystrokes']}）・考える M {v['decisions_M']}・"
              f"持ち替え H {v['hand_switches_H']}・KLM {v['klm_seconds']} 秒・Fitts ID 合計 {v['fitts_id_sum']}・"
              f"マウス移動 {v['mouse_travel_px']} px・最小 {v['minimum_ops']} 手の {v['ops_per_minimum']} 倍")
        for s in v["steps"]:
            print(f"  {s['op']:6s} {s['target']:24s} {s['why']}  {s.get('w', '')}x{s.get('h', '')} 距離{s.get('dist')} ID{s.get('fitts_id')} {''.join(s['klm'])}")
    sys.exit()
print("画面 | 的 | 24px未満 | 32px未満 | 文字 | 12px未満 | 読めない | 欄あふれ | 部品")
for k, v in d.items():
    print(f"{k} | {v['targets']} | {len(v['targets_lt24'])} | {v['targets_lt32']} | {v['texts']} | "
          f"{len(v['small_text'])} | {len(v['truncated'])} | {len(v['overflow_inputs'])} | {v['controls']}")
for k in sys.argv[2:]:
    v = d[k]
    print(f"\n== {k}")
    print("24px未満の的:", [(t["label"], t["w"], t["h"]) for t in v["targets_lt24"]])
    print("読めない文字:", [(t["text"], t["how"]) for t in v["truncated"]])
    print("欄あふれ:", v["overflow_inputs"])
    print("12px未満:", v["small_text"][:15])
    print("繰り返し:", v["repeated"])
