from pathlib import Path

import pathops
from fontTools.cu2qu import curves_to_quadratic
from fontTools.designspaceLib import DesignSpaceDocument
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.misc.timeTools import timestampNow
from fontTools.otlLib.builder import buildStatTable
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.reverseContourPen import ReverseContourPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import newTable
from fontTools.ttLib.tables import ttProgram
from fontTools.ttLib.tables._g_l_y_f import OVERLAP_COMPOUND, flagOverlapSimple
from fontTools.ufoLib import UFOReader
from fontTools.varLib import build as build_variable

ROOT = Path(__file__).resolve().parent.parent
DESIGNSPACE = ROOT / "sources" / "Eleko.designspace"
MASTERS = ROOT / "build" / "masters"
OUT = ROOT / "fonts" / "variable" / "Eleko[wght].ttf"


class Info:
    pass


def mark_features(glyphs, order):
    marks = {n: g for n, g in glyphs.items() if any(a["name"].startswith("_") for a in g.anchors)}
    bases = {n: g for n, g in glyphs.items() if n not in marks and g.anchors}
    lines = []
    for n, g in marks.items():
        a = next(a for a in g.anchors if a["name"].startswith("_"))
        cls = "@MC" + a["name"]
        lines.append(f"markClass {n} <anchor {a['x']} {a['y']}> {cls};")
    out = "\n".join(lines) + "\n\nfeature mark {\n"
    for kind in ("top", "bottom", "horn"):
        out += f"  lookup mark_{kind} {{\n"
        for n, g in bases.items():
            a = next((a for a in g.anchors if a["name"] == kind), None)
            if a:
                out += f"    pos base {n} <anchor {a['x']} {a['y']}> mark @MC_{kind};\n"
        out += f"  }} mark_{kind};\n"
    out += "} mark;\n\nfeature mkmk {\n"
    for kind in ("top", "bottom"):
        out += f"  lookup mkmk_{kind} {{\n"
        for n, g in marks.items():
            a = next((a for a in g.anchors if a["name"] == kind), None)
            if a:
                out += f"    pos mark {n} <anchor {a['x']} {a['y']}> mark @MC_{kind};\n"
        out += f"  }} mkmk_{kind};\n"
    out += "} mkmk;\n\n"
    base_names = " ".join(n for n in order if n not in marks and n != ".notdef")
    out += f"table GDEF {{\n  GlyphClassDef [{base_names}], , [{' '.join(marks)}], ;\n}} GDEF;\n"
    return out


def kern_feature(groups, kerning):
    cls = lambda g: "@" + g.replace("public.", "").replace(".", "_")
    out = "".join(f"{cls(g)} = [{' '.join(m)}];\n" for g, m in groups.items())
    out += "\nfeature kern {\n"
    for (a, b), v in sorted(kerning.items(), key=lambda kv: (kv[0][0] in groups, kv[0][1] in groups, kv[0])):
        l = cls(a) if a in groups else a
        r = cls(b) if b in groups else b
        out += f"  pos {l} {r} {v};\n"
    return out + "} kern;\n\n"


def read(path):
    reader = UFOReader(path)
    info = Info()
    reader.readInfo(info)
    order = reader.readLib()["public.glyphOrder"]
    gs = reader.getGlyphSet()
    glyphs = {}
    for n in order:
        g = Info()
        g.unicodes, g.anchors, g.width = [], [], 0
        gs.readGlyph(n, g)
        glyphs[n] = g
    return reader, info, order, glyphs


def quadratic(sets, order):
    out = [{} for _ in sets]
    for n in order:
        recs = []
        for gs in sets:
            rec = RecordingPen()
            gs[n].draw(rec)
            recs.append(rec.value)
        pens = [TTGlyphPen(gs) for gs in sets]
        rev = [ReverseContourPen(p) for p in pens]
        current = [None] * len(sets)
        for i, (op, _) in enumerate(recs[0]):
            args = [r[i][1] for r in recs]
            if op == "curveTo":
                curves = [[current[k]] + list(a) for k, a in enumerate(args)]
                quads = curves_to_quadratic(curves, [1.0] * len(sets))
                for k, q in enumerate(quads):
                    rev[k].qCurveTo(*q[1:])
                    current[k] = q[-1]
                continue
            for k, a in enumerate(args):
                getattr(rev[k], op)(*a)
                if op in ("moveTo", "lineTo"):
                    current[k] = a[-1]
        for k, p in enumerate(pens):
            out[k][n] = p.glyph()
    return out


def overlaps(paths):
    total = 0
    for p in paths:
        p.simplify()
        total += abs(p.area)
    union = pathops.Path()
    for p in paths:
        union = pathops.op(union, p, pathops.PathOp.UNION)
    return total - abs(union.area) > 1


def self_overlap(gset, n):
    whole = pathops.Path()
    gset[n].draw(whole.getPen())
    raw = sum(abs(c.area) for c in whole.contours)
    even = pathops.Path(fillType=pathops.FillType.EVEN_ODD)
    gset[n].draw(even.getPen())
    whole.simplify()
    even.simplify()
    return raw - abs(whole.area) > 0.01 or abs(whole.area - even.area) > 0.01


def flag_overlaps(font):
    gset = font.getGlyphSet()
    glyf = font["glyf"]
    simple = {n for n, g in glyf.glyphs.items() if not g.isComposite() and g.numberOfContours > 0 and self_overlap(gset, n)}
    for n in simple:
        glyf[n].flags[0] |= flagOverlapSimple
    for n, g in glyf.glyphs.items():
        if g.isComposite():
            if any(c.glyphName in simple for c in g.components):
                g.components[0].flags |= OVERLAP_COMPOUND
                continue
            paths = []
            for c in g.components:
                p = pathops.Path()
                gset[c.glyphName].draw(TransformPen(p.getPen(glyphSet=gset), (1, 0, 0, 1, c.x, c.y)))
                paths.append(p)
            if overlaps(paths):
                g.components[0].flags |= OVERLAP_COMPOUND


def master(path, ttglyphs, box):
    reader, info, order, glyphs = read(path)
    fb = FontBuilder(info.unitsPerEm, isTTF=True)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap({u: n for n, g in glyphs.items() for u in (g.unicodes or [])})
    fb.setupGlyf(ttglyphs)
    glyf = fb.font["glyf"]
    metrics = {}
    for n, g in glyphs.items():
        tg = glyf[n]
        tg.recalcBounds(glyf)
        metrics[n] = (int(g.width), getattr(tg, "xMin", 0))
    fb.setupHorizontalMetrics(metrics)
    fb.setupHorizontalHeader(ascent=info.openTypeHheaAscender, descent=info.openTypeHheaDescender, lineGap=0)
    flag_overlaps(fb.font)

    version = f"{info.versionMajor}.{info.versionMinor:03d}"
    family = info.familyName
    ps = family.replace(" ", "")
    fb.setupNameTable({
        "copyright": info.copyright,
        "familyName": family,
        "styleName": "Regular",
        "uniqueFontIdentifier": f"{version};NONE;{ps}-Regular",
        "fullName": f"{family} Regular",
        "version": f"Version {version}",
        "psName": f"{ps}-Regular",
        "manufacturer": info.openTypeNameManufacturer,
        "designer": info.openTypeNameDesigner,
        "vendorURL": info.openTypeNameManufacturerURL,
        "designerURL": info.openTypeNameDesignerURL,
        "licenseDescription": info.openTypeNameLicense,
        "licenseInfoURL": info.openTypeNameLicenseURL,
        "variationsPostScriptNamePrefix": ps,
    }, windows=True, mac=False)
    fb.setupOS2(
        version=4, usWeightClass=info.openTypeOS2WeightClass, usWidthClass=5, fsType=0, achVendID="NONE",
        fsSelection=(1 << 6) | (1 << 7) | (1 << 8),
        sTypoAscender=info.openTypeOS2TypoAscender, sTypoDescender=info.openTypeOS2TypoDescender, sTypoLineGap=0,
        usWinAscent=int(box[1]), usWinDescent=int(-box[0]),
        sxHeight=info.xHeight, sCapHeight=info.capHeight,
        usDefaultChar=0, usBreakChar=32, usMaxContext=3,
        yStrikeoutSize=50, yStrikeoutPosition=300,
    )
    os2 = fb.font["OS/2"]
    os2.panose.bFamilyType = 3
    os2.recalcUnicodeRanges(fb.font)
    os2.recalcCodePageRanges(fb.font)
    fb.setupPost(keepGlyphNames=True, underlinePosition=info.postscriptUnderlinePosition, underlineThickness=info.postscriptUnderlineThickness)
    now = timestampNow()
    fb.setupHead(unitsPerEm=info.unitsPerEm, fontRevision=float(version), macStyle=0, created=now, modified=now)
    fb.font["head"].flags = 0b11

    fb.font["gasp"] = gasp = newTable("gasp")
    gasp.gaspRange = {0xFFFF: 15}
    prep = newTable("prep")
    prep.program = ttProgram.Program()
    prep.program.fromAssembly(["PUSHW[]", "511", "SCANCTRL[]", "PUSHB[]", "4", "SCANTYPE[]"])
    fb.font["prep"] = prep
    meta = newTable("meta")
    meta.data = {"dlng": "Latn", "slng": "Latn"}
    fb.font["meta"] = meta

    fea = reader.readFeatures() + "\n" + kern_feature(reader.readGroups(), reader.readKerning()) + mark_features(glyphs, order)
    addOpenTypeFeaturesFromString(fb.font, fea)
    return fb.font


def bounds(order, tt):
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder(order)
    fb.setupGlyf(dict(tt))
    glyf = fb.font["glyf"]
    out = []
    for n in order:
        glyf[n].recalcBounds(glyf)
        out.append((getattr(glyf[n], "yMin", 0), getattr(glyf[n], "yMax", 0)))
    return out


def build():
    doc = DesignSpaceDocument.fromfile(DESIGNSPACE)
    paths = [Path(s.path) for s in doc.sources]
    sets = [UFOReader(p).getGlyphSet() for p in paths]
    order = UFOReader(paths[0]).readLib()["public.glyphOrder"]
    quads = quadratic(sets, order)
    boxes = [b for tt in quads for b in bounds(order, tt)]
    box = (min(b[0] for b in boxes), max(b[1] for b in boxes))

    MASTERS.mkdir(parents=True, exist_ok=True)
    fonts = [master(p, tt, box) for p, tt in zip(paths, quads)]
    for n in order:
        gl = [f["glyf"][n] for f in fonts]
        if gl[0].isComposite():
            if any(g.components[0].flags & OVERLAP_COMPOUND for g in gl):
                for g in gl:
                    g.components[0].flags |= OVERLAP_COMPOUND
        elif gl[0].numberOfContours > 0 and any(g.flags[0] & flagOverlapSimple for g in gl):
            for g in gl:
                g.flags[0] |= flagOverlapSimple
    files = {}
    for p, f in zip(paths, fonts):
        out = MASTERS / (p.stem + ".ttf")
        f.save(out)
        files[str(p)] = str(out)

    vf, _, _ = build_variable(doc, master_finder=lambda s: files[str(Path(s))])
    values = []
    for i in doc.instances:
        v = {"value": i.location["Weight"], "name": i.styleName}
        if i.styleName == "Regular":
            v.update(flags=0x2, linkedValue=700)
        values.append(v)
    buildStatTable(vf, [{"tag": "wght", "name": "Weight", "values": values}], elidedFallbackName="Regular")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    vf.save(OUT)
    print(f"{OUT.relative_to(ROOT)}: {len(order)} glyphs, {len(doc.sources)} masters, yMax {box[1]}, yMin {box[0]}")


if __name__ == "__main__":
    build()
