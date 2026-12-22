# 後回しにした軽微な指摘（minor (deferred)）の処理表

元は開発台帳 `.superpowers/sdd/2026-12-10-srim-studio-p1/progress.md`（非公開）の「minor (deferred)」。2026-12-11、branch `cleanup` で整理した。
同時に `ia-v2`（画面の作り直し）と `degrader` が動いているので、**QML と Theme には触れていない**。

状態の意味：

- **修正（今回）**：branch `cleanup` で直し、テストを足した。
- **修正済み（以前）**：あとの Task・修正の波ですでに直っていた（根拠を書いた）。
- **QML 待ち**：画面（QML）の変更が要る。`ia-v2` が入ってから。
- **今回は見送り**：Python だが今回は手を付けていない。理由を書いた（直さないと決めたわけではない）。
- **直さない**：理由があって直さない。

## 今回直したもの

| Task | 指摘 | 状態 | 内容・根拠 |
|---|---|---|---|
| 16 | 試走の開始前に中止すると失われる（cancel-before-begin） | 修正済み（以前） | `Runner.cancel` が始まる前の中止を `_pending_cancel` に覚え、次の `_begin` で使う（2540da8）。RunCtl は毎回新しい Runner を作るので失われない。テスト `test_cancel_before_begin_*`・`test_cancel_before_estimate_begins_is_not_lost` |
| 16 | `_fail_run` が、もう終わっていた計算も失敗として数える | 修正（今回） | 読めなくなる前の状態で数える（`_finish` と同じ）。`test_status_failure_counts_jobs_already_done` |
| 16 | `shutdown()` の `_apply(r.status())` が try の外 | 修正（今回） | `status()` が失敗しても計算は中止で確定し、状態は必ず idle に戻る。`test_shutdown_settles_states_even_if_status_raises` |
| 6b | 実行のスレッド・作業フォルダが `min(workers, チャンク数)` 個できる（走るのは best_conc 本まで） | 修正（今回） | ジョブの conc の最大までにした（門で総数はそれを超えない）。`test_pool_threads_capped_at_largest_job_conc` |
| 12b | `test_unreadable_tdata_falls_back` が空振り（TDATA がフォルダなので新しい try/except を通らない） | 修正（今回） | TDATA をファイルにして `_read` だけ失敗させる。except を消すと赤になるのを確認 |
| 12b | `_preview` のフォルダ名に予約名（CON・NUL・COM1…）が使われうる | 修正（今回） | 予約名なら先頭に `_`＋ハッシュ。`test_safe_name_avoids_windows_reserved_names` |
| 12b | 大文字小文字だけ違う id がフォルダ名で衝突しうる | 直さない | アプリの id は `new_id`（`<接頭辞>-<小文字の 16 進>`）で作るので、アプリからは起きない。CLI で id を手書きした場合だけの話 |
| 17 | ピラーの数値が clamp していない t·hf から出る（範囲は clamp 済み） | 修正（今回） | `pillar()` の高さをプロファイルの深さまでにし、直径・比もそこから。`test_pillar_height_clamped_to_profile_like_its_region` |
| 17 | `load_rules` を呼ぶたびにファイルを読む | 修正（今回） | パスと更新時刻ごとに覚え、毎回新しい dict で返す（Rule は不変）。`test_load_rules_cached_but_returns_fresh_dict` |
| 22 | きまりの値を変えると、入れていた出典が黙って外れる | 修正（今回） | バックエンドで「出典「…」を外しました」と知らせる（画面はそのまま）。出典を自分で消したとき・既定の出典では知らせない。`test_changing_rule_value_warns_when_typed_source_is_dropped` |
| 4（優先） | 規則 7：ターゲット・ビームの違うチャンクが黙って合算される | 修正（今回・main） | 合算の前に 2 つ比べ、違えば項目を名指しして MergeError（スケジューラはジョブの失敗にし、merged/ も merged.tmp も残さない）。(1) 各出力の見出しのうちイオン・エネルギー・TRIM Calc. の行・計算モード・TARGET MATERIAL（層の名前・厚さ・密度・元素ごとの組成）。合計値などチャンクごとに違ってよい行は比べない。行数・列数の確認より先。(2) チャンクの TRIM.IN（全チャンクにあるとき）を、イオン数と乱数の種の欄以外すべて。見出しでは丸めで見えない差（組成 0.3333→0.334 など）もここで止まる。見出しの Total Target Vacancies などは以前からイオン数の重み付き平均（`test_vacancies_weighted_fixed_one_decimal`）。`test_merge_file_refuses_different_target_or_beam`・`test_merge_job_refuses_different_trim_in`・`test_merge_of_chunks_with_different_target_fails_job_without_merged_dir`、実機 `test_real_full_cascade_chunks_pass_the_same_target_check` |
| 6（優先） | 合算に失敗すると半端な `merged/` が残る | 修正（今回） | `merged.tmp` に全部書いてから移す。失敗時は何も残さない。`test_merge_job_failure_leaves_no_partial_dest` |
| 6（優先） | kill のループに 1 本ずつの try が無い | 修正済み（以前） | `_kill_all` が 1 本ずつ例外を捕まえる |
| 6 | 速さのファイルが後から保存した Runner で上書きされる（last-writer-wins） | 修正（今回） | 保存の前にファイルを読み、他のキーは残す。`test_save_speeds_keeps_other_runners_keys` |
| 14 | `save()` で `os.replace` が失敗すると `.tmp` が残る | 修正（今回） | `.tmp` を消してから例外を上げる。`test_save_failure_leaves_no_tmp` |
| 13・7 | テストにこの PC の絶対パス（`test_ed.py`・実データ） | 修正済み（以前） | `SRIM_STUDIO_ED_CSV`・`SRIM_REAL_DIR`（`tests/conftest.py` の `real_srim_dir`）。今回 `tests/test_publication.py` で再発を止める |
| 13 | docs/superpowers と .superpowers にローカルパス・人名 | 修正（今回）／一覧化 | 計画書のパスを目印に置換。残りは `docs/publication_checklist.md` |

## 以前の Task で直っていたもの（確認したもの）

| Task | 指摘 | 状態 | 根拠 |
|---|---|---|---|
| 10 → 11 | 実行の前に `validate_batch` を呼ぶ | 修正済み（以前） | `app/runctl.py` が `validate_batch` を使う |
| 11 → 17 | きまりの値の検証（k・比・割る数 > 0、ビン数は奇数など） | 修正済み（以前） | `core/analysis.validate_rule`、`setRule` が呼ぶ |
| 15 → 16 | ビームのイオン記号を NFKC で正規化しない（全角「Ｈ」） | 修正済み（以前） | `backend.py` がイオン・化学式・元素記号を NFKC で正規化 |
| 5 | MSVBVM50.DLL が無いときの日本語の案内 | 修正済み（以前・方式変更） | 管理者インストールをやめ、SRIM-Setup の MSVBvm50.exe から DLL を取り出してワーカーに置く方式になった（`worker.ensure_runtime`、取り出せなければ日本語のエラー） |

## QML 待ち（`ia-v2` のあと）

2026-12-11 夜の最終確認で見直した（ia-v2 は main に入った）：

- 直した：CommandPalette の parts() を 1 行に 1 回だけ求める（Task 18）。3 計算の分割の図の要約の「同時 N 本」を「並列数」に。
- もう無い：「N コアで実行」・状態バーの「同時 上限 16 本」（IA v2 で「並列数」に置き換わった）。docs の ooui_objects.md・wireframes.md には「ia_v2.md に置き換わった」の注記を付けた。
- まだあった 3 件（260 ms のスクロールタイマー・「Si 3 MeV」の 1 行入力・元素表で E_d の出典が切れる）は、2026-12-12 に branch `ui-leftovers` で直した（下の「2026-12-12 に直したもの」）。
- 下の表の残りは、IA v2 で書き直された画面に当たるものが多く、1 件ずつは確かめていない。

| Task | 指摘 |
|---|---|
| 18 | CommandPalette の parts() が 1 行で 4 回評価される／字下げ／DepthPlot の古いコメント／Tab の確認が読むだけ／NumberField の Esc でナッジを戻せない |
| 19 | 「N コアで実行」の文言（docs の ooui_objects.md・wireframes.md も R26 に合わせる）／armed 行の文言の決め方／計算の行に分でなく状態 |
| 19 → 20 | 状態バー「同時 上限 16 本」→「上限 16 本」／MixedText が Co2・Sn2 のような語を下付きにしうる／ホバーで省略がぶれる |
| 20 | ~~元素表で E_d の出典が切れる~~（修正 12-12）／~~「Si 3 MeV」の 1 行入力~~（修正 12-12）／Section のアニメ中に候補ボタンが動く |
| 21 | 長いページ／実 UI テストが Backend 経由で計算を作る／1 コミットにプレビューと計算画面が混在（記録のみ） |
| 22 | ~~260 ms のスクロールタイマー~~（修正 12-12）／QML の直書きの px（Theme トークン化）／compare.sub の maxWidth／凡例テストの目盛り文字列比較／NumParts の字下げ／「E_d」の下付きが知らせで消える／却下された入力を同じ値で打ち直してもヒントが残る |
| 6b | 「N コアで実行」の文言（Task 21 へ） |

### 2026-12-12 に直したもの（branch `ui-leftovers`、reel の見た目の main 67c431a から）

| Task | 指摘 | 状態 | 内容・根拠 |
|---|---|---|---|
| 20 | 「Si 3 MeV」の 1 行入力が無い | 修正（12-12） | ビームの画面の見出しの右に 1 行の欄（`beam.quick`）。「Si 3 MeV」「He+ 1.5MeV」「Fe 6.4 MeV 3+」「Au 10 MeV 45°」を読み、イオン・エネルギー（keV）・書いてあれば価数・入射角を Enter で 1 回の元に戻す単位として入れる。質量はイオンが替わったとき（または「28Si」と質量数を書いたとき）だけ既定（最多同位体）に戻す（イオンの欄と同じ。同じイオンなら出典つきの質量も残す）。価数は書いてなければ同じイオンのときだけ残す。打つたびに欄の直下へプレビュー（読めないときは日本語の一言を赤で。何も変えない。右の欄を横に開いた 1440 でも省略されない長さ）。単位は eV・keV・MeV・GeV（大文字小文字は問わない・Decimal で換算）、全角・上付き（Fe³⁺・⁴He）・º˚゜、日本語の元素名（ケイ素・珪素・シリコン・金・白金…全 118 元素）、陽子・α。単位のない数・2 つ目の値・MeV/u・負の価数・既定でない質量数（²⁹Si）・小文字の「p」（陽子かリンか）は推測せず止める。見出しの行の中なので下の欄は動かない。読み取りは Qt 非依存の `core/beamtext.py`。価数はビームの新しい欄 `charge`（任意・TRIM には渡さない。ビームの画面に「価数（任意）」の欄）。`tests/test_beamtext.py`・`tests/test_app_beamline.py`・`tests/test_ui_leftovers.py` |
| 20 | 元素表で E_d の出典が切れる（全文はインスペクターだけ） | 修正（12-12） | 1 行に収まらなければ 2 行目に折り返す（区切り・括弧の前で切る）。2 行でも切れるときだけ、出典にホバーするか E_d の欄に入力中に全文を浮かせる（`material.sourceTip`。中央の欄の上に置くので切り抜かれず、下端の帯にかかるときは行の上へ。回して出典が見えなくなったら出さない）。行の高さは文字と幅だけで決まり（1 行 60・2 行 60＋lineCaption）、ホバー・フォーカスでは変わらない。`tests/test_ui_leftovers.py` |
| 22 | 計算の流れへ送る 260 ms のタイマー | 修正（12-12） | タイマーを消した。`Section.fullHeight`（開き終わった高さ）を足し、分析の Flickable の contentHeight は最初からその高さを取る。`showFlow()` は節を開き、`content.forceLayout()` で位置を確定させてから、その場で送る（アニメーションの途中でも送り先は変わらない）。開いていても同じ。あとで中身が変わっても引き戻さない。`tests/test_ui_leftovers.py`（押して 30 ms で送り終わっていること・開き終わっても動かないこと） |

撮影：`scripts/screenshot_leftovers.py` → `docs/screenshots/leftovers_light_{1440x900,1280x800}_*.png`（1 行入力・読めないとき・入れた後・元素表・出典の全文）。

ビームの価数と照射の計画（12-12 追加）：結果を作った計算（`result_dir` が同じ）のビームに価数があり、イオンが結果と同じなら、分析の「照射の計画」の電荷状態 q の既定になる（欄の下に弱い色で「ビームの価数（3+）」）。自分で q を入れればそちらが優先、欄を空にすると既定に戻る。保存は「既定」のまま（値を写さない）ので、あとでビームの価数を直すと付いていく。ビームに価数が無ければ今までどおり 1。前の版で保存した q はそのまま。`tests/test_app_beamline.py`・`tests/test_ui_leftovers.py`

## 今回は見送り（Python）

| Task | 指摘 | 理由 |
|---|---|---|
| 2 | 組成 0 の層の ZeroDivisionError・空の層・名前の引用符・Bragg 1.0 固定・Z の桁埋め・`_Lines` | 入力は `validate_batch`・画面側で弾いている。TRIM.IN の書式に触れるので、実機で確かめる回にまとめる |
| 3 | `is_table_row` が nan/inf を受ける・fmt_display の境界・テストの穴 | 実害は未確認（今回は調べていない） |
| 4 | merge_job の EXYZ の桁埋め・エラーテストの match・事象ファイルの `T 1 14 …` 形式 | 事象ファイルの書式は Task 14 で実機確認済みの範囲で動いている。残りは見た目 |
| 5 | .sha256 の循環確認・署名者の部分一致・_cut_cab・PowerShell 失敗時の英語のエラー・残る exe/cab・kill の taskkill 失敗・TRIM.IN の latin-1・probe_trim_run.py・notes の古い節・SETUP_FILES の重複・SystemRoot を信じる・probe_jp_path.py | SRIM の取り込み（srimimport）で入口が変わったので、まとめて見直す回が要る。個別の修正は小さいが数が多い |
| 6 | start() のロック中の待ち／speeds 以外の claim_job_dir の順／全部終わった後の中止で cancelled／estimate の中止で部分の dict／estimate 中の status／実機テストのチャンクが等分 | スケジューラは degrader とも近く、同時に大きく触ると衝突しやすい |
| 6b | 並列の補助関数を core/conc.py へ移す／古い式で測った曲線が混ざる／小さい上限で止まった曲線 | ファイルの移動は他の branch と衝突する。曲線は次の試し撃ちで入れ替わる |
| 7 | finalize_job の戻り値・バッチ要約のファイル名が分単位で衝突・0 イオンの RANGE・`_steps` の二重呼び出し・PNG の見た目のテストが無い | 実害が小さい（衝突は同じ分に 2 回の実行のときだけ） |
| 21 | `preview_fetches`（テスト用カウンタが本体に）・previewRev が毎回 jobspec を作る・取り消した削除でプレビューが消える・setFocusPath でインスペクターを二重に作る | Python（runctl・backend）だが、backend.py は ia-v2 が大きく変えている最中で衝突しやすい |
| 19 | docs の「N コアで実行」 | 修正済み（以前）：`docs/design/*.md` にもう無い |
| 8 | おすすめの理由に出典名が無い・~/? の印・0.2 の浮動小数比較・sort=value・組成 0 | 出典は画面（インスペクター）に出ている。画面の作り直しと一緒に見る |
| 9 | 全部失敗でもキャッシュを書き直す・_apply_cache の型・DOI の空白／doi.org 接頭辞・書き込み失敗を黙る | 引用数の更新は利用者が押したときだけ。次に引用まわりを触る回で |
| 10 | onedrive* の誤判定・materials.json の .bak・空の work_dir・`--workers 0` など | 設定まわりは main で手が入っている最中 |
| 11 | Rp の NaN 上限・ならしで t が 1 ビンずれる（文書化）・FC の VACANCY 列 | FC の列は Task 23 の受け入れで確認済み。文書化は README の改訂と一緒に |
| 12 | 期間の丸め・plan_errors の Φ／価数・面積の表示・"1.0x1016"・出力の規則（仮） | 照射の計画は画面と一緒に見直す |
| 14 | display_state と job_seconds の判定の違い・duplicate_calc の未知キー・load() の参照確認・sort_rows・new_id の衝突・version=True・"none" の大小・層名なしの複数層 | 作業ファイルの互換に関わるので、版を上げる回にまとめる |
| 14b | sources.json の字下げ・Al₂O₃ の注記の重複・旧プリセットの出典なしの値 | 値と出典は作者の判断が要る（台帳でも「本人に聞く」） |
| 15 | 設定の再計算・物理コア数の PowerShell・refreshResults の世代・複数選択の表示・複製の途中失敗・パレットの空の検索・UndoStack の順 | 多くは backend と画面の両方に触れる。ia-v2 のあと |
| 16 | 開始で取り消し履歴を全部消す・_tick の scan_result_dir・部分失敗の試走・試走中にタイマーが止まる | 画面の流れ（ia-v2）に合わせて決める |
| 17 | analysis_ctl.py（約 1000 行）の build_view／write_* を Qt 非依存の場所へ | 大きな移動で他の branch と衝突する |

## 0.2.0 の後に直すもの（画面と書き出しの文）

0.2.0 の多言語化で見つけたもののうち、公開の後に直すと決めた 14 件。計算の値には関係しない。「日本語も」は、日本語の画面か日本語の Excel のブックも変わるもの。

| 場所 | 指摘 | 直し方 | 日本語も |
|---|---|---|---|
| 候補のおすすめ度 | 英語の見出し `Grade criteria` が「等級」とも読める | 幅のある見出しだけ `Recommendation grade criteria` にする。表の中は短い `Grade` のまま。英語 1 か所 | |
| シーケンスの表 | 時間の「分」が `{h} h {m} m` で、ほかの `{h} h {m} min` と違う（36 m はメートルに見える） | `min` にそろえる。英語 2 か所。秒と並ぶ計算中の時計 `{m} m {s} s` は残す | |
| 分析・遮蔽の判定 | 画面の記号が `≦` と `≤` の 2 種類 | 画面は `≦` にそろえる。遮蔽の判定の文 1 つを 4 言語で、A533B 鋼のメモの文 2 つも。論文用の文の `≤` は変えない | ○ |
| 英語の文の全部 | 2 文以上の文で、最後のピリオドがある物と無い物が混ざる | 必ず付ける。候補は約 100 文。テストの文も直す | |
| 押し込みの注記 | 「厳しい側の線」（t/8.4）と塑性域の半径（8.4h）を同じ物のように書いている | 「厳しい側の線 t/8.4 は、Geng 2024 の塑性域の半径 R ＝ 3a（約 8.4h）が損傷層に収まる上限です」と分けて書く。1 文を 4 言語で | ○ |
| 引用文献の一覧・Excel の見出し | 韓国語・中国語の見出しに「入力されたまま」「記録されたまま」と書いてあるが、アプリの既定の出典や、古い注記を今の英語に直した物も並ぶ | `refs.rules_head`・`refs.unresolved_head`・`excel.ref.rules_head`・`excel.ref.unresolved_head` から括弧を取る（英語は直してある）。韓国語・中国語の 4 つずつ | |
| `methods.txt` の E_d の文 | 漢字やかなの入った出典を入力すると、英数字以外の文字が `_` になる（「田中 2020 表3」→ `2020 _3`） | 入力したとおりに書くか、書き方を決めて直す。TRIM に渡す字ではない | |
| 候補の札 | 英語の `Host {host} value used` が幅に入らず切れる | 札だけ短い `Host value` にする。英語の短い名前を 1 つ足す | |
| ピラーのきまり | 名前「ピラーの高さ内の dpa の最大÷最小がこれを超えたら注意（一様とみなす上限）」が長く、右の欄で切れる | 「ピラー内の dpa の最大÷最小の上限」に短くする。名前 1 つを 4 言語で | ○ |
| Fe の 40 eV の説明 | Nordlund 2018 の記録の説明が、Nordlund 2018 自身を引いている | その記録だけ、自分を引かない文にする。1 文を 4 言語で。文献データを見直す時に一緒に | ○ |
| チュートリアルの説明 | 「Å を cm に直す 10^8 を掛け忘れています。」が、長さを直す（10^-8）と読める | 「per Å を per cm に」の形にする。日本語・韓国語・中国語の 1 行ずつ（英語は直してある） | ○ |
| Excel の書き出し | 前に計算したディグレーダーの結果を、言語を変えて書き出すと、3 枚目の見出しなどが計算した時の言語のまま | Excel だけ、書き出す時に一覧を作り直す。`methods.txt` は計算した時の記録なので変えない。書き出しの処理 1 か所とテスト | |
| F82H のメモ | `芝 清之 1997 4.2.1 節 密度 (p. 29)` で、隣の出典の欄の `Sec. 4.2.1, density (p. 29)` と書き方が違う | メモも合わせる。日本語の 1 文 | ○ |
| Excel の 4 枚目 | 長い名前や注記が切れて見える（セルには全文がある）。ディグレーダーの 3 枚目は印刷すると字が小さい | 列を広げて折り返す。日本語のブックの見た目も変わるので、別の作業で | ○ |

書類だけ直すもの（アプリは変わらない）4 件：

| 場所 | 指摘 | 直し方 |
|---|---|---|
| 用語集 | 用語集に無いまま使っている語がある（目安 Guideline、合成 Combined、認定 Certification、未配置 Unplaced など） | 揺れやすい語だけ足す |
| 用語集 | 組成は at%、注入イオン濃度は at.% と 2 つの書き方がある | 今のまま。wt%・vol% と並ぶ組成の選び方の名前と、濃度の単位は別物だと一言足す |
| 設計書 | 便覧値・単結晶・室温など条件の決まった語 20 種は、設計書では「訳さない」側だった | 今のまま訳す。設計書を直す |
| 設計書 | 例題の英語の名前 4 つを、専用のファイルではなく、ほかの画面の文と同じ辞書に入れた | 今のまま。設計書を直す |
