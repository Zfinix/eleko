import math
from pathlib import Path

import pathops
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = Path(__file__).resolve().parent.parent
FONT = ROOT / "fonts" / "variable" / "Eleko[wght].ttf"
OUT = Path(__file__).resolve().parent / "vectors"
TILE = 600
INSTANCES = {}


def instance(weight):
    if weight not in INSTANCES:
        INSTANCES[weight] = instantiateVariableFont(TTFont(FONT), {"wght": weight})
    return INSTANCES[weight]


def circle(cx, cy, r):
    p = pathops.Path()
    pen = p.getPen()
    k = 0.5523 * r
    pen.moveTo((cx + r, cy))
    pen.curveTo((cx + r, cy + k), (cx + k, cy + r), (cx, cy + r))
    pen.curveTo((cx - k, cy + r), (cx - r, cy + k), (cx - r, cy))
    pen.curveTo((cx - r, cy - k), (cx - k, cy - r), (cx, cy - r))
    pen.curveTo((cx + k, cy - r), (cx + r, cy - k), (cx + r, cy))
    pen.closePath()
    return p


def stroked(points, width, closed=False, cap=pathops.LineCap.ROUND_CAP):
    p = pathops.Path()
    pen = p.getPen()
    pen.moveTo(points[0])
    for q in points[1:]:
        pen.lineTo(q)
    if closed:
        pen.closePath()
    else:
        pen.endPath()
    p.stroke(width, cap, pathops.LineJoin.ROUND_JOIN, 4)
    p.convertConicsToQuads()
    return p


def ring(cx, cy, r, w):
    pts = [(cx + r * math.cos(t), cy + r * math.sin(t)) for t in [i * math.pi / 60 for i in range(120)]]
    return stroked(pts, w, closed=True)


def rect(x, y, w, h):
    p = pathops.Path()
    pen = p.getPen()
    pen.moveTo((x, y))
    pen.lineTo((x + w, y))
    pen.lineTo((x + w, y + h))
    pen.lineTo((x, y + h))
    pen.closePath()
    return p


def spiral(cx, cy, r, turns, rot, w):
    pts = []
    for i in range(121):
        t = i / 120
        a = rot + t * turns * math.pi * 2
        rr = 5 + (r - 5) * t
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return [stroked(pts, w), circle(cx, cy, w * 0.9)]


def glyphs(text, x, y, size, weight, rotate=0.0):
    font = instance(weight)
    cmap = font.getBestCmap()
    gs = font.getGlyphSet()
    hmtx = font["hmtx"]
    names = [cmap[ord(c)] for c in text]
    total = sum(hmtx[n][0] for n in names)
    s = size / font["head"].unitsPerEm
    out = []
    pen_x = -total / 2
    c, si = math.cos(math.radians(rotate)), math.sin(math.radians(rotate))
    for n in names:
        p = pathops.Path()
        a, b, cc, d = s, 0, 0, -s
        e, f = pen_x * s, 0
        m = (a * c - b * si, a * si + b * c, cc * c - d * si, cc * si + d * c, e * c - f * si + x, e * si + f * c + y)
        gs[n].draw(TransformPen(p.getPen(glyphSet=gs), m))
        out.append(p)
        pen_x += hmtx[n][0]
    return out


def tile(shapes):
    union = pathops.Path()
    for shape in shapes:
        shape.simplify(fix_winding=True)
        x0, y0, x1, y1 = shape.bounds
        for dx in (-TILE, 0, TILE):
            for dy in (-TILE, 0, TILE):
                if x1 + dx <= 0.5 or x0 + dx >= TILE - 0.5 or y1 + dy <= 0.5 or y0 + dy >= TILE - 0.5:
                    continue
                shape.draw(TransformPen(union.getPen(), (1, 0, 0, 1, dx, dy)))
    union.simplify(fix_winding=True)
    return pathops.op(union, rect(0, 0, TILE, TILE), pathops.PathOp.INTERSECTION)


def svg(path):
    d = []
    for verb, pts in path:
        name = verb.name
        if name == "MOVE":
            d.append("M{:.2f} {:.2f}".format(*pts[0]))
        elif name == "LINE":
            d.append("L{:.2f} {:.2f}".format(*pts[0]))
        elif name == "CUBIC":
            d.append("C" + " ".join("{:.2f} {:.2f}".format(*q) for q in pts))
        elif name == "QUAD":
            d.append("Q" + " ".join("{:.2f} {:.2f}".format(*q) for q in pts))
        elif name == "CLOSE":
            d.append("Z")
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {TILE} {TILE}" width="{TILE}" height="{TILE}"><path d="{"".join(d)}" fill="#000"/></svg>\n'


def grid(step, offset, fn):
    out = []
    for y in range(offset, TILE, step):
        for x in range(offset, TILE, step):
            out += fn(x, y)
    return out


def dashed(y, length, gap, width, amp=0, period=50):
    out = []
    x = 0.0
    while x < TILE:
        a = x
        b = min(x + length, TILE + length)
        ya = y + (amp if (a // (period / 2)) % 2 else -amp) * 0 + (amp * math.sin(a / period * math.pi * 2) if amp else 0)
        yb = y + (amp * math.sin(b / period * math.pi * 2) if amp else 0)
        out.append(stroked([(a, ya), (b, yb)], width))
        x += length + gap
    return out


def rings():
    return [grid(150, 75, lambda x, y: [ring(x, y, 46, 8)]), grid(150, 75, lambda x, y: [ring(x, y, 23, 6)]), grid(150, 75, lambda x, y: [circle(x, y, 7)]) + grid(150, 0, lambda x, y: [circle(x, y, 6)])]


def seeds():
    return [grid(100, 0, lambda x, y: [circle(x + 25, y + 25, 10), circle(x + 75, y + 75, 10)]), grid(100, 0, lambda x, y: [circle(x + 75, y + 25, 4), circle(x + 25, y + 75, 4)])]


def spirals():
    return [grid(200, 0, lambda x, y: spiral(x + 50, y + 50, 36, 2.2, 0, 7)), grid(200, 0, lambda x, y: spiral(x + 150, y + 150, 36, 2.2, math.pi, 7))]


def starch():
    a, b, c = [], [], []
    for y in range(0, TILE, 120):
        a.append(stroked([(x, y + 30 + 16 * math.sin(x / 120 * math.pi * 2)) for x in range(0, TILE + 1, 4)], 9, cap=pathops.LineCap.BUTT_CAP))
        b.append(stroked([(x, y + 90 + 16 * math.sin(x / 120 * math.pi * 2)) for x in range(0, TILE + 1, 4)], 4, cap=pathops.LineCap.BUTT_CAP))
        c += [circle(x + 60, y + 60, 5) for x in range(0, TILE, 120)]
    return [a, b, c]


def crosses():
    return [grid(150, 0, lambda x, y: glyphs("×", x + 75, y + 118, 124, 700)), grid(150, 0, lambda x, y: [circle(x, y, 7)])]


def wordmark():
    return [grid(300, 0, lambda x, y: glyphs("Eleko", x + 150, y + 95, 64, 800)), grid(300, 0, lambda x, y: glyphs("Eleko", x, y + 245, 64, 300) + glyphs("Eleko", x + 300, y + 245, 64, 300))]


def tones():
    return [grid(200, 0, lambda x, y: glyphs("ẹ́", x + 55, y + 125, 96, 600)), grid(200, 0, lambda x, y: glyphs("ọ̀", x + 150, y + 80, 70, 300)), grid(200, 0, lambda x, y: glyphs("ụ́", x + 148, y + 180, 70, 800))]


def blocks():
    return [grid(200, 0, lambda x, y: glyphs("a", x + 55, y + 80, 76, 500) + glyphs("a", x + 145, y + 170 - 50, 76, 500, 180)), grid(200, 0, lambda x, y: glyphs("a", x + 145, y + 80 - 25, 76, 500, 90) + glyphs("a", x + 55, y + 170 - 25, 76, 500, 270))]


def oniko():
    def inner(x, y):
        out = [ring(x, y, 18, 6), circle(x, y, 7)]
        for i in range(8):
            t = i * math.pi / 4
            out.append(stroked([(x + 58 * math.cos(t), y + 58 * math.sin(t)), (x + 70 * math.cos(t), y + 70 * math.sin(t))], 3))
        return out
    return [grid(150, 75, lambda x, y: [ring(x, y, 52, 10)]), grid(150, 75, lambda x, y: [ring(x, y, 34, 7)]), grid(150, 75, inner)]


def alabere():
    layers = [[], [], []]
    for i, y in enumerate(range(15, TILE, 30)):
        if i % 4 == 3:
            layers[2] += dashed(y, 7, 6, 4, 9, 50)
        elif i % 2 == 0:
            layers[0] += dashed(y, 9, 6, 5)
        else:
            layers[1] += dashed(y, 4, 7, 3)
    return layers


def eleko_grid():
    lines, odd, even = [], [], []
    for j in range(3):
        for i in range(3):
            x, y = i * 200, j * 200
            cx, cy = x + 100, y + 100
            k = j * 3 + i
            out = odd if k % 2 else even
            if k == 0:
                out += spiral(cx, cy, 62, 2.6, 0, 9)
            elif k == 1:
                out += [circle(x + 40 + a * 40, y + 40 + b * 40, 6 if (a + b) % 2 else 11) for a in range(4) for b in range(4)]
            elif k == 2:
                out += glyphs("×", cx, cy + 52, 150, 700)
            elif k == 3:
                out += [ring(cx, cy, 66, 9), ring(cx, cy, 40, 9), circle(cx, cy, 13)]
            elif k == 4:
                out += [stroked([(x + 25 + t, y + 40 + n * 30 + 12 * math.sin(t / 150 * math.pi * 2)) for t in range(0, 151, 5)], 8) for n in range(5)]
            elif k == 5:
                out += glyphs("a", cx, cy + 44, 150, 600)
            elif k == 6:
                leaf = [(cx + 46 * math.sin(t) * math.sin(t / 2), y + 28 + 144 * t / (2 * math.pi)) for t in [n * 2 * math.pi / 80 for n in range(81)]]
                out += [stroked(leaf, 9), stroked([(cx - 46 * math.sin(t) * math.sin(t / 2), y + 28 + 144 * t / (2 * math.pi)) for t in [n * 2 * math.pi / 80 for n in range(81)]], 9), stroked([(cx, y + 40), (cx, y + 160)], 6)]
            elif k == 7:
                out += [circle(cx + 58 * math.cos(n * math.pi / 6), cy + 58 * math.sin(n * math.pi / 6), 9) for n in range(12)] + [circle(cx, cy, 20)]
            else:
                out += [rect(x + 22 + a * 39, y + 22 + b * 39, 39, 39) for a in range(4) for b in range(4) if (a + b) % 2]
    for v in (0, 200, 400):
        lines += [rect(v - 2.5, 0, 5, TILE), rect(0, v - 2.5, TILE, 5), rect(v + 8, 0, 2, TILE), rect(0, v + 8, TILE, 2)]
    return [lines, odd, even]


def bands():
    a = [circle(x, 40, 8) for x in range(15, TILE, 30)] + [rect(0, 292, TILE, 8), rect(0, 420, TILE, 8)] + [rect(x, 468, 8, 40) for x in range(10, TILE, 20)]
    b = [stroked([(x, 96 if (x // 30) % 2 else 144) for x in range(0, TILE + 31, 30)], 8)]
    for x in range(100, TILE, 200):
        b += glyphs("Eleko", x, 380, 54, 700)
    c = []
    for x in range(50, TILE, 100):
        c += spiral(x, 230, 34, 2.2, 0, 6)
    for x in range(25, TILE, 50):
        c += glyphs("×", x, 590, 60, 600)
    return [a, b, c]


PATTERNS = {
    "rings": rings, "seeds": seeds, "spirals": spirals, "starch": starch, "crosses": crosses,
    "wordmark": wordmark, "tones": tones, "blocks": blocks, "oniko": oniko, "alabere": alabere,
    "eleko-grid": eleko_grid, "bands": bands,
}


PALETTE = {
    "indigo": "#1f2a66", "deep": "#131a44", "starch": "#f2e9d4", "camwood": "#b5452b", "ochre": "#dba23a",
    "red": "#d6342b", "pink": "#ef8fb0", "coral": "#f26b4f", "green": "#2f7d4f", "cocoa": "#5a3522", "kola": "#8a2f3a",
}
COLOURWAYS = {
    "rings": ("pink", "red", "indigo", "ochre"),
    "seeds": ("red", "pink", "starch"),
    "spirals": ("ochre", "red", "indigo"),
    "starch": ("indigo", "pink", "ochre", "starch"),
    "crosses": ("starch", "red", "pink"),
    "wordmark": ("pink", "red", "indigo"),
    "tones": ("cocoa", "pink", "ochre", "starch"),
    "blocks": ("green", "pink", "ochre"),
    "oniko": ("indigo", "pink", "starch", "ochre"),
    "alabere": ("red", "starch", "pink", "ochre"),
    "eleko-grid": ("cocoa", "ochre", "pink", "starch"),
    "bands": ("pink", "red", "indigo", "green"),
}


BOARD = (1200, 400)


def billboard():
    w, h = BOARD
    word = glyphs("Eleko", w / 2 - 40, 262, 250, 800)
    tag = glyphs("Marks that carry meaning", w / 2 - 40, 330, 40, 400)
    trim = [circle(x, 30, 9) for x in range(20, w, 40)] + [circle(x, h - 30, 9) for x in range(20, w, 40)]
    trim += spiral(110, h / 2, 60, 2.6, 0, 10) + spiral(w - 110, h / 2, 60, 2.6, math.pi, 10)
    return [word, tag, trim]


def flat(shapes, w, h):
    union = pathops.Path()
    for shape in shapes:
        shape.simplify(fix_winding=True)
        shape.draw(union.getPen())
    union.simplify(fix_winding=True)
    return pathops.op(union, rect(0, 0, w, h), pathops.PathOp.INTERSECTION)


def framed(path, w, h):
    return svg(path).replace(f'viewBox="0 0 {TILE} {TILE}" width="{TILE}" height="{TILE}"', f'viewBox="0 0 {w} {h}" width="{w}" height="{h}"')


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "_frame.svg").write_text(svg(rect(0, 0, TILE, TILE)))
    for i, shapes in enumerate(billboard()):
        (OUT / f"billboard-{i}.svg").write_text(framed(flat(shapes, *BOARD), *BOARD))
    preview = ROOT / "site" / "present" / "vectors"
    preview.mkdir(parents=True, exist_ok=True)
    for name, fn in PATTERNS.items():
        layers = [tile(shapes) for shapes in fn()]
        colours = COLOURWAYS[name]
        body = f'<rect width="{TILE}" height="{TILE}" fill="{PALETTE[colours[0]]}"/>'
        for i, path in enumerate(layers):
            (OUT / f"{name}-{i}.svg").write_text(svg(path))
            body += svg(path).split(">", 1)[1].rsplit("</svg>", 1)[0].replace('fill="#000"', f'fill="{PALETTE[colours[i + 1]]}"')
        (preview / f"{name}.svg").write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {TILE} {TILE}" width="{TILE}" height="{TILE}">{body}</svg>\n')
        print(name, len(layers), "layers")


if __name__ == "__main__":
    main()
