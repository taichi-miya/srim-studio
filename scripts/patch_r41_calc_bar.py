"""R41：3 計算の「見積もる」を下端の帯に置く（③ がいまの段の間は強調）。① を 1 行に詰める。1 回だけ走らせる。"""
from pathlib import Path

P = Path(__file__).resolve().parents[1] / "srim_studio" / "qml" / "views" / "CalcView.qml"
s = P.read_text(encoding="utf-8")


def sub(old, new):
    global s
    assert s.count(old) == 1, old[:80]
    s = s.replace(old, new)


# ① の説明を 1 行に。詳しい設定は同じ行の右
sub('''                            text: parent.code === 1 ? "損傷を式で見積もる。速い（dpa の比較・照射量の設計に）"
                                : parent.code === 2 ? "反跳原子の連鎖まで全部追う。数倍〜数十倍遅い"
                                : parent.code === 3 ? "いまは表面スパッタリング（詳しい設定で選んだモード）"
                                : "詳しい設定で選んだモード（番号 " + parent.code + "）"''',
    '''                            text: parent.code === 1 ? "損傷を式で見積もる・速い"
                                : parent.code === 2 ? "反跳原子の連鎖まで追う・数倍〜数十倍遅い"
                                : parent.code === 3 ? "いまは表面スパッタリング（詳しい設定で選んだ）"
                                : "詳しい設定で選んだモード（番号 " + parent.code + "）"''')
sub('''                        }
                    }
                }
                AppButton {
                    objectName: "calc.moreSettings"
                    kind: "quiet"; compact: true; icon: "sidebar"
                    text: "詳しい設定（ほかのモード・出力ファイル・シード）"
                    keys: ["Ctrl", "I"]
                    onClicked: backend.setInspectorShown(true)
                }
            }''', '''                        }
                    }
                    AppButton {
                        objectName: "calc.moreSettings"
                        y: 22
                        kind: "quiet"; compact: true; icon: "sidebar"
                        text: "詳しい設定"
                        keys: ["Ctrl", "I"]
                        onClicked: backend.setInspectorShown(true)
                    }
                }
                UiText {
                    width: parent.width; wrapMode: Text.Wrap
                    text: "ほかの計算モード（表面スパッタなど）・出力ファイル・シードは「詳しい設定」（右の欄）で変えます"
                    role: "caption"; muted: true
                }
            }''')
# ③ のボタンは帯へ。③ の中は根拠の一言と飛跡
sub('''                Row {
                    visible: !root.deg
                    spacing: Theme.space4
                    AppButton {
                        objectName: "calc.reestimate"
                        visible: root.runnable.length > 0 && root.runState === "idle" && !root.anyRunning
                        kind: root.phase3 === "now" ? "primary" : "secondary"
                        text: root.estimated ? "見積もり直す" : "見積もる"; keys: ["Ctrl", "E"]
                        onClicked: backend.run.estimate(root.ids(root.runnable))
                    }
                    MixedText {
                        objectName: "calc.estimateNote"
                        anchors.verticalCenter: parent.verticalCenter
                        text: root.runnable.length === 0 ? (root.est.trialText !== "" ? root.est.trialText + " から見積もりました" : "")
                            : root.est.missing.length > 0 ? (root.rows.length > 1 ? "まだ見積もっていないバッチがあります（" + root.est.missing.join("、") + "）"
                                                                                   : "初めての条件では 30 秒〜1 分ほど。2 回目からは数秒です")
                            : root.est.trialText + " から。所要 " + (root.est.totalText || "—") + "（並列数を変えても見積もり直さずに出し直します）"
                        role: "caption"; muted: true
                        maxWidth: Math.max(120, task3.body.width - 200)
                    }
                }''', '''                UiText {
                    objectName: "calc.estimateNote"
                    visible: !root.deg && text !== ""
                    width: parent.width; wrapMode: Text.Wrap
                    text: root.runnable.length === 0 ? (root.est.trialText !== "" ? root.est.trialText + " から見積もりました" : "")
                        : root.est.missing.length > 0 ? (root.rows.length > 1 ? "まだ見積もっていないバッチがあります（" + root.est.missing.join("、") + "）。" : "")
                                                        + "右下の「見積もる」（Ctrl+E）で始めます。初めての条件では 30 秒〜1 分ほど、2 回目からは数秒です"
                        : root.est.trialText + " から。並列数を変えても、見積もり直さずに所要を出し直します"
                    role: "caption"; muted: !(root.phase3 === "now")
                }''')
sub('''        AppButton {   // 複数のバッチを順に流したいときだけ使う
            objectName: "calc.addToSequence"''', '''        AppButton {   // ③ 見積もり：③ がいまの段の間は強調（ほかのときは副ボタン）
            objectName: "calc.reestimate"
            visible: !root.deg && root.runnable.length > 0 && root.runState === "idle" && !root.anyRunning
            kind: root.phase3 === "now" ? "primary" : "secondary"
            text: root.estimated ? "見積もり直す" : "見積もる"; keys: root.wide ? ["Ctrl", "E"] : []
            onClicked: backend.run.estimate(root.ids(root.runnable))
        }
        AppButton {   // 複数のバッチを順に流したいときだけ使う
            objectName: "calc.addToSequence"''')
P.write_text(s, encoding="utf-8")
print("ok")
