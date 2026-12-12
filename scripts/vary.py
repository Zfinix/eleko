import math

import numpy as np

CAP = 8
TOL = 1.4
MAX_SPAN = 90


def curvature_limit(p):
    d1 = np.gradient(p, axis=0)
    d2 = np.gradient(d1, axis=0)
    speed = np.hypot(d1[:, 0], d1[:, 1])
    k = np.abs(d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]) / np.maximum(speed, 1e-9) ** 3
    k = np.convolve(np.pad(k, 3, mode="edge"), np.ones(7) / 7, mode="valid")
    return 0.9 / np.maximum(k, 1e-9)


def ring(p, r):
    limit = curvature_limit(p)
    r = np.minimum(r, limit)
    r = np.convolve(np.pad(r, 4, mode="edge"), np.ones(9) / 9, mode="valid")
    r = np.minimum(r, limit)
    d = np.gradient(p, axis=0)
    d /= np.hypot(d[:, 0], d[:, 1])[:, None]
    n = np.stack([-d[:, 1], d[:, 0]], axis=1)
    left = p + n * r[:, None]
    right = p - n * r[:, None]

    def cap(c, rad, a0):
        return [c + rad * np.array([math.cos(a0 - math.pi * t), math.sin(a0 - math.pi * t)]) for t in np.linspace(0, 1, CAP + 2)[1:-1]]

    end = cap(p[-1], r[-1], math.atan2(n[-1][1], n[-1][0]))
    start = cap(p[0], r[0], math.atan2(-n[0][1], -n[0][0]))
    return np.array(list(left) + end + list(right[::-1]) + start)


def tangent(q, i, k=2):
    n = len(q)
    v = q[(i + k) % n] - q[(i - k) % n]
    return v / max(np.linalg.norm(v), 1e-9)


def generate(p, u, t1, t2):
    b0, b3 = p[0], p[-1]
    a1 = (3 * (1 - u) ** 2 * u)[:, None] * t1
    a2 = (3 * (1 - u) * u**2)[:, None] * t2
    base = ((1 - u) ** 3 + 3 * (1 - u) ** 2 * u)[:, None] * b0 + (3 * (1 - u) * u**2 + u**3)[:, None] * b3
    tmp = p - base
    c00, c01, c11 = (a1 * a1).sum(), (a1 * a2).sum(), (a2 * a2).sum()
    x0, x1 = (a1 * tmp).sum(), (a2 * tmp).sum()
    det = c00 * c11 - c01 * c01
    seg = np.linalg.norm(b3 - b0)
    al = ar = seg / 3
    if abs(det) > 1e-9:
        al = (x0 * c11 - x1 * c01) / det
        ar = (c00 * x1 - c01 * x0) / det
        if not (seg * 1e-3 < al < seg * 2 and seg * 1e-3 < ar < seg * 2):
            al = ar = seg / 3
    return np.array([b0, b0 + t1 * al, b3 + t2 * ar, b3])


def error(c, p):
    t = np.linspace(0, 1, 60)
    u = 1 - t
    curve = (u**3)[:, None] * c[0] + (3 * u * u * t)[:, None] * c[1] + (3 * u * t * t)[:, None] * c[2] + (t**3)[:, None] * c[3]
    d = np.hypot(p[:, None, 0] - curve[None, :, 0], p[:, None, 1] - curve[None, :, 1]).min(axis=1)
    return d.max()


def chord(p):
    d = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
    return d / d[-1] if d[-1] > 0 else d


def segment(rings, i, j):
    out = []
    for q in rings:
        idx = np.arange(i, j + 1) % len(q)
        p = q[idx]
        c = generate(p, chord(p), tangent(q, i), -tangent(q, j))
        out.append((c, error(c, p)))
    return out


def fit_joint(rings):
    n = len(rings[0])
    segs = [[] for _ in rings]
    i = 0
    while i < n:
        best = None
        j = min(i + 2, n)
        while True:
            fits = segment(rings, i, j)
            if max(e for _, e in fits) > TOL and best is not None:
                break
            best = (j, fits)
            if j == n or j - i >= MAX_SPAN:
                break
            j = min(j + 2, n)
        j, fits = best
        for k, (c, _) in enumerate(fits):
            segs[k].append(c)
        i = j
    for s in segs:
        s[-1][3] = s[0][0]
    return segs


def circle(x, y, r):
    k = 0.5523 * r
    c = np.array([x, y])
    pts = [(r, 0), (r, k), (k, r), (0, r), (-k, r), (-r, k), (-r, 0), (-r, -k), (-k, -r), (0, -r), (k, -r), (r, -k), (r, 0)]
    pts = [c + np.array(q) for q in pts]
    return [np.array(pts[i:i + 4]) for i in range(0, 12, 3)]


def area(segs):
    pts = np.array([s[0] for s in segs])
    x, y = pts[:, 0], pts[:, 1]
    return 0.5 * (x * np.roll(y, -1) - np.roll(x, -1) * y).sum()


def reverse(segs):
    return [np.array(s[::-1]) for s in segs[::-1]]


def transform(segs, post):
    if not post:
        return segs
    a, b, c, d, e, f = post
    m = np.array([[a, c], [b, d]])
    return [s @ m.T + np.array([e, f]) for s in segs]
