"""ジョブのチャンク分割・並列実行・中止・時間の見積もり。

1 ジョブを乱数の種の違うチャンクに分け、ワーカー（SRIM の専用コピー）ごとのスレッドで TRIM.exe を回し、
全チャンクがそろったら合算する。GUI は別スレッドから `Runner.status()` を読む。
"""
from __future__ import annotations

import atexit
import json
import math
import os
import random
import re
import shutil
import threading
import time
import weakref
from collections import deque
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path

from . import nodraw
from .config import config_dir
from .merge import EVENTS_ONLY_FILES, IncrementalMerge, MergeError, merge_job
from .platform import physical_cores
from .preview import Preview, PreviewError, build_preview, preview_input
from .trimin import Beam, Layer, TargetAtom, TrimInput
from srim_studio import i18n
from .messages import CodedError, Msg, error_value, msg as code_msg
from .worker import OUTPUT_NAMES, JobObject, TrimRun, ensure_runtime, hidden_desktop, prepare_worker

SEED_MAX = 99999
MAX_CHUNKS = 999            # フォルダ名 c001〜c999 に収め、再実行の種にも余裕を残す
CHUNK_TARGET_SEC = 60.0
TRIAL_IONS = (20, 200)
TRIAL_SEEDS = (1, 2)
EMA_ALPHA = 0.3
POLL_SEC = 0.02
DIALOG_CHECK_SEC = 1.0      # TRIM のエラーのダイアログを探す間隔（窓の列挙も win32k のロックを取るので控えめに）
# 同時本数（R15）：TRIM はイオンごとに画面を描き直し、セッション共有の win32k のロックを取り合う。
# 本数を増やすと総スループットが山を越えて下がるので、speed_key ごとに試し撃ちで山の頂上を選ぶ。
CONC_LADDER = (1, 2, 3, 4, 6, 8, 12, 16)
DEFAULT_CONC = {1: 2, 2: 4}      # 未測定のとき（K-P は 2、full cascade は 4）。ほかの calc は 2
DEFAULT_CONC_OTHER = 2
STOP_BELOW_MAX = 0.9             # それまでの最大の 0.9 倍を下回ったら止める
MIN_GAIN = 1.05                  # 前の段から 5% 未満しか伸びなければ止める
LADDER_STEP_SEC = 7.0            # 1 段で 1 本が走る目安の秒
LADDER_IONS = (20, 2000)
LADDER_SEED0 = 11


class SchedulerError(CodedError):
    """実行を始められない・準備できない。コード（saved.run.*）か文そのものを渡す。run 全体の失敗として rec.error に入るのでコードを運ぶ。"""


@dataclass
class Job:
    id: str
    name: str
    inp: TrimInput
    split: bool = True
    threads: int = 0    # このバッチの並列数。0 ならおまかせ（resolve_conc：所要が一番短い本数）、1 以上なら手動でちょうどその本数
    events_only: bool = False   # 出ていくイオンのファイル（TRANSMIT・BACKSCAT・TDATA）だけを合算し、プロファイルは作らない（ディグレーダーの箔透過）


@dataclass
class Chunk:
    job_id: str
    index: int  # 1 始まり。出力は chunks/c{index:03d}/
    n_ions: int
    seed: int   # 再実行したら実際に使った種に書き換わる
    state: str = "pending"  # pending/running/done/failed/cancelled
    no_draw: bool | None = None   # 描画を止めて走ったか（終わったチャンクだけ。recipe.json に残す）


def job_cap(job: "Job", workers: int) -> int:
    """バッチの並列数があればそれ（手動）、無ければ Runner の上限。実際に走らせる本数は resolve_conc が決める。"""
    t = int(getattr(job, "threads", 0) or 0)
    return t if t > 0 else max(1, int(workers))


def _wrap_seed(s: int) -> int:
    return (s - 1) % SEED_MAX + 1


def chunk_count(n: int, conc: int, sec_per_ion: float | None) -> int:
    """チャンク数。同時本数 conc の倍数にそろえ、最後の巡で一部のワーカーだけが走る「はみ出し」を作らない
    （40,000 イオン・同時 16 本で 18 チャンクに分けると 2 本だけ 2 巡目に回り、16 チャンクより 37% 遅かった）。
    巡の数は 1 チャンク約 60 秒の目安（CHUNK_TARGET_SEC）に一番近い整数（1 巡以上）。
    1 チャンク 1 イオン以上（k ≤ n）と MAX_CHUNKS は守り、そのために減らすときも倍数のまま減らす。"""
    conc = max(1, int(conc))
    if sec_per_ion is None:
        rounds = 4
    else:
        rounds = max(1, round(n * sec_per_ion / CHUNK_TARGET_SEC / conc))
    cap = min(n, MAX_CHUNKS)
    k = conc * rounds
    if k > cap:
        k = (cap // conc) * conc or cap     # conc より少ないイオンなら 1 イオンずつ
    return max(1, k)


def plan_chunks(job: Job, workers: int, sec_per_ion: float | None, base_seed: int) -> list[Chunk]:
    n = job.inp.n_ions
    if n < 1:
        raise ValueError(i18n.t("run.sched.ions_min"))
    if not job.split or job.inp.calc not in (1, 2):
        k = 1
    else:
        k = chunk_count(n, workers, sec_per_ion)
    q, r = divmod(n, k)
    return [Chunk(job.id, i + 1, q + (1 if i < r else 0), _wrap_seed(base_seed + i)) for i in range(k)]


def speed_key(inp: TrimInput) -> str:
    """ビーム・層・calc が同じなら同じキー。n_ions・seed・disk・title・名前・ed_source は含めない。"""
    b = inp.beam
    payload = {
        "beam": [b.z, b.mass, b.energy_keV, b.angle_deg],
        "calc": inp.calc,
        "layers": [[lay.width_A, lay.density, lay.gas, lay.bragg,
                    [[a.z, a.mass, a.stoich, a.e_d, a.lattice, a.surface] for a in lay.atoms]]
                   for lay in inp.layers],
    }
    digest = sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]
    return f"{b.symbol}-{b.energy_keV:g}keV-calc{inp.calc}-{digest}"


def eta_seconds(remaining: dict[str, int], sec_per_ion: dict[str, float], workers: int,
                overhead: dict[str, float] | None = None, chunks_left: dict[str, int] | None = None) -> float:
    """(Σ 残りイオン×秒/イオン + Σ 残りチャンク×起動時間) ÷ workers。"""
    total = sum(n * sec_per_ion[k] for k, n in remaining.items())
    if overhead and chunks_left:
        total += sum(c * overhead.get(k, 0.0) for k, c in chunks_left.items())
    return total / max(1, workers)


def run_eta(chunks: list[tuple[str, int, float | None]], speeds: dict[str, dict], workers: int,
            conc: dict[str, int] | None = None) -> float | None:
    """未完了チャンク（speed_key, イオン数, 実行中なら経過秒・未着手なら None）の残り秒。
    残りチャンクがワーカーより少なければ、空いたワーカーでは割らない。速さが分からなければ None。
    conc（speed_key ごとの同時本数）を渡すと、キーごとにその本数で割って足す（ジョブは順に走るため）。"""
    if conc is not None:
        groups: dict[str, list] = {}
        for ch in chunks:
            groups.setdefault(ch[0], []).append(ch)
        total = 0.0
        for k, cs in groups.items():
            e = run_eta(cs, speeds, min(workers, conc.get(k, workers)))
            if e is None:
                return None
            total += e
        return total
    remaining, spi, oh, left = {}, {}, {}, {}
    for key, n, elapsed in chunks:
        sp = speeds.get(key)
        if not sp or not sp.get("sec_per_ion"):
            return None
        s, o = sp["sec_per_ion"], sp.get("overhead_sec") or 0.0
        spi[key], oh[key] = s, o
        if elapsed is None:
            remaining[key] = remaining.get(key, 0.0) + n
            left[key] = left.get(key, 0) + 1
        else:
            remaining[key] = remaining.get(key, 0.0) + max(0.0, n * s + o - elapsed) / s
    if not chunks:
        return 0.0
    return eta_seconds(remaining, spi, min(workers, len(chunks)), oh, left)


def fit_speed(t_small: float, t_large: float) -> dict:
    """20 イオンと 200 イオンの試走の壁時計秒から、秒/イオンと起動時間を分ける。"""
    n_small, n_large = TRIAL_IONS
    slope = (t_large - t_small) / (n_large - n_small)
    if slope <= 0:
        return {"sec_per_ion": t_large / n_large, "overhead_sec": 0.0}
    return {"sec_per_ion": slope, "overhead_sec": max(0.0, t_small - n_small * slope)}


def ema_update(entry: dict, seconds: float, n_ions: int) -> dict:
    """チャンク 1 本の実測で秒/イオンを指数移動平均（係数 0.3）で更新する。起動時間は変えない。"""
    oh = entry.get("overhead_sec") or 0.0
    sample = (seconds - oh) / n_ions
    if sample <= 0:
        return entry
    old = entry.get("sec_per_ion")
    new = sample if old is None else (1 - EMA_ALPHA) * old + EMA_ALPHA * sample
    return {"sec_per_ion": new, "overhead_sec": oh}


def _walk(curve: dict[int, float]) -> tuple[int | None, bool]:
    """conc の昇順にたどり、(それまでで総スループット最大の conc, 止める規則に当たったか)。"""
    best = prev = None
    for c in sorted(curve):
        tp = curve[c]
        if best is None:
            best, prev = c, tp
            continue
        stop = tp < STOP_BELOW_MAX * curve[best] or tp < MIN_GAIN * prev
        if tp > curve[best]:
            best = c
        if stop:
            return best, True
        prev = tp
    return best, False


def choose_conc(curve: dict[int, float]) -> int:
    """試し撃ちの曲線 {conc: ions/s} から、走らせる同時本数を選ぶ。"""
    return _walk(curve)[0] or 1


def next_conc(curve: dict[int, float], cap: int, ladder: list[int] | None = None) -> int | None:
    """次に試す段（CONC_LADDER のうち cap 以下）。止める規則に当たったか、上限に達したら None。
    ladder（描画を止めたときの 1・半分・物理コア数）を渡すと、その段を cap で頭打ちにして使う。"""
    if _walk(curve)[1]:
        return None
    top = max(curve, default=0)
    steps = sorted({min(int(c), cap) for c in ladder}) if ladder else CONC_LADDER
    return next((c for c in steps if top < c <= cap), None)


def _ladder(entry: dict | None) -> list[int] | None:
    raw = entry.get("ladder") if isinstance(entry, dict) else None
    if (isinstance(raw, list) and raw
            and all(isinstance(c, int) and not isinstance(c, bool) and c >= 1 for c in raw)):
        return sorted(set(raw))
    return None


def _curve(entry: dict | None) -> dict[int, float]:
    """保存形式（JSON なのでキーは文字列）の curve を {conc: ions/s} にする。1 つでも不正なら空。"""
    raw = entry.get("curve") if isinstance(entry, dict) else None
    if not isinstance(raw, dict):
        return {}
    out = {}
    try:
        for k, v in raw.items():
            c, t = int(k), float(v)
            if c < 1 or not math.isfinite(t) or t <= 0:
                return {}
            out[c] = t
    except (TypeError, ValueError):
        return {}
    return out


def effective_conc(entry: dict | None, calc: int, cap: int) -> tuple[int, float | None]:
    """前の規則（試し撃ちで総スループットが一番高い本数。上限 cap）。実行と絵は resolve_conc を使う（2026-12-15）。
    (実際に走らせる同時本数, その本数での 1 本あたりの秒/イオン)。
    試し撃ちを止める規則か上限まで測り終えた曲線なら、上限以下の点から選び、秒/イオンは conc ÷ その本数の総スループット。
    途中までの曲線（中止・失敗・小さな上限で測った）は初期値より少なくしない：選んだ点が初期値以上ならそれ、
    そうでなければ初期値と試走の値。曲線が無ければ calc ごとの初期値と、試走（1 本ずつ）の秒/イオン（無ければ None）。"""
    cap = max(1, int(cap))
    full = _curve(entry)
    curve = {c: t for c, t in full.items() if c <= cap}
    default = min(DEFAULT_CONC.get(calc, DEFAULT_CONC_OTHER), cap)
    s = entry.get("sec_per_ion") if isinstance(entry, dict) else None
    if curve:
        c = choose_conc(curve)
        if next_conc(full, cap, _ladder(entry)) is None or c >= default:
            sp = _split(entry).get(c)
            return c, (sp[1] if sp else c / curve[c])
    return default, (s if s else None)


def _split(entry: dict | None) -> dict[int, tuple[float, float]]:
    """保存形式の split（{"16": [起動秒, 秒/イオン]}）を {conc: (起動秒, 秒/イオン)} にする。不正な点は捨てる。"""
    raw = entry.get("split") if isinstance(entry, dict) else None
    out = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            try:
                c, o, sp = int(k), float(v[0]), float(v[1])
            except (TypeError, ValueError, IndexError, KeyError):
                continue
            if c >= 1 and math.isfinite(o) and math.isfinite(sp) and o >= 0 and sp > 0:
                out[c] = (o, sp)
    return out


def conc_overhead(entry: dict | None, conc: int) -> float:
    """その同時本数でのチャンク 1 本の起動時間。split に無ければ試走（1 本ずつ）の値。
    16 本同時では TRIM の起動が画面のロックを取り合って 1 本ずつの 10 倍前後になる（2026-12-11）。"""
    sp = _split(entry).get(conc)
    if sp is not None:
        return sp[0]
    return (entry.get("overhead_sec") or 0.0) if isinstance(entry, dict) else 0.0


def fit_split(conc: int, n_small: int, wall_small: float, n_large: int, wall_large: float,
              single_overhead: float, curve_tp: float | None) -> tuple[float, float]:
    """同じ同時本数・2 つの大きさの試し撃ちの壁時計から (起動秒, 秒/イオン) に分ける。
    傾きが 0 以下・起動が 1 本ずつの値より短い（測りそこね）ときは、今までと同じ扱い（1 本ずつの起動秒と、
    曲線の総スループットから出した秒/イオン）にする。"""
    if n_large > n_small and wall_large > wall_small:
        s = (wall_large - wall_small) / (n_large - n_small)
        o = wall_small - n_small * s
        if s > 0 and o >= single_overhead:
            return o, s
    return single_overhead, (conc / curve_tp if curve_tp else (wall_large - single_overhead) / max(1, n_large))


def needs_split(entry: dict | None, cap: int) -> int | None:
    """曲線を測り終えていて、選ぶ同時本数（2 本以上）の起動秒がまだ分かれていなければ、その本数。"""
    curve = _curve(entry)
    if not curve or next_conc(curve, cap, _ladder(entry)) is not None:
        return None
    c = choose_conc({x: t for x, t in curve.items() if x <= cap})
    return c if c >= 2 and c not in _split(entry) else None


def ladder_throughput(conc: int, n: int, wall: float, overhead: float) -> float | None:
    """試し撃ち 1 段の総スループット [ions/s]。起動時間はチャンクごとに run_eta が足すので、壁時計から除く。"""
    t = wall - overhead if wall > overhead else wall
    return conc * n / t if t > 0 else None


# ---- 並列数の決め方（2026-12-15 本人の決定：絵と実行はいつも同じ）----
# バッチの並列数（Job.threads）が 1 以上なら手動：ちょうどその本数で走らせる（試し撃ちの結果で黙って減らさない）。
# 0 ならおまかせ：このPCで測った速さから、このジョブ（イオン数・モード）の所要が一番短い本数（advise_conc）。
# 分割の図・所要・実行は、どれも resolve_conc と plan_chunks で本数とチャンクを決める。

TIE = 0.03          # 所要の差がこれより小さければ、少ない本数をすすめる（同じ速さなら TRIM の数は少ないほうがよい）


def _overhead_model(entry: dict, conc: int) -> float:
    """同時 conc 本のときのチャンク 1 本の起動秒。分けて測った点（split）があればその値。無ければ 1 本ずつの値と測った点を
    直線で結ぶ（多い本数は最後の傾きで伸ばす。同時に起動すると画面のロックを取り合い、本数とともに延びる：2026-12-11 の測定）。"""
    single = float(entry.get("overhead_sec") or 0.0)
    spl = _split(entry)
    if conc in spl:
        return spl[conc][0]
    pts = [(1, single)] + sorted((c, o) for c, (o, _) in spl.items() if c > 1)
    if len(pts) == 1:
        return conc_overhead(entry, conc)
    for (c0, o0), (c1, o1) in zip(pts, pts[1:]):
        if conc <= c1:
            return o0 + (o1 - o0) * (conc - c0) / (c1 - c0)
    (c0, o0), (c1, o1) = pts[-2], pts[-1]
    return max(single, o1 + (o1 - o0) * (conc - c1) / (c1 - c0))


def _tp_at(curve: dict[int, float], conc: int) -> float:
    """測った総スループットの曲線から、同時 conc 本の総スループット [イオン/秒]。測った点はその値、点の間は直線、
    一番少ない点より下は本数に比例、一番多い点より上は頭打ち。"""
    if conc in curve:
        return curve[conc]
    xs = sorted(curve)
    if conc < xs[0]:
        return curve[xs[0]] * conc / xs[0]
    if conc > xs[-1]:
        return curve[xs[-1]]
    c0 = max(x for x in xs if x < conc)
    c1 = min(x for x in xs if x > conc)
    return curve[c0] + (curve[c1] - curve[c0]) * (conc - c0) / (c1 - c0)


def conc_speed(entry: dict | None, conc: int) -> tuple[float, float | None]:
    """同時 conc 本の (チャンク 1 本の起動秒, 1 本あたりの秒/イオン)。速さが分からなければ (0, None)。
    分けて測った点（split）→ 測った曲線（点の間は総スループットを直線で結ぶ。一番多い点より上は頭打ちで、1 本あたりは
    その点の秒/イオン × 本数 ÷ その点の本数）→ 曲線が無ければ 1 本ずつの値（試走）。手動の本数が測っていない本数でも所要が出る。
    曲線から出すときは、試し撃ちの段の壁時計（起動 ＋ n_l イオン）を起動の見込みと秒/イオンに分け直す（曲線の総スループットは
    1 本ずつの起動秒だけを引いて出しているので、取り合いで延びた起動の分を秒/イオンから外す。並べても 1 本ずつより速くはしない）。"""
    if not isinstance(entry, dict) or not entry.get("sec_per_ion"):
        return 0.0, None
    spl = _split(entry)
    if conc in spl:
        return spl[conc]
    single = float(entry.get("overhead_sec") or 0.0)
    curve = _curve(entry)
    if not curve:
        return single, float(entry["sec_per_ion"])
    top = max(curve)
    if conc > top:      # 測った一番多い本数より上：総スループットは頭打ち（1 本ずつはその分遅くなる）、起動は延びる
        return _overhead_model(entry, conc), conc_speed(entry, top)[1] * conc / top
    tp = _tp_at(curve, conc)
    n_l = min(LADDER_IONS[1], max(LADDER_IONS[0], round(LADDER_STEP_SEC / entry["sec_per_ion"])))
    o = _overhead_model(entry, conc)
    sec = max(float(entry["sec_per_ion"]), conc / tp - (o - single) / n_l)
    return o, sec


def predict_wall(job: Job, entry: dict | None, conc: int) -> float | None:
    """同時 conc 本で、このジョブ（イオン数・モード）を回したときの壁時計の秒。conc が測った曲線に無ければ None。
    式は ETA と同じ（チャンクごとに起動秒 ＋ イオン数 × 秒/イオン、同時 conc 本で割る）。チャンクはスケジューラと同じ規則で分ける。"""
    if not entry or not entry.get("sec_per_ion") or conc not in _curve(entry):
        return None
    o, sec = conc_speed(entry, conc)
    key = speed_key(job.inp)
    chunks = plan_chunks(replace(job, threads=conc), conc, sec, 1)
    return run_eta([(key, c.n_ions, None) for c in chunks], {key: {"sec_per_ion": sec, "overhead_sec": o}}, conc)


def _default_conc(calc: int, limit: int) -> int:
    return min(DEFAULT_CONC.get(calc, DEFAULT_CONC_OTHER), max(1, int(limit)))


def advise_conc(job: Job, entry: dict | None, limit: int) -> dict | None:
    """このジョブにすすめる並列数（おまかせの本数）。測った曲線の本数（limit 以下）ごとに所要を見積もり、一番短いものを選ぶ
    （差が TIE 未満なら少ない本数）。分けない・分けられないジョブ（split なし・K-P と FC 以外）や、まだ測っていない
    （曲線が無い・初期値の本数まで測り切っていない：見積もりが途中で止まった）なら None。
    {"best", "points": [{"conc", "sec", "tp"}]}（tp は測った総スループット [イオン/秒]）。"""
    if not job.split or job.inp.calc not in (1, 2):
        return None
    curve = _curve(entry)
    if not curve or next_conc(curve, _default_conc(job.inp.calc, limit), _ladder(entry)) is not None:
        return None
    pts = []
    for c in sorted(x for x in curve if x <= max(1, int(limit))):
        s = predict_wall(job, entry, c)
        if s is not None:
            pts.append({"conc": c, "sec": s, "tp": curve[c]})
    if not pts:
        return None
    fastest = min(p["sec"] for p in pts)
    best = next(p["conc"] for p in pts if p["sec"] <= fastest * (1 + TIE))
    return {"best": best, "points": pts}


def conc_basis(job: Job, entry: dict | None, limit: int) -> str:
    """本数の決まり方：nosplit（分けない。1 本で走る）／manual（手動）／advice（おまかせ・測った速さから）／
    default（おまかせ・測り切っていないので初期値）／unmeasured（おまかせ・まだ速さが無い。アプリは実行の前に見積もって決める）。"""
    if not job.split or job.inp.calc not in (1, 2):
        return "nosplit"
    if int(job.threads or 0) > 0:
        return "manual"
    if advise_conc(job, entry, limit) is not None:
        return "advice"
    return "default" if isinstance(entry, dict) and entry.get("sec_per_ion") else "unmeasured"


def resolve_conc(job: Job, entry: dict | None, limit: int) -> tuple[int, float | None]:
    """(走らせる同時本数, その本数での 1 本あたりの秒/イオン)。分割の図・所要・実行がこの 1 つの関数で本数を決める。
    手動（job.threads ≥ 1）はちょうどその本数。おまかせ（0）は advise_conc の本数（上限 limit）、
    すすめられなければ calc ごとの初期値（K-P 2・FC 4、limit まで）。"""
    t = int(job.threads or 0)
    if t > 0:
        conc = t
    else:
        adv = advise_conc(job, entry, limit)
        conc = adv["best"] if adv else _default_conc(job.inp.calc, limit)
    return conc, conc_speed(entry, conc)[1]


_BAD_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def _ansi_safe(s: str) -> str:
    """ANSI（日本語 Windows なら CP932）で表せない文字を "_" にする。"""
    def ok(ch: str) -> bool:
        try:
            ch.encode("mbcs")
            return True
        except UnicodeEncodeError:
            return False
    return "".join(ch if ok(ch) else "_" for ch in s)


def claim_job_dir(out_dir: Path, name: str, day: str) -> Path:
    """out_dir/YYYYMMDD_<name>/ を作って返す。既にあれば _2, _3, …（同じバッチ内の同名ジョブも別にする）。"""
    safe = _BAD_CHARS.sub("_", _ansi_safe(name)).strip().rstrip(". ")[:100] or "job"
    base = f"{day}_{safe}"
    out_dir.mkdir(parents=True, exist_ok=True)
    i = 1
    while True:
        p = out_dir / (base if i == 1 else f"{base}_{i}")
        try:
            p.mkdir()
            return p
        except FileExistsError:
            i += 1


def _valid_speed(v) -> bool:
    if not isinstance(v, dict):
        return False
    s, o = v.get("sec_per_ion"), v.get("overhead_sec")
    return (isinstance(s, (int, float)) and isinstance(o, (int, float)) and math.isfinite(s)
            and math.isfinite(o) and s > 0 and o >= 0)


def _clean_speed(v: dict) -> dict:
    """保存する形にそろえる。best_conc・curve は両方そろって正しいときだけ残す（古いファイルには無い）。"""
    out = {"sec_per_ion": float(v["sec_per_ion"]), "overhead_sec": float(v["overhead_sec"])}
    b, curve = v.get("best_conc"), _curve(v)
    if isinstance(b, int) and not isinstance(b, bool) and b >= 1 and curve:
        out["best_conc"] = b
        out["curve"] = {str(c): curve[c] for c in sorted(curve)}
    if (lad := _ladder(v)) is not None:
        out["ladder"] = lad
    if (spl := _split(v)):
        out["split"] = {str(c): [spl[c][0], spl[c][1]] for c in sorted(spl)}
    if v.get("drawing_fallback") is True:   # 描画を止めた試走が失敗し、描画ありで測った値（次の見積もりで測り直す）
        out["drawing_fallback"] = True
    return out


def _exit_reason(run, code: int, what: str) -> str:
    """TRIM が出したエラーのダイアログの文面（見張りが読んだもの）があればそれ、無ければ終了コード。"""
    text = getattr(run, "error_text", None)
    return text if text else i18n.t("run.exit_with", what=what, exit=i18n.t("run.exit_code", code=code))


def _dialog_value(run) -> str | Msg | None:
    """計算の失敗として保存する、TRIM のダイアログの文。本物の TrimRun は文面（error_detail）だけを持つのでコードにする。"""
    detail = getattr(run, "error_detail", None)
    if detail is not None:
        return code_msg("run.trim_error", detail=detail)
    return getattr(run, "error_text", None) or None


_WIN_RESERVED = frozenset({"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                           *(f"LPT{i}" for i in range(1, 10))})


def _safe_name(s: str) -> str:
    """フォルダ名に使える ASCII の名前。変わった名前は別の id と衝突しないよう短いハッシュを付ける。"""
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", s).strip(".") or "job"
    reserved = safe.split(".")[0].upper() in _WIN_RESERVED     # CON・NUL などは Windows でフォルダ名にできない
    if reserved:
        safe = "_" + safe
    return safe if safe == s else f"{safe[:40]}-{sha256(s.encode()).hexdigest()[:8]}"


def _discard_outputs(wdir: Path) -> None:
    for f in [wdir / f"{n}.txt" for n in OUTPUT_NAMES] + list((wdir / "SRIM Outputs").glob("*.txt")):
        f.unlink(missing_ok=True)


@dataclass
class _JobRec:
    job: Job
    key: str
    chunks: list[Chunk]
    job_dir: Path
    next_seed: int
    used: set[int] = field(default_factory=set)
    state: str = "pending"  # pending/running/merging/done/failed/cancelled
    stage: str = ""         # merging の中の段：""（合算）／writing（プロファイル・方法の文・引用を書いている）。表示だけ
    error: str | None = None
    conc: int = 1           # このジョブのチャンクを同時に走らせる本数（全体で数える）
    nd_reasons: set[str] = field(default_factory=set)   # 描画を止められなかったチャンクの理由
    merger: IncrementalMerge | None = None   # 終わったチャンクから読み込んでおく合算（案 B）


@dataclass
class _Active:
    run: TrimRun
    rec: _JobRec | None
    chunk: Chunk | None
    t0: float


def _kill_all(runs: list[TrimRun]) -> None:
    """1 本の kill に失敗しても、残りは止める。"""
    for run in runs:
        try:
            run.kill()
        except Exception:  # noqa: BLE001
            pass


_LIVE: "weakref.WeakSet[Runner]" = weakref.WeakSet()


@atexit.register
def _cancel_all() -> None:
    for r in list(_LIVE):
        try:
            r.cancel()
        except Exception:  # noqa: BLE001  終了処理では他の Runner の中止を優先する
            pass


class Runner:
    """status()["state"]: idle / estimating / running / done / cancelled。
    ジョブの state: pending / running / merging / done / failed / cancelled。
    スレッドはすべて daemon（アプリ終了時は atexit の cancel() で TRIM.exe を止める）。"""

    def __init__(self, srim_dir: Path, work_dir: Path, out_dir: Path, workers: int,
                 speeds_path: Path | None = None, no_draw: bool = False, verdict_path: Path | None = None,
                 fast_exit: bool = True, merge_as_you_go: bool = True):
        self.srim_dir, self.work_dir, self.out_dir = Path(srim_dir), Path(work_dir), Path(out_dir)
        self.workers = max(1, int(workers))
        # 案 H：出力を書き終えて閉じたのを確かめたら、TRIM の窓の後片付けを待たずに止める（確かめられなければ待つ）
        self.fast_exit = bool(fast_exit)
        # 案 B：チャンクが終わるたびに合算の読み込みを済ませ、最後のチャンクの後は計算と書き出しだけにする
        self.merge_as_you_go = bool(merge_as_you_go)
        self.early_exits = 0                                   # 案 H で止めた TRIM の数（確認・測定用）
        self._speeds_base = Path(speeds_path) if speeds_path else None
        # 描画の停止（R30）：望まれていて、この PC・TRIM・win32u の組で確認済み（または未確認）なら使う見込み。
        # 確定は estimate/start の最初（_settle_no_draw）。速さは止めたとき用の別ファイルに保存する。
        self.no_draw_wanted = bool(no_draw)
        self.verdict_path = Path(verdict_path) if verdict_path else config_dir() / nodraw.CHECK_FILE
        self.no_draw_verdict: dict | None = None
        self.no_draw_notice: str | None = None      # 自動で切ったときの 1 行の知らせ（日本語）
        self._nd = self.no_draw_wanted and nodraw.expected_active(True, self.srim_dir, self.verdict_path)
        self._nd_settled = False
        self._checking = False                       # start() の最初の自己確認の最中（画面に「確認中」と出す）
        # estimate() のいまの段（画面の一言と段の印。status()["phase"]）：check／trial／ladder／split／preview。
        # ladder の間は試している同時本数（ladder_conc）。表示だけに使い、計算には使わない
        self._phase = ""
        self._ladder_conc = 0
        self.speeds_path = nodraw.speeds_file(self._speeds_base, self._nd) if self._speeds_base else None
        self._lock = threading.RLock()
        self._slot_free = threading.Condition(self._lock)    # 同時本数の門（TRIM が終わったら起こす）
        self._gate: deque = deque()                           # 門で待つ順番（先頭から通す）
        self._cancel = threading.Event()
        self._pending_cancel = False                          # 始まる前に来た中止（次の _begin で使う）
        self._begun = False                                   # 一度でも estimate/start を始めたか
        self._job = JobObject()                              # 起動した TRIM.exe を入れる（Python が落ちても残さない）
        self._desktop = hidden_desktop()                     # TRIM を見えないデスクトップで走らせる（R32）。プロセスで 1 つ
        self.background_reason = self._desktop.reason        # 作れなかった理由（最小化の窓で走らせる）
        self._speeds: dict[str, dict] = self._load_speeds()   # 試走で測った値（これだけを保存する）
        self._live: dict[str, dict] = {}                      # 今の実行の実測の EMA（ETA 専用・保存しない）
        self._state = "idle"
        self._error: str | Msg | None = None
        self._recs: list[_JobRec] = []
        self._queue: deque = deque()
        self._active: dict[int, _Active] = {}
        self._thread: threading.Thread | None = None
        self._finished_at: datetime | None = None
        self._summary_rows: dict[str, dict] = {}              # job.id -> バッチ要約の 1 行
        self.summary_path: Path | None = None
        self.previews: dict[str, Preview] = {}                # job.id -> 試し撃ち（estimate のたびに作り直す）
        self.preview_errors: dict[str, str] = {}              # job.id -> 試し撃ちができなかった理由（日本語）
        self._rng = random.Random()
        _LIVE.add(self)

    # ---- 速さの保存 ----

    def _load_speeds(self) -> dict[str, dict]:
        if not self.speeds_path or not self.speeds_path.is_file():
            return {}
        try:
            data = json.loads(self.speeds_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(data, dict):
            return {}
        return {k: _clean_speed(v) for k, v in data.items() if _valid_speed(v)}

    def _save_speeds(self) -> None:
        if not self.speeds_path:
            return
        with self._lock:
            try:     # 別の Runner（別の窓・CLI）が保存した速さを消さない：ファイルの他のキーは残し、自分のキーで上書き
                disk = json.loads(self.speeds_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                disk = {}
            merged = {k: v for k, v in disk.items() if isinstance(v, dict)} if isinstance(disk, dict) else {}
            merged.update(self._speeds)
            text = json.dumps(merged, indent=1, sort_keys=True)
            try:
                self.speeds_path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.speeds_path.with_name(self.speeds_path.name + ".tmp")
                tmp.write_text(text, encoding="utf-8")
                os.replace(tmp, self.speeds_path)
            except OSError:
                pass  # 保存できなくても計算は続ける（次回は試走し直すだけ）

    @property
    def speeds(self) -> dict[str, dict]:
        """speed_key -> {"sec_per_ion", "overhead_sec", ["best_conc", "curve"]}（試走・試し撃ちで測ったもの）。"""
        with self._lock:
            return {k: json.loads(json.dumps(v)) for k, v in self._speeds.items()}

    def _eff_speed(self, key: str) -> dict | None:
        """実行中のその本数（rec.conc）での 1 本あたりの速さ（試し撃ちの総スループットから。無ければ試走の値）。"""
        sp = self._speeds.get(key)
        rec = next((r for r in self._recs if r.key == key), None)
        if not sp or rec is None:
            return sp
        o, s = conc_speed(sp, rec.conc)
        return {"sec_per_ion": s, "overhead_sec": o}

    def _speed_entry(self, key: str) -> dict | None:
        """ETA 用：この実行の実測（あれば）→ 試し撃ち・試走の値。"""
        return self._live.get(key) or self._eff_speed(key)

    def _record_speed(self, key: str, seconds: float, n_ions: int) -> None:
        """チャンクの実測で、この実行の ETA 用の値だけを更新する。保存はしない（試走の値だけを保存する。
        (t − 起動時間)/n は小さなチャンクで上に偏り、並列の混み具合やディスク出力の分も含むため）。"""
        with self._lock:
            base = self._speed_entry(key) or {"sec_per_ion": None, "overhead_sec": 0.0}
            self._live[key] = ema_update(base, seconds, n_ions)

    # ---- 共通の土台 ----

    def _begin(self, state: str) -> None:
        if self._state in ("running", "estimating"):
            raise SchedulerError("run.sched.busy")
        if self._thread is not None:
            self._thread.join(5)  # 終了直後（状態は done、スレッドは後片付け中）でも続けて始められるように
        self._cancel.clear()
        self._begun = True
        if self._pending_cancel:   # 始まる前に届いた中止は、この 1 回を中止にして消す
            self._pending_cancel = False
            self._cancel.set()
        self._state, self._error, self._finished_at = state, None, None

    def _stopped(self, rec: _JobRec | None) -> bool:
        return self._cancel.is_set() or (rec is not None and rec.state == "failed")

    def _take_ticket(self) -> object:
        """門の順番札（ロックの中で呼ぶ）。キューから取り出した順に通すため。"""
        t = object()
        self._gate.append(t)
        return t

    def _drop_ticket(self, ticket) -> None:
        with self._lock:
            if ticket is not None and ticket in self._gate:
                self._gate.remove(ticket)
                self._slot_free.notify_all()

    # ---- 描画の停止（R30） ----

    @property
    def no_draw_active(self) -> bool:
        return self._nd

    def _use_nd(self, active: bool) -> None:
        """描画を止めるかを決め、速さのファイルを切り替える（止めたときと止めないときの速さを混ぜない）。"""
        with self._lock:
            self._nd = bool(active)
            if self._speeds_base is not None:
                path = nodraw.speeds_file(self._speeds_base, self._nd)
                if path != self.speeds_path:
                    self.speeds_path = path
                    self._speeds = self._load_speeds()

    def _fell_back(self, run) -> bool:
        """描画を止めるつもりで起動したのに止められず、描くまま走った TRIM か（その速さは止めたときの速さに混ぜない）。"""
        return bool(getattr(run, "no_draw", False)) and not getattr(run, "no_draw_applied", False)

    def _settle_no_draw(self) -> None:
        """最初の estimate/start で 1 回：確認済みならその判定、未確認なら自己確認を走らせて決める。
        中止されたら決めずに戻る（次の呼び出しで確かめ直す）。"""
        if self._nd_settled:
            return
        if not self.no_draw_wanted:
            self._nd_settled = True
            self._use_nd(False)
            return
        ident = nodraw.identity(self.srim_dir)
        if ident is None:
            self._nd_settled = True
            self._use_nd(False)
            return
        verdict = nodraw.load_verdict(self.verdict_path, ident)
        if verdict is None:
            prev, self._phase = self._phase, "check"
            try:
                res = self._self_check()
            finally:
                self._phase = prev
            if res is None:            # 中止
                return
            ok, reason, detail, save = res
            if save:
                verdict = nodraw.save_verdict(self.verdict_path, ident, ok, reason, detail)
            else:
                verdict = {"ok": False, "reason": reason, **ident}
            if not ok:
                self.no_draw_notice = i18n.t("run.sched.nodraw_off", reason=reason)
        self.no_draw_verdict = verdict
        self._nd_settled = True
        self._use_nd(bool(verdict.get("ok")))

    def _self_check(self) -> tuple[bool, str, dict, bool] | None:
        """同じ種の K-P を書き換えなし・ありで 1 本ずつ走らせ、7 つの出力をバイト単位で比べる。
        (一致したか, 理由, 記録, 判定を保存するか)。中止なら None。書き換えなしの側が失敗したら保存しない。"""
        si = TargetAtom("Si", 14, 28.0855, 1 / 3, 37.0, 2.0, 4.7)
        o = TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
        inp = TrimInput(Beam("Si", 14, 27.977, 3000.0), [Layer("SiO2", 30000.0, 2.65, [si, o])],
                        nodraw.CHECK_IONS, calc=1, seed=nodraw.CHECK_SEED)
        detail = {"check": f"SiO2 K-P {nodraw.CHECK_IONS} ions seed {nodraw.CHECK_SEED}"}
        try:
            runtime = ensure_runtime(self.srim_dir, self.work_dir)
            wdir = prepare_worker(self.srim_dir, self.work_dir, 1, runtime_dll=runtime)
        except Exception as e:  # noqa: BLE001  確かめられなければ、今回は止めない（判定は残さない）
            return False, i18n.t("run.sched.check_prep", error=e), detail, False
        outs = {}
        for patched in (False, True):
            res = self._execute(1, wdir, inp, no_draw=patched)
            if res is None or self._cancel.is_set():
                _discard_outputs(wdir)
                return None
            run, code, secs = res
            outs[patched] = nodraw.read_outputs(wdir)
            _discard_outputs(wdir)
            detail[f"{'patched' if patched else 'plain'}_sec"] = round(secs, 2)
            if not patched and code != 0:
                return False, _exit_reason(run, code, i18n.t("run.what.check")), detail, False
            if patched:
                if not run.no_draw_applied:
                    return False, run.no_draw_reason or i18n.t("run.sched.nodraw_failed"), detail, True
                detail["patch"] = run.no_draw_report
                if code != 0:
                    return False, _exit_reason(run, code, i18n.t("run.what.nodraw")), detail, True
        diff = nodraw.compare_outputs(outs[False], outs[True])
        if diff:
            return False, i18n.t("run.sched.check_mismatch", diff=diff), detail, True
        return True, "", detail, True

    def _execute(self, slot: int, wdir: Path, inp: TrimInput, rec: _JobRec | None = None,
                 chunk: Chunk | None = None, limit: int | None = None, ticket=None, no_draw: bool | None = None):
        """TRIM を 1 本走らせて (run, 終了コード, 壁時計秒) を返す。中止済みなら起動せず None。
        limit があれば、走っている TRIM の総数（キーを問わず）が limit 未満で、かつ自分が門の先頭になるまで待つ。
        実行中リストへの登録は cancel() と同じロックの中で、起動（描画を止める書き換えを含む）はロックの外で行う
        （status() を待たせない）。起動の間に中止が来たら、起動し終えたところで止める（中止のすり抜けを防ぐ）。
        no_draw を省くと、この Runner で決めた描画の停止（_nd）に従う。"""
        run = TrimRun(wdir, inp, job=self._job, no_draw=self._nd if no_draw is None else no_draw,
                      desktop=self._desktop)
        with self._lock:
            if limit is not None:
                if ticket is None:
                    ticket = self._take_ticket()
                try:
                    while not self._stopped(rec) and (self._gate[0] is not ticket or len(self._active) >= limit):
                        self._slot_free.wait(0.5)
                finally:
                    self._drop_ticket(ticket)
            if self._stopped(rec):
                return None
            act = self._active[slot] = _Active(run, rec, chunk, time.perf_counter())   # 起動前から本数に数える
            if chunk is not None:
                chunk.state = "running"
                if rec.state == "pending":
                    rec.state = "running"
        try:
            run.start()
        except BaseException:
            run.kill()
            with self._lock:
                self._active.pop(slot, None)
                self._slot_free.notify_all()
            raise
        t0 = act.t0 = time.perf_counter()
        with self._lock:
            stopped = self._stopped(rec)
        if stopped:          # 起動中に届いた中止（cancel の kill はまだ起動していない run に当たった）
            run.kill()
        if getattr(run, "desktop_reason", ""):
            self.background_reason = run.desktop_reason
        try:
            next_check = t0 + DIALOG_CHECK_SEC
            while (code := run.poll()) is None:
                time.sleep(POLL_SEC)
                if self.fast_exit and hasattr(run, "finish_if_done") and run.finish_if_done():
                    with self._lock:
                        self.early_exits += 1
                    continue                               # 書き終えたのを確かめて止めた（poll は 0 を返す）
                if time.perf_counter() >= next_check:      # エラーのダイアログが出ていたら、文面を残して止める（R32）
                    next_check = time.perf_counter() + DIALOG_CHECK_SEC
                    if hasattr(run, "check_dialog"):
                        run.check_dialog()
            seconds = time.perf_counter() - t0
        except BaseException:
            run.kill()
            raise
        finally:
            with self._lock:
                self._active.pop(slot, None)
                self._slot_free.notify_all()
        return run, code, seconds

    def _pool(self, n: int, runtime: Path, loop, fatal: list) -> None:
        def body(slot: int) -> None:
            try:
                wdir = prepare_worker(self.srim_dir, self.work_dir, slot, runtime_dll=runtime)
            except Exception as e:  # noqa: BLE001
                fatal.append(SchedulerError("run.sched.worker_prep", slot=slot, error=error_value(e)))
                return
            try:
                loop(slot, wdir)
            except BaseException as e:  # noqa: BLE001  スレッドが黙って死なないように呼び出し側へ渡す
                fatal.append(e)

        threads = [threading.Thread(target=body, args=(s,), daemon=True, name=f"srim-studio-w{s:02d}")
                   for s in range(1, n + 1)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

    def cancel(self) -> None:
        """実行中の TRIM を全部止め、未着手のチャンクを cancelled にする。終わったチャンクのフォルダは残す。
        まだ何も始めていない Runner なら、次の estimate()/start() を 1 回だけ中止にする（_begin に届く前の中止を失わない）。"""
        with self._lock:
            if self._state == "idle" and not self._begun:   # 終わった操作への遅れた中止（idle/done/cancelled）は何もしない
                self._pending_cancel = True
                return
            if self._state not in ("running", "estimating"):
                return
            self._cancel.set()
            self._slot_free.notify_all()
            runs = [a.run for a in self._active.values()]
            for rec in self._recs:
                for c in rec.chunks:
                    if c.state == "pending":
                        c.state = "cancelled"
        _kill_all(runs)

    def wait(self, timeout: float | None = None) -> None:
        t = self._thread
        if t is not None:
            t.join(timeout)

    # ---- 試走 ----

    def estimate(self, jobs: list[Job]) -> dict[str, float]:
        """job.id -> 秒/イオン（1 本ずつ走らせたときの値）。未測定の speed_key だけ 20・200 イオンで試走し、
        続けて同時本数の試し撃ちで best_conc と curve を決める（ブロッキング）。
        起動時間・best_conc・curve は `speeds` で読める。"""
        with self._lock:
            self._begin("estimating")
        try:
            if not self._cancel.is_set():
                self._settle_no_draw()
            todo: dict[str, TrimInput] = {}
            inputs: dict[str, TrimInput] = {}
            for j in jobs:
                k = speed_key(j.inp)
                inputs.setdefault(k, j.inp)
                if k not in self._speeds or self._speeds[k].get("drawing_fallback"):
                    todo.setdefault(k, j.inp)
            if todo and not self._cancel.is_set():
                self._phase = "trial"
                self._measure(todo)
            tune = {k: inp for k, inp in inputs.items()
                    if k in self._speeds and not self._speeds[k].get("drawing_fallback")
                    and (next_conc(_curve(self._speeds[k]), self.workers, _ladder(self._speeds[k])) is not None
                         or needs_split(self._speeds[k], self.workers) is not None)}
            if tune and not self._cancel.is_set():
                self._phase = "ladder"
                self._tune(tune)
            self._phase = "preview"
            self._shoot_previews(jobs)
            out = {}
            for j in jobs:
                sp = self._speeds.get(speed_key(j.inp))
                if sp:
                    out[j.id] = sp["sec_per_ion"]
            return out
        finally:
            with self._lock:
                self._state = "cancelled" if self._cancel.is_set() else "idle"
                self._phase, self._ladder_conc = "", 0

    def _shoot_previews(self, jobs: list[Job]) -> None:
        """ジョブごとに試し撃ちを 1 本ずつ走らせ、飛跡と止まった深さを previews に入れる（時間は速さに使わない）。
        失敗しても estimate は失敗にしない（理由を preview_errors に残す）。出力は work_dir/_preview/<id>/ に毎回作り直す。"""
        with self._lock:
            self.previews, self.preview_errors = {}, {}
        if not jobs or self._cancel.is_set():
            return
        todo = deque({j.id: j for j in jobs}.values())
        fatal: list = []
        try:
            runtime = ensure_runtime(self.srim_dir, self.work_dir)
        except Exception as e:  # noqa: BLE001
            with self._lock:
                self.preview_errors = {j.id: i18n.t("run.sched.est_prep", error=e) for j in todo}
            return

        def loop(slot: int, wdir: Path) -> None:
            while True:
                with self._lock:
                    if self._cancel.is_set() or not todo:
                        return
                    j = todo.popleft()
                dest = self.work_dir / "_preview" / _safe_name(j.id)
                shutil.rmtree(dest, ignore_errors=True)
                inp = preview_input(j.inp)
                try:
                    res = self._execute(slot, wdir, inp, limit=1)
                    if res is None or self._cancel.is_set():
                        _discard_outputs(wdir)
                        return
                    run, code, _ = res
                    if code != 0:
                        _discard_outputs(wdir)
                        raise PreviewError(_exit_reason(run, code, i18n.t("run.what.estimate")))
                    run.collect(dest)
                    pv = build_preview(dest, inp)
                except PreviewError as e:
                    err = str(e)
                except OSError as e:
                    err = i18n.t("run.sched.est_output", error=e)
                except Exception as e:  # noqa: BLE001  1 本の失敗で残りの試し撃ちを止めない
                    err = i18n.t("run.sched.est_unexpected", error=e)
                else:
                    with self._lock:
                        self.previews[j.id] = pv
                    continue
                shutil.rmtree(dest, ignore_errors=True)
                with self._lock:
                    self.preview_errors[j.id] = err

        self._pool(1, runtime, loop, fatal)
        if fatal:
            err = i18n.t("run.sched.est_failed", error=fatal[0])
            with self._lock:
                for j in todo:
                    self.preview_errors.setdefault(j.id, err)

    def _trials(self, todo: dict[str, TrimInput], runtime: Path, no_draw: bool | None
                ) -> tuple[dict[tuple[str, int], float], dict[str, str], list]:
        """20・200 イオンの試走を 1 本ずつ走らせる。(壁時計秒, キーごとの失敗の理由, 致命的な例外)。"""
        tasks = deque((k, n, replace(inp, n_ions=n, seed=s, disk=(0, 0, 0, 0, 0, 0), autosave=0))
                      for k, inp in todo.items() for n, s in zip(TRIAL_IONS, TRIAL_SEEDS))
        times: dict[tuple[str, int], float] = {}
        failures: dict[str, str] = {}
        fatal: list = []

        def loop(slot: int, wdir: Path) -> None:
            while True:
                with self._lock:
                    if self._cancel.is_set() or not tasks:
                        return
                    k, n, inp = tasks.popleft()
                res = self._execute(slot, wdir, inp, no_draw=no_draw)
                if res is None or self._cancel.is_set():
                    return
                run, code, secs = res
                _discard_outputs(wdir)
                if code == 0 and self._fell_back(run):
                    failures[k] = i18n.t("run.sched.speed_not_saved", reason=run.no_draw_reason or i18n.t("run.reason_unknown"))
                elif code == 0:
                    times[(k, n)] = secs
                else:
                    failures[k] = _exit_reason(run, code, i18n.t("run.what.estimate"))

        self._pool(1, runtime, loop, fatal)   # 1 本ずつ：同時に走らせると秒/イオンがロック待ちで汚れる（R15）
        return times, failures, fatal

    def _measure(self, todo: dict[str, TrimInput]) -> None:
        """未測定のキーの試走。描画を止めた試走が失敗したキーは、描画ありで測り直してその速さで見積もる
        （drawing_fallback の印を付け、次の見積もりで描画を止めた試走をやり直す。知らせを出す）。"""
        runtime = ensure_runtime(self.srim_dir, self.work_dir)
        times, failures, fatal = self._trials(todo, runtime, None)
        fallback: dict[str, str] = {}
        if self._nd and failures and not fatal and not self._cancel.is_set():
            redo = {k: todo[k] for k in failures}
            t2, f2, fatal = self._trials(redo, runtime, False)
            for k in redo:
                if all((k, n) in t2 for n in TRIAL_IONS):
                    fallback[k] = failures.pop(k)
                    times.update({(k, n): t2[(k, n)] for n in TRIAL_IONS})
                elif k in f2:
                    failures[k] = f2[k]
        # 描画を止めると本数に比例して伸びるので、物理コア数まで安く試す（R30）
        lad = nodraw.ladder(physical_cores()) if self._nd else None
        with self._lock:
            for k in todo:
                if all((k, n) in times for n in TRIAL_IONS):
                    self._speeds[k] = fit_speed(times[(k, TRIAL_IONS[0])], times[(k, TRIAL_IONS[1])])
                    if k in fallback:
                        self._speeds[k]["drawing_fallback"] = True
                    elif lad:
                        self._speeds[k]["ladder"] = lad
            self._save_speeds()
            if fallback:
                why = "; ".join(sorted(set(fallback.values())))
                self.no_draw_notice = i18n.t("run.sched.nodraw_fallback", reason=why)
        if fatal:
            raise fatal[0]
        if failures and not self._cancel.is_set():
            raise SchedulerError("; ".join(sorted(set(failures.values()))))

    def _tune(self, todo: dict[str, TrimInput]) -> None:
        """speed_key ごとに同時本数を 1, 2, 3, 4, 6, 8, 12, 16（上限まで）と上げて総スループットを測り、
        止める規則（choose_conc）に当たるまで続ける。段ごとに保存するので、中止しても次は続きから。
        描画を止めた試し撃ちが失敗したキーは、そこまでの曲線で止めて（初期値より少なくはしない）次のキーへ進む。"""
        runtime = ensure_runtime(self.srim_dir, self.work_dir)
        for k, inp in todo.items():
            sp = self._speeds[k]
            n = min(LADDER_IONS[1], max(LADDER_IONS[0], round(LADDER_STEP_SEC / sp["sec_per_ion"])))
            curve = _curve(sp)
            lad = _ladder(sp)
            while (c := next_conc(curve, self.workers, lad)) is not None:
                if self._cancel.is_set():
                    return
                self._phase, self._ladder_conc = "ladder", c
                try:
                    wall = self._ladder_wall(inp, c, n, runtime)
                except SchedulerError as e:
                    if not self._nd:
                        raise
                    with self._lock:
                        self.no_draw_notice = i18n.t("run.sched.ladder_partial", error=e)
                    break
                tp = None if wall is None else ladder_throughput(c, n, wall, sp["overhead_sec"])
                if tp is None:
                    break
                curve[c] = tp
                with self._lock:
                    self._speeds[k] = {**self._speeds[k], "best_conc": choose_conc(curve),
                                       "curve": {str(x): curve[x] for x in sorted(curve)}}
                self._save_speeds()
            self._split_step(k, inp, n, runtime)

    def _split_step(self, k: str, inp: TrimInput, n: int, runtime: Path) -> None:
        """選んだ同時本数で、試し撃ちの 4 分の 1 の大きさをもう 1 段走らせ、起動秒と秒/イオンを分ける。
        試し撃ちの総スループットには同時起動の遅れ（16 本で 3〜5 秒）が混ざるので、そのままイオン数に比例させると
        大きいジョブほど長く見積もる（40,000 イオンで見積もり ÷ 実測 1.32、2026-12-11）。"""
        sp = self._speeds[k]
        c = needs_split(sp, self.workers)
        if c is None or self._cancel.is_set():
            return
        self._phase, self._ladder_conc = "split", c
        tp = _curve(sp)[c]
        o1 = sp["overhead_sec"]
        wall_large = c * n / tp + o1                 # ladder_throughput の逆（試し撃ちの段の壁時計）
        n_small = max(1, n // 4)
        try:
            wall_small = self._ladder_wall(inp, c, n_small, runtime)
        except SchedulerError:
            wall_small = None
        if wall_small is None:
            if self._cancel.is_set():
                return
            o, s = o1, c / tp                           # 分けられなければ今までと同じ扱い（繰り返し測らない）
        else:
            o, s = fit_split(c, n_small, wall_small, n, wall_large, o1, tp)
        with self._lock:
            spl = {str(x): list(v) for x, v in _split(self._speeds[k]).items()}
            spl[str(c)] = [o, s]
            self._speeds[k] = {**self._speeds[k], "split": spl}
        self._save_speeds()

    def _ladder_wall(self, inp: TrimInput, conc: int, n: int, runtime: Path) -> float | None:
        """conc 本を同時に（1 本 n イオン・種はすべて別）走らせ、最初の起動から最後の終了までの壁時計秒を返す。
        中止されたら None。"""
        for slot in range(1, conc + 1):   # 時計の外で用意する（初回はフォルダごとコピーする）
            prepare_worker(self.srim_dir, self.work_dir, slot, runtime_dll=runtime)
        tasks = deque(replace(inp, n_ions=n, seed=LADDER_SEED0 + i, disk=(0, 0, 0, 0, 0, 0), autosave=0)
                      for i in range(conc))
        spans: list[tuple[float, float]] = []
        codes: list[int] = []
        errs: list[str | None] = []
        fell: list[str] = []
        fatal: list = []

        def loop(slot: int, wdir: Path) -> None:
            with self._lock:
                if self._cancel.is_set() or not tasks:
                    return
                t = tasks.popleft()
            t0 = time.perf_counter()
            res = self._execute(slot, wdir, t)
            t1 = time.perf_counter()
            if res is None:
                return
            _discard_outputs(wdir)
            with self._lock:
                spans.append((t0, t1))
                codes.append(res[1])
                errs.append(getattr(res[0], "error_text", None))
                if self._fell_back(res[0]):
                    fell.append(res[0].no_draw_reason)

        self._pool(conc, runtime, loop, fatal)
        if fatal:
            raise fatal[0]
        if self._cancel.is_set() or len(spans) < conc or fell:   # 描くまま走った本があれば、この段は保存しない
            return None
        if any(codes):
            bad = next(c for c in codes if c)
            i = next(i for i, c in enumerate(codes) if c)
            raise SchedulerError(errs[i] or _exit_reason(None, bad, i18n.t("run.what.ladder")))
        return max(e for _, e in spans) - min(s for s, _ in spans)

    # ---- 実行 ----

    def start(self, jobs: list[Job]) -> None:
        """全ジョブのチャンクを 1 本のキューに入れ、別スレッドで実行を始める。"""
        if not jobs:
            raise SchedulerError("run.sched.no_jobs")
        with self._lock:
            self._begin("running")
            self._recs, self._queue = [], deque()
            self._checking = self.no_draw_wanted and not self._nd_settled
        if self._checking:
            # 初回だけ自己確認（約 10 秒）。分割と同時本数はその結果の速さで決める。
            # その間も state は running のまま（cancel() が確認中の TRIM を止められるように）
            try:
                if not self._cancel.is_set():
                    self._settle_no_draw()
            except BaseException:
                with self._lock:
                    self._state, self._checking = "idle", False
                raise
            finally:
                self._checking = False
        with self._lock:     # 確認中に中止されていたら、_run がすぐ戻って全ジョブを中止で確定する（判定は保存されない）
            try:
                day = datetime.now().strftime("%Y%m%d")
                recs, queue = [], deque()
                self._live = {}
                self._summary_rows, self.summary_path = {}, None
                for j in jobs:
                    key = speed_key(j.inp)
                    # 同時本数は分割の図と同じ関数で決める：手動（threads ≥ 1）はちょうどその本数、おまかせ（0）は
                    # 保存した速さ（試走・試し撃ち）から所要が一番短い本数（上限 workers）。チャンク数はその本数の倍数
                    conc, sec = resolve_conc(j, self._speeds.get(key), self.workers)
                    base = j.inp.seed if 1 <= j.inp.seed <= SEED_MAX else self._rng.randint(1, SEED_MAX)
                    chunks = plan_chunks(j, conc, sec, base)
                    rec = _JobRec(j, key, chunks, claim_job_dir(self.out_dir, j.name, day),
                                  next_seed=_wrap_seed(base + len(chunks)), used={c.seed for c in chunks},
                                  conc=conc)
                    if self.merge_as_you_go and len(chunks) > 1:
                        rec.merger = IncrementalMerge([c.n_ions for c in chunks],
                                                      EVENTS_ONLY_FILES if j.events_only else None)
                    recs.append(rec)
                    queue.extend((rec, c) for c in chunks)
            except BaseException:
                self._state = "idle"
                raise
            self._recs, self._queue = recs, queue
            self._thread = threading.Thread(target=self._run, daemon=True, name="srim-studio")
            self._thread.start()

    def _run(self) -> None:
        fatal: list = []
        try:
            if self._cancel.is_set():   # 始まる前に中止された
                return
            try:
                runtime = ensure_runtime(self.srim_dir, self.work_dir)
            except Exception as e:  # noqa: BLE001
                fatal.append(SchedulerError("run.sched.trim_prep", error=error_value(e)))
            else:
                # 走る TRIM の総数は門でどのジョブの conc も超えないので、スレッドと作業フォルダもその最大まで。
                # 手動の本数は workers より多くても削らない（ちょうどその本数で走らせる。アプリは workers をそれ以上で作る）
                most = max((rec.conc for rec in self._recs), default=self.workers)
                self._pool(min(len(self._queue), max(1, most)), runtime, self._run_loop, fatal)
        finally:
            self._finish(fatal)

    def _run_loop(self, slot: int, wdir: Path) -> None:
        while True:
            with self._lock:
                if self._cancel.is_set() or not self._queue:
                    return
                rec, chunk = self._queue.popleft()
                if rec.state == "failed" or chunk.state != "pending":
                    if chunk.state == "pending":
                        chunk.state = "cancelled"
                    continue
                ticket = self._take_ticket()   # 取り出した順に門を通す
            try:
                self._run_chunk(rec, chunk, slot, wdir, ticket)
            except BaseException as e:  # noqa: BLE001  このジョブだけ失敗にして次へ
                self._fail_job(rec, chunk, code_msg("run.unexpected", error=repr(e)))
            finally:
                self._drop_ticket(ticket)

    def _new_seed(self, rec: _JobRec) -> int:
        s = rec.next_seed
        while s in rec.used:
            s = _wrap_seed(s + 1)
        rec.used.add(s)
        rec.next_seed = _wrap_seed(s + 1)
        return s

    def _run_chunk(self, rec: _JobRec, chunk: Chunk, slot: int, wdir: Path, ticket=None) -> None:
        dest = rec.job_dir / "chunks" / f"c{chunk.index:03d}"
        reason = ""
        for attempt in range(2):
            if attempt:
                with self._lock:
                    chunk.seed = self._new_seed(rec)
            inp = replace(rec.job.inp, n_ions=chunk.n_ions, seed=chunk.seed)
            res = self._execute(slot, wdir, inp, rec, chunk, limit=rec.conc, ticket=ticket if not attempt else None)
            with self._lock:
                stop = self._cancel.is_set() or rec.state == "failed"
            if res is None or (stop and res[1] != 0):
                with self._lock:
                    chunk.state = "cancelled"
                return
            run, code, secs = res
            reason = self._collect(run, dest, code)
            if reason is None and rec.merger is not None:
                try:                         # ロックの外で。読めなくても finish が読み直す
                    rec.merger.add(chunk.index - 1, dest)
                except Exception:  # noqa: BLE001
                    pass
            if reason is None:
                if not self._fell_back(run):     # 描くまま走ったチャンクの速さは混ぜない
                    self._record_speed(rec.key, secs, chunk.n_ions)
                with self._lock:
                    chunk.state = "done"
                    chunk.no_draw = bool(getattr(run, "no_draw_applied", False))
                    why = getattr(run, "no_draw_reason", "")
                    if getattr(run, "no_draw", False) and not chunk.no_draw and why:
                        rec.nd_reasons.add(why)
                    merge = (not self._cancel.is_set() and rec.state == "running"
                             and all(c.state == "done" for c in rec.chunks))
                    if merge:
                        rec.state = "merging"
                if merge:
                    self._merge(rec)
                return
            if stop:
                with self._lock:
                    chunk.state = "cancelled"
                return
            if getattr(run, "error_text", None):   # 入力が原因のエラーが多いので、種を変えても繰り返さない
                self._fail_job(rec, chunk, code_msg("run.chunk_failed", index=chunk.index, reason=reason))
                return
        self._fail_job(rec, chunk, code_msg("run.chunk_retry_failed", index=chunk.index, reason=reason))

    @staticmethod
    def _collect(run: TrimRun, dest: Path, code: int) -> str | Msg | None:
        """チャンクの出力を集める。失敗の理由（rec.error に入る文。コード）か、うまくいけば None。"""
        if dest.exists():
            shutil.rmtree(dest)
        try:
            run.collect(dest)
        except OSError as e:
            return code_msg("run.collect_failed", error=str(e))
        if code != 0:
            return _dialog_value(run) or code_msg("run.trim_exit", code=code)
        if not (dest / "VACANCY.txt").is_file():
            return code_msg("run.vacancy_missing")
        return None

    def _fail_job(self, rec: _JobRec, chunk: Chunk | None, msg: str | Msg) -> None:
        with self._lock:
            if chunk is not None and chunk.state != "done":
                chunk.state = "failed"
            if rec.state in ("failed", "done"):
                return
            rec.state, rec.error = "failed", msg
            for c in rec.chunks:
                if c.state == "pending":
                    c.state = "cancelled"
            runs = [a.run for a in self._active.values() if a.rec is rec]
            self._slot_free.notify_all()
        _kill_all(runs)

    def _merge(self, rec: _JobRec) -> None:
        dirs = [rec.job_dir / "chunks" / f"c{c.index:03d}" for c in rec.chunks]
        try:
            if rec.merger is not None:
                rec.merger.finish(rec.job_dir / "merged", dirs)
            else:
                extra = {"only": EVENTS_ONLY_FILES} if rec.job.events_only else {}
                merge_job(dirs, [c.n_ions for c in rec.chunks], rec.job_dir / "merged", **extra)
        except MergeError as e:
            self._fail_job(rec, None, error_value(e))
            return
        except Exception as e:  # noqa: BLE001
            self._fail_job(rec, None, code_msg("run.merge_failed", error=str(e)))
            return
        try:
            if not rec.job.events_only:
                with self._lock:
                    rec.stage = "writing"
                self._on_job_merged(rec.job, list(rec.chunks), rec.job_dir)
        except Exception as e:  # noqa: BLE001
            self._fail_job(rec, None, code_msg("run.post_merge_failed", error=str(e)))
            return
        with self._lock:
            rec.state = "done"

    def _on_job_merged(self, job: Job, chunks: list[Chunk], job_dir: Path) -> None:
        """合算の直後に 1 回呼ばれる。プロファイル・要約などを書き、バッチ要約の行を溜める。
        例外はそのジョブの失敗になる（_merge が捕まえる）。"""
        from . import outputs  # outputs が scheduler を import するので遅延
        try:
            from importlib.metadata import version
            ver = version("srim-studio")
        except Exception:  # noqa: BLE001
            ver = "unknown"
        rec = next((r for r in self._recs if r.job.id == job.id), None)
        summary = outputs.finalize_job(job, chunks, job_dir, {"srim-studio": ver, "SRIM": "SRIM-2013"},
                                       no_draw=self._no_draw_record(chunks, rec))
        with self._lock:
            self._summary_rows[job.id] = {"job": job.name, "n_ions": job.inp.n_ions, **summary}

    def _no_draw_record(self, chunks: list[Chunk], rec: _JobRec | None) -> dict:
        """recipe.json の no_draw：設定・実際に止めたチャンク数・止められなかった理由・自己確認の判定。"""
        used = sum(1 for c in chunks if c.no_draw)
        v = self.no_draw_verdict
        return {
            "setting": self.no_draw_wanted,
            "used": self._nd and used > 0,
            "chunks_no_draw": used,
            "chunks_total": len(chunks),
            "fallback_reasons": sorted(rec.nd_reasons) if rec is not None else [],
            "self_check": None if v is None else {k: v.get(k) for k in
                                                  ("ok", "reason", "checked_at", "check", "pc",
                                                   "trim_sha256", "win32u_sha256")},
        }

    def _write_summary(self) -> str | None:
        """終わったジョブがあれば summary_*.csv を 1 回だけ書く。失敗しても実行は壊さず、理由を返す。"""
        from . import outputs
        with self._lock:
            rows = [self._summary_rows[r.job.id] for r in self._recs
                    if r.state == "done" and r.job.id in self._summary_rows]
        if not rows:
            return None
        try:
            self.summary_path = outputs.write_batch_summary(self.out_dir, rows)
        except Exception as e:  # noqa: BLE001
            return code_msg("run.sched.summary_failed", error=str(e))
        return None

    def _finish(self, fatal: list) -> None:
        err = error_value(fatal[0]) if fatal else None     # run 全体の失敗は rec.error に入る：コードのまま
        summary_err = self._write_summary()
        err = err or summary_err
        with self._lock:
            cancelled = self._cancel.is_set()
            for rec in self._recs:
                if rec.state in ("pending", "running", "merging"):
                    if cancelled:
                        rec.state = "cancelled"
                    else:
                        rec.state, rec.error = "failed", rec.error or err or code_msg("run.chunks_left")
                for c in rec.chunks:
                    if c.state in ("pending", "running"):
                        c.state = "cancelled"
            self._state = "cancelled" if cancelled else "done"
            self._error = err
            self._finished_at = datetime.now()

    # ---- 状態 ----

    def chunks(self, job_id: str) -> list[Chunk]:
        with self._lock:
            for rec in self._recs:
                if rec.job.id == job_id:
                    return [replace(c) for c in rec.chunks]
        return []

    def _chunk_fracs(self, rec: _JobRec, now: float) -> dict[int, float]:
        """走っているチャンクの進みの見込み（0〜0.95）：経過秒 ÷（起動 ＋ イオン数 × 秒/イオン）。表示だけ（画面の進み具合と、
        分割の絵で列にイオンが積もっていく様子。チャンクが終わるまで TRIM の進みは読めないので、速さの見込みから出す）。"""
        sp = self._speed_entry(rec.key) or {}
        s, o = sp.get("sec_per_ion"), sp.get("overhead_sec") or 0.0
        out = {}
        for a in self._active.values():
            if a.rec is rec and a.chunk is not None and s:
                out[a.chunk.index] = max(0.0, min(0.95, (now - a.t0) / (o + a.chunk.n_ions * s)))
        return out

    def chunk_fracs(self, job_id: str) -> dict[int, float]:
        """ジョブの走っているチャンクの進みの見込み {チャンクの番号: 0〜0.95}。"""
        with self._lock:
            now = time.perf_counter()
            rec = next((r for r in self._recs if r.job.id == job_id), None)
            return self._chunk_fracs(rec, now) if rec is not None else {}

    def status(self) -> dict:
        with self._lock:
            now = time.perf_counter()
            jobs = []
            for rec in self._recs:
                fr = self._chunk_fracs(rec, now)
                jobs.append({
                    "id": rec.job.id, "name": rec.job.name, "state": rec.state,
                    "done_ions": sum(c.n_ions for c in rec.chunks if c.state == "done"),
                    # 走っているチャンクの見込みの分も足したイオン数（表示だけ。done_ions は終わったチャンクだけ）
                    "est_ions": sum(c.n_ions for c in rec.chunks if c.state == "done")
                                  + sum(c.n_ions * fr.get(c.index, 0.0) for c in rec.chunks if c.state == "running"),
                    "total_ions": rec.job.inp.n_ions, "error": rec.error, "out_dir": str(rec.job_dir),
                    "chunks_done": sum(1 for c in rec.chunks if c.state == "done"), "chunks_total": len(rec.chunks),
                    "conc": rec.conc,
                    "stage": rec.stage if rec.state == "merging" else "",
                })
            eta, finish_at = None, None
            if self._state == "running":
                started = {id(a.chunk): now - a.t0 for a in self._active.values() if a.chunk is not None}
                todo = [(rec.key, c.n_ions, started.get(id(c)))
                        for rec in self._recs if rec.state in ("pending", "running")
                        for c in rec.chunks if c.state in ("pending", "running")]
                speeds = {rec.key: self._speed_entry(rec.key) for rec in self._recs}
                conc = {rec.key: rec.conc for rec in self._recs}
                most = max([self.workers] + list(conc.values()))      # 手動の本数が上限より多くても、その本数で割る
                eta = run_eta(todo, {k: v for k, v in speeds.items() if v}, most, conc)
                if eta is not None:
                    finish_at = (datetime.now() + timedelta(seconds=eta)).isoformat(timespec="seconds")
            elif self._state == "done" and self._finished_at is not None:
                eta, finish_at = 0.0, self._finished_at.isoformat(timespec="seconds")
            return {"state": self._state, "jobs": jobs, "eta_sec": eta, "finish_at": finish_at,
                    "workers": self.workers, "error": self._error,
                    "phase": self._phase if self._state == "estimating" else "", "ladder_conc": self._ladder_conc,
                    "background": {"hidden": self._desktop.ok and not self.background_reason,
                                   "reason": self.background_reason},
                    "no_draw": {"active": self._nd, "notice": self.no_draw_notice, "checking": self._checking}}
