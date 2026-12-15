"""3-8 の吹き出しを低い帯（目印の上下）に収まる大きさにし、帯に置けるかを本文の最小の高さで判定する。"""
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]


def rep(p: Path, pairs):
    s = p.read_text(encoding="utf-8")
    for a, b in pairs:
        assert s.count(a) == 1, (p.name, a[:50], s.count(a))
        s = s.replace(a, b)
    p.write_text(s, encoding="utf-8")


ch = root / "srim_studio/tutorial/chapters.json"
rep(ch, [
    ('"title": "並列数は「おまかせ」のままにしましょう"', '"title": "並列数はおまかせにしましょう"'),
    ('"おまかせで決まった本数（このPCでは {threads:g} 本）と、図のチャンクの数", "チャンクごとにシードを変えるので、結果は少しずつ違います"]',
     '"おまかせで決まった本数（このPCでは {threads:g} 本）と、図のチャンクの数"]'),
    ('分けた計算は、最後に 1 つの結果に合算します。手で本数', '分けた計算は、最後に 1 つの結果に合算します（チャンクごとにシードを変えるので、結果は 1 本で走らせたときと少しずつ違います）。手で本数'),
])
json.loads(ch.read_text(encoding="utf-8"))

ov = root / "srim_studio/qml/tutorial/TourOverlay.qml"
rep(ov, [
    ('''    readonly property real contentH: body.item ? body.item.implicitHeight : 200''',
     '''    readonly property real contentH: body.item ? body.item.implicitHeight : 200
    // 中をスクロールさせて縮めたときの、いちばん低い高さ（見出し・☐・ボタンは常に見え、本文は 2 行以上）
    readonly property real minContentH: body.item && body.item.minH !== undefined ? body.item.minH : contentH'''),
    ('''        for (var r = 0; r < room.length; r++) {
            var hr = Math.min(H, room[r].a);
            if (hr >= 200) return''',
     '''        var Hmin = Math.min(H, minContentH + 2 * Theme.space4);
        for (var r = 0; r < room.length; r++) {
            var hr = Math.min(H, room[r].a);
            if (hr >= Hmin) return'''),
    ('''            implicitHeight: topCol.height + Math.min(scroll.contentHeight, 1000) + bottomCol.height + 2 * Theme.space3
''',
     '''            implicitHeight: topCol.height + Math.min(scroll.contentHeight, 1000) + bottomCol.height + 2 * Theme.space3
            readonly property real minH: topCol.height + Math.min(scroll.contentHeight, 48) + bottomCol.height + 2 * Theme.space3
'''),
])
print("ok")
