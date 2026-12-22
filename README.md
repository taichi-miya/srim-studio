<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo/srim_studio_mark_dark.svg">
    <img src="docs/logo/srim_studio_mark.svg" alt="SRIM Studio のロゴ" width="128">
  </picture>
</p>

# SRIM Studio（srim-studio）

SRIM-2013 の TRIM.exe を、Windows の画面アプリから**並列に回して合算し、dpa と注入濃度まで出す**道具です。

> SRIM Studio は SRIM-2013 の**非公式**のフロントエンドです。SRIM および J. F. Ziegler 氏とは関係がなく、承認も受けていません。SRIM 本体は同梱しません（お手元の SRIM-2013 を使います）。

- 1 つの計算（例：3 MeV Si → SiO₂、30,000 イオン）を、乱数の種の違う複数の TRIM に分けて同時に走らせ、結果を 1 つに合算します。
- 合算した `merged/` は SRIM と同じ並び（見出し行・列）なので、今までの作図スクリプトでそのまま読めます。
- 走らせる前に少ないイオン数で所要時間を見積もり、イオンの止まる深さを図で確かめられます。
- 結果から、照射量 Φ に応じた dpa と注入イオン濃度の深さ分布、深さの範囲ごとの平均、ナノインデンテーション・マイクロピラーの見込み、照射実験の設計（ビーム電流 → 照射時間）まで出します。
- 論文の方法の節に貼る英文（`methods.txt`）と、使った値の出典の一覧（`references.txt`・`references.bib`）を、結果フォルダに書き出します。
- はじめての人向けに、本物の画面で 1 本の計算を通すチュートリアル（認定バッジつき）があります。

> **SRIM の使い方を日本語で学ぶなら**：Web 教科書「[はじめての照射損傷](https://taichi-miya.github.io/radiation-damage-basics/)」の第Ⅱ部「[SRIM/TRIM 日本語マニュアル](https://taichi-miya.github.io/radiation-damage-basics/srim/00-install/)」に、インストール・入力の決め方・計算モードの選び方・dpa の計算方法をまとめています。

![見積もりの窓](docs/images/estimate.png)

## 必要なもの

- Windows 10 / 11（それ以外の OS では動きません。Mac では、仮想環境に Windows 11 を入れて使います：[Mac で使う](docs/mac.md)）
- Python 3.11 以上
- Git for Windows（GitHub から直接入れるため）
- SRIM-2013（<http://www.srim.org/> から入手）。配布物を **`SRIM-Setup` フォルダごと** 展開しておきます。
  - SRIM のインストーラー（管理者権限が要る `_SRIM-Setup (Right-Click).bat`）は**実行しなくてかまいません**。
    SRIM Studio は、SRIM-Setup の中の `MSVBvm50.exe`（Microsoft の署名つき）から VB5 のランタイムだけを取り出し、作業用のコピーの横に置いて TRIM を動かします。PC の設定やレジストリは変えません。
  - 必要なファイル：`TRIM.exe`、`Data/ATOMDATA` ほか `Data/` 一式、`SRIM-Setup/` の `MSVBvm50.exe`・`ComDlg32.ocx`・`ComCtl32.ocx`・`MSFlxGrd.ocx`・`TabCtl32.ocx`・`RichTx32.ocx`。

## インストール

1. **Python 3.11 以上を入れる**：<https://www.python.org/downloads/> のインストーラー（「Add python.exe to PATH」に印を入れる）か、PowerShell で `winget install Python.Python.3.13`。
2. **Git for Windows を入れる**：<https://git-scm.com/download/win> か `winget install Git.Git`。
3. **pipx を入れる**（アプリを専用の環境に入れる道具。おすすめ）：

   ```powershell
   python -m pip install --user pipx
   python -m pipx ensurepath
   ```

   終わったら PowerShell を開き直します。`python` が見つからないときは `py` に読み替えてください。
4. **SRIM Studio を入れる**：

   ```powershell
   pipx install git+https://github.com/taichi-miya/srim-studio
   # pipx を使わない場合
   pip install git+https://github.com/taichi-miya/srim-studio
   ```
### 更新する

```powershell
pipx upgrade srim-studio
# pipx を使わない場合
pip install --upgrade git+https://github.com/taichi-miya/srim-studio
```

版の番号が同じで更新されないときは、`pipx reinstall srim-studio`（pip なら `--force-reinstall` を足す）で入れ直します。設定・作業・結果は消えません。0.1.3 から Excel の書き出しに openpyxl を使うので、pip で `--no-deps` を付けて更新した人は付けずに入れ直してください。

## 起動と初回設定

```powershell
srim-studio            # 画面を開く
srim-studio check      # SRIM の場所と作業フォルダを検査する（画面なし）
```

SRIM の場所が決まっていないと、初めて開いたときに設定のタブが開きます。

### SRIM を取り込む（おすすめ）

設定の「SRIM を取り込む」で、お手元の SRIM のフォルダか SRIM の `.zip` を、この PC 専用の場所 `%LOCALAPPDATA%\SRIMStudio\SRIM-2013` に写して使えます。OneDrive の同期や、元のフォルダの移動・書き換えの影響を受けなくなります。

- 設定を開くと、よくある場所（ドキュメント・OneDrive のドキュメント・ダウンロード・デスクトップ・`C:\SRIM*`・`C:\Program Files*\SRIM*`）から、使える SRIM のフォルダと、名前が `SRIM` で始まる `.zip` を探して並べます。「取り込む」を押すか、「フォルダを選んで取り込む…」「zip を選んで取り込む…」で選びます。進み具合と結果はその場に出ます。
- 元のフォルダ・zip は読むだけで書き換えません。いったん一時フォルダに写して中身（`TRIM.exe`・`Data/ATOMDATA`・`SRIM-Setup` 一式）を確かめてから、前の取り込みと入れ替えます。失敗しても前の SRIM はそのまま使えます。
- SRIM 公式の配布物（`SRIM-2013-Std.exe` など）は自己解凍形式です。そのままは取り込めないので、一度実行して展開し、展開したフォルダを選んでください。
- 取り込みが終わると「SRIM の場所」がそこになります。SRIM の場所が空のときも、取り込んだ SRIM があればそれを使います。見積もり・計算の最中は取り込めません。
- SRIM 本体は SRIM Studio に同梱しません（再配布は SRIM の作者のものです）。

| 項目 | 既定 | 説明 |
|---|---|---|
| SRIM の場所 | 取り込んだ SRIM（無ければなし） | `TRIM.exe` のあるフォルダ。OneDrive の中や日本語の名前でもかまいません（コピー元として読むだけ）。 |
| 作業フォルダ | `%LOCALAPPDATA%\SRIMStudio\work` | TRIM を動かす専用のコピー（`w01`、`w02`…）を作る場所。**OneDrive の外**に置き、この PC の文字コード（ANSI）で表せるパスにします。 |
| 出力先 | `%USERPROFILE%\SRIMStudio\results` | 結果フォルダを作る場所。 |

設定は `%LOCALAPPDATA%\SRIMStudio\config.json` に保存されます。環境変数 `SRIM_STUDIO_SRIM_DIR` があれば、それが SRIM の場所として優先されます。

## 画面のつくり

| 場所 | 中身 |
|---|---|
| 左上 | **準備 ／ 分析** の切り替え（`Ctrl+1` ／ `Ctrl+2`） |
| 上端のタブ | 準備ではシーケンス（バッチの並び）、分析では開いた結果。設定もタブで開きます（右上の ⚙・`Ctrl+,`）。右上の「コマンド」（`Ctrl+K`）で、すべての操作を名前で探して実行できます |
| 左 | **実行の履歴**。1 行が 1 回の実行で、開くと中のバッチが並びます。分析ではバッチを押すと結果がタブで開きます。行にポインタを置くと出る「複製」で、同じ条件の新しいシーケンスを作れます（実行中は「止める」）。`Ctrl+B` で閉じる／開く |
| 中央の上 | 準備の段の案内（1 材料 → 2 ビーム → 3 計算 → 4 シーケンス）、いまのバッチの模式図、いまの段の部品の一覧（部品棚）。押すと戻れます（順番は強制しません） |
| 中央 | いまの段の編集。主なボタンは下端の帯の右にあり、いま押すべきボタンだけが濃い色になります |
| 右 | 選んだものの値と文献の候補（右上のボタンか `Ctrl+I` で開閉） |
| 下端 | ステータスバー：いまの作業、見積もり → 待ち → 実行の進み、残り時間・終了予定、「中止」 |

言葉：**バッチ**＝材料 × ビーム × 計算の設定（＋並列数）。SRIM を 1 回まわす単位です。**シーケンス**＝バッチを順に並べたもの。**実行**＝バッチ 1 つ、またはシーケンスを「すべて実行」した 1 回（履歴の 1 行）。

## 使い方

### 準備 1 材料

![材料](docs/images/material.png)

- 「新しい材料」で作り、化学式（例 `Al2O3`）か「元素と比」で組成を入れます。「元素と比」は周期表で元素をまとめて選び、原子比・wt%・at%・vol% のどれかで入れます。wt% は原子量で原子比に直します。vol% は相（元素か化合物）ごとに入れ、純物質の密度（文献のおすすめ。無ければ入力）と式量で原子比に直し、層の密度は気孔のない混合則にします。保存するのはどれも原子比です。
- **材料ライブラリ**：右の欄の「ライブラリ」に、出典つきの既製の材料（酸化物・炭化物・鋼・W 合金・核融合材料など 86 件）があります。名前・化学式・元素記号で探し、「入れる」で選んでいる層にその組成・密度・E_d が出典ごと入ります。よく使う材料は「マイ材料に保存」しておくと、「マイ材料」から使えます。密度などに出典が無いものは「要入力」と出るので、手で入れてください。
- **値の候補**：密度・E_d・lattice・surface などの欄を押すと、右の欄が「値の候補」に替わり、その値の文献の候補が並びます（おすすめ度 S〜F・出典・引用数）。押すと入ります（`Ctrl+Z` で戻せます）。「同じ組成で SRIM を使った論文」から、論文の E_d と密度を一度に入れることもできます。
- 多層は「層を足す」で増やします。部品棚の 1 層の材料を、断面図の空の層へドラッグして入れることもできます。
- 下端の「次へ：ビーム」（`Ctrl+Enter`）で次へ。

### 準備 2 ビーム

- 名前の欄に `Si 3 MeV 2+` のように打つと、イオン・エネルギー・価数が入ります。イオン（「周期表」からも選べます）・エネルギー（eV／keV／MeV／GeV）・入射角・価数・質量（押すと右に文献の候補）は個別にも直せます。
- **イオン数**もここで決めます（次に作るバッチに入ります。3 計算でバッチごとに変えられます）。
- 「使うビーム」を押して選び（複数可）、「次へ：計算」（`Ctrl+Enter`）で、選んだ材料 × ビームの数だけバッチができます。
- **ディグレーダー**：名前の横のトグルを入れると、エネルギー減衰ホイール（穴・箔・遮蔽）をビームに付けられます。スロットか割合で自由に定義でき、笠田研 18 穴のプリセットもあります。計算は種類ごとに TRIM を走らせ、スロットの割合で重みをつけて合成します（下の「ディグレーダー」）。

### 準備 3 計算

![計算](docs/images/calc.png)

上から番号の順に決めます。いま決める段の番号が青くなります。

1. **① イオン数と計算モード**：イオン数と、K-P quick／Full cascade の切り替え（下の「計算モード」）。表面スパッタリングなどほかのモード・出力ファイル・シードは「詳しい設定」（`Ctrl+I`）から。
2. **② 並列数**：同時に走らせる TRIM の本数。既定は「**おまかせ（このPCのおすすめ）**」で、このPCで測った速さから、このバッチが一番早く終わる本数を選びます。スライダー・数の欄・`[` `]` キーで動かすと手動になり、その本数ちょうどで走ります。右（狭いときは下）の分割の絵が、本数に合わせて変わります。まだ速さを測っていないときは「③ の見積もりで決まります」と出ます。
3. **③ 見積もり**：「見積もる」（`Ctrl+E`）で少ないイオン数を短く走らせ、1 イオンあたりの秒・並列数ごとの速さ・イオンの止まる深さを測ります。進み具合は真ん中の窓に出て、そこで「中止」もできます（いちばん上の図）。終わると所要・終了予定と「④ 実行へ」が出ます。同じ条件の測定は保存され、次からは測り直しません。見積もりの飛跡の図で、イオンが標的を突き抜けていないかを確かめられます。
4. **④ 実行**：「実行（並列数 N）」（`Ctrl+Enter`）で、そのバッチだけを走らせます。見積もっていなければ先に見積もります。実行中は進み具合・残り時間・終了予定が出て、中止は画面のいちばん下の「中止」です。走らせたものは左の履歴に 1 行残ります。

何件かを順に流したいときは、下端の「シーケンスに足す」で 4 シーケンスへ並べます。終わったバッチでは「結果を見る」「複製して新しく作る」「照射時間を見積もる」（その結果の照射の計画へ）が出ます。

### 準備 4 シーケンス

![シーケンス](docs/images/sequence.png)

1. **① 並べる**：このタブのバッチを上から順に並べます。行の ↑↓・`Alt+↑`／`Alt+↓` で並べ替え、`Ctrl+G` でグループにまとめます。グループごとに「失敗しても続ける／失敗したら残りを止める」を選べます。
2. **② 見積もる**：未見積もりのバッチをまとめて見積もります（下端の「N 件を見積もる」）。
3. **③ すべて実行**：「N バッチをすべて実行」（`Ctrl+R`）で、上から 1 バッチずつ走らせます（バッチの中は並列数の分だけ同時）。合計・所要・開始・終了予定が出ます。別の実行が走っていれば、そのあとに並びます。

タブの名前は「名前を変える」（`F2`）で直せます。新しいシーケンスは上端のタブの ＋ か `Ctrl+N`（3 計算・分析・履歴にいるとき）。

### 分析

![分析](docs/images/analysis.png)

左上で「分析」に切り替え、左の履歴でバッチを押すと結果がタブで開きます。`Ctrl` か `Shift` を押しながら押すと、比べる結果に足して重ね描きします。既存の SRIM の出力フォルダ（`VACANCY.txt` と `RANGE.txt` のあるもの）も「フォルダから結果を読み込む」で読めます（履歴の「取り込んだ結果」に並びます）。

照射量 Φ [ions/cm²] を入れると、dpa と注入イオン濃度の図、深さの範囲ごとの平均、PIE の見込み、照射の計画が出ます（中身は下の「分析と照射実験の設計」）。中央の上の「書き出す」で、横のプルダウンで選んだ形式で書き出します。押すと保存の窓が開き、場所と名前を決められます（形式は下の表）。Φ が空でも書き出せます。右の欄の「複製して新しく作る」（`Ctrl+D`）で、同じ条件の新しいバッチを準備に作れます。

### キー

| キー | 動き |
|---|---|
| `Ctrl+K` | コマンドパレット（すべての操作を名前で探して実行） |
| `Ctrl+1` ／ `Ctrl+2` | 準備 ／ 分析 |
| `Alt+1` … `Alt+4` | 準備の段 1 材料 … 4 シーケンス |
| `Ctrl+Enter` | 次の段へ（材料 → ビーム → 計算）。3 計算では選んだバッチを実行 |
| `Ctrl+E` | 見積もる（3 計算は選んだバッチ、4 シーケンスは未実行のバッチ） |
| `Ctrl+R` | シーケンスをすべて実行 |
| `[` ／ `]` | 並列数を 1 減らす ／ 増やす（`Shift` で 4 ずつ。3 計算） |
| `Alt+↑` ／ `Alt+↓` | 選んだバッチを上 ／ 下へ（4 シーケンス） |
| `Ctrl+G` | 選んだバッチをグループにまとめる（4 シーケンス） |
| `Ctrl+N` | 新しい材料・ビーム・バッチ（いまの段のもの）。3 計算・分析・履歴では新しいシーケンス |
| `Ctrl+D` | 選んだものを複製（結果なら同じ条件の新しいバッチ） |
| `Ctrl+Tab` ／ `Ctrl+Shift+Tab` | 次 ／ 前のタブ |
| `Ctrl+W` | タブを閉じる |
| `Ctrl+,` | 設定 |
| `Ctrl+I` | 右の欄を開く ／ 閉じる |
| `Ctrl+B` | 左の履歴を閉じる ／ 開く |
| `Ctrl+F` | 部品棚の検索へ（分析では履歴の検索） |
| `F2` | 名前を変える |
| `Ctrl+Z` ／ `Ctrl+Y` | 元に戻す ／ やり直す |
| `Delete` | 削除（元に戻せます） |

- 見た目（システムに合わせる／明るい／暗い）・配色・動き（待ちの印などを動かす／減らす）は設定で変えられます。`Ctrl+K` →「テーマを切り替える」でも明暗が替わります。
- 画面を使わずにまとめて流すときは、`Ctrl+K` →「選んだ計算をバッチとして書き出す」で JSON にして `srim-studio run batch.json` を使います（`--estimate-only` で見積もりだけ）。今までの `TRIM.IN` は `Ctrl+K` →「TRIM.IN を読み込む」で取り込めます。

### 計算モード

TRIM.IN の 4 行目の番号（TRIM の見出しでは「1=No;2=Full;3=Sputt;4-5=Ions;6-7=Neutrons」）を、画面では名前で選びます。3 計算の ① には K-P quick と Full cascade だけが出て、ほかは「詳しい設定」から選びます。

| 番号 | 画面の名前 | 中身 |
|---|---|---|
| 1 | K-P quick（損傷を簡易計算・速い） | Kinchin-Pease の式で空孔数を見積もる。dpa の比較・照射量の設計に。分割して並列にできる |
| 2 | Full cascade（反跳原子まで全部追う・遅い） | 反跳原子の衝突を最後までたどる。空孔・置換の詳しい分布が要るとき。分割して並列にできる |
| 3 | 表面スパッタリング（単原子層ごとの衝突） | 表面の原子層ごとに衝突を記録する。スパッタ収率を見るとき |
| 4・5 | TRIM.DAT の入射条件を使う | イオンごとの入射条件のファイル TRIM.DAT が要る。このアプリは作れないので選べない |
| 6・7 | 中性子などによる反跳原子から始める | 反跳原子の入力ファイルが要る。同じく選べない（TRIM.IN を読み込んだ計算では番号のまま残る） |

### 結果フォルダの中身

`<出力先>/YYYYMMDD_<計算の名前>/`

| ファイル | 中身 |
|---|---|
| `merged/` | 合算した SRIM の出力（`VACANCY.txt`、`RANGE.txt`、`IONIZ.txt` など）。SRIM と同じ並びで、数値は `3.0993E-03` の普通の指数表記 |
| `chunks/c001/`… | 各 TRIM の出力と `TRIM.IN`（種つき。そのまま再現できます） |
| `profile.csv`・`profile.png` | 深さごとの空孔数とイオン分布 |
| `recipe.json` | 入力の全部・各チャンクのイオン数と種・版 |
| `methods.txt` | 論文の方法の節に貼る英文（計算が終わったときに書く） |
| `references.txt`・`references.bib` | SRIM と、使った値（E_d・密度・結合エネルギー）の出典の一覧（BibTeX つき）。分析の「引用文献を書き出す」で、範囲の決め方の根拠も入れて書き直せます |
| `ed_sources.txt` | 使った E_d と出典の一覧 |

#### 「書き出す」の形式（保存の窓で決めた名前を `<名前>` とする）

| 形式 | 書くファイル |
|---|---|
| Excel ＋ 画像（PNG）（既定） | `<名前>.xlsx` と、下の PNG の 2 枚 |
| Excel | `<名前>.xlsx`：①合算データ（SRIM の表を丸めずに）②dpa 計算（青い欄が入力。式が生きていて、目標 dpa から照射時間を逆算できる）③引用文献（論文用の英文と文献の一覧）④範囲と PIE（範囲ごとの平均・押し込み深さの上限・ピラー・照射の計画・きまり） |
| CSV（生データ） | merged の表ごとに `<名前>_VACANCY.csv`・`<名前>_RANGE.csv` など（1 行目は列の名前、2 行目は単位、値は丸めない） |
| PNG・JPEG・TIF | 論文用（3.5 in・9 pt）`<名前>_paper.*` とスライド用（6.4×4.8 in・20 pt）`<名前>_slide.*`、300 dpi・黒一色・題なし。図の説明は `<名前>_caption.txt`。Φ があれば dpa と注入イオン、無ければ空孔数とイオン分布 |

- 出力先の直下には、そのバッチの要約 `summary_YYYYMMDD_HHMM.csv` もできます。2 件以上を比べた図と表（「図と表を書き出す」）は、出力先の直下の `compare_YYYYMMDD_HHMM/` に書きます。
- ディグレーダー付きの結果は `combined/`（合成。分析の対象）・`type_*/`（種類ごと）・`degrader.json`・`degrader_summary.csv` に分かれます。

## 分析と照射実験の設計

- **dpa**（VACANCY.txt の空孔数から）

  dpa(z) = 空孔数 [vac/(Å·ion)] × 10⁸ [Å/cm] × Φ [ions/cm²] ÷ n_atoms [atoms/cm³]

  n_atoms は密度と組成から求めた原子数密度です。空孔数の列は計算の種類で違います。
  - K-P quick：「VACANCIES by IONS」と「VACANCIES by RECOILS」の和。
  - Full cascade：元素ごとの空孔の列（Si・O など）の和。2 列目の Knock-Ons（一次はじき出し原子の数）は含めません。

  分析の画面は開くたびに `merged/VACANCY.txt` から計算し直します。なお、2026-12-11 より前の開発版は Full cascade で Knock-Ons の列を足していたため、その版で書いた profile.csv・profile.png・要約の空孔数・dpa は約 45 % 小さいままです（K-P quick は影響なし）。
- **注入イオン濃度**

  c(z) [atoms/cm³] = RANGE のイオン分布 [(atoms/cm³)/(atoms/cm²)] × Φ、at.% = c ÷ n_atoms × 100（母材の原子に対する割合）
- **深さの範囲**：損傷層の全体・プラトー・ピーク・任意の範囲・押し込みの塑性域・マイクロピラーを図の下の帯で示し、範囲ごとの平均 dpa と平均濃度を出します。帯の端はドラッグで動かせます。プラトーとピークは自動で決め、手で直せます。● を付けた範囲が「平均 dpa」の代表です。
- **PIE（照射後試験）の見込み**：
  - ナノインデンテーション：損傷層の端を t として、押し込み深さの上限を図に 2 本の線で示します。実線は h ≦ t/5（塑性域を押し込み深さの 5 倍とする。Kiener 2012・Kareer 2018）、破線は厳しい側の h ≦ t/8.4（Geng 2024 の塑性域 R ＝ 3a をこちらで換算）。安全側の t/10（10 % 則）は値だけ出します。塑性域の平均 dpa も出します。
  - マイクロピラー：損傷層に収まる高さと、縦横比から決まる直径。
- **判断のきまりと「仮の既定値」**：損傷層の端の決め方、k、縦横比、プラトー・ピークの判定などは、分析の右の欄の「範囲の決め方のきまり」「ナノインデンテーション」「マイクロピラー」の節でその場で書き換えられ、出典を添えて表示します。文献に根拠が見つからず、道具の約束として置いた値には「仮の既定値」と出ます。研究室の決まりや文献の値があれば、値を直し、横の欄に出典を入れてください（出典を入れると「仮の既定値」の印は消えます。既定値と出典の一覧は `srim_studio/core/data/analysis_rules.json`）。
- **計算の流れ**：図の下の節で、ビーム電流 → 粒子フラックス → 照射量 Φ、空孔数 → dpa までを、値と単位つきの図で示します（「どう計算している？」からも開けます）。
- **照射実験の設計**：右の欄のいちばん上の「照射の計画」。既定は「目標 dpa から」で、目標の dpa と、それをどの深さの範囲の平均にするかを選びます（選んだ範囲は図に帯で出ます）。ほかに「Φ から」「時間から」も選べます。ビーム電流 I、価数 q（既定はビームの価数）、照射面積 A と目標から、必要な照射量 Φ、粒子フラックス φ = I／(q·e·A)、必要な照射時間、dpa 速度、ビームの出力密度 P = E·φ を出します。出力密度の目安との比べは既定ではしません（研究室の決まりがあれば、設定の「ビームの出力密度の目安」に入れたときだけ比べます）。ディグレーダー付きでは、ビームが試料に当たる時間の割合（笠田研のホイールなら 5/6）の分だけ時間を長くします。

## ディグレーダー

- 2 ビームのトグルで付け、使い回せる物として保存します。種類は**穴**（素通し）・**箔**（材料と厚さが必須）・**遮蔽**（ビームを止める物）。スロットの総数と並び（リングを押して置く）か、種類ごとの割合で定義します。
- 遮蔽でない種類ごとに TRIM のジョブを 1 本ずつ走らせ（箔は試料の前の層）、試料の部分だけを取り出して、深さを試料の表面からにそろえます。合成は遮蔽以外のスロットの割合で重みをつけた平均です。箔だけの小さなジョブで、透過・後方散乱の割合と抜けたあとの平均エネルギーも出します。
- ディグレーダー付きのバッチは見積もりをせず、3 計算の「ディグレーダーの計算を実行」で走らせます。分析では合成の結果を開くと、種類ごとの寄与（dpa・濃度）と損失・透過の表が出ます。
- 物理の約束と中身は `docs/design/degrader.md`。

## チュートリアルと認定バッジ

はじめての人向けに、本物の画面の上で SiC に Si を打つ計算を 1 本通すチュートリアルがあります（序章と 4 章・約 53 分。章ごとに中断・再開できます）。

- **受け方**：初回の起動で 1 回だけ「受ける／あとで／受けない」を聞きます（SRIM の取り込みの案内が先に出ているときは、そのあと）。あとからでも、右上の札（⚙ の左）・設定の「チュートリアルと認定」・`Ctrl+K`「チュートリアル」から始められます。受けなくても、計算と分析はすべて使えます。
- **中身**：序章で全景（材料 ＞ ビーム ＞ 計算 ＞ 分析）を見せ、章は実際の手順どおり：第 1 章 材料の設定（ライブラリ・密度とおすすめ度・厚さ・E_d・結合エネルギー）／第 2 章 ビームの設定（名前の欄・周期表・価数・ディグレーダー）／第 3 章 計算（計算モード・イオン数・見積もりで厚さを直す・このPCに合う並列数・本計算。SRIM が要る）／第 4 章 結果の分析（自分の結果と例題 A を重ねる・dpa・照射の計画・ナノインデンテーション・ディグレーダーの結果・引用文献）。
- **吹き出し**：見出しが「やること」、本文が「なぜ」、その下に □ のできたの条件。□ がすべて済むと〔次へ〕が押せます（勝手には進みません）。言葉は初めて出たところで説明し、引用は * の脚注（DOI は押すとブラウザで開く）。「もっと読む」に式。
- **確認問題**：13 問（章ごとに 2・2・3・6）。始める前に予告し、答えると選択肢は固まり、正解は緑、まちがいは赤、正しい選択肢は緑の枠で示します。まちがえた問は、組の最後に選択肢の順を入れ替えてもう一度。数値は 1・0.34・9.6e22・9.6×10^22・全角のどれでも入ります。第 4 章の答えは同梱の例題 A の値です。
- **例題**：本物の SRIM-2013 で一度だけ計算して同梱した結果（3 MeV Si → SiC 2 µm の K-P 10,000 個・Full cascade 1,000 個、He 3 MeV ＋ 笠田研 18 穴ホイール → F82H）。第 3 章の本計算はこのPCに合う並列数で分けて走らせるので、自分の結果は例題 A とほぼ同じ（統計のゆらぎの範囲）になり、第 4 章で重ねて確かめます。SRIM が無いときは第 1・2・4 章を受けられます（第 4 章は例題 A で）。
- **練習用の作業**：ツアーは `%LOCALAPPDATA%\SRIMStudio\tutorial\` の別の作業で行い、いまの作業（workspace.json）と結果のフォルダには触りません。右上の「練習を終える」で元の作業に戻ります。
- **バッジと認定**：章ごとに形の違うバッジ（結晶・イオン・分割・グラフ）が 1 つずつ。まわりの輪がその章の進みに合わせて満ちます。4 つそろうと「SRIM Studio 認定」で、修了証（PNG。名前・所属は任意）を書き出せます。「この段を代わりにやる」を使った段は、自分でやり直すまでバッジが付きません。
- **記録はこの PC の中だけ**：`%LOCALAPPDATA%\SRIMStudio\tutorial.json` に置き、外へは送りません。

設計と実装の違いは `docs/design/tutorial.md`。

## 待つ間の Tips

- 見積もりの窓と 3 計算の ④ 実行のあいだ、照射損傷の豆知識のカード（見出し・本文・出典）を 1 枚ずつ見せます。自動で次へ進み、ポインタを置くと止まります。
- 同梱のカードはありません（0 枚のあいだは何も出ません。上の図のカードは試験用の見本です）。設定の「Tips」に、決まった書式（「## 見出し」・本文・「出典: …」）の文を貼り付けて取り込みます。取り込んだカードはこの PC の中だけに置きます（`%LOCALAPPDATA%\SRIMStudio\tips.json`）。チュートリアルの練習中は、カードが無ければ同梱の 3 枚を出します。
- 書式は `docs/design/tips.md`。

## 並列計算の考え方と、論文での書き方

- 1 つの計算を k 個のチャンクに分け、それぞれ別の乱数の種（1〜99999、重複なし）で独立に TRIM を走らせます。
- 深さ分布（VACANCY・RANGE・IONIZ・PHONON・E2RECOIL・NOVAC など）は 1 イオンあたりの値なので、イオン数で重み付けして平均します。射影飛程と straggling は各チャンクの 1・2 次モーメントから合成します。COLLISON などのイベントファイルは、イオン番号をずらして連結します。
- 単独の 1 回と、同じイオン数を 16 分割した結果は、統計誤差の範囲で一致します（開発に使った PC での確認：SiO₂・10,000 イオンで総空孔数の差 0.07 %、各ビンすべて 3σ 以内）。
- **並列数**：TRIM はイオンごとに画面を描き直し、Windows のセッション全体で共有する画面のロックを取り合います。そのため、描画を止めないと、同時に走らせすぎると全体がかえって遅くなります（K-P quick は 2 本、Full cascade は 8 本前後が一番速い）。SRIM Studio は「見積もる」のときに本数を上げながら総スループットを測ります（描画を止めないときは 1, 2, 3, 4, 6, 8, 12, 16 本、止めるときは 1 本・物理コアの半分・物理コア数の 3 段）。「おまかせ」は、その測定から、このバッチ（イオン数・モード）の所要が一番短い本数を選びます。手動の本数はそのまま使います。設定の「並列数の上限」は、おまかせで選ぶ本数と見積もりで試す本数の上限です。

### 描画を止めて高速化（設定、既定はオン）

- **何をするか**：SRIM Studio が起動した TRIM.exe のメモリの中だけで、窓を描く 3 つの呼び出し（32 ビットの `win32u.dll` の `NtGdiRectangle`・`NtUserInvalidateRect`・`NtGdiPolyPatBlt`）の先頭 8 バイトを「何もせず成功を返す」に置き換えます。TRIM.exe・DLL などディスク上のファイルは一切変えません。書き換えはそのプロセスだけのもので、ほかのプロセスには影響しません。
- **安全のための確かめ**：書き換える前に、メモリの中身がディスクの `C:\Windows\SysWOW64\win32u.dll` と同じ形かを照らし合わせ、違えば書き換えません。さらに PC・TRIM.exe・win32u.dll の組ごとに初回だけ（約 10 秒）、同じ乱数の種の K-P を書き換えあり・なしで走らせ、7 つの出力（RANGE・VACANCY・IONIZ・PHONON・E2RECOIL・NOVAC・LATERAL）がバイト単位で一致するかを確かめます。一致しない・書き換えられないときは自動で使わず、通常の速さで計算します（1 行の知らせが出ます）。Windows の更新で win32u.dll が変わると確かめ直します。
- **速さ**（開発に使った PC、物理 16 コア、K-P・SiO₂・Si 3 MeV、2026-12-11 の 3 回の中央値）：止めないと何本並べても総スループットは 1 本（約 60〜70 イオン/秒）の 1.5 倍ほどで頭打ちです。止めると 1 本でも約 100 イオン/秒になり、16 本同時で、アプリを通した 1 回の実行（分割・起動・合算を含む）で 10,000 イオンが 13.2 秒（止めた 1 本の 7.4 倍）、40,000 イオンが 38.8 秒（9.9 倍）、Full cascade 800 イオンが 16.0 秒（11 倍）でした。TRIM.exe だけを並べた実験では 16 本で約 985 イオン/秒。コア数に比例するわけではなく、16 本で 1 本の 6〜9 倍ほどです（チャンクが小さいほど起動や合算の固定時間の割合が大きい）。
- **代わりに起きること**：TRIM の窓の進み具合の表示が更新されなくなります（窓は見えないところにあるので実害はありません。下の「裏で走らせる」）。他のプロセスのメモリを書き換える動作なので、ウイルス対策ソフトが反応する可能性があります（開発に使った PC の Microsoft Defender では検出なし）。
- **切るには**：設定の「描画を止めて高速化」をオフにします（コマンドラインでは `srim-studio run batch.json --draw` でその実行だけ切れます）。使ったかどうかと確認の結果は、結果フォルダの `recipe.json` の `no_draw` に残ります。計算の中身は同じなので `methods.txt` は変わりません。論文に書くなら「描画呼び出しを無効化して並列実行し、出力が無効化しない場合とバイト単位で一致することを確認した」と添えるのが安全です。

### 裏で走らせる（TRIM の窓を出さない）

- TRIM はすべて、SRIM Studio がアプリごとに 1 つ作る**見えないデスクトップ**（Windows の `CreateDesktop`）で起動します。TRIM の窓もタスクバーのボタンも出ず、作業の邪魔をしません。計算の中身は変わりません（同じ種で、通常の最小化の起動とバイト単位で一致することを確かめています）。
- TRIM がエラーのダイアログ（例：「Run-time error '62'」）を出すと誰も閉じられないので、SRIM Studio が 1 秒ごとに見張って文面を読み、その TRIM を止めて「TRIM がエラーを出しました：…」とチャンクの失敗として知らせます（入力が原因のことが多いので、種を変えた再実行はしません）。
- 見えないデスクトップを作れない環境では、今までどおり最小化した窓で走らせます。

### 論文での書き方

結果フォルダの `methods.txt` の 1 段落目に、たとえば次の英文が入ります（数字と出典は計算ごと）。

> 30000 ions were simulated as 4 independent SRIM-2013 runs with different random seeds, and the per-ion depth profiles were averaged with ion-number weights (SRIM Studio 0.1.0). Displacement energies of 37 eV (Si) and 50 eV (O) were taken from Konobeyev 2017 Table 4 for Si and Zinkle & Kinoshita 1997 Table 3 (Al2O3) for O.

密度や結合エネルギーを出典つきの候補から選んだときは、その出典も続けて入ります。2 段落目は、出典の一覧が `references.txt`（BibTeX は `references.bib`）にあるという 1 文です。分析の右の欄の「論文用の 1 文」から 1 段落目をコピーできます。

## はじき出しのしきいエネルギー E_d の選び方と出典

- 候補は、Konobeyev et al. (2017) Table 4（元素ごとの値、81 元素）、Zinkle & Kinoshita (1997) Table 3（化合物の中の各元素の値）、そのほかの文献値（計算・実験の論文）、同じ組成で SRIM を使った論文の値です。
- **既定は「元素の値を優先」**：各元素に元素の値を使います。元素の値が無いもの（O など）は、似た化合物の値（例：SiO₂ の O には Zinkle & Kinoshita の Al₂O₃ での値）を使い、理由を画面に出します。化合物の値も候補として並び、選べば置き換わります（`Ctrl+Z` で戻せます）。設定の「E_d の既定」で「その物質の値を優先」に切り替えられます。材料ライブラリの材料は、組成の合う SRIM 使用例があればその値を先に使います（`docs/material_library.md`）。
- 候補には、出典（著者・年・表）、決め方（実験値／計算／評価値）、おすすめ度、引用数を表示します。引用数はリリース時に OpenAlex から取った値をアプリに同梱しており（`srim_studio/core/ed/data/citations.json`、札にホバーすると「OpenAlex, YYYY-MM-DD 時点」と出ます）、ネットワークなしで出ます。新しい値がほしいときだけ `Ctrl+K` →「E_d の引用数を更新」を使うと、OpenAlex に DOI だけを送って取り直し、同梱より新しい値として使います（それ以外の外部通信はありません）。
- 手入力した値は methods.txt で「set by the user」と書かれます。論文に使うときは出典を確かめてください。

## よくあるエラー

| 表示・症状 | 原因と対処 |
|---|---|
| `pipx install` で「git が見つからない」 | Git for Windows を入れて、PowerShell を開き直してください。 |
| 「作業フォルダのパスに、この PC の文字コード（ANSI）で表せない文字が含まれています」 | TRIM（VB5）は ANSI のパスしか扱えません。作業フォルダを、その文字を含まない場所にしてください。日本語版 Windows なら日本語のフォルダ名は使えます。SRIM の場所と出力先には制限はありません。 |
| 「作業フォルダが OneDrive の中にあります」 | 同期で TRIM が止まることがあります。OneDrive の外（既定の `%LOCALAPPDATA%\SRIMStudio\work` など）にしてください。SRIM 本体は OneDrive の中にあってもかまいません。 |
| 「SRIM-2013 の配布物一式（SRIM-Setup フォルダ）が見つかりません」 | SRIM を `SRIM-Setup` フォルダごと展開し直してください。`MSVBvm50.exe` と 5 つの `.ocx` が要ります。 |
| 「SRIM-Setup の MSVBvm50.exe に有効な Microsoft の署名がないため使用しません」 | 配布物が壊れているか、別物に差し替わっています。SRIM の公式サイトから入手し直してください。 |
| 実行すると遅い・同時に走らせても速くならない | 上の「並列数」のとおり、TRIM の性質です。並列数は「おまかせ」にしておくのが安全です。手動で物理コア数より大きくしても速くなりません。 |
| 「TRIM がエラーを出しました：…」 | TRIM が見えないところでエラーのダイアログを出したので止めました。文面（VB の Run-time error など）を手がかりに、入力（層の厚さ・元素・エネルギー）を見直してください。 |
| 「この形式は取り込めません」 | SRIM の取り込みで、フォルダでも `.zip` でもないもの（自己解凍の `.exe` など）を選びました。一度展開して、`TRIM.exe` のあるフォルダを選んでください。 |
| アプリを強制終了した | 起動した TRIM.exe はアプリと一緒に止まります（Windows のジョブオブジェクト）。途中まで終わったチャンクは `chunks/` に残ります。 |

## ライセンス

- SRIM Studio は MIT ライセンスです（`LICENSE`、Copyright (c) 2026 Taichi Miyagishi）。
- SRIM 本体（TRIM.exe・Data）と Microsoft のランタイムは同梱しません。SRIM の利用条件は SRIM の配布元の案内に従ってください。
- 同梱のフォント（IBM Plex、SIL OFL 1.1）と、使っているライブラリ（PySide6 は LGPL-3.0 ほか）のライセンスは `NOTICE` にまとめています。

## 開発

```powershell
python -m venv .venv
.venv\Scripts\pip install -e .[dev]
.venv\Scripts\python -m pytest -m "not srim"          # TRIM を使わないテスト
$env:SRIM_STUDIO_SRIM_DIR = "<SRIM のフォルダ>"
.venv\Scripts\python -m pytest -m srim                # 本物の TRIM.exe を少数イオンで走らせるテスト
```

画面の写真は `scripts\screenshot_*.py` で撮り直せます。README の図は `docs/images/` にあります。

### リリース手順

1. 同梱の引用数を取り直す：`.venv\Scripts\python scripts\update_citation_counts.py`（DOI のある文献だけを対象に、OpenAlex へ DOI だけを送ります。取れなかった DOI は前回の値を残して一覧に出ます）。`srim_studio/core/ed/data/citations.json` の差分を確かめてコミットする。
2. `.venv\Scripts\python -m pytest -m "not srim"` と、SRIM のある PC で `-m srim` を通す。
3. 画面が変わったときは `scripts\screenshot_*.py` で撮り直し、README の図（`docs/images/`）も差し替える。

受け入れ確認（単独と 16 分割の一致、並列の速さ、既存の結果との比較、見積もりの精度）は `scripts/acceptance.py` で測ります。

---

## English summary

**SRIM Studio** (`srim-studio`) is an unofficial front end for SRIM-2013; it is not affiliated with or endorsed by SRIM or J. F. Ziegler, and SRIM itself is not bundled. It is a Windows desktop tool (Python 3.11+, PySide6/Qt Quick, Japanese UI) that runs SRIM-2013's TRIM.exe as several independent runs with different random seeds, merges the outputs into SRIM-formatted files (ion-number-weighted depth profiles, pooled range moments, concatenated event files), and analyses dpa and implanted-ion concentration depth profiles for ion-irradiation experiments, including post-irradiation-testing estimates (nanoindentation depth limits t/5 and t/8.4, micropillars) and beam-time planning. It writes a ready-to-paste methods sentence (`methods.txt`) and a reference list (`references.txt`/`.bib`) with the sources of the displacement energies and other input values. The Analysis view has one Export button with a format menu (Excel + PNG by default; Excel, CSV raw data, PNG, JPEG or TIF) and a save dialog: the workbook holds the merged SRIM tables, a live dpa calculator whose formulas recompute when you change the beam current, fluence, time or averaging range, the reference list, and the region/PIE summary; the figures come in publication and slide sizes (black only, 300 dpi, no titles). Exporting works before a fluence is set. A bundled material library, energy-degrader wheels and a hands-on tutorial with badges are included.

The UI has two modes: Setup (1 material → 2 beam → 3 calculation → 4 sequence) and Analysis, with the run history on the left. The parallel count per batch is either automatic (the count with the shortest predicted time on this PC, from throughput measured during the estimate step) or manual (exactly that count).

dpa uses the vacancy profile in VACANCY.txt: for Kinchin–Pease quick, vacancies by ions plus vacancies by recoils; for full cascade, the sum of the per-element vacancy columns (the Knock-Ons column is excluded).

By default ("stop drawing", can be turned off in Settings or with `run --draw`), SRIM Studio patches, in the memory of the TRIM.exe processes it launches only, three 32-bit `win32u.dll` drawing stubs to return without drawing. Nothing on disk is modified, and on first use per PC/TRIM.exe/win32u.dll a same-seed run with and without the patch must give byte-identical outputs, otherwise the feature switches itself off. On the 16-core development PC, an app run with 16 concurrent chunks took 13.2 s for 10,000 K-P ions (7.4x a single patched run). All TRIM processes run on a private, invisible desktop, so no TRIM window appears. Antivirus software may treat the cross-process memory writes as suspicious.

Requirements: Windows 10/11, Python 3.11+, Git for Windows, and SRIM-2013 unpacked together with its `SRIM-Setup` folder (no administrator installation needed). Install with `pipx install git+https://github.com/taichi-miya/srim-studio`, update with `pipx upgrade srim-studio`, and start with `srim-studio`. Settings → "SRIM を取り込む" copies an existing SRIM folder or SRIM .zip into `%LOCALAPPDATA%\SRIMStudio\SRIM-2013`. SRIM itself is not redistributed. SRIM Studio is released under the MIT license.
