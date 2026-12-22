"""ディグレーダー（エネルギー減衰ホイール）：モデル・2 つの定義のしかた・換算・検証・ジョブの組み立て・合成（Qt 非依存）。

ホイールはビームに付ける保存できる物。定義は 2 通りで、内部では同じ「穴と箔の重み＋ビームが当たる時間の割合」になる。
- スロット（mode="slots"）：スロットの総数と、各スロットに何を置くか（slot_map[i] = 種類の番号）。
- 割合（mode="fractions"）：種類ごとの割合 [%]。遮蔽の割合は任意（= ビームが試料に当たらない時間）。

物理の約束（R34 と更新）：
- 遮蔽でない種類ごとに TRIM のジョブを 1 本（箔は前の層。穴はふつうのジョブ）。表は箔＋試料の全体を
  100 ビンに数えるので、試料の部分だけを取り出し、深さを試料の表面からにして共通のビン（試料の厚さ ÷ 100）へ
  重なりの長さで配り直す。境界がビンの端に来るよう、試料の最後の層を少し厚くする。値は「入射したイオン 1 個あたり」
  のまま（箔で止まったイオンは試料に来ないだけ。割り戻さない）。TRIM.IN の深さの窓は使わない：
  窓を試料に絞ると窓の外（箔）の計算が粗くなり、箔で止まるイオンが実際に増えた（2026-12-11 の実測）。
- 合成 = Σ w_i × 種類 i のプロファイル。w_i = 種類 i の割合 ÷ 遮蔽以外の割合の合計（例：穴 3/15、Al 各 4/15）。
- Φ は「箔＋試料の積層に入射したイオン [ions/cm²]」（ホイールの開いた所を通ったイオン）。箔で止まった・
  跳ね返ったイオンは種類ごとの損失の割合として別に出す。透過の割合と抜けたあとの平均エネルギーは、箔だけの
  小さなジョブの TRANSMIT.txt から。
- 電流から照射時間を出すときは、ビームが積層に当たる時間の割合（duty = 遮蔽以外 ÷ 全体、例 15/18）で割る。
"""
from __future__ import annotations

import copy
import csv
import json
import math
import re
from dataclasses import asdict, dataclass, field, replace
from fractions import Fraction
from pathlib import Path

import numpy as np

from .library import english_name
from .materials import Material
from .scheduler import Job
from srim_studio import i18n

from .messages import CodedError, coded, coded_error, coded_join, coded_n, msg, render, saved_value
from .srimtxt import fmt_sci
from .trimin import Layer, TrimInput, ascii_name

KINDS = ("open", "foil", "shield")
KIND_KEY = {k: f"degrader.kind_label.{k}" for k in KINDS}   # 種類の名前（穴（素通し）・箔・遮蔽）の辞書のキー
MODES = ("slots", "fractions")
BINS = 100                     # TRIM の表の深さのビン数（標的全体を 100 等分）
TRANSMIT_IONS = 5000           # 箔だけのジョブの上限（透過の割合と平均エネルギーだけを見る）
SHIELD_SIGMAS = 3.0            # 遮蔽の判定：射影飛程 + 3σ（縦の広がり）≤ 厚さ なら止まる
# 材料か厚さの無い遮蔽の確認の 1 行（遮蔽はビームを止める物として扱う）の辞書のキー
SHIELD_STOPS_KEY = "degrader.judge.shield_declared"
FRACTION_TOL = 1e-6            # 割合の合計 100 % の許容 [%]
PRESETS_PATH = Path(__file__).parent / "data" / "degrader_presets.json"
DEGRADER_FILE = "degrader.json"
# 穴の種類のジョブの名前。結果の degrader.json・degrader_summary.csv に保存し、methods.txt では "open" と書く。
# 言語に依らない（画面では種類の名前を辞書から出す）
OPEN_LABEL = "穴"  # i18n: keep 結果フォルダに保存する穴の種類の名前（旧版の結果と同じ。画面は degrader.ed.kind.open）


def kind_label(kind: str) -> str:
    """種類の名前（穴（素通し）・箔・遮蔽）。"""
    return i18n.t(KIND_KEY[kind]) if kind in KIND_KEY else kind


class DegraderError(CodedError):
    """ディグレーダーの検証・計画・実行の失敗。コード（辞書のキー）か文（画面の側で作った文）を運ぶ。"""


# ---- モデル ----------------------------------------------------------------
@dataclass
class DegraderEntry:
    kind: str                              # open | foil | shield
    material: Material | None = None       # foil は必須。shield は任意（止まるかの確認に使う）
    thickness_um: float | None = None
    percent: float = 0.0                   # 割合モードでの割合 [%]（遮蔽も含めた全体に対して）
    label: str = ""                        # 空なら自動（「Al 5 µm」など）
    formula: str = ""                      # 材料が未解決のプリセット用（例 "Ta"）
    # 遮蔽はビームを止める物として扱う（本人 2026-12-15：「十分厚い」は遮蔽なら当たり前）。
    # 旧版の declared_stops（「十分厚い（本人確認）」）は読むときに捨てる

    def name(self) -> str:
        """画面の名前（今の言語）。"""
        return str(self.name_coded())

    def name_coded(self) -> str:
        """名前。自動の名前は今の言語の文で、コードも持つ（CodedStr。保存する失敗の理由・遮蔽の確認に入れても言語に依らない）。
        付けた名前（label）と「Al 5 µm」は文字列のまま。"""
        if self.label:
            return self.label
        mat = self.material.name if self.material else (self.formula or "")
        if self.kind == "open":
            return coded("degrader.ed.kind.open")
        what = f"{mat} {self.thickness_um:g} µm" if self.thickness_um else mat
        what = what.strip()
        if self.kind == "shield":
            return coded("degrader.judge.name.shield", what=what) if what else coded("degrader.ed.kind.shield")
        return what or coded("degrader.ed.kind.foil")

    def type_key(self) -> tuple:
        """同じ物理の種類なら同じキー（同じ箔を 2 行に分けて書いても 1 本のジョブにする）。"""
        if self.kind == "open":
            return ("open",)
        m = self.material
        sig = (m.formula, round(m.density, 9), tuple((a.symbol, round(a.stoich, 9), round(a.e_d, 6),
                                                      round(a.lattice, 6), round(a.surface, 6)) for a in m.atoms)) \
            if m else (self.formula,)
        return (self.kind, sig, round(self.thickness_um or 0.0, 6))

    def to_dict(self) -> dict:
        return {"kind": self.kind, "material": self.material.to_dict() if self.material else None,
                "thickness_um": self.thickness_um, "percent": self.percent, "label": self.label,
                "formula": self.formula}

    @staticmethod
    def from_dict(d: dict) -> "DegraderEntry":
        """旧版の保存（declared_stops を含む）も読む。その値は使わない（遮蔽はいつも止める扱い）。"""
        m = d.get("material")
        t = d.get("thickness_um")
        return DegraderEntry(str(d["kind"]), Material.from_dict(m) if m else None, None if t is None else float(t),
                             float(d.get("percent", 0.0)), d.get("label", ""), d.get("formula", ""))


@dataclass
class Degrader:
    id: str
    name: str
    mode: str = "slots"
    n_slots: int = 0
    entries: list[DegraderEntry] = field(default_factory=list)
    slot_map: list[int | None] = field(default_factory=list)   # スロット i に置いた種類の番号（None は未割り当て）
    note: str = ""
    preset_id: str = ""            # 元にしたプリセット（複製して編集したら残すが、preset は False）
    used_at: str = ""

    def counts(self) -> list[int]:
        c = [0] * len(self.entries)
        for v in self.slot_map:
            if v is not None and 0 <= v < len(c):
                c[v] += 1
        return c

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "mode": self.mode, "n_slots": self.n_slots,
                "entries": [e.to_dict() for e in self.entries], "slot_map": list(self.slot_map),
                "note": self.note, "preset_id": self.preset_id, "used_at": self.used_at}

    @staticmethod
    def from_dict(d: dict) -> "Degrader":
        mode = d.get("mode", "slots")
        if mode not in MODES:
            raise ValueError(f"mode: {mode}")
        return Degrader(str(d["id"]), str(d.get("name", "")), mode, int(d.get("n_slots", 0)),
                        [DegraderEntry.from_dict(e) for e in d.get("entries", [])],
                        [None if v is None else int(v) for v in d.get("slot_map", [])],
                        d.get("note", ""), d.get("preset_id", ""), d.get("used_at", ""))


# ---- 内部の形（重みと duty） -----------------------------------------------
@dataclass(frozen=True)
class Mix:
    shares: list            # 種類ごとの全体に対する割合（slots は Fraction、fractions は float）
    weights: list           # 種類ごとの重み（遮蔽は 0、遮蔽以外の合計 1）
    duty: object            # ビームが積層に当たる時間の割合
    normalized: bool        # 割合の合計が 100 % でなく、正規化した


def mix(d: Degrader) -> Mix:
    """検証で error が無い前提。slots は Fraction で正確に、fractions は float。"""
    if d.mode == "slots":
        total = d.n_slots
        shares = [Fraction(c, total) for c in d.counts()]
        normalized = False
    else:
        raw = [max(float(e.percent), 0.0) for e in d.entries]
        s = sum(raw)
        if not s > 0:
            raise DegraderError("degrader.judge.fraction_zero")
        shares = [x / s for x in raw]
        normalized = abs(s - 100.0) > FRACTION_TOL
    ns = sum((sh for sh, e in zip(shares, d.entries) if e.kind != "shield"), Fraction(0) if d.mode == "slots" else 0.0)
    if not ns > 0:
        raise DegraderError("degrader.judge.shield_only")
    weights = [(sh / ns if e.kind != "shield" else sh * 0) for sh, e in zip(shares, d.entries)]
    return Mix(shares, weights, ns, normalized)


def frac_text(v) -> str:
    if v == 0:
        return "0"
    return f"{v.numerator}/{v.denominator}" if isinstance(v, Fraction) else f"{float(v) * 100:.4g} %"


# ---- 検証 ------------------------------------------------------------------
def validate(d: Degrader) -> tuple[list[str], list[str]]:
    """(エラー, 注意)。エラーがあれば計算できない。遮蔽が止めるかは check_shields（SR Module が要る）。
    文は今の言語で、コードも持つ（CodedStr。計算の失敗として保存するときはコード）。"""
    errs, warns = [], []
    if not d.name.strip():
        errs.append(coded("degrader.judge.name_empty"))
    if d.mode not in MODES:
        errs.append(coded("degrader.judge.mode_unknown", mode=d.mode))
        return errs, warns
    if not d.entries:
        errs.append(coded("degrader.judge.no_entries"))
        return errs, warns
    for i, e in enumerate(d.entries, 1):
        lab = coded("degrader.judge.entry", i=i, name=e.name_coded())
        if e.kind not in KINDS:
            errs.append(coded("degrader.judge.kind_unknown", entry=lab, kind=e.kind))
            continue
        if e.kind == "foil":
            if e.material is None:
                errs.append(coded("degrader.judge.foil_no_material", entry=lab))
            elif not (e.material.density > 0 and e.material.atoms):
                errs.append(coded("degrader.judge.material_incomplete", entry=lab))
            if e.thickness_um is None or not (math.isfinite(e.thickness_um) and e.thickness_um > 0):
                errs.append(coded("degrader.judge.foil_thickness", entry=lab))
        if e.kind == "shield":      # 遮蔽は止める物として扱う。材料と厚さは任意（あれば SR Module で飛程と比べられる）
            if e.thickness_um is not None and not (math.isfinite(e.thickness_um) and e.thickness_um > 0):
                errs.append(coded("degrader.judge.shield_thickness", entry=lab))
    if d.mode == "slots":
        if d.n_slots < 1:
            errs.append(coded("degrader.judge.slots_min"))
        if len(d.slot_map) != d.n_slots:
            errs.append(coded("degrader.judge.slot_map_count", got=len(d.slot_map), n=d.n_slots))
        bad = [i + 1 for i, v in enumerate(d.slot_map) if v is not None and not 0 <= v < len(d.entries)]
        if bad:
            errs.append(coded_n("degrader.judge.slot_bad_entry", len(bad), slots=", ".join(map(str, bad))))
        empty = [i + 1 for i, v in enumerate(d.slot_map) if v is None]
        if empty:
            errs.append(coded_n("degrader.judge.slots_unassigned", len(empty), slots=", ".join(map(str, empty[:10])),
                                more=" …" if len(empty) > 10 else ""))
        unused = [e.name() for e, c in zip(d.entries, d.counts()) if c == 0]
    else:
        vals = [e.percent for e in d.entries]
        if any(not (math.isfinite(v) and v >= 0) for v in vals):
            errs.append(coded("degrader.err.percent"))
        s = sum(v for v in vals if math.isfinite(v))
        if not s > 0:
            errs.append(coded("degrader.judge.fraction_zero"))
        elif abs(s - 100.0) > FRACTION_TOL:
            warns.append(coded("degrader.judge.fraction_total", total=f"{s:.6g}"))
        unused = [e.name() for e in d.entries if e.percent == 0]
    if unused:
        warns.append(coded("degrader.judge.unused", names=i18n.t("degrader.summary.sep").join(unused)))
    if not errs:
        try:
            mix(d)
        except DegraderError as ex:
            errs.append(coded_error(ex))
    return errs, warns


# ---- 2 つの定義の換算 --------------------------------------------------------
def to_fractions(d: Degrader) -> Degrader:
    """スロット → 割合（正確：割合 = スロット数 ÷ 総数 × 100）。"""
    out = copy.deepcopy(d)
    out.mode = "fractions"
    for e, c in zip(out.entries, d.counts()):
        e.percent = 100.0 * c / d.n_slots if d.n_slots else 0.0
    return out


def to_slots(d: Degrader, n_slots: int) -> tuple[Degrader, list[dict], list[str]]:
    """割合 → スロット（最大剰余法で合計 n_slots の整数に丸める）。(新しい定義, 種類ごとの丸め, 注意)。
    並びは種類の順にまとめて置く（実機の並びと違えばスロットの画面で直す）。"""
    if n_slots < 1:
        raise DegraderError("degrader.judge.slots_min")
    # スロットで定義中なら今のスロット数から（percent は作った時の値のままのことがある）
    raw = [float(c) for c in d.counts()] if d.mode == "slots" else [max(float(e.percent), 0.0) for e in d.entries]
    s = sum(raw)
    if not s > 0:
        raise DegraderError("degrader.judge.fraction_zero")
    exact = [x / s * n_slots for x in raw]
    counts = [math.floor(x) for x in exact]
    order = sorted(range(len(exact)), key=lambda i: (-(exact[i] - counts[i]), i))
    for i in order[: n_slots - sum(counts)]:
        counts[i] += 1
    out = copy.deepcopy(d)
    out.mode, out.n_slots = "slots", n_slots
    out.slot_map = [i for i, c in enumerate(counts) for _ in range(c)]
    report, warns = [], []
    for e, x, c in zip(d.entries, raw, counts):
        want = x / s * 100
        got = 100.0 * c / n_slots
        report.append({"label": e.name(), "percent": want, "slots": c, "percentAfter": got, "errorPct": got - want})
        if c == 0 and x > 0:
            warns.append(coded("degrader.judge.zero_slots", name=e.name_coded(), pct=f"{want:.3g}", slots=n_slots))
    worst = max((abs(r["errorPct"]) for r in report), default=0.0)
    if worst > 1e-9:
        warns.append(coded_n("degrader.judge.rounding", n_slots, dev=f"{worst:.3g}"))
    return out, report, warns


# ---- プリセット ----------------------------------------------------------------
def builtin_presets() -> list[dict]:
    """同梱プリセット。名前・メモ・種類の名前（label）は呼んだ時の言語（辞書 presetdata.degrader.<id>.*）。
    プリセットから作ったディグレーダーは、その時の文を利用者のデータとして持つ。"""
    out = json.loads(PRESETS_PATH.read_text(encoding="utf-8"))
    for p in out:
        key = f"presetdata.degrader.{p['id']}"
        p["name"], p["note"] = i18n.t(f"{key}.name"), i18n.t(f"{key}.note")
        for g in p["groups"]:
            if "id" in g:
                g["label"] = i18n.t(f"{key}.{g.pop('id')}")
    return out


def degrader_from_preset(p: dict, new_id: str, resolve=None) -> Degrader:
    """プリセット（JSON）から作る。resolve(formula) -> Material（材料の一覧・文献の値で作る）。
    作れない元素などは材料を空のまま残し、formula に元の化学式を残す（検証で知らせる）。"""
    entries, slot_map = [], []
    for k, g in enumerate(p["groups"]):
        mat = None
        if g.get("formula") and resolve is not None:
            try:
                mat = resolve(g["formula"])
            except (ValueError, KeyError):
                mat = None
        entries.append(DegraderEntry(g["kind"], mat, g.get("thickness_um"), 0.0, g.get("label", ""),
                                     g.get("formula", "")))
        if "slot_order" not in p:
            slot_map += [k] * int(g["count"])
    if "slot_order" in p:      # 実機の並び（12 時を 0 番に時計回り）
        slot_map = [int(v) for v in p["slot_order"]]
    d = Degrader(new_id, p["name"], "slots", len(slot_map), entries, slot_map, p.get("note", ""), p["id"])
    for e, c in zip(d.entries, d.counts()):
        e.percent = 100.0 * c / d.n_slots
    return d


# ---- ジョブの組み立て ----------------------------------------------------------
@dataclass
class TypePlan:
    key: str
    label: str
    kind: str
    material: Material | None
    thickness_um: float
    share: object
    weight: object
    entries: list[int]
    stack: Job
    transmit: Job | None = None
    aligned: bool = True          # 箔と試料の境界が TRIM のビンの端にそろっているか
    window_A: float = 0.0         # 表の深さの範囲の下端 Xmax [Å]（0 は標的全体）。標的より深くして境界をビンの端にそろえる

    def adjustment(self) -> str:
        """表の深さの範囲を変えた・境界を按分した、の一言（今の言語。コードも持つ）。無ければ ""。"""
        if self.window_A > 0:
            return coded("degrader.judge.window", label=self.label, xmax=f"{self.window_A / 1e4:.4g}")
        if self.kind == "foil" and not self.aligned:
            return coded("degrader.judge.unaligned", label=self.label)
        return ""


@dataclass
class DegraderPlan:
    degrader: Degrader
    sample: TrimInput           # 試料だけ（箔なし）。合成した結果の trim_input になる
    base_name: str
    types: list[TypePlan]
    duty: object
    shields: list[DegraderEntry]
    normalized: bool = False

    def jobs(self) -> list[Job]:
        out = []
        for t in self.types:
            out.append(t.stack)
            if t.transmit is not None:
                out.append(t.transmit)
        return out


def _foil_layer(m: Material, thickness_um: float) -> Layer:
    return Layer(f"{m.name} foil", thickness_um * 1e4, m.density, copy.deepcopy(m.atoms),
                 density_source=m.density_source or None)


def _aligned_window(foil_A: float, total_A: float) -> tuple[float, bool]:
    """箔と試料の境界を TRIM の 100 ビンの端にそろえる。標的（層）は変えず、表の深さの範囲 [0, Xmax] を
    標的の底より少し深くする：Xmax = 100·f/k（k = floor(100·f/全体)）。範囲が標的全体を含むので計算は変わらない
    （実機で確認：窓 0〜標的より深い所と、窓なしで RANGE_3D の止まった位置が同じ）。標的の一部だけに絞った窓は
    窓の外の計算を粗くするので使わない。(Xmax [Å]（0 は窓なし）, そろったか)。"""
    k = math.floor(BINS * foil_A / total_A + 1e-9)
    if k < 1:
        return 0.0, False
    x = BINS * foil_A / k
    if abs(x - total_A) <= 1e-9 * total_A:
        return 0.0, True
    return x, True


def plan_jobs(d: Degrader, sample: Job, transmit_ions: int = TRANSMIT_IONS) -> DegraderPlan:
    """遮蔽でない種類ごとに積層のジョブ（深さの窓は使わない：R34 の見直し。窓の外は TRIM の計算が粗くなり、
    箔の中で止まるイオンが実際に増えた）。箔の種類には箔だけの透過のジョブも付ける。"""
    errs, _ = validate(d)
    if errs:
        raise DegraderError(saved_value(coded_join(errs)))
    mx = mix(d)
    groups: dict[tuple, list[int]] = {}
    for i, e in enumerate(d.entries):
        if e.kind != "shield" and mx.weights[i] > 0:
            groups.setdefault(e.type_key(), []).append(i)
    inp = sample.inp
    types, n_foil = [], 0
    for idx in groups.values():
        e = d.entries[idx[0]]
        share = sum((mx.shares[i] for i in idx[1:]), mx.shares[idx[0]])
        weight = sum((mx.weights[i] for i in idx[1:]), mx.weights[idx[0]])
        if e.kind == "open":
            key, label = "open", OPEN_LABEL
            stack = Job(f"{sample.id}__deg_open", f"{sample.name}_deg_open", replace(inp, plot_window_A=(0.0, 0.0)),
                        sample.split)
            types.append(TypePlan(key, label, "open", None, 0.0, share, weight, idx, stack))
            continue
        n_foil += 1
        key = f"foil{n_foil}"
        label = e.label or _foil_label(e.material, e.thickness_um)
        tag = f"{key}_{ascii_name(e.material.name, 'foil')}_{e.thickness_um:g}um"
        foil = _foil_layer(e.material, e.thickness_um)
        layers = copy.deepcopy(inp.layers)
        xmax, aligned = _aligned_window(foil.width_A, foil.width_A + sum(ly.width_A for ly in layers))
        stack_inp = replace(inp, layers=[foil, *layers], plot_window_A=(0.0, xmax), title=f"{inp.title} deg {tag}")
        stack = Job(f"{sample.id}__deg_{key}", f"{sample.name}_deg_{tag}", stack_inp, sample.split)
        seed = inp.seed + 1 if inp.seed else 0
        t_inp = replace(inp, layers=[copy.deepcopy(foil)], n_ions=max(1, min(inp.n_ions, transmit_ions)), calc=1,
                        seed=seed, disk=(0, 1, 1, 0, 0, 0), plot_window_A=(0.0, 0.0), title=f"{inp.title} T {tag}")
        transmit = Job(f"{sample.id}__deg_{key}_T", f"{sample.name}_deg_{tag}_T", t_inp, False, events_only=True)
        types.append(TypePlan(key, label, "foil", e.material, float(e.thickness_um), share, weight, idx, stack,
                              transmit, aligned, xmax))
    shields = [e for e in d.entries if e.kind == "shield"]
    return DegraderPlan(copy.deepcopy(d), inp, sample.name, types, mx.duty, shields, mx.normalized)


# ---- 結果の読み取りと合成 ------------------------------------------------------
def rebin(lo: np.ndarray, hi: np.ndarray, val: np.ndarray, edges: np.ndarray) -> np.ndarray:
    """ビンごとに一定の密度 val（[lo, hi]）を、新しいビン edges に重なりの長さで配り直す（積分は保たれる）。"""
    out = np.zeros(len(edges) - 1)
    for j in range(len(edges) - 1):
        ov = np.clip(np.minimum(hi, edges[j + 1]) - np.maximum(lo, edges[j]), 0.0, None)
        out[j] = float((ov * val).sum()) / (edges[j + 1] - edges[j])
    return out


_COUNT = {w: re.compile(rf"{w} Ions\s*=\s*([0-9.]*)") for w in ("Transmitted", "Backscattered")}


def read_type_profile(merged_dir: Path, foil_A: float, sample_A: float, n_ions: int, bins: int = BINS) -> dict:
    """箔＋試料の全体の表（窓なし）を読み、試料の部分を試料の表面から [0, sample_A] の共通の bins 個に
    配り直す。勘定（入射 1 個あたり）：箔で止まった・試料で止まった・後方散乱・試料を突き抜けた。"""
    from .outputs import _tables
    merged_dir = Path(merged_dir)
    vac, rng = _tables(merged_dir)
    hi_A = vac[:, 0]
    if not (len(hi_A) == len(rng) and np.allclose(rng[:, 0], hi_A, rtol=1e-6)):
        raise DegraderError("degrader.judge.depth_mismatch", folder=merged_dir.parent.name)
    lo_A = np.concatenate(([0.0], hi_A[:-1]))
    width = hi_A - lo_A
    vac_v, ion_v = vac[:, 1].astype(float), rng[:, 1].astype(float)
    # 箔の部分の重なり（境界のビンは長さで按分。そろえていれば按分は起きない）
    in_foil = np.clip(np.minimum(hi_A, foil_A) - lo_A, 0.0, None)
    in_sample = width - in_foil
    stopped_foil = float((ion_v * in_foil).sum() * 1e-8)
    stopped_sample_all = float((ion_v * in_sample).sum() * 1e-8)
    text = (merged_dir / "RANGE.txt").read_bytes().decode("latin-1")
    counts = {}
    for w, rx in _COUNT.items():
        m = rx.search(text)
        counts[w] = float(m.group(1)) if m and m.group(1) else 0.0
    edges = np.linspace(0.0, sample_A, bins + 1) / 1e4
    # 試料の中にある部分だけ。表の深さの範囲が標的より深いとき、底をまたぐビンの値は「ビン幅あたり」なので、
    # 標的の中の長さあたりに直す（そのビンの中身はすべて標的の中）
    bottom = foil_A + sample_A
    s_lo_A, s_hi_A = np.maximum(lo_A, foil_A), np.minimum(hi_A, bottom)
    inside = s_hi_A - s_lo_A
    keep = inside > 1e-9
    scale = np.where((hi_A > bottom + 1e-6) & keep, width / np.where(keep, inside, 1.0), 1.0)
    s_lo, s_hi = (s_lo_A - foil_A) / 1e4, (s_hi_A - foil_A) / 1e4
    vac_s = rebin(s_lo[keep], s_hi[keep], (vac_v * scale)[keep], edges)
    ion_s = rebin(s_lo[keep], s_hi[keep], (ion_v * scale)[keep], edges)
    straddle = bool(((lo_A < foil_A - 1e-6) & (hi_A > foil_A + 1e-6)).any())
    book = {"stopped_in_foil_fraction": stopped_foil,
            "stopped_in_sample_fraction": float((ion_s * np.diff(edges) * 1e-4).sum()),
            "stopped_beyond_sample_fraction": max(0.0, stopped_sample_all - float((ion_s * np.diff(edges) * 1e-4).sum())),
            "backscattered_fraction_stack": counts["Backscattered"] / n_ions,
            "transmitted_fraction_stack": counts["Transmitted"] / n_ions,
            "boundary_bin_mixed": straddle}
    book["balance"] = (book["stopped_in_foil_fraction"] + book["stopped_in_sample_fraction"]
                       + book["stopped_beyond_sample_fraction"] + book["backscattered_fraction_stack"]
                       + book["transmitted_fraction_stack"])
    return {"depth_um": edges[1:], "vac": vac_s, "ion": ion_s, "book": book,
            "bin_um": float(width[0] / 1e4)}


# T/B、イオン番号（桁が増えると T に詰まる：T10000）、Z、エネルギー [eV]
_EVENT_ROW = re.compile(r"^([TB])\s*(\d+)\s+(\d+)\s+(\S+)")


def _event_energies(path: Path, tag: str) -> list[float]:
    if not path.is_file():
        return []
    out = []
    for ln in path.read_bytes().decode("latin-1").splitlines():
        m = _EVENT_ROW.match(ln)
        if m and m.group(1) == tag:
            out.append(float(m.group(4)))
    return out


def transmission(merged_dir: Path, n_ions: int) -> dict:
    """箔だけのジョブ：透過・後方散乱・止まった割合と、透過したイオンのエネルギー [keV]。"""
    merged_dir = Path(merged_dir)
    t = _event_energies(merged_dir / "TRANSMIT.txt", "T")
    b = _event_energies(merged_dir / "BACKSCAT.txt", "B")
    e = np.array(t) / 1e3
    return {"n_ions": n_ions, "transmitted": len(t), "backscattered": len(b),
            "transmitted_fraction": len(t) / n_ions, "backscattered_fraction": len(b) / n_ions,
            "stopped_fraction": max(0.0, 1 - (len(t) + len(b)) / n_ions),
            "loss_fraction": 1 - len(t) / n_ions,
            "mean_energy_keV": float(e.mean()) if e.size else None,
            "energy_sd_keV": float(e.std()) if e.size > 1 else None}


@dataclass
class DegraderResult:
    depth_um: np.ndarray
    combined_vac: np.ndarray
    combined_ion: np.ndarray
    types: list[dict]        # key, label, weight, vac, ion, stats
    duty: object
    sample: TrimInput


def combine(plan: DegraderPlan, stack_dirs: dict[str, Path], transmit_dirs: dict[str, Path]) -> DegraderResult:
    """stack_dirs・transmit_dirs は種類の key → ジョブのフォルダ（merged/ を含む）。
    共通のビンは試料の厚さ（ユーザーの値）を 100 等分。箔のジョブはビンが粗い（全体 ÷ 100）ので配り直す。"""
    sample_A = sum(ly.width_A for ly in plan.sample.layers)
    depth, out = None, []
    vac_sum = ion_sum = None
    for t in plan.types:
        off = t.thickness_um * 1e4 if t.kind == "foil" else 0.0
        p = read_type_profile(Path(stack_dirs[t.key]) / "merged", off, sample_A, t.stack.inp.n_ions)
        if depth is None:
            depth = p["depth_um"]
            vac_sum, ion_sum = np.zeros_like(depth), np.zeros_like(depth)
        w = float(t.weight)
        vac_sum += w * p["vac"]
        ion_sum += w * p["ion"]
        b = p["book"]
        stats = {**b, "source_bin_um": p["bin_um"], "window_A": t.window_A, "aligned": t.aligned,
                 "vac_per_ion_in_sample": float((p["vac"] * np.diff(p["depth_um"], prepend=0.0) * 1e4).sum())}
        if t.transmit is not None and t.key in transmit_dirs:
            stats.update(transmission(Path(transmit_dirs[t.key]) / "merged", t.transmit.inp.n_ions))
        elif t.kind == "open":
            stats.update({"transmitted_fraction": 1.0, "loss_fraction": 0.0,
                          "mean_energy_keV": plan.sample.beam.energy_keV})
        out.append({"key": t.key, "label": t.label, "kind": t.kind, "thickness_um": t.thickness_um,
                    "share": t.share, "weight": t.weight, "vac": p["vac"], "ion": p["ion"], "stats": stats})
    return DegraderResult(depth, vac_sum, ion_sum, out, plan.duty, plan.sample)


# ---- 書き出し（ふつうの結果フォルダの形にして、既存の解析・結果一覧にそのまま載せる） ------------
def _synthetic_tables(depth_um: np.ndarray, vac: np.ndarray, ion: np.ndarray, n_ions: int, what: str) -> tuple[str, str]:
    head = [f"SRIM Studio degrader: {what} (computed from TRIM runs; not a TRIM output file)",
            f" Total Ions calculated ={n_ions:.2f}", "",
            "   TARGET     VAC/ION     VAC/ION", "   DEPTH       TOTAL       (unused)", "   (Ang.)", "-----------"]
    v = [f"{fmt_sci(d * 1e4)}  {fmt_sci(a)}  {fmt_sci(0.0)}" for d, a in zip(depth_um, vac)]
    r = [f"{fmt_sci(d * 1e4)}  {fmt_sci(a)}  {fmt_sci(0.0)}" for d, a in zip(depth_um, ion)]
    head_r = [head[0], head[1], "", "   DEPTH     IONS        RECOILS", "   (Ang.)  (Atoms/cm3)/(Atoms/cm2)", "-----------"]
    return "\r\n".join(head + v) + "\r\n", "\r\n".join(head_r + r) + "\r\n"


def wheel_text(n_slots: int) -> str:
    """英文の「an 18-slot degrader wheel」。数の読みが母音で始まる 8・80〜89・800〜899・11・18 は an（スロットは 1000 まで）。"""
    article = "an" if str(n_slots).startswith("8") or n_slots in (11, 18) else "a"
    return f"{article} {n_slots}-slot degrader wheel"


def _composition_text(plan: DegraderPlan) -> str:
    d = plan.degrader
    mx = mix(d)
    parts = []
    counts = d.counts()
    for i, (e, sh) in enumerate(zip(d.entries, mx.shares)):
        if sh == 0:
            continue
        what = "open" if e.kind == "open" else (
            f"{(english_name(e.material.name) if e.material else e.formula) or 'foil'} "
            f"{_um(e.thickness_um)} {'shield' if e.kind == 'shield' else 'foil'}")
        if d.mode == "slots":
            parts.append(f"{counts[i]} x {what}")
        else:
            parts.append(f"{what} {float(sh) * 100:.3g}%")
    head = wheel_text(d.n_slots) if d.mode == "slots" else "a rotating energy degrader"
    return f"{head} ({', '.join(parts)})"


def _um(t) -> str:
    return f"{t:g} um" if t else "(thickness not set)"


def _window_text(plan: DegraderPlan) -> str:
    if not any(t.window_A > 0 for t in plan.types):
        return ""
    return (" For the foil runs the TRIM depth tally range was set slightly beyond the target bottom so that the "
            "foil/sample boundary falls on a bin edge; the target itself was not changed.")


def methods_text(plan: DegraderPlan, n_ions: int, version: str) -> str:
    from .outputs import ed_text, input_sources_text
    ws = "; ".join(f"{_type_name(t)} {frac_text(t.weight)}" for t in plan.types)
    text = (f"The sample was irradiated through {_composition_text(plan)}. Each open or foil slot type was simulated "
            f"as a separate SRIM-2013 run ({n_ions} ions each) with the foil as a front layer; the sample part of each "
            f"depth profile was extracted and re-binned by overlap onto {BINS} common bins, so vacancies in the foils "
            f"are excluded and depths are measured from the sample surface.{_window_text(plan)} The profiles were combined as the slot-weighted average over the non-shield slots ({ws}); "
            f"profiles are per ion incident on the foil/sample stack, and the shield slots set the beam-on fraction "
            f"of {frac_text(plan.duty)} (SRIM Studio {version}).")
    # 論文の 1 文には試料の値だけ（箔・遮蔽の材料の出典は references.txt に載る）
    extra = " ".join(t for t in (ed_text(plan.sample), input_sources_text(plan.sample)) if t)
    return f"{text} {extra}" if extra else text


def _references_input(plan: DegraderPlan) -> TrimInput:
    """引用リスト用：すべての箔（と材料の分かる遮蔽）の層＋試料。"""
    layers = [_foil_layer(t.material, t.thickness_um) for t in plan.types if t.kind == "foil"]
    layers += [_foil_layer(e.material, e.thickness_um or 1.0) for e in plan.shields if e.material is not None]
    return replace(plan.sample, layers=[*layers, *copy.deepcopy(plan.sample.layers)])


def saved_references_input(block: dict, sample: TrimInput) -> TrimInput:
    """保存した結果（recipe.json の degrader の欄）から、計算した時と同じ引用リスト用の入力を作り直す。"""
    return _references_input(plan_jobs(Degrader.from_dict(block["degrader"]), Job("refs", "refs", sample)))


def _type_name(t: TypePlan) -> str:
    """論文の英文に入れる種類の名前：穴は "open"、箔は材料（ライブラリの材料は英語の名前）と厚さ。付けた名前はそのまま。"""
    if t.kind == "open":
        return "open"
    if t.label and t.label != _foil_label(t.material, t.thickness_um):
        return t.label
    return f"{english_name(t.material.name)} {_um(t.thickness_um)}"


def _foil_label(m: Material, thickness_um: float) -> str:
    return f"{m.name} {thickness_um:g} µm"


def type_methods_text(plan: DegraderPlan, t: TypePlan, n_ions: int, version: str) -> str:
    """種類ごとの結果の methods.txt の 1 段落目。"""
    m = (f"Slot type '{_type_name(t)}' of {_composition_text(plan)}: "
         f"{n_ions} ions in SRIM-2013 with the foil as a front layer; depths from the sample surface, foil vacancies "
         f"excluded, per ion incident on the stack (SRIM Studio {version}).")
    if t.window_A > 0:
        m += (f" The TRIM depth tally range was set to 0-{t.window_A / 1e4:.4g} um (beyond the target bottom) so "
              f"that the foil/sample boundary falls on a bin edge; the target was not changed.")
    return m


def _summary_block(plan: DegraderPlan, res: DegraderResult) -> dict:
    """結果の degrader.json の中身。注意の文は、旧い欄（adjustments・warnings）に日本語、新しい欄（*_msgs）にコード。"""
    d = plan.degrader
    adj = [t.adjustment().coded for t in plan.types if t.adjustment()]
    warns = [msg("degrader.judge.boundary_mixed", label=t["label"]) for t in res.types if t["stats"].get("boundary_bin_mixed")]
    return {"degrader": d.to_dict(), "duty": float(plan.duty), "duty_text": frac_text(plan.duty),
            "normalized": plan.normalized, "adjustments": [render(m, "ja") for m in adj],
            "warnings": [render(m, "ja") for m in warns], "adjustment_msgs": adj, "warning_msgs": warns,
            "types": [{k: (float(v) if k in ("share", "weight") else v) for k, v in t.items() if k not in ("vac", "ion")}
                      | {"weight_text": frac_text(t["weight"]), "share_text": frac_text(t["share"])} for t in res.types]}


def _write_result_dir(folder: Path, res_inp: TrimInput, depth, vac, ion, n_ions: int, what: str, block: dict,
                      methods: str, versions: dict, ref_inp: TrimInput, references_db) -> None:
    from .outputs import CSV_HEADER, _write_png
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "merged").mkdir(exist_ok=True)
    vtxt, rtxt = _synthetic_tables(depth, vac, ion, n_ions, what)
    (folder / "merged" / "VACANCY.txt").write_bytes(vtxt.encode("latin-1"))
    (folder / "merged" / "RANGE.txt").write_bytes(rtxt.encode("latin-1"))
    with open(folder / "profile.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(CSV_HEADER)
        w.writerows(zip(depth.tolist(), vac.tolist(), ion.tolist()))
    _write_png(folder / "profile.png", {"depth_um": depth.tolist(), "vac_per_A_ion": vac.tolist(),
                                        "ion_dist": ion.tolist()})
    recipe = {"job": {"id": folder.name, "name": folder.name, "split": False},
              "trim_input": asdict(replace(res_inp, n_ions=n_ions)), "degrader": block, "versions": dict(versions)}
    (folder / "recipe.json").write_text(json.dumps(recipe, ensure_ascii=False, indent=2), encoding="utf-8")
    text = methods
    try:
        from .references import methods_sentence, write_references
        text += "\n\n" + methods_sentence(write_references(folder, ref_inp, db=references_db))
    except OSError:
        pass
    (folder / "methods.txt").write_text(text + "\n", encoding="utf-8")


def _saved_check(c: dict) -> dict:
    """遮蔽の確認の行を保存の形に：旧い欄 label・text は日本語、コードは label_msg・msg（check_shields が付ける）。"""
    out = dict(c)
    if isinstance(c.get("msg"), dict):
        out["text"] = render(c["msg"], "ja")
    if "label_msg" in c:
        out["label"] = render(c["label_msg"], "ja")
    return out


def write_results(plan: DegraderPlan, res: DegraderResult, bundle: Path, versions: dict,
                  shield_checks: list[dict] | None = None, references_db: tuple | None = None) -> dict:
    """bundle/combined（合成）と bundle/type_<key>（種類ごと、深さは試料の表面から）を結果フォルダの形で書き、
    bundle/degrader.json と degrader_summary.csv に重み・duty・損失・透過を書く。書いた要約を返す。"""
    bundle = Path(bundle)
    bundle.mkdir(parents=True, exist_ok=True)
    n = plan.sample.n_ions
    ver = str(versions.get("srim-studio") or "unknown")
    summary = _summary_block(plan, res)
    # 遮蔽の確認の文：旧い欄 text は日本語、コードは msg（check_shields が付ける）
    summary["shield_checks"] = [_saved_check(c) for c in shield_checks or []]
    ref_inp = _references_input(plan)
    methods = methods_text(plan, n, ver)
    folders = {"combined": bundle / "combined"}
    _write_result_dir(folders["combined"], plan.sample, res.depth_um, res.combined_vac, res.combined_ion, n,
                      "combined profile", {**summary, "role": "combined"}, methods, versions, ref_inp, references_db)
    for t in res.types:
        name = f"type_{t['key']}"
        folders[t["key"]] = bundle / name
        # 種類ごとのプロファイルは「そのスロットを通ったイオン 1 個あたり」。その Φ はスロットの時間の割合で溜まる
        blk = {**summary, "role": "type", "type_key": t["key"], "duty": float(t["share"]),
               "duty_text": frac_text(t["share"]), "wheel_duty": summary["duty"]}
        m = type_methods_text(plan, next(x for x in plan.types if x.key == t["key"]), n, ver)
        _write_result_dir(folders[t["key"]], plan.sample, res.depth_um, t["vac"], t["ion"], n, f"slot type {t['key']}",
                          blk, m, versions, ref_inp, references_db)
    summary["folders"] = {k: str(v) for k, v in folders.items()}
    (bundle / DEGRADER_FILE).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    cols = ["key", "label", "weight", "share", "transmitted_fraction", "loss_fraction", "stopped_fraction",
            "backscattered_fraction", "mean_energy_keV", "energy_sd_keV", "stopped_in_sample_fraction",
            "vac_per_ion_in_sample"]
    with open(bundle / "degrader_summary.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for t in summary["types"]:
            st = t["stats"]
            w.writerow([t["key"], t["label"], t["weight"], t["share"], *(st.get(c, "") for c in cols[4:])])
    return summary


def recipe_duty(recipe: dict) -> float:
    """recipe.json の中身にディグレーダーがあれば、そのビームが当たる時間の割合。無ければ 1。
    欄があるのに割合が読めなければ、1 とみなさず ValueError（照射時間を短く出してしまうため）。"""
    block = recipe.get("degrader")
    if not block:
        return 1.0
    duty = block.get("duty") if isinstance(block, dict) else None
    if not isinstance(duty, (int, float)) or isinstance(duty, bool) or not 0 < duty <= 1 + 1e-9:
        raise ValueError(f"duty: {duty!r}")
    return float(duty)


# ---- SR Module による確認 -----------------------------------------------------
def check_shields(d: Degrader, beam, table_for) -> list[dict]:
    """table_for(material) -> StoppingTable（SR Module）。射影飛程＋SHIELD_SIGMAS·σ と厚さを比べる。
    beam は trimin.Beam（energy_keV を使う）。材料か厚さの無い遮蔽は比べずに「止める」（遮蔽はビームを止める物）。"""
    out = []
    for e in d.entries:
        if e.kind != "shield":
            continue
        nm = e.name_coded()
        row = {"label": str(nm), "label_msg": saved_value(nm), "thickness_um": e.thickness_um, "range_um": None,
               "straggle_um": None, "stops": None}
        if e.material is None or not e.thickness_um:
            row.update(stops=True, text=coded(SHIELD_STOPS_KEY))
        else:
            try:
                tb = table_for(e.material)
                rp, sd = tb.at(beam.energy_keV, "range_um"), tb.at(beam.energy_keV, "long_strag_um")
                need = rp + SHIELD_SIGMAS * sd
                row.update(range_um=rp, straggle_um=sd, stops=bool(need <= e.thickness_um))
                row["text"] = coded("degrader.judge.shield_stops" if row["stops"] else "degrader.judge.shield_may_not_stop",
                                    rp=f"{rp:.3g}", sigmas=f"{SHIELD_SIGMAS:g}", need=f"{need:.3g}",
                                    thickness=f"{e.thickness_um:g}")
            except Exception as ex:  # noqa: BLE001  SR Module が無い・失敗しても計算は止めない
                row["text"] = coded("degrader.judge.shield_unchecked", error=ex)
        row["msg"] = row["text"].coded       # 結果の degrader.json に保存するときのコード（旧い欄 text は日本語にする）
        row["text"] = str(row["text"])
        out.append(row)
    return out


def foil_estimates(d: Degrader, beam, table_for) -> list[dict]:
    """箔を抜けたあとのエネルギーの見積もり（CSDA、SR Module）。TRIM を走らせる前の目安。"""
    out = []
    for e in d.entries:
        if e.kind != "foil" or e.material is None or not e.thickness_um:
            continue
        row = {"label": e.name(), "thickness_um": e.thickness_um, "energy_out_keV": None, "range_um": None}
        try:
            tb = table_for(e.material)
            row["range_um"] = tb.at(beam.energy_keV, "range_um")
            row["energy_out_keV"] = tb.residual_energy(beam.energy_keV, e.thickness_um)
            row["text"] = (i18n.t("degrader.judge.foil_stops") if row["energy_out_keV"] <= 0 else
                           i18n.t("degrader.judge.foil_exit", energy=f"{row['energy_out_keV'] / 1000:.3g}"))
        except Exception as ex:  # noqa: BLE001
            row["text"] = i18n.t("degrader.judge.foil_unestimated", error=ex)
        out.append(row)
    return out


def safe_dir_name(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", ascii_name(s, "degrader")).strip("._") or "degrader"


# ---- 実行（Runner を 1 本使い、全種類のジョブを 1 つのキューで走らせる） ---------------------
def run_plan(runner, plan: DegraderPlan) -> tuple[dict[str, Path], dict[str, Path]]:
    """runner.start → wait。1 本でも失敗・中止なら DegraderError。(種類 → 積層のジョブのフォルダ, 種類 → 透過のフォルダ)。"""
    runner.start(plan.jobs())
    runner.wait()
    st = runner.status()
    by_id = {j["id"]: j for j in st.get("jobs", [])}
    bad = [j for j in by_id.values() if j["state"] != "done"]
    if st.get("state") != "done" or bad:
        # 入れ子の失敗の理由もコードのまま（保存したあとで言語を変えても、その言語で出る）。状態の語（cancelled など）は訳さない
        why = (msg("_join", sep="; ", items=[msg("degrader.judge.job_failed", name=j["name"], error=j.get("error") or j["state"])
                                             for j in bad]) if bad else st.get("error") or st.get("state"))
        err = DegraderError("degrader.judge.not_finished", why=why)
        # 中止（理由の無い cancelled）を含むか。画面の側は文を見ずにこれで中止と失敗を分ける
        err.cancelled = (any(not j.get("error") and j["state"] == "cancelled" for j in bad) if bad
                         else not st.get("error") and st.get("state") == "cancelled")
        raise err
    stack = {t.key: Path(by_id[t.stack.id]["out_dir"]) for t in plan.types}
    trans = {t.key: Path(by_id[t.transmit.id]["out_dir"]) for t in plan.types if t.transmit is not None}
    return stack, trans


def finish(plan: DegraderPlan, stack_dirs: dict, transmit_dirs: dict, bundle: Path, versions: dict,
           shield_checks: list[dict] | None = None, references_db: tuple | None = None) -> dict:
    res = combine(plan, stack_dirs, transmit_dirs)
    return write_results(plan, res, bundle, versions, shield_checks, references_db)

