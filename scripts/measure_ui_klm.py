"""代表の作業を本物のクリックとキーでたどり、手数（KLM）と的の難しさ（Fitts）を数える。

使い方: python scripts/measure_ui_klm.py 出力フォルダ
  offscreen・偽の Runner（SRIM は動かさない）。作業フォルダの初期状態（プリセットの材料・3 MeV Si のビーム）から始める。
  作業 A：SiO₂ に 3 MeV Si（K-P quick・既定のイオン数）を「実行」を押す直前まで
  作業 B：SiO₂ に 新しいビーム 2 MeV Au を作って、同じく「実行」直前まで
  1 手ごとに押した部品・大きさ・前の手からの距離を記録し、klm.json に書く。最後の「実行」は数えるが押さない。
KLM の値（Card, Moran & Newell）：K 0.28 s（ふつうの打鍵）・P 1.1 s・B 0.1 s（押して離すで BB 0.2）・H 0.4 s・M 1.35 s。
M（考える）は「次に何を押すか決める」ところに 1 つずつ置く（クリックごと・欄に打つ前）。
"""
from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "scripts")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_SCALE_FACTOR", "1")

import pytest  # noqa: E402

if __name__ != "__main__":
    from screenshot_ia2 import _atomdata  # noqa: E402  （LOCALAPPDATA が差し替えられる前に読む）
    from test_ui_shell import find, open_app, process  # noqa: E402,F401

K, P, BB, H, M = 0.28, 1.1, 0.2, 0.4, 1.35


class Trace:
    def __init__(self, app):
        self.app, self.steps, self.last, self.hand = app, [], None, "mouse"

    def _center(self, item):
        from PySide6.QtCore import QPointF
        p = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
        return p.x(), p.y()

    def _shown(self, it) -> bool:
        """的の中心が、窓の中かつ clip する親（回る領域）すべての中にあるか。"""
        from PySide6.QtCore import QPointF, QRectF
        c = it.mapToScene(QPointF(it.width() / 2, it.height() / 2))
        if not QRectF(0, 0, self.app.win.width(), self.app.win.height() - 32).contains(c):
            return False
        a = it.parentItem()
        while a is not None:
            if a.clip() and not a.mapRectToScene(QRectF(0, 0, a.width(), a.height())).contains(c):
                return False
            a = a.parentItem()
        return True

    def _scroll_into_view(self, it, name):
        """いちばん近い Flickable を回して的を見せる。手数は「スクロール」1 回（M＋P＋ホイール数回ぶんの P）。"""
        flick = it.parentItem()
        while flick is not None and flick.property("contentY") is None:
            flick = flick.parentItem()
        assert flick is not None, f"{name} が窓の外で、回せる親も無い"
        y_in = it.mapToItem(flick.property("contentItem"), 0, 0).y()
        before = flick.property("contentY")
        self.app.win.grabWindow().save(str(Path(os.environ["SRIM_UI_METRICS_DIR"]) / f"scroll_before_{name}_{len(self.steps)}.png"))
        flick.setProperty("contentY", max(0.0, y_in - flick.height() / 2))
        process(200)
        self.steps.append({"op": "scroll", "target": name, "why": "的が画面の下に隠れているので回す",
                           "scrolled_px": round(flick.property("contentY") - before), "klm": ["M", "P", "P"], "pressed": True})

    def click(self, name, why, press=True):
        from test_ui_shell import click
        it = find(self.app, name)
        assert it.isVisible() and it.isEnabled(), f"{name} が押せない"
        x, y = self._center(it)
        if not self._shown(it):                                      # 窓の外・回る領域の外（棚の裏など）→ 回して見せる
            self._scroll_into_view(it, name)
            x, y = self._center(it)
        w = min(it.width(), it.height())
        d = math.dist(self.last, (x, y)) if self.last else None
        ops = ["M", "P", "BB"] + (["H"] if self.hand == "keys" else [])
        self.hand = "mouse"
        self.steps.append({"op": "click", "target": name, "why": why, "w": round(it.width()), "h": round(it.height()),
                           "dist": None if d is None else round(d), "fitts_id": None if d is None else round(math.log2(d / w + 1), 2),
                           "klm": ops, "pressed": press})
        self.last = (x, y)
        if press:
            click(self.app, it)
            process(200)

    def key(self, seq, why):
        from test_ui_shell import key
        ops = ["M"] + (["H"] if self.hand == "mouse" else []) + ["K"] * len(seq.split("+"))
        self.hand = "keys"
        self.steps.append({"op": "key", "target": seq, "why": why, "klm": ops, "pressed": True})
        key(self.app, seq)
        process(200)

    def type(self, name, text, why, enter=True):
        """欄を押して、全部選んで打ち、Enter（enter=False なら打つだけ）。"""
        from PySide6.QtCore import QCoreApplication, QEvent, Qt
        from PySide6.QtGui import QKeyEvent
        from PySide6.QtTest import QTest
        self.click(name, why + "（欄を押す）")
        shifts = sum(c.isupper() for c in text)                      # 大文字は Shift も 1 打
        ops = ["H"] + ["K"] * (2 + len(text) + shifts + (1 if enter else 0))   # Ctrl+A（2 打）・文字・Enter
        self.hand = "keys"
        self.steps.append({"op": "type", "target": name, "why": why, "text": text, "klm": ops, "pressed": True})
        QTest.keyClick(self.app.win, Qt.Key_A, Qt.ControlModifier)
        for ch in text:                                               # 大文字小文字をそのまま渡す（QTest は小文字にする）
            for kind in (QEvent.KeyPress, QEvent.KeyRelease):
                QCoreApplication.sendEvent(self.app.win, QKeyEvent(kind, 0, Qt.NoModifier, ch))
        if enter:
            QTest.keyClick(self.app.win, Qt.Key_Return)
        process(300)

    def summary(self, minimum_ops: int) -> dict:
        val = {"K": K, "P": P, "BB": BB, "H": H, "M": M}
        ops = [o for s in self.steps for o in s["klm"]]
        clicks = sum(1 for s in self.steps if s["op"] == "click")
        keys = sum(o == "K" for o in ops)
        ids = [s["fitts_id"] for s in self.steps if s.get("fitts_id") is not None]
        return {"steps": self.steps, "clicks": clicks, "keystrokes": keys, "decisions_M": ops.count("M"),
                "hand_switches_H": ops.count("H"), "klm_seconds": round(sum(val[o] for o in ops), 1),
                "fitts_id_sum": round(sum(ids), 1), "fitts_id_max": max(ids) if ids else None,
                "mouse_travel_px": sum(s["dist"] or 0 for s in self.steps if s["op"] == "click"),
                "minimum_ops": minimum_ops, "ops_per_minimum": round((clicks + sum(1 for s in self.steps if s["op"] != "click")) / minimum_ops, 2)}


@pytest.fixture
def fresh(qapp, tmp_path, monkeypatch, open_app, qml_env):
    import conftest

    from srim_studio.core.platform import SETUP_FILES
    srim = tmp_path / "srim"
    (srim / "Data").mkdir(parents=True)
    (srim / "SRIM-Setup").mkdir()
    (srim / "TRIM.exe").write_bytes(b"")
    (srim / "Data" / "ATOMDATA").write_bytes(b"")
    for f in SETUP_FILES:
        (srim / "SRIM-Setup" / f).write_bytes(b"")
    b = conftest._build_backend(tmp_path, monkeypatch, _atomdata(), str(srim))
    b._cfg.workers = 16
    app = open_app(b)
    app.backend = b
    yield app
    b.run.shutdown(timeout=3)


def _sio2(b):
    return next(m.id for m in b.ws.materials.values() if m.name == "SiO2")


def _pick_sio2(t, app, b):
    """棚に SiO₂ が見えていれば押す。見えていなければ検索欄に打ってから押す。"""
    name = "row." + _sio2(b)
    try:
        visible = find(app, name).isVisible()
    except AssertionError:
        visible = False
    if not visible:
        t.type("search", "SiO2", "棚に無いので材料を検索", enter=False)
    t.click(name, "材料 SiO₂ を選ぶ")
    assert _sio2(b) in b._sel["material"]


def _state(app):
    b = app.backend
    texts = {}
    for n in ("calc.primary", "calc.addToSequence", "seq.runAll", "seq.estimate"):
        try:
            it = find(app, n)
            texts[n] = {"text": it.property("text"), "visible": it.isVisible(), "enabled": it.isEnabled()}
        except AssertionError:
            pass
    return {"step": b.step, "calcs": len(b.ws.calcs), "texts": texts}


def _finish_to_run(t, app, log):
    """計算の段から「実行」直前まで。主ボタンの文言で道を選ぶ。"""
    log.append(("計算の段", _state(app)))
    if (find(app, "calc.primary").property("text") or "").startswith("実行"):    # 計算の段で実行できる版
        t.click("calc.primary", "実行（主ボタン）", press=False)
        return
    t.click("calc.addToSequence", "シーケンスへ（主ボタン）")
    log.append(("シーケンスの段", _state(app)))
    run = find(app, "seq.runAll")
    if not run.isEnabled():
        t.click("seq.estimate", "見積もる（実行の前に要る）")
        log.append(("見積もり後", _state(app)))
    t.click("seq.runAll", "すべて実行", press=False)


def _write(name, data):
    out = Path(os.environ["SRIM_UI_METRICS_DIR"])
    out.mkdir(parents=True, exist_ok=True)
    f = out / "klm.json"
    allr = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    allr[name] = data
    f.write_text(json.dumps(allr, ensure_ascii=False, indent=1), encoding="utf-8")


def test_start_screen(fresh):
    """起動したての画面と、押せる札の名前（作業の入口の確かめ）。"""
    from srim_studio.app.qmlcheck import walk
    app, b = fresh, fresh.backend
    names = [it.objectName() for it in walk(app.root) if it.isVisible() and it.objectName().startswith(("row.", "preset.", "lib."))]
    out = Path(os.environ["SRIM_UI_METRICS_DIR"])
    app.win.grabWindow().save(str(out / "0_start_1440x900.png"))
    _write("start", {"step": b.step, "kind": b.currentKind, "cards": names,
                     "materials": {m.id: m.name for m in b.ws.materials.values()}})


def test_task_a_mouse(fresh):
    app, b = fresh, fresh.backend
    t, log = Trace(app), []
    _pick_sio2(t, app, b)
    t.click("material.pickBeam", "次へ：ビーム")
    assert b.step == 1
    log.append(("ビームの段", {"selected_beams": list(b._sel["beam"])}))
    t.click("beam.makeCalc", "次へ：バッチを作る（3 MeV Si は最初から選ばれている）")
    _finish_to_run(t, app, log)
    _write("A_mouse", {**t.summary(minimum_ops=3), "log": log})


def test_task_a_keys(fresh):
    app, b = fresh, fresh.backend
    t, log = Trace(app), []
    _pick_sio2(t, app, b)
    t.key("Ctrl+Return", "次へ：ビーム")
    t.key("Ctrl+Return", "次へ：計算")
    log.append(("計算の段", _state(app)))
    if (find(app, "calc.primary").property("text") or "").startswith("実行"):    # 計算の段で実行できる版
        t.key("Ctrl+Return", "実行")
    else:
        t.key("Ctrl+Return", "シーケンスへ")
        log.append(("シーケンスの段", _state(app)))
        if not find(app, "seq.runAll").isEnabled():
            t.key("Ctrl+E", "見積もる")
        t.key("Ctrl+R", "実行")
    process(500)
    assert b.run.state != "idle" or any(c.state != "draft" for c in b.ws.calcs.values()), "キーで実行が始まらない"
    log.append(("実行キーの後", {"run_state": b.run.state, "calc_states": [c.state for c in b.ws.calcs.values()],
                                "runs": len(b.ws.runs)}))
    _write("A_keys", {**t.summary(minimum_ops=3), "log": log})


def test_task_a_repeat(fresh):
    """2 回目以降：SiO₂ を前に使ったことがある（使った順で棚の先頭に来る）。"""
    app, b = fresh, fresh.backend
    from datetime import datetime
    b.ws.materials[_sio2(b)].used_at = datetime.now().isoformat(timespec="seconds")
    b._refresh()
    process(300)
    t, log = Trace(app), []
    _pick_sio2(t, app, b)
    log.append(("検索したか", {"searched": any(s["target"] == "search" for s in t.steps)}))
    t.click("material.pickBeam", "次へ：ビーム")
    t.click("beam.makeCalc", "次へ：バッチを作る")
    _finish_to_run(t, app, log)
    _write("A_repeat", {**t.summary(minimum_ops=3), "log": log})


def test_task_b_new_beam(fresh):
    app, b = fresh, fresh.backend
    t, log = Trace(app), []
    _pick_sio2(t, app, b)
    t.click("material.pickBeam", "次へ：ビーム")
    t.click("beam.new", "新しいビーム（Si 3 MeV ができる）")
    t.type("beam.ion", "Au", "イオンを Au に")
    t.type("beam.energy", "2", "エネルギーを 2 MeV に")
    bm = next(x for x in b.ws.beams.values() if x.ion == "Au")
    log.append(("新しいビーム", {"ion": bm.ion, "energy_keV": bm.energy_keV, "selected": list(b._sel["beam"])}))
    t.click("beam.makeCalc", "次へ：バッチを作る")
    log.append(("バッチを作った後", {"step": b.step, "calcs": len(b.ws.calcs)}))
    if b.step != 2:
        app.win.grabWindow().save(str(Path(os.environ["SRIM_UI_METRICS_DIR"]) / "B_after_makeCalc.png"))
        _write("B_new_beam_stuck", {**t.summary(minimum_ops=5), "log": log})
        raise AssertionError("バッチを作るを押しても計算の段へ進まない")
    _finish_to_run(t, app, log)
    _write("B_new_beam", {**t.summary(minimum_ops=5), "log": log})


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    os.environ["SRIM_UI_METRICS_DIR"] = str(Path(sys.argv[1]).resolve())
    os.chdir(ROOT)
    return pytest.main([__file__, "-q", "-p", "conftest", "-p", "no:cacheprovider",
                        "-o", "python_files=measure_ui_klm.py", "--rootdir", str(ROOT)])


if __name__ == "__main__":
    raise SystemExit(main())
