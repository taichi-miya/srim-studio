"""R41 の見直し（1 回だけ）：シーケンスの「見積もる」も帯へ・待ちの列から始まる見積もりは窓を出さない・実行の始まりと終わりだけ ④ へ運ぶ。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sub(path, old, new):
    p = ROOT / path
    s = p.read_text(encoding="utf-8")
    assert s.count(old) == 1, (path, old[:80])
    p.write_text(s.replace(old, new), encoding="utf-8")


S = "srim_studio/qml/views/SequenceView.qml"
sub(S, '''                Row {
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
                }''', '''                MixedText {
                    objectName: "seq.missing"
                    text: !root.ok || root.info.todoCount === 0 ? "実行するバッチがありません"
                        : root.info.missing.length > 0 ? "未見積もり：" + root.info.missing.slice(0, 2).join("、") + (root.info.missing.length > 2 ? " ほか" : "")
                          + "。右下の「見積もる」（Ctrl+E）で始めます（見積もらずに「すべて実行」しても、先に見積もります）"
                        : "すべて見積もり済みです"
                    role: "caption"; muted: root.phase2 !== "now"
                    maxWidth: task2.body.width
                }''')
sub(S, '''        AppButton {
            objectName: "seq.runAll"''', '''        AppButton {     // ② 見積もる：未見積もりがある間は強調（ほかのときは副ボタン）。中身を回しても見えるように帯に置く
            objectName: "seq.estimate"
            kind: root.phase2 === "now" ? "primary" : "secondary"
            text: root.ok && root.info.missing.length > 0 ? root.info.missing.length + " 件を見積もる" : "見積もり直す"
            keys: root.narrow ? [] : ["Ctrl", "E"]
            enabled: root.ok && root.info.todoCount > 0 && backend.run.state === "idle"
            onClicked: backend.seq.estimateAll()
        }
        AppButton {
            objectName: "seq.runAll"''')
sub(S, '''// 強調するボタンは 1 つ：未見積もりがあれば ② の「見積もる」、無ければ下端の帯の「N バッチをすべて実行」。''',
    '''// 強調するボタンは 1 つ（どちらも下端の帯）：未見積もりがあれば「N 件を見積もる」、無ければ「N バッチをすべて実行」。''')
sub(S, '''                purpose: "すべて実行の前に、未見積もりのバッチの速さと所要を測ります（真ん中の窓で進み具合を見せます）"''',
    '''                purpose: "すべて実行の前に、未見積もりのバッチの速さと所要を測ります（進み具合は真ん中の窓）"''')

Q = "srim_studio/app/seqctl.py"
sub(Q, '''    estimatingForRun = Property(bool, lambda s: s._pending_start, notify=changed)''',
    '''    estimatingForRun = Property(bool, lambda s: s._pending_start, notify=changed)
    # その見積もりは、待っていた実行が前の実行のあとに自動で始めたもの（使う人はほかの画面にいるかもしれない）。見積もりの窓は出さない
    estimatingFromQueue = Property(bool, lambda s: s._pending_start and not s._pending_interactive, notify=changed)''')
sub(Q, '''        self._pending_start = False                  # 見積もりのあとに始める''',
    '''        self._pending_start = False                  # 見積もりのあとに始める
        self._pending_interactive = False            # その実行は使う人がいま押したもの（待ちの列から自動で始めたのではない）''')
sub(Q, '''        if self._queue is None and b._run.state == "idle" and not b._degraders.busy():
            self._start_next_run()''', '''        if self._queue is None and b._run.state == "idle" and not b._degraders.busy():
            self._start_next_run(interactive=True)''')
sub(Q, '''    def _start_next_run(self) -> None:''', '''    def _start_next_run(self, interactive: bool = False) -> None:''')
sub(Q, '''                self._pending_start = True
''', '''                self._pending_start, self._pending_interactive = True, interactive
''')

D = "srim_studio/qml/panes/EstimateDialog.qml"
sub(D, '''            if (s === "estimating" && (root.phase === "hidden" || root.phase === "done" || root.phase === "failed" || root.phase === "cancelled")) root.begin();''',
    '''            // 待っていた実行が自動で始めた見積もりは出さない（ほかの画面を覆わない。進み具合はステータスバー）
            if (s === "estimating" && backend.seq.estimatingFromQueue !== true
                && (root.phase === "hidden" || root.phase === "done" || root.phase === "failed" || root.phase === "cancelled")) root.begin();''')

C = "srim_studio/qml/views/CalcView.qml"
sub(C, '''    onRunningMineChanged: leadTimer.restart()      // 始まった：④ の進み具合へ。終わった：④ が済みになり、帯の「結果を見る」
    Timer { id: leadTimer; interval: 0; onTriggered: root.leadTo(4) }      // 並びが決まってから（画面と一緒に消える）''',
    '''    // 実行が始まった：④ の進み具合へ。終わった：④ が済みになり、帯の「結果を見る」。選ぶバッチを替えただけでは運ばない
    property string prevRunState: backend.run.state
    Timer { id: leadTimer; interval: 0; onTriggered: if (root.runningMine || root.finished) root.leadTo(4) }   // 並びが決まってから（画面と一緒に消える）''')
sub(C, '''        function onChanged() { root.reloadLanes() }      // 実行中の進み具合・同時本数''',
    '''        function onChanged() {
            root.reloadLanes();      // 実行中の進み具合・同時本数
            var s = backend.run.state;
            if (s !== root.prevRunState) {
                if (s === "running" || root.prevRunState === "running") leadTimer.restart();
                root.prevRunState = s;
            }
        }''')
T = "tests/test_ui_calc.py"
sub(T, '''    qtbot.waitUntil(lambda: text_of(find(app, "calc.reestimate")) == "見積もり直す", timeout=180_000)
''', '''    qtbot.waitUntil(lambda: text_of(find(app, "calc.reestimate")) == "見積もり直す", timeout=180_000)
    close_estimate_dialog(app)                         # 終わった見積もりの窓を閉じる（R41）
''')
print("ok")
