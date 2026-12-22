import json
import os
from pathlib import Path

import pytest

from srim_studio import cli
from srim_studio.core.batch import save_batch, sweep
from srim_studio.core.materials import builtin_presets


@pytest.fixture(autouse=True)
def _japanese_system(monkeypatch):
    """CLI は設定に言語が無ければ Windows の表示言語で話す。この検査は日本語の Windows の利用者として動かす。"""
    from srim_studio import i18n
    monkeypatch.setattr(i18n, "detect_system_language", lambda: "ja")


def test_no_args_without_app(capsys, monkeypatch):
    monkeypatch.setitem(__import__("sys").modules, "srim_studio.app", None)
    assert cli.main([]) == 1
    assert "画面を開けません（PySide6 を読み込めません）" in capsys.readouterr().out


def test_check_reports_problems(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("SRIM_STUDIO_SRIM_DIR", raising=False)
    assert cli.main(["check", "--srim-dir", str(tmp_path)]) == 1
    assert "TRIM.exe が見つかりません" in capsys.readouterr().out


def test_check_without_srim_dir(capsys, monkeypatch):
    monkeypatch.delenv("SRIM_STUDIO_SRIM_DIR", raising=False)
    assert cli.main(["check"]) == 1
    assert "SRIM" in capsys.readouterr().out


def test_run_rejects_invalid_batch(tmp_path, capsys, monkeypatch):
    srim = tmp_path / "srim"
    (srim / "Data").mkdir(parents=True)
    (srim / "TRIM.exe").write_bytes(b"")
    (srim / "Data" / "ATOMDATA").write_bytes((Path(__file__).parent / "fixtures" / "ATOMDATA_mini").read_bytes())
    monkeypatch.setattr(cli, "check_srim_dir", lambda p: [])
    specs = sweep([builtin_presets()[0]], "Si", [3000], 0, 1, 1000.0)  # n_ions=0
    b = tmp_path / "b.json"
    save_batch(b, specs)
    assert cli.main(["run", str(b), "--srim-dir", str(srim)]) == 2
    assert "イオン数" in capsys.readouterr().out


@pytest.mark.srim
def test_run_real_srim(srim_dir, tmp_path, capsys, monkeypatch):
    b = tmp_path / "b.json"
    save_batch(b, sweep([builtin_presets()[0]], "Si", [3000], 200, 1, 30000.0))
    monkeypatch.setenv("SRIM_STUDIO_SRIM_DIR", str(srim_dir))
    assert cli.main(["run", str(b), "--workers", "2", "--out-dir", str(tmp_path / "out")]) == 0
    assert list((tmp_path / "out").glob("*_SiO2_Si_3MeV/merged/VACANCY.txt"))


@pytest.mark.srim
def test_estimate_only_real_srim(srim_dir, tmp_path, capsys, monkeypatch):
    b = tmp_path / "b.json"
    save_batch(b, sweep([builtin_presets()[0]], "Si", [3000], 2000, 1, 30000.0))
    monkeypatch.setenv("SRIM_STUDIO_SRIM_DIR", str(srim_dir))
    assert cli.main(["run", str(b), "--estimate-only", "--workers", "2", "--out-dir", str(tmp_path / "out")]) == 0
    out = capsys.readouterr().out
    assert "秒/イオン（1 本）" in out and "本同時で" in out and "合計 約" in out and "（上限 2 本）" in out
    assert not (tmp_path / "out").exists() or not list((tmp_path / "out").iterdir())   # 実行はしない
