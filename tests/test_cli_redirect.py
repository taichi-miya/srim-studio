"""CLI の出力をファイルやパイプに向けたとき：どの言語・どの文字コードでも落ちない。日本語・英語の出力のバイトは変えない。
本物の CLI を別のプロセスで動かす（run だけは、TRIM の代わりに偽の Runner をつなぐ）。"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from srim_studio import i18n
from srim_studio.core.batch import save_batch, sweep
from srim_studio.core.config import config_path
from srim_studio.core.materials import builtin_presets
from srim_studio.core.platform import SETUP_FILES

TESTS = Path(__file__).resolve().parent
ENCODINGS = ["cp932", "cp949", "cp936", "cp1252", "utf-8"]
FAKE_RUN = """import sys
from fakes import FakeRunner
from srim_studio import cli
class Runner(FakeRunner):
    no_draw_active, summary_path = True, None
cli.Runner = Runner
sys.exit(cli.main())"""


def _cli(lang, encoding, args, tmp_path, start=("-m", "srim_studio.cli")):
    config_path().parent.mkdir(parents=True, exist_ok=True)
    config_path().write_text(json.dumps({"language": lang}), encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONUTF8", "SRIM_STUDIO_SRIM_DIR")}
    env |= {"PYTHONIOENCODING": encoding, "PYTHONPATH": os.pathsep.join([str(TESTS.parent), str(TESTS)])}
    out, err = tmp_path / "out.txt", tmp_path / "err.txt"
    with out.open("wb") as o, err.open("wb") as e:
        code = subprocess.run([sys.executable, *start, *args], stdout=o, stderr=e, env=env, timeout=120).returncode
    return code, out.read_bytes(), err.read_bytes()


def _file_bytes(text, encoding):
    return (text + "\n").replace("\n", os.linesep).encode(encoding, "backslashreplace")


@pytest.mark.parametrize("encoding", ENCODINGS)
@pytest.mark.parametrize("lang", i18n.LANGUAGES)
def test_check_and_help_redirected(tmp_path, lang, encoding):
    code, out, err = _cli(lang, encoding, ["check"], tmp_path)
    assert (code, out, err) == (1, _file_bytes(i18n.t_in(lang, "cli.srim_not_set"), encoding), b"")
    code, out, err = _cli(lang, encoding, ["--help"], tmp_path)
    assert code == 0 and err == b"" and out.startswith(b"usage: srim-studio")


@pytest.mark.parametrize("lang, encoding", [("ja", "cp932"), ("ja", "utf-8"), ("ko", "cp949"), ("zh", "cp936"),
                                            *(("en", e) for e in ENCODINGS)])
def test_own_encoding_is_written_as_is(tmp_path, lang, encoding):
    _code, out, _err = _cli(lang, encoding, ["check"], tmp_path)
    assert out.decode(encoding).rstrip() == i18n.t_in(lang, "cli.srim_not_set")
    _code, out, _err = _cli(lang, encoding, ["--help"], tmp_path)
    assert "\\u" not in out.decode(encoding) and "\\x" not in out.decode(encoding)


def test_bad_option_redirected(tmp_path):
    code, out, err = _cli("ko", "cp932", ["check", "--정밀"], tmp_path)
    assert code == 2 and out == b"" and b"Traceback" not in err


@pytest.mark.parametrize("lang", i18n.LANGUAGES)
def test_run_redirected(tmp_path, lang):
    srim = tmp_path / "srim"
    (srim / "Data").mkdir(parents=True)
    (srim / "SRIM-Setup").mkdir()
    (srim / "TRIM.exe").write_bytes(b"")
    (srim / "Data" / "ATOMDATA").write_bytes((TESTS / "fixtures" / "ATOMDATA_mini").read_bytes())
    for f in SETUP_FILES:
        (srim / "SRIM-Setup" / f).write_bytes(b"")
    batch = tmp_path / "b.json"
    save_batch(batch, sweep([builtin_presets()[0]], "Si", [3000], 200, 1, 1000.0))
    args = ["run", str(batch), "--srim-dir", str(srim), "--work-dir", str(tmp_path / "work"), "--out-dir", str(tmp_path / "out")]
    code, out, err = _cli(lang, "cp932", args, tmp_path, start=("-c", FAKE_RUN))
    text = out.decode("cp932")
    assert b"Traceback" not in err, err.decode("cp932")
    assert code == 0, text
    # 走り始めてからの行（残り時間）と、終わりの行まで出ている
    for key in ("cli.remaining", "cli.job_done"):
        words = i18n.t_in(lang, key, time="@", name="@", out="@").split("@")
        head = max(words, key=len).strip().encode("cp932", "backslashreplace").decode("cp932")
        assert head and head in text, (key, head, text)
