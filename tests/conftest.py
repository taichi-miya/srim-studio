import faulthandler
import os
import subprocess
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# 初回のチュートリアルのダイアログは、そのダイアログのテストだけが出す（monkeypatch で "1" にする）
os.environ["SRIM_STUDIO_TUTORIAL_PROMPT"] = "0"
# 初回の言語選択の窓は出さない（そのテストだけが "1" にする）
os.environ["SRIM_STUDIO_LANGUAGE_PROMPT"] = "0"
# 言語の選択は出しておく（隠したときの動きは test_ui_language_hidden.py が環境変数を消して確かめる）
os.environ["SRIM_STUDIO_LANGUAGE_CHOICE"] = "1"
# 言語ごとの出し方（i18n.RELEASE）に関係なく 4 言語を出す（RELEASE を見るテストは環境変数を消す：test_language_release.py）
os.environ["SRIM_STUDIO_LANGUAGES"] = "all"
# 本物の利用者データ（%LOCALAPPDATA%\SRIMStudio）にはテストで触らない（R35）
_REAL_LOCALAPPDATA = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
_REAL_STUDIO_EXISTED = (_REAL_LOCALAPPDATA / "SRIMStudio").exists()

from fakes import FakeRunner, write_result
from srim_studio.core.trimin import Beam, Layer, TargetAtom, TrimInput


@pytest.fixture
def srim_dir() -> Path:
    p = os.environ.get("SRIM_STUDIO_SRIM_DIR")
    if not p:
        pytest.skip("SRIM が設定されていません")
    return Path(p)


@pytest.fixture
def sio2_input():
    def make(n_ions: int, seed: int) -> TrimInput:
        si = TargetAtom("Si", 14, 28.0855, 1 / 3, 37.0, 2.0, 4.7)
        o = TargetAtom("O", 8, 15.9994, 2 / 3, 50.0, 3.0, 2.0)
        layer = Layer("SiO2", 30000.0, 2.65, [si, o])
        return TrimInput(Beam("Si", 14, 27.977, 3000.0), [layer], n_ions, calc=1, seed=seed)
    return make


@pytest.fixture
def trim_processes():
    def count() -> int:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq TRIM.exe", "/FO", "CSV", "/NH"],
                             capture_output=True, text=True).stdout
        return sum(1 for ln in out.splitlines() if ln.lower().startswith('"trim.exe"'))
    return count


@pytest.fixture(autouse=True)
def _i18n_ja_strict(monkeypatch):
    """各テストは日本語・辞書に無いキーは例外、で始める。"""
    from srim_studio import i18n
    i18n.set_language("ja")
    monkeypatch.setenv("SRIM_I18N_STRICT", "1")


@pytest.fixture
def en():
    """English で動かす。終わったら日本語へ戻す。"""
    from srim_studio import i18n
    i18n.set_language("en")
    yield
    i18n.set_language("ja")


@pytest.fixture
def fixture_locales():
    """テスト用のキーを入れた辞書（tests/fixtures/locales）を使う。終わったら本番の辞書に戻す。"""
    from srim_studio import i18n
    i18n.use_locales_dir(Path(__file__).parent / "fixtures" / "locales")
    yield
    i18n.use_locales_dir(None)


@pytest.fixture(autouse=True)
def _isolated_localappdata(tmp_path, monkeypatch):
    p = tmp_path / "localappdata"
    p.mkdir()
    monkeypatch.setenv("LOCALAPPDATA", str(p))
    from srim_studio.core.appdata import app_dir
    real = os.path.normcase(os.path.realpath(_REAL_LOCALAPPDATA / "SRIMStudio"))
    nd = os.path.normcase(os.path.realpath(app_dir()))
    assert not (nd == real or nd.startswith(real + os.sep)), app_dir()
    yield p
    assert (_REAL_LOCALAPPDATA / "SRIMStudio").exists() == _REAL_STUDIO_EXISTED, "本物の SRIMStudio を作った"


@pytest.fixture
def real_srim_dir() -> Path:
    p = os.environ.get("SRIM_REAL_DIR")
    if not p or not Path(p).is_dir():
        pytest.skip("実データの場所が設定されていません")
    return Path(p)


@pytest.fixture
def qml_env(qapp):
    """QML テストの共通設定：書体の登録、Qt メッセージの収集、止まったときの 90 秒ダンプ。"""
    import qt_helpers
    from srim_studio.app.qmlcheck import MessageLog, load_fonts
    load_fonts()
    log = MessageLog()
    log.install()
    faulthandler.dump_traceback_later(90, exit=True)
    try:
        yield log
    finally:
        faulthandler.cancel_dump_traceback_later()
        qt_helpers.close_all()
        log.uninstall()


@pytest.fixture
def atom_mini():
    from srim_studio.core.elements import load_atomdata
    return load_atomdata(Path(__file__).parent / "fixtures" / "ATOMDATA_mini")


@pytest.fixture
def make_result_dir(sio2_input):
    """アプリの出力と同じ並びの結果フォルダを合成データで作る（中身は fakes.write_result）。"""
    def make(base: Path, name: str) -> Path:
        return write_result(base, name, sio2_input(30000, 1))
    return make


def _build_backend(tmp_path, monkeypatch, atom_mini, srim_dir: str):
    from srim_studio.app import backend as bmod
    from srim_studio.core.config import Config
    from srim_studio.core.workspace import Workspace
    monkeypatch.delenv("SRIM_STUDIO_SRIM_DIR", raising=False)
    opened = []
    monkeypatch.setattr(bmod, "_open_path", opened.append)

    def no_dialog(*a, **k):
        raise AssertionError("ファイルダイアログを開いてはいけない")
    monkeypatch.setattr(bmod, "_dialog_folder", no_dialog)
    monkeypatch.setattr(bmod, "_dialog_file", no_dialog)
    monkeypatch.setattr(bmod, "_dialog_save", no_dialog)
    monkeypatch.setattr(bmod, "_dialog_confirm", no_dialog)
    monkeypatch.setattr(bmod, "find_candidates", lambda: [])   # 本物の Documents などを見ない
    ws = Workspace(tmp_path / "ws" / "workspace.json")
    ws.seed()
    cfg = Config(srim_dir=srim_dir, work_dir=str(tmp_path / "work"), out_dir=str(tmp_path / "out"), workers=2)
    b = bmod.Backend(ws, cfg, atom_mini, runner_factory=FakeRunner)
    b.opened = opened
    return b


@pytest.fixture
def backend(qapp, tmp_path, monkeypatch, atom_mini):
    return _build_backend(tmp_path, monkeypatch, atom_mini, "")


@pytest.fixture
def backend_fake(qapp, tmp_path, monkeypatch, atom_mini):
    """SRIM の検査を通る空の SRIM フォルダと、偽の Runner をつなげた Backend。"""
    from srim_studio.core.platform import SETUP_FILES
    srim = tmp_path / "srim"
    (srim / "Data").mkdir(parents=True)
    (srim / "SRIM-Setup").mkdir()
    (srim / "TRIM.exe").write_bytes(b"")
    (srim / "Data" / "ATOMDATA").write_bytes(b"")
    for f in SETUP_FILES:
        (srim / "SRIM-Setup" / f).write_bytes(b"")
    b = _build_backend(tmp_path, monkeypatch, atom_mini, str(srim))
    yield b
    b.run.shutdown(timeout=3)
