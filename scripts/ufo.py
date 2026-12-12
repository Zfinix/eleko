import json
import shutil
import sys
import unicodedata
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from fontTools import agl
from fontTools.designspaceLib import AxisDescriptor, DesignSpaceDocument, InstanceDescriptor, SourceDescriptor
from fontTools.ufoLib import UFOWriter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kern
from draw import ASC, CAP, T, XT

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "sources"
MASTERS = {"Light": 300, "Regular": 400, "ExtraBold": 800}
INSTANCES = {"Light": 300, "Regular": 400, "Medium": 500, "SemiBold": 600, "Bold": 700, "ExtraBold": 800}
CORE = ROOT / "sources" / "glyphset.nam"
VERSION = (1, 0)

NAMES = {
    " ": "space", " ": "uni00A0", ".": "period", "ı": "idotless", "ȷ": "jdotless",
    "̀": "gravecomb", "́": "acutecomb", "̂": "circumflexcomb", "̃": "tildecomb",
    "̄": "macroncomb", "̆": "brevecomb", "̇": "dotaccentcomb", "̈": "dieresiscomb",
    "̊": "ringcomb", "̋": "hungarumlautcomb", "̌": "caroncomb", "̒": "commaturnedabovecomb",
    "̣": "dotbelowcomb", "̦": "commaaccentcomb", "̧": "cedillacomb", "̨": "ogonekcomb",
    "−": "minus", "€": "euro", "ẞ": "Germandbls", "Đ": "Dcroat",
    "đ": "dcroat", "Ș": "Scommaaccent", "ș": "scommaaccent", "Ț": "Tcommaaccent",
    "ț": "tcommaaccent", "Ţ": "Tcedilla", "ţ": "tcedilla", "Ģ": "Gcommaaccent",
    "ģ": "gcommaaccent", "Ķ": "Kcommaaccent", "ķ": "kcommaaccent", "Ļ": "Lcommaaccent",
    "ļ": "lcommaaccent", "Ņ": "Ncommaaccent", "ņ": "ncommaaccent", "İ": "Idotaccent",
    "­": "softhyphen",
}

SPACING = {
    "`": "̀", "´": "́", "ˆ": "̂", "˜": "̃", "¯": "̄",
    "˘": "̆", "˙": "̇", "¨": "̈", "˚": "̊", "˝": "̋",
    "ˇ": "̌", "¸": "̧", "˛": "̨",
}
BELOW = {"̣", "̦", "̧", "̨", "̩", "̱"}
HORN = "̛"
BESIDE = {"́", "̀", "̉"}
COMMA_BELOW = set("GKLNRgklnr")
ASCENDERS = set("bdhklþħđ")
ALT_CARON = set("dlLt")
EXTRA = "ẸẹỌọṢṣỊịỤụṄṅǸǹḾḿĔĕĨĩĬĭĲĳĿŀŊŋŌōŎŏŖŗŜŝŢţŦŧŨũŬŭſƷǍǎǓǔǤǥǦǧǨǩǮǯǾǿȞȟʒʻẼẽ₹₦◌\u2028\u2029\u0329ʼƁɓƊɗƘƙƳƴƆɔƐɛƝɲƟɵǏǐǑǒỆệỘợ̱̂̉ƠơƯưẠạẢảẤấẦầẨẩẪẫẬậẮắẰằẲẳẴẵẶặẺẻẾếỀềỂểỄễỈỉỎỏỐốỒồỔổỖỗỚớỜờỞởỠỡỢợỦủỨứỪừỬửỮữỰựỴỵỶỷỸỹ"
MATH = "+−=<>×÷"
SOFT_DOTTED = {"i": "ı", "j": "ȷ", "į": "ı̨", "ị": "ı̣"}


def bezier(c, t):
    u = 1 - t
    return u**3 * c[0] + 3 * u * u * t * c[1] + 3 * u * t * t * c[2] + t**3 * c[3]


def gname(key):
    if len(key) > 1:
        return key
    if key in NAMES:
        return NAMES[key]
    if key.isascii() and key.isalpha():
        return key
    name = agl.UV2AGL.get(ord(key))
    if name and "." not in name:
        return name
    return f"uni{ord(key):04X}"


def codepoints():
    cps = []
    for line in CORE.read_text().splitlines():
        line = line.split("#")[0].strip()
        if line.startswith("0x"):
            cps.append(int(line, 16))
    return list(dict.fromkeys(cps + [ord(c) for c in EXTRA]))


def bounds(cs):
    pts = np.array([q for c in cs for seg in c for q in seg])
    return pts[:, 0].min(), pts[:, 1].min(), pts[:, 0].max(), pts[:, 1].max()


def band_x(cs, y0, y1, mode="mid"):
    pts = np.array([bezier([np.array(q) for q in seg], t) for c in cs for seg in c for t in np.linspace(0, 1, 9)])
    sel = pts[(pts[:, 1] >= y0) & (pts[:, 1] <= y1)]
    if not len(sel):
        sel = pts
    if mode == "max":
        return float(sel[:, 0].max())
    return float((sel[:, 0].min() + sel[:, 0].max()) / 2)


def build_glyphs(data, master):
    glyphs = {}
    for key, g in data.items():
        name = gname(key)
        cs = [[[tuple(int(round(v)) for v in q) for q in seg] for seg in c] for c in g["masters"][master]]
        uni = [ord(key)] if len(key) == 1 else []
        if g["lsb"] is None:
            glyphs[name] = SimpleNamespace(name=name, contours=cs, components=[], width=0, unicodes=uni, anchors=[], mark=True, key=key)
            continue
        xmin = bounds(cs)[0]
        dx = int(round(float(g["lsb"] - xmin)))
        cs = [[[(x + dx, y) for x, y in seg] for seg in c] for c in cs]
        width = int(round(float(bounds(cs)[2] + g["rsb"])))
        glyphs[name] = SimpleNamespace(name=name, contours=cs, components=[], width=width, unicodes=uni, anchors=[], mark=False, key=key)
    target = glyphs[gname("+")].width
    for ch in MATH:
        g = glyphs[gname(ch)]
        x0, _, x1, _ = bounds(g.contours)
        dx = int(round(float((target - (x1 - x0)) / 2 - x0)))
        g.contours = [[[(x + dx, y) for x, y in seg] for seg in c] for c in g.contours]
        g.width = target
    return glyphs


def top_of(key):
    if key in ASCENDERS:
        return ASC + 60
    if key.isupper() or key in "ÆŒÞÐƆƐƝƁƊƘƳƟ":
        return T + 60
    return XT + 20


def add_anchors(glyphs):
    for g in glyphs.values():
        if g.mark and g.key == HORN:
            g.anchors = [{"name": "_horn", "x": 0, "y": 0}]
            continue
        if g.mark:
            below = g.key in BELOW
            g.anchors = [{"name": "_bottom" if below else "_top", "x": 0, "y": 0 if below else XT}]
            if g.contours:
                x0, y0, x1, y1 = bounds(g.contours)
                g.anchors.append({"name": "bottom" if below else "top", "x": 0, "y": int(round(float(y0 - 30 if below else y1 + 30)))})
            continue
        if g.key == "◌":
            x0, y0, x1, y1 = bounds(g.contours)
            cx = int(round(float((x0 + x1) / 2)))
            g.anchors = [{"name": "top", "x": cx, "y": XT + 20}, {"name": "bottom", "x": cx, "y": 0}, {"name": "ogonek", "x": int(x1) - 40, "y": 0}, {"name": "horn", "x": int(x1) - 30, "y": XT - 60}]
            continue
        if len(g.key) != 1 or not g.contours or not unicodedata.category(g.key).startswith("L"):
            continue
        top = top_of(g.key)
        g.anchors = [
            {"name": "top", "x": int(round(band_x(g.contours, top - 140, top + 200))), "y": top},
            {"name": "bottom", "x": int(round(band_x(g.contours, -40, 120))), "y": 0},
            {"name": "ogonek", "x": int(round(band_x(g.contours, -40, 120, "max") - 40)), "y": 0},
        ]
        if g.key in "OoUu":
            y = T - 90 if g.key.isupper() else XT - 60
            g.anchors.append({"name": "horn", "x": int(round(band_x(g.contours, y - 30, y + 30, "max") - 30)), "y": y})
        if g.key in ALT_CARON:
            stem_top = {"t": XT + 170, "L": T}.get(g.key, ASC)
            g.anchors.append({"name": "caron", "x": int(round(band_x(g.contours, stem_top - 160, stem_top, "max") + 40)), "y": stem_top})


def anchor(g, name):
    return next(a for a in g.anchors if a["name"] == name)


def compose(glyphs):
    by_char = {g.key: g for g in glyphs.values() if len(g.key) == 1}
    made = []
    for cp in codepoints():
        ch = chr(cp)
        if ch in by_char or ch == " ":
            continue
        name = gname(ch)
        if ch in SPACING:
            mark = by_char[SPACING[ch]]
            x0, y0, x1, y1 = bounds(mark.contours)
            g = SimpleNamespace(name=name, contours=[], components=[(mark.name, 60 - x0, 0)], width=int(round(float(x1 - x0 + 120))), unicodes=[cp], anchors=[], mark=False, key=ch)
        elif ch in (" ",):
            g = SimpleNamespace(name=name, contours=[], components=[], width=240, unicodes=[cp], anchors=[], mark=False, key=ch)
        elif ch == "­":
            g = SimpleNamespace(name=name, contours=[], components=[(by_char["-"].name, 0, 0)], width=by_char["-"].width, unicodes=[cp], anchors=[], mark=False, key=ch)
        elif ch in "\u2028\u2029":
            g = SimpleNamespace(name=name, contours=[], components=[], width=0, unicodes=[cp], anchors=[], mark=False, key=ch)
        elif ch in "Ĳĳ":
            a, b = (by_char["I"], by_char["J"]) if ch == "Ĳ" else (by_char["i"], by_char["j"])
            g = SimpleNamespace(name=name, contours=[], components=[(a.name, 0, 0), (b.name, a.width, 0)], width=a.width + b.width, unicodes=[cp], anchors=[], mark=False, key=ch)
        elif ch in "Ŀŀ":
            b, dot = by_char[ch.translate(str.maketrans("Ŀŀ", "Ll"))], by_char["·"]
            x = 250 if ch == "Ŀ" else b.width - 20
            width = b.width if ch == "Ŀ" else x + dot.width
            g = SimpleNamespace(name=name, contours=[], components=[(b.name, 0, 0), (dot.name, x, 0)], width=width, unicodes=[cp], anchors=[], mark=False, key=ch)
        else:
            parts = unicodedata.normalize("NFD", ch)
            if len(parts) < 2:
                print("no recipe for", hex(cp), name)
                continue
            g = combine(by_char, name, ch, parts[0], list(parts[1:]), [cp])
        glyphs[name] = g
        made.append(name)
    for ch, plain in SOFT_DOTTED.items():
        if len(plain) > 1:
            name = gname(ch) + ".dotless"
            glyphs[name] = combine(by_char, name, name, plain[0], list(plain[1:]), [])
            made.append(name)
    i, j = by_char["ı"], by_char["ȷ"]
    glyphs["ij.dotless"] = SimpleNamespace(name="ij.dotless", contours=[], components=[(i.name, 0, 0), (j.name, by_char["i"].width, 0)], width=glyphs["ij"].width, unicodes=[], anchors=[], mark=False, key="ij.dotless")
    made.append("ij.dotless")
    return made


def combine(by_char, name, ch, base, marks, unicodes):
    if base in "ij" and any(m not in BELOW for m in marks):
        base = "ı" if base == "i" else "ȷ"
    b = by_char[base]
    comps = [(b.name, 0, 0)]
    stack_top = anchor(b, "top")
    stack_bottom = anchor(b, "bottom")
    stacked = sum(1 for mk in marks if mk not in BELOW and mk != HORN) >= 2
    if stacked and base.isupper():
        stack_top = {"x": stack_top["x"], "y": T + 20}
    prev = None
    for mk in marks:
        if mk == HORN:
            a = anchor(b, "horn")
            comps.append((by_char[mk].name, a["x"], a["y"]))
            continue
        if prev and prev[0] == "̂" and mk in BESIDE:
            comps.append((by_char[mk].name, prev[1] + (-200 if mk == "̀" else 190), prev[2] + 70))
            prev = None
            continue
        if mk == "̧" and base in COMMA_BELOW:
            mk = "̦"
        if ch == "ģ":
            mk = "̒"
        if mk == "̌" and base in ALT_CARON:
            a = anchor(b, "caron")
            comps.append(("caroncomb.alt", a["x"] - 10, a["y"] - 760 + 10))
            continue
        m = by_char[mk]
        if mk in BELOW:
            at = anchor(b, "ogonek") if mk == "̨" else stack_bottom
            comps.append((m.name, at["x"], at["y"]))
        else:
            dy = stack_top["y"] - XT
            comps.append((m.name, stack_top["x"], dy))
            prev = (mk, stack_top["x"], dy)
            stack_top = {"x": stack_top["x"], "y": dy + anchor(m, "top")["y"] - (25 if stacked else 0)}
    inherited = [dict(a) for a in b.anchors if a["name"] not in ("caron", "horn")]
    for a in inherited:
        if a["name"] == "top":
            a.update(x=int(stack_top["x"]), y=int(stack_top["y"]))
    return SimpleNamespace(name=name, contours=[], components=comps, width=b.width, unicodes=unicodes, anchors=inherited, mark=False, key=ch)


def full_bounds(glyphs, name, dx=0, dy=0):
    g = glyphs[name]
    boxes = []
    if g.contours:
        x0, y0, x1, y1 = bounds(g.contours)
        boxes.append((x0 + dx, y0 + dy, x1 + dx, y1 + dy))
    for base, cx, cy in g.components:
        box = full_bounds(glyphs, base, dx + cx, dy + cy)
        if box:
            boxes.append(box)
    if not boxes:
        return None
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


def kern_groups(glyphs):
    groups = {}
    for g in glyphs.values():
        base = g.components[0][0] if g.components and not g.contours and len(g.components) > 1 else g.name
        groups.setdefault(base, []).append(g.name)
    return {b: m for b, m in groups.items() if len(m) > 1}


def metrics(glyphs, order):
    boxes = [b for b in (full_bounds(glyphs, n) for n in order) if b]
    single = [full_bounds(glyphs, n) for n in order if sum(1 for c in glyphs[n].components if glyphs[c[0]].mark and glyphs[c[0]].key not in BELOW) < 2]
    top = int(np.ceil(max(b[3] for b in single if b) / 10) * 10)
    bottom = min(-280, int(np.floor(min(b[1] for b in boxes) / 10) * 10))
    return top, bottom


def write(glyphs, order, style, weight, top, bottom, pairs):
    out = SOURCES / f"Eleko-{style}.ufo"
    if out.exists():
        shutil.rmtree(out)
    writer = UFOWriter(out, formatVersion=3)
    info = SimpleNamespace(
        familyName="Eleko", styleName=style, styleMapFamilyName="Eleko" if style == "Regular" else f"Eleko {style}", styleMapStyleName="regular",
        versionMajor=VERSION[0], versionMinor=VERSION[1], unitsPerEm=1000,
        ascender=ASC, descender=-190, capHeight=T, xHeight=XT, italicAngle=0,
        copyright="Copyright 2026 The Eleko Project Authors (https://github.com/Zfinix/eleko)",
        openTypeNameDesigner="Chiziaruhoma Ogbonda", openTypeNameDesignerURL="https://github.com/Zfinix",
        openTypeNameManufacturer="Chiziaruhoma Ogbonda", openTypeNameManufacturerURL="https://github.com/Zfinix/eleko",
        openTypeNameLicense="This Font Software is licensed under the SIL Open Font License, Version 1.1. This license is available with a FAQ at: https://openfontlicense.org",
        openTypeNameLicenseURL="https://openfontlicense.org",
        openTypeOS2WeightClass=weight, openTypeOS2WidthClass=5, openTypeOS2Type=[], openTypeOS2VendorID="NONE",
        openTypeOS2Selection=[7, 8], openTypeOS2TypoAscender=top, openTypeOS2TypoDescender=bottom, openTypeOS2TypoLineGap=0,
        openTypeHheaAscender=top, openTypeHheaDescender=bottom, openTypeHheaLineGap=0,
        postscriptUnderlinePosition=-150, postscriptUnderlineThickness=50,
    )
    writer.writeInfo(info)
    gs = writer.getGlyphSet()
    for name in order:
        g = glyphs[name]

        def draw(pen, g=g):
            for c in g.contours:
                pen.beginPath()
                for seg in c:
                    pen.addPoint(tuple(seg[1]), None)
                    pen.addPoint(tuple(seg[2]), None)
                    pen.addPoint(tuple(seg[3]), "curve", smooth=False)
                pen.endPath()
            for base, dx, dy in g.components:
                pen.addComponent(base, (1, 0, 0, 1, int(round(float(dx))), int(round(float(dy)))))

        gs.writeGlyph(name, SimpleNamespace(width=g.width, unicodes=g.unicodes, anchors=g.anchors), draw)
    gs.writeContents()
    writer.writeLib({"public.glyphOrder": order, "public.postscriptNames": {}})
    writer.writeFeatures(features(glyphs))
    groups = kern_groups(glyphs)
    ufo_groups, kerning = {}, {}
    for b, members in groups.items():
        ufo_groups[f"public.kern1.{b}"] = members
        ufo_groups[f"public.kern2.{b}"] = members
    for (a, b), v in pairs.items():
        left = f"public.kern1.{a}" if a in groups else a
        right = f"public.kern2.{b}" if b in groups else b
        kerning[(left, right)] = v
    writer.writeGroups(ufo_groups)
    writer.writeKerning(kerning)
    writer.writeLayerContents()
    writer.close()


def features(glyphs):
    top = " ".join(g.name for g in glyphs.values() if g.mark and g.key not in BELOW)
    below = " ".join(g.name for g in glyphs.values() if g.mark and g.key in BELOW)
    soft = [gname(c) for c in SOFT_DOTTED] + ["ij"]
    dotless = [gname(c[0]) if len(c) == 1 else gname(k) + ".dotless" for k, c in SOFT_DOTTED.items()] + ["ij.dotless"]
    ccmp = (
        f"@MarkTop = [{top}];\n@MarkBelow = [{below}];\n"
        f"@SoftDotted = [{' '.join(soft)}];\n@SoftDottedless = [{' '.join(dotless)}];\n\n"
        "feature ccmp {\n"
        "  sub @SoftDotted' @MarkTop by @SoftDottedless;\n"
        "  sub @SoftDotted' @MarkBelow @MarkTop by @SoftDottedless;\n"
        "  sub @SoftDotted' @MarkBelow @MarkBelow @MarkTop by @SoftDottedless;\n"
        "} ccmp;\n\n"
    )
    return "languagesystem DFLT dflt;\nlanguagesystem latn dflt;\nlanguagesystem latn CAT;\n\n" + ccmp + "feature locl {\n  script latn;\n  language CAT;\n  sub l periodcentered' l by periodcentered.loclCAT;\n  sub L periodcentered' L by periodcentered.loclCAT.case;\n} locl;\n"


def master(data, style):
    glyphs = build_glyphs(data, style)
    add_anchors(glyphs)
    compose(glyphs)
    first = [".notdef", "space"]
    glyphs["space"] = SimpleNamespace(name="space", contours=[], components=[], width=240, unicodes=[32], anchors=[], mark=False, key=" ")
    order = first + [n for n in glyphs if n not in first]
    return glyphs, order


def designspace():
    doc = DesignSpaceDocument()
    doc.addAxis(AxisDescriptor(tag="wght", name="Weight", minimum=min(MASTERS.values()), default=MASTERS["Regular"], maximum=max(MASTERS.values())))
    for style, w in MASTERS.items():
        doc.addSource(SourceDescriptor(filename=f"Eleko-{style}.ufo", familyName="Eleko", styleName=style, location={"Weight": w}))
    for style, w in INSTANCES.items():
        doc.addInstance(InstanceDescriptor(familyName="Eleko", styleName=style, location={"Weight": w}, postScriptFontName=f"Eleko-{style}"))
    doc.write(SOURCES / "Eleko.designspace")


def main():
    data = json.loads((ROOT / "build" / "masters.json").read_text())
    built = {style: master(data, style) for style in MASTERS}
    glyphs, order = built["Regular"]
    pairs = kern.kerning({n: glyphs[n] for n in order})
    tops = [metrics(*built[s]) for s in MASTERS]
    top, bottom = max(t for t, _ in tops), min(b for _, b in tops)
    for style, (g, o) in built.items():
        values = pairs if style == "Regular" else kern.kerning({n: g[n] for n in o}, keep=pairs)
        values = {p: values.get(p, 0) for p in pairs}
        write(g, o, style, MASTERS[style], top, bottom, values)
    designspace()
    print(f"{len(order)} glyphs, {len(pairs)} kerning pairs, masters {', '.join(MASTERS)}")


if __name__ == "__main__":
    main()
