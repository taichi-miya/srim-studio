# TRIM.exe の実挙動メモ

## 2026-12-10 初回の実機起動（Task 5）: 起動不能

- `TRIM.exe` を worker コピーから `cwd=worker_dir`・最小化で起動すると、約 1.1 秒で終了コード
  `0xC0000135`（STATUS_DLL_NOT_FOUND）。窓・ダイアログは出ず、`SRIM Outputs/` は空のまま。
- 原因: `scripts/pe_imports.py` で import 表を調べると TRIM.exe は `MSVBVM50.DLL`（VB5 ランタイム）だけに
  依存しており、この PC の `System32` / `SysWOW64` に無い（`MSVBVM60.DLL` は SysWOW64 にある）。
- システム変更（DLL の導入・登録）は行っていない。この PC で TRIM.exe を動かすには本人による
  VB5 ランタイムの導入が必要。
- 未検証: TRIMAUTO=1 での無人実行・出力先・所要時間（起動できていないため）。

### 調べ方と対処
- 調べ方: `scripts/pe_imports.py TRIM.exe`（PE の import 表を読み、System32/SysWOW64 に存在するか確認）。
  出力は `MSVBVM50.DLL MISSING` のみ。
- 対処: SRIM 付属の `SRIM-Setup/_SRIM-Setup (Right-Click).bat` を右クリック→管理者として実行
  （MSVBvm50.exe の実行、OCX 5 個の SysWOW64 登録、Linedraw.ttf の導入）。本人が行う。
- `check_srim_dir` が MSVBVM50.DLL の有無を検査し、無ければ上記手順を日本語で案内する
  （検査対象フォルダは `sys_dirs` 引数で差し替え可能）。

## 解決: 管理者権限なしで TRIM を単体起動する（Task 5 後半）

SRIM-Setup の .bat（管理者で VB5 ランタイム導入・OCX 登録）を使わず、ワーカーに必要物を同居させる。
システムの変更・レジストリ書き込みは一切ない。

1. **VB5 ランタイム**: `SRIM-Setup/MSVBvm50.exe` は Microsoft 署名の CAB 自己解凍。署名（Authenticode
   Valid かつ署名者 `O=Microsoft Corporation`）を PowerShell で検証してから、"MSCF" ヘッダ以降（+8 が
   cbCabinet）を CAB として切り出し、`System32\expand.exe -F:MSVBVM50.DLL` で DLL だけ取り出す。
   `<work_dir>/_runtime/` にキャッシュし SHA-256 を記録。**他のファイル（OLEAUT32.DLL など）は
   システムの新しい DLL を上書きしてしまうので絶対に置かない。** これで 0xC0000135 を抜ける。
2. **OCX**: 次に VB エラー 339（comdlg32.ocx / MSFLXGRD.ocx が正しく登録されていない）。
   OCX 5 個（`SRIM-Setup/` の ComDlg32, ComCtl32, MSFlxGrd, TabCtl32, RichTx32）を大文字名でワーカーに
   コピーし、`TRIM.exe.manifest`（登録不要 COM。`srim_studio/core/data/` に同梱）を TRIM.exe の隣に置く。
   Windows は exe ごとに有効化コンテキストをキャッシュするため、マニフェストは**そのフォルダでの
   初回起動前**に必要。後から置いた場合は TRIM.exe の更新日時を触って更新させる（`prepare_worker` がやる）。
3. **出力先**: TRIM は結果（TDATA, RANGE, VACANCY, IONIZ, PHONON, E2RECOIL, NOVAC, LATERAL の .txt）を
   `SRIM Outputs/` ではなく**ワーカー直下**に書く。`TrimRun.start` は起動前にこれらを消し、`collect` は直下から移す。
4. **実測**: 20 イオン K-P SiO2 は終了コード 0・約 1.4 秒（テスト全体。コールドなワーカー）、
   `Total Ions calculated =20.00`、E_d 行 ` 37.0 50.0`。`kill`（taskkill /F /T）後に TRIM.exe は残らない。
5. ワーカー再利用時は TRIM.exe・MSVBVM50.DLL・OCX・マニフェストを SHA-256 で元と照合し、違えば再コピー。
6. 作業フォルダ（既定）は `%LOCALAPPDATA%\SRIMStudio\work`。日本語を含むときは 8.3 短縮名
   （`GetShortPathNameW`）を使い、それでも ASCII にならなければ設定で選んでもらう（共有の `C:\SRIMStudio`
   は他ユーザーによる DLL 差し込みの恐れがあるので使わない）。

## レビュー対応（fix 1）

- **日本語パスの実機確認**: `scripts/probe_jp_path.py` で `...\日本語テスト\w01` のワーカーから 20 イオンを実行 →
  終了コード 0・約 1.1 秒・出力あり。システムの ANSI コードページは CP932。TRIM（VB5）は ANSI API を使うので、
  ANSI で表せるパスなら動く。よって作業フォルダの条件は「ASCII」ではなく「ANSI で表せる」
  （`is_ansi_path`）。既定は `%LOCALAPPDATA%\SRIMStudio\work`、表せなければ 8.3 短縮名、それも駄目なら
  `WorkDirError`。日本語 Windows の 8.3 短縮名は漢字を残すので、短縮名は ASCII 化の手段にならない。
- **出力先の補足**: ディスクオプション（`disk` を 1 にしたとき）の COLLISON.txt / BACKSCAT.txt / RANGE_3D.txt /
  TRANSMIT.txt / TRIMOUT.txt は `SRIM Outputs/` に出る。`collect` は直下の 8 種と `SRIM Outputs/*.txt` の両方を移す。
- **外部コマンド**は PATH 任せにせず `%SystemRoot%\System32` 配下の絶対パスで起動（powershell, taskkill, expand）。
- `ensure_runtime` はロック＋一時フォルダ＋`os.replace`、`.sha256` は最後に書く（並列の初回準備に耐える）。

## 試し撃ち（Task 12b）の出力形式（実機・Windows 日本語・CP932）

3 MeV Si → SiO2 3 µm（2.65 g/cm3）、30 イオン、K-P（calc=1）、`disk=(1,0,0,0,1,0)`、種 5。約 1.2 秒。
薄い標的の比較は同条件で 0.5 µm（全 30 イオンが突き抜け）。どちらも終了コード 0。
`tests/fixtures/preview/` の `RANGE_3D.txt`・`COLLISON.txt`・`TDATA.txt` は 3 µm の実出力、`*_thin.txt` は 0.5 µm の実出力
（COLLISON は 3 イオン分・各 4 行に切り詰め。数値は本物のまま）。

- 置き場：`RANGE_3D.txt`・`COLLISON.txt` は `SRIM Outputs/`、`TDATA.txt` はワーカー直下。`TrimRun.collect` が両方を集める。
- **`RANGE_3D.txt`**：見出し 15 行ほど（`Ion = ...`、`Energy`、層の情報、`IIII...` の行）、列見出し 2 行、`-------` の行、
  あとは `0000001   2.1906E+04 -1.9726E+03 -4.7749E+02`（イオン番号 7 桁・深さ X・横 Y・横 Z、単位は **Å**、空白区切り）。
  標的の中で止まったイオンだけが載る。0.5 µm で全部突き抜けたときは見出しだけで 0 行。
  突き抜け・後方散乱の数は `TDATA.txt` の `Total Backscattered Ions=  0` / `Total Transmitted Ions  =  30`。
- **`COLLISON.txt`**：見出し 約 30 行のあと、イオンごとに 衝突の行 → `====` → `- For Ion 0000001: ...` の集計 7 行 → `====` →
  列見出し 2 行 → `----` → 次のイオンの行。**区切りは罫線文字 ³（0xB3）のはずだが、日本語 Windows（CP932）では
  ASCII の `3`（0x33）で書かれる**（最適近似変換）。バイトを全部見ても 0x80 以上は無い。
  よって区切り文字では切らず、**固定幅（1 行 102 文字）で切る**。区切りの位置：0, 6, 16, 27, 38, 49, 57, 62, 73, 87, 94, 101。
  欄：イオン番号 `[1:6]`（5 桁）、エネルギー keV `[7:16]`、深さ Å `[17:27]`、横 Y Å `[28:38]`、横 Z Å `[39:49]`、
  Se、原子（`Si`/`O`）、反跳エネルギー eV …。数値は `72040.E-02`（= 720.40）のように Python の `float()` でそのまま読める。
  1 行目の例：`300001328.22E+02372040.E-023-1862.E-033 2004.E-03...`。
  衝突の行は「変位を起こしたイオンの衝突」だけ（K-P では 1 イオンあたり数百行）。深さの最後の行は RANGE_3D の位置とほぼ一致。
  ディスク出力は 30 イオンで約 0.75 MB。

## イベントファイルと Full cascade の書式（Task 23、実機・CP932）

条件：3 MeV Si → SiO2 3 µm・Full cascade・2000 イオン・8 分割、disk=(0,1,1,0,1,0)（BACKSCAT・TRANSMIT・COLLISON＝イオンのみ）。
データ行のある BACKSCAT/TRANSMIT は He 20 keV → SiO2 0.1〜0.15 µm・K-P で取った。切り出しは `tests/fixtures/events/`。

- **TRANSMIT.txt・BACKSCAT.txt・TRIMOUT.txt**（`SRIM Outputs/`）：見出し 12 行（`====` の行、列の説明、`TRIM Calc.=` の行、
  列見出し 2 行）のあと `T    2  2 .9820823E+04   1000494E-03 ...`。1 文字目が S/B/T、イオン番号は 2〜6 文字目に右詰め。
  TRIMOUT は T・B・S をまとめたもの（TRANSMIT か BACKSCAT をオンにすると出る）。**出ていくイオンが無いチャンクは見出しだけ**
  （3 µm の標的では 8 チャンクとも見出しだけ）。見出しはチャンク間で同じ（種は入らない）。
- **COLLISON.txt**（Full cascade でも K-P と同じ並び）：見出し 28 行 → イオンごとに 衝突の行（`300001329.60E+02...`、
  区切りの ³ は "3"、イオン番号は 2〜6 文字目の 5 桁ゼロ詰め）→ `====` → `- For Ion 0000001:` の集計 7 行（7 桁ゼロ詰め）→ `====` →
  列見出し 2 行 → `----`。ファイルの最後は列見出しで終わる。見出しの部分は改行が LF、本文は CRLF の混在。
  Full cascade・イオンのみで 250 イオンあたり約 6.5 MB。集計の「For All Ions to date」はチャンク内の累計なので、合算後もチャンクごとの値のまま。
- 合算（`merge_events`）：見出しは 1 回だけ、各チャンクの見出しより後ろをつなぎ、上の 3 種類のイオン番号の欄をずらす。
  見出しだけのチャンクは、データのあるチャンクの見出しと同じことを確かめて飛ばす（違えばそのチャンクを名指しで失敗）。
- **Full cascade の VACANCY.txt**：`!!!! NOTE : 2nd Column below is number of Primary Knock-Ons !!!!` の注記があり、列は
  深さ・Knock-Ons（PKO の数）・元素ごとの空孔（Si、O…）。空孔の合計は 3 列目以降の和（見出しの Total Target Vacancies と一致）。
  K-P は 深さ・イオンによる空孔・反跳による空孔。元素が 1 つの標的では列の数が同じなので、注記の "Knock-Ons" で見分ける。
- **ほとんどのイオンが突き抜ける薄い標的**（He 20 keV → SiO2 0.1 µm、100 イオン/チャンクで止まったのが 3 個）：
  RANGE.txt の見出しの統計の節（`====`、`Transmitted Ions =…; Backscattered Ions =…` の 3 行、Skewne-・Kurtosis・説明の 3 行、`====`
  の 8 行）が**チャンクによって丸ごと無い**。また `Total Ions calculated =99.58` のように端数が出る（TDATA は 100）。
  今の合算は行数の違いで「行数がチャンク間で違います」と失敗する（黙って平均はしない）。止まるイオンが数個しかない条件なので後回し（P2）。
- 題名・層の名前の長さ：200 文字でも TRIM は正常に終わり、出力の見出しにそのまま出る（`ascii_name` に上限は入れない）。
- **残りのディスク出力**（Ar 5 keV → SiO2 0.2 µm・Full cascade・2 × 20 イオン、disk=(1,0,0,1,2,1)）：
  - `RANGE_3D.txt`：`0000001   1.0469E+02 ...`（7 桁ゼロ詰め）。**以前は表として行ごとに平均されていた**（黙って壊れる）→ イベントファイルとして連結する。
  - `EXYZ.txt`：1 行目が `Calc. Date= 2026-12-11, Time= 06:50:54`、データは `0000001 4.9555E+00 ...`（7 桁ゼロ詰め、1 イオンに多数行）。
  - `SPUTTER.txt`：見出しに `Calculation Date= …, Time= …`、データは `S    4 14 ...`。日時はチャンクごとに違ってよい（見出しの比較から外す）。
  - `COLLISON.txt`（イオン＋反跳）：衝突の行の後ろに ` <== Start of New Cascade`、カスケードごとに `  Recoil Atom … Ion Numb 00001=`
    （行の途中にイオン番号）、`U 00001   14 …`（反跳の通し番号でイオン番号ではない。ずらさない）、`3      Summary of Above Cascade ==> …`
    （先頭の "3" は区切りの ³。番号ではない）。合算ではファイルごとに番号の欄を決めて、この 3 種類を取り違えないようにした。

## 描画の停止（Task 6c、R30。実験は 01_設計/2026-12-11_描画停止の実験.md）

並列が伸びない原因は、TRIM（MSVBVM50）がイオンごとに窓を描き、その描画の呼び出しがセッション共有の win32k のロックで
直列になること（01_設計/2026-12-11_並列化が遅い原因_調査.md）。SRIM Studio は既定で、自分が起動した TRIM のメモリの中だけで
描画の 3 つの入口を止める（`srim_studio/core/nodraw.py`、`TrimRun(no_draw=True)`）。

- **手順**：`Popen(creationflags=CREATE_SUSPENDED)` で起動 → EcoQoS の解除とジョブへの登録 → `NtResumeProcess` →
  `EnumProcessModulesEx(LIST_MODULES_32BIT)` で 32 ビットの `win32u.dll` を待つ（上限 5 秒。実測 数 ms、TRIM のコードが走る前の
  DLL 読み込み段階）→ `NtSuspendProcess` → 3 つの関数の 16 バイトを読み、`C:\Windows\SysWOW64\win32u.dll`（export 表から位置を引く）
  と照らし合わせる（+6〜+9 の edx の番地は読み込み時に書き換わるので除く）→ **3 つとも合えば**先頭 8 バイトを
  `B8 01 00 00 00 C2 NN 00`（`mov eax,1 ; ret NN`、NN は各関数の元の `ret` から写す）に書く（`VirtualProtectEx` →
  `WriteProcessMemory` → 保護を戻す → `FlushInstructionCache` → 読み直し）→ `NtResumeProcess`。
- **関数の形**（この PC、Windows Insider 26300）：`B8 id id id id / BA addr / FF D2 / C2 NN 00 / 90`。
  NtGdiRectangle `ret 0x14`、NtUserInvalidateRect `ret 0x0C`、NtGdiPolyPatBlt `ret 0x14`。3 つとも「成功なら 0 以外」を返す関数。
  ポインタでデータを返す関数（`NtUserPeekMessage` など）は止めない。
- **失敗したとき**：ディスクの形が違う・読めない → 書き換えずに普通に起動。照らし合わせが合わない・権限がない・時間切れ → 書き換えずに
  そのまま走らせる。書いた途中で失敗 → 書いた分を元に戻す。元に戻せない・再開できない → TRIM を止めて書き換えなしで起動し直す。
  どの場合も `TrimRun.no_draw_applied=False` と `no_draw_reason` が残り、チャンクごとに `recipe.json` に入る。
- **自己確認**：PC 名・TRIM.exe の SHA-256・win32u.dll の SHA-256 の組ごとに初回だけ、SiO₂ K-P 200 イオン・種 4242 を書き換えなし→
  ありで 1 本ずつ走らせ、7 つの出力（RANGE・VACANCY・IONIZ・PHONON・E2RECOIL・NOVAC・LATERAL）をバイト単位で比べる。判定は
  `%LOCALAPPDATA%\SRIMStudio\nodraw_check.json`。一致しない・書き換えられない → 判定を「不可」で保存し、その組では使わない
  （設定を一度オフ→オンにすると確かめ直す）。書き換えなしの側が失敗したときは判定を保存しない（次回また確かめる）。
- **速さの保存**：描画を止めたときの試走・試し撃ちは `speeds_nodraw.json`、止めないときは `speeds.json`（混ぜない）。
  止めたときの同時本数の試し撃ちは 1・物理コアの半分・物理コア数（設定の上限で頭打ち）の 3 段。
- **実測**（Task 6c のテスト、K-P SiO₂ 1000 イオン/本）：1 本 114 イオン/秒、8 本同時 743 イオン/秒（6.5 倍）。実験では 16 本 985 イオン/秒。
  止めないときは本数によらず 40〜70 イオン/秒。出力は種 11・303 で書き換えあり・なしがバイト単位で一致（実験では種 38 個・K-P と Full cascade で一致）。
- **見た目**：TRIM の窓の四角形・塗りつぶし・再描画の依頼が出ないので、進み具合の表示は更新されない（最小化して使うので実害は小さい）。
- Microsoft Defender の反応はこの PC では無し（`Get-MpThreatDetection` 0 件）。別の監視ソフトでは止められうる。その場合も書き換えなしで続く。
