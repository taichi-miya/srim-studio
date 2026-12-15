"""R41 の直し（2 回目・1 回だけ）：絵の幅・合算の印・Tips の名前・「試し撃ち」の言葉・消えた画面での後回しの関数・テスト。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sub(path, old, new):
    p = ROOT / path
    s = p.read_text(encoding="utf-8")
    assert s.count(old) == 1, (path, old[:80])
    p.write_text(s.replace(old, new), encoding="utf-8")


C = "srim_studio/qml/views/CalcView.qml"
sub(C, "readonly property int figW: wide ? Math.round(Math.min(560, Math.max(420, width * 0.42))) : 0",
    "readonly property int figW: wide ? Math.round(Math.min(640, Math.max(460, width * 0.5))) : 0     // 4 本の列に数が書ける幅")
sub(C, '''            id: bigScene
            objectName: "calc.lanes"
''', '''            id: bigScene
            objectName: "calc.lanes"
            readonly property bool merged: root.lanePlan.jobState === "done"
''')
sub(C, '''    onRunningMineChanged: Qt.callLater(function () { root.leadTo(4) })      // 始まった：④ の進み具合へ。終わった：④ が済みになり、帯の「結果を見る」''',
    '''    onRunningMineChanged: leadTimer.restart()      // 始まった：④ の進み具合へ。終わった：④ が済みになり、帯の「結果を見る」
    Timer { id: leadTimer; interval: 0; onTriggered: root.leadTo(4) }      // 並びが決まってから（画面と一緒に消える）''')
sub(C, '''                                  : "少ないイオンを試し撃ちして、標的の厚さが足りるかと、かかる時間を確かめます"''',
    '''                                  : "少ないイオン（30 個）で、標的の厚さが足りるかと、かかる時間を確かめます"''')
D = "srim_studio/qml/panes/EstimateDialog.qml"
sub(D, '''                    objectName: "estimateDialog.tips"''', '''                    objectName: "calc.tips"''')
sub(D, '''                    text: "少ないイオン（30 個）を試し撃ちして止まる深さを確かめ、このPCの速さと並列数ごとの速さを測ります。"''',
    '''                    text: "少ないイオン（30 個）を撃って止まる深さを確かめ、このPCの速さと並列数ごとの速さを測ります。"''')
sub(D, '''        Qt.callLater(function () { leadBtn.forceActiveFocus() });''', '''        focusLead.restart();''')
sub(D, '''        Qt.callLater(function () { closeBtn.forceActiveFocus() });''', '''        focusClose.restart();''')
sub(D, '''    function close() { phase = "hidden" }''', '''    function close() { phase = "hidden" }
    Timer { id: focusLead; interval: 0; onTriggered: leadBtn.forceActiveFocus() }
    Timer { id: focusClose; interval: 0; onTriggered: closeBtn.forceActiveFocus() }''')
U = "tests/test_ui_usability.py"
sub(U, '''    """計算の段の主ボタンは見積もる前から「実行」。押すとシーケンスに足して、そのバッチだけを走らせ、履歴に 1 行残る。"""''',
    '''    """計算の段の「実行」は見積もる前から押せる（R41 からは、見積もる前は「見積もる」が強調で「実行」は副ボタン）。
    押すとシーケンスに足して、そのバッチだけを走らせ、履歴に 1 行残る。"""''')
sub(U, '''    assert prim.property("text").startswith("実行") and prim.property("kind") == "primary"
    assert find(app_window, "calc.reestimate").property("text") == "見積もる"''',
    '''    assert prim.property("text").startswith("実行") and prim.property("kind") == "secondary"
    est = find(app_window, "calc.reestimate")
    assert est.property("text") == "見積もる" and est.property("kind") == "primary"     # 強調はいまの段（③）の 1 つだけ''')
M = "tests/test_ui_motion.py"
sub(M, '''    assert find(app, "estimateBar").property("animating") is True and find(app, "statusBusy").property("moving") is True''',
    '''    assert find(app, "estimateDialog.progress").property("animating") is True and find(app, "statusBusy").property("moving") is True''')
print("ok")
