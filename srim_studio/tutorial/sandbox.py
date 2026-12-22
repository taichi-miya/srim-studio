"""練習用の作業（%LOCALAPPDATA%\\SRIMStudio\\tutorial\\）を作る。Qt 非依存。

- 例題 A・B の結果フォルダを results\\ に写す（取り込んだ結果として履歴に出る）。例題 B の degrader.json の folders は
  同梱では相対パスなので、写すときにこの PC の絶対パスに戻す（種類ごとの重ねがそのパスで結果を探すため）。
- 1 本の計算を通す（設計 TM00_CS02 §2）：練習の材料は 1 つ（m-tut）。本人が第 1 章で SiC を入れ、第 2 章で Si のビームを作り、
  第 3 章でバッチを作って走らせ、第 4 章でその結果を開く。章から始めたときは、前の章の終わりの状態を用意する（§8.2）。
- 本人の workspace.json と結果のフォルダには触らない（このモジュールは練習用の場所だけを書く）。
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import stat
import sys
from datetime import datetime, timedelta
from pathlib import Path

from srim_studio import i18n
from srim_studio.core import library
from srim_studio.core.config import config_dir
from srim_studio.core.degrader import DEGRADER_FILE, Degrader
from srim_studio.core.materials import Material
from srim_studio.core.references import references_txt_in
from srim_studio.core.sequence import new_sequence
from srim_studio.core.trimin import TargetAtom
from srim_studio.core.workspace import BeamObj, CalcObj, LayerSpec, MaterialObj, Workspace

from .answers import A_DIR, B_DIR, example_json

SANDBOX_NAME = "tutorial"
MAT_ID, HE_ID, SI_ID, WHEEL_B_ID, SEQ_ID = "m-tut", "b-tut-he", "b-tut-si", "dg-tut-b", "s-tut"
START_THICK_UM = 1.0          # 第 1 章の枠の厚さ（新しい材料の既定と同じ。1.5 は本人が入れる）
CH1_THICK_UM = 1.5            # 第 1 章で入れる厚さ（第 3 章の試し撃ちで突き抜ける）
FIX_THICK_UM = 2.0            # 第 3 章で直す厚さ
PRACTICE_IONS = 10000
EXAMPLE_LIBRARY = {"A": "sic-3c", "B": "f82h"}       # 例題の試料のライブラリの id（層の名前はその名前）
PREFIX_KEY = {"A.kp": "A_kp", "A.fc": "A_fc", "B.combined": "B_combined"}   # 履歴の名前に付ける「例題 A：」など
KASADA = "presetdata.degrader.kasada-18"
TEXT_FILES = ("ed_sources.txt", "references.txt")      # methods.txt はどの言語でも英語の名前


def sandbox_dir() -> Path:
    return config_dir() / SANDBOX_NAME


def result_id(folder: Path) -> str:
    """結果の id（workspace._result と同じ：絶対パスを normcase したもの）。"""
    return os.path.normcase(str(Path(folder).absolute()))


def practice_lang(ws: Workspace) -> str:
    """練習用の作業を作った言語（名前はこの言語で作る）。この印の無い旧い作業は日本語。
    この版の知らない言語（後の版で作った作業）は、いまの言語で代える（保存した値は書き換えない）。"""
    meta_ = ws.ui.get("tutorial") if isinstance(ws.ui, dict) else None
    lang = (meta_ or {}).get("lang") or "ja"
    return lang if lang in i18n.LANGUAGES else i18n.current()


def other_language(ws: Workspace) -> str | None:
    """練習用の作業を作った言語が、いまの言語と違えばその言語（章の文と一覧の名前が合わない）。同じか、知らない言語なら None。
    いまは隠している言語（i18n.RELEASE）でも、名前が合わないのは同じなので返す。"""
    lang = practice_lang(ws)
    return None if lang == i18n.current() else lang


def install_examples(results: Path, lang: str = "ja") -> dict[str, str]:
    """例題を results に写し、{別名: 結果フォルダ} を返す（A.kp・A.fc・B.combined・B.<種類>）。B の束のフォルダは B.bundle。
    写しの層の名前・ホイールの名前・遮蔽の名前・文の中の材料名と、references.txt の見出しと「使った値」は lang の言語にする
    （出典の文字列・書誌と TRIM の出力は同梱のまま）。"""
    results = Path(results)
    results.mkdir(parents=True, exist_ok=True)
    out: dict[str, str] = {}
    for key in ("kp", "fc"):
        dest = results / f"example_A_{key}"
        if dest.exists():
            _rmtree(dest)
        shutil.copytree(A_DIR / key, dest)
        _make_writable(dest)
        out[f"A.{key}"] = str(dest)
    bundle = results / "example_B"
    if bundle.exists():
        _rmtree(bundle)
    shutil.copytree(B_DIR, bundle, ignore=shutil.ignore_patterns("example.json"))
    _make_writable(bundle)
    data = json.loads((bundle / DEGRADER_FILE).read_text(encoding="utf-8"))
    data["folders"] = {k: str(bundle / v) for k, v in data["folders"].items()}
    _name_wheel_block(data, lang)
    (bundle / DEGRADER_FILE).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    out["B.bundle"] = str(bundle)
    for k, v in data["folders"].items():
        out[f"B.{k}"] = v
    # 履歴の名前（結果の名前は層の名前から作る）に「例題 A」「例題 B」と出す。写しの recipe.json だけを直す（TRIM の出力は同梱のまま）
    for key, folder in out.items():
        if key == "B.bundle":
            continue
        lib = EXAMPLE_LIBRARY[key[0]]
        name = library.display(lib, "name", lang)
        prefix = i18n.t_in(lang, f"tutorial.example.prefix.{PREFIX_KEY[key]}") if key in PREFIX_KEY else ""
        _name_recipe(Path(folder) / "recipe.json", prefix + name, lang, always=key in PREFIX_KEY)
        _rename_in_texts(Path(folder), library.display(lib, "name", "ja"), name)
        if lang != "ja":
            _references_in(Path(folder) / "references.txt", lang)
    return out


def _make_writable(tree: Path) -> None:
    """写しから読み取り専用の印を外す（copytree は同梱の例題に付いた印も写すので、次のリセットで消せなくなる）。"""
    for root, dirs, files in os.walk(tree):
        for name in (*dirs, *files):
            _clear_readonly(Path(root) / name)
    _clear_readonly(tree)


def _clear_readonly(p: Path) -> None:
    mode = os.stat(p).st_mode
    if not mode & stat.S_IWRITE:
        os.chmod(p, mode | stat.S_IWRITE)


def _rmtree(path: Path) -> None:
    """印つきの写し（直す前の版が作ったもの）も、印を外して消す。"""
    def retry(func, p, _exc):
        _clear_readonly(Path(p))
        func(p)
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=retry)
    else:
        shutil.rmtree(path, onerror=retry)


def _name_recipe(recipe: Path, name: str, lang: str, *, always: bool) -> None:
    """写しの recipe.json の層の名前と、例題 B のホイールの名前。always でなければ、変わったときだけ書く（同梱と同じ形で）。"""
    try:
        raw = recipe.read_text(encoding="utf-8")
        d = json.loads(raw)
        for ly in d["trim_input"]["layers"]:
            ly["name"] = name
        if isinstance(d.get("degrader"), dict):
            _name_wheel_block(d["degrader"], lang)
        if always:
            recipe.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        elif d != json.loads(raw):
            recipe.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError):
        pass


def _name_wheel_block(blk: dict, lang: str) -> None:
    """例題 B の degrader.json（と recipe.json の degrader）の、ホイールの名前・注記・遮蔽の名前を lang の言語に。"""
    d = blk.get("degrader")
    if not isinstance(d, dict):
        return
    ja_label, label = i18n.t_in("ja", f"{KASADA}.thick_ta"), i18n.t_in(lang, f"{KASADA}.thick_ta")
    d["name"] = i18n.t_in(lang, f"{KASADA}.name")
    d["note"] = i18n.t_in(lang, f"{KASADA}.note")
    for e in d.get("entries") or []:
        if e.get("label") == ja_label:
            e["label"] = label
    for c in blk.get("shield_checks") or []:
        for k in ("label", "label_msg"):          # 画面は label_msg を先に読む（札つきの名前は素の文字列）
            if c.get(k) == ja_label:
                c[k] = label


def _rename_in_texts(folder: Path, old: str, new: str) -> None:
    """ed_sources.txt・references.txt の中の材料名（日本語の名前）を lang の名前に。出典の文字列は変えない。"""
    if old == new or not old:
        return
    for fn in TEXT_FILES:
        p = folder / fn
        try:
            raw = p.read_bytes()
        except OSError:
            continue
        a, b = old.encode("utf-8"), new.encode("utf-8")
        if a in raw:
            p.write_bytes(raw.replace(a, b))


def _references_in(path: Path, lang: str) -> None:
    try:
        text = path.read_bytes().decode("utf-8")
    except (OSError, ValueError):
        return
    path.write_bytes(references_txt_in(text, lang).encode("utf-8"))


def example_a_material(name: str, library_id: str = "sic-3c") -> Material:
    ex = example_json(A_DIR)
    atoms = [TargetAtom(**a) for a in ex["target"]["atoms"]]
    recipe = json.loads((A_DIR / "kp" / "recipe.json").read_text(encoding="utf-8"))
    src = recipe["trim_input"]["layers"][0].get("density_source") or ""
    return Material(name, "SiC", float(ex["target"]["density"]), atoms, "", src, library_id)


def _example_b_wheel(lang: str) -> Degrader:
    d = Degrader.from_dict(copy.deepcopy(example_json(B_DIR)["wheel"]))
    d.id = WHEEL_B_ID
    d.name = i18n.t_in(lang, "tutorial.example.wheel_b_name")
    d.note = i18n.t_in(lang, f"{KASADA}.note")
    ja_label = i18n.t_in("ja", f"{KASADA}.thick_ta")
    for e in d.entries:
        if e.label == ja_label:
            e.label = i18n.t_in(lang, f"{KASADA}.thick_ta")
    return d


def _stamp(i: int) -> str:
    return (datetime(2026, 12, 15, 9, 0) + timedelta(minutes=i)).isoformat(timespec="seconds")


def meta(ws: Workspace) -> dict:
    return ws.ui.setdefault("tutorial", {}).setdefault("ids", {})


def material_is_sic(ws: Workspace) -> bool:
    m = ws.materials.get(MAT_ID)
    return bool(m and m.layers and m.layers[0].material.library_id == "sic-3c" and m.layers[0].material.atoms)


def _set_material(ws: Workspace, mat: Material, width_um: float) -> None:
    m = ws.materials.get(MAT_ID)
    name = i18n.t_in(practice_lang(ws), "tutorial.sandbox.material_name")
    if m is None:
        ws.materials[MAT_ID] = MaterialObj(MAT_ID, name, [LayerSpec(mat, width_um)], "", _stamp(1))
    else:
        m.layers = [LayerSpec(mat, width_um)]
        m.name = name


def _drop_unused(ws: Workspace, keep_beams: set[str]) -> None:
    """未実行のバッチと、実行済みのバッチが使っていないビームを消す（章をはじめからやり直すとき。実行済みは履歴に残す）。"""
    for cid in [c.id for c in ws.calcs.values() if c.state in ("draft", "failed", "cancelled")]:
        ws.calcs.pop(cid, None)
        for s in ws.sequences.values():
            s.remove(cid) if hasattr(s, "remove") else None
    used = {c.beam_id for c in ws.calcs.values()}
    for bid in [b for b in ws.beams if b not in keep_beams and b not in used]:
        ws.beams.pop(bid, None)


def _he_beam(ws: Workspace) -> None:
    ws.beams[HE_ID] = BeamObj(HE_ID, "He", None, 3000.0, 0.0, _stamp(2), charge=1)


def _si_beam(ws: Workspace) -> None:
    mass = float(example_json(A_DIR)["beam"]["mass"])
    ws.beams[SI_ID] = BeamObj(SI_ID, "Si", mass, 3000.0, 0.0, _stamp(3), charge=2)


def _wheels(ws: Workspace) -> None:
    """例題 B のホイールをいつも 1 つ置く（トグルを入れても勝手に作らず、一覧から選ぶ形になる）。ほかの外れたホイールは消す。"""
    used = {b.degrader_id for b in ws.beams.values() if b.degrader_id and b.id != HE_ID}
    for did in [d for d in ws.degraders if d != WHEEL_B_ID and d not in used]:
        ws.degraders.pop(did, None)
    if WHEEL_B_ID not in ws.degraders:
        ws.degraders[WHEEL_B_ID] = _example_b_wheel(practice_lang(ws))
    if HE_ID in ws.beams:
        ws.beams[HE_ID].degrader_id = ""


def build_chapter(ws: Workspace, chapter: str, has_srim: bool, *, fresh: bool = True) -> list[str]:
    """その章を「はじめから」始めるための用意。返り値は吹き出しに出す一言（用意したもの）。
    fresh=False は前の章から続けて来たとき（本人が作った物をそのまま使い、足りない物だけ足す）。"""
    m = meta(ws)
    lang = practice_lang(ws)
    sic = library.display("sic-3c", "name", lang)
    said: list[str] = []
    m["mat"] = MAT_ID
    m["he"] = HE_ID
    m["wheelB"] = WHEEL_B_ID
    if chapter == "1":
        if has_srim:
            _set_material(ws, Material(i18n.t_in(lang, "tutorial.sandbox.material_name"), "", 1.0, []), START_THICK_UM)
        else:          # 元素データが無いとライブラリから入れられない：SiC の写しを最初から入れておく（§8.4）
            _set_material(ws, example_a_material(i18n.t_in(lang, "tutorial.sandbox.copy_name")), START_THICK_UM)
        m.pop("si_beam", None)
        m.pop("calc", None)
        _drop_unused(ws, set())
    elif chapter == "2":
        if not material_is_sic(ws) or fresh:
            if not material_is_sic(ws):
                _set_material(ws, example_a_material(sic), CH1_THICK_UM)
                said.append(i18n.t("tutorial.sandbox.prepared.material"))
        if fresh:
            _drop_unused(ws, {HE_ID})
            m.pop("si_beam", None)
            m.pop("calc", None)
        _he_beam(ws)
        _wheels(ws)
    elif chapter == "3":
        if not material_is_sic(ws):
            _set_material(ws, example_a_material(sic), CH1_THICK_UM)
            said.append(i18n.t("tutorial.sandbox.prepared.material"))
        ws.materials[MAT_ID].layers[0].width_um = CH1_THICK_UM
        if HE_ID not in ws.beams:
            _he_beam(ws)
        _wheels(ws)
        si = m.get("si_beam")
        if si not in ws.beams:
            _si_beam(ws)
            m["si_beam"] = SI_ID
            said.append(i18n.t("tutorial.sandbox.prepared.beam"))
        m.pop("calc", None)
        m["prepared_calc"] = False
        if fresh:          # 章から始めた：バッチも用意する（前の章から続けて来たときは、本人が「次へ：計算」で作る）
            _drop_unused(ws, {HE_ID, m["si_beam"]})
            new = _new_calc_id(ws)
            ws.calcs[new] = CalcObj(new, MAT_ID, m["si_beam"], 30000, 1, [0] * 6, True, "draft", _stamp(4))
            m["calc"] = new
            m["prepared_calc"] = True
            said.append(i18n.t("tutorial.sandbox.prepared.calc"))
        s = ws.sequences.get(SEQ_ID)
        if s is None:
            s = new_sequence(i18n.t_in(lang, "tutorial.sandbox.sequence_name"))
            s.id = SEQ_ID
            ws.sequences[SEQ_ID] = s
        if m.get("calc") and s.group_of(m["calc"]) is None:
            s.place(m["calc"])
        ws.ui["setupTabs"] = [SEQ_ID]
        ws.ui["currentSeq"] = SEQ_ID
    elif chapter == "4":
        _wheels(ws)
    return said


def _new_calc_id(ws: Workspace) -> str:
    i = 1
    while f"c-tut3-{i}" in ws.calcs:
        i += 1
    return f"c-tut3-{i}"


def create(path: Path, results: Path, has_srim: bool) -> Workspace:
    """練習用の作業を空から作る（例題を写し、第 1 章の枠を作る）。"""
    ws = Workspace(Path(path))
    lang = i18n.current()          # 作った言語。以後の名前もこの言語（利用者のデータとして訳し直さない）
    aliases = install_examples(results, lang)
    ws.result_dirs = [aliases["B.bundle"]]
    ws.ui = {"step": 0, "inspector": {}, "tutorial": {"ids": {}, "aliases": aliases, "has_srim": has_srim, "lang": lang}}
    build_chapter(ws, "1", has_srim)
    s = new_sequence(i18n.t_in(lang, "tutorial.sandbox.sequence_name"))
    s.id = SEQ_ID
    ws.sequences[SEQ_ID] = s
    ws.hidden_results = [result_id(Path(v)) for k, v in aliases.items()
                         if k.startswith("B.") and k not in ("B.bundle", "B.combined")]
    ws.ui["setupTabs"] = [SEQ_ID]
    ws.ui["currentSeq"] = SEQ_ID
    ws.save()
    return ws


def open_or_create(path: Path, results: Path, has_srim: bool) -> tuple[Workspace, str]:
    """(練習用の作業, 知らせ)。壊れていれば作り直す。例題の結果が欠けていれば写し直す。"""
    ws = Workspace(Path(path))
    notice = ws.load() or ""
    meta_ = ws.ui.get("tutorial") if isinstance(ws.ui, dict) else None
    if notice or not meta_ or not Path(path).exists() or MAT_ID not in ws.materials:
        return create(path, results, has_srim), notice
    aliases = meta_.get("aliases") or {}
    if not all(Path(aliases.get(k, "")).is_dir() for k in ("A.kp", "A.fc", "B.combined")):
        aliases = install_examples(results, practice_lang(ws))
        meta_["aliases"] = aliases
        ws.result_dirs = [aliases["B.bundle"]]
        notice = i18n.t("tutorial.sandbox.examples_restored")
    keep = {result_id(Path(aliases[k])) for k in ("A.kp", "A.fc", "B.combined") if aliases.get(k)}
    ws.hidden_results = [h for h in ws.hidden_results if h not in keep]      # 例題を一覧から外していたら戻す（指摘 31）
    if bool(meta_.get("has_srim")) != has_srim:        # SRIM を取り込んだ・外した：第 1 章の枠を作り直す
        build_chapter(ws, "1", has_srim)
        meta_["has_srim"] = has_srim
    ws.save()
    return ws, notice
