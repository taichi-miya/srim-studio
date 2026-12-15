"""PowerShell 7 から起動されても、Windows PowerShell 5.1 の呼び出しが 7 用の PSModulePath を受け継がない。"""
import os
import sys

import pytest

from srim_studio.core import platform as plat
from srim_studio.core import worker

PS7_PATH = r"C:\Users\x\Documents\PowerShell\Modules;c:\program files\powershell\7\Modules"


def test_powershell_env_drops_psmodulepath(monkeypatch):
    monkeypatch.setenv("PSModulePath", PS7_PATH)
    env = plat.powershell_env(SRIM_STUDIO_EXE="x.exe")
    assert not any(k.upper() == "PSMODULEPATH" for k in env)
    assert env["SRIM_STUDIO_EXE"] == "x.exe"
    assert env.get("PATH") == os.environ.get("PATH")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_signature_check_survives_ps7_module_path(monkeypatch):
    exe = plat.system32("WindowsPowerShell", "v1.0", "powershell.exe")  # Microsoft 署名つきの実在ファイル
    monkeypatch.setenv("PSModulePath", PS7_PATH + r";C:\Program Files\PowerShell\7\Modules")
    assert worker.verify_microsoft_signature(worker.Path(exe))
