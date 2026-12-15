import QtQuick
import Theme

// 文字は全部これで書く。role で大きさと太さ、numeric で数字用の書体（等幅数字）にする。
Text {
    property string role: "body"        // caption | body | bodyStrong | title | heading | display
    property bool muted: false
    property bool numeric: false
    property bool medium: false         // 一覧の名前・ボタンなど、本文より少しだけ強くしたいとき

    readonly property var _size: ({ "caption": Theme.caption, "body": Theme.body, "bodyStrong": Theme.bodyStrong,
                                    "title": Theme.title, "heading": Theme.heading, "display": Theme.display })
    readonly property bool _strong: role === "bodyStrong" || role === "title" || role === "heading"

    color: muted ? Theme.textMuted : Theme.text
    font.family: numeric ? Theme.fontNum : Theme.fontSans
    font.pixelSize: _size[role]
    font.weight: _strong ? Theme.weightStrong : (medium ? Theme.weightMedium : Theme.weightRegular)
    font.features: numeric ? Theme.numFeatures : ({})
    // 折り返す文章は行の高さを固定（本文 22・小さい文字 18。日本語で 1.5 前後）
    lineHeightMode: wrapMode === Text.NoWrap ? Text.ProportionalHeight : Text.FixedHeight
    lineHeight: wrapMode === Text.NoWrap ? 1.0 : (role === "caption" ? Theme.lineCaption : Theme.lineBody)
    textFormat: Text.PlainText
    renderType: Text.QtRendering
}
