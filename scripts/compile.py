from pathlib import Path

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.fontBuilder import FontBuilder
from fontTools.misc.timeTools import timestampNow
from fontTools.otlLib.builder import buildStatTable
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import newTable
from fontTools.ttLib.tables import ttProgram
from fontTools.ttLib.tables._g_l_y_f import OVERLAP_COMPOUND
from fontTools.ufoLib import UFOReader
import pathops

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "sources" / "Eleko-Regular.ufo"
OUT = ROOT / "fonts" / "ttf" / "Eleko-Regular.ttf"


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
    for (a, b), v in sorted(kerning.items(), key=lambda kv: (kv[0][0] in groups, kv[0][1] in groups)):
        l = cls(a) if a in groups else a
        r = cls(b) if b in groups else b
        out += f"  pos {l} {r} {v};\n"
    return out + "} kern;\n\n"


def flag_overlaps(font):
    gset = font.getGlyphSet()
    for n, g in font["glyf"].glyphs.items():
        if not g.isComposite():
            continue
        parts = []
        for c in g.components:
            p = pathops.Path()
            gset[c.glyphName].draw(TransformPen(p.getPen(glyphSet=gset), (1, 0, 0, 1, c.x, c.y)))
            p.simplify()
            parts.append(p)
        union = pathops.Path()
        for p in parts:
            union = pathops.op(union, p, pathops.PathOp.UNION)
        if sum(abs(p.area) for p in parts) - abs(union.area) > 1:
            g.components[0].flags |= OVERLAP_COMPOUND


def build():
    reader = UFOReader(SRC)
    info = Info()
    reader.readInfo(info)
    lib = reader.readLib()
    order = lib["public.glyphOrder"]
    gs = reader.getGlyphSet()
    glyphs = {}
    for n in order:
        g = Info()
        g.unicodes, g.anchors, g.width = [], [], 0
        gs.readGlyph(n, g)
        glyphs[n] = g

    fb = FontBuilder(info.unitsPerEm, isTTF=True)
    fb.setupGlyphOrder(order)
    cmap = {u: n for n, g in glyphs.items() for u in (g.unicodes or [])}
    fb.setupCharacterMap(cmap)

    ttglyphs = {}
    for n in order:
        pen = TTGlyphPen(gs)
        gs[n].draw(Cu2QuPen(pen, max_err=1.0, reverse_direction=True))
        ttglyphs[n] = pen.glyph()
    fb.setupGlyf(ttglyphs)
    glyf = fb.font["glyf"]
    metrics = {}
    for n, g in glyphs.items():
        tg = glyf[n]
        tg.recalcBounds(glyf)
        metrics[n] = (int(g.width), getattr(tg, "xMin", 0))
    fb.setupHorizontalMetrics(metrics)
    flag_overlaps(fb.font)
    fb.setupHorizontalHeader(ascent=info.openTypeHheaAscender, descent=info.openTypeHheaDescender, lineGap=0)

    ymax = max(getattr(glyf[n], "yMax", 0) for n in order)
    ymin = min(getattr(glyf[n], "yMin", 0) for n in order)
    version = f"{info.versionMajor}.{info.versionMinor:03d}"
    family = info.familyName
    ps = family.replace(" ", "") + "-Regular"
    fb.setupNameTable({
        "copyright": info.copyright,
        "familyName": family,
        "styleName": "Regular",
        "uniqueFontIdentifier": f"{version};NONE;{ps}",
        "fullName": f"{family} Regular",
        "version": f"Version {version}",
        "psName": ps,
        "manufacturer": info.openTypeNameManufacturer,
        "designer": info.openTypeNameDesigner,
        "vendorURL": info.openTypeNameManufacturerURL,
        "designerURL": info.openTypeNameDesignerURL,
        "licenseDescription": info.openTypeNameLicense,
        "licenseInfoURL": info.openTypeNameLicenseURL,
    }, windows=True, mac=False)
    fb.setupOS2(
        version=4, usWeightClass=400, usWidthClass=5, fsType=0, achVendID="NONE",
        fsSelection=(1 << 6) | (1 << 7) | (1 << 8),
        sTypoAscender=info.openTypeOS2TypoAscender, sTypoDescender=info.openTypeOS2TypoDescender, sTypoLineGap=0,
        usWinAscent=int(ymax), usWinDescent=int(-ymin),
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
    buildStatTable(fb.font, [{"tag": "wght", "name": "Weight", "values": [{"value": 400, "name": "Regular", "flags": 0x2}]}], elidedFallbackName="Regular")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    fb.font.save(OUT)
    print(f"{OUT.relative_to(ROOT)}: {len(order)} glyphs, yMax {ymax}, yMin {ymin}")


if __name__ == "__main__":
    build()
