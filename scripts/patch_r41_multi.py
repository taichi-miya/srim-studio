"""R41：④ の所要（10 分未満は秒まで）と、複数のバッチの表（左の列に収まる 3 列）。1 回だけ。"""
from pathlib import Path

P = Path(__file__).resolve().parents[1] / "srim_studio" / "qml" / "views" / "CalcView.qml"
s = P.read_text(encoding="utf-8")


def sub(old, new):
    global s
    assert s.count(old) == 1, old[:80]
    s = s.replace(old, new)


sub('''                                visible: root.est.totalMinutes >= 1 && root.est.totalSec >= 60''',
    '''                                visible: root.est.totalMinutes >= 1 && root.est.totalSec >= 600     // 10 分未満は秒まで（下の文字）''')
sub('''visible: root.est.totalMinutes >= 0 && !(root.est.totalSec >= 60); y: 4; text: root.est.totalText || ""; role: "heading" }''',
    '''visible: root.est.totalMinutes >= 0 && !(root.est.totalSec >= 600); y: 4; text: root.est.totalText || ""; role: "heading" }''')
sub('''                    columns: [
                        { "title": "計算", "width": 0 },
                        { "title": "イオン数", "width": 84, "align": "right", "numeric": true },
                        { "title": "所要", "width": 108, "align": "right" },
                        { "title": "終了予定", "width": 80, "align": "right", "numeric": true },
                        { "title": "状態", "width": 100 }
                    ]
                    rows: root.rows.map(function (r) {
                        var m = root.minOf(r.id);
                        return [r.title, root.thousands(r.n_ions), m && m.minutes >= 0 ? { "min": m.minutes } : "—", m ? m.finishAt : "—", r.stateLabel];
                    })
                    footer: ["合計", root.thousands(root.rows.reduce(function (s, r) { return s + r.n_ions }, 0)),
                             root.est.totalMinutes >= 0 ? { "min": root.est.totalMinutes } : "—", root.est.finishAtText, ""]''',
    '''                    // 左の列は狭いので 3 列（イオン数は ①、終了予定は上の順番と時刻にある）
                    columns: [
                        { "title": "計算", "width": 0 },
                        { "title": "所要", "width": 96, "align": "right" },
                        { "title": "状態", "width": 100 }
                    ]
                    rows: root.rows.map(function (r) {
                        var m = root.minOf(r.id);
                        return [r.title, m && m.minutes >= 0 ? { "min": m.minutes } : "—", r.stateLabel];
                    })
                    footer: ["合計 " + root.thousands(root.rows.reduce(function (s, r) { return s + r.n_ions }, 0)) + " 個",
                             root.est.totalMinutes >= 0 ? { "min": root.est.totalMinutes } : "—", ""]''')
P.write_text(s, encoding="utf-8")
print("ok")
