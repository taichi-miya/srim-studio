# 変更履歴 / Changelog

## 0.2.0（2026-12-23）

### 新しいこと / New

- 画面を日本語・英語・韓国語・中国語（簡体字）から選べるようになりました。初めて開いたときに選び、あとから設定の「言語 / Language」で変えられます。0.1.6 か 0.1.7 で使い始めた人には、更新したあとに言語を選ぶ窓が 1 回だけ出ます（日本語を選んだ状態で出ます）。韓国語と中国語の文は、母語話者がまだ確認している途中です。
  - The app is now available in Japanese, English, Korean and Simplified Chinese. You choose the language the first time the app opens and can change it later under "言語 / Language" in Settings. If you first installed version 0.1.6 or 0.1.7, the language window appears once after the update, with Japanese already selected. The Korean and Chinese texts are still being checked by native speakers.
- チュートリアル、Excel の書き出し、`references.txt`、`ed_sources.txt`、コマンドの出力も、選んだ言語になります。
  - The tutorial, Excel export, `references.txt`, `ed_sources.txt` and command-line output also use the language you choose.
- 論文用の `methods.txt` は、文も同梱の文献の出典も、どの言語でも英語で書くようになりました（これまでは、出典の表や節の名前などに日本語が混ざることがありました）。材料ライブラリから足して名前を変えていない材料は、英語の名前で書きます。変えた名前や自分で付けた名前は、付けたとおりに書きます。自分で入力した出典も英語に直しません。ただし E_d の文では、漢字やかなの入った出典は、英数字以外の文字が `_` になるか、`a user-specified source` に置き換わります（例：「田中 2020 表3」→ `2020 _3`）。論文に使う前に直してください。入力したとおりの出典は `ed_sources.txt` にあります。
  - In `methods.txt`, the sentences and the sources that come with the app are now written in English in every language (some parts, such as the names of tables and sections in the sources, could be in Japanese before). A material added from the material library is written with its English name if you have not changed the name. Names you changed or gave yourself are written exactly as they are. Sources you typed in yourself are not translated either. However, in the E_d sentence, a source that contains Japanese or Chinese characters has its non-ASCII characters replaced with `_`, or is replaced with `a user-specified source` (for example, 「田中 2020 表3」 becomes `2020 _3`). Correct it before you use the text in a paper; `ed_sources.txt` has the source as you typed it.
- 同梱の文献の出典に付く注記 17 種が、日本語の画面でも英語になりました（例：「原典未確認」→ `original not checked`、「4.2.1 節 密度」→ `Sec. 4.2.1, density`）。前の版で保存した材料でも同じです。`methods.txt` では、`original not checked` のような注意を括弧に入れて書き、押し込み深さの上限の出典の見出しから `(as entered)` を取りました。値は変わっていません。
  - 17 notes that belong to the bundled sources are now in English on the Japanese screens too (for example, 「原典未確認」 is now `original not checked`, and 「4.2.1 節 密度」 is now `Sec. 4.2.1, density`). This also applies to materials saved with earlier versions. In `methods.txt`, cautions such as `original not checked` are written in parentheses, and `(as entered)` was removed from the heading above the sources of the indentation limits. The values have not changed.
- 画面の説明から、開発中の記録（決めた日付や調査の番号）を消しました。微量元素の E_d の候補、ビームの出力密度の目安、損傷層の端のきまり、笠田研の 18 穴ホイール、EUROFER97 の説明です。きまりと値は変わっていません。すでに作業に入れた材料やホイールのメモは、そのまま残ります。
  - Removed internal development records (decision dates and study numbers) from the texts on screen: the E_d candidates for trace elements, the beam power density guideline, the rule for the end of the damaged layer, the Kasada lab 18-hole wheel, and EUROFER97. The rules and values have not changed. Notes on materials and wheels already in your workspace stay as they are.
- Excel の 4 枚目のシートの見出しの英語を 2 つ直しました（日本語のブックでも変わります）：`PIE (post-irradiation testing)` → `PIE (post-irradiation examination)`、`Safe-side limit t/10` → `Conservative limit t/10`。
  - Changed the English wording of two headings on Excel sheet 4 (in Japanese workbooks too): `PIE (post-irradiation testing)` is now `PIE (post-irradiation examination)`, and `Safe-side limit t/10` is now `Conservative limit t/10`.
- 英語の README と、この変更履歴を加えました。
  - Added an English README and this changelog.

### 直したこと / Fixed

- **`methods.txt` の E_d の出典の文字崩れ**（0.1.0〜0.1.7）：母相の値を流用した元素の出典が `Konobeyev 2017 Table 4_ Fe for N` のように崩れていました。正しくは `Konobeyev 2017 Table 4 (host Fe value) for N` です。計算に使った値と結果の数値は正しく、影響を受けていません。
  - 出ることがある材料ライブラリの材料：F82H、EUROFER97、MA956、PM2000、MA957、K3 ODS 鋼、K4 ODS 鋼、316LN ステンレス鋼（`Table1 (316LN)_ Fe`）、Ni 基 ODS 超合金 MS4（`Table 4_ Ni`）。自分で組成を入れた合金でも、微量元素に母相の値を流用していれば同じです。
  - 同じ原因で、W-1Re・W-3Re・W-5Re・W-5Ta は `W alloys_W-1Re`（正しくは `W alloys: W-1Re`）、V は `V-4Cr-4Ti _`（正しくは `model for V-4Cr-4Ti and other alloys`）のようになっていました。
  - 前の版で書いた `methods.txt` は書き換えません。論文などに使った文も確かめ、手で直すか、0.2.0 で計算し直してください。
  - **Broken E_d citations in `methods.txt`** (0.1.0–0.1.7): when an element used the E_d value of the host element, its source was written like `Konobeyev 2017 Table 4_ Fe for N`. The correct form is `Konobeyev 2017 Table 4 (host Fe value) for N`. The values used in the calculation and the numerical results were correct and are not affected.
    - Library materials that can show this: F82H, EUROFER97, MA956, PM2000, MA957, K3 ODS steel, K4 ODS steel, 316LN stainless steel (`Table1 (316LN)_ Fe`) and Ni-based ODS superalloy MS4 (`Table 4_ Ni`). An alloy whose composition you entered yourself can show it too, if a trace element used the host value.
    - For the same reason, W-1Re, W-3Re, W-5Re and W-5Ta gave text like `W alloys_W-1Re` (correct: `W alloys: W-1Re`), and V gave `V-4Cr-4Ti _` (correct: `model for V-4Cr-4Ti and other alloys`).
    - `methods.txt` files written by earlier versions are not changed. Check any text you have already used in a paper, and correct it by hand or run the calculation again in 0.2.0.
- **ディグレーダー付きの結果の引用文献**（0.1.0〜0.1.7）：分析の「引用文献を書き出す」を押すと、`references.txt` と `references.bib` が、箔と遮蔽の材料の出典の無い内容で上書きされていました。0.2.0 でその結果を開いてもう一度書き出すと、出典が戻ります。押していない結果は影響ありません。
  - **References of results with a degrader** (0.1.0–0.1.7): "Export references" in Analysis overwrote `references.txt` and `references.bib` without the sources for the foil and shield materials. Open the result in 0.2.0 and export again to restore them. Results for which you never used this button are not affected.
- **ディグレーダー付きの結果の照射時間**（0.1.0〜0.1.7）：アプリで結果を読み込んだあとに `recipe.json` が読めなくなると、ビームが試料に当たる時間の割合を 1 とみなし、照射時間を短く出していました（笠田研の 18 穴ホイールでは、正しい時間の 5/6）。読み込んだときの割合を使い続けるように直しました。その間に「時間から」で照射の計画を編集した場合は、保存された照射量 Φ が違っているので、Φ をもう一度入れ直してください。
  - **Irradiation time of results with a degrader** (0.1.0–0.1.7): if `recipe.json` became unreadable after the app had loaded the result, the beam was assumed to reach the sample all the time, and the irradiation time shown was too short (5/6 of the correct time for the Kasada lab 18-hole wheel). The app now keeps the fraction it read when loading the result. If you edited an irradiation plan with "From time" in that state, the saved fluence Φ is wrong, so please enter Φ again.
- **3C-SiC の炭素の E_d の候補 1 件**（0.1.0〜0.1.7）：方向の説明が「方向別（(max）」と途中で切れていました。「最大の方向（[111] か [-1-1-1]）」と出ます。E_d の値は変わっていません。
  - **One E_d candidate for carbon in 3C-SiC** (0.1.0–0.1.7): the text for the crystal direction was cut off after "(max". It now gives the direction of the maximum, [111] or [-1-1-1]. The E_d value has not changed.

## 0.1.7（2026-12-22）

- Mac の仮想環境（Arm 版 Windows 11）で使う手引きを加え、物理コア数の数え方を直しました。
  - Added a guide for Mac (Windows 11 on Arm in a virtual machine) and changed how physical cores are counted.

## 0.1.6（2026-12-16）

- 書き出しのお知らせにある、フォルダを開くボタンが動くように直しました。
  - Fixed the open-folder button on the export notice.

## 0.1.5（2026-12-16）

- README に、SRIM の日本語マニュアルへのリンクを加えました。
  - Added a link to a Japanese SRIM manual to the README.

## 0.1.4（2026-12-16）

- 分析の画面の題の幅を直し、README の写真を明るい配色で撮り直しました。
  - Adjusted the width of the title in Analysis and retook its README screenshot in light mode.

## 0.1.3（2026-12-16）

- Excel・CSV・図（PNG・JPEG・TIF）の書き出しを加えました。
  - Added export to Excel, CSV and figures (PNG, JPEG and TIF).

## 0.1.2（2026-12-16）

- Full cascade の空孔数から出す dpa と、文献の値に幅がある E_d について、出典つきの注意書きを加えました。
  - Added cautions with sources about dpa from Full cascade vacancies and about E_d values that vary in the literature.

## 0.1.1（2026-12-15）

- README のインストールの説明を直しました。
  - Updated the installation instructions in the README.

## 0.1.0（2026-12-15）

- 最初の版。
  - First version.
