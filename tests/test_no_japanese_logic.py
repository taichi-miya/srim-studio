"""日本語の文字列に動きが依存するコードを戻させない（段 0 の歯止め）。"""
from pathlib import Path

from jp_logic_scan import scan

SRC = Path(__file__).resolve().parent.parent / "srim_studio"

# (ファイル, 行に含まれる目印, 理由)。日本語を「読む」所か、表示だけの所に限る
ALLOWED = [
    ("core/beamtext.py", "入射角|角度", "日本語入力の解釈（入射角・角度）"),
    ("core/beamtext.py", "|度)?", "日本語入力の解釈（入射角の度）"),
    ("core/beamtext.py", "_ANGLE = ", "日本語入力の解釈（n 度）"),
    ("core/beamtext.py", "価数", "日本語入力の解釈（価数）"),
    ("core/beamtext.py", r"\s*価", "日本語入力の解釈（n価）"),
    ("core/beamtext.py", "[°度]", "日本語入力の解釈（度）"),
    ("core/beamtext.py", "イオン", "日本語入力の解釈（○○イオン）"),
    ("core/tips.py", "_NUM = ", "貼り付けた日本語の通し番号（第・枚目）の解釈"),
    ("core/beamtext.py", "_SEP = ", "貼り付けた入力の区切り（、。）の解釈"),
    ("core/tips.py", "_BULLET = ", "貼り付けた日本語の箇条書き記号（・●）の解釈"),
    ("core/tips.py", "_CITE = ", "貼り付けた日本語の出典行の解釈"),
    ("core/ed/srim_usage.py", 'startswith("公称組成")', "同梱データ（日本語の status）を読み込み時に一度だけコードへ変える境界"),
    ("app/backend.py", '"yes", "はい")',"文字列で届いた真偽の入力に日本語の「はい」も受ける（入力の解釈）"),
    ("app/seqctl.py", 'startswith("新しいシーケンス")', "旧データの題から連番を引き継ぐ互換（Task 9）"),
    ("app/analysis_ctl.py", "split('（')", "規則名の短縮表示（表示のみ・4 冊目で規則の表示文を locales の短い名前へ移す）"),
    ("app/runctl.py", 'rstrip("。")', "通知文の句点を整える表示のみ"),
    ("tutorial/content.py", "FORBIDDEN", "チュートリアルの日本語の書き方の検査（5 冊目で言語ごとにする）"),
    ("tutorial/content.py", "(?<![種])", "同上（FORBIDDEN の続き）"),
    ("tutorial/content.py", "らの要約", "同上（FORBIDDEN の続き）"),
    ("tutorial/content.py", "あなた", "同上（FORBIDDEN の続き）"),
    ("tutorial/content.py", "_DUR = ", "チュートリアルの所要時間の書き方の検査（5 冊目で言語ごとにする）"),
    ("tutorial/content.py", "(?:秒|s|sec)$", "同上（所要時間）"),
]


def _allowed(rel: str, line: str) -> bool:
    return any(rel == f and mark in line for f, mark, _ in ALLOWED)


def test_no_japanese_string_logic():
    left = [h for h in scan(SRC) if not _allowed(h[0], h[2])]
    assert not left, "日本語の文字列に依存する判定が増えました（コード化するか、理由つきで ALLOWED へ）:\n" + "\n".join(
        f"{f}:{n}: {s}" for f, n, s in left)


def test_allowed_entries_are_not_stale():
    hits = scan(SRC)
    stale = [(f, m) for f, m, _ in ALLOWED if not any(h[0] == f and m in h[2] for h in hits)]
    assert not stale, f"ALLOWED に、もう当たらない項目があります: {stale}"


def test_scan_catches_the_forms():
    import tempfile
    hit = [  # 拾うべき行
        'if s == "完了": pass', 'if "完了" == s: pass', 'if s != "完了": pass', 'if "完了" != s: pass',
        'if (s === "完了") {}', 'if ("完了" === s) {}', 'if (s !== "完了") {}', 'if ("完了" !== s) {}',
        'x = "完" in s', 'x = s in ["完了", "失敗"]', 'x = s in ("完了",)', 'x = s in {"完了"}', 'x = s not in ("a", "完了")',
        'x = ["完了", "失敗"].indexOf(s)', 'x = s.indexOf("完了")', 'x = s.includes("完了")',
        'x = s.split("（")', 'x = s.replace("完了", "")',
        's.startswith("第")', 's.endswith(("第", "x"))', 's.startswith(("x", "第"))', 's.removeprefix("第")',
        'p = re.compile(r"価")', 'p = re.compile(rf"({n})価")',
        '  case "完了":',
    ]
    miss = ["# s == \"完了\"", 'if s == "done": pass', 's in ["a", "b"]', 'x = s.startswith(("a", "b"))']
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "a.py").write_text("\n".join(hit + miss) + "\n", encoding="utf-8")
        got = {n for _, n, _ in scan(Path(d))}
    assert got == set(range(1, len(hit) + 1)), sorted(set(range(1, len(hit) + 1)) ^ got)
