# 材料ライブラリ（R39）

SRIM Studio に同梱する既製の材料の一覧。`scripts/build_material_library.py` が同梱の文献データから作る（手で直さない）。

## きまり

- `srim_studio/core/data/library.json` には **組成と、密度を選ぶ手がかり（相・物質名）だけ** を書く。密度・E_d・結合エネルギーの数値は書かない。
- 値は開くたびに文献データ（`core/ed/data`・`core/params/data`・`srim_usage.json`）から、ふだんのおすすめと同じ道筋で引く。E_d は組成の合う SRIM 使用例が先、無ければ E_d の優先（この表は既定の `element_only`）で選ぶ。データを直せばライブラリの値も変わる。
- 密度は、相の指定があればその相の値（おすすめ度 S〜C）、無ければ組成の合う SRIM 使用例の密度、無ければ密度のおすすめ。
- 出典のある値が無いものは作らずに「要入力」とする（ATOMDATA の密度や SRIM の既定 E_d 25 eV では埋めない）。
- 「埋まっている」＝組成・密度・全元素の E_d に出典がある。lattice・surface（結合エネルギー）は数えない（記録が無ければ SRIM の既定値・ATOMDATA を使う）。
- 組成は、化学式・密度の記録の組成・SRIM 使用例の組成・wt% で与える組成（nominal）の 4 通りだけ。nominal は origin で、名前・規格範囲の中央の公称（V-4Cr-4Ti・ジルカロイ・A533B・K4）と論文の分析値（K3）を分ける。規格の範囲を覚えで書くことはしない（範囲の中央は出典つきの文献調査から。範囲は notes に残す）。
- 水（H2O）・気体は入れていない（文献データに E_d・密度が無い）。
- 合金の微量元素（1 at% 以下）で E_d の記録が無いもの（鋼の N・ODS 鋼の Y2O3 分の O など）は、母相（いちばん多い元素）のおすすめの値を流用する（「微量元素は母相の値を流用」）。数値は写さず、選ぶたびに母相の記録から作る。おすすめ度は C まで、出典は母相の記録のもの。主成分・化合物には使わない。

## 数

- 全 86 件：埋まっている 72 件・要入力のあるもの 14 件
- E_d の出どころ（元素の数）: 元素の値 167、SRIM 使用例 30、同じ族の物質 21、母相の値を流用 10、要入力 9
- 「同じ族の物質」は、この物質の値が無いので別の酸化物・炭化物などの値を借りたもの。次に調べる候補。

## 不足の種類ごと

| 不足 | 件数 | 主な理由 |
|---|---|---|
| 密度 | 6 | その物質（相）の密度の記録が無い、または試料ごとに違う |
| E_d（N） | 6 | N の E_d は化合物（GaN・AlN・ZrN・h-BN 単層）の候補専用の記録だけで、おすすめにしていない。合金の微量（1 at% 以下）の N は母相の値を流用するので、ここに残るのは化合物の N か多めの N |
| E_d（H） | 1 | H の E_d は ZrH2 の計算値（候補専用）だけで、おすすめにしていない |
| E_d（O） | 1 | O の E_d は酸化物の記録だけ。合金の微量（1 at% 以下）の O は母相の値を流用するので、ここに残るのは O がしきいより多い合金 |
| E_d（F） | 1 | F の E_d の記録が無い |

N・O の元素の E_d だけが足りないもの（6 件）: BN（六方晶 h-BN）、BN（立方晶 c-BN）、TiN（窒化チタン）、AlN（窒化アルミニウム）、Si3N4（α）、GaN（窒化ガリウム）

## 分類ごとの一覧

### 酸化物・セラミックス（18 件）

| 状態 | 名前 | 組成 | 密度 g/cm³（出典・おすすめ度・温度） | E_d eV（おすすめ度・出どころ） |
|---|---|---|---|---|
| ✓ | Al2O3（サファイア・α-アルミナ） | Al2O3（化学式） | 3.987（Miyagishi 2025 Sec2, Fig2 (alumina layer)・温度の記載なし） | Al 47.5（B・SRIM 使用例）、O 21（B・SRIM 使用例） |
| ✓ | SiO2（α-石英） | SiO2（化学式） | 2.65（Anthony 2001 Vol. II, Quartz, D(meas.)・B・温度の記載なし） | Si 37（B・元素の値）、O 50（B・同じ族の物質） |
| ✓ | SiO2（溶融石英・シリカガラス） | SiO2（化学式） | 2.2（Particle Data Group 2024 Silicon dioxide (fused quartz)・C・温度の記載なし） | Si 37（B・元素の値）、O 50（B・同じ族の物質） |
| ✓ | MgO（ペリクレース） | MgO（化学式） | 3.58（Anthony 2001 Vol. III, Periclase, D(calc.)・B・温度の記載なし） | Mg 20（B・元素の値）、O 55（B・同じ族の物質） |
| ✓ | MgAl2O4（スピネル） | MgAl2O4（化学式） | 3.578（Redfern 1999 Table 1 p.302・A・299 K） | Mg 20（B・元素の値）、Al 27（B・元素の値）、O 60（B・同じ族の物質） |
| ✓ | ZrO2（単斜晶） | ZrO2（化学式） | 5.81（Howard 1988 abstract p.116・A・温度の記載なし） | Zr 40（B・元素の値）、O 50（B・同じ族の物質） |
| ✓ | 3YSZ（3 mol% Y2O3・正方晶） | Zr0.97Y0.06O2.03（Lim 2022 Table I） | 6.083（Lim 2022 Table I・B・温度の記載なし） | Zr 40（B・元素の値）、Y 36（B・元素の値）、O 50（B・同じ族の物質） |
| ✓ | 8YSZ（8 mol% Y2O3・立方晶） | O65.82Zr29.11Y5.06（Ingel & Lewis 1986 Table I p.326） | 5.97（Ingel & Lewis 1986 Table I p.326・B・温度の記載なし） | O 50（B・同じ族の物質）、Zr 40（B・元素の値）、Y 36（B・元素の値） |
| ✓ | Y2O3（イットリア） | Y2O3（化学式） | 5.032（Ferreira 2006 Table 1 p.50・B・295 K） | Y 25（B・SRIM 使用例）、O 28（B・SRIM 使用例） |
| ✓ | HfO2（ハフニア・単斜晶） | HfO2（化学式） | 10.109（RUH & CORFIELD 1970 Table I p.127・B・温度の記載なし） | Hf 61（B・元素の値）、O 50（B・同じ族の物質） |
| ✓ | CeO2（セリア） | CeO2（化学式） | 7.221（Artini 2015 Table 1 p.4129・B・295 K） | Ce 28（B・元素の値）、O 50（B・同じ族の物質） |
| ✓ | TiO2（ルチル） | TiO2（化学式） | 4.23（Anthony 2001 Rutile, D(meas.)・A・温度の記載なし） | Ti 30（B・元素の値）、O 50（B・同じ族の物質） |
| ✓ | TiO2（アナターゼ） | TiO2（化学式） | 3.893（Anthony 2001 Anatase, Cell Data・B・温度の記載なし） | Ti 30（B・元素の値）、O 50（B・同じ族の物質） |
| ✓ | ZnO（酸化亜鉛） | ZnO（化学式） | 5.673（Anthony 2001 Vol. III, Zincite, D(calc.)・B・温度の記載なし） | Zn 29（B・元素の値）、O 55（B・同じ族の物質） |
| ✓ | YAG（Y3Al5O12） | Y3Al5O12（化学式） | 4.56（Particle Data Group 2012 Yttrium aluminum oxide (2) Y3Al5O12・C・温度の記載なし） | Y 36（B・元素の値）、Al 27（B・元素の値）、O 50（B・同じ族の物質） |
| ✓ | ムライト（Al6Si2O13） | Al6Si2O13（化学式） | 3.2（Miyagishi 2025 Sec2, Fig2 (mullite layer)・温度の記載なし） | Al 47.5（B・SRIM 使用例）、Si 27（B・SRIM 使用例）、O 21.3（B・SRIM 使用例） |
| ✓ | Y2Ti2O7（パイロクロア） | Y2Ti2O7（化学式） | 4.976（Tanaka 2021 Table 2 (rho_theo)・B・温度の記載なし） | Y 36（B・元素の値）、Ti 30（B・元素の値）、O 50（B・同じ族の物質） |
| ✓ | Y4Zr3O12（δ 相） | Y4Zr3O12（化学式） | 5.483（Ray & Stubican 1980 original not checked・C・温度の記載なし） | Y 36（B・元素の値）、Zr 40（B・元素の値）、O 50（B・同じ族の物質） |

### 炭化物・窒化物・ホウ化物（18 件）

| 状態 | 名前 | 組成 | 密度 g/cm³（出典・おすすめ度・温度） | E_d eV（おすすめ度・出どころ） |
|---|---|---|---|---|
| ✓ | SiC（3C・CVD 高純度） | SiC（化学式） | 3.21（Miyagishi 2025 Sec2, Fig2 (SiC layer)・温度の記載なし） | Si 35（B・SRIM 使用例）、C 21（B・SRIM 使用例） |
| ✓ | SiC（6H 単結晶） | SiC（化学式） | 3.21（Huguet-Garcia 2015 sec.2.2 eq.(1)・B・温度の記載なし） | Si 35（B・SRIM 使用例）、C 21（B・SRIM 使用例） |
| ✓ | SiC（焼結 α-SiC） | SiC（化学式） | 3.16（NIST Ceramics Data Portal 2026 Density row・B・293.15 K） | Si 35（B・SRIM 使用例）、C 21（B・SRIM 使用例） |
| ✓ | SiC 繊維（Tyranno-SA3） | SiC（化学式） | 3.1（Bunsell & Piant 2006 Table III p.826・B・温度の記載なし） | Si 35（B・SRIM 使用例）、C 21（B・SRIM 使用例） |
| ✓ | SiC 繊維（Hi-Nicalon Type S） | SiC（化学式） | 3.05（Bunsell & Piant 2006 Table III p.826・B・温度の記載なし） | Si 35（B・SRIM 使用例）、C 21（B・SRIM 使用例） |
| 要入力 | SiC/SiC 複合材 | SiC（化学式） | **要入力**（試料ごとに違うので、使う試料の値を入れてください） | Si 35（B・SRIM 使用例）、C 21（B・SRIM 使用例） |
| ✓ | B4C（炭化ホウ素） | B4C（化学式） | 2.52（Particle Data Group 2024 Boron carbide (B4C)・A・温度の記載なし） | B 46（B・元素の値）、C 69（B・元素の値） |
| 要入力 | BN（六方晶 h-BN） | BN（化学式） | 2.298（Kurakevych & Solozhenko 2007 crystal data p.i81・B・297 K） | B 46（B・元素の値）、N **要入力** |
| 要入力 | BN（立方晶 c-BN） | BN（化学式） | 3.489（Wyckoff 1963 Vol.1 (COD bibliography p.85); original not checked・C・温度の記載なし） | B 46（B・元素の値）、N **要入力** |
| ✓ | TiC（炭化チタン） | TiC（化学式） | 4.938（Wyckoff 1963 original not checked・C・温度の記載なし） | Ti 30（B・元素の値）、C 69（B・元素の値） |
| ✓ | ZrC（ZrC0.9） | ZrC0.9（Ulmer 2015 Table 2） | 6.5（Ulmer 2015 Table 2・B・温度の記載なし） | Zr 40（B・元素の値）、C 69（B・元素の値） |
| ✓ | TaC（炭化タンタル） | TaC（化学式） | 14.5（Anthony 2001 D(calc.)・B・温度の記載なし） | Ta 90（B・元素の値）、C 69（B・元素の値） |
| ✓ | M23C6（Cr23C6） | Cr23C6（化学式） | 6.972（Bowman 1972 original not checked・C・温度の記載なし） | Cr 40（B・元素の値）、C 69（B・元素の値） |
| 要入力 | TiN（窒化チタン） | TiN（化学式） | 5.38（Anthony 2001 Osbornite, D(calc.)・B・温度の記載なし） | Ti 30（B・元素の値）、N **要入力** |
| 要入力 | AlN（窒化アルミニウム） | AlN（化学式） | 3.263（Wyckoff 1963 Vol.1 (COD bibliography p.85); original not checked・C・温度の記載なし） | Al 27（B・元素の値）、N **要入力** |
| 要入力 | Si3N4（α） | Si3N4（化学式） | 3.169（Anthony 2001 Nierite, D(meas.)・A・温度の記載なし） | Si 37（B・元素の値）、N **要入力** |
| ✓ | ZrB2（二ホウ化ジルコニウム） | ZrB2（化学式） | 6.094（Blumenthal 1949 original not checked・C・温度の記載なし） | Zr 40（B・元素の値）、B 46（B・元素の値） |
| ✓ | TiB2（二ホウ化チタン） | TiB2（化学式） | 4.5（Munro 2000 Density row・B・293.15 K） | Ti 30（B・元素の値）、B 46（B・元素の値） |

### 純金属（8 件）

| 状態 | 名前 | 組成 | 密度 g/cm³（出典・おすすめ度・温度） | E_d eV（おすすめ度・出どころ） |
|---|---|---|---|---|
| ✓ | Al（アルミニウム） | Al（化学式） | 2.699（Particle Data Group 2024 aluminum (Al)・B・温度の記載なし） | Al 27（B・元素の値） |
| ✓ | Ti（α-チタン） | Ti（化学式） | 4.54（Particle Data Group 2024 page・A・温度の記載なし） | Ti 30（B・元素の値） |
| ✓ | Cu（銅） | Cu（化学式） | 8.96（Particle Data Group 2024 copper (Cu)・B・温度の記載なし） | Cu 30（B・元素の値） |
| ✓ | Ta（タンタル） | Ta（化学式） | 16.65（Particle Data Group 2024 tantalum (Ta)・B・温度の記載なし） | Ta 90（B・元素の値） |
| ✓ | Au（金） | Au（化学式） | 19.32（Particle Data Group 2024 gold (Au)・B・温度の記載なし） | Au 43（B・元素の値） |
| ✓ | Ag（銀） | Ag（化学式） | 10.5（Particle Data Group 2024 silver (Ag)・B・温度の記載なし） | Ag 39（B・元素の値） |
| ✓ | Pt（白金） | Pt（化学式） | 21.45（Particle Data Group 2024 platinum (Pt)・B・温度の記載なし） | Pt 44（B・元素の値） |
| ✓ | Re（レニウム） | Re（化学式） | 21.02（Particle Data Group 2024 rhenium (Re)・C・温度の記載なし） | Re 60（B・元素の値） |

### 鋼・Fe 基合金（11 件）

| 状態 | 名前 | 組成 | 密度 g/cm³（出典・おすすめ度・温度） | E_d eV（おすすめ度・出どころ） |
|---|---|---|---|---|
| ✓ | Fe（α-鉄） | Fe（化学式） | 7.874（Anthony 2001 Iron, D(calc.)・A・温度の記載なし） | Fe 40（B・SRIM 使用例） |
| ✓ | F82H（低放射化フェライト鋼） | Fe89.95Cr8.51W0.607C0.42V0.209Si0.16Mn0.102N0.024Ni0.019Ta0.006（芝 清之 1997 Sec. 4.2.1, density (p. 29)） | 7.87（芝 清之 1997 Sec. 4.2.1, density (p. 29)・B・293.15 K） | Fe 40（B・元素の値）、Cr 40（B・元素の値）、W 90（B・元素の値）、C 69（B・元素の値）、V 57（B・元素の値）、Si 37（B・元素の値）、Mn 33（B・元素の値）、N 40（C・母相の値を流用）、Ni 33（B・元素の値）、Ta 90（B・元素の値） |
| ✓ | EUROFER97 | Fe88.74Cr9.63C0.510Mn0.405W0.333V0.219N0.119Ta0.037（Tavassoli 2004 original not checked） | 7.75（Tavassoli 2004 original not checked・C・温度の記載なし） | Fe 40（B・元素の値）、Cr 40（B・元素の値）、C 69（B・元素の値）、Mn 33（B・元素の値）、W 90（B・元素の値）、V 57（B・元素の値）、N 40（C・母相の値を流用）、Ta 90（B・元素の値） |
| ✓ | MA956（ODS FeCrAl） | Fe69.65Cr20.12Al9.21Ti0.437O0.348Y0.232（Special Metals Corporation 2004 p.1 Physical Properties） | 7.25（Special Metals Corporation 2004 p.1 Physical Properties・B・温度の記載なし） | Fe 40（B・元素の値）、Cr 40（B・元素の値）、Al 27（B・元素の値）、Ti 30（B・元素の値）、O 40（C・母相の値を流用）、Y 36（B・元素の値） |
| ✓ | PM2000（ODS FeCrAl） | Fe69.31Cr18.98Al10.59Ti0.543O0.345Y0.230（Plansee original not checked） | 7.18（Plansee original not checked・C・温度の記載なし） | Fe 40（B・元素の値）、Cr 40（B・元素の値）、Al 27（B・元素の値）、Ti 30（B・元素の値）、O 40（C・母相の値を流用）、Y 36（B・元素の値） |
| ✓ | MA957（ODS フェライト鋼） | Fe83.40Cr14.86Ti1.153O0.198Mo0.173Y0.132N0.047C0.046（Regle 1994 original not checked） | 7.62（Regle 1994 original not checked・C・温度の記載なし） | Fe 40（B・元素の値）、Cr 40（B・元素の値）、Ti 30（B・元素の値）、O 40（C・母相の値を流用）、Mo 65（B・元素の値）、Y 36（B・元素の値）、N 40（C・母相の値を流用）、C 69（B・元素の値） |
| 要入力 | K3 ODS 鋼 | C0.3533Si0.0623Cr16.32W0.5251Al9.023Ti0.3101Y0.1729O0.2593Fe72.97（分析値 K3 分析値 C0.08 Si0.033 Cr16 W1.82 Al4.59 Ti0.28 Y2O3 0.368 Fe bal（wt%）） | **要入力**（登録された値がありません。手で入力してください（出典なし）） | C 69（B・元素の値）、Si 37（B・元素の値）、Cr 40（B・元素の値）、W 90（B・元素の値）、Al 27（B・元素の値）、Ti 30（B・元素の値）、Y 36（B・元素の値）、O 40（C・母相の値を流用）、Fe 40（B・元素の値） |
| 要入力 | K4 ODS 鋼（FeCrAl） | Cr19.54Al7.929W0.5818Ti0.335Y0.1421O0.2133Fe71.25（公称組成 K4 公称 Fe-19Cr-4Al-2W-0.3Ti-0.3Y2O3（wt%）） | **要入力**（登録された値がありません。手で入力してください（出典なし）） | Cr 40（B・元素の値）、Al 27（B・元素の値）、W 90（B・元素の値）、Ti 30（B・元素の値）、Y 36（B・元素の値）、O 40（C・母相の値を流用）、Fe 40（B・元素の値） |
| ✓ | 316L ステンレス鋼 | C0.0232Si1.01P0.0252S0.0017Cr18.58Mn0.8407Ni11.5Mo1.23Fe66.79（Yabuuchi 2014 Sec2, Fig1, Table1（SRIM 使用例: SUS316L）（wt から at%）） | 8.027（Upmet 2026 Physical Properties p.2・A・温度の記載なし） | C 69（B・元素の値）、Si 37（B・元素の値）、P 20（B・元素の値）、S 20（B・元素の値）、Cr 40（B・元素の値）、Mn 33（B・元素の値）、Ni 33（B・元素の値）、Mo 65（B・元素の値）、Fe 40（B・元素の値） |
| ✓ | 316LN ステンレス鋼 | Cr17.58Ni12.84C0.0648Mn1.406Si0.6926Mo1.35S0.0017P0.0144N0.6269Fe65.42（Feng 2025 Sec2, Fig2, Table1（SRIM 使用例: 316LN）（wt から at%）） | 8（ATI 2014 Physical Properties・B・295.15 K） | Cr 40（B・SRIM 使用例）、Ni 33（B・SRIM 使用例）、C 69（B・元素の値）、Mn 33（B・元素の値）、Si 37（B・元素の値）、Mo 65（B・元素の値）、S 20（B・元素の値）、P 20（B・元素の値）、N 40（C・母相の値を流用）、Fe 40（B・SRIM 使用例） |
| 要入力 | A533B（原子炉圧力容器鋼） | Fe97.28Mn1.346Si0.5466Mo0.3055Ni0.5231（公称組成 ASTM A533/A533M-16 Type B 溶鋼分析の中央（Mn 1.15-1.50, Si 0.15-0.40, Mo 0.45-0.60, Ni 0.40-0.70 wt%）。C≤0.25・P≤0.025・S≤0.025 は上限だけなので入れていない） | **要入力**（登録された値がありません。手で入力してください（出典なし）） | Fe 40（B・元素の値）、Mn 33（B・元素の値）、Si 37（B・元素の値）、Mo 65（B・元素の値）、Ni 33（B・元素の値） |

### W・Mo・V・Cr 系（10 件）

| 状態 | 名前 | 組成 | 密度 g/cm³（出典・おすすめ度・温度） | E_d eV（おすすめ度・出どころ） |
|---|---|---|---|---|
| ✓ | W（タングステン） | W（化学式） | 19.258（Dubrovinsky & Saxena 1997 Table 1 p.548・S・298 K） | W 90（B・SRIM 使用例） |
| ✓ | W-1Re | ReW99（Wang 2021 Sec2.2, Table1（SRIM 使用例: W and W alloys：W-1Re）） | 19.32（Particle Data Group 2024 tungsten (W), rhenium (Re)・C・温度の記載なし） | Re 60（B・元素の値）、W 90（B・SRIM 使用例） |
| ✓ | W-3Re | W97.037Re2.963（Nanmac Corporation 2009 p.2 Density） | 19.4（Nanmac Corporation 2009 p.2 Density・B・温度の記載なし） | W 90（B・SRIM 使用例）、Re 60（B・元素の値） |
| ✓ | W-5Re | W95.060Re4.940（Nanmac Corporation 2009 p.2 Density） | 19.4（Nanmac Corporation 2009 p.2 Density・B・温度の記載なし） | W 90（B・SRIM 使用例）、Re 60（B・元素の値） |
| ✓ | W-25Re | W75.239Re24.761（Nanmac Corporation 2009 p.2 Density） | 19.7（Nanmac Corporation 2009 p.2 Density・B・温度の記載なし） | W 90（B・元素の値）、Re 60（B・元素の値） |
| ✓ | W-5Ta | Ta5W95（Wang 2021 Sec2.2, Table1（SRIM 使用例: W and W alloys：W-5Ta）） | 19.15（Particle Data Group 2024 tungsten (W), tantalum (Ta)・C・温度の記載なし） | Ta 90（B・元素の値）、W 90（B・SRIM 使用例） |
| ✓ | Mo（モリブデン） | Mo（化学式） | 10.22（Particle Data Group 2024 molybdenum (Mo)・B・温度の記載なし） | Mo 60（B・SRIM 使用例） |
| ✓ | V（バナジウム） | V（化学式） | 6.11（Particle Data Group 2024 vanadium (V)・A・温度の記載なし） | V 40（B・SRIM 使用例） |
| ✓ | V-4Cr-4Ti | V91.84Cr3.912Ti4.247（公称組成 V-4Cr-4Ti（wt%）） | 6.05（Billone property table, Density row・C・温度の記載なし） | V 57（B・元素の値）、Cr 40（B・元素の値）、Ti 30（B・元素の値） |
| ✓ | Cr（クロム） | Cr（化学式） | 7.18（Particle Data Group 2024 chromium (Cr)・A・温度の記載なし） | Cr 40（B・元素の値） |

### Zr 系・Ni 基（6 件）

| 状態 | 名前 | 組成 | 密度 g/cm³（出典・おすすめ度・温度） | E_d eV（おすすめ度・出どころ） |
|---|---|---|---|---|
| ✓ | Zr（α-ジルコニウム） | Zr（化学式） | 6.506（Particle Data Group 2024 zirconium (Zr)・C・温度の記載なし） | Zr 40（B・元素の値） |
| 要入力 | ジルカロイ-2 | Zr98.4Sn1.116Fe0.2208Cr0.1757Ni0.0856（公称組成 Zircaloy-2 ASTM R60802 範囲の中央（Sn 1.20-1.70, Fe 0.07-0.20, Cr 0.05-0.15, Ni 0.03-0.08 wt%）、O なし） | **要入力**（登録された値がありません。手で入力してください（出典なし）） | Zr 40（B・元素の値）、Sn 20（B・元素の値）、Fe 40（B・元素の値）、Cr 40（B・元素の値）、Ni 33（B・元素の値） |
| ✓ | ジルカロイ-4 | Zr98.37Sn1.116Fe0.3434Cr0.1757（公称組成 Zircaloy-4 ASTM R60804 範囲の中央（Sn 1.20-1.70, Fe 0.18-0.24, Cr 0.07-0.13 wt%）、O なし） | 6.55（ATI 2015 p.3 Properties of Zircaloy-4・B・温度の記載なし） | Zr 40（B・元素の値）、Sn 20（B・元素の値）、Fe 40（B・元素の値）、Cr 40（B・元素の値） |
| 要入力 | ZrH2（水素化ジルコニウム） | ZrH2（化学式） | 5.616（Lityagina 1992 original not checked・C・温度の記載なし） | Zr 40（B・元素の値）、H **要入力** |
| ✓ | Ni（ニッケル） | Ni（化学式） | 8.902（Particle Data Group 2024 page・B・温度の記載なし） | Ni 33（B・元素の値） |
| 要入力 | Ni 基 ODS 超合金 MS4 | C0.0497Cr2.355Fe0.1284Mo0.2491W1.612Co3.031Ta2.618Al12.18Nb0.0643Zr0.0917B0.0608Y0.5376Hf0.1607O1.382N0.0162Ni75.47（Konno 2019 Sec2, Table1-2（SRIM 使用例: Ni-based ODS superalloy MS4）（wt から at%）） | **要入力**（登録された値がありません。手で入力してください（出典なし）） | C 69（B・元素の値）、Cr 40（B・元素の値）、Fe 40（B・元素の値）、Mo 65（B・元素の値）、W 90（B・元素の値）、Co 36（B・元素の値）、Ta 90（B・元素の値）、Al 27（B・元素の値）、Nb 78（B・元素の値）、Zr 40（B・元素の値）、B 46（B・元素の値）、Y 36（B・元素の値）、Hf 61（B・元素の値）、O **要入力**、N 33（C・母相の値を流用）、Ni 33（B・元素の値） |

### 核融合・原子炉材料（8 件）

| 状態 | 名前 | 組成 | 密度 g/cm³（出典・おすすめ度・温度） | E_d eV（おすすめ度・出どころ） |
|---|---|---|---|---|
| ✓ | UO2（二酸化ウラン） | UO2（化学式） | 10.969（Anthony 2001 Uraninite, Cell Data・A・温度の記載なし） | U 39（B・元素の値）、O 20（B・同じ族の物質） |
| ✓ | ThO2（二酸化トリウム） | ThO2（化学式） | 9.991（Anthony 2001 Thorianite, D(calc.)・B・温度の記載なし） | Th 44（B・元素の値）、O 50（B・同じ族の物質） |
| ✓ | Be（ベリリウム） | Be（化学式） | 1.848（Particle Data Group 2024 page・B・温度の記載なし） | Be 31（B・元素の値） |
| ✓ | BeO（ベリリア） | BeO（化学式） | 3.01（Particle Data Group 2024 beryllium oxide (BeO)・B・温度の記載なし） | Be 31（B・元素の値）、O 70（B・同じ族の物質） |
| ✓ | Li2TiO3（増殖材） | Li2TiO3（化学式） | 3.429（Dorrian & Newnham 1969 original not checked・C・温度の記載なし） | Li 19（B・元素の値）、Ti 30（B・元素の値）、O 50（B・同じ族の物質） |
| ✓ | Li4SiO4（増殖材） | Li4SiO4（化学式） | 2.393（Deng 2015 original not checked・C・293 K） | Li 19（B・元素の値）、Si 37（B・元素の値）、O 50（B・同じ族の物質） |
| ✓ | 原子炉黒鉛 IG-110 | C（化学式） | 1.7617（Burchell 2009 Table 10 p.81・B・温度の記載なし） | C 69（B・元素の値） |
| ✓ | 原子炉黒鉛 NBG-18 | C（化学式） | 1.8713（Burchell 2009 Table 10 p.81・B・温度の記載なし） | C 69（B・元素の値） |

### 半導体・その他（7 件）

| 状態 | 名前 | 組成 | 密度 g/cm³（出典・おすすめ度・温度） | E_d eV（おすすめ度・出どころ） |
|---|---|---|---|---|
| ✓ | Si（シリコン単結晶） | Si（化学式） | 2.329（Particle Data Group 2024 page・A・温度の記載なし） | Si 37（B・元素の値） |
| ✓ | Ge（ゲルマニウム） | Ge（化学式） | 5.323（Particle Data Group 2024 page・B・温度の記載なし） | Ge 35（B・元素の値） |
| 要入力 | GaN（窒化ガリウム） | GaN（化学式） | 6.093（Leszczynski 1994 Table I p.4910・B・294 K） | Ga 23（B・元素の値）、N **要入力** |
| ✓ | β-Ga2O3 | Ga2O3（化学式） | 5.961（Åhman 1996 crystal data p.1337・B・273 K） | Ga 23（B・元素の値）、O 50（B・同じ族の物質） |
| ✓ | C（黒鉛） | C（化学式） | 2.265（Particle Data Group 2024 page・A・温度の記載なし） | C 69（B・元素の値） |
| ✓ | C（ダイヤモンド） | C（化学式） | 3.511（Anthony 2001 Diamond, D(meas.)・B・温度の記載なし） | C 69（B・元素の値） |
| 要入力 | LiF（フッ化リチウム） | LiF（化学式） | 2.635（Particle Data Group 2024 lithium fluoride (LiF)・B・温度の記載なし） | Li 19（B・元素の値）、F **要入力** |

## 次に調べるもの（要入力）

| 名前 | 要入力 | メモ |
|---|---|---|
| SiC/SiC 複合材 | 密度 | 密度は気孔率と繊維・界面相で変わるので、試料の値を入れる（要入力）。 |
| BN（六方晶 h-BN） | E_d（N） |  |
| BN（立方晶 c-BN） | E_d（N） |  |
| TiN（窒化チタン） | E_d（N） |  |
| AlN（窒化アルミニウム） | E_d（N） |  |
| Si3N4（α） | E_d（N） |  |
| K3 ODS 鋼 | 密度 | 組成は分析値（K3 分析値 C0.08 Si0.033 Cr16 W1.82 Al4.59 Ti0.28 Y2O3 0.368 Fe bal（wt%））。Hsiung 2010 §2 が Yutani 2007 を引用［B］。密度は出典のある値が無い（Al を含むので理想混合も不可。要入力）。 |
| K4 ODS 鋼（FeCrAl） | 密度 | 組成は規格・公称（K4 公称 Fe-19Cr-4Al-2W-0.3Ti-0.3Y2O3（wt%））。Kasada 2007 抄録［B］。分析値は Kimura 2007 JNST（PDF が必要）。Cr と K4 の名前の対応に食い違いの報告あり（C、未解決）。密度は出典のある値が無い（Al を含むので理想混合も不可。要入力）。 |
| A533B（原子炉圧力容器鋼） | 密度 | 組成は規格・公称（ASTM A533/A533M-16 Type B 溶鋼分析の中央（Mn 1.15-1.50, Si 0.15-0.40, Mo 0.45-0.60, Ni 0.40-0.70 wt%）。C≤0.25・P≤0.025・S≤0.025 は上限だけなので入れていない）。ASTM A533/A533M-16 Table 1［A］。C は試料の分析値を入れる。密度は出典のある値が無い（要入力。Moen の NRC 資料は未確認）。 |
| ジルカロイ-2 | 密度 | 組成は規格・公称（Zircaloy-2 ASTM R60802 範囲の中央（Sn 1.20-1.70, Fe 0.07-0.20, Cr 0.05-0.15, Ni 0.03-0.08 wt%）、O なし）。ATI Technical Data Sheet Zirconium Alloys (2015) p.3 COMPOSITION［A］。IAEA 2022 Table 2.4 と一致。O は Per P.O.（0.09-0.16 wt%、入れると 0.71 at%）。密度は出典のある値が無い（ATI・IAEA 2022 とも記載なし。理想混合の 6.52 は目安で入れていない）。 |
| ZrH2（水素化ジルコニウム） | E_d（H） |  |
| Ni 基 ODS 超合金 MS4 | E_d（O）・密度 | 組成は SRIM 使用例（wt% から at% にしたもの）。 |
| GaN（窒化ガリウム） | E_d（N） |  |
| LiF（フッ化リチウム） | E_d（F） |  |

## E_d を同じ族の物質から借りているもの

SiO2（α-石英） の O、SiO2（溶融石英・シリカガラス） の O、MgO（ペリクレース） の O、MgAl2O4（スピネル） の O、ZrO2（単斜晶） の O、3YSZ（3 mol% Y2O3・正方晶） の O、8YSZ（8 mol% Y2O3・立方晶） の O、HfO2（ハフニア・単斜晶） の O、CeO2（セリア） の O、TiO2（ルチル） の O、TiO2（アナターゼ） の O、ZnO（酸化亜鉛） の O、YAG（Y3Al5O12） の O、Y2Ti2O7（パイロクロア） の O、Y4Zr3O12（δ 相） の O、UO2（二酸化ウラン） の O、ThO2（二酸化トリウム） の O、BeO（ベリリア） の O、Li2TiO3（増殖材） の O、Li4SiO4（増殖材） の O、β-Ga2O3 の O

## 微量元素に母相の E_d を流用しているもの

微量元素は母相の値を流用。値は表を作るときに母相の記録から引いたもの（おすすめ度は C まで）。その元素の文献値が入れば、そちらが先に選ばれる。

| 名前 | 元素 | at% | 流用元（母相の記録） |
|---|---|---|---|
| F82H（低放射化フェライト鋼） | N | 0.024 | konobeyev2017-Fe |
| EUROFER97 | N | 0.119 | konobeyev2017-Fe |
| MA956（ODS FeCrAl） | O | 0.348 | konobeyev2017-Fe |
| PM2000（ODS FeCrAl） | O | 0.345 | konobeyev2017-Fe |
| MA957（ODS フェライト鋼） | O | 0.198 | konobeyev2017-Fe |
| MA957（ODS フェライト鋼） | N | 0.047 | konobeyev2017-Fe |
| K3 ODS 鋼 | O | 0.259 | konobeyev2017-Fe |
| K4 ODS 鋼（FeCrAl） | O | 0.213 | konobeyev2017-Fe |
| 316LN ステンレス鋼 | N | 0.627 | usage.feng2025.316ln.au3000kev.Fe |
| Ni 基 ODS 超合金 MS4 | N | 0.0162 | konobeyev2017-Ni |
