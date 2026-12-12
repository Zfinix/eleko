import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import draw

OUT = ROOT / "site" / "release" / "skeleton.json"


def main(text):
    data = json.loads((ROOT / "build" / "masters.json").read_text())
    out = []
    for ch in text:
        lsb, rsb, fn = draw.GLYPHS[ch]
        regular = data[ch]["masters"]["Regular"]
        xs = [q[0] for c in regular for s in c for q in s]
        dx = lsb - min(xs)
        d = ""
        for c in regular:
            d += "M{:.1f} {:.1f}".format(c[0][0][0] + dx, c[0][0][1])
            for s in c:
                d += "C" + " ".join("{:.1f} {:.1f}".format(x + dx, y) for x, y in s[1:])
            d += "Z"
        m = draw.Mark()
        fn(m)
        lines = [[[round(x + dx, 1), round(y, 1)] for x, y in s.centreline()[::3]] for s in m.strokes]
        dots = [[round(x + dx, 1), round(y, 1), r] for x, y, r in m.dots]
        out.append({"char": ch, "width": round(max(xs) + dx + rsb), "outline": d, "lines": lines, "dots": dots})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "Eleko")
