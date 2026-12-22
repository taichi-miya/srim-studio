"""文献の候補の札（タグ）と ⓘ の中身（R37）。E_d・密度・結合エネルギー・質量・SRIM 使用例で共通。

札：実験値／計算値／評価値（＋MD・DFT・AIMD・電子線照射などの細目）、方位（〈100〉・[110]・方位平均（20 方向）・最小値）、
室温でない温度、相、「引用 405」（取得日はホバー）、「SRIM 使用例」。
方位・相は E_d の記録の note（「[A] phase bcc; direction <110>」）と method_detail（「146 directions」）から読む。
画面の書体に ⟨⟩ が無いので、〈〉（CJK の山かっこ）で書く。
表示の文は辞書（cand.*）から今の言語で作る。表はコード → キーで、import の時には t() しない。
"""
from __future__ import annotations

import re
from datetime import datetime

from srim_studio import i18n
from srim_studio.core.citeformat import doi_url, format_citation
from srim_studio.core.ed.model import EdRecord, Source
from srim_studio.core.ed.recommend import TRACE_MAX_AT_PCT, TRACE_NOTE_KEY, TRACE_TAG_KEY
from srim_studio.core.grades import ROOM_K, label as grade_label, reason_text
from srim_studio.core.params.model import conditions_label, phase_label

# 方法 → 札の名前のキー（handbook は札では評価値、xray_calc は実験値）
KIND_KEY = {"experiment": "cand.kind.experiment", "calculation": "cand.kind.calculation", "evaluated": "cand.kind.evaluated",
            "handbook": "cand.kind.evaluated", "xray_calc": "cand.kind.experiment", "spec": "cand.kind.spec",
            "literature_use": "cand.kind.literature_use", "derived": "cand.kind.derived",
            "srim_default": "material.source.srim_default", "srim_usage": "cand.kind.srim_usage"}
_PARAM_DETAIL_KEY = {"handbook": "cand.method.handbook", "xray_calc": "cand.detail.xray_calc", "derived": "cand.detail.derived"}
VERIFICATION_KEY = {"A": "cand.verification.A", "B": "cand.verification.B", "C": "cand.verification.C"}
ROOM_TOL_SHOW_K = 25.0   # これより室温から離れていれば温度の札を出す


def kind_label(method: str) -> str:
    """札の方法の名前（今の言語）。知らない方法はコードのまま。"""
    return i18n.t(KIND_KEY[method]) if method in KIND_KEY else method


def _param_detail(method: str) -> str:
    return i18n.t(_PARAM_DETAIL_KEY[method]) if method in _PARAM_DETAIL_KEY else ""


def verification_label(v: str) -> str:
    """確度の文（今の言語）。記録が無ければ「記録なし」。"""
    return i18n.t(VERIFICATION_KEY.get(v, "cand.verification.none"))


# method_detail の言葉 → 細目の札のコード（上から順に、重ならないように拾う）。AIMD・MD・DFT はそのまま出す
_DETAIL_RULES = [
    (r"\bAIMD\b", "AIMD"),
    (r"ML-potential MD", "ml_md"),
    (r"classical MD", "MD"),
    (r"\bDFT\b|\bGGA\b|\bLDA\b", "DFT"),
    (r"electron irradiation|electron damage|\belectrons\b|HVEM|\bTEM\b", "electron"),
    (r"resistivity", "resistivity"),
    (r"photoluminescence|EPR|color centers", "spectroscopy"),
    (r"estimated from correlation", "correlation"),
    (r"adopted from experiment", "adopted"),
    (r"recommended value \(compilation\)", "compilation"),
    (r"ASTM", "astm"),
]
_DETAIL_LITERAL = frozenset({"AIMD", "MD", "DFT"})


def _detail_label(code: str) -> str:
    return code if code in _DETAIL_LITERAL else i18n.t(f"cand.detail_tag.{code}")


def detail_tags(method_detail: str) -> list[str]:
    out = []
    for pat, code in _DETAIL_RULES:
        if re.search(pat, method_detail or "") and code not in out:
            if code == "DFT" and "AIMD" in out:
                continue   # AIMD は DFT の分子動力学。重ねて書かない
            out.append(code)
    return [_detail_label(c) for c in out]


def _note_fields(note: str) -> dict[str, str]:
    """「[A] phase bcc; direction <110>; …」から phase・direction・averaged・minimum を拾う。"""
    out: dict[str, str] = {}
    for part in re.split(r";(?![^()]*\))", re.sub(r"^\[[ABC]\]\s*", "", note or "")):   # 括弧の中の ; では切らない
        p = part.strip()
        for key in ("phase", "direction", "averaged", "minimum"):
            if p.startswith(key + " ") or p == key or p.startswith(key + "("):
                out.setdefault(key, p[len(key):].strip())
    return out


def _bracket(d: str) -> str:
    """<110> → 〈110〉。[110]・(111) はそのまま（〈〉は等価な方向の族、[] は 1 つの方向）。"""
    return re.sub(r"<([-\d\s]+)>", r"〈\1〉", d)


def _n_directions(*texts: str) -> int | None:
    for t in texts:
        m = re.search(r"(\d+)\s+(?:random\s+|low-index\s+)?directions", t or "")
        if m:
            return int(m.group(1))
    return None


def orientation_text(orientation: str, note: str = "", method_detail: str = "") -> str:
    """方位を言葉で正確に。例「〈100〉」「[11-20]（最小の方向）」「方位平均（20 方向）」「最小値（146 方向のうち）」。"""
    f = _note_fields(note)
    n = _n_directions(f.get("averaged", ""), f.get("minimum", ""), method_detail, note)
    if orientation == "resolved":
        d = f.get("direction", "")
        if not d:
            return i18n.t("cand.orient.resolved_unknown")
        m = re.match(r"normal to \((\S+?)\)(.*)$", d)
        if m:
            return i18n.t("cand.orient.plane_normal", plane=m.group(1))
        m = re.match(r"\(max; (\S+) or (\S+)\)", d)
        if m:
            return i18n.t("cand.orient.max_of", a=m.group(1), b=m.group(2))
        m = re.match(r"\((\d+)\) incidence", d)
        if m:
            return i18n.t("cand.orient.incidence", plane=m.group(1))
        if "basal plane" in d:
            return i18n.t("cand.orient.basal_normal")
        qual = ""
        if "minimum among low-index" in d:
            qual = "cand.orient.min_low_index"
        elif "(minimum" in d:
            qual = "cand.orient.min_direction"
        elif "(max" in d:
            qual = "cand.orient.max_direction"
        core = re.sub(r"\s*\(.*$", "", d).strip()
        if not re.match(r"^[<\[(]", core):
            return i18n.t("cand.orient.resolved_text", d=d)
        return i18n.t(qual, d=_bracket(core)) if qual else _bracket(core)
    if orientation == "averaged":
        if "Wyckoff" in f.get("averaged", ""):
            return i18n.t("cand.orient.averaged_wyckoff2" if "2 Wyckoff" in f.get("averaged", "") else "cand.orient.averaged")
        return i18n.tn("cand.orient.averaged_n", n) if n else i18n.t("cand.orient.averaged")
    if orientation == "minimum":
        if "orientation not considered" in f.get("minimum", ""):
            return i18n.t("cand.orient.minimum_any")
        return i18n.tn("cand.orient.minimum_n", n) if n else i18n.t("cand.orient.minimum")
    return i18n.t("cand.orient.unknown")


def _orient(r: EdRecord) -> str:
    if r.method == "srim_usage":
        return i18n.t("cand.orient.srim_input")
    return orientation_text(r.orientation, r.note, r.method_detail)


def phase_of(note: str) -> str:
    return _note_fields(note).get("phase", "")


_CELSIUS = re.compile(r"(-?\d+(?:\.\d+)?)\s*(?:°C|℃|deg\s?C\b)")


def temperature_k(t_K: float | None, *texts: str) -> tuple[float | None, str]:
    """(温度 K, 原文の書き方)。温度 K が記録に無く、条件・注記に「20 °C」があれば K = °C + 273.15 に直す。"""
    orig = ""
    for t in texts:
        m = _CELSIUS.search(t or "")
        if m:
            orig = m.group(0)
            if t_K is None:
                t_K = float(m.group(1)) + 273.15
            break
    return t_K, orig


def kelvin_tag(t_K: float | None) -> str:
    """札の文字：整数の K（例「293 K」）。分からなければ「温度不明」。"""
    return i18n.t("cand.temp.unknown") if t_K is None else f"{round(t_K):d} K"


def kelvin_card(t_K: float | None, orig: str) -> str:
    """ⓘ の札の文字：K（小数はそのまま）と、原文が °C ならその書き方。"""
    if t_K is None:
        return i18n.t("cand.temp.unknown_card")
    k = f"{t_K:g} K"
    return i18n.t("cand.temp.with_original", k=k, orig=orig) if orig else k


def temperature_text(t: float | None) -> str:
    if t is None or abs(t - ROOM_K) <= ROOM_TOL_SHOW_K:
        return ""
    return f"{t:g} K"


def citations_tip(src: Source | None) -> str:
    if src is None or src.citations is None:
        return ""
    d = src.citations_date or ""
    try:
        d = datetime.fromisoformat(d).strftime("%Y-%m-%d")
    except ValueError:
        pass
    return i18n.t("cand.tag.citations_tip", date=d) if d else "OpenAlex"


def _cite_tag(src: Source | None) -> dict | None:
    if src is None or src.citations is None:
        return None
    return {"text": i18n.t("cand.tag.citations", n=src.citations), "kind": "cite", "tip": citations_tip(src)}


def _check_tag(r) -> list[dict]:
    nc = getattr(r, "needs_check", "")
    return [{"text": i18n.t("cand.tag.needs_check"), "kind": "check", "tip": nc}] if nc else []


def via_text(r, via_src: Source | None) -> str:
    """孫引きの経路（例「Nordlund 2006, Table 1」）。無ければ空。"""
    loc = getattr(r, "via_locator", "") or ""
    if via_src is not None:
        first = via_src.authors.split(";")[0].split(",")[0].strip()
        who = f"{first} {via_src.year}" if via_src.year else first
        return f"{who}, {loc}" if loc else who
    return loc


def ed_tags(r: EdRecord, src: Source | None, srim_usage: bool = False) -> list[dict]:
    srim_usage = srim_usage or r.method == "srim_usage"
    tags = [{"text": kind_label(r.method), "kind": "method", "tip": r.method_detail}]
    if r.borrowed_host:   # 微量元素に母相の値を流用した派生の値（目立たせるので要確認と同じ見た目）
        tags.append({"text": i18n.t(TRACE_TAG_KEY), "kind": "check",
                     "tip": i18n.t("cand.tag.trace_tip", note=i18n.t(TRACE_NOTE_KEY), host=r.borrowed_host,
                                   record=r.borrowed_from)})
    tags += _check_tag(r)
    tags += [{"text": t, "kind": "detail", "tip": r.method_detail} for t in detail_tags(r.method_detail)]
    tags.append({"text": _orient(r), "kind": "orientation", "tip": ""})
    if r.temperature_K is not None:   # E_d：温度が記録されていれば K で出す
        tags.append({"text": kelvin_tag(r.temperature_K), "kind": "temperature", "tip": i18n.t("cand.temp.ed_tip")})
    ph = phase_of(r.note)
    if ph:
        tags.append({"text": ph, "kind": "phase", "tip": i18n.t("cand.tag.phase")})
    c = _cite_tag(src)
    if c:
        tags.append(c)
    if srim_usage:
        tags.append({"text": i18n.t("cand.tag.srim_usage"), "kind": "srim", "tip": i18n.t("cand.tag.srim_usage_tip")})
    return tags


def usage_ref_tags(src: Source | None) -> list[dict]:
    """E_d を書いていない SRIM 使用例（参考に並べるだけ）の札。"""
    tags = [{"text": i18n.t("cand.tag.no_ed"), "kind": "detail", "tip": i18n.t("cand.tag.no_ed_tip")}]
    c = _cite_tag(src)
    if c:
        tags.append(c)
    tags.append({"text": i18n.t("cand.tag.srim_usage"), "kind": "srim", "tip": i18n.t("cand.tag.usage_ref_tip")})
    return tags


def usage_ref_info(rows: list[tuple[str, str]], src: Source | None) -> dict:
    """SRIM 使用例そのものの ⓘ の札（E_d の記録が無くても出せる）。"""
    return _info("", "", rows, src)


def param_tags(r, src: Source | None) -> list[dict]:
    tags = [{"text": kind_label(r.method), "kind": "method", "tip": ""}]
    tags += _check_tag(r)
    d = _param_detail(r.method)
    if d:
        tags.append({"text": d, "kind": "detail", "tip": ""})
    t_K, orig = temperature_k(getattr(r, "temperature_K", None), conditions_label(r), r.note)
    if r.param == "density" or t_K is not None:   # 密度は温度の札を必ず出す（分からなければ「温度不明」）
        tip = ((i18n.t("cand.temp.param_tip_original", orig=orig) if orig else i18n.t("cand.temp.param_tip"))
               if t_K is not None else i18n.t("cand.temp.not_stated"))
        tags.append({"text": kelvin_tag(t_K), "kind": "temperature", "tip": tip})
    ph = phase_label(r)
    if ph:   # 日本語では札に phase_ja・吹き出しに phase_en、ほかの言語では札に phase_en
        tip = r.phase_en if i18n.current() == "ja" and r.phase_en else i18n.t("cand.tag.phase")
        tags.append({"text": ph, "kind": "phase", "tip": tip})
    c = _cite_tag(src)
    if c:
        tags.append(c)
    if r.method == "literature_use":
        tags.append({"text": i18n.t("cand.tag.srim_usage"), "kind": "srim", "tip": i18n.t("cand.tag.literature_use_tip")})
    return tags


def _value_text(v: float, unc: float | None, unit: str) -> str:
    return f"{v:g}" + (f" ± {unc:g}" if unc else "") + (f" {unit}" if unit else "")


def _doi_fields(src: Source | None) -> dict:
    doi = src.doi if src else ""
    return {"doi": doi, "doiUrl": doi_url(doi), "url": (src.url if src else "") or ""}


def _clean_note(note: str) -> str:
    return re.sub(r"^\[[ABC]\]\s*", "", note or "").strip()


def memo_row(label: str, text: str) -> tuple[str, str, bool]:
    """ⓘ の札の行のうち、文献の自由文のメモ（訳さない。設計書 §2）を出す行。画面では部品の名前を分ける。"""
    return (label, text, True)


def _extra_rows(r, via_src: Source | None) -> list[tuple]:
    rows = []
    v = via_text(r, via_src)
    if v:
        rows.append(memo_row(i18n.t("cand.info.cited_via"), v))
    if getattr(r, "needs_check", ""):
        rows.append(memo_row(i18n.t("cand.info.needs_check"), r.needs_check))
    return rows


def ed_info(r: EdRecord, src: Source | None, grade_reason: str = "", via_src: Source | None = None) -> dict:
    """ⓘ の札の中身（E_d）。"""
    host = r.host_formula if r.host_kind == "compound" and r.host_formula else (
        i18n.t("material.cand.label_element") if r.host_kind == "element" else i18n.t("cand.info.representative"))
    ph = phase_of(r.note)
    host_row = (i18n.t("cand.info.host_phase"), i18n.t("cand.info.with_phase", host=host, phase=ph) if ph else host)
    if r.method == "srim_usage":   # SRIM 使用例の記録の母材は論文での標的の呼び名（target_name。訳さないメモ）
        host_row = memo_row(*host_row)
    rows = [(i18n.t("cand.info.value"), _value_text(r.value_eV, r.uncertainty_eV, "eV")),
            (i18n.t("cand.info.method"), " ／ ".join(x for x in (kind_label(r.method), r.method_detail) if x)),
            (i18n.t("cand.info.orientation"), _orient(r)),
            (i18n.t("cand.info.temperature"), kelvin_card(r.temperature_K, "")),
            host_row,
            memo_row(i18n.t("material.usage.locator"), r.locator or "—"),
            (i18n.t("cand.info.verification"), verification_label(r.verification)),
            memo_row(i18n.t("material.usage.note"), _clean_note(r.note) or "—")] + _extra_rows(r, via_src)
    if r.borrowed_host:
        note = i18n.t(TRACE_NOTE_KEY)
        rows = [(i18n.t("cand.info.value"), _value_text(r.value_eV, r.uncertainty_eV, "eV")),
                (i18n.t("cand.info.rule"), i18n.t("cand.info.trace_rule", note=note, max=f"{TRACE_MAX_AT_PCT:g}", el=r.element)),
                (i18n.t("cand.info.taken_from"), i18n.t("cand.info.trace_from", host=r.borrowed_host, record=r.borrowed_from,
                                                        what=host, kind=kind_label(r.method)))] + rows[1:]
    return _info(r.grade, grade_reason or r.grade_reason, rows, src)


def param_info(r, src: Source | None, via_src: Source | None = None) -> dict:
    ph = phase_label(r)
    phase = i18n.t("cand.info.phase_paren", phase=ph) if ph else ""
    rows = [(i18n.t("cand.info.value"), _value_text(r.value, r.uncertainty, "g/cm³" if r.unit == "g/cm3" else r.unit)),
            (i18n.t("cand.info.method"), " ／ ".join(x for x in (kind_label(r.method), _param_detail(r.method)) if x)),
            (i18n.t("cand.info.conditions"), conditions_label(r) or "—"),
            (i18n.t("cand.info.temperature"), kelvin_card(*temperature_k(r.temperature_K, conditions_label(r), r.note))),
            (i18n.t("cand.info.substance_phase"), " ".join(x for x in (r.host_formula or r.element or "", phase) if x) or "—"),
            memo_row(i18n.t("material.usage.locator"), r.locator or "—"),
            (i18n.t("cand.info.verification"), verification_label(r.verification)),
            memo_row(i18n.t("material.usage.note"), r.note.replace("default_phase", i18n.t("cand.info.default_phase")).strip() or "—")
            ] + _extra_rows(r, via_src)
    return _info(r.grade, r.grade_reason, rows, src)


# lattice・surface の SRIM の既定値（本人決定 2026-12-12：「出典なし」ではなく「SRIM の既定値」と書く。誤りや注意の扱いにしない）
SRIM_DEFAULT_GRADE_NOTE_KEY = "cand.binding.grade_note"
SRIM_MANUAL_KEY = "cand.binding.manual"
_BINDING_WHAT_KEY = {"lattice": "cand.binding.what_lattice", "surface": "cand.binding.what_surface"}


def _binding_what_value(attr: str, locator: str) -> str:
    """「何の値か」の文。SRIM の記録があるか（説明書・同梱の見本で確かめた値か）で書き分ける。"""
    if attr == "surface":
        return i18n.t("cand.binding.value_surface")
    if locator:
        return i18n.t("cand.binding.value_record", locator=locator)
    return i18n.t("cand.binding.value_app")


def _binding_what(attr: str) -> str:
    return i18n.t(_BINDING_WHAT_KEY[attr]) if attr in _BINDING_WHAT_KEY else ""


def srim_default_binding_info(attr: str, symbol: str, value: float, locator: str, src: Source | None) -> dict:
    """いま入っている lattice・surface が SRIM の既定値のときの ⓘ の札（おすすめ度は付けない）。"""
    rows = [(i18n.t("cand.info.value"), i18n.t("cand.binding.value_line", value=f"{value:g}", symbol=symbol)),
            (i18n.t("cand.binding.what"), _binding_what_value(attr, locator)),
            (i18n.t("cand.binding.meaning"), _binding_what(attr)),
            (i18n.t("cand.binding.manual_label"), i18n.t(SRIM_MANUAL_KEY)),
            (i18n.t("cand.binding.change"), i18n.t("cand.binding.change_text"))]
    out = _info("", "", rows, src)
    out["gradeNote"] = i18n.t(SRIM_DEFAULT_GRADE_NOTE_KEY)
    return out


def srim_default_param_info(info: dict, attr: str, locator: str = "") -> dict:
    """候補の行（method が srim_default）の ⓘ の札に、SRIM の既定値の説明を足し、おすすめ度を外す。"""
    rows = list(info.get("rows", []))
    rows.insert(1, {"label": i18n.t("cand.binding.what"), "text": _binding_what_value(attr, locator)})
    if attr in _BINDING_WHAT_KEY:
        rows.insert(2, {"label": i18n.t("cand.binding.meaning"), "text": _binding_what(attr)})
    return {**info, "rows": rows, "grade": "", "gradeName": "", "gradeReason": "",
            "gradeNote": i18n.t(SRIM_DEFAULT_GRADE_NOTE_KEY)}


def info_rows(rows: list[tuple]) -> dict:
    """(名前, 文) か memo_row の 3 つ組 → 画面の行 rows と、メモの行の名前 memoLabels（English でも訳さずに出す部品）。"""
    return {"rows": [{"label": t[0], "text": t[1]} for t in rows],
            "memoLabels": [t[0] for t in rows if len(t) > 2 and t[2]]}


def _info(grade: str, reason, rows: list[tuple], src: Source | None) -> dict:
    return {**info_rows(rows),
            "citation": format_citation(src) if src else i18n.t("cand.info.no_source"),
            "grade": grade, "gradeName": grade_label(grade), "gradeReason": reason_text(reason), **_doi_fields(src)}
