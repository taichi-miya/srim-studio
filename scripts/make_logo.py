"""SRIM Studio ロゴ（agy 案 A を清書）：SVG・PNG・ICO と確認シートを書き出す。

使い方: python make_srim_logo_final.py <出力フォルダ>
形は agy_A（角ばった 2 つの S が 2 か所で互い違いにくぐる）。くぐりの切れ目は塗り重ねでなく
QPainterPath の引き算で作るので、板なし・暗い地でもそのまま使える。SVG は塗りの path だけ。
"""
import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QGuiApplication, QImage, QPainter,
                           QPainterPath, QPainterPathStroker, QTransform)
from PySide6.QtSvg import QSvgRenderer

STROKE = 24.0     # 線の太さ（agy 案は 22）
RADIUS = 10.0     # 角の丸み（中心線）
GAP = 5.0         # くぐりのすき間（片側）
FIT = 196.0       # 板（240 角）の中で、長いほうの辺をこの長さにする
OFFSET = (50.0, 40.0)  # 2 つ目の S のずらし（縦は縦棒の半分＝交点が縦棒の真ん中に来る）
S1 = [(150, 40), (40, 40), (40, 120), (150, 120), (150, 200), (40, 200)]

PALETTES = {
    # 名前: (板, 1 つ目の S, 2 つ目の S)
    "icon":          ("#FFFFFF", "#15171A", "#2860EA"),
    "icon_black":    ("#15171A", "#FFFFFF", "#6B95FF"),
    "mark":          (None,      "#15171A", "#2860EA"),
    "mark_dark":     (None,      "#ECEEF0", "#6B95FF"),
}
ICO_SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]
LABEL_FONT = "Yu Gothic UI"


def rounded_polyline(pts, r=RADIUS):
    """折れ線の角を半径 r の四分円（3 次ベジェ近似）で丸めた中心線。"""
    k = 0.5523
    p = QPainterPath(QPointF(*pts[0]))
    for i in range(1, len(pts) - 1):
        (x0, y0), (x1, y1), (x2, y2) = pts[i - 1], pts[i], pts[i + 1]
        d1 = ((x1 - x0) / max(abs(x1 - x0), abs(y1 - y0)), (y1 - y0) / max(abs(x1 - x0), abs(y1 - y0)))
        d2 = ((x2 - x1) / max(abs(x2 - x1), abs(y2 - y1)), (y2 - y1) / max(abs(x2 - x1), abs(y2 - y1)))
        a = QPointF(x1 - d1[0] * r, y1 - d1[1] * r)
        b = QPointF(x1 + d2[0] * r, y1 + d2[1] * r)
        p.lineTo(a)
        p.cubicTo(QPointF(a.x() + d1[0] * r * k, a.y() + d1[1] * r * k),
                  QPointF(b.x() - d2[0] * r * k, b.y() - d2[1] * r * k), b)
    p.lineTo(QPointF(*pts[-1]))
    return p


def stroke(path, width):
    st = QPainterPathStroker()
    st.setWidth(width)
    st.setCapStyle(Qt.FlatCap)
    st.setJoinStyle(Qt.RoundJoin)
    return st.createStroke(path).simplified()


def square(cx, cy, half):
    p = QPainterPath()
    p.addRect(QRectF(cx - half, cy - half, 2 * half, 2 * half))
    return p


def mark_layers():
    """(1 つ目の S, 2 つ目の S) の塗り。交点 1 は 1 つ目が上、交点 2 は 2 つ目が上。"""
    dx, dy = OFFSET
    c1 = rounded_polyline(S1)
    c2 = rounded_polyline([(x + dx, y + dy) for x, y in S1])
    a, b = stroke(c1, STROKE), stroke(c2, STROKE)
    ga, gb = stroke(c1, STROKE + 2 * GAP), stroke(c2, STROKE + 2 * GAP)
    x1 = (S1[1][0] + dx, S1[2][1])   # 1 つ目の中の横棒 × 2 つ目の左の縦棒
    x2 = (S1[3][0], S1[3][1] + dy)   # 2 つ目の中の横棒 × 1 つ目の右の縦棒
    b = b.subtracted(ga.intersected(square(*x1, STROKE)))
    a = a.subtracted(gb.intersected(square(*x2, STROKE)))
    # 全体を板の中心へ寄せて縮める
    box = a.united(b).boundingRect()
    t = QTransform()
    t.translate(128, 128)
    s = FIT / max(box.width(), box.height())
    t.scale(s, s)
    t.translate(-box.center().x(), -box.center().y())
    return t.map(a), t.map(b)


def tile_path():
    p = QPainterPath()
    p.addRoundedRect(QRectF(8, 8, 240, 240), 52, 52)
    return p


def path_to_d(path):
    out, i, n = [], 0, path.elementCount()
    while i < n:
        e = path.elementAt(i)
        if e.type == QPainterPath.ElementType.MoveToElement:
            out.append(f"M{e.x:.2f} {e.y:.2f}")
            i += 1
        elif e.type == QPainterPath.ElementType.LineToElement:
            out.append(f"L{e.x:.2f} {e.y:.2f}")
            i += 1
        elif e.type == QPainterPath.ElementType.CurveToElement:
            c2, ep = path.elementAt(i + 1), path.elementAt(i + 2)
            out.append(f"C{e.x:.2f} {e.y:.2f} {c2.x:.2f} {c2.y:.2f} {ep.x:.2f} {ep.y:.2f}")
            i += 3
        else:
            i += 1
    return " ".join(out) + " Z"


def svg_for(palette):
    tile, c1, c2 = PALETTES[palette]
    a, b = mark_layers()
    parts = []
    if tile:
        parts.append(f'  <path fill="{tile}" d="{path_to_d(tile_path())}"/>')
    parts.append(f'  <path fill="{c1}" d="{path_to_d(a)}"/>')
    parts.append(f'  <path fill="{c2}" d="{path_to_d(b)}"/>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">\n'
            '  <title>SRIM Studio</title>\n' + "\n".join(parts) + "\n</svg>\n")


def render(svg: str, size: int, bg=None) -> QImage:
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(QColor(bg) if bg else Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, size, size))
    p.end()
    return img


def png_bytes(img: QImage) -> bytes:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(ba)


def write_ico(path: Path, images):
    """PNG 圧縮の項目を並べた ICO（Vista 以降の形式）。"""
    head = struct.pack("<HHH", 0, 1, len(images))
    entries, blobs, offset = b"", b"", 6 + 16 * len(images)
    for img in images:
        data = png_bytes(img)
        s = img.width()
        entries += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), offset)
        blobs += data
        offset += len(data)
    path.write_bytes(head + entries + blobs)


def sheet(svgs, out_png):
    bgs = [("#E6E8EB", "明るい地"), ("#0E0F11", "暗い地"), ("#FFFFFF", "白")]
    names = list(svgs)
    cell_w, row_h, pad = 560, 300, 24
    img = QImage(pad + cell_w * len(bgs), pad + row_h * len(names) + 40, QImage.Format_ARGB32)
    img.fill(QColor("#FFFFFF"))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setFont(QFont(LABEL_FONT, 12))
    for j, (bg, label) in enumerate(bgs):
        p.setPen(QColor("#15171A"))
        p.drawText(pad + j * cell_w, 30, label)
    for i, name in enumerate(names):
        y = 44 + i * row_h
        for j, (bg, _) in enumerate(bgs):
            x = pad + j * cell_w
            p.fillRect(x, y, cell_w - 20, 256 + 16, QColor(bg))
            p.drawImage(x + 8, y + 8, render(svgs[name], 256))
            p.drawImage(x + 280, y + 16, render(svgs[name], 48))
            p.drawImage(x + 340, y + 16, render(svgs[name], 32))
            p.drawImage(x + 384, y + 16, render(svgs[name], 24))
            p.drawImage(x + 420, y + 16, render(svgs[name], 16))
            z16 = render(svgs[name], 16, bg).scaled(128, 128, Qt.IgnoreAspectRatio, Qt.FastTransformation)
            z32 = render(svgs[name], 32, bg).scaled(128, 128, Qt.IgnoreAspectRatio, Qt.FastTransformation)
            p.drawImage(x + 280, y + 136, z32)
            p.drawImage(x + 412, y + 136, z16)
        p.setPen(QColor("#595E66"))
        p.drawText(pad, y + row_h - 12, name)
    p.end()
    img.save(str(out_png))


def main():
    out = Path(sys.argv[1])
    (out / "png").mkdir(parents=True, exist_ok=True)
    QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    global LABEL_FONT
    for f in ("C:/Windows/Fonts/YuGothM.ttc", "C:/Windows/Fonts/meiryo.ttc"):
        if Path(f).exists():
            fid = QFontDatabase.addApplicationFont(f)
            if fid >= 0:
                LABEL_FONT = QFontDatabase.applicationFontFamilies(fid)[0]
                break
    svgs = {}
    for name in PALETTES:
        svg = svg_for(name)
        svgs[name] = svg
        (out / f"srim_studio_{name}.svg").write_text(svg, encoding="utf-8")
        for s in (16, 32, 48, 64, 128, 256, 512, 1024):
            render(svg, s).save(str(out / "png" / f"srim_studio_{name}_{s}.png"))
    write_ico(out / "srim_studio.ico", [render(svgs["icon"], s) for s in ICO_SIZES])
    write_ico(out / "srim_studio_black.ico", [render(svgs["icon_black"], s) for s in ICO_SIZES])
    sheet(svgs, out / "確認シート.png")
    print("written to", out)


if __name__ == "__main__":
    main()
