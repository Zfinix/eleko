import numpy as np

BAND = 20
LO, HI = -240, 1040
TARGET = 90
LIMIT = 150
LEFT = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz.,’”'\"-ÆŒæœßÞþÐð"
PUNCT = set(".,’”‘“'\"-")


def bezier(c, t):
    u = 1 - t
    return u**3 * c[0] + 3 * u * u * t * c[1] + 3 * u * t * t * c[2] + t**3 * c[3]


def profile(contours):
    pts = np.array([bezier([np.array(q, float) for q in seg], t) for c in contours for seg in c for t in np.linspace(0, 1, 12)])
    bands = np.arange(LO, HI, BAND)
    left = np.full(len(bands), np.nan)
    right = np.full(len(bands), np.nan)
    idx = ((pts[:, 1] - LO) // BAND).astype(int)
    for i in range(len(bands)):
        sel = pts[idx == i]
        if len(sel):
            left[i], right[i] = sel[:, 0].min(), sel[:, 0].max()
    return left, right


def gap(a, b):
    _, ra = a["profile"]
    lb, _ = b["profile"]
    g = (a["width"] - ra) + lb
    g = g[~np.isnan(g)]
    if not len(g):
        return None
    return float(g.min())


def kerning(glyphs, keep=None):
    prof = {}
    for name, g in glyphs.items():
        if g.mark or not g.contours or len(g.key) != 1 or g.key not in LEFT:
            continue
        prof[name] = {"profile": profile(g.contours), "width": g.width, "key": g.key}
    pairs = {}
    for a, pa in prof.items():
        for b, pb in prof.items():
            if pa["key"] in PUNCT and pb["key"] in PUNCT:
                continue
            gp = gap(pa, pb)
            if gp is None:
                continue
            k = int(round(max(-LIMIT, TARGET - gp) / 10) * 10)
            if keep is not None:
                if (a, b) in keep:
                    pairs[(a, b)] = min(k, 0)
            elif k <= -30:
                pairs[(a, b)] = k
    return pairs
