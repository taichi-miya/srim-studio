"""R41：チュートリアル第 3 章の文言と目印を、計算の画面の段（③ 見積もり・④ 実行）と見積もりの窓に合わせる。1 回だけ。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "srim_studio" / "tutorial"


def sub(name, old, new):
    p = ROOT / name
    s = p.read_text(encoding="utf-8")
    assert s.count(old) == 1, (name, old[:80])
    p.write_text(s.replace(old, new), encoding="utf-8")


sub("anchors.json", ''' "calc.estimate": {"objectName": "calc.reestimate", "where": {"mode": "setup", "step": 2}},''',
    ''' "calc.estimate": {"objectName": "calc.reestimate", "where": {"mode": "setup", "step": 2}},
 "calc.estimateDialog": {"objectName": "estimateDialog.card", "where": {"mode": "setup", "step": 2}},''')
C = "chapters.json"
sub(C, '''{"id": "3-4", "kind": "operate", "minutes": 1.5, "anchors": ["calc.estimate"], "busy": true,''',
    '''{"id": "3-4", "kind": "operate", "minutes": 1.5, "anchors": ["calc.estimate", "calc.estimateDialog"], "busy": true,''')
sub(C, '''     "body": "本計算の前に、イオンを 30 個だけ撃って（試し撃ち）止まる深さを確かめ、この PC でかかる時間を見積もります。初めての条件では速さも測るので、1 分ほどかかります。",
     "checks": [{"text": "下の「見積もる」を押す（Ctrl+E でも）", "cond": "ev.estimate_started"},
                {"text": "試し撃ちの結果が出る（下の「見積もりの飛跡」）", "cond": "practice.preview.exists and practice.preview.target_um == 1.5 ± 0.0005",''',
    '''     "body": "計算の画面は ①〜④ の順に上から並び、いまは ③ 見積もりです。本計算の前に、イオンを 30 個だけ撃って（試し撃ち）止まる深さを確かめ、この PC でかかる時間を見積もります。初めての条件では速さも測るので、1 分ほどかかります。",
     "checks": [{"text": "右下の「見積もる」を押す（Ctrl+E でも）", "cond": "ev.estimate_started"},
                {"text": "試し撃ちの結果が出る（見積もりの窓の判定と、③ の「見積もりの飛跡」）", "cond": "practice.preview.exists and practice.preview.target_um == 1.5 ± 0.0005",''')
sub(C, '''     "look": ["待つ間、下の帯と画面のいちばん下の 1 行に、いま何をしているかと経過の秒が出ます"],''',
    '''     "look": ["待つ間は真ん中に見積もりの窓が出て、いまの手順・進み具合・経過と残りの秒が見えます（「中止」で止められます）"],''')
sub(C, '''{"id": "3-7", "kind": "operate", "minutes": 1.5, "anchors": ["setup.step:2", "calc.estimate"], "busy": true,''',
    '''{"id": "3-7", "kind": "operate", "minutes": 1.5, "anchors": ["setup.step:2", "calc.estimate", "calc.estimateDialog"], "busy": true,''')
sub(C, '''                {"text": "下の「見積もる」を押す", "cond": "ev.estimate_started"},''',
    '''                {"text": "右下の「見積もる」を押す", "cond": "ev.estimate_started"},''')
sub(C, '''     "body": "計算の画面の絵で、イオンが試料に入っていく様子が見えます。下の帯と画面のいちばん下の 1 行に、いま何をしているかと残り時間（秒まで）が出ます。",''',
    '''     "body": "計算の画面の絵で、イオンが試料に入っていく様子が見えます。④ 実行の段と画面のいちばん下の 1 行に、進み具合と残り時間（秒まで）が出ます。",''')
sub(C, '''     "look": ["絵の横の豆知識のカード（自動でめくれます。前・次のボタンでも）"]},''',
    '''     "look": ["④ の進み具合の下の豆知識のカード（自動でめくれます。前・次のボタンでも）"]},''')
print("ok")
