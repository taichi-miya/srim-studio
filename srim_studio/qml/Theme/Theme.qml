pragma Singleton
import QtQuick
import "palettes.js" as Pal

// 見た目の値はすべてここだけで決める。画面と部品は Theme.xxx だけを使い、独自の色・余白を作らない。
// 色は下の 11 の役割だけ。ホバー・選択・下敷き（scrim）・影は、役割の色の透明度を変えたものだけ（新しい色は作らない）。
QtObject {
    id: theme

    // テーマ：明るい（light）／暗い（dark）。既定は Windows のアプリの表示モードに合わせる。
    // 設定と Ctrl+K「テーマを切り替える」で手動に切り替えると followSystem が false になる。
    property bool followSystem: true
    property bool manualDark: false
    property bool reduceMotion: false     // 動きを減らす（Windows のアニメーション効果がオフ、または設定）
    readonly property bool systemDark: Qt.styleHints.colorScheme === Qt.ColorScheme.Dark
    readonly property bool dark: followSystem ? systemDark : manualDark

    // 1 つの役割に明るい値と暗い値。書体と寸法は両方で同じ（違うのは色だけ）
    // design/reel：冷たい灰色の地に白いカードを影で浮かせる。黒は主ボタン・図の主役、青（signal：チェレンコフ光の青）は「いま」の印だけ
    readonly property var palettes: ({
        "light": {
            "bg": "#E6E8EB",
            "surface": "#FCFCFD",
            "surfaceRaised": "#F1F3F5",
            "line": "#E0E3E7",
            "fieldBorder": "#787D85",
            "text": "#15171A",
            "textMuted": "#595E66",
            "accent": "#15171A",
            "accentText": "#FFFFFF",
            "signal": "#2860EA",
            "signalText": "#FFFFFF",
            "danger": "#B3361F",
            "success": "#286B43",
            "focus": "#15171A",
            "gradeS": "#F85997", "gradeA": "#E415CC", "gradeB": "#E11944",
            "gradeC": "#E2810E", "gradeD": "#C0BD00", "gradeF": "#1593E0"
        },
        "dark": {
            "bg": "#0E0F11",
            "surface": "#17191C",
            "surfaceRaised": "#202327",
            "line": "#2A2D32",
            "fieldBorder": "#6E747C",
            "text": "#ECEEF0",
            "textMuted": "#9BA1A9",
            "accent": "#ECEEF0",
            "accentText": "#15171A",
            "signal": "#6B95FF",
            "signalText": "#0B1230",
            "danger": "#F07A63",
            "success": "#6CCB8F",
            "focus": "#CFF05A",
            "gradeS": "#F85997", "gradeA": "#E415CC", "gradeB": "#E11944",
            "gradeC": "#E2810E", "gradeD": "#C0BD00", "gradeF": "#1593E0"
        }
    })
    // 配色（遊び要素）：palettes.js（scripts/gen_palettes.py が書く）の id。"cherenkov" と知らない id は、上の標準の配色
    property string paletteId: "cherenkov"
    readonly property var _p: {
        var s = Pal.sets[paletteId];
        return s ? (dark ? s.dark : s.light) : (dark ? palettes.dark : palettes.light);
    }

    // 色の役割（11）
    readonly property color bg: _p.bg
    readonly property color surface: _p.surface
    readonly property color surfaceRaised: _p.surfaceRaised
    readonly property color line: _p.line
    readonly property color fieldBorder: _p.fieldBorder      // 入力欄の枠（面に対して 3:1 以上）
    readonly property color text: _p.text
    readonly property color textMuted: _p.textMuted
    readonly property color accent: _p.accent
    readonly property color accentText: _p.accentText
    readonly property color danger: _p.danger
    readonly property color success: _p.success
    readonly property color focus: _p.focus
    readonly property color signal: _p.signal                // 青：いまの段・選んでいるもの・要対応だけ（白地で文字・線にも使える）
    readonly property color signalText: _p.signalText
    readonly property color signalLine: _p.signalLine || _p.signal      // signal を線（札の縁・印）に使うとき（面に対して 3:1）

    // 例外：おすすめ度の文字（S〜F）の色（R37。パワプロの能力ランクの文字色、両テーマ同じ）。役割の 11 色とは別で、
    // おすすめ度の文字（CandidateRow）以外には使わない。縁取り・影は付けない（本人指示）。
    // 値と出典は docs/design_system.md §2.1
    readonly property color gradeS: _p.gradeS
    readonly property color gradeA: _p.gradeA
    readonly property color gradeB: _p.gradeB
    readonly property color gradeC: _p.gradeC
    readonly property color gradeD: _p.gradeD
    readonly property color gradeF: _p.gradeF
    function gradeColor(g) {
        return ({ "S": gradeS, "A": gradeA, "B": gradeB, "C": gradeC, "D": gradeD, "F": gradeF })[g] || line
    }

    // 役割から作る透明度違い（新しい色ではない）
    function alpha(c, a) { return Qt.rgba(c.r, c.g, c.b, a) }
    // 入れ子の角丸：外の角に沿って置く中の部品の角丸＝外の角丸−すき間−枠線。ただし外の角丸の半分より小さくしない
    function nested(outer, gap, border) { return Math.max(outer - gap - (border || 0), outer / 2) }
    // いまの配色の明るい方の値（印刷向けの修了証は明るいテーマに固定し、強調色だけいまの配色を使う）
    function lightPalette() { var s = Pal.sets[paletteId]; return s ? s.light : palettes.light }
    readonly property color hover: alpha(text, dark ? 0.05 : 0.045)
    readonly property color pressed: alpha(text, dark ? 0.09 : 0.08)
    readonly property color selection: alpha(signal, dark ? 0.20 : 0.10)        // 選んでいるもの＝いま（淡い青）
    readonly property color scrim: dark ? alpha(bg, 0.66) : alpha(text, 0.22)
    readonly property color shadow: dark ? alpha(bg, 0.9) : alpha(text, 1.0)
    readonly property color track: alpha(text, dark ? 0.14 : 0.10)          // スライダー・進み具合の溝、オフのトグル
    readonly property color segmentTrack: alpha(text, dark ? 0.06 : 0.055)  // 切り替えの地
    readonly property color chartSecondary: alpha(text, dark ? 0.75 : 0.8)  // 図の 2 本目の線
    readonly property color hatch: alpha(textMuted, dark ? 0.22 : 0.20)     // 断面図の斜線
    readonly property color strongLine: alpha(text, 0.5)                    // 表の合計の上・図の 0 の線
    readonly property color inputBorder: alpha(text, dark ? 0.28 : 0.30)    // 計算の流れの「入力」の箱の枠
    // 図の中の基準線（押し込み深さの上限）。色は増やさず線の形で見分ける：既定の決まりは実線、比べる決まりは破線
    readonly property var refLinePrimary: ({ "color": accent, "width": 1, "dash": [] })
    readonly property var refLineCompare: ({ "color": chartSecondary, "width": 1, "dash": [4, 3] })

    // 書体（明るい・暗いで共通）。数字は IBM Plex Mono（もともと等幅なので桁と小数点がそろう）
    // その言語の書体に無い字は、同梱のほかの書体で描かれる（app/qmlcheck.py の FONT_FALLBACK）。i18n の無い見本・初回の窓は日本語の書体
    readonly property string fontSans: fontSansFor(typeof i18n === "undefined" ? "ja" : i18n.lang)
    function fontSansFor(lang) { return ({ "ko": "IBM Plex Sans KR", "zh": "IBM Plex Sans SC" })[lang] || "IBM Plex Sans JP" }
    readonly property string fontNum: "IBM Plex Mono"
    readonly property var numFeatures: ({ "tnum": 1 })

    // 文字の大きさ（px）と行の高さ（日本語は 1.5 前後）
    readonly property int caption: 12
    readonly property int body: 14
    readonly property int bodyStrong: 14
    readonly property int title: 18
    readonly property int heading: 26
    readonly property int display: 40
    readonly property int lineCaption: 18
    readonly property int lineBody: 22
    readonly property int lineTitle: 28
    readonly property int lineHeading: 36
    readonly property int lineDisplay: 48
    readonly property int weightRegular: 400
    readonly property int weightMedium: 500
    readonly property int weightStrong: 600

    // 余白（4 px 刻みの 8 段）
    readonly property int space1: 4
    readonly property int space2: 8
    readonly property int space3: 12
    readonly property int space4: 16
    readonly property int space5: 24
    readonly property int space6: 32
    readonly property int space7: 48
    readonly property int space8: 64

    // 角丸・線
    readonly property int radiusXS: 4      // キー・小さなしるし
    readonly property int radiusS: 10
    readonly property int radiusM: 14
    readonly property int radiusL: 20     // 浮いているカード（中央・右）
    readonly property int gutter: 10      // カードと地のすきま
    readonly property int lineWidth: 1
    readonly property int focusWidth: 2

    // 動き（何が変わったかを伝えるときだけ）
    readonly property int durShort: 150
    readonly property int durMid: 220
    readonly property int easing: Easing.OutCubic

    // 骨格の寸法
    readonly property int collectionWidth: 272
    readonly property int railWidth: 56            // 左ペインを閉じたときの細い帯（Ctrl+B）
    readonly property int inspectorWidth: 378      // design/reel：カード（gutter 10 を引いた 368）の中身を、元の右の欄と同じ幅にする
    // 左右のペインの幅の範囲（つまみで変える）。中央は centerMin より狭くしない（640 では部品棚の札が切れたので 720）。
    // 右の最小は、候補の行（値・おすすめ度・おすすめ・ⓘ・適用中）が 1 行に収まる幅
    readonly property int collectionMin: 220
    readonly property int collectionMax: 440
    readonly property int inspectorMin: 340
    readonly property int inspectorMax: 640
    readonly property int centerMin: 720
    // 窓がこれより狭いと、右の欄は横に並べず中央に重ねる（本人決定 2026-12-12）。重ねるときは中央をこれだけ残す
    readonly property int overlayBelow: 1440
    readonly property int overlayKeep: 280
    readonly property int overlayTopGap: 46        // 重ねた欄の上端：段の案内（高さ 44）の下。右上の開閉のボタンを覆わない
    readonly property int statusBarHeight: 32
    readonly property int rowHeight: 56
    readonly property int controlHeight: 34
    readonly property int fieldHeight: 28
}
