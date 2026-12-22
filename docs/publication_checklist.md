# 公開前チェックリスト（SRIM Studio）

GitHub で公開する前に確かめること。2026-12-11 時点（branch `cleanup`）の状態をもとに書き、2026-12-23（0.2.0）に見直した。

## 結論

- **今の HEAD のファイル**からは、この PC 固有の絶対パス（`C:\Users\<本名のユーザー名>\…`）・個人のメールアドレスを取り除いた。`tests/test_publication.py` が以後の混入を止める。
- **履歴はきれいになっていない**。過去のコミットの中身（差分に `C:\Users\…` が 30 か所）・コミットメッセージ（研究室・人名が 3 件）・作者のメールアドレス（個人の Gmail）が残っている。
  → **今のリポジトリをそのまま push しない。新しい 1 コミットのリポジトリに書き出して公開する**（下の「公開のしかた」）。

## 1. 公開から外すもの

| 場所 | 中身 | 扱い |
|---|---|---|
| `.superpowers/`（開発用の作業台帳） | 進捗の台帳 `progress.md`・レビュー差分 `review-*.diff`（約 100 本）・`RESUME.md`・`perf-FINDINGS.md`・設計の下書き。ローカルの絶対パス、本人・研究室の人名、内部の判断の経緯が入っている | **消さない（開発の記録）**。すでに `.gitignore` に入っていて、一度も追跡されていない（`git log --all -- .superpowers` は空）。公開物にも入れない |
| `docs/superpowers/plans/2026-12-10-srim-studio-p1.md` | 実装計画。絶対パスは `<作業ルート>` などの目印に置き換え済み。ただし「本人の指示」「本人 PC」などの開発の内輪の書き方、設計書（リポジトリ外）への参照が残る | **公開物から外す**（下の `export-ignore`）。残すなら読み物として書き直す |
| `docs/acceptance_20261211.md` | この PC での受け入れ測定（速さ・判定の経緯） | 外すのを推奨（機種固有の数値・内部の判断の経緯）。残すなら「測定環境」として一般化 |
| `docs/design/*.md`・`docs/design_system.md` | 画面設計。「本人決定」「本人の要望」の注記が多い | 残してよい（個人名は無い）。気になるなら「作者の決定」に置換 |
| `docs/screenshots/*.png`・`docs/mockups/*.png` | 画面の写真 | 公開には入れない（`export-ignore`）。公開するのは `docs/images/` だけで、撮り直すたびに目で確かめる。初めの確認：文字列検索では画像の中は見えない。`after_light_calc_lanes.png`・`light_analysis.png` は目で見てパスが写っていないことを確認済み。残り（特に結果・設定の画面）も公開前に目で確認する |
| `scripts/probe_*.py`・`scripts/bench_*.py`・`scripts/apply_trace_to_original.py` など | 開発中の調査用スクリプト | 公開してよいが、利用者向けではない。外すなら `export-ignore` |
| `scripts/data/srim_usage_crossref.json` | Crossref から取った論文の書誌（著者名を含む） | 公開してよい（公開書誌情報）。作者本人の論文も含まれる |
| `srim_studio/core/ed/data/*.json` の `miyagishi2025` など | 論文の書誌と値 | 公開してよい（公開書誌情報） |

## 2. 公開のしかた

**2026-12-15 からは `python scripts/export_public.py <配布用リポジトリのフォルダ>` で行う**（下の 1〜3 をまとめたもの）。`git archive HEAD` で中身だけを取り出し、個人のパス・メールアドレスが無いことを確かめてから、配布用リポジトリに 1 コミットする（初回は git init、2 回目からは更新のコミット）。作者は `Taichi Miyagishi`／GitHub の noreply アドレス。push は本人の指示で行う。配布先は公開リポジトリ `taichi-miya/srim-studio`（2026-12-15 に公開）。

以下はその中身の説明（もとの提案）。

履歴を書き換える（`git filter-repo`）より、**新しいリポジトリに今の中身だけを 1 コミットで書き出す**ほうが確実で、元のリポジトリの履歴も壊さない。

1. 公開から外すものを `.gitattributes` に書く（このファイル自体も外す）。下は初めの形で、今の一覧は `.gitattributes` を見る：

   ```gitattributes
   .gitattributes            export-ignore
   docs/superpowers/**       export-ignore
   docs/acceptance_*.md      export-ignore
   scripts/probe_*.py        export-ignore
   scripts/bench_*.py        export-ignore
   ```

   `.superpowers/` は追跡されていないので `git archive` には最初から入らない。
   **`.gitattributes` はコミットしてから `git archive HEAD` する**（未コミットなら効かない。コミットしない場合は `git archive --worktree-attributes`）。
   `export-ignore` にする `scripts/probe_*`・`scripts/bench_*` はテストから import されていない（2026-12-11 確認）。

2. 書き出して、新しいリポジトリで 1 コミットにする（PowerShell）：

   ```powershell
   git archive --format=zip -o ..\srim-studio-export.zip HEAD
   Expand-Archive ..\srim-studio-export.zip ..\srim-studio-public
   cd ..\srim-studio-public
   git init -b main
   git add -A
   git -c user.name="<公開用の名前>" -c user.email="<GitHub の noreply アドレス>" commit -m "Initial public release"
   ```

   作者のメールは GitHub の `<ID>+<ユーザー名>` の noreply アドレス（users.noreply.github.com） を使う（個人の Gmail を公開履歴に載せない）。

3. 書き出した先で最終確認：

   ```powershell
   git grep -n -I -i -E 'Users[\\/][^\\/]+[\\/]' -- .   # export_public.py はこの PC のユーザー名と作業フォルダ名も探す
   git grep -n -I -E '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[a-z]{2,}' -- .
   python -m pytest tests/test_publication.py
   ```

   `OneDrive` の文字列はアプリの機能（OneDrive の中を避ける案内）なので残ってよい。`C:\Users\x\…`・`taro`・`太郎` はテスト用の架空の名前。

## 3. ライセンスと第三者の表示

- [x] `NOTICE` を追加：IBM Plex（SIL OFL 1.1、`OFL.txt` を同梱）、PySide6（LGPL-3.0、別パッケージとして読み込むだけ）、NumPy・Matplotlib・openpyxl、同梱の引用数（OpenAlex、CC0）、SRIM は同梱しないこと、テスト用の SRIM 出力・ATOMDATA の抜粋、文献から写した値。
- [x] SRIM 本体を同梱していないことを確認：`git ls-files` に `.exe`・`.dll`・`.ocx` は無い。`TRIM.exe.manifest` はこのプロジェクトが書いた登録不要 COM の宣言で、コードは入っていない。
- [x] **`LICENSE`（MIT）を追加した**（2026-12-15、`Copyright (c) 2026 Taichi Miyagishi`）。README の「公開する予定」も直す。
- [x] `pyproject.toml` に `license = "MIT"`・`license-files`（LICENSE・NOTICE・フォントの OFL.txt）・`authors`・`readme` を足した。
- [ ] 単体の exe（PyInstaller など）で配る場合は、LGPL の義務（Qt の差し替えができること・ライセンス文・ソースの入手方法）を別に満たす。今の pip 配布では不要。
- [x] README の `pipx install git+https://github.com/…` を、公開するリポジトリ名に直した（`config.py` の `software_credit` は `srim-studio` を指している）。

## 4. この掃除で直したもの（branch `cleanup`）

- `docs/superpowers/plans/…p1.md` の絶対パス 10 か所を目印に置換（`scripts/sanitize_local_paths.py`）。
- `tests/test_params.py` にユーザー名そのものが書かれていたのを、一般的な正規表現に置換。
- `scripts/convert_srim_usage.py`・`tests/test_srim_usage_data.py` の説明から研究室名を外した。
- `tests/test_publication.py` を追加：`docs`・`scripts`・`srim_studio`・`tests`・`mockups`・README などに、架空の名前以外の `C:\Users\<名前>` やメールアドレスがあれば失敗する。
- 実データの場所は以前から環境変数（`SRIM_REAL_DIR`・`SRIM_STUDIO_ED_CSV`・`SRIM_STUDIO_SRIM_DIR`）で渡す形になっていて、テストにローカルパスは無い。
