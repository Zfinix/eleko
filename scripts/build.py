import json
import sys
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.transformPen import TransformPen

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "build"
NAMES = {".": "period", " ": "space"}


def gname(char):
    if char in NAMES:
        return NAMES[char]
    return char if char.isascii() and char.isalpha() else f"uni{ord(char):04X}"


def replay(pen, contours):
    for contour in contours:
        for op, data in contour:
            if op == "M":
                pen.moveTo(tuple(data))
            elif op == "L":
                pen.lineTo(tuple(data))
            elif op == "C":
                pen.curveTo(*[tuple(p) for p in data])
            elif op == "Q":
                pen.qCurveTo(*[tuple(p) for p in data])
        pen.closePath()


def build():
    data = json.loads((OUT / "outlines.json").read_text())
    order = [".notdef", "space"] + [gname(c) for c in data]
    fb = FontBuilder(1000, isTTF=False)
    fb.setupGlyphOrder(order)
    cmap = {32: "space"}
    charstrings, metrics = {}, {}
    empty = T2CharStringPen(500, None)
    charstrings[".notdef"] = empty.getCharString()
    metrics[".notdef"] = (500, 0)
    sp = T2CharStringPen(240, None)
    charstrings["space"] = sp.getCharString()
    metrics["space"] = (240, 0)
    for char, g in data.items():
        name = gname(char)
        cmap[ord(char)] = name
        bp = BoundsPen(None)
        replay(bp, g["contours"])
        xmin, _, xmax, _ = bp.bounds
        width = round(xmax - xmin + g["lsb"] + g["rsb"])
        pen = T2CharStringPen(width, None)
        replay(TransformPen(pen, (1, 0, 0, 1, g["lsb"] - xmin, 0)), g["contours"])
        charstrings[name] = pen.getCharString()
        metrics[name] = (width, g["lsb"])
    fb.setupCharacterMap(cmap)
    fb.setupCFF("AkwaDisplay-Bold", {"FullName": "Akwa Display Bold"}, charstrings, {})
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=900, descent=-250)
    fb.setupNameTable({
        "familyName": "Akwa Display",
        "styleName": "Bold",
        "copyright": "Copyright 2026 Chiziaruhoma Ogbonda",
        "version": "Version 0.2",
    })
    fb.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=900, usWinDescent=250, usWeightClass=700)
    fb.setupPost()
    otf = OUT / "AkwaDisplay-Bold.otf"
    fb.save(str(otf))
    print(f"wrote {otf}", file=sys.stderr)


if __name__ == "__main__":
    build()
