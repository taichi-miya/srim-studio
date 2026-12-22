"""同梱の例題に Windows の読み取り専用の印が付いていても、練習の作業を作り直せる（読み取り専用の場所に置いた場合など）。"""
from __future__ import annotations

import shutil
import subprocess
import sys

import pytest

from srim_studio.tutorial import answers, sandbox

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="読み取り専用の印は Windows のもの")


def _attrib(flag: str, path) -> None:
    subprocess.run(["attrib", flag, str(path), "/S", "/D"], check=True, capture_output=True)
    subprocess.run(["attrib", flag, str(path), "/D"], check=True, capture_output=True)


@pytest.fixture
def readonly_examples(tmp_path, monkeypatch):
    src = tmp_path / "examples"
    a, b = src / answers.A_DIR.name, src / answers.B_DIR.name
    shutil.copytree(answers.A_DIR, a)
    shutil.copytree(answers.B_DIR, b)
    _attrib("+R", src)
    monkeypatch.setattr(sandbox, "A_DIR", a)
    monkeypatch.setattr(sandbox, "B_DIR", b)
    yield src
    _attrib("-R", tmp_path)


def test_reset_twice_from_readonly_examples(readonly_examples, tmp_path):
    d = tmp_path / "practice"
    for _ in range(3):                       # 初回の作成と、2 回のリセット
        ws = sandbox.create(d / "workspace.json", d / "results", False)
        assert ws.ui["tutorial"]["aliases"]["B.bundle"] == str(d / "results" / "example_B")
    assert (d / "results" / "example_A_kp").is_dir()


def test_reset_removes_a_readonly_copy_left_by_an_older_version(tmp_path):
    d = tmp_path / "practice"
    sandbox.create(d / "workspace.json", d / "results", False)
    _attrib("+R", d / "results")             # 直す前の版が作った、印つきの写し
    try:
        sandbox.create(d / "workspace.json", d / "results", False)
    finally:
        _attrib("-R", tmp_path)
