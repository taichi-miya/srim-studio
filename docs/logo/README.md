# ロゴ

2 つの S（SRIM と Studio）が 2 か所で互い違いにくぐる印。黒の S の中の横棒が青の S の縦棒の上を、青の S の中の横棒が黒の S の縦棒の上を通る。

| ファイル | 中身 | 使い道 |
|---|---|---|
| `srim_studio_icon.svg` | 白の角丸の板＋黒と青 | アプリのアイコン（`srim_studio/data/srim_studio.ico` の元） |
| `srim_studio_icon_black.svg` | 黒の板＋白と明るい青 | 黒いアイコンが要るとき |
| `srim_studio_mark.svg` | 板なし・黒と青 | 明るい地（README・スライド） |
| `srim_studio_mark_dark.svg` | 板なし・白と明るい青 | 暗い地 |

色はアプリの `Theme.qml` と同じ（黒 `#15171A`、チェレンコフ光の青 `#2860EA`／暗い地 `#6B95FF`）。SVG は塗りの path だけ（stroke・clipPath・mask なし）なので Qt でもブラウザでも同じに描ける。

作り直し：`python scripts/make_logo.py <出力フォルダ>`（SVG・16〜1024 px の PNG・ICO・確認シートを書き出す）。
