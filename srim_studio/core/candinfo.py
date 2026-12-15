"""文献の候補の札（タグ）と ⓘ の中身（R37）。E_d・密度・結合エネルギー・質量・SRIM 使用例で共通。

札：実験値／計算値／評価値（＋MD・DFT・AIMD・電子線照射などの細目）、方位（〈100〉・[110]・方位平均（20 方向）・最小値）、
室温でない温度、相、「引用 405」（取得日はホバー）、「SRIM 使用例」。
方位・相は E_d の記録の note（「[A] phase bcc; direction <110>」）と method_detail（「146 directions」）から読む。
画面の書体に ⟨⟩ が無いので、〈〉（CJK の山かっこ）で書く。
"""
from __future__ import annotations

import re
from datetime import datetime

from srim_studio.core.citeformat import doi_url, format_citation
from srim_studio.core.ed.model import EdRecord, Source
from srim_studio.core.ed.recommend import TRACE_MAX_AT_PCT, TRACE_NOTE, TRACE_TAG
from srim_studio.core.grades import GRADE_JA, ROOM_K

KIND_JA = {"experiment": "実験値", "calculation": "計算値", "evaluated": "評価値", "handbook": "評価値",
           "xray_calc": "実験値", "spec": "製品仕様", "literature_use": "論文での使用値", "derived": "換算値",
           "srim_default": "SRIM の既定値", "srim_usage": "SRIM 計算での使用値"}
_PARAM_DETAIL = {"handbook": "便覧", "xray_calc": "X 線回折の格子から", "derived": "文献の数値から換算"}
VERIFICATION_JA = {"A": "原文で確認", "B": "信頼できる引用を経由して確認", "C": "検索の抜粋だけ（原文未確認）"}
ROOM_TOL_SHOW_K = 25.0   # これより室温から離れていれば温度の札を出す

# method_detail の言葉 → 細目の札（上から順に、重ならないように拾う）
_DETAIL_RULES = [
    (r"\bAIMD\b", "AIMD"),
    (r"ML-potential MD", "MD（機械学習ポテンシャル）"),
    (r"classical MD", "MD"),
    (r"\bDFT\b|\bGGA\b|\bLDA\b", "DFT"),
    (r"electron irradiation|electron damage|\belectrons\b|HVEM|\bTEM\b", "電子線照射"),
    (r"resistivity", "抵抗率"),
    (r"photoluminescence|EPR|color centers", "分光"),
    (r"estimated from correlation", "相関からの推定"),
    (r"adopted from experiment", "実験値を採用"),
    (r"recommended value \(compilation\)", "推奨値の集成"),
    (r"ASTM", "ASTM 規格"),
]


def detail_tags(method_detail: str) -> list[str]:
    out = []
    for pat, label in _DETAIL_RULES:
        if re.search(pat, method_detail or "") and label not in out:
            if label == "DFT" and "AIMD" in out:
                continue   # AIMD は DFT の分子動力学。重ねて書かない
            out.append(label)
    return out


def _note_fields(note: str) -> dict[str, str]:
    """「[A] phase bcc; direction <110>; …」から phase・direction・averaged・minimum を拾う。"""
    out: dict[str, str] = {}
    for part in re.sub(r"^\[[ABC]\]\s*", "", note or "").split(";"):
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
            return "方向別（方向は原文を参照）"
        d = re.sub(r"\s*;.*$", "", d)
        m = re.match(r"normal to \((\S+?)\)(.*)$", d)
        if m:
            return f"({m.group(1)}) 面の法線"
        m = re.match(r"\(max; (\S+) or (\S+)\)", d)
        if m:
            return f"最大の方向（{m.group(1)} か {m.group(2)}）"
        m = re.match(r"\((\d+)\) incidence", d)
        if m:
            return f"({m.group(1)}) 面への入射"
        if "basal plane" in d:
            return "底面（basal plane）の法線"
        qual = ""
        if "minimum among low-index" in d:
            qual = "（低指数の方向で最小）"
        elif "(minimum" in d:
            qual = "（最小の方向）"
        elif "(max" in d:
            qual = "（最大の方向）"
        core = re.sub(r"\s*\(.*$", "", d).strip()
        if not re.match(r"^[<\[(]", core):
            return "方向別（" + d + "）"
        return _bracket(core) + qual
    if orientation == "averaged":
        if "Wyckoff" in f.get("averaged", ""):
            return "方位平均（2 つの格子位置の平均）" if "2 Wyckoff" in f.get("averaged", "") else "方位平均"
        return f"方位平均（{n} 方向）" if n else "方位平均"
    if orientation == "minimum":
        if "orientation not considered" in f.get("minimum", ""):
            return "最小値（方位は区別せず）"
        return f"最小値（{n} 方向のうち）" if n else "最小値"
    return "方位 不明"


def _orient(r: EdRecord) -> str:
    if r.method == "srim_usage":
        return "SRIM の入力値（方位の区別なし）"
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
    return "温度不明" if t_K is None else f"{round(t_K):d} K"


def kelvin_card(t_K: float | None, orig: str) -> str:
    """ⓘ の札の文字：K（小数はそのまま）と、原文が °C ならその書き方。"""
    if t_K is None:
        return "温度不明（記載なし）"
    k = f"{t_K:g} K"
    return f"{k}（原文 {orig}）" if orig else k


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
    return f"OpenAlex, {d} 時点" if d else "OpenAlex"


def _cite_tag(src: Source | None) -> dict | None:
    if src is None or src.citations is None:
        return None
    return {"text": f"引用 {src.citations}", "kind": "cite", "tip": citations_tip(src)}


def _check_tag(r) -> list[dict]:
    nc = getattr(r, "needs_check", "")
    return [{"text": "要確認", "kind": "check", "tip": nc}] if nc else []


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
    tags = [{"text": KIND_JA.get(r.method, r.method), "kind": "method", "tip": r.method_detail}]
    if r.borrowed_host:   # 微量元素に母相の値を流用した派生の値（目立たせるので要確認と同じ見た目）
        tags.append({"text": TRACE_TAG, "kind": "check",
                     "tip": f"{TRACE_NOTE}。値は母相 {r.borrowed_host} の記録（{r.borrowed_from}）のもの"})
    tags += _check_tag(r)
    tags += [{"text": t, "kind": "detail", "tip": r.method_detail} for t in detail_tags(r.method_detail)]
    tags.append({"text": _orient(r), "kind": "orientation", "tip": ""})
    if r.temperature_K is not None:   # E_d：温度が記録されていれば K で出す
        tags.append({"text": kelvin_tag(r.temperature_K), "kind": "temperature", "tip": "計算・測定の温度"})
    ph = phase_of(r.note)
    if ph:
        tags.append({"text": ph, "kind": "phase", "tip": "相"})
    c = _cite_tag(src)
    if c:
        tags.append(c)
    if srim_usage:
        tags.append({"text": "SRIM 使用例", "kind": "srim", "tip": "この値で SRIM を計算した論文"})
    return tags


def usage_ref_tags(src: Source | None) -> list[dict]:
    """E_d を書いていない SRIM 使用例（参考に並べるだけ）の札。"""
    tags = [{"text": "E_d の記載なし", "kind": "detail", "tip": "論文は標的の元素の E_d を書いていない"}]
    c = _cite_tag(src)
    if c:
        tags.append(c)
    tags.append({"text": "SRIM 使用例", "kind": "srim", "tip": "同じ組成で SRIM を計算した論文（参考）"})
    return tags


def usage_ref_info(rows: list[tuple[str, str]], src: Source | None) -> dict:
    """SRIM 使用例そのものの ⓘ の札（E_d の記録が無くても出せる）。"""
    return _info("", "", rows, src)


def param_tags(r, src: Source | None) -> list[dict]:
    tags = [{"text": KIND_JA.get(r.method, r.method), "kind": "method", "tip": ""}]
    tags += _check_tag(r)
    d = _PARAM_DETAIL.get(r.method)
    if d:
        tags.append({"text": d, "kind": "detail", "tip": ""})
    t_K, orig = temperature_k(getattr(r, "temperature_K", None), r.conditions, r.note)
    if r.param == "density" or t_K is not None:   # 密度は温度の札を必ず出す（分からなければ「温度不明」）
        tags.append({"text": kelvin_tag(t_K), "kind": "temperature",
                     "tip": ("測定・計算の温度" + (f"（原文 {orig}）" if orig else "")) if t_K is not None else "温度の記載なし"})
    if r.phase_ja:
        tags.append({"text": r.phase_ja, "kind": "phase", "tip": r.phase_en or "相"})
    c = _cite_tag(src)
    if c:
        tags.append(c)
    if r.method == "literature_use":
        tags.append({"text": "SRIM 使用例", "kind": "srim", "tip": "論文の計算で使われた値"})
    return tags


def _value_text(v: float, unc: float | None, unit: str) -> str:
    return f"{v:g}" + (f" ± {unc:g}" if unc else "") + (f" {unit}" if unit else "")


def _doi_fields(src: Source | None) -> dict:
    doi = src.doi if src else ""
    return {"doi": doi, "doiUrl": doi_url(doi), "url": (src.url if src else "") or ""}


def _clean_note(note: str) -> str:
    return re.sub(r"^\[[ABC]\]\s*", "", note or "").strip()


def _extra_rows(r, via_src: Source | None) -> list[tuple[str, str]]:
    rows = []
    v = via_text(r, via_src)
    if v:
        rows.append(("経由（孫引き）", v))
    if getattr(r, "needs_check", ""):
        rows.append(("要確認", r.needs_check))
    return rows


def ed_info(r: EdRecord, src: Source | None, grade_reason: str = "", via_src: Source | None = None) -> dict:
    """ⓘ の札の中身（E_d）。"""
    host = r.host_formula if r.host_kind == "compound" and r.host_formula else (
        "元素の値" if r.host_kind == "element" else "代表値（母材を問わない）")
    rows = [("値", _value_text(r.value_eV, r.uncertainty_eV, "eV")),
            ("方法", " ／ ".join(x for x in (KIND_JA.get(r.method, r.method), r.method_detail) if x)),
            ("方位", _orient(r)),
            ("温度", kelvin_card(r.temperature_K, "")),
            ("母材・相", host + (f"（{phase_of(r.note)}）" if phase_of(r.note) else "")),
            ("論文の場所", r.locator or "—"),
            ("確度", VERIFICATION_JA.get(r.verification, "記録なし")),
            ("注記", _clean_note(r.note) or "—")] + _extra_rows(r, via_src)
    if r.borrowed_host:
        rows = [("値", _value_text(r.value_eV, r.uncertainty_eV, "eV")),
                ("きまり", f"{TRACE_NOTE}。合金の微量元素（{TRACE_MAX_AT_PCT:g} at% 以下が既定。設定で変えられる）で、"
                          f"{r.element} の E_d の記録が無いとき、母相（いちばん多い元素）のおすすめの値を使う。"
                          f"主成分には使わない。{r.element} そのものの値ではないので、おすすめ度は C まで"),
                ("流用元", f"母相 {r.borrowed_host} の記録 {r.borrowed_from}"
                          f"（{host}・{KIND_JA.get(r.method, r.method)}）。出典・論文の場所も母相の記録のもので、"
                          "引用リストには母相の出典が載る")] + rows[1:]
    return _info(r.grade, grade_reason or r.grade_reason_ja, rows, src)


def param_info(r, src: Source | None, via_src: Source | None = None) -> dict:
    rows = [("値", _value_text(r.value, r.uncertainty, "g/cm³" if r.unit == "g/cm3" else r.unit)),
            ("方法", " ／ ".join(x for x in (KIND_JA.get(r.method, r.method), _PARAM_DETAIL.get(r.method, "")) if x)),
            ("条件", r.conditions or "—"),
            ("温度", kelvin_card(*temperature_k(r.temperature_K, r.conditions, r.note))),
            ("物質・相", " ".join(x for x in (r.host_formula or r.element or "", f"（{r.phase_ja}）" if r.phase_ja else "") if x) or "—"),
            ("論文の場所", r.locator or "—"),
            ("確度", VERIFICATION_JA.get(r.verification, "記録なし")),
            ("注記", r.note.replace("default_phase", "標準の相").strip() or "—")] + _extra_rows(r, via_src)
    return _info(r.grade, r.grade_reason_ja, rows, src)


# lattice・surface の SRIM の既定値（本人決定 2026-12-12：「出典なし」ではなく「SRIM の既定値」と書く。誤りや注意の扱いにしない）
SRIM_DEFAULT_TAG = "SRIM の既定値"
SRIM_DEFAULT_GRADE_NOTE = "付けない（文献の値ではなく、SRIM が元素ごとに持つ既定値のため）"
SRIM_MANUAL = "SRIM-2013 の説明書 HELP - TRIM Input、8 章 Damage Energies of Target Atoms"
_BINDING_WHAT = {
    "lattice": "lattice（格子の結合エネルギー）は、反跳した原子が格子点を離れるときに失うエネルギー（フォノンになるとみなす）。"
               "SRIM の説明書では「多くは 1〜3 eV、化合物ではほとんど分かっていない」とされ、スパッタリングの収率にも効く",
    "surface": "surface（表面の結合エネルギー）。SRIM の説明書では、原子データ（Data/ATOMDATA）の昇華熱が表面の結合エネルギーの"
               "既定値で、スパッタリングの計算の要とされる",
}


def _binding_what_value(attr: str, locator: str) -> str:
    """「何の値か」の文。SRIM の記録があるか（説明書・同梱の見本で確かめた値か）で書き分ける。"""
    if attr == "surface":
        return "SRIM の既定値：TRIM が元素ごとに使う昇華熱（Data/ATOMDATA）。誤りではない"
    if locator:
        return f"SRIM の既定値（記録：{locator}）。誤りではない"
    return ("SRIM の既定値として、このアプリが入れる値（3 eV。説明書の目安 1〜3 eV の上端）。"
            "この元素の SRIM の値の記録はまだ無い。誤りではない")


def srim_default_binding_info(attr: str, symbol: str, value: float, locator: str, src: Source | None) -> dict:
    """いま入っている lattice・surface が SRIM の既定値のときの ⓘ の札（おすすめ度は付けない）。"""
    rows = [("値", f"{value:g} eV（{symbol}）"),
            ("何の値か", _binding_what_value(attr, locator)),
            ("意味", _BINDING_WHAT.get(attr, "")),
            ("説明書", SRIM_MANUAL),
            ("変えるとき", "文献の値があれば候補の「適用」で、または欄に入力して変えられる")]
    out = _info("", "", rows, src)
    out["gradeNote"] = SRIM_DEFAULT_GRADE_NOTE
    return out


def srim_default_param_info(info: dict, attr: str, locator: str = "") -> dict:
    """候補の行（method が srim_default）の ⓘ の札に、SRIM の既定値の説明を足し、おすすめ度を外す。"""
    rows = list(info.get("rows", []))
    rows.insert(1, {"label": "何の値か", "text": _binding_what_value(attr, locator)})
    if attr in _BINDING_WHAT:
        rows.insert(2, {"label": "意味", "text": _BINDING_WHAT[attr]})
    return {**info, "rows": rows, "grade": "", "gradeName": "", "gradeReason": "", "gradeNote": SRIM_DEFAULT_GRADE_NOTE}


def _info(grade: str, reason: str, rows: list[tuple[str, str]], src: Source | None) -> dict:
    return {"rows": [{"label": k, "text": v} for k, v in rows],
            "citation": format_citation(src) if src else "出典が見つかりません",
            "grade": grade, "gradeName": GRADE_JA.get(grade, ""), "gradeReason": reason, **_doi_fields(src)}
