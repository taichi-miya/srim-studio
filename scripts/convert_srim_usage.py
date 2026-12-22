"""SRIM 使用論文の調査（2026-12-11）のデータ行を、SRIM 使用例（core/ed/data/srim_usage.json）に変換する。

    python scripts/convert_srim_usage.py --md <SRIM 使用論文の調査.md> [--fetch] [--write]

  --fetch  書誌を Crossref から取り、scripts/data/srim_usage_crossref.json に足す（無い DOI だけ）。
  --write  次を（再）生成する。何度実行しても同じ結果になる（入力が同じなら git diff は空）。
             core/ed/data/srim_usage.json   使用例（1 行 = 1 論文の 1 標的・1 組成）
             core/ed/data/sources.json      出典を追記（同じ id の出典は置き換え、DOI が既存と同じなら既存を使う）

読み方（調査ファイルの §0・§3・§7 のきまり）
  * データ行は 17 列。§3 の行と §7.3 の行と §8.2（§8 追加抽出＝本人取得の PDF 分）と §9.2（2026-12-12 夜間依頼の PDF 分。
    added_on は 2026-12-12）の行を読み、
    §7.1 の訂正行がある DOI は、§3 のその DOI の行を全部 §7.1 の行で置き換える。
  * 値は書いてあるものだけ入れる。「記載なし」「未確認」は空にして、status に理由（その語）を残す。
  * 組成は下の COMPOSITION 表（DOI と標的名で引く）で at% にそろえる。原文は composition_text に残す。
    単位の書かれていない合金・表参照・多層は at% にしない（組成一致の対象外＝参考の使用例にもおすすめにも出ない）。
    wt%（mass%）は SRIM の ATOMDATA の天然原子量で at% に直す（app/composition.to_atomic と同じ式）。
  * E_d が 1 値（all=値）の行：単元素の標的ならその元素の値。化合物・合金で、論文がどの元素に使ったか書いていなければ
    元素には割り当てず ed_all_eV に残す（status.ed「化合物で 1 値（論文の書き方）」。おすすめの段に入らない。ⓘ の札には出す）。
    論文が特定の元素の値として書いたものは ED_NAMED_ONLY でその元素だけに入れる。
    標的にない元素の E_d（例: イオンの Fe、組成表にない Mn）は ed_other_eV に分ける。
  * おすすめの段（srim_usage）に入るのは、標的の元素の E_d が 1 つ以上ある使用例だけ（ed_eV が空でないもの）。
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from srim_studio.app.composition import to_atomic  # noqa: E402
from srim_studio.core.ed.model import LITERAL_CODES  # noqa: E402
from srim_studio.core.elements import load_atomdata, parse_formula  # noqa: E402
from srim_studio.core.locator_alias import english_locator  # noqa: E402

CACHE = Path(__file__).resolve().parent / "data" / "srim_usage_crossref.json"
USAGE_OUT = ROOT / "srim_studio/core/ed/data/srim_usage.json"
SOURCES_JSON = ROOT / "srim_studio/core/ed/data/sources.json"
ADDED_BY = "SRIM usage study TM00_CS01"
ADDED_ON = "2026-12-11"
S9_HEADING = "9.2 データ行（2026-12-12 夜間依頼の PDF 分）"   # §9（2026-12-12 夜間依頼で本人が取った PDF）の行
ADDED_ON_S9 = "2026-12-12"
NCOL = 17
MISSING = ("記載なし", "未確認")

# ---- 組成（DOI, 標的名）→ [(標的名の補い, 単位, 組成)] ------------------------------------------
# 単位: "formula"（化学式）/ "at" / "wt"（mass% も含む）/ "oxide_wt"（酸化物の wt%）/ None（at% にしない。理由を書く）
F, AT, WT = "formula", "at", "wt"
COMPOSITION: dict[tuple[str, str], list[tuple[str, str | None, object]]] = {
    ("10.1016/j.jnucmat.2024.155410", "SiC layer"): [("", F, "SiC")],
    ("10.1016/j.jnucmat.2024.155410", "mullite layer"): [("", F, "Al6Si2O13")],          # 3Al2O3-2SiO2
    ("10.1016/j.jnucmat.2024.155410", "alumina layer"): [("", F, "Al2O3")],
    ("10.1016/j.nme.2021.101102", "alumina scale 700nm on FeCrAl ODS"): [
        ("alumina", F, "Al2O3"), ("FeCrAl", WT, {"Fe": None, "Cr": 14.8, "Al": 6.4})],
    ("SSRN:6880634", "HfO2/SiO2 34-layer mirror on BK7-equivalent"): [("", None, "多層（層ごとの組成と SRIM 入力の組成は記載なし）")],
    ("10.1016/j.matdes.2026.117220", "Fe-30Mn-6Al-1Si ODS steel"): [("", WT, {"Fe": None, "Mn": 30, "Al": 6, "Si": 1})],
    ("10.1016/j.jnucmat.2026.157043", "W stress-relieved"): [("", F, "W")],
    ("10.1016/j.msea.2026.150674", "F82H IEA"): [("", WT, {"Fe": None, "Cr": 8, "W": 2, "V": 0.2, "C": 0.1, "Ta": 0.04})],
    ("10.1016/j.msea.2026.150674", "ARAA WA77"): [("", WT, {"Fe": None, "Cr": 9, "W": 2, "V": 0.2, "C": 0.1, "Ta": 0.07, "Zr": 0.01})],
    ("10.1016/j.nimb.2026.166135", "Fe-Cr-Al combinatorial"): [
        ("Fe-12Cr", AT, {"Fe": None, "Cr": 12}), ("Fe-45Cr", AT, {"Fe": None, "Cr": 45}), ("Fe-30Al", AT, {"Fe": None, "Al": 30})],
    ("10.1016/j.jnucmat.2026.156464", "Fe15Cr7Al alloy"): [("", WT, {"Fe": None, "Cr": 15, "Al": 7})],
    ("10.1016/j.jnucmat.2026.156464", "alumina scale"): [("", F, "Al2O3")],
    ("10.1016/j.jnucmat.2025.155663", "alumina scale on FeCrAl-ODS"): [("", F, "Al2O3")],
    ("10.1016/j.matdes.2025.114783", "W-0.3Cr"): [("", AT, {"W": None, "Cr": 0.3})],
    ("10.1016/j.jeurceramsoc.2025.117563", "SiC fibers (as 3C-SiC)"): [("", F, "SiC")],
    ("10.1016/j.apsusc.2025.163437", "316LN"): [("", WT, {"Cr": 16.45, "Ni": 13.56, "C": 0.014, "Mn": 1.39, "Si": 0.35, "Mo": 2.33,
                                                           "S": 0.001, "P": 0.008, "N": 0.158, "Fe": None})],
    ("10.1016/j.nme.2024.101731", "F82H IEA"): [("", None, "単位の記載なし（Fe-8Cr-2W-0.2V-0.04Ta-0.1C）")],
    ("10.1016/j.jnucmat.2024.155013", "F82H-IEA"): [("", None, "単位の記載なし（Fe-8Cr-2W-0.2V-0.04Ta-0.1C）")],
    ("10.1016/j.jeurceramsoc.2023.04.042", "SiCf/SiC (HNLS, TSA3)"): [("", F, "SiC")],
    ("10.1016/j.jnucmat.2021.153483", "polycrystalline W"): [("", F, "W")],
    ("10.1016/j.nme.2021.100903", "pure Cu"): [("", F, "Cu")],
    ("10.1016/j.jnucmat.2020.152749", "W and W alloys"): [
        ("W", F, "W"), ("W-1Re", AT, {"W": None, "Re": 1}), ("W-3Re", AT, {"W": None, "Re": 3}),
        ("W-5Re", AT, {"W": None, "Re": 5}), ("W-5Ta", AT, {"W": None, "Ta": 5}), ("W-2.5Mo", AT, {"W": None, "Mo": 2.5})],
    ("10.1016/j.nme.2026.102069", "W"): [("", F, "W")],
    ("10.1016/j.jnucmat.2020.152122", "W"): [("", F, "W")],
    ("10.1016/j.fusengdes.2019.03.093", "Y2O3 coating ~650nm"): [("", F, "Y2O3")],
    ("10.1016/j.jnucmat.2018.06.008", "Y2O3 coating 600nm on F82H"): [("", F, "Y2O3")],
    ("10.1016/j.nme.2018.06.018", "polycrystalline W"): [("", F, "W")],
    ("10.1016/j.jnucmat.2018.01.033", "CaO-Al2O3 glass-ceramic (CA)"): [("", "oxide_wt", {"CaO": 49.7, "Al2O3": 50.3})],
    ("10.1016/j.jnucmat.2018.01.033", "CVD SiC"): [("", F, "SiC")],
    ("10.2320/matertrans.M2019050", "Ni-based ODS superalloy MS4"): [("", WT, {
        "Ni": None, "C": 0.010, "Cr": 2.05, "Fe": 0.12, "Mo": 0.40, "W": 4.96, "Co": 2.99, "Ta": 7.93, "Al": 5.50, "Nb": 0.10,
        "Zr": 0.14, "B": 0.011, "Y": 0.80, "Hf": 0.48, "O": 0.37, "N": 0.0038})],
    ("10.1021/acs.jpcc.0c02491", "3C-SiC(111) 2.5um on Si"): [("", F, "SiC")],
    ("10.1016/j.jnucmat.2015.04.034", "CVD 3C-SiC"): [("", F, "SiC")],
    ("10.1016/j.jnucmat.2013.09.004", "CVD 3C-SiC"): [("", F, "SiC")],
    ("10.1016/j.actamat.2014.07.057", "SiC fibers in SiC/SiC (TSA3, HNLS)"): [("", None, "繊維 2 種の組成比（SRIM に入れた組成は記載なし）")],
    ("10.1016/j.jnucmat.2010.12.181", "SiC (CVD, NITE)"): [("", F, "SiC")],
    ("10.1016/j.jnucmat.2013.03.092", "SiC (NITE / CVI SiC/SiC)"): [("", F, "SiC")],
    ("10.1016/j.jnucmat.2015.01.040", "single-crystal 3C-SiC 1.17um on Si"): [("", F, "SiC")],
    ("10.1016/j.fusengdes.2011.03.073", "Fe-1Cu / Fe-1.4Mn"): [
        ("Fe-1Cu", WT, {"Fe": None, "Cu": 1}), ("Fe-1.4Mn", WT, {"Fe": None, "Mn": 1.4})],
    ("10.1016/j.fusengdes.2014.03.068", "Fe-8Cr-2W (F82H, F82H-1Ni の模型)"): [("", None, "単位の記載なし（Fe-8Cr-2W）")],
    ("10.1016/j.jnucmat.2012.12.033", "F82H (+1Ni, +2Ni)"): [("", None, "Ni 添加量が試料ごとで、SRIM 入力の組成は記載なし")],
    ("10.1016/j.jnucmat.2014.07.059", "pure V (V-4Cr-4Ti ほかの模型)"): [("", F, "V")],
    ("10.1016/j.jnucmat.2013.12.009", "SUS316L"): [("", WT, {"C": 0.005, "Si": 0.51, "P": 0.014, "S": 0.001, "Cr": 17.36, "Mn": 0.83,
                                                             "Ni": 12.13, "Mo": 2.12, "Fe": None})],
    ("10.1016/j.nme.2018.04.003", "pure W"): [("", F, "W")],
    ("10.1016/j.nme.2022.101122", "PM pure W plate"): [("", F, "W")],
    ("10.1016/j.jnucmat.2014.09.018", "Fe-9Cr steel (F82H の模型)"): [("", None, "表参照（F82H Table 1, wt%）。SRIM 入力の組成は記載なし")],
    ("10.1016/j.jnucmat.2014.01.040", "F82H mod3 / MA957 ほか"): [("", None, "表参照（Table 1）")],
    ("10.1016/j.jnucmat.2007.03.016", "K3-ODS / JLF-1 steels"): [("", None, "表参照（Table 1）")],
    ("10.1016/j.fusengdes.2005.09.049", "ODS ferritic steels"): [("", None, "表参照（Table 1）")],
    ("10.1016/j.jnucmat.2008.12.102", "Fe-9Cr steel (F82H ほかの模型)"): [("", None, "単位の記載なし（Fe-9Cr）")],
    ("10.1016/S0022-3115(00)00090-8", "RAMS (JLF-1 等)"): [("", None, "記載なし")],
    ("10.1016/j.jnucmat.2011.06.041", "ZrH2 (Zr hydride)"): [("", F, "ZrH2")],
    ("10.1016/j.jnucmat.2007.03.149", "ODS ferritic steels (K4 ほか)"): [("", None, "記載なし")],
    ("10.1016/j.jnucmat.2013.04.035", "BCC Fe binary alloys"): [("", None, "記載なし")],
    ("10.1016/j.actamat.2013.07.029", "bcc Fe / Fe-Mn"): [("", None, "記載なし")],
    ("10.1016/j.jnucmat.2014.12.108", "pure Fe（試料は Fe-0.6Cu wt%）"): [("", F, "Fe")],
    ("10.1016/j.jnucmat.2010.09.055", "pure Fe（試料は A533B 鋼）"): [("", F, "Fe")],
    ("10.1016/j.jnucmat.2015.06.057", "ODS Ni-base alloy PM1000e"): [("", None, "記載なし")],
    ("10.1016/j.fusengdes.2016.02.060", "pure Fe（試料は F82H / Eurofer97）"): [("", F, "Fe")],
    ("10.2320/matertrans.MG201212", "W（ろう付け継手の W 側）"): [("", F, "W")],
    ("10.2320/matertrans.MG201212", "ODS ferritic steel（継手の鋼側）"): [("", None, "記載なし")],
    ("10.2320/matertrans.M2016437", "W single crystal (001)"): [("", F, "W")],
    ("10.2320/matertrans.ML201603", "W single crystal (001)"): [("", F, "W")],
    ("10.2320/matertrans.M2017142", "Ni-base ODS superalloy"): [("", None, "記載なし")],
    ("10.2320/matertrans.46.1388", "beta-SiC"): [("", F, "SiC")],
    ("10.2320/matertrans.46.1923", "SiC/SiC (Tyranno-SA / CVI SiC)"): [("", F, "SiC")],
    ("10.2320/matertrans.46.536", "SiC/SiC composite"): [("", F, "SiC")],
    ("10.1088/1757-899X/18/16/162004", "CVD SiC（曲げ応力下）"): [("", F, "SiC")],
    ("10.1088/1757-899X/18/16/162007", "SiC"): [("", F, "SiC")],
    ("10.1088/1757-899X/18/16/162008", "SiC/SiC (CVD SiC matrix, fibers)"): [("", F, "SiC")],
    ("10.1088/1742-6596/262/1/012053", "alpha-Fe"): [("", F, "Fe")],
    ("jspf:97(2021)403", "Fe"): [("", F, "Fe")],
    ("10.1016/j.nme.2016.06.012", "W"): [("", F, "W")],
    ("10.1016/j.nme.2016.06.016", "W, W-5Re"): [("", F, "W")],     # 組成列は W
    ("10.1016/j.nme.2016.06.016", "W, W-3Re"): [("", F, "W")],
    ("10.1016/j.jnucmat.2022.153740", "W-5Ta"): [("", None, "単位の記載なし（W-5%Ta）")],
    ("10.1016/j.jnucmat.2013.08.034", "N-BDS alloy (nano-bubble dispersion strengthened)"): [("", None, "記載なし")],
    ("10.1016/j.jnucmat.2004.04.096", "austenitic stainless steel"): [("", None, "記載なし")],
    ("10.1088/1402-4896/ab408d", "PM W (stress relieved)"): [("", F, "W")],
    # §8.2（本人取得の PDF 40 本）
    ("10.1016/j.jnucmat.2004.04.121", "SiC/SiC (Hi-Nicalon/C/SiC)"): [("", F, "SiC")],
    ("10.1016/j.jnucmat.2015.09.048", "pure Fe"): [("", F, "Fe")],
    ("10.1016/j.nme.2020.100764", "Fe-8Cr-2W (F82H-IEA/BA07 の模型)"): [("", None, "単位の記載なし（Fe-8Cr-2W）")],
    ("10.1016/j.jnucmat.2013.02.031", "Fe-8Cr-2W (F82H IEA の模型)"): [("", None, "単位の記載なし（Fe-8Cr-2W）")],
    ("10.1016/j.jnucmat.2011.01.091", "316FR"): [("", None, "表参照（Table 1、単位の記載なし）")],
    ("10.1016/j.jnucmat.2023.154239", "W"): [("", F, "W")],
    ("10.1016/j.jnucmat.2020.152503", "steels (316FR, 304, HCM12A)"): [("", None, "記載なし（換算値は「in an iron」）")],
    ("10.1016/j.jnucmat.2013.03.013", "delta Zr hydride (H/Zr=1.61)"): [("", None, "SRIM に入れた組成は記載なし（試料の H/Zr=1.61）")],
    ("10.1016/j.nme.2021.101076", "PM W (stress relieved, SR-W)"): [("", F, "W")],
    ("10.1016/j.nme.2016.06.005", "pure W"): [("", F, "W")],
    ("10.1016/j.jnucmat.2016.10.038", "91Fe-9Cr (4 合金の代表)"): [("", None, "単位の記載なし（91Fe-9Cr）")],
    ("10.1016/j.jnucmat.2010.12.204", "pure Fe and Fe binary alloys"): [("", None, "記載なし")],
    ("10.1016/j.jnucmat.2007.03.085", "CVD SiC"): [("", F, "SiC")],
    ("10.1016/j.jnucmat.2006.02.007", "CVD SiC"): [("", F, "SiC")],
    ("10.1016/j.jnucmat.2008.12.169", "Fe-16Cr-0.1Ti ODS ferritic steel"): [("", None, "記載なし")],
    ("10.1016/j.jnucmat.2004.08.014", "SiC/SiC composite (SiC として計算)"): [("", F, "SiC")],
    ("10.1016/j.jnucmat.2007.03.094", "SiC/SiC composite (SiC として計算)"): [("", F, "SiC")],
    ("10.1016/j.nimb.2007.01.078", "SiC/SiC composite (SiC として計算)"): [("", F, "SiC")],
    ("10.1016/j.jnucmat.2008.03.014", "W"): [("", F, "W")],
    ("10.1080/18811248.2011.9711687", "316FR"): [("", None, "表参照（Table 1）")],
    ("10.1080/18811248.2011.9711815", "SUS316L"): [("", None, "単位の記載なし（Table 1）")],
    ("10.1080/18811248.1996.9731895", "Fe-15Cr-20Ni ternary alloy"): [("", WT, {   # 「<0.001」の Mn・Cu は入れない
        "Cr": 15.04, "Ni": 20.12, "C": 0.0061, "Si": 0.0020, "P": 0.0009, "S": 0.0020, "N": 0.0017, "O": 0.0087,
        "Co": 0.003, "Fe": None})],
    ("10.1080/18811248.2007.9711578", "W"): [("", F, "W")],
    ("10.1080/15361055.2017.1350480", "W"): [("", F, "W")],
    ("10.13182/FST03-A377", "beta-SiC (CVD)"): [("", F, "SiC")],
    ("10.13182/FST03-A330", "beta-SiC (CVD)"): [("", F, "SiC")],
    ("10.13182/FST03-A329", "SiC (SiC/SiC composite)"): [("", F, "SiC")],
    ("10.13182/FST05-A796", "SiC/SiC (SiC として計算)"): [("", F, "SiC")],
    ("10.13182/FST01-A11963300", "austenitic stainless steel"): [("", None, "表参照（Table 1。本文のテキストからは読めず）")],
    ("10.13182/FST09-A8921", "F82H/316L dissimilar weld metal"): [("", None, "記載なし")],
    ("10.7566/JPSCP.28.061007", "HCM12A"): [("", None, "表参照（Table I, wt%）。SRIM 入力の組成は記載なし")],
    ("10.4028/www.scientific.net/MSF.1024.53", "steels (316FR, HCM12A ほか; He 注入)"): [("", None, "記載なし（換算値は「in an iron」）")],
    ("10.4028/www.scientific.net/MSF.1024.53", "316FR (HIT)"): [("", None, "記載なし")],
    ("10.4028/www.scientific.net/MSF.1024.53", "HCM12A (HIT)"): [("", None, "記載なし")],
    # §9.2（2026-12-12 夜間依頼で本人が取った PDF 20 本）
    ("10.1016/0022-3115(85)90230-2", "Mo single crystal"): [("", F, "Mo")],
    ("10.1016/0022-3115(92)90605-K", "iron（飛程の計算。試料は 9Cr-0.5V・9Cr-2W 鋼）"): [("", F, "Fe")],
    ("10.1016/0022-3115(93)90396-G", "iron（飛程の計算。試料は 9Cr-1MoVNb・9Cr-2W 鋼）"): [("", F, "Fe")],
    ("10.2320/matertrans1989.34.1090", "iron（飛程の計算。試料は 316 鋼）"): [("", F, "Fe")],
    ("10.1016/S0022-3115(01)00660-2", "JLM-1 (9Cr-2W RAFM steel)"): [("", None, "表参照（Table 1, wt%）。SRIM 入力の組成は記載なし")],
    ("10.1016/S0022-3115(97)00342-5", "SiC/SiC (SiC として計算)"): [("", F, "SiC")],
    ("10.1016/S0022-3115(98)00185-8", "9Cr martensitic steels (Fe-9Cr-C)"): [("", None, "記載なし（試料は Fe-9Cr-C の 3 種）")],
    ("10.1016/S0022-3115(98)00219-0", "Hi-Nicalon fiber (SiC/SiC)"): [("", None, "記載なし（Hi-Nicalon 繊維）")],
    ("10.1016/S0022-3115(98)00338-9", "austenitic steels (304SS, XM-19)"): [("", None, "表参照（Table 1, wt%）。SRIM 入力の組成は記載なし")],
    ("10.1016/S0022-3115(98)00619-9", "SiC fibers (density 2.7)"): [("", None, "記載なし（「SiC fibers」とだけ書く）")],
    ("10.1016/S0022-3115(00)00256-7", "Hi-Nicalon fiber"): [("", None, "記載なし（Hi-Nicalon 繊維）")],
    ("10.1016/S0022-3115(00)00356-1", "austenitic steels (SUS347, SUS310+Nb)"): [("", None, "表参照（Table 1, wt%）。SRIM 入力の組成は記載なし")],
    ("10.1016/S0022-3115(00)00375-5", "SiC (CVD beta-SiC, SiC/SiC, Hi-Nicalon)"): [("", F, "SiC")],
    ("10.1016/S0022-3115(02)01051-6", "SiC/SiC composite (SiC として計算)"): [("", F, "SiC")],
    ("10.1016/S0022-3115(02)01052-8", "CVD SiC (stoichiometric)"): [("", F, "SiC")],
    ("10.1016/S0022-3115(02)01053-X", "SiC fibers (Hi-Nicalon Type-S ほか 3 種)"): [("", None, "記載なし（SiC 繊維 3 種）")],
    ("10.1016/S0022-3115(02)01058-9", "beta-SiC (CVD)"): [("", F, "SiC")],
    ("10.1016/j.jnucmat.2004.04.122", "SiC/SiC composite (SiC として計算)"): [("", F, "SiC")],
    ("10.2320/matertrans.42.171", "Hi-Nicalon fiber"): [("", None, "記載なし（Hi-Nicalon 繊維。C/Si=1.39 と書くが TRIM の組成は書いていない）")],
    ("10.1109/IIT.1998.813783", "CVD polycrystalline beta-SiC"): [("", F, "SiC")],
}

# E_d の割り当てを厳しくする行（値を作らない）
# 1 値（all=）だが、論文がその値を特定の元素の値として書き、ほかの元素にも同じ値を使ったとは書いていないもの
ED_NAMED_ONLY = {
    ("10.1016/j.jnucmat.2020.152749", "W and W alloys"):
        (["W"], "論文は 90 eV を 1 値だけ書く（W 基）。Re・Ta・Mo に同じ値を使ったかは記載なし（Sec2.2, Table1）"),
    ("10.1016/j.nimb.2026.166135", "Fe-Cr-Al combinatorial"):
        (["Fe"], "論文は 40 eV を 1 値だけ書く（Fe 基）。Cr・Al に同じ値を使ったかは記載なし（Sec2.4）"),
}
# E_d がどの層・元素の値か本文で特定できないもの（おすすめに使わない）
ED_UNATTRIBUTED = {
    ("10.1016/j.nme.2021.101102", "alumina scale 700nm on FeCrAl ODS"):
        "帰属不明（Fe=40 が FeCrAl 基材の Fe の値かは本文に明記なし。Sec2.3, Fig1）",
}
# at% は公称組成から作ったもの（SRIM に入れた組成は論文に書かれていない）
NOMINAL_COMPOSITION = {
    ("10.1016/j.jnucmat.2024.155410", "mullite layer"): "公称組成（論文に記載なし）。3Al2O3-2SiO2 から換算。実測 Al/Si=4.3",
}

# 出典（DOI の無いもの・Crossref に無いもの）
MANUAL_SOURCES = {
    "SSRN:6880634": {"id": "sato2026ssrn", "authors": "Sato, T.; Ogino, Y.; Geng, D.; Hasegawa, A.; Kasada, R.; Miwa, M.; Matsuyama, S.; "
                     "Nambu, T.; Ichise, D.; Nakatsuji, C.; Shigemori, K.; Yamanoi, K.", "year": 2026,
                     "title": "Evaluation of Optical and Structural Degradation in HfO2/SiO2 Dielectric Mirrors Induced by 1.5 MeV Helium Ion Irradiation",
                     "journal": "SSRN preprint 6880634 (2026), not peer reviewed", "doi": "", "doc_id": "SSRN 6880634"},
    "jspf:97(2021)403": {"id": "yabuuchi2021jspf", "authors": "Yabuuchi, K.; Kondo, S.; Hinoki, T.; Kasada, R.", "year": 2021,
                         "title": "DuET を用いた核融合炉材料研究（総説。題目は調査ファイルの略記で、原題とは未照合）",
                         "journal": "J. Plasma Fusion Res. 97 (2021) 403-418", "doi": "", "doc_id": "J. Plasma Fusion Res. 97 (2021) 403",
                         "url": "http://www.jspf.or.jp/Journal/PDF_JSPF/jspf2021_07/jspf2021_07-403.pdf"},
}
# Crossref の著者欄で姓名の区切りがずれたもの（調査ファイル §2 の表記に合わせる）
AUTHORS_OVERRIDE = {"10.1016/j.jnucmat.2014.01.040": "Yamamoto, T.; Wu, Y.; Odette, G. R.; Yabuuchi, K.; Kondo, S.; Kimura, A."}
JOURNAL_SHORT = {
    "Journal of Nuclear Materials": "J. Nucl. Mater.", "Nuclear Materials and Energy": "Nucl. Mater. Energy",
    "Fusion Engineering and Design": "Fusion Eng. Des.", "Materials & Design": "Mater. Des.",
    "Materials Science and Engineering: A": "Mater. Sci. Eng. A",
    "Nuclear Instruments and Methods in Physics Research Section B: Beam Interactions with Materials and Atoms": "Nucl. Instrum. Methods B",
    "Journal of the European Ceramic Society": "J. Eur. Ceram. Soc.", "Applied Surface Science": "Appl. Surf. Sci.",
    "Acta Materialia": "Acta Mater.", "MATERIALS TRANSACTIONS": "Mater. Trans.", "Materials Transactions": "Mater. Trans.",
    "The Journal of Physical Chemistry C": "J. Phys. Chem. C",
    "IOP Conference Series: Materials Science and Engineering": "IOP Conf. Ser.: Mater. Sci. Eng.",
    "Journal of Physics: Conference Series": "J. Phys.: Conf. Ser.", "Physica Scripta": "Phys. Scr.",
    "Journal of Nuclear Science and Technology": "J. Nucl. Sci. Technol.", "Fusion Science and Technology": "Fusion Sci. Technol.",
    "Fusion Technology": "Fusion Technol.", "Materials Science Forum": "Mater. Sci. Forum",
}
# Crossref の誌名が会議名だけのもの（巻が無い）
JOURNAL_OVERRIDE = {"10.7566/JPSCP.28.061007": "JPS Conf. Proc. 28 (2020) 061007",
                    "10.1109/IIT.1998.813783": "Proc. Ion Implantation Technology (IIT-98) 2 (1999) 779-782"}


# ---- 行の読み取り ------------------------------------------------------------------------------
def _code_blocks_after(text: str, heading: str) -> list[str]:
    i = text.index(heading)
    j = text.index("```", i)
    k = text.index("```", j + 3)
    return [ln for ln in text[j + 3:k].splitlines() if ln.strip()]


def _row(line: str) -> dict:
    cols = [c.strip() for c in line.split(" | ")]
    if len(cols) != NCOL:
        raise ValueError(f"{len(cols)} 列（{NCOL} 列のはず）: {line[:80]}")
    keys = ["doi", "year", "authors_short", "journal", "ion", "energy_keV", "target_name", "composition", "density", "ed",
            "eb_lattice", "eb_surface", "srim_mode", "dpa_definition", "locator", "confidence", "note"]
    return dict(zip(keys, cols))


def read_rows(text: str) -> list[dict]:
    """§3 の行（§7.1 の訂正がある DOI は §7.1 の行で全部置き換え）＋ §7.3 の行 ＋ §8.2 の行 ＋ §9.2 の行。"""
    first = [_row(x) for x in _code_blocks_after(text, "## 3. データ行")]
    fix = [_row(x) for x in _code_blocks_after(text, "### 7.1 ")]
    second = [_row(x) for x in _code_blocks_after(text, "### 7.3 ")]
    second += [_row(x) for x in _code_blocks_after(text, "8.2 データ行（本人取得の PDF 分）")]
    second += [{**_row(x), "_added_on": ADDED_ON_S9}
               for x in _code_blocks_after(text, S9_HEADING)]
    dup = {r["doi"] for r in second} & {r["doi"] for r in first}
    if dup:
        raise ValueError(f"§7.3/§8.2 の DOI が §3 と重なる: {dup}")
    fixed = {r["doi"] for r in fix}
    out, put = [], set()
    for r in first:
        if r["doi"] in fixed:
            if r["doi"] not in put:
                out += [x for x in fix if x["doi"] == r["doi"]]
                put.add(r["doi"])
            continue
        out.append(r)
    missing = fixed - put
    if missing:
        raise ValueError(f"§7.1 の DOI が §3 に無い: {missing}")
    return out + second


# ---- 値 ---------------------------------------------------------------------------------------
def _num(s: str) -> float | None:
    return None if s in MISSING else float(s)


def _status(s: str) -> str:
    return s if s in MISSING else ""


def _ed(s: str) -> tuple[dict, float | None, str]:
    if s in MISSING:
        return {}, None, s
    pairs = dict(p.split("=") for p in s.split(";"))
    if set(pairs) == {"all"}:
        return {}, float(pairs["all"]), ""
    return {k: float(v) for k, v in pairs.items()}, None, ""


def _mode(s: str) -> tuple[str, str]:
    return {"quick_KP": ("K-P", ""), "full_cascade": ("full cascade", "")}.get(s, ("", _status(s) or s))


def _version(note: str) -> tuple[str, str]:
    m = re.search(r"ver=([^;]+)", note)
    if not m:
        return "", ""
    v = m.group(1).strip()
    if v.startswith("記載なし") or v.startswith("未確認"):
        return "", v
    return v, ""


def to_at_pct(unit: str, comp, weights: dict[str, float]) -> dict[str, float]:
    if unit == F:
        c = parse_formula(comp)
    elif unit == "oxide_wt":
        c = {}
        for ox, w in comp.items():
            f = parse_formula(ox)
            mol = float(w) / sum(n * weights[e] for e, n in f.items())
            for e, n in f.items():
                c[e] = c.get(e, 0.0) + mol * n
    else:
        bal = [k for k, v in comp.items() if v is None]
        assert len(bal) == 1, comp
        vals = {k: float(v) for k, v in comp.items() if v is not None}
        vals[bal[0]] = 100.0 - sum(vals.values())
        c = vals
        if unit == WT:
            els = list(c)
            c = dict(zip(els, to_atomic([c[e] for e in els], [weights[e] for e in els], "wt")))
    tot = sum(c.values())
    return {k: round(v * 100.0 / tot, 6) for k, v in c.items()}


def _comp_text(raw: str, sub: str) -> str:
    return f"{raw}（このうち {sub}）" if sub else raw


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()).strip("-")[:40]


def convert(rows: list[dict], doi_to_id: dict[str, str], weights: dict[str, float]) -> list[dict]:
    out, ids = [], set()
    for r in rows:
        key = (r["doi"], r["target_name"])
        if key not in COMPOSITION:
            raise KeyError(f"COMPOSITION に無い行: {key}")
        ed_given, ed_all, ed_st = _ed(r["ed"])
        mode, mode_st = _mode(r["srim_mode"])
        ver, ver_st = _version(r["note"])
        energy = _num(r["energy_keV"])
        for sub, unit, comp in COMPOSITION[key]:
            at = to_at_pct(unit, comp, weights) if unit else {}
            els = set(at)
            all_mark = ed_all
            ed_note = ""
            if ed_all is not None and key in ED_NAMED_ONLY:
                # 論文は 1 値を特定の元素の値として書き、ほかの元素にも使ったとは書いていない → その元素だけ
                named, why = ED_NAMED_ONLY[key]
                ed = {e: ed_all for e in named if e in els}
                other, all_mark, ed_note = {}, None, why
            elif ed_all is not None and len(at) == 1:
                ed, other, all_mark = {e: ed_all for e in at}, {}, None   # 単元素の標的：値はその元素のもの
            elif ed_all is not None:
                ed, other = {}, {}
                ed_note = "化合物で 1 値（論文の書き方）。どの元素に使ったかは記載なし"
            elif key in ED_UNATTRIBUTED:
                ed, other, ed_note = {}, dict(ed_given), ED_UNATTRIBUTED[key]
            else:
                ed = {e: v for e, v in ed_given.items() if e in els}
                other = {e: v for e, v in ed_given.items() if e not in els}
            status = {}
            for k, s in (("energy", _status(r["energy_keV"])), ("density", _status(r["density"])), ("ed", ed_st),
                         ("lattice", _status(r["eb_lattice"])), ("surface", _status(r["eb_surface"])),
                         ("srim_mode", mode_st), ("srim_version", ver_st)):
                if s:
                    status[k] = s
            if not unit:
                status["composition"] = comp
            elif key in NOMINAL_COMPOSITION:
                status["composition"] = NOMINAL_COMPOSITION[key]
            if ed_note:
                status["ed"] = ed_note
            if ed_all is not None and not at:
                status["ed"] = "化合物で 1 値（論文の書き方）。組成も at% にできない"
            status = {k: LITERAL_CODES.get(v, v) for k, v in status.items()}   # 決まった言葉は辞書のキー（litdata）で書く
            target = r["target_name"] + (f"：{sub}" if sub else "")
            sid = doi_to_id[r["doi"]]
            base = f"usage.{sid}.{_slug(sub or r['target_name'])}"
            if energy is not None:
                base += f".{r['ion'].lower()}{energy:g}kev"
            uid, n = base, 2
            while uid in ids:
                uid, n = f"{base}.{n}", n + 1
            ids.add(uid)
            out.append({
                "id": uid, "source_id": sid, "ion": r["ion"],
                "energy_MeV": None if energy is None else round(energy / 1000.0, 6),
                "target_name": target, "composition_at_pct": at,
                "composition_text": _comp_text(r["composition"], sub), "composition_basis": unit or "",
                "density": _num(r["density"]), "ed_eV": ed, "ed_all_eV": all_mark, "ed_other_eV": other,
                "locator": english_locator(r["locator"]), "srim_mode": mode, "srim_mode_text": r["srim_mode"] if r["srim_mode"] not in MISSING else "",
                "dpa_definition": r["dpa_definition"] if r["dpa_definition"] not in ("—",) else "",
                "lattice_eV": {}, "surface_eV": {}, "srim_version": ver, "status": status,
                **({"composition_kind": "nominal"} if key in NOMINAL_COMPOSITION else {}),
                "note": r["note"], "verification": r["confidence"], "added_by": ADDED_BY,
                "added_on": r.get("_added_on", ADDED_ON)})
    return out


# ---- 出典 -------------------------------------------------------------------------------------
def crossref(doi: str) -> dict:
    url = "https://api.crossref.org/works/" + urllib.parse.quote(doi)
    req = urllib.request.Request(url, headers={"User-Agent": "srim-studio-literature-script"})
    return json.loads(urllib.request.urlopen(req, timeout=30).read())["message"]


def fetch(dois: list[str]) -> None:
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    for d in dois:
        if d in cache or not d.startswith("10."):
            continue
        try:
            m = crossref(d)
        except Exception as e:  # noqa: BLE001
            print("  crossref failed", d, e)
            continue
        cache[d] = {k: m.get(k) for k in ("author", "title", "container-title", "short-container-title", "volume", "page",
                                          "article-number", "issued", "publisher")}
        for au in cache[d].get("author") or []:
            au["affiliation"] = []   # 所属欄にはメールアドレスが入ることがある（書誌には使わない）
        print("  fetched", d)
        time.sleep(0.3)
    CACHE.write_text(json.dumps(dict(sorted(cache.items())), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _initials(given: str) -> str:
    return " ".join(p[0] + "." for p in re.split(r"[\s\-]+", given.strip()) if p)


def _family(s: str) -> str:
    return s.title() if s.isupper() else s   # JNST・FST の Crossref は姓が大文字だけ


def _ascii(s: str) -> str:
    return re.sub(r"[^a-z]", "", unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower())


def source_entry(doi: str, row: dict, cache: dict, used: set[str]) -> dict:
    if doi in MANUAL_SOURCES:
        e = {"citations": None, "citations_date": None, **MANUAL_SOURCES[doi]}
        used.add(e["id"])
        return e
    m = cache[doi]
    auth = [f"{_family(a.get('family', a.get('name', '?')))}, {_initials(a.get('given', ''))}".rstrip(", ") for a in m.get("author") or []]
    year = int(row["year"])
    cont = html.unescape((m.get("container-title") or [""])[0])
    cont = JOURNAL_SHORT.get(cont) or (m.get("short-container-title") or [cont])[0]
    vol = m.get("volume") or ""
    page = (m.get("page") or "").replace("–", "-") or (m.get("article-number") or "")
    if not page:  # Crossref に無ければ調査ファイルの「誌名 巻 開始ページ」の最後の語
        page = row["journal"].split()[-1]
    first = (m.get("author") or [{}])[0].get("family", "x")
    base = f"{_ascii(first)}{year}"
    sid = base
    for suf in "bcdefgh":
        if sid not in used:
            break
        sid = base + suf
    used.add(sid)
    title = html.unescape(re.sub(r"<[^>]+>", "", (m.get("title") or [""])[0])).replace("‐", "-")
    return {"id": sid, "authors": AUTHORS_OVERRIDE.get(doi) or "; ".join(auth), "year": year, "title": re.sub(r"\s+", " ", title).strip(),
            "journal": JOURNAL_OVERRIDE.get(doi) or f"{cont} {vol} ({year}) {page}", "doi": doi, "citations": None, "citations_date": None}


# ---- 本体 -------------------------------------------------------------------------------------
def default_atomdata() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "SRIMStudio" / "SRIM-2013" / "Data" / "ATOMDATA"


def dump(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", required=True)
    ap.add_argument("--atomdata", default=str(default_atomdata()))
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    rows = read_rows(Path(a.md).read_text(encoding="utf-8"))
    dois = list(dict.fromkeys(r["doi"] for r in rows))
    if a.fetch:
        fetch(dois)
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    weights = {e.symbol: e.natural_weight for e in load_atomdata(Path(a.atomdata)).values()}

    existing = json.loads(SOURCES_JSON.read_text(encoding="utf-8"))
    mine = {MANUAL_SOURCES[d]["id"] if d in MANUAL_SOURCES else None for d in dois} - {None}
    prev_added = {s["id"] for s in existing if s.get("added_by") == ADDED_BY} | mine
    kept = [s for s in existing if s["id"] not in prev_added]   # 前回この変換で足した出典は作り直す
    # 作り直した出典は前回と同じ位置に戻す（ほかの変換が後ろに足した出典の順を動かさない）
    at = next((i for i, s in enumerate(existing) if s["id"] in prev_added), len(existing))
    at = sum(1 for s in existing[:at] if s["id"] not in prev_added)
    doi_to_id = {s["doi"].lower(): s["id"] for s in kept if s.get("doi")}
    used = {s["id"] for s in kept}
    new_sources, doi_map = [], {}
    first_row = {}
    for r in rows:
        first_row.setdefault(r["doi"], r)
    for d in dois:
        if d.lower() in doi_to_id:
            doi_map[d] = doi_to_id[d.lower()]
            continue
        if d not in MANUAL_SOURCES and d not in cache:
            raise SystemExit(f"書誌が無い（--fetch で取る）: {d}")
        e = source_entry(d, first_row[d], cache, used)
        e["added_by"] = ADDED_BY
        new_sources.append(e)
        doi_map[d] = e["id"]
    usages = convert(rows, doi_map, weights)

    with_ed = [u for u in usages if u["ed_eV"]]
    print(f"rows {len(rows)} -> usages {len(usages)}; papers {len(dois)}; "
          f"usages with E_d {len(with_ed)} (papers {len({u['source_id'] for u in with_ed})}); "
          f"papers stating any E_d {len({u['source_id'] for u in usages if u['ed_eV'] or u['ed_all_eV'] or u['ed_other_eV']})}; "
          f"no at% {sum(1 for u in usages if not u['composition_at_pct'])}; new sources {len(new_sources)}")
    if not a.write:
        for u in usages:
            print(f"  {u['id']:60s} {u['composition_basis'] or '-':8s} {json.dumps(u['composition_at_pct'])[:70]} ed={u['ed_eV']}")
        for s in new_sources:
            print(f"  src {s['id']:18s} | {s['authors'][:30]} | {s['journal']} | {s['title'][:50]}")
        return 0
    dump(USAGE_OUT, usages)
    dump(SOURCES_JSON, kept[:at] + new_sources + kept[at:])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
