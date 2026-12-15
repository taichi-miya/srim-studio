"""スクロールできる所（Flickable・ListView・GridView）に AppScrollBar を付ける（feedback 40 行目）。何度走らせても同じ結果。

使い方: python scripts/add_scrollbars.py [--check]
  各ファイルの `import QtQuick` の下に `import QtQuick.Templates as T` を足し、対象の Flickable の `clip: true` の
  行の下に `T.ScrollBar.vertical: AppScrollBar {}`（横に回るものは .horizontal）を 1 行足す。レイアウトは変えない。
  --check は足りない所を数えるだけ（書き換えない）。新しいスクロールの場所を作ったら SITES に足す。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

QML = Path(__file__).resolve().parents[1] / "srim_studio" / "qml"
IMPORT = "import QtQuick.Templates as T"
# (ファイル, その要素を見分ける行の一部, 向き)。行の一部はファイルの中で 1 か所だけに当たるもの
SITES = [
    ("panes/CollectionPane.qml", 'objectName: "list"', "vertical"),
    ("panes/ExplorerStrip.qml", 'objectName: "explorerGrid"', "vertical"),
    ("panes/ExplorerStrip.qml", 'objectName: "list"', "vertical"),
    ("panes/HistoryPane.qml", "id: fl", "vertical"),
    ("panes/TopTabs.qml", "contentWidth: tabRow.width", "horizontal"),
    ("tutorial/TourOverlay.qml", "contentHeight: bodyCol.implicitHeight", "vertical"),
    ("views/AnalysisInspector.qml", "Flickable {", "vertical"),
    ("views/AnalysisView.qml", "id: flick", "vertical"),
    ("views/AnalysisView.qml", "id: flowScroll", "horizontal"),
    ("views/BeamInspector.qml", "Flickable {", "vertical"),
    ("views/BeamView.qml", "Flickable {", "vertical"),
    ("views/CalcInspector.qml", "Flickable {", "vertical"),
    ("views/CalcView.qml", "Flickable {", "vertical"),
    ("views/CompareView.qml", "Flickable {", "vertical"),
    ("views/DegraderEditor.qml", 'objectName: "degrader.pickList"', "vertical"),
    ("views/LibraryPanel.qml", 'objectName: "library.list"', "vertical"),
    ("views/LibraryPanel.qml", "contentHeight: detailCol.implicitHeight", "vertical"),
    ("views/MaterialInspector.qml", "Flickable {", "vertical"),
    ("views/MaterialView.qml", "id: flick", "vertical"),
    ("views/ResultInspector.qml", "Flickable {", "vertical"),
    ("views/SequenceView.qml", "Flickable {", "vertical"),
    ("views/SettingsView.qml", "Flickable {", "vertical"),
    ("views/TipsSettings.qml", "id: flick", "vertical"),
]
_OPEN = re.compile(r"^\s*(Flickable|ListView|GridView)\s*\{")


def _site(lines: list[str], key: str) -> int:
    """key の行が属する Flickable・ListView・GridView の開き括弧の行の番号。"""
    hits = [i for i, ln in enumerate(lines) if key in ln]
    if len(hits) != 1:
        raise SystemExit(f"「{key}」が {len(hits)} か所にあります")
    i = hits[0]
    while i >= 0 and not _OPEN.match(lines[i]):
        i -= 1
    if i < 0:
        raise SystemExit(f"「{key}」の Flickable が見つかりません")
    return i


def apply(check: bool) -> int:
    missing = 0
    by_file: dict[str, list[tuple[str, str]]] = {}
    for f, key, ori in SITES:
        by_file.setdefault(f, []).append((key, ori))
    for f, items in by_file.items():
        p = QML / f
        raw = p.read_bytes().decode("utf-8")
        nl = "\r\n" if "\r\n" in raw else "\n"
        lines = raw.split(nl)
        for key, ori in items:
            start = _site(lines, key)
            depth, end = 0, start
            for j in range(start, len(lines)):
                depth += lines[j].count("{") - lines[j].count("}")
                if depth == 0:
                    end = j
                    break
            body = lines[start:end + 1]
            want = f"T.ScrollBar.{ori}: AppScrollBar"
            if any(want in ln for ln in body):
                continue
            missing += 1
            clip = next((k for k in range(start, min(end, start + 20)) if lines[k].strip() == "clip: true"), None)
            if clip is None:
                raise SystemExit(f"{f}: 「{key}」の近くに clip: true がありません")
            indent = re.match(r"^\s*", lines[clip]).group()
            lines.insert(clip + 1, f"{indent}{want} {{}}")      # 横に付けると向きは自動で横になる
        if IMPORT not in lines:
            missing += 1
            k = lines.index("import QtQuick")
            lines.insert(k + 1, IMPORT)
        if not check:
            p.write_bytes(nl.join(lines).encode("utf-8"))
    print(("足りない所 " if check else "足した所 ") + str(missing))
    return 1 if check and missing else 0


if __name__ == "__main__":
    sys.exit(apply("--check" in sys.argv))
