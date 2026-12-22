# Mac で使う（仮想環境の Windows 11）

SRIM Studio と SRIM の `TRIM.exe` は Windows のプログラムです。Mac では、仮想環境に Windows 11 を入れ、その中で Windows と同じように使います。Mac 専用のアプリはありません。

> **確認できていること（2026-12-22）**
> - Apple Silicon の Mac で使う「ARM 版 Windows 11」で、インストール・起動・TRIM の計算が最後まで通りました。試したのは **GitHub の ARM 版 Windows 11（2 コア）で、Mac の実機ではまだ確かめていません**。
> - 同じ乱数の種で通常の Windows（x64）と比べると、10,000 イオンの計算でも、RANGE・VACANCY・IONIZ・PHONON・E2RECOIL・NOVAC の 6 つの出力は同じでした。LATERAL は 525 個の数のうち 1〜6 個が、8 桁目で 1〜2 だけ違いました（相対で 1×10⁻⁷ 未満）。
> - Mac での速さは測っていません。

## 必要なもの

| もの | 補足 |
|---|---|
| Apple Silicon の Mac（M1 以降） | Intel の Mac は試していません（通常の x64 版 Windows になります）。 |
| 仮想化ソフト | **Parallels Desktop**（有料）をすすめます。Microsoft が認めた方法として案内しているのは、仮想環境では Parallels だけです（[Microsoft の案内][ms]）。無料の UTM や VMware Fusion はこの案内になく、SRIM Studio でも試していません。 |
| Windows 11 Pro か Enterprise のライセンス | 仮想環境 1 つにつき 1 つ必要です（[Microsoft の案内][ms]）。大学の包括契約が使えるかは、所属先の情報部門に確認してください。 |
| SRIM-2013 | <http://www.srim.org/> から入手します。SRIM Studio には同梱していません。 |

**Parallels の版に注意**：Standard は仮想環境に割り当てられる CPU が 4 つ、メモリが 8 GB までです。Pro はそれより多く割り当てられます（[版の比較][buy]）。SRIM Studio は CPU の数だけ TRIM を並べて速くするので、大きな計算を何度も回すなら Pro が向きます。

## 手順

1. **Windows 11 を入れる**：Parallels Desktop を開き、案内に従って「Install Windows」を押します。Windows は自動でダウンロードされます（[Parallels の手順][kb]）。
2. **CPU を割り当てる**：Windows をシャットダウンし、仮想マシンの構成 → ハードウェア → CPU とメモリで決めます（[Parallels の説明][cpu]）。最初は自動のままでかまいません。計算が遅いと感じたら、Mac 側に 2 つ以上残して増やしてみてください。Mac の実機で測っていないため、最適な数はまだ示せません。
3. **Python と Git を入れる**：ここからは仮想環境の Windows の中で行います。PowerShell で次を実行します。

   ```powershell
   winget install Python.Python.3.13
   winget install Git.Git
   ```

   Python は **3.13** を使ってください（試験で使った版です）。
4. **SRIM Studio を入れる**：[README の「インストール」](../README.md#インストール) の 3 から先と同じです。
5. **SRIM を取り込む**：設定の「SRIM を取り込む」で、展開した SRIM のフォルダか `.zip` を選びます。Mac の「ダウンロード」にあるものを選んでもかまいません。Windows 側の専用の場所に写してから使います。

## 使うときの注意

- **作業フォルダと出力先は既定のまま**（Windows 側の C ドライブ）にしてください。Parallels は Mac のデスクトップ・書類・ダウンロードを Windows と共有します（[共有の説明][share]）。共有フォルダの上で計算させる使い方は試していません。
- **結果を Mac に渡す**：終わった結果フォルダ（既定は `%USERPROFILE%\SRIMStudio\results`）を、Windows のデスクトップなど共有されているフォルダにコピーします。
- **計算中は Mac をスリープさせない**：仮想環境も一緒に止まります。
- **Windows の表示言語が英語のとき**、日本語の名前は結果フォルダ名で `_` になることがあります（TRIM が、その Windows の文字コードで表せるパスしか扱えないため）。中身の計算には影響しません。材料やバッチの名前を英数字にすると避けられます。
- **初めて計算するとき**は、準備に時間がかかることがあります。Microsoft の部品の署名確認と、高速化が正しく働くかの確認を行うためです。

## うまく動かないとき

PowerShell で `srim-studio check` を実行すると、SRIM の場所と作業フォルダを検査できます。その結果に、Mac の機種・Parallels の版・Windows の版（`winver`）を添えて、[Issues](https://github.com/taichi-miya/srim-studio/issues) に知らせてください。動いた、という報告も助かります。

[ms]: https://support.microsoft.com/en-us/windows/options-for-using-windows-11-with-mac-computers-with-apple-m1-m2-and-m3-chips-cd15fd62-9b34-4b78-b0bc-121baa3c568c
[buy]: https://www.parallels.com/products/desktop/buy/
[kb]: https://kb.parallels.com/en/125375
[cpu]: https://docs.parallels.com/landing/pdfm-ug/parallels-desktop-for-mac-27-users-guide/parallels-desktop-preferences-and-virtual-machine-settings/virtual-machine-settings/hardware-settings/cpu-and-memory-settings
[share]: https://docs.parallels.com/landing/pdfm-ug/parallels-desktop-for-mac-27-users-guide/use-windows-on-your-mac/setting-how-windows-works-with-macos/sharing-items-between-macos-and-windows/sharing-files-and-folders
