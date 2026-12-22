"""孫引き確認（01_設計/2026-12-11_孫引き確認_TM00_CS01.md）の結果を DB に当てる。何度流しても同じ結果になる。

    python scripts/apply_trace_to_original.py [--md <孫引き確認.md>] [--dry-run]

- 116 件の表を読み、source_id を原典に付け替え、二次文献は via_source_id・via_locator に残す。
- verification は表の new_verification が A の行だけ A（注記の [B] も [A] に）。ほかは B のまま。
- 原典未確認の行は値と B を保ったまま、原典を source に、注記に「原典未確認（PDF が必要）」。
- Cu 19 eV（Urban & Yoshida）は値を変えず needs_check（要確認）を付ける。
- 個別の直し：Mo の 800 K、β 石英の 590 °C（863.15 K）、Ioffe 4H の帰属（要確認）、Barry 1991 の C/Si、MA956 7.2 の重複（hidden）。
- 2026-12-12 追記（md の「§追記 2026-12-12 本人取得の原典で確認」）：本人が取った原典 28 本で確かめた 34 件を、
  上の処理のあとに上書きする（ADD_1212。確度・場所・注記・値をそのまま置き換え、決着した要確認は消す）。
  値を直したのは γ-Fe（kX の換算漏れ 7.697 → 7.648）・サファイア（3.986 → 3.989）・α-W（19.261 → 19.258）の 3 件。
注意: scripts/convert_literature_studies.py・convert_density_phase_study.py を流し直すと、この直しは消える。流したあとにこれをもう一度流す。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from srim_studio.core.locator_alias import english_locator  # noqa: E402

DATA = ROOT / "srim_studio" / "core"
DEFAULT_MD = ROOT.parent / "01_設計" / "2026-12-11_孫引き確認_TM00_CS01.md"
SOURCES = DATA / "ed" / "data" / "sources.json"
RECORD_FILES = [DATA / "ed" / "data" / "literature2026_ed.json"] + [
    DATA / "params" / "data" / n for n in ("density.json", "literature2026_density.json", "phase2026_density.json")]

UNVERIFIED = "原典未確認（PDF が必要）"
MA956_A = "density.fe69-65cr20-12al9-21ti0-437o.product.lit2026"

# source_id が二次文献だった記録 → 原典
SOURCE_REMAP = {
    "lit.fe.Fe.nordlund2006.averaged": "astm_e693_94",
    "lit.v.V.vajda2004.minimum": "millerchaplin1974",
    "lit.mo.Mo.vajda2004.minimum": "zagurban1983",
    "density.fe88-74cr9-63c0-510mn0-405w0.rt.lit2026": "tavassoli_disdc2004",
    "density.fe69-65cr20-12al9-21ti0-437o.lit2026": "inco_ma956",
    "density.fe69-65cr20-12al9-21ti0-437o.lit2026.2": "regle1994",
    "density.fe83-40cr14-86ti1-153o0-198m.lit2026": "regle1994",
    "density.fe69-31cr18-98al10-59ti0-543.plansee-spec.lit2026": "plansee_pm2000",
    "density.w.astm-b311.lit2026": "hirai2017",
    "density.sic.fiber.lit2026": "bunsell2006",
    "density.sic.fiber.lit2026.2": "bunsell2006",
    "density.sic.3c.ioffe_sic": "taylorjones1960",
    "density.sic.3c.ioffe_sic.2": "kern1969",
    "density.sic.4h.ioffe_sic": "gomesdemesquita1967",
}

# 原典の本文・表で一致した 20 件の場所
LOCATOR_A = {
    "lit.fe.Fe.maury1976.100": "abstract p.5303; conclusions p.5312",
    "lit.fe.Fe.maury1976.110": "abstract p.5303; text p.5308; conclusions p.5312",
    "lit.fe.Fe.maury1976.111": "abstract p.5303; conclusions p.5312",
    "lit.y4zr3o12.Zr.mohan2020.111": "Table 3; conclusions (arXiv:2105.15066 version)",
    "lit.y4zr3o12.Zr.mohan2020.111.2": "Table 3; conclusions (arXiv:2105.15066 version)",
    "lit.y4zr3o12.Y.mohan2020.110": "Table 3; conclusions (arXiv:2105.15066 version)",
    "lit.y4zr3o12.O.mohan2020.minimum": "abstract; conclusions (arXiv:2105.15066 version)",
    "density.sio2.alpha-cristobalite.downs1994": "p.9; Table 1 p.10",
    "density.sio2.stishovite.sugiyama1987": "Table 1 p.458",
    "density.al2o3.gamma-alumina.luo2021": "Table 2 p.776",
    "density.hfo2.orthorhombic-i.suyama1987": "Table 1 p.568",
    "density.y2o3.cubic-c-type.ferreira2005": "Table 1 p.50",
    "density.mgal2o4.spinel.peterson1991": "Table 2 p.1456",
    "density.mgal2o4.spinel.peterson1991.2": "Table 2 p.1456",
    **{f"density.{c}.{p}.lim2022": "Table I" for c in ("zr0-97y0-06o2-03", "zr0-96y0-08o2-04", "zr0-95y0-1o2-05")
       for p in ("tetragonal", "cubic")},
}

VIA_PREFIX = {"Nordlund 2006": "nordlund2006", "Yuan 2017": "yuan2017", "Vajda 2004": "vajda2004"}

CU_CHECK = "原典（Urban & Yoshida 1981）の抄録は最小しきい 16.5 eV（10 K）・17.5 eV（70 K）で、19 eV と食い違う（本文未確認）"
SIC4H_CHECK = ("Ioffe は 6H-SiC の論文（Gomes de Mesquita 1967）に 4H の密度を帰属させている。"
               "帰属を確かめるまでおすすめしない")

# 個別の直し（id → 上書きする項目）。note は丸ごと置き換え
SPECIAL = {
    "lit.mo.Mo.vajda2004.minimum": {
        "note": "[B] phase bcc; <100> 照射で 34.5±0.5 eV（70-150 K）、800 K で 26.5±0.5 eV（原典の抄録）"},
    "lit.v.V.vajda2004.minimum": {"note": "[B] phase bcc; 26±2 eV（原典の抄録）"},
    "lit.cu.Cu.urban1981.minimum": {
        "note": ("[B] phase fcc; 原典の抄録では最小しきい 16.5 eV（10 K）・17.5 eV（70 K）・10.5 eV（550 K）で、"
                 "19 eV は無い。19 eV（4.2 K）・17 eV（70 K）は Vajda 2004 の引用。本文で出どころを確かめるまで値は変えない"),
        "needs_check": CU_CHECK},
    "density.sic.4h.ioffe_sic": {
        "note": "[B]; 原典の題名は 6H-SiC で、Ioffe の 4H への帰属は誤りの疑い", "needs_check": SIC4H_CHECK},
    "density.sio2.beta-quartz.wright1981": {
        "conditions": "P6222 Z=3 a=4.9977 c=5.4601 A; 590 °C (863 K, from the original title)",
        "temperature_K": 863.15, "locator": "original not checked (temperature from the title of the original)",
        "note": "[B]; 温度は原典の題名から 590 °C（863 K）。セルの値は COD 経由",
        "grade_override_reason": "litdata.reason.density.sio2.beta-quartz.wright1981"},   # 文は ja/litdata.json
    "density.fe69-65cr20-12al9-21ti0-437o.lit2026": {"hidden": True, "same_data_as": MA956_A},
    "lit.al2o3.O.pells1983.minimum-orientation-not-": {"uncertainty_eV": 3.0},
    "lit.al2o3.Al.pells1983.minimum-orientation-not-": {"uncertainty_eV": 3.0},
    "density.sic.amorphous.jiang2004": {"temperature_K": 295.0},
    "density.sio2.moganite.heaney2001": {"temperature_K": 298.0},
}

# 注記に足す文（重ねて足さない）
NOTE_ADD = {
    "lit.fe.Fe.maury1976.110": "本文 p.5308 では ≳30-35 eV",
    "lit.fe.Fe.lucasson1962.minimum": "原典の抄録は平均しきい 24 eV のみで、16-18 eV は抄録に無い。それまでおすすめに使わない",
    "lit.sic.C.barry1991.minimum": ("C/Si の帰属が抄録の版で食い違う（IEEE 版は Si の変位、OSTI 版は C の 21.8±1.5 eV）。"
                                    "108 keV 電子が渡す最大は C に 21.8 eV・Si に約 9.4 eV なので C の読みが整合的。本文で要確認"),
    "density.fe69-65cr20-12al9-21ti0-437o.lit2026": "Special Metals SMC-008 の 7.25（確度 A）と重複のため候補に出さない",
    "density.y2o3.cubic-c-type.ferreira2005": "原典 Table 1 は a = 10.60389(1) Å（COD は 10.604 に丸め）",
    "density.sic.amorphous.jiang2004": "原典の不確かさは ±2%（295 K）",
}

NEW_SOURCES = [
    {"id": "millerchaplin1974", "authors": "Miller, M. G.; Chaplin, R. L.", "year": 1974,
     "title": "Defect production in vanadium by low energy electron irradiations",
     "journal": "Radiation Effects 22 (1974) 107-108", "doi": "10.1080/00337577408232154"},
    {"id": "zagurban1983", "authors": "Zag, W.; Urban, K.", "year": 1983,
     "title": "Temperature dependence of the threshold energy for atom displacement in irradiated molybdenum",
     "journal": "Phys. Status Solidi A 76 (1983) 285-295", "doi": "10.1002/pssa.2210760133"},
    {"id": "astm_e693_94", "authors": "ASTM International", "year": 1994,
     "title": "ASTM E693-94, Standard Practice for Characterizing Neutron Exposures in Iron and Low Alloy Steels "
              "in Terms of Displacements Per Atom (DPA)",
     "journal": "ASTM standard (title not checked against the standard itself)", "doi": "", "doc_id": "ASTM E693-94"},
    {"id": "ghazanfari2017", "authors": "Ghazanfari, A.; Li, W.; Leu, M. C.; Watts, J. L.; Hilmas, G. E.", "year": 2017,
     "title": "Additive manufacturing and mechanical characterization of high density fully stabilized zirconia",
     "journal": "Ceramics International 43 (2017) 6082-6088", "doi": "10.1016/j.ceramint.2017.01.154"},
    {"id": "hirai2017", "authors": "Hirai, T.; Barabash, V.; Escourbiac, F.; Durocher, A.; Ferrand, L.; Komarov, V.; Merola, M.",
     "year": 2017, "title": "ITER divertor materials and manufacturing challenges",
     "journal": "Fusion Eng. Des. 125 (2017) 250-255", "doi": "10.1016/j.fusengdes.2017.07.009"},
    {"id": "bunsell2006", "authors": "Bunsell, A. R.; Piant, A.", "year": 2006,
     "title": "A review of the development of three generations of small diameter silicon carbide fibres",
     "journal": "J. Mater. Sci. 41 (2006) 823-839", "doi": "10.1007/s10853-006-6566-z"},
    {"id": "kern1969", "authors": "Kern, E. L.; Hamill, D. W.; Deem, H. W.; Sheets, H. D.", "year": 1969,
     "title": "Thermal properties of beta-silicon carbide from 20 to 2000 C",
     "journal": "Silicon Carbide-1968 (Pergamon, 1969) S25-S32", "doi": "10.1016/b978-0-08-006768-1.50007-3"},
    {"id": "gomesdemesquita1967", "authors": "Gomes de Mesquita, A. H.", "year": 1967,
     "title": "Refinement of the crystal structure of SiC type 6H",
     "journal": "Acta Crystallographica 23 (1967) 610-617", "doi": "10.1107/S0365110X67003275"},
    # 書誌が特定できていない原典（DOI なし。分かっていることだけ）
    {"id": "taylorjones1960", "authors": "Taylor; Jones", "year": 1960,
     "title": "3C-SiC lattice constant (as attributed by Ioffe NSM; bibliographic details not identified)",
     "journal": "book chapter (not identified)", "doi": "", "doc_id": "Taylor & Jones (1960), cited by Ioffe NSM"},
    {"id": "tavassoli_disdc2004", "authors": "Tavassoli", "year": 2004,
     "title": "DISDC (ITER/EFDA design data), Appendix A, A3.S18E",
     "journal": "unpublished design data", "doi": "", "doc_id": "DISDC Appendix A A3.S18E"},
    {"id": "regle1994", "authors": "Regle, H.", "year": 1994, "title": "PhD thesis",
     "journal": "Université de Paris-Sud (1994)", "doi": "", "doc_id": "PhD thesis, Université de Paris-Sud, 1994"},
    {"id": "plansee_pm2000", "authors": "Plansee", "year": 0,
     "title": "PM2000 product specification (document and edition not identified)",
     "journal": "Plansee product data", "doi": "", "doc_id": "Plansee PM2000 specification"},
    {"id": "inco_ma956", "authors": "INCO Alloys International", "year": 0,
     "title": "Incoloy alloy MA956 data sheet (edition cited by Bhadeshia 1997 not identified)",
     "journal": "INCO data sheet", "doi": "", "doc_id": "INCO MA956 data sheet"},
]

SOURCE_PATCH = {
    "downs1994": {"authors": "Downs, R. T.; Palmer, D. C.", "title": "The pressure behavior of alpha cristobalite",
                  "journal": "American Mineralogist 79 (1994) 9-14"},
    "peterson1991": {"authors": "Peterson, R. C.; Lager, G. A.; Hitterman, R. L.",
                     "title": "A time-of-flight neutron powder diffraction study of MgAl2O4 at temperatures up to 1273 K",
                     "journal": "American Mineralogist 76 (1991) 1455-1458"},
    "wright1981": {"authors": "Wright, A. F.; Lehmann, M. S."},
    "ferreira2005": {"journal": "J Synchrotron Rad 13 (2006) 46-53", "year": 2006},  # 2005 は早期公開の年。巻号は 2006
}


# ---- 2026-12-12 追記：本人取得の原典で確かめた記録（上の処理のあとに上書き。注記は丸ごと置き換え） ----
ADDENDUM_HEAD = "## §追記 2026-12-12 本人取得の原典で確認"
_LI_MIN = ("146 方向・10 K の古典 MD。原典は {v} eV の方位を示していない（146 方向の結果に欠陥生成確率の式"
           "（Robinson, Eq. 1）を当てはめたしきい値 {fit} eV, Fig. 4）")
ADD_1212: dict[str, dict] = {
    "lit.sic.C.li2019.minimum": {
        "locator": "abstract p.055007-1; Eq. 1, Fig. 4 p.055007-3–4",
        "note": "[A] phase 4H; " + _LI_MIN.format(v=16, fit=16.43)},
    "lit.sic.Si.li2019.minimum": {
        "locator": "abstract p.055007-1; Eq. 1, Fig. 4 p.055007-3–4",
        "note": "[A] phase 4H; " + _LI_MIN.format(v=41, fit=41.5)},
    "lit.sic.C.li2019.averaged-over-2-wyckoff-": {
        "locator": "abstract p.055007-1; text p.055007-3",
        "note": "[A] phase 4H; averaged (over 2 Wyckoff sites); 146 方向の平均を 2a 22 eV・2b 26 eV で平均して 24 eV"},
    "lit.sic.Si.li2019.averaged-over-2-wyckoff-": {
        "locator": "abstract p.055007-1; text p.055007-3",
        "note": "[A] phase 4H; averaged (over 2 Wyckoff sites); 146 方向の平均を 2a 67 eV・2b 65 eV で平均して 66 eV"},
    "lit.sic.C.barry1991.minimum": {
        "locator": "abstract p.1111; text p.1112",
        "note": ("[A] phase 6H; no persistent Si displacement damage seen; C/Si の帰属は原典で C と確認："
                 "本文は「変位する原子を C と仮定して」108±7 keV → 21.8±1.5 eV。IEEE 版の抄録の要約（Si の変位）は誤り")},
    "lit.fe.Fe.lucasson1962.minimum": {
        "locator": "Fig. 13 caption p.497; Table I p.494",
        "note": ("[A] phase bcc; range 16-18; 原典 Fig. 13 で鉄のデータと比べた線形の変位確率 P_d(T) の立ち上がり "
                 "T_d = 16 eV（T_F = 32 eV）・18 eV（T_F = 36 eV）。原典が結論とする実効しきいは 24 eV（Table I、階段関数）。"
                 "17 は 16-18 の中ほどで、原典に 17 の 1 値は無い。多結晶、照射は約 20 K")},
    "lit.al2o3.O.arnold1960.minimum-orientation-not-": {
        "locator": "text p.67",
        "note": ("[A] phase alpha; minimum (orientation not considered); 77 K で照射・測定。205 nm の吸収中心が O の変位なら "
                 "90(±5) eV、Al の変位なら 50(±5) eV の 2 通りの読み（原典はどちらか決められないと書く）。"
                 "しきいの電子エネルギー 0.43 MeV。方位による差は見られない")},
    "lit.al2o3.Al.arnold1960.minimum-orientation-not-": {
        "locator": "text p.67",
        "note": ("[A] phase alpha; minimum (orientation not considered); 77 K で照射・測定。205 nm の吸収中心が Al の変位なら "
                 "50(±5) eV、O の変位なら 90(±5) eV の 2 通りの読み（原典はどちらか決められないと書く）。"
                 "しきいの電子エネルギー 0.43 MeV。方位による差は見られない")},
    "density.8YSZ.ingel": {
        "locator": "Table I p.326",
        "note": ("default_phase; [A]; 原典 Table I の 8.00 mol% Y2O3 の計算密度 5971.1 kg/m3（Aleksandrov モデル）。"
                 "同じ組成の単結晶の実測は 5990・6010 kg/m3。文献の幅 5.90-5.99")},
    "density.sic.fiber.lit2026": {
        "locator": "Table III p.826", "note": "[A]; 原典 Table III: Tyranno SA3 3.1 g/cm3（68Si+32C+0.6Al wt%）"},
    "density.sic.fiber.lit2026.2": {
        "locator": "Table III p.826",
        "note": "[A]; 原典 Table III: Hi-Nicalon Type-S 3.05 g/cm3（69Si+31C+0.2O wt%）。Huguet-Garcia 2015 の幅 3.05-3.10"},
    "density.sio2.alpha-cristobalite.pluth1985": {
        "locator": "Table I p.1046",
        "note": "[A]; HoM 2.33(A)と一致。SRIM辞書2.32に近い; 原典 Table I の 296 K: a=4.9709(1)・c=6.9278(2) Å"},
    "density.sio2.tridymite.graetsch2009": {
        "locator": "CIF (COD 2104422); Table 2 p.544",
        "phase_ja": "トリディマイト(低温・不整合 MX-1)", "phase_en": "incommensurate low tridymite (L3-TO, MX-1)",
        "note": ("[A]; HoM 2.25-2.28(A)の範囲内; 値は原典の CIF（COD 2104422、294 K）a=5.007(2) b=8.599(2) c=8.2202(16) Å "
                 "β=91.57(2)°。本文 Table 2（298 K）は a=5.0049(12) b=8.6044(18) c=8.214(3) Å β=91.54(3)° で 2.257"
                 "（Table 2 の V=354.60 Å3 は自身のセルからの 353.60 と合わず誤植とみられる）。"
                 "相は不整合変調の低温トリディマイト（L3-TO / MX-1）")},
    "density.sio2.coesite.angel2003": {
        "locator": "Table 2 p.170", "note": "[A]; HoM 2.92と一致; 原典 Table 2 の常圧（結晶 X1、DAC の外）のセル"},
    "density.al2o3.corundum.schreyer2014": {
        "locator": "Table 3 p.663",
        "note": "default_phase; [A]; 原典 Table 3（BTEM で分離、Phase 3）a=4.7582(1)・c=12.9897(2) Å"},
    "density.al2o3.corundum.maslen1993": {
        "locator": "abstract p.973", "note": "default_phase; [A]; HoM 3.997と一致; 原典の抄録 a=4.7540(5)・c=12.9820(6) Å"},
    "density.al2o3.corundum.leszczynski1994": {
        "value": 3.989, "locator": "Table I p.4910",
        "note": ("default_phase; [A]; 原典 Table I の 294 K: a=4.7577・c=12.9907 Å（±0.0001）→ 3.989。"
                 "以前の 3.986（NIST の表の値）は同じセルからの計算と合わないので直した（2026-12-12）")},
    "density.gan.wurtzite.leszczynski1994": {
        "locator": "Table I p.4910", "note": "[A]; SRIM辞書6.1; 原典 Table I の GaN バルク 294 K: a=3.1880・c=5.18561 Å"},
    "density.zro2.monoclinic.howard1988": {
        "locator": "abstract p.116",
        "note": "default_phase; [A]; 前々回5.81と同じセル; 原典の抄録 a=5.1505(1) b=5.2116(1) c=5.3173(1) Å β=99.230(1)°（室温）"},
    "density.zro2.monoclinic.suzukimuresan2010": {
        "locator": "Table 1 p.1094",
        "note": "default_phase; [A]; 原典 Table 1 のセルから 5.816。原典 Table 1 自身の密度は 5.8135(3)"},
    "density.zro2.cubic.katz1971": {
        "locator": "text p.531",
        "note": "[A]; 格子3桁; 原典は a=5.09 Å（3 桁までしか言えないと明記）。化学的に沈殿させた準安定の純 ZrO2"},
    "density.hfo2.monoclinic.ruh1970": {
        "locator": "Table I p.127",
        "note": ("default_phase; [A]; 原典 Table I: a=5.1156 b=5.1722 c=5.2948 Å β=99°11′（±5）。"
                 "Table I の V=138.04 Å3 は自身のセルからの 138.30 より 0.2% 小さい（V から計算すると 10.128）")},
    "density.sic.4h.ioffe_sic": {
        "hidden": True, "locator": "Table 1 p.610 (no row for 4H)",
        "note": ("[B]; 不一致：原典 Table 1 の 3.211 は 6H-SiC の X 線密度（Taylor & Jones 1959 の格子定数）で、4H の行は無い。"
                 "Ioffe の 4H への帰属は誤りなので候補に出さない（2026-12-12）")},
    "density.fe.gamma-fe-fcc.basinski1955": {
        "value": 7.648, "locator": "Table 2 p.462", "conditions": "Fm-3m a=3.6394 kX (=3.6468 A); 1189 K",
        "note": ("[A]; 高温の値。室温には使わない; 原典 Table 2 は kX 単位（1189 K = 916 °C の面心立方 a=3.6394 kX）。"
                 "1.00202 で Å に直すと 3.6468 Å → 7.648。以前の 7.697 は kX を Å として計算していたので直した（2026-12-12）")},
    "density.w.alpha-w-bcc.dubrovinsky1997": {
        "value": 19.258, "locator": "Table 1 p.548", "conditions": "Im-3m Vm=9.5462 cm3/mol (a=3.1650 A); 298 K",
        "note": ("default_phase; [A]; 原典 Table 1 の 298 K のモル体積 9.5462(72) cm3/mol → 19.258（±0.015）。"
                 "以前の 19.261 は COD の a=3.1648 Å からの計算だったので直した（2026-12-12）。"
                 "同じ論文の当てはめ式の 298 K の値 9.550(5) cm3/mol からは 19.250。表の測定点を採った（3 つとも ±0.015 の内）")},
    "density.v.bcc.straumanis1959": {
        "locator": "text p.1967",
        "note": "default_phase; [A]; PDG 6.110; 原典は a=3.0175₅ kX（25 °C、吸収補正なし）。1.00202 で 3.0236 Å"},
    "density.ti.beta-ti-bcc.levinger1953": {
        "locator": "Table I, text p.195",
        "note": ("[A]; Ti 合金の β 相の格子定数を 100% Ti に外挿した室温の見かけの値（Table I の平均 3.276±0.003 kX）。"
                 "原典の換算 1.00202 で 3.282 Å。純 Ti で測った値ではない")},
    "density.mgal2o4.spinel.redfern1999": {
        "locator": "Table 1 p.302", "note": "[A]; 前々回3.58(C)を裏付け; 原典 Table 1 の 299 K（急冷した合成スピネル）a=8.08360(6) Å"},
    "density.ga2o3.beta-ga2o3.ahman1996": {
        "locator": "crystal data p.1337",
        "note": "default_phase; [A]; 原典の結晶データ a=12.214(3) b=3.0371(9) c=5.7981(9) Å β=103.83(2)°、Dx=5.961 Mg/m3（273.2 K）"},
    "density.ga2o3.alpha-ga2o3.marezio1967": {
        "locator": "Table I p.1863",
        "note": "[A]; 原典 Table I（室温）a=4.9825±0.0005・c=13.433±0.001 Å、Z=6。原典の計算密度は 6.463（当時の定数）"},
    "density.si3n4.beta-si3n4.duboulay2004": {
        "locator": "Table 1 p.389", "note": "[A]; 原典 Table 1 の本研究・単結晶 295 K: a=7.6044(1)・c=2.9063(1) Å"},
    "density.bn.hexagonal.kurakevych2007": {
        "locator": "crystal data p.i81",
        "note": "default_phase; [A]; 原典の Phase 3（h-BN）a=2.49824(8)・c=6.6357(2) Å、Z=2、297 K。論文の主題は B13N2 で h-BN は共存相"},
    "density.b4c.b4c.clark1943": {
        "locator": "p.2115-2116",
        "note": ("[A]; 格子3桁。PDG 2.520を優先; 原典 p.2115 の六方セル a=5.60・c=12.12 Å（菱面体セルに B4C 3 分子）。"
                 "原典の実測密度は 2.52 g/cm3（p.2116）")},
    "density.ceo2.fluorite.artini2015": {
        "locator": "Table 1 p.4129", "note": "[A]; 原典 Table 1 の CeO2（F 型）a=5.4097(1) Å"},
}
POP_1212 = {"density.sic.4h.ioffe_sic": ("needs_check",)}  # 決着した要確認


def parse_addendum(md: Path) -> dict[str, str]:
    """§追記 2026-12-12 の表から record_id → new_verification。"""
    text = md.read_text(encoding="utf-8").replace("\r\n", "\n")
    part = text[text.index(ADDENDUM_HEAD):]
    out, on = {}, False
    for line in part.splitlines():
        if line.startswith("record_id | param"):
            on = True
            continue
        if on:
            if line.startswith("---"):
                continue
            if not line.strip():
                break
            c = [x.strip() for x in line.split("|")]
            if len(c) == 9 and c[-1] == "":  # 注記の空いた行（末尾が「|」）
                c = c[:-1]
            assert len(c) == 8, line
            out[c[0]] = c[6]
    return out


def parse_table(md: Path) -> list[dict]:
    rows, on = [], False
    for line in md.read_text(encoding="utf-8").splitlines():
        if line.startswith("record_id | param"):
            on = True
            continue
        if on:
            if line.startswith("---"):
                continue
            if not line.strip():
                break
            c = [x.strip() for x in line.split(" | ")]
            assert len(c) == 9, line
            m = re.search(r"doi:(10\.[^\s（、,]+)", c[3])
            doi = m.group(1).rstrip(".") if m else ""
            if doi.endswith(")") and doi.count("(") < doi.count(")"):
                doi = doi[:-1]
            rows.append({"id": c[0], "original": c[3], "doi": doi,
                         "locator": c[5], "match": c[6], "verification": c[7]})
    return rows


def load(p: Path):
    raw = p.read_bytes().decode("utf-8")
    nl = "\r\n" if "\r\n" in raw else "\n"
    data = json.loads(raw)
    assert dump(data, nl) == raw, f"{p.name}: 書式が json.dumps(indent=1) と合わない"
    return data, nl


def dump(data, nl: str) -> str:
    return json.dumps(data, ensure_ascii=False, indent=1).replace("\n", nl) + nl


def add_note(note: str, text: str) -> str:
    if text in note:
        return note
    return f"{note}; {text}" if note else text


def via_of(rid: str, old_src: str, old_loc: str) -> tuple[str, str]:
    if rid in SOURCE_REMAP:
        for pre, sid in VIA_PREFIX.items():
            if old_loc.startswith(pre + " "):
                return sid, old_loc[len(pre) + 1:]
        return old_src, old_loc
    for pre, sid in VIA_PREFIX.items():
        if old_loc.startswith(pre + " "):
            return sid, old_loc[len(pre) + 1:]
    m = re.fullmatch(r"cell \(COD (\d+)\)", old_loc)
    if m:
        return "", f"COD {m.group(1)}（格子定数から計算）"
    m = re.fullmatch(r"table \(via (NIST Ceramics Data Portal \w+)\)", old_loc)
    if m:
        return "", m.group(1)
    if old_loc.startswith("(Ghazanfari"):
        return "ghazanfari2017", "OSTI 1533618（著者原稿）が引用した値"
    return "", ""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", type=Path, default=DEFAULT_MD)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    rows = parse_table(a.md)
    assert len(rows) == 116, len(rows)
    by_match = {}
    for r in rows:
        by_match[r["match"]] = by_match.get(r["match"], 0) + 1
    assert by_match == {"一致": 20, "一致（抄録）": 30, "一致（便覧）": 8, "不一致": 1, "未確認": 57}, by_match
    assert {r["id"] for r in rows if r["verification"] == "A"} == set(LOCATOR_A)
    want = {r["id"]: r for r in rows}
    add = parse_addendum(a.md)
    assert set(add) == set(ADD_1212), set(add) ^ set(ADD_1212)
    assert set(add) <= set(want)
    assert {rid for rid, v in add.items() if v == "B"} == {"density.sic.4h.ioffe_sic"}

    sources, src_nl = load(SOURCES)
    sidx = {s["id"]: s for s in sources}
    for s in NEW_SOURCES:
        full = {"citations": None, "citations_date": None, **s}
        if s["id"] in sidx:
            sidx[s["id"]].update({k: v for k, v in full.items() if k not in ("citations", "citations_date")})
        else:
            sources.append(full)
            sidx[s["id"]] = full
    for sid, patch in SOURCE_PATCH.items():
        sidx[sid].update(patch)

    seen, stats = set(), {"source": 0, "via": 0, "toA": 0, "unverified_note": 0}
    files = []
    for p in RECORD_FILES:
        recs, nl = load(p)
        for r in recs:
            w = want.get(r["id"])
            if w is None:
                continue
            seen.add(r["id"])
            rid = r["id"]
            # 2 度目の実行では、付け替え済みの値から元の値を戻して同じ計算をする
            old_src = r.get("via_source_id") or r["source_id"] if rid in SOURCE_REMAP else r["source_id"]
            if r.get("via_locator") or r.get("via_source_id"):
                vs, vl = r.get("via_source_id", ""), r.get("via_locator", "")
            else:
                vs, vl = via_of(rid, old_src, r["locator"])
            if rid in SOURCE_REMAP and r["source_id"] != SOURCE_REMAP[rid]:
                r["source_id"] = SOURCE_REMAP[rid]
                stats["source"] += 1
            if vs or vl:
                if not r.get("via_locator") and not r.get("via_source_id"):
                    stats["via"] += 1
                r["via_source_id"], r["via_locator"] = vs, vl
                if not vs:
                    del r["via_source_id"]
            # 場所
            if w["verification"] == "A":
                r["locator"] = LOCATOR_A[rid]
            elif w["match"] == "一致（抄録）":
                r["locator"] = "abstract"
            elif w["match"] == "不一致":
                r["locator"] = "19 eV not in the abstract of the original (main text not checked)"
            elif w["match"] == "未確認" and (vs or vl):
                # 調査ファイルの場所は日本語のことがある。表に無い文が来たら test_no_japanese_locator_in_data が見つける
                r["locator"] = english_locator(f"{w['locator']}・原典未確認" if w["locator"] not in ("—", "")
                                               else "原典未確認")
            # 確度
            if w["verification"] == "A" and r.get("verification") != "A":
                r["verification"] = "A"
                stats["toA"] += 1
            if r.get("verification") == "A":
                r["note"] = re.sub(r"\[B\]", "[A]", r.get("note") or "", count=1)
            # 注記
            sp = SPECIAL.get(rid, {})
            for k, v in sp.items():
                r[k] = v
            note = r.get("note") or ""
            if w["match"] == "未確認" and UNVERIFIED not in note:
                note = add_note(note, UNVERIFIED)
                stats["unverified_note"] += 1
            elif w["match"] == "一致（抄録）":
                note = add_note(note, "原典の抄録で一致（本文は未読）")
            elif w["match"] == "一致（便覧）":
                note = add_note(note, "PDG のページに密度の出典の注記なし（これ以上さかのぼれない）")
            if rid in NOTE_ADD:
                note = add_note(note, NOTE_ADD[rid])
            r["note"] = note
            # 2026-12-12 追記：原典で確かめた記録は上の結果を上書きする（何度流しても同じ）
            if rid in ADD_1212:
                r["verification"] = add[rid]
                r.update(ADD_1212[rid])
                for k in POP_1212.get(rid, ()):
                    r.pop(k, None)
                stats["addendum"] = stats.get("addendum", 0) + 1
            assert r["source_id"] in sidx, (rid, r["source_id"])
            if w["doi"]:
                got = (sidx[r["source_id"]].get("doi") or "").lower()
                assert got == w["doi"].lower(), (rid, got, w["doi"])
        files.append((p, recs, nl))
    missing = set(want) - seen
    assert not missing, missing
    print(stats, "sources:", len(sources))
    if a.dry_run:
        return
    SOURCES.write_bytes(dump(sources, src_nl).encode("utf-8"))
    for p, recs, nl in files:
        p.write_bytes(dump(recs, nl).encode("utf-8"))


if __name__ == "__main__":
    main()
