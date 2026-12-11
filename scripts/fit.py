import math

import numpy as np


def flatten(contour, step=3.0):
    pts = []
    cur = None
    for op, data in contour:
        if op == "M":
            cur = np.array(data, float)
            pts.append(cur)
        elif op == "L":
            p = np.array(data, float)
            pts.append(p)
            cur = p
        elif op in ("C", "Q"):
            ctrl = [cur] + [np.array(q, float) for q in data]
            if op == "Q":
                p0, p1, p2 = ctrl
                ctrl = [p0, p0 + 2 / 3 * (p1 - p0), p2 + 2 / 3 * (p1 - p2), p2]
            n = max(2, int(sum(np.linalg.norm(ctrl[i + 1] - ctrl[i]) for i in range(3)) / step))
            for t in np.linspace(0, 1, n)[1:]:
                pts.append(bezier(ctrl, t))
            cur = ctrl[3]
    p = np.array(pts)
    if np.linalg.norm(p[0] - p[-1]) < 1e-6:
        p = p[:-1]
    keep = [0]
    for i in range(1, len(p)):
        if np.linalg.norm(p[i] - p[keep[-1]]) > 0.4:
            keep.append(i)
    return resample(p[keep], step)


def resample(p, step):
    closed = np.vstack([p, p[:1]])
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(closed, axis=0), axis=1))])
    n = max(8, int(s[-1] / step))
    u = np.linspace(0, s[-1], n, endpoint=False)
    return np.stack([np.interp(u, s, closed[:, 0]), np.interp(u, s, closed[:, 1])], axis=1)


def bezier(c, t):
    u = 1 - t
    return u**3 * c[0] + 3 * u * u * t * c[1] + 3 * u * t * t * c[2] + t**3 * c[3]


def bezier_d1(c, t):
    u = 1 - t
    return 3 * u * u * (c[1] - c[0]) + 6 * u * t * (c[2] - c[1]) + 3 * t * t * (c[3] - c[2])


def bezier_d2(c, t):
    return 6 * (1 - t) * (c[2] - 2 * c[1] + c[0]) + 6 * t * (c[3] - 2 * c[2] + c[1])


def unit(v):
    n = np.linalg.norm(v)
    return v / n if n > 1e-9 else v


def corners(p, angle=48, span=4):
    n = len(p)
    out = []
    for i in range(n):
        a = unit(p[i] - p[(i - span) % n])
        b = unit(p[(i + span) % n] - p[i])
        turn = math.degrees(math.acos(np.clip(a @ b, -1, 1)))
        if turn > angle:
            out.append((turn, i))
    picked = []
    for turn, i in sorted(out, reverse=True):
        if all(min(abs(i - j), n - abs(i - j)) > span * 2 for j in picked):
            picked.append(i)
    return sorted(picked)


def extremes(p):
    n = len(p)
    out = []
    for axis in (0, 1):
        v = p[:, axis]
        for i in range(n):
            a, b, c = v[(i - 3) % n], v[i], v[(i + 3) % n]
            if (b > a and b >= c) or (b < a and b <= c):
                if all(min(abs(i - j), n - abs(i - j)) > 6 for j in out):
                    out.append(i)
    return out


def chord_params(p):
    d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
    return d / d[-1] if d[-1] > 0 else d


def generate(p, u, t1, t2):
    a1 = np.outer(3 * (1 - u) ** 2 * u, t1)
    a2 = np.outer(3 * (1 - u) * u**2, t2)
    c = np.zeros((2, 2))
    x = np.zeros(2)
    b0, b3 = p[0], p[-1]
    for i in range(len(p)):
        c[0, 0] += a1[i] @ a1[i]
        c[0, 1] += a1[i] @ a2[i]
        c[1, 1] += a2[i] @ a2[i]
        tmp = p[i] - bezier([b0, b0, b3, b3], u[i])
        x[0] += a1[i] @ tmp
        x[1] += a2[i] @ tmp
    c[1, 0] = c[0, 1]
    det = c[0, 0] * c[1, 1] - c[0, 1] ** 2
    seg = np.linalg.norm(b3 - b0)
    if abs(det) > 1e-12:
        al = (x[0] * c[1, 1] - x[1] * c[0, 1]) / det
        ar = (c[0, 0] * x[1] - c[1, 0] * x[0]) / det
    else:
        al = ar = 0
    if al < seg * 1e-3 or ar < seg * 1e-3 or al > seg * 2 or ar > seg * 2:
        al = ar = seg / 3
    return [b0, b0 + t1 * al, b3 + t2 * ar, b3]


def reparam(c, p, u):
    out = []
    for pt, t in zip(p, u):
        d = bezier(c, t) - pt
        d1, d2 = bezier_d1(c, t), bezier_d2(c, t)
        den = d1 @ d1 + d @ d2
        out.append(t - (d @ d1) / den if abs(den) > 1e-12 else t)
    return np.clip(np.array(out), 0, 1)


def max_error(c, p, u):
    d = np.array([np.linalg.norm(bezier(c, t) - pt) for pt, t in zip(p, u)])
    i = int(np.argmax(d))
    return d[i], i


def fit(p, t1, t2, tol):
    if len(p) == 2:
        dist = np.linalg.norm(p[1] - p[0]) / 3
        return [[p[0], p[0] + t1 * dist, p[1] + t2 * dist, p[1]]]
    u = chord_params(p)
    c = generate(p, u, t1, t2)
    err, split = max_error(c, p, u)
    if err < tol:
        return [c]
    if err < tol * 4:
        for _ in range(8):
            u = reparam(c, p, u)
            c = generate(p, u, t1, t2)
            err, split = max_error(c, p, u)
            if err < tol:
                return [c]
    split = min(max(split, 1), len(p) - 2)
    tc = unit(p[split - 1] - p[split + 1])
    return fit(p[:split + 1], t1, tc, tol) + fit(p[split:], -tc, t2, tol)


def smooth_tangent(p, i, k=3):
    n = len(p)
    return unit(p[(i + k) % n] - p[(i - k) % n])


def fit_contour(contour, tol=1.6):
    p = flatten(contour)
    n = len(p)
    if n < 8:
        return None
    hard = corners(p)
    knots = sorted(hard)
    for i in extremes(p):
        if all(min(abs(i - j), n - abs(i - j)) > 7 for j in knots):
            knots.append(i)
    knots.sort()
    if not knots:
        knots = [0]
    segs = []
    for a, b in zip(knots, knots[1:] + [knots[0] + n]):
        idx = [i % n for i in range(a, b + 1)]
        q = p[idx]
        if a in hard:
            t1 = unit(q[min(2, len(q) - 1)] - q[0])
        else:
            t1 = smooth_tangent(p, a)
        if b % n in hard:
            t2 = unit(q[max(-3, -len(q))] - q[-1])
        else:
            t2 = -smooth_tangent(p, b % n)
        segs += fit(q, t1, t2, tol)
    return snap_extrema(segs)


def snap_extrema(segs):
    out = []
    for c in segs:
        c = [np.array(q, float) for q in c]
        out.append(c)
    for i, c in enumerate(out):
        nxt = out[(i + 1) % len(out)]
        end = c[3]
        h_in, h_out = c[2] - end, nxt[1] - end
        for axis in (0, 1):
            if abs(h_in[axis]) < 0.08 * np.linalg.norm(h_in) and abs(h_out[axis]) < 0.08 * np.linalg.norm(h_out):
                c[2][axis] = end[axis]
                nxt[1][axis] = end[axis]
    return out


def to_points(segs):
    pts = []
    for c in segs:
        pts.append(("curve", [tuple(np.round(q, 0)) for q in c[1:]]))
    return pts
