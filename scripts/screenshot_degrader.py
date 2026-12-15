"""ディグレーダーの画面のスクリーンショット（offscreen、偽の Runner。SRIM は動かさない）。

使い方: python scripts/screenshot_degrader.py [出力フォルダ（既定 docs/screenshots）]
  degrader_{light,dark}_{beam,fractions,calc,analysis}.png を docs/screenshots（SRIM_STUDIO_SHOT_DIR で変更）に書く。
  元素のデータは SRIM_STUDIO_SRIM_DIR（無ければ %LOCALAPPDATA%\\SRIMStudio\\SRIM-2013）の ATOMDATA を読むだけ。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "scripts")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_SCALE_FACTOR", "2")

import pytest  # noqa: E402

if __name__ != "__main__":
    from test_ui_shell import open_app, process  # noqa: E402,F401

from screenshot_ia2 import _atomdata, _out, _wait  # noqa: E402

THEMES = ["light", "dark"]


def _shaped_runner():
    """見た目のための偽の Runner：He 3 MeV → Al 箔 → SiO₂ のそれらしい形（止まる深さは箔の厚さで浅くなる）。
    数値は物理の計算ではない（画面の見本用）。抜けたあとのエネルギーは実機の値の近く（3000 − 243 × t keV）。"""
    import numpy as np
    from test_app_degrader import DegFakeRunner

    class Shaped(DegFakeRunner):
        def start(self, jobs):
            self._state = "running"
            for j in jobs:
                d = self.out_dir / j.name
                m = d / "merged"
                m.mkdir(parents=True)
                foil = j.inp.layers[0].width_A / 1e4 if len(j.inp.layers) > 1 or j.events_only else 0.0
                e_out = max(0.0, 3000.0 - 243.0 * foil)
                if j.events_only:
                    rng = np.random.default_rng(1)
                    rows = "\r\n".join(f"T {i + 1:4d} 2 {max(1.0, e_out + rng.normal(0, 60)) * 1e3:.7E} 5E+04 0 0 1 0 0"
                                       for i in range(j.inp.n_ions))
                    (m / "TRANSMIT.txt").write_bytes(("== T ==\r\n" + rows + "\r\n").encode("latin-1"))
                    (m / "BACKSCAT.txt").write_bytes(b"== B ==\r\n")
                else:
                    target = sum(ly.width_A for ly in j.inp.layers)
                    hi = j.inp.plot_window_A[1] or target
                    z = np.arange(1, 101) * hi / 100
                    zu = (z - hi / 200) / 1e4
                    rp = foil + 10.5 * (e_out / 3000.0) ** 1.5
                    ion = np.exp(-0.5 * ((zu - rp) / 0.35) ** 2) / (0.35e-4 * np.sqrt(2 * np.pi))
                    vac = np.where(zu < rp, 2e-3 / (1 + (rp - zu) / 0.9), 2e-3 * np.exp(-0.5 * ((zu - rp) / 0.3) ** 2))
                    f = np.clip((np.minimum(z, target) - (z - hi / 100)) / (hi / 100), 0.0, 1.0)
                    v = "\r\n".join(f"{x:.6E} {a * w:.6E} {0.0:.6E}" for x, a, w in zip(z, vac, f))
                    r = "\r\n".join(f"{x:.6E} {a * w:.6E} 0.0000E+00" for x, a, w in zip(z, ion, f))
                    (m / "VACANCY.txt").write_bytes(("x\r\n" + v + "\r\n").encode("latin-1"))
                    (m / "RANGE.txt").write_bytes(("x\r\n" + r + "\r\n").encode("latin-1"))
                self._jobs.append({"id": j.id, "name": j.name, "state": "done", "out_dir": str(d), "error": None,
                                   "total_ions": j.inp.n_ions, "done_ions": j.inp.n_ions})
            self._state = "done"
    return Shaped


@pytest.fixture
def deg(qapp, tmp_path, monkeypatch, open_app):
    """He 3 MeV → SiO₂ に笠田研 18 穴ホイールを付けた状態。ディグレーダーの計算 1 本（偽の Runner）の結果つき。"""
    import conftest
    from srim_studio.core.platform import SETUP_FILES
    from srim_studio.core.workspace import BeamObj
    srim = tmp_path / "srim"
    (srim / "Data").mkdir(parents=True)
    (srim / "SRIM-Setup").mkdir()
    (srim / "TRIM.exe").write_bytes(b"")
    (srim / "Data" / "ATOMDATA").write_bytes(b"")
    for f in SETUP_FILES:
        (srim / "SRIM-Setup" / f).write_bytes(b"")
    b = conftest._build_backend(tmp_path, monkeypatch, _atomdata(), str(srim))
    ws = b.ws
    he = BeamObj("b-he3", "He", None, 3000.0)
    ws.beams[he.id] = he
    did = b.degraders.createFromPreset("kasada-18")
    b.degraders.attach(he.id, did)
    sio2 = next(m for m in ws.materials.values() if m.name == "SiO2")
    sio2.layers[0].width_um = 12.0
    b._runner_factory = _shaped_runner()
    cid = b.createCalcs([sio2.id], [he.id])[0]
    b.seq.addToSequence([cid])
    assert b.degraders.start(cid) == ""
    _wait(lambda: b.ws.calcs[cid].state == "done" and not b.degraders.busy())
    cid2 = b.createCalcs([sio2.id], [he.id])[0]
    b.seq.addToSequence([cid2])
    b._refresh()
    b.ids = {"he": he.id, "did": did, "sio2": sio2.id, "cid": cid, "cid2": cid2}
    b.select("material", sio2.id, "single")
    app = open_app(b)
    app.backend = b
    return app


def _shot(app, theme: str, name: str, h: int = 900) -> None:
    app.backend.themeMode = theme
    app.win.resize(1440, h)
    process(600)
    app.win.setProperty("noticeShown", False)
    process(100)
    assert app.win.grabWindow().save(str(_out() / f"degrader_{theme}_{name}.png"))


def _scroll_to(app, name):
    from PySide6.QtCore import QPointF
    from test_ui_shell import find
    it = find(app, name)
    p = it.parentItem()
    while p is not None and p.property("contentY") is None:
        p = p.parentItem()
    if p is not None:
        y = it.mapToItem(p.property("contentItem"), QPointF(0, 0)).y()
        p.setProperty("contentY", max(0.0, y - 16))
    process(200)


@pytest.mark.parametrize("theme", THEMES)
def test_shots(deg, theme, qml_env):
    b = deg.backend
    b.goToBeams()
    b.select("beam", b.ids["he"], "single")
    process(300)
    _shot(deg, theme, "beam", 1500)
    _scroll_to(deg, "beam.degraderSection")
    _shot(deg, theme, "editor", 1100)
    _scroll_to(deg, "degrader.addFoil")
    _shot(deg, theme, "ring", 1100)
    did = b.ids["did"]
    dup = b.degraders.duplicate(did)
    b.degraders.attach(b.ids["he"], dup)
    b.degraders.setMode(dup, "fractions")
    process(300)
    _scroll_to(deg, "beam.degraderSection")
    _shot(deg, theme, "fractions", 1100)
    b.degraders.attach(b.ids["he"], did)
    b.degraders.remove(dup)
    b.step = 2
    b.select("calc", b.ids["cid2"], "single")
    process(400)
    _shot(deg, theme, "calc", 1500)
    b.mode = "analysis"
    rid = next(r.id for r in b._results.values() if Path(r.path).name == "combined")
    b.openResult(rid, 0)
    b.analysis.setPhi("1e16")
    process(400)
    _scroll_to(deg, "analysis.degrader")
    _shot(deg, theme, "analysis", 1100)
    b.mode = "setup"
    assert qml_env.messages == []


def main() -> int:
    if len(sys.argv) > 1:
        os.environ["SRIM_STUDIO_SHOT_DIR"] = str(Path(sys.argv[1]).resolve())
    os.chdir(ROOT)
    return pytest.main([__file__, "-q", "-p", "conftest", "-p", "no:cacheprovider",
                        "-o", "python_files=screenshot_degrader.py", "--rootdir", str(ROOT), *sys.argv[2:]])


if __name__ == "__main__":
    sys.exit(main())
