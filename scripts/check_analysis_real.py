"""実データ（SRIM_REAL_DIR/20260928_SiO2_Si_3MeV）での分析結果を表示する確認用スクリプト。"""
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from srim_studio.core.analysis import *  # noqa: E402,F403
from srim_studio.core.elements import load_atomdata  # noqa: E402
from srim_studio.core.outputs import profile, summarize  # noqa: E402
from srim_studio.core.trimin import read_trim_in  # noqa: E402

d = Path(os.environ["SRIM_REAL_DIR"]) / "20260928_SiO2_Si_3MeV"
inp = read_trim_in((d / "TRIM.IN").read_text(encoding="utf-8", errors="replace"),
                   load_atomdata(Path(__file__).resolve().parents[1] / "tests/fixtures/ATOMDATA_mini"))
pr = profile(d)
p = make_profile(np.array(pr["depth_um"]), np.array(pr["vac_per_A_ion"]), np.array(pr["ion_dist"]), inp.layers)
rules = load_rules()
rp = summarize(d)["mean_range_um"]
a = auto_regions(p, rules, rp)
dd = dpa(p, 1e16)
print("n0", p.n[0], "Rp", rp, "peak dpa", dd.max(), "auto", a)
for r in default_regions(p, rules, rp):
    print(r.kind, r.from_um, r.to_um, region_stats(p, 1e16, r, rules))
print(indentation(a.damage_end_um, rules), pillar(p, a.damage_end_um, rules))
