"""画面の使い勝手の数え上げ（offscreen、偽の Runner。SRIM は動かさない）。

使い方: python scripts/measure_ui_metrics.py 出力フォルダ
  screenshot_ia2.py と同じ状態（2 層の被覆 SiO₂・シーケンス・履歴 3 件）を作り、
  準備の 4 段・ライブラリ・分析・設定を 1440×900 と最小の 1280×800 で開いて、見えている項目を数える。
  - 押せる的（MouseArea・TapHandler・入力欄）の数と大きさ（24 px・32 px 未満）
  - 見えている文字の数・12 px 未満の文字・省略（…）や切れで全部読めない文字
    （化学式の下付き上付き・ボタンの「選ぶ…」・回る領域の上下の端で隠れかけた文字は数えない）
  - 切り替え（Segmented・Toggle）の数、同じ文字列の繰り返し
  結果は metrics.json と、各画面の PNG（1 倍）。
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "scripts")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_SCALE_FACTOR", "1")

import pytest  # noqa: E402

if __name__ != "__main__":
    from screenshot_ia2 import ia2  # noqa: E402,F401
    from test_ui_shell import find, open_app, process  # noqa: E402,F401

SIZES = [(1440, 900), (1280, 800)]


def _out() -> Path:
    p = Path(os.environ["SRIM_UI_METRICS_DIR"])
    p.mkdir(parents=True, exist_ok=True)
    return p


def _cls(it) -> str:
    return it.metaObject().className().split("_QML")[0]


def _visible_rect(it, win_rect):
    from PySide6.QtCore import QRectF
    if not it.isVisible() or it.width() <= 0 or it.height() <= 0:
        return None, None
    op, a = 1.0, it
    while a is not None:
        op *= a.opacity()
        a = a.parentItem()
    if op < 0.05:
        return None, None
    full = it.mapRectToScene(QRectF(0, 0, it.width(), it.height()))
    r = full.intersected(win_rect)
    a = it.parentItem()
    while a is not None and not r.isEmpty():
        if a.clip():
            r = r.intersected(a.mapRectToScene(QRectF(0, 0, a.width(), a.height())))
        a = a.parentItem()
    return (None if r.isEmpty() else r), full


def _is_target(it) -> bool:
    if not it.isEnabled():
        return False
    if it.inherits("QQuickMouseArea"):
        b = it.property("acceptedButtons")
        return bool(b) and getattr(b, "value", b) != 0
    if it.inherits("QQuickTextInput") or it.inherits("QQuickTextEdit"):
        return not it.property("readOnly")
    return any(ch.metaObject().className().startswith("QQuickTapHandler") for ch in it.children())


def _label(it) -> str:
    """的の近くの文字（何の的かを人が読める程度に）。"""
    from srim_studio.app.qmlcheck import walk
    a = it
    for _ in range(3):
        if a is None:
            break
        texts = [t.property("text") for t in walk(a) if t.inherits("QQuickText") and t.isVisible() and (t.property("text") or "").strip()]
        if texts:
            return " ".join(texts)[:40]
        a = a.parentItem()
    return it.objectName() or _cls(it)


def _under(it, names) -> bool:
    a = it.parentItem()
    for _ in range(6):
        if a is None:
            return False
        if _cls(a) in names:
            return True
        a = a.parentItem()
    return False


def measure(app) -> dict:
    from PySide6.QtCore import QRectF
    from srim_studio.app.qmlcheck import walk
    win = app.win
    win_rect = QRectF(0, 0, win.width(), win.height())
    targets, seen = [], set()
    texts, truncated, small_text = [], [], []
    overflow_inputs, controls = [], Counter()
    for it in walk(win.contentItem()):
        vis, full = _visible_rect(it, win_rect)
        if vis is None:
            continue
        c = _cls(it)
        if c in ("Segmented", "Toggle", "AppButton", "NumberField", "TextField", "SearchField", "FlowSteps", "CoreSlider", "PeriodicTable"):
            controls[c] += 1
        if _is_target(it):
            key = (round(full.x()), round(full.y()), round(full.width()), round(full.height()))
            if key not in seen:
                seen.add(key)
                targets.append({"w": round(full.width(), 1), "h": round(full.height(), 1),
                                "x": key[0], "y": key[1], "label": _label(it)})
            if (it.inherits("QQuickTextInput")) and it.property("contentWidth") > it.width() + 1:
                overflow_inputs.append({"text": it.property("text"), "w": round(it.width()), "need": round(it.property("contentWidth"))})
        if it.inherits("QQuickText"):
            s = (it.property("text") or "").strip()
            if not s or s.startswith("<"):
                continue
            f = it.property("font")
            px = f.pixelSize() if f.pixelSize() > 0 else round(f.pointSizeF() * 96 / 72, 1)
            texts.append(s)
            if vis.height() < full.height() * 0.6:      # 回る領域の上下の端で隠れかけている（回せば読める）は数えない
                continue
            if px < 12 and not _under(it, ("MixedText", "SciNumber", "Quantity")):   # 化学式・指数の下付き上付きは除く
                small_text.append({"text": s[:40], "px": px})
            elided = bool(it.property("truncated")) or ("…" in s and not _under(it, ("AppButton",)))   # 「選ぶ…」は省略ではない
            cut = vis.width() < full.width() - 2
            if elided or cut:
                truncated.append({"text": s[:60], "how": "省略" if elided else "切れ",
                                  "x": round(full.x()), "y": round(full.y())})
    rep = Counter(texts)
    return {
        "targets": len(targets),
        "targets_lt24": [t for t in targets if min(t["w"], t["h"]) < 24],
        "targets_lt32": sum(1 for t in targets if min(t["w"], t["h"]) < 32),
        "target_list": targets,
        "texts": len(texts),
        "distinct_texts": len(rep),
        "small_text": small_text,
        "truncated": truncated,
        "overflow_inputs": overflow_inputs,
        "controls": dict(controls),
        "repeated": {k: v for k, v in rep.most_common() if v >= 3 and len(k) > 1},
    }


def regions_of(app) -> dict:
    """画面の骨格の領域（窓の座標）を部品の名前から取る。見た目（色・寸法）が変わっても同じ意味の領域を比べるため。"""
    from PySide6.QtCore import QRectF
    from srim_studio.app.qmlcheck import walk
    W, H = app.win.width(), app.win.height()
    rect = {}
    for it in walk(app.win.contentItem()):
        n = it.objectName()
        if n in ("history", "center", "inspector", "flowSteps", "schematic", "explorer", "actionBar") and it.isVisible() \
                and it.width() > 0 and n not in rect:
            r = it.mapRectToScene(QRectF(0, 0, it.width(), it.height()))
            rect[n] = [r.x(), r.y(), r.x() + r.width(), r.y() + r.height()]
    out = {"上端（タブ）": [0, 0, W, 40], "ステータスバー": [0, H - 32, W, H]}
    if "history" in rect:
        out["左の履歴"] = rect["history"]
    if "inspector" in rect:
        out["右のインスペクター"] = rect["inspector"]
    c = rect.get("center")
    if c:
        top = c[1]
        if "flowSteps" in rect:
            out["段の案内"] = [c[0], c[1], c[2], rect["flowSteps"][3]]
        if "schematic" in rect and "explorer" in rect:
            b = [rect["schematic"][1], rect["explorer"][3]]
            out["上の帯（模式図と棚）"] = [c[0], out.get("段の案内", [0, 0, 0, b[0]])[3], c[2], b[1] + 12]
            top = b[1] + 12
        bottom = c[3]
        if "actionBar" in rect:
            out["下端の帯（主ボタン）"] = [c[0], rect["actionBar"][1], c[2], rect["actionBar"][3]]
            bottom = rect["actionBar"][1]
        out["編集（中身）"] = [c[0], top, c[2], bottom]
    return {k: [round(v) for v in box] for k, box in out.items()}


def _record(app, name, results):
    for w, h in SIZES:
        app.win.setWidth(w)
        app.win.setHeight(h)
        process(500)
        app.win.setProperty("noticeShown", False)
        process(100)
        results[f"{name}@{w}x{h}"] = measure(app)
        results[f"{name}@{w}x{h}"]["regions"] = regions_of(app)
        app.win.grabWindow().save(str(_out() / f"{name}_{w}x{h}.png"))
    app.win.setWidth(1440)
    app.win.setHeight(900)
    process(200)


def test_metrics(ia2, qml_env):
    app, b = ia2, ia2.backend
    b.themeMode = "light"
    results: dict = {}
    b.step = 0
    b.select("material", b.ids["coat"], "single")
    _record(app, "1_material", results)
    # 密度の欄を押した状態（インスペクターが一時的に開く）。押した欄が横にどれだけ動くかも記録する
    from PySide6.QtCore import QRectF
    from test_ui_shell import click
    for w, h in SIZES:
        app.win.setWidth(w)
        app.win.setHeight(h)
        process(400)
        b.setInspectorShown(False)
        b.select("material", b.ids["coat"], "single")
        process(300)
        f = find(app, "material.density.0")
        before = f.mapRectToScene(QRectF(0, 0, f.width(), f.height()))
        click(app, f)
        process(400)
        after = f.mapRectToScene(QRectF(0, 0, f.width(), f.height()))
        key = f"1_material_peek@{w}x{h}"
        results[key] = measure(app)
        results[key]["regions"] = regions_of(app)
        results[key]["inspector_open"] = bool(b.inspectorShown)
        results[key]["field_shift_px"] = round(after.x() - before.x())
        app.win.grabWindow().save(str(_out() / f"1_material_peek_{w}x{h}.png"))
    b.setInspectorShown(False)
    app.win.setWidth(1440)
    app.win.setHeight(900)
    process(200)
    find(app, "explorer").setProperty("source", "library")
    _record(app, "1_library", results)
    find(app, "explorer").setProperty("source", "workspace")
    b.goToBeams()
    b.select("beam", b.ids["si3"], "single")
    _record(app, "2_beam", results)
    b.step = 2
    b.select("calc", b.ids["ids1"][1], "single")
    _record(app, "3_calc", results)
    b.step = 3
    _record(app, "4_sequence", results)
    h = b.seq.history
    b.openResult(h[0]["batches"][0]["resultId"], 0)
    b.analysis.setPhi("1e16")
    process(400)
    _record(app, "5_analysis", results)
    b.settingsRequested.emit()
    process(200)
    _record(app, "6_settings", results)
    (_out() / "metrics.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    os.environ["SRIM_UI_METRICS_DIR"] = str(Path(sys.argv[1]).resolve())
    os.chdir(ROOT)
    return pytest.main([__file__, "-q", "-p", "conftest", "-p", "no:cacheprovider",
                        "-o", "python_files=measure_ui_metrics.py", "--rootdir", str(ROOT)])


if __name__ == "__main__":
    raise SystemExit(main())
