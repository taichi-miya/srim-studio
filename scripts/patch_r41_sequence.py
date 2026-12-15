"""R41：4 シーケンスの画面を「やること」の 3 段（① 並べる ② 見積もる ③ すべて実行）に組み替える。

使い方: python scripts/patch_r41_sequence.py [ファイル]（既定は srim_studio/qml/views/SequenceView.qml）。1 回だけ走らせる。
"""
import sys
from pathlib import Path

P = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "srim_studio" / "qml" / "views" / "SequenceView.qml"
s = P.read_text(encoding="utf-8")
assert "TaskStep" not in s, "もう組み替えてあります"


def cut(start, end):
    i, j = s.index(start), s.index(end)
    return s[i:j]


head = s[:s.index("            // 要点の 1 行")]
summary = cut("            // 要点の 1 行", "            // 表\n")
table = cut("            // 表\n", "            // グループを足す・未見積もり")
addg = cut("            // グループを足す・未見積もり", "            // 未配置のバッチ")
unpl = cut("            // 未配置のバッチ", "    // 主ボタンは下端の帯")
tail = s[s.index("    // 主ボタンは下端の帯"):]
# 未配置の Column の後ろの 2 つの閉じ括弧（content の Column と Flickable）は unpl に入っている
unpl_body, closing = unpl.rsplit("        }\n    }\n", 1)
assert closing.strip() == "", repr(closing)


def indent(block, n=4):
    return "".join((" " * n + ln if ln.strip() else ln) for ln in block.splitlines(keepends=True))


addg = addg.replace("""                InlineNotice {
                    visible: root.ok && root.info.missing.length > 0
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.ok ? "未見積もりが " + root.info.missing.length + " 件（" + root.info.missing.slice(0, 2).join("、") + "）。すべて実行の前に見積もります" : ""
                }
""", "")
unpl_body = unpl_body.replace("width: content.width; height: 40", "width: table.width; height: 40")
summary = summary.replace("""                    UiText { visible: root.ok && root.info.totalText === "—" && root.info.todoCount > 0; text: "見積もると出ます"; role: "caption"; muted: true }
""", """                    UiText { visible: root.ok && root.info.totalText === "—" && root.info.todoCount > 0; text: "② で見積もると出ます"; role: "caption"; muted: true }
""").replace("            // 要点の 1 行\n", "            // 合計・所要・開始・終了予定\n")

step1 = ("""            // ---- ① 並べる ----
            TaskStep {
                id: task1
                objectName: "seq.task1"
                number: 1
                title: "並べる"
                purpose: "上から 1 バッチずつ走ります。行の ↑↓（Alt+↑／↓）で並べ替え、Ctrl+G でグループにまとめます"
                phase: root.phase1
                statusText: root.ok && root.info.unplaced.length > 0 ? "未配置 " + root.info.unplaced.length + " 件" : ""
""" + indent(table) + indent(addg) + indent(unpl_body) + """            }
""")
step2 = """
            // ---- ② 見積もる ----
            TaskStep {
                id: task2
                objectName: "seq.task2"
                number: 2
                title: "見積もる"
                purpose: "すべて実行の前に、未見積もりのバッチの速さと所要を測ります（真ん中の窓で進み具合を見せます）"
                phase: root.phase2
                statusText: root.phase2 === "busy" ? "見積もっています" : root.phase2 === "done" && root.ok && root.info.todoCount > 0 ? "済み" : ""
                Row {
                    spacing: Theme.space4
                    AppButton {
                        objectName: "seq.estimate"
                        kind: root.phase2 === "now" ? "primary" : "secondary"
                        text: root.ok && root.info.missing.length > 0 ? root.info.missing.length + " 件を見積もる" : "見積もり直す"
                        keys: root.narrow ? [] : ["Ctrl", "E"]
                        enabled: root.ok && root.info.todoCount > 0 && backend.run.state === "idle"
                        onClicked: backend.seq.estimateAll()
                    }
                    MixedText {
                        objectName: "seq.missing"
                        anchors.verticalCenter: parent.verticalCenter
                        text: !root.ok || root.info.todoCount === 0 ? "実行するバッチがありません"
                            : root.info.missing.length > 0 ? "未見積もり：" + root.info.missing.slice(0, 2).join("、") + (root.info.missing.length > 2 ? " ほか" : "")
                              + "（見積もらずに「すべて実行」しても、先に見積もります）"
                            : "すべて見積もり済みです"
                        role: "caption"; muted: true
                        maxWidth: Math.max(120, task2.body.width - 220)
                    }
                }
            }

            // ---- ③ すべて実行 ----
            TaskStep {
                id: task3
                objectName: "seq.task3"
                number: 3
                last: true
                title: "すべて実行"
                purpose: "合計と終了予定を確かめて、右下の「すべて実行」（Ctrl+R）。止まったときの扱いはグループの見出しで選べます"
                phase: root.phase3
                statusText: root.phase3 === "busy" ? (root.info.queued ? "待ち（いまの実行のあと）" : "実行中") : root.phase3 === "todo" ? "② のあと" : ""
""" + indent(summary) + """                Row {
                    objectName: "seq.runRow"
                    visible: root.ok && root.info.running
                    spacing: Theme.space4
                    BusyMark { size: 14; active: parent.visible; anchors.verticalCenter: parent.verticalCenter }
                    ProgressBar {
                        width: 240; anchors.verticalCenter: parent.verticalCenter
                        value: backend.run.progress
                        indeterminate: backend.run.progress <= 0.001 || backend.run.remainingText === "—"
                        moving: parent.visible
                    }
                    MixedText {
                        anchors.verticalCenter: parent.verticalCenter
                        text: "残り " + backend.run.remainingText + "　中止は画面のいちばん下の「中止」"
                        role: "caption"; muted: true
                    }
                }
            }
"""
phases = """    // ---- 段の状態（components/TaskStep.qml の phase。R41）：いまの段は 1 つ ----
    readonly property bool estBusy: backend.run.state === "estimating"
    readonly property string phase1: !ok ? "todo" : info.batchCount > 0 ? "done" : "now"
    readonly property string phase2: !ok || info.batchCount === 0 ? "todo"
                                   : estBusy ? "busy"
                                   : info.todoCount === 0 ? "done"
                                   : info.missing.length > 0 ? "now" : "done"
    readonly property string phase3: !ok || info.batchCount === 0 ? "todo"
                                   : busy ? "busy"
                                   : info.todoCount === 0 ? "done"
                                   : phase2 === "done" ? "now" : "todo"
    // 見積もりの窓の「③ すべて実行へ」：③ が見える所まで回して、一度だけ淡く光らせる
    function leadToTarget(t) {
        content.forceLayout();
        var it = task3;
        var y = it.mapToItem(flick.contentItem, 0, 0).y - Theme.space3;
        var target = Math.max(0, Math.min(y, flick.contentHeight - flick.height));
        if (!(backend.tour && backend.tour.active)) {
            if (Theme.reduceMotion) flick.contentY = target;
            else { scrollAnim.to = target; scrollAnim.restart() }
        }
        it.flash();
    }
    NumberAnimation { id: scrollAnim; target: flick; property: "contentY"; duration: Theme.durMid; easing.type: Theme.easing }

"""
head = head.replace("    UiText {\n        visible: !root.ok", phases + "    UiText {\n        visible: !root.ok", 1)
head = head.replace("    Flickable {\n        visible: root.ok", "    Flickable {\n        id: flick\n        visible: root.ok", 1)
body = head + step1 + step2 + "        }\n    }\n\n" + tail
body = body.replace("""        AppButton {
            objectName: "seq.estimate"
            kind: "secondary"; text: "見積もり直す"; keys: root.narrow ? [] : ["Ctrl", "E"]
            enabled: root.ok && root.info.todoCount > 0 && backend.run.state === "idle"
            onClicked: backend.seq.estimateAll()
        }
""", "")
body = body.replace("""            objectName: "seq.runAll"
            kind: "primary"; icon: "play"; keys: ["Ctrl", "R"]""", """            objectName: "seq.runAll"
            kind: root.phase3 === "now" ? "primary" : "secondary"; icon: "play"; keys: ["Ctrl", "R"]""")
body = body.replace("""        note: !root.ok || root.info.todoCount === 0 ? "" : root.info.todoCount + " バッチ・所要 " + root.info.totalText
        noteDetail: !root.ok || root.info.todoCount === 0 ? "" : (root.info.finishText !== "—" ? "終了予定 " + root.info.finishText : "見積もると終了予定が出ます")""",
"""        busy: root.busy || root.estBusy
        note: !root.ok || root.info.todoCount === 0 ? "" : root.estBusy ? backend.run.activity
              : root.phase2 === "now" ? "次は ② 見積もる（" + root.info.todoCount + " バッチ）"
              : root.info.todoCount + " バッチ・所要 " + root.info.totalText
        noteDetail: !root.ok || root.info.todoCount === 0 ? "" : root.phase2 === "now" ? "「すべて実行」も押せます（先に見積もってから走らせます）"
              : (root.info.finishText !== "—" ? "終了予定 " + root.info.finishText : "見積もると終了予定が出ます")""")
body = body.replace("""// 準備 4 シーケンス（中央の下）。見出し → 要点の 1 行（合計・所要・開始・終了予定）。主ボタン「N バッチをすべて実行」は下端の帯
// → 表（グループの見出し＋バッチの行、右端に時間の帯）→ グループを足す・未見積もりの一言 → 未配置のバッチ。""",
"""// 準備 4 シーケンス（中央の下）。R41（docs/design/ia_v2.md §12.5）：見出し → やることの 3 段
//   ① 並べる（表：グループの見出し＋バッチの行、右端に時間の帯・グループを足す・未配置のバッチ）
//   ② 見積もる（未見積もりのバッチ。進み具合は真ん中の見積もりの窓）→ ③ すべて実行（合計・所要・開始・終了予定、実行中の進み具合）。
// 強調するボタンは 1 つ：未見積もりがあれば ② の「見積もる」、無ければ下端の帯の「N バッチをすべて実行」。""")
P.write_text(body, encoding="utf-8")
print("ok", len(body.splitlines()))
