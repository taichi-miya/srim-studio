"""CLI の出力が辞書を通る。言語は設定の language、設定ファイルが無ければ Windows の表示言語（言語の選択を開くまでは日本語）。"""
import ast
import json
from pathlib import Path

import pytest

from srim_studio import cli, i18n
from srim_studio.core.config import config_path

from i18n_residue_scan import has_japanese


def _config(**kw):
    p = config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(kw), encoding="utf-8")


@pytest.fixture(autouse=True)
def _no_srim_env(monkeypatch):
    monkeypatch.delenv("SRIM_STUDIO_SRIM_DIR", raising=False)
    yield
    i18n.set_language("ja")


def test_cli_language_from_config(monkeypatch, capsys):
    _config(language="en")
    monkeypatch.setattr(i18n, "detect_system_language", lambda: "ja")
    assert cli.main(["check"]) == 1
    assert capsys.readouterr().out.startswith("The SRIM location is not set")


def test_cli_is_japanese_until_choice_opens(monkeypatch, capsys):
    monkeypatch.delenv(i18n.CHOICE_ENV)
    monkeypatch.setattr(i18n, "CHOICE_OPEN", False)
    _config(language="en")
    monkeypatch.setattr(i18n, "detect_system_language", lambda: "ko")
    cli.main(["check"])
    assert capsys.readouterr().out.startswith("SRIM の場所が設定されていません。")


def test_cli_language_of_an_existing_user_who_has_not_chosen(monkeypatch, capsys):
    """設定ファイルはあるが言語は未選択（0.1.6・0.1.7 で入れた人）：これまで日本語だったので日本語。設定は書き換えない。"""
    _config(language="", workers=2)
    before = config_path().read_bytes()
    monkeypatch.setattr(i18n, "detect_system_language", lambda: "en")
    assert cli.main(["check"]) == 1
    assert capsys.readouterr().out.startswith("SRIM の場所が設定されていません。")
    assert config_path().read_bytes() == before


def test_cli_language_without_config_file(monkeypatch, capsys):
    monkeypatch.setattr(i18n, "detect_system_language", lambda: "en")
    cli.main(["check"])
    out = capsys.readouterr().out
    assert out and not has_japanese(out) and not config_path().exists()


def test_cli_japanese_config_unchanged(monkeypatch, capsys):
    _config(language="ja")
    monkeypatch.setattr(i18n, "detect_system_language", lambda: "en")
    cli.main(["check"])
    assert capsys.readouterr().out.startswith("SRIM の場所が設定されていません。--srim-dir か環境変数 SRIM_STUDIO_SRIM_DIR で指定してください。")


def test_cli_check_work_dir_english(tmp_path, monkeypatch, capsys):
    _config(language="en")
    monkeypatch.setattr(cli, "check_srim_dir", lambda p: [])
    monkeypatch.setattr(cli, "validate_work_dir", lambda w: [])
    assert cli.main(["check", "--srim-dir", str(tmp_path), "--work-dir", str(tmp_path / "w")]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out == [f"SRIM: {tmp_path} is usable.", f"Work folder: {tmp_path / 'w'} is usable."]


def test_cli_run_messages_english(tmp_path, monkeypatch, capsys):
    _config(language="en")
    monkeypatch.setattr(cli, "check_srim_dir", lambda p: [])
    b = tmp_path / "b.json"
    b.write_text("{x", encoding="utf-8")
    assert cli.main(["run", str(b), "--srim-dir", str(tmp_path)]) == 2
    assert capsys.readouterr().out.startswith("Cannot read the batch file: ")


def test_cli_help_english(capsys):
    _config(language="en")
    with pytest.raises(SystemExit):
        cli.main(["--help"])
    out = capsys.readouterr().out
    assert "Run SRIM-2013 in parallel and in batches" in out and not has_japanese(out)


def test_cli_durations():
    i18n.set_language("ja")
    assert cli._fmt_sec(3725) == "1時間2分" and cli._fmt_sec(125) == "2分5秒"
    i18n.set_language("en")
    assert cli._fmt_sec(3725) == "1 h 2 min" and cli._fmt_sec(125) == "2 min 5 s"


def test_cli_source_has_no_japanese_strings():
    """print の中も含めて、cli.py の文字列に日本語が無い（歯止めの検査は print を見ないので、ここで見る）。"""
    src = (Path(cli.__file__)).read_text(encoding="utf-8")
    tree = ast.parse(src)
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body and isinstance(n.body[0], ast.Expr)}
    left = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
            and has_japanese(n.value) and id(n) not in docs]
    assert not left, left
