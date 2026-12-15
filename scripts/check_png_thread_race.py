"""outputs._write_png を複数スレッドから同時に呼び、matplotlib の数式（mathtext）の解析が競合しないか確かめる。

使い方: python scripts/check_png_thread_race.py <出力フォルダ> [スレッド数] [回数]
Runner はジョブの合算後の処理（finalize_job → _write_png）を各スレッドで走らせるので、同時に終わると重なる。
"""
import sys
import threading
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from srim_studio.core import outputs  # noqa: E402

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
n_threads = int(sys.argv[2]) if len(sys.argv) > 2 else 8
rounds = int(sys.argv[3]) if len(sys.argv) > 3 else 10
errors = []
p = {"depth_um": [0.1, 0.2, 0.3], "vac_per_A_ion": [1e-3, 2e-3, 1e-3], "ion_dist": [1.0, 2.0, 1.0]}


def work(i: int, r: int) -> None:
    try:
        outputs._write_png(out / f"t{r}_{i}.png", p)
    except Exception as e:  # noqa: BLE001
        errors.append(f"{type(e).__name__}: {e}")
        traceback.print_exc()


for r in range(rounds):
    ts = [threading.Thread(target=work, args=(i, r)) for i in range(n_threads)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
print(f"errors: {len(errors)} / {n_threads * rounds}")
for e in sorted(set(errors)):
    print(" ", e[:200])
