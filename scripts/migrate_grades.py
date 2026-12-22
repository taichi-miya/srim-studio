"""おすすめ度（R36）のためのデータ移行。何度実行しても同じ結果になる。

    python scripts/migrate_grades.py

  * 旧キー "confidence"（確度）を "verification" に改名する（literature2026_*.json）。
  * 確度の無い記録に確度を付ける（Konobeyev 2017・Zinkle 1997・SRIM の既定値・Handbook of Mineralogy は A、
    PDG は前々回の調査どおり B。ただし拡充調査で原文を確かめた V・Cr・Cu・B4C は A。8YSZ は引用経由で B）。
  * 密度の記録に相の鍵（phase）と温度（temperature_K）を付ける。格子定数から計算した X 線密度は method を xray_calc にする。
  * SRIM 辞書の「SiO2 - quartz」2.32 は α 石英の値としておすすめ度 F（手で理由を書く）。
convert_literature_studies.py・convert_density_phase_study.py も annotate_density() を通してから書き出す。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ED_DIR = ROOT / "srim_studio/core/ed/data"
P_DIR = ROOT / "srim_studio/core/params/data"
LITDATA_JA = ROOT / "srim_studio/i18n/locales/ja/litdata.json"   # 決まった言葉・理由の文（データにはキーを書く）

PDG_VERIFIED_A = {"density.V.pdg", "density.Cr.pdg", "density.Cu.pdg", "density.B4C.pdg"}  # 拡充調査で原文を確認
VERIFICATION_BY_ID = {"density.8YSZ.ingel": "B", "density.F82H.jaeri": "A", "density.SiC.3c.snead": "A"}
XRAY_IDS = {"density.SiO2.quartz.xray", "density.Al6Si2O13.mullite.xray", "density.ZrO2.monoclinic.xray"}
SIO2_DICT_F = ("F", "litdata.reason.density.SiO2.srim-dict")   # 理由の文は ja/litdata.json
# Fe の 40 eV は ASTM E521/E693 の推奨値。Nordlund 2006（ASTM の引用）・2018 と Konobeyev 2017 の一致は同じ由来なので数えない
ED_OVERRIDES = {rid: ("B", f"litdata.reason.{rid}")   # 理由の文は ja/litdata.json
                for rid in ("konobeyev2017-Fe", "lit.fe.Fe.nordlund2018natcommun.averaged")}

# 相の鍵（phase_en → 鍵）。同じ相を別の書き方で書いた記録を 1 つにまとめる
PHASE_BY_EN = {
    "alpha-quartz": "alpha-quartz", "sio2 compound dictionary sio2 (quartz)": "alpha-quartz",
    "srim compound dictionary sio2 (quartz)": "alpha-quartz",
    "fused silica (vitreous)": "fused silica", "alpha-cristobalite": "alpha-cristobalite", "tridymite": "tridymite",
    "coesite": "coesite", "alpha-alumina (corundum)": "corundum", "alpha-alumina": "corundum", "sapphire": "corundum",
    "sapphire single crystal": "corundum", "yttrium aluminum garnet": "garnet", "mullite": "mullite",
    "periclase": "periclase", "zincite": "wurtzite", "monoclinic zro2 (baddeleyite)": "monoclinic",
    "srim compound dictionary zro2": "unspecified (SRIM dictionary)", "uo2 (fluorite)": "fluorite",
    "boron carbide": "B4C", "beta-sic (3c, cvd)": "3C", "cvd sic": "3C", "6h-sic single crystal": "6H",
    "sintered alpha-sic": "sintered alpha-SiC", "pure fe (bcc)": "alpha-Fe (bcc)", "pure w (bcc)": "alpha-W (bcc)",
    "tungsten": "alpha-W (bcc)", "pure tungsten (iter grade)": "alpha-W (bcc)", "pure cu (fcc)": "fcc",
    "pure v (bcc)": "bcc", "pure cr (bcc)": "bcc", "pure zr": "alpha-Zr (hcp)", "zirconium (alpha, hcp)": "alpha-Zr (hcp)",
    "pure re": "hcp", "titanium (alpha)": "alpha-Ti (hcp)", "silicon": "crystalline", "germanium": "crystalline",
    "nickel": "fcc", "beryllium": "hcp", "graphite (compact)": "graphite", "graphite (typical)": "graphite",
    "graphite (mineral, 2h)": "graphite", "amorphous carbon": "amorphous", "gallium nitride": "wurtzite",
    "titanium diboride": "hexagonal", "zirconium carbide": "rock salt", "tantalcarbide (mineral)": "rock salt",
    "8 mol% y2o3-stabilized zirconia (8ysz, cubic)": "cubic", "f82h iea heat 9753": "F82H",
}


def temperature_from(conditions: str) -> float | None:
    """条件の欄から温度を読む（"296 K"・"20C"・"25 °C"）。決まった言葉のキー（litdata.cond.*）は ja の文で読む。読めなければ None。"""
    if conditions.startswith("litdata."):
        conditions = json.loads(LITDATA_JA.read_text(encoding="utf-8")).get(conditions, conditions)
    m = re.search(r"(\d+(?:\.\d+)?)\s*K\b", conditions)
    if m:
        return float(m.group(1))
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:°\s*)?C\b", conditions)
    if m and not re.search(r"\d\s*C\s*growth", conditions):
        return round(float(m.group(1)) + 273.15, 2)
    return None


def phase_of(r: dict) -> str:
    en = (r.get("phase_en") or "").strip()
    low = en.lower()
    if low in PHASE_BY_EN:
        return PHASE_BY_EN[low]
    if low == "sintered sic":  # 作り方の違う 3 製品は別の相として扱う（気孔の量が違う）
        return f"sintered SiC ({r.get('conditions', '')})"
    if ":" in en:  # 合金（"MA956: ODS ferritic Fe-Cr-Al"）は合金名
        return en.split(":", 1)[0].strip()
    return low


def default_verification(r: dict) -> str:
    rid, sid, method = r["id"], r.get("source_id", ""), r.get("method", "")
    if rid in VERIFICATION_BY_ID:
        return VERIFICATION_BY_ID[rid]
    if method == "srim_default" or sid in ("hom2001", "konobeyev2017", "zinkle1997"):
        return "A"
    if sid in ("pdg2024", "pdg2012"):
        return "A" if rid in PDG_VERIFIED_A else "B"
    raise ValueError(f"確度が決められない記録: {rid}")


def rename_confidence(r: dict) -> dict:
    if "confidence" in r:
        r = {("verification" if k == "confidence" else k): v for k, v in r.items()}
    return r


def annotate_density(r: dict) -> dict:
    r = rename_confidence(r)
    if not r.get("verification"):
        r["verification"] = default_verification(r)
    if r.get("param") == "density":
        r.setdefault("phase", phase_of(r))
        if r.get("temperature_K") is None:
            r["temperature_K"] = temperature_from(r.get("conditions", ""))
        if r["id"] in XRAY_IDS:
            r["method"] = "xray_calc"
        if r["id"] == "density.SiO2.srim-dict":
            r["grade_override"], r["grade_override_reason"] = SIO2_DICT_F
    return r


def annotate_ed(r: dict) -> dict:
    r = rename_confidence(r)
    if not r.get("verification"):
        r["verification"] = default_verification(r)
    if r["id"] in ED_OVERRIDES:
        r["grade_override"], r["grade_override_reason"] = ED_OVERRIDES[r["id"]]
    return r


def _rewrite(path: Path, fn) -> int:
    data = json.loads(path.read_text(encoding="utf-8"))
    new = [fn(dict(r)) for r in data]
    path.write_text(json.dumps(new, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return len(new)


def main() -> int:
    for name in ("konobeyev2017_table4.json", "zinkle1997_table3.json", "literature2026_ed.json"):
        print(name, _rewrite(ED_DIR / name, annotate_ed))
    for name in ("density.json", "binding.json", "mass.json", "literature2026_density.json"):
        print(name, _rewrite(P_DIR / name, annotate_density))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
