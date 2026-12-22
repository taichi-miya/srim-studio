"""公開前の確認：リポジトリの文書・コードに、この PC 固有の絶対パスやメールアドレスが入っていないこと。
（docs/publication_checklist.md。例として使う架空のユーザー名 x・taro・太郎 は許す）"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIRS = ("docs", "scripts", "srim_studio", "tests", "mockups")
TOP = ("README.md", "README.en.md", "CHANGELOG.md", "pyproject.toml", "NOTICE", "THIRD_PARTY_NOTICES.md")
EXTS = {".py", ".md", ".json", ".qml", ".js", ".toml", ".txt", ".manifest", ""}
USER_PATH = re.compile(r"[A-Za-z]:(?:\\\\|\\|/)+Users(?:\\\\|\\|/)+([^\\/\s`\"'…]+)", re.I)
FAKE_USERS = {"x", "taro", "太郎"}
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")


def _files():
    for d in DIRS:
        for p in (ROOT / d).rglob("*"):
            if (p.is_file() and p.suffix.lower() in EXTS and "__pycache__" not in p.parts
                    and p.name != "sanitize_local_paths.py"):     # 置き換えの型そのもの（ユーザー名は入っていない）
                yield p
    for n in TOP:
        if (ROOT / n).is_file():
            yield ROOT / n


def test_no_local_user_paths_or_emails():
    bad = []
    for p in _files():
        text = p.read_text(encoding="utf-8", errors="replace")
        for m in USER_PATH.finditer(text):
            if m.group(1) not in FAKE_USERS and not m.group(1).startswith("<"):   # <名前> は目印
                bad.append(f"{p.relative_to(ROOT)}: {m.group(0)}")
        bad += [f"{p.relative_to(ROOT)}: {e}" for e in EMAIL.findall(text) if not e.endswith(("@example.com", "@users.noreply.github.com"))]
    assert not bad, "\n".join(bad[:20])
