"""R41 の見た目の直し（1 回だけ）：① の詳しい設定を 1 行に・所要の 1 分未満・絵と左の列のすき間・中止の窓の文。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sub(path, old, new):
    p = ROOT / path
    s = p.read_text(encoding="utf-8")
    assert s.count(old) == 1, (path, old[:80])
    p.write_text(s.replace(old, new), encoding="utf-8")


C = "srim_studio/qml/views/CalcView.qml"
sub(C, '''                    AppButton {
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
                }''', '''                }
                AppButton {     // めったに使わない設定はインスペクター（右の欄）へ
                    objectName: "calc.moreSettings"
                    kind: "quiet"; compact: true; icon: "sidebar"
                    text: "詳しい設定（ほかのモード・出力ファイル・シード）"
                    keys: ["Ctrl", "I"]
                    onClicked: backend.setInspectorShown(true)
                }''')
sub(C, '''                                visible: root.est.totalMinutes >= 1''', '''                                visible: root.est.totalMinutes >= 1 && root.est.totalSec >= 60''')
sub(C, '''visible: root.est.totalMinutes === 0; y: 8; text: root.est.totalText || ""; role: "title" }''',
    '''visible: root.est.totalMinutes >= 0 && !(root.est.totalSec >= 60); y: 4; text: root.est.totalText || ""; role: "heading" }''')
sub(C, "        anchors.rightMargin: root.wide ? root.figW + Theme.space5 : 0",
    "        anchors.rightMargin: root.wide ? root.figW + Theme.space5 + Theme.space6 : 0     // 絵の下の文は絵より少し広く出るので、すき間を取る")
D = "srim_studio/qml/panes/EstimateDialog.qml"
sub(D, '''                UiText {
                    objectName: "estimateDialog.error"
                    width: parent.width; wrapMode: Text.Wrap''', '''                UiText {
                    objectName: "estimateDialog.error"
                    visible: root.phase === "failed"
                    width: parent.width; wrapMode: Text.Wrap''')
sub(D, '''                    title: "段"''', '''                    title: "手順"''')
print("ok")
