import json
import math
from pathlib import Path

import numpy as np
import pathops

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "build"

T, B, M = 648, 52, 350
W = 140
THIN = 0.38
AXIS = math.radians(28)
STEP = 4.0
DOT = 46


def smoothstep(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


class Stroke:
    def __init__(self, x, y, start=0.7, end=0.42, soft=16, scale=1.0):
        self.pts = [(float(x), float(y))]
        self.start, self.end, self.soft, self.scale = start, end, soft, scale
        self.head = None
        self.tail = None

    @property
    def last(self):
        return self.pts[-1]

    def to(self, x, y):
        x0, y0 = self.last
        n = max(2, int(math.hypot(x - x0, y - y0) / 2))
        self.pts += [(x0 + (x - x0) * t, y0 + (y - y0) * t) for t in np.linspace(0, 1, n)[1:]]
        return self

    def c(self, x1, y1, x2, y2, x, y):
        x0, y0 = self.last
        n = 80
        for t in np.linspace(0, 1, n)[1:]:
            u = 1 - t
            self.pts.append((
                u**3 * x0 + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t**3 * x,
                u**3 * y0 + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t**3 * y,
            ))
        return self

    def arc(self, cx, cy, rx, ry, a0, a1):
        n = max(8, int(abs(a1 - a0) * 1.2))
        for a in np.linspace(math.radians(a0), math.radians(a1), n):
            self.pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        return self

    def curl(self, r, turn, side=1, shrink=0.42):
        tail = spiral(self.pts, r, turn, side, shrink)
        self.tail = length([self.pts[-1]] + tail)
        self.pts += tail
        return self

    def curl_start(self, r, turn, side=1, shrink=0.42):
        self.head = (r, turn, side, shrink)
        return self

    def centreline(self):
        pts = self.pts
        if self.head:
            r, turn, side, shrink = self.head
            head = list(reversed(spiral(list(reversed(pts)), r, turn, side, shrink)))
            self.head_len = length(head + [pts[0]])
            pts = head + pts
        p = np.array(pts)
        seg = np.hypot(*np.diff(p, axis=0).T)
        keep = np.concatenate([[True], seg > 1e-6])
        p = p[keep]
        s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
        n = max(3, int(s[-1] / STEP))
        u = np.linspace(0, s[-1], n)
        p = np.stack([np.interp(u, s, p[:, 0]), np.interp(u, s, p[:, 1])], axis=1)
        if self.soft:
            sig = self.soft / STEP
            k = int(sig * 3)
            ker = np.exp(-0.5 * (np.arange(-k, k + 1) / sig) ** 2)
            ker /= ker.sum()
            d0 = p[1] - p[0]
            d1 = p[-1] - p[-2]
            pre = p[0] - np.outer(np.arange(k, 0, -1), d0)
            post = p[-1] + np.outer(np.arange(1, k + 1), d1)
            q = np.vstack([pre, p, post])
            p = np.stack([np.convolve(q[:, i], ker, mode="valid") for i in (0, 1)], axis=1)
        return p


def length(pts):
    p = np.array(pts)
    return float(np.hypot(*np.diff(p, axis=0).T).sum())


def spiral(pts, r, turn, side, shrink):
    (x0, y0), (x1, y1) = pts[-6], pts[-1]
    d = np.array([x1 - x0, y1 - y0])
    d /= np.linalg.norm(d)
    left = np.array([-d[1], d[0]])
    c = np.array([x1, y1]) + side * r * left
    a0 = math.atan2(y1 - c[1], x1 - c[0])
    out = []
    n = max(12, int(turn * 1.5))
    for t in np.linspace(0, 1, n)[1:]:
        a = a0 + side * math.radians(turn) * t
        rr = r * (1 - (1 - shrink) * t)
        out.append((c[0] + rr * math.cos(a), c[1] + rr * math.sin(a)))
    return out


def widths(stroke, p):
    d = np.gradient(p, axis=0)
    theta = np.arctan2(d[:, 1], d[:, 0])
    contrast = THIN + (1 - THIN) * np.abs(np.sin(theta - AXIS))
    k = 9
    ker = np.ones(k) / k
    contrast = np.convolve(np.pad(contrast, k // 2, mode="edge"), ker, mode="valid")
    s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
    L = s[-1]
    f0 = stroke.start + (1 - stroke.start) * smoothstep(s / 110)
    f1 = stroke.end + (1 - stroke.end) * smoothstep((L - s) / 260)
    lift = np.ones_like(s)
    if stroke.tail:
        lift *= 1 - 0.7 * smoothstep((s - (L - stroke.tail)) / (0.55 * stroke.tail))
    if stroke.head:
        h = stroke.head_len
        lift *= 1 - 0.7 * smoothstep((h - s) / (0.55 * h))
    return W * stroke.scale * contrast * f0 * f1 * lift / 2


def circle(path, x, y, r):
    k = 0.5523 * r
    path.moveTo(x + r, y)
    path.cubicTo(x + r, y + k, x + k, y + r, x, y + r)
    path.cubicTo(x - k, y + r, x - r, y + k, x - r, y)
    path.cubicTo(x - r, y - k, x - k, y - r, x, y - r)
    path.cubicTo(x + k, y - r, x + r, y - k, x + r, y)
    path.close()


def polygon(path, pts):
    area = sum(pts[i][0] * pts[i - 1][1] - pts[i - 1][0] * pts[i][1] for i in range(len(pts)))
    if area > 0:
        pts = pts[::-1]
    path.moveTo(*pts[0])
    for q in pts[1:]:
        path.lineTo(*q)
    path.close()


def sweep(path, stroke):
    p = stroke.centreline()
    r = widths(stroke, p)
    d = np.gradient(p, axis=0)
    d /= np.hypot(d[:, 0], d[:, 1])[:, None]
    n = np.stack([-d[:, 1], d[:, 0]], axis=1)
    left = p + n * r[:, None]
    right = p - n * r[:, None]
    CH = 8
    for i in range(0, len(p) - 1, CH):
        j = min(i + CH, len(p) - 1)
        ring = [tuple(q) for q in left[i:j + 1]] + [tuple(q) for q in right[i:j + 1][::-1]]
        polygon(path, ring)
        circle(path, p[i][0], p[i][1], r[i])
    circle(path, p[-1][0], p[-1][1], r[-1])


GLYPHS = {}


def glyph(char, lsb=50, rsb=50):
    def wrap(fn):
        GLYPHS[char] = (lsb, rsb, fn)
        return fn
    return wrap


class Mark:
    def __init__(self):
        self.strokes = []
        self.dots = []
        self.post = None

    def mark(self):
        return len(self.strokes), len(self.dots)

    def copy(self, since, dx=0, dy=0):
        n0, d0 = since
        for s in list(self.strokes[n0:]):
            c = Stroke(0, 0, s.start, s.end, s.soft, s.scale)
            c.pts = [(x + dx, y + dy) for x, y in s.pts]
            c.head, c.tail = s.head, s.tail
            self.strokes.append(c)
        for x, y, r in list(self.dots[d0:]):
            self.dots.append((x + dx, y + dy, r))

    def shift(self, since, dx=0, dy=0):
        n0, d0 = since
        for s in self.strokes[n0:]:
            s.pts = [(x + dx, y + dy) for x, y in s.pts]
        self.dots[d0:] = [(x + dx, y + dy, r) for x, y, r in self.dots[d0:]]

    def stroke(self, *a, **k):
        s = Stroke(*a, **k)
        self.strokes.append(s)
        return s

    def dot(self, x, y, r=DOT):
        self.dots.append((x, y, r))

    def arc(self, cx, cy, rx, ry, a0, a1, **k):
        a = math.radians(a0)
        return self.stroke(cx + rx * math.cos(a), cy + ry * math.sin(a), **k).arc(cx, cy, rx, ry, a0, a1)


def stem(m, x, y0=B, y1=T, bow=-16, **k):
    return m.stroke(x, y0, **k).c(x + bow, y0 + 200, x + bow, y1 - 200, x, y1)


@glyph("A", 40, 40)
def _A(m):
    m.stroke(20, B, start=0.5, end=0.5, soft=22).c(60, 300, 190, 590, 290, T + 14).c(390, 590, 520, 300, 560, B)
    m.stroke(-40, 214, start=0.45, end=0.6).c(140, 286, 400, 180, 600, 252).curl(60, 440, 1)


@glyph("B", 70, 40)
def _B(m):
    stem(m, 0, start=0.8, end=0.9)
    m.stroke(0, T, start=1, end=0.6).to(150, T).arc(150, 517, 150, 131, 90, -90).to(30, 386)
    m.stroke(30, 386, start=0.6, end=0.9).to(180, 386).arc(180, 219, 180, 167, 90, -90).to(0, B)


@glyph("C", 45, 30)
def _C(m):
    m.stroke(470, 150, start=0.5, end=0.9).arc(265, M, 260, 304, -44, -322).curl(102, 460, -1, 0.3)


@glyph("D", 70, 45)
def _D(m):
    stem(m, 0, start=0.8, end=0.9)
    m.stroke(0, T, start=1, end=1).to(190, T).arc(190, M, 310, 298, 90, -90).to(0, B)


@glyph("E", 45, 40)
def _E(m):
    m.stroke(410, 568, start=0.55, end=0.5).arc(250, M, 245, 302, 34, 326)
    m.stroke(70, M + 6, start=0.9, end=0.55, soft=10).c(180, M + 30, 300, M - 20, 400, M + 4)
    m.dot(468, M + 4)


@glyph("F", 70, 30)
def _F(m):
    stem(m, 0, start=0.6, end=1)
    m.stroke(0, T, start=1, end=0.5).c(140, T + 20, 280, T - 30, 400, T + 18).curl(52, 400, 1)
    m.stroke(70, 350, start=0.8, end=0.5).c(150, 366, 240, 336, 310, 352)
    m.dot(370, 352)


@glyph("G", 45, 50)
def _G(m):
    m.stroke(474, 540, start=0.5, end=0.5).arc(270, M, 262, 304, 40, 360).to(532, 300).c(532, M + 20, 420, M + 10, 320, M - 6)
    m.dot(300, 186)


@glyph("H", 70, 70)
def _H(m):
    stem(m, 0, bow=22, start=0.75, end=0.75)
    stem(m, 470, bow=-22, start=0.75, end=0.75)
    m.stroke(-70, 330, start=0.4, end=0.4).c(140, 410, 330, 260, 540, 370)


@glyph("I", 70, 70)
def _I(m):
    m.stroke(0, B, start=0.75, end=0.6).c(26, 250, -26, 450, 0, T)


@glyph("J", 30, 70)
def _J(m):
    m.stroke(330, T, start=0.65, end=0.4).c(316, 450, 344, 250, 330, 210).arc(175, 210, 155, 158, 0, -180).curl(63, 400, -1)


@glyph("K", 70, 20)
def _K(m):
    stem(m, 0, start=0.8, end=0.8)
    m.stroke(440, T, start=0.45, end=0.45, soft=26).c(300, 520, 90, 400, -50, 330).c(120, 300, 300, 200, 420, 60).curl(60, 420, 1)


@glyph("L", 70, 30)
def _L(m):
    m.stroke(0, T, start=0.7, end=0.5, soft=40).c(-16, 450, -16, 200, 0, B).c(140, B - 10, 260, B + 26, 370, B).curl(56, 420, 1)


@glyph("M", 60, 60)
def _M(m):
    m.stroke(0, B, start=0.7, end=0.7, soft=26).c(-10, 300, -6, 520, 10, T).c(90, 520, 220, 300, 310, 210).c(400, 300, 530, 520, 610, T).c(626, 520, 630, 300, 620, B)


@glyph("N", 70, 70)
def _N(m):
    m.stroke(0, B, start=0.75, end=0.6, soft=26).c(-8, 260, -8, 480, 0, T).c(120, 420, 330, 280, 450, B).c(458, 260, 458, 480, 450, T)


@glyph("O", 45, 45)
def _O(m):
    m.stroke(240, T + 2, start=0.55, end=0.3).arc(300, M, 300, 306, 102, 102 + 392)
    m.dot(300, M)


@glyph("P", 70, 40)
def _P(m):
    stem(m, 0, start=0.6, end=0.9)
    m.stroke(0, T, start=1, end=0.6).to(170, T).arc(170, 495, 190, 153, 90, -90).to(30, 342)


@glyph("Q", 45, 30)
def _Q(m):
    m.stroke(240, T + 2, start=0.55, end=0.3).arc(300, M, 300, 306, 102, 102 + 392)
    m.stroke(300, 250, start=0.6, end=0.5).c(360, 120, 470, 20, 620, 26).curl(60, 410, 1)


@glyph("R", 70, 20)
def _R(m):
    stem(m, 0, start=0.6, end=0.9)
    m.stroke(0, T, start=1, end=0.9).to(160, T).arc(160, 500, 180, 148, 90, -90).to(20, 352)
    m.stroke(150, 352, start=0.9, end=0.5).c(300, 340, 340, 120, 420, 60).curl(56, 410, 1)


@glyph("S", 40, 40)
def _S(m):
    m.stroke(420, 566, start=0.5, end=0.5).arc(225, 505, 205, 146, 12, 270).arc(240, 203, 225, 151, 90, -190).curl_start(52, 400, 1).curl(52, 400, -1)


@glyph("T", 30, 30)
def _T(m):
    m.stroke(0, 610, start=0.5, end=0.5).c(170, 680, 350, 680, 520, 610).curl_start(52, 410, 1).curl(52, 410, -1)
    m.stroke(258, 660, start=0.9, end=0.55).c(236, 450, 282, 250, 258, B)


@glyph("U", 65, 65)
def _U(m):
    m.stroke(0, T, start=0.6, end=0.6).c(-6, 460, -10, 300, 0, 260).arc(240, 260, 240, 208, 180, 360).c(490, 300, 486, 460, 480, T)
    m.dot(240, 300)


@glyph("V", 30, 30)
def _V(m):
    m.stroke(0, T, start=0.55, end=0.55, soft=26).c(60, 420, 210, 160, 280, B).c(350, 160, 500, 420, 560, T)
    m.dot(280, 560)


@glyph("W", 30, 30)
def _W(m):
    m.stroke(0, T, start=0.55, end=0.55, soft=26).c(40, 420, 140, 160, 200, B).c(260, 200, 340, 440, 380, 520).c(420, 440, 500, 200, 560, B).c(620, 160, 720, 420, 760, T)


@glyph("X", 50, 50)
def _X(m):
    m.stroke(0, T, start=0.5, end=0.5).c(330, 600, 170, 100, 500, B)
    m.stroke(0, B, start=0.5, end=0.5).c(330, 100, 170, 600, 500, T)
    m.dot(-30, M)
    m.dot(530, M)


@glyph("Y", 30, 30)
def _Y(m):
    m.stroke(0, T, start=0.55, end=0.7, soft=24).c(20, 470, 160, 340, 270, 330)
    m.stroke(540, T, start=0.55, end=0.6, soft=24).c(520, 470, 380, 330, 270, 320).c(250, 220, 290, 140, 270, B)


@glyph("Z", 40, 30)
def _Z(m):
    m.stroke(10, T - 10, start=0.5, end=0.8, soft=30).c(150, T + 20, 320, T - 20, 460, T).c(300, 460, 160, 260, 20, B).c(160, B - 20, 320, B + 24, 470, B).curl(52, 420, 1)



XT, XM, ASC, DESC = 455, 253, 712, -190


def ascender(m, x, y1=B):
    return m.stroke(x, ASC, start=0.6, end=0.8).curl_start(58, 420, 1).c(x - 8, 500, x - 8, 250, x, y1)


def flick(s, x):
    return s.c(x + 4, B - 8, x + 40, B - 12, x + 76, B + 20)


def bowl(m, cx=185):
    m.arc(cx, XM, 180, 205, 30, 335, start=0.6, end=0.55)


@glyph("a", 40, 20)
def _a(m):
    bowl(m)
    flick(m.stroke(365, XT + 6, start=0.7, end=0.5).c(356, 320, 356, 160, 366, B + 26), 366)


@glyph("b", 60, 40)
def _b(m):
    ascender(m, 0)
    m.arc(205, XM, 190, 205, 160, -165, start=0.6, end=0.6)


@glyph("c", 40, 30)
def _c(m):
    m.arc(195, XM, 188, 210, -40, -322, start=0.5, end=0.9).curl(60, 440, -1, 0.3)


@glyph("d", 40, 20)
def _d(m):
    bowl(m)
    flick(m.stroke(365, ASC, start=0.6, end=0.5).curl_start(58, 420, -1).c(357, 500, 357, 250, 366, B + 26), 366)


@glyph("e", 40, 40)
def _e(m):
    m.stroke(30, 262, start=0.8, end=0.5).c(150, 280, 260, 250, 375, 267).arc(195, XM, 180, 205, 4, 318)


@glyph("f", 30, 10)
def _f(m):
    m.stroke(110, B, start=0.7, end=0.4).c(100, 300, 98, 520, 130, 610).c(160, 690, 260, 720, 330, 670).curl(52, 420, -1)
    m.stroke(-10, XT - 4, start=0.45, end=0.45).c(80, XT + 14, 180, XT - 16, 270, XT + 2)


@glyph("g", 40, 30)
def _g(m):
    bowl(m)
    m.stroke(365, XT + 6, start=0.7, end=0.4).c(356, 250, 368, 20, 352, -80).arc(200, -80, 152, 112, 0, -168).curl(52, 420, -1)


@glyph("h", 60, 20)
def _h(m):
    ascender(m, 0)
    flick(m.stroke(0, 320, start=0.9, end=0.5).c(50, XT + 25, 320, XT + 45, 336, 300).c(342, 200, 334, 120, 340, B + 26), 340)


@glyph("i", 60, 60)
def _i(m):
    m.stroke(0, XT, start=0.7, end=0.7).c(10, 320, -10, 180, 0, B)
    m.dot(0, XT + 160)


@glyph("j", 10, 60)
def _j(m):
    m.stroke(200, XT, start=0.7, end=0.4).c(196, 250, 206, 20, 196, -80).arc(90, -80, 106, 100, 0, -170).curl(52, 420, -1)
    m.dot(200, XT + 160)


@glyph("k", 60, 20)
def _k(m):
    ascender(m, 0)
    m.stroke(330, XT, start=0.45, end=0.45, soft=24).c(230, 380, 90, 300, -40, 250).c(100, 220, 240, 140, 340, B + 10).curl(52, 420, 1)


@glyph("l", 60, 20)
def _l(m):
    m.stroke(0, ASC, start=0.6, end=0.5, soft=30).curl_start(58, 420, 1).c(-8, 500, -8, 200, 0, B + 20).c(30, B - 10, 120, B - 6, 160, B + 10).curl(52, 420, 1)


@glyph("m", 60, 20)
def _m(m):
    m.stroke(0, XT, start=0.7, end=0.75).c(-6, 330, -6, 180, 0, B)
    m.stroke(0, 320, start=0.9, end=0.75).c(30, XT + 30, 230, XT + 35, 245, 300).c(250, 200, 244, 120, 248, B)
    flick(m.stroke(248, 320, start=0.9, end=0.5).c(278, XT + 30, 478, XT + 35, 490, 300).c(496, 200, 488, 120, 494, B + 26), 494)


@glyph("n", 60, 20)
def _n(m):
    m.stroke(0, XT, start=0.7, end=0.75).c(-6, 330, -6, 180, 0, B)
    flick(m.stroke(0, 320, start=0.9, end=0.5).c(50, XT + 25, 320, XT + 45, 336, 300).c(342, 200, 334, 120, 340, B + 26), 340)


@glyph("o", 40, 40)
def _o(m):
    m.arc(200, XM, 200, 212, 100, 492, start=0.55, end=0.3)
    m.dot(200, XM, 38)


@glyph("p", 60, 40)
def _p(m):
    m.stroke(0, XT + 10, start=0.7, end=0.4).c(-8, 250, -8, 0, 0, DESC)
    m.arc(205, XM, 190, 205, 160, -165, start=0.6, end=0.6)


@glyph("q", 40, 20)
def _q(m):
    bowl(m)
    m.stroke(365, XT + 6, start=0.7, end=0.4).c(356, 250, 366, 0, 362, -120).curl(52, 420, 1)


@glyph("r", 60, 10)
def _r(m):
    m.stroke(0, XT, start=0.7, end=0.8).c(-6, 330, -6, 180, 0, B)
    m.stroke(0, 320, start=0.9, end=0.4).c(40, XT + 30, 180, XT + 40, 260, XT - 10).curl(52, 420, -1)


@glyph("s", 40, 40)
def _s(m):
    m.arc(170, 352, 150, 100, 12, 270, start=0.5, end=0.5).arc(178, 152, 168, 103, 90, -190).curl_start(34, 400, 1).curl(52, 420, -1)


@glyph("t", 20, 20)
def _t(m):
    m.stroke(110, XT + 170, start=0.5, end=0.5).c(100, 350, 98, 200, 110, B + 40).c(130, B - 10, 220, B - 10, 260, B + 20).curl(52, 420, 1)
    m.stroke(-20, XT - 4, start=0.45, end=0.45).c(70, XT + 14, 170, XT - 16, 260, XT + 2)


@glyph("u", 60, 20)
def _u(m):
    m.stroke(0, XT, start=0.6, end=0.8).to(0, 210).arc(170, 210, 170, 160, 180, 360).to(340, XT)
    flick(m.stroke(340, XT, start=0.7, end=0.5).c(334, 330, 334, 180, 340, B + 26), 340)


@glyph("v", 25, 25)
def _v(m):
    m.stroke(0, XT, start=0.55, end=0.55, soft=24).c(40, 300, 140, 120, 195, B).c(250, 120, 350, 300, 390, XT)


@glyph("w", 25, 25)
def _w(m):
    m.stroke(0, XT, start=0.55, end=0.55, soft=24).c(30, 300, 100, 120, 145, B).c(190, 140, 240, 280, 280, 330).c(320, 280, 370, 140, 415, B).c(460, 120, 530, 300, 560, XT)


@glyph("x", 40, 40)
def _x(m):
    m.stroke(0, XT, start=0.5, end=0.5).c(250, 420, 140, 90, 380, B)
    m.stroke(0, B, start=0.5, end=0.5).c(250, 90, 140, 420, 380, XT)


@glyph("y", 25, 25)
def _y(m):
    m.stroke(0, XT, start=0.55, end=0.7, soft=24).c(30, 300, 120, 160, 200, 130)
    m.stroke(395, XT, start=0.55, end=0.4, soft=24).c(360, 250, 240, -20, 120, -120).curl(52, 420, -1)


@glyph("z", 35, 25)
def _z(m):
    m.stroke(10, XT - 6, start=0.5, end=0.8, soft=26).c(100, XT + 14, 230, XT - 16, 340, XT).c(230, 300, 110, 170, 15, B).c(110, B - 16, 230, B + 18, 345, B).curl(52, 420, 1)


@glyph("0", 45, 45)
def _0(m):
    m.arc(225, M, 225, 300, 100, 492, start=0.55, end=0.3)


@glyph("1", 40, 60)
def _1(m):
    m.stroke(20, 540, start=0.4, end=0.7).c(90, 580, 160, 630, 200, T + 10).c(194, 450, 206, 250, 200, B)


@glyph("2", 40, 30)
def _2(m):
    m.stroke(40, 500, start=0.5, end=0.5, soft=20).c(50, 620, 150, T + 14, 240, T + 14).c(350, T + 14, 420, 560, 400, 470).c(380, 360, 200, 230, 20, B).c(140, B - 16, 290, B + 20, 420, B).curl(52, 420, 1)


@glyph("3", 40, 40)
def _3(m):
    m.arc(210, 500, 180, 150, 150, -90, start=0.5, end=0.8).arc(210, 202, 205, 150, 90, -150).curl(52, 420, -1)


@glyph("4", 30, 30)
def _4(m):
    m.stroke(330, T, start=0.6, end=0.7, soft=20).c(240, 520, 110, 360, 10, 220).c(150, 232, 300, 212, 450, 232)
    m.stroke(330, 450, start=0.7, end=0.8).c(322, 320, 338, 160, 330, B)


@glyph("5", 40, 40)
def _5(m):
    m.stroke(90, T, start=0.8, end=0.5).c(200, T + 16, 300, T - 16, 400, T + 4)
    m.stroke(90, T, start=0.9, end=0.9, soft=22).c(84, 560, 80, 480, 74, 410).c(120, 440, 180, 452, 230, 452).arc(230, 252, 200, 200, 90, -150).curl(52, 420, -1)


@glyph("6", 40, 40)
def _6(m):
    m.stroke(370, T, start=0.5, end=0.4).c(250, 630, 50, 520, 30, 230).arc(222, 222, 192, 178, 178, 538)


@glyph("7", 30, 30)
def _7(m):
    m.stroke(20, T - 6, start=0.6, end=0.6, soft=22).c(150, T + 14, 300, T - 16, 430, T).c(310, 500, 210, 300, 170, B)
    m.stroke(110, M, start=0.45, end=0.45).c(200, M + 12, 300, M - 12, 400, M + 2)


@glyph("8", 40, 40)
def _8(m):
    m.arc(215, 500, 165, 145, 260, 652, start=0.5, end=0.3)
    m.arc(215, 205, 200, 158, 80, 472, start=0.5, end=0.3)


@glyph("9", 40, 40)
def _9(m):
    m.stroke(60, B, start=0.5, end=0.4).c(180, 70, 380, 180, 400, 470).arc(208, 478, 192, 178, -2, 358)


@glyph(",", 40, 40)
def _comma(m):
    m.dot(46, 50, 46)
    m.stroke(76, 50, start=0.9, end=0.35).c(80, -10, 50, -80, -10, -130)


@glyph(";", 40, 40)
def _semicolon(m):
    m.dot(46, 50, 46)
    m.stroke(76, 50, start=0.9, end=0.35).c(80, -10, 50, -80, -10, -130)
    m.dot(46, XT - 40, 46)


@glyph(":", 40, 40)
def _colon(m):
    m.dot(46, 50, 46)
    m.dot(46, XT - 40, 46)


@glyph("!", 50, 50)
def _exclam(m):
    m.stroke(46, T + 20, start=1, end=0.45).c(56, 500, 36, 350, 46, 230)
    m.dot(46, 50, 46)


@glyph("?", 30, 40)
def _question(m):
    m.stroke(20, 520, start=0.5, end=0.45, soft=20).c(30, T + 20, 330, T + 30, 320, 520).c(312, 420, 180, 390, 170, 230)
    m.dot(170, 50, 46)


@glyph("'", 50, 50)
def _quotesingle(m):
    m.stroke(40, T + 40, start=1, end=0.4).c(46, 600, 36, 540, 30, 480)


@glyph("\u2019", 40, 40)
def _quoteright(m):
    m.dot(46, T - 10, 46)
    m.stroke(76, T - 10, start=0.9, end=0.35).c(80, 560, 50, 500, -10, 450)


@glyph('"', 50, 50)
def _quotedbl(m):
    m.stroke(40, T + 40, start=1, end=0.4).c(46, 600, 36, 540, 30, 480)
    m.stroke(170, T + 40, start=1, end=0.4).c(176, 600, 166, 540, 160, 480)


@glyph("-", 40, 40)
def _hyphen(m):
    m.stroke(0, 270, start=0.6, end=0.5).c(80, 292, 170, 250, 250, 274)


@glyph("(", 50, 20)
def _parenleft(m):
    m.stroke(200, T + 90, start=0.5, end=0.5).c(-30, 520, -30, 100, 200, -110)


@glyph(")", 20, 50)
def _parenright(m):
    m.stroke(0, T + 90, start=0.5, end=0.5).c(230, 520, 230, 100, 0, -110)


@glyph("/", 20, 20)
def _slash(m):
    m.stroke(0, -90, start=0.5, end=0.5).c(110, 200, 220, 450, 330, T + 70)


@glyph("&", 40, 30)
def _ampersand(m):
    m.stroke(470, B, start=0.5, end=0.6, soft=20).c(320, 200, 90, 420, 120, 560).c(140, T + 20, 320, T + 20, 320, 560).c(320, 450, 30, 360, 30, 200).c(30, 40, 300, 20, 440, 260).curl(52, 420, 1)


@glyph("@", 40, 40)
def _at(m):
    m.arc(310, 280, 120, 140, 30, 330, start=0.6, end=0.6)
    m.stroke(430, 420, start=0.7, end=0.6).c(424, 300, 420, 150, 480, 140).c(560, 130, 620, 260, 620, 330).c(620, 560, 470, T + 20, 310, T + 20).c(120, T + 20, 0, 520, 0, 300).c(0, 80, 160, -60, 360, -40).c(430, -36, 490, -10, 520, 20)


@glyph(".", 40, 40)
def _period(m):
    m.dot(0, 46, 46)


MT = XT + 88
CAP = T - XT


def lift(m, fn, dy):
    since = m.mark()
    fn(m)
    m.shift(since, 0, dy)


@glyph("\u0301", None, None)
def _acutecomb(m):
    m.stroke(-46, MT, start=0.9, end=0.35).c(-10, MT + 50, 30, MT + 100, 70, MT + 140)


@glyph("\u0300", None, None)
def _gravecomb(m):
    m.stroke(46, MT, start=0.9, end=0.35).c(10, MT + 50, -30, MT + 100, -70, MT + 140)


@glyph("\u0302", None, None)
def _circumflexcomb(m):
    m.stroke(-120, MT, start=0.5, end=0.5, soft=14).c(-80, MT + 50, -30, MT + 110, 0, MT + 130).c(30, MT + 110, 80, MT + 50, 120, MT)


@glyph("\u030C", None, None)
def _caroncomb(m):
    m.stroke(-120, MT + 130, start=0.5, end=0.5, soft=14).c(-80, MT + 80, -30, MT + 20, 0, MT).c(30, MT + 20, 80, MT + 80, 120, MT + 130)


@glyph("\u0303", None, None)
def _tildecomb(m):
    m.stroke(-140, MT + 30, start=0.5, end=0.5).c(-100, MT + 120, -40, MT + 110, 0, MT + 70).c(40, MT + 30, 100, MT + 20, 140, MT + 110)


@glyph("\u0304", None, None)
def _macroncomb(m):
    m.stroke(-130, MT + 60, start=0.5, end=0.5).c(-40, MT + 84, 40, MT + 44, 130, MT + 66)


@glyph("\u0306", None, None)
def _brevecomb(m):
    m.arc(0, MT + 130, 115, 110, 190, 350, start=0.5, end=0.5)


@glyph("\u0307", None, None)
def _dotaccentcomb(m):
    m.dot(0, MT + 60, 46)


@glyph("\u0308", None, None)
def _dieresiscomb(m):
    m.dot(-90, MT + 60, 44)
    m.dot(90, MT + 60, 44)


@glyph("\u030A", None, None)
def _ringcomb(m):
    m.arc(0, MT + 75, 64, 64, 100, 492, start=0.5, end=0.3, scale=0.7)


@glyph("\u030B", None, None)
def _hungarumlautcomb(m):
    for dx in (-80, 80):
        m.stroke(dx - 46, MT, start=0.9, end=0.35).c(dx - 10, MT + 50, dx + 30, MT + 100, dx + 70, MT + 140)


@glyph("\u0326", None, None)
def _commaaccentcomb(m):
    m.dot(0, -90, 40)
    m.stroke(26, -90, start=0.9, end=0.35, scale=0.85).c(30, -140, 6, -190, -44, -230)


@glyph("\u0327", None, None)
def _cedillacomb(m):
    m.stroke(0, 40, start=0.8, end=0.6, scale=0.8).c(4, -10, 0, -40, 10, -70).c(80, -80, 110, -150, 60, -190).curl(30, 380, -1)


@glyph("\u0328", None, None)
def _ogonekcomb(m):
    m.stroke(0, 40, start=0.8, end=0.6, scale=0.8).c(-70, -20, -90, -120, -20, -160).curl(32, 380, 1)


@glyph("\u0312", None, None)
def _commaturnedabovecomb(m):
    m.dot(0, MT + 110, 40)
    m.stroke(-26, MT + 110, start=0.9, end=0.35, scale=0.85).c(-30, MT + 60, -10, MT + 20, 30, MT - 10)


@glyph("\u0323", None, None)
def _dotbelowcomb(m):
    m.dot(0, -110, 46)


@glyph("caroncomb.alt", None, None)
def _caroncomb_alt(m):
    m.stroke(30, 760, start=0.9, end=0.35).c(34, 700, 20, 650, -10, 600)


@glyph("\u0131", 60, 60)
def _dotlessi(m):
    m.stroke(0, XT, start=0.7, end=0.7).c(10, 320, -10, 180, 0, B)


@glyph("\u0237", 10, 60)
def _dotlessj(m):
    m.stroke(200, XT, start=0.7, end=0.4).c(196, 250, 206, 20, 196, -80).arc(90, -80, 106, 100, 0, -170).curl(52, 420, -1)


def hbar(m, x0, x1, y):
    m.stroke(x0, y, start=0.5, end=0.5).c(x0 + (x1 - x0) * 0.35, y + 16, x0 + (x1 - x0) * 0.65, y - 16, x1, y + 4)


@glyph("\u00D0", 40, 45)
def _Eth(m):
    _D(m)
    hbar(m, -70, 170, 350)


@glyph("\u0110", 40, 45)
def _Dcroat(m):
    _Eth(m)


@glyph("\u0111", 40, 10)
def _dcroat(m):
    _d(m)
    hbar(m, 230, 470, 620)


@glyph("\u0126", 50, 50)
def _Hbar(m):
    _H(m)
    hbar(m, -60, 530, 545)


@glyph("\u0127", 30, 20)
def _hbar(m):
    _h(m)
    hbar(m, -80, 170, 600)


@glyph("\u0141", 40, 30)
def _Lslash(m):
    _L(m)
    m.stroke(-60, 260, start=0.5, end=0.5).c(0, 300, 80, 360, 160, 420)


@glyph("\u0142", 40, 20)
def _lslash(m):
    _l(m)
    m.stroke(-90, 300, start=0.5, end=0.5).c(-30, 340, 40, 390, 100, 440)


@glyph("\u00D8", 45, 45)
def _Oslash(m):
    _O(m)
    m.stroke(-20, -30, start=0.5, end=0.5).c(200, 250, 400, 450, 620, 730)


@glyph("\u00F8", 40, 40)
def _oslash(m):
    _o(m)
    m.stroke(-20, -20, start=0.5, end=0.5).c(140, 160, 280, 360, 420, 530)


@glyph("\u00DE", 70, 40)
def _Thorn(m):
    stem(m, 0, start=0.6, end=0.9)
    m.stroke(0, 530, start=0.9, end=0.6).to(170, 530).arc(170, 380, 190, 150, 90, -90).to(30, 230)


@glyph("\u00FE", 60, 40)
def _thorn(m):
    m.stroke(0, ASC, start=0.6, end=0.4).curl_start(58, 420, 1).c(-8, 400, -8, 0, 0, DESC)
    m.arc(205, XM, 190, 205, 160, -165, start=0.6, end=0.6)


@glyph("\u00F0", 40, 40)
def _eth(m):
    m.arc(195, 230, 185, 200, 60, 420, start=0.6, end=0.6)
    m.stroke(330, 380, start=0.6, end=0.4).c(320, 520, 250, 620, 120, 700)
    m.stroke(110, 560, start=0.45, end=0.45).c(200, 610, 290, 640, 380, 700)


@glyph("\u00DF", 60, 40)
def _germandbls(m):
    m.stroke(0, B, start=0.7, end=0.6).c(-8, 300, -10, 560, 40, 640).c(100, 740, 330, 730, 330, 590).c(330, 480, 200, 450, 170, 420).c(380, 400, 420, 300, 410, 220).c(400, 80, 260, 30, 150, 70)


@glyph("\u1E9E", 70, 40)
def _Germandbls(m):
    m.stroke(0, B, start=0.7, end=0.6).c(-8, 300, -10, 520, 40, 600).c(110, 700, 380, 700, 470, T).c(330, 500, 250, 420, 210, 400).c(440, 400, 500, 300, 490, 210).c(480, 70, 330, 20, 200, 70)


@glyph("\u00C6", 40, 40)
def _AE(m):
    m.stroke(20, B, start=0.5, end=0.5, soft=22).c(80, 260, 200, 520, 330, T)
    m.stroke(330, T, start=0.9, end=0.5).c(450, T + 16, 560, T - 16, 680, T + 6).curl(46, 400, 1)
    m.stroke(330, T, start=0.9, end=0.5, soft=18).c(320, 450, 340, 250, 340, B).c(450, B - 14, 560, B + 18, 680, B).curl(46, 400, 1)
    m.stroke(350, 360, start=0.8, end=0.5).c(430, 376, 520, 344, 600, 362)
    m.stroke(100, 230, start=0.45, end=0.5).c(180, 250, 260, 214, 330, 236)


@glyph("\u00E6", 40, 40)
def _ae(m):
    _a(m)
    since = m.mark()
    _e(m)
    m.shift(since, 330, 0)


@glyph("\u0152", 45, 40)
def _OE(m):
    m.arc(300, M, 290, 306, 75, 285, start=0.55, end=0.55)
    m.stroke(380, T + 6, start=0.6, end=0.6, soft=18).c(370, 450, 390, 250, 380, B - 4)
    m.stroke(380, T + 6, start=0.9, end=0.5).c(480, T + 20, 580, T - 16, 690, T + 6).curl(46, 400, 1)
    m.stroke(380, B - 4, start=0.9, end=0.5).c(480, B - 18, 580, B + 18, 690, B).curl(46, 400, 1)
    m.stroke(400, M, start=0.8, end=0.5).c(470, M + 16, 560, M - 16, 640, M + 2)


@glyph("\u0153", 40, 40)
def _oe(m):
    m.arc(200, XM, 200, 212, 100, 492, start=0.55, end=0.3)
    since = m.mark()
    _e(m)
    m.shift(since, 370, 0)


@glyph("\u00AA", 40, 40)
def _ordfeminine(m):
    _a(m)
    m.post = (0.56, 0, 0, 0.56, 0, 390)


@glyph("\u00BA", 40, 40)
def _ordmasculine(m):
    m.arc(200, XM, 200, 212, 100, 492, start=0.55, end=0.3)
    m.post = (0.56, 0, 0, 0.56, 0, 390)


@glyph("$", 40, 40)
def _dollar(m):
    m.stroke(360, 540, start=0.5, end=0.5).arc(200, 480, 170, 128, 12, 270).arc(214, 214, 196, 138, 90, -190).curl_start(44, 400, 1).curl(44, 400, -1)
    m.stroke(206, T + 70, start=0.4, end=0.4).c(200, 450, 212, 200, 206, -60)


@glyph("%", 30, 30)
def _percent(m):
    m.arc(120, 520, 110, 130, 100, 470, start=0.5, end=0.5, scale=0.75)
    m.arc(520, 180, 110, 130, 100, 470, start=0.5, end=0.5, scale=0.75)
    m.stroke(40, B, start=0.5, end=0.5).c(200, 250, 420, 480, 600, T)


@glyph("+", 40, 40)
def _plus(m):
    m.stroke(0, 300, start=0.6, end=0.5).c(110, 320, 230, 284, 340, 304)
    m.stroke(170, 140, start=0.6, end=0.5).c(164, 250, 178, 360, 170, 470)


@glyph("\u2212", 40, 40)
def _minus(m):
    m.stroke(0, 300, start=0.6, end=0.5).c(110, 320, 230, 284, 340, 304)


@glyph("=", 40, 40)
def _equal(m):
    m.stroke(0, 390, start=0.6, end=0.5).c(110, 410, 230, 374, 340, 394)
    m.stroke(0, 210, start=0.6, end=0.5).c(110, 230, 230, 194, 340, 214)


@glyph("<", 40, 40)
def _less(m):
    m.stroke(330, 510, start=0.5, end=0.6, soft=14).c(230, 430, 110, 350, 0, 310).c(110, 270, 230, 190, 330, 100)


@glyph(">", 40, 40)
def _greater(m):
    m.stroke(0, 510, start=0.5, end=0.6, soft=14).c(100, 430, 220, 350, 330, 310).c(220, 270, 100, 190, 0, 100)


@glyph("\u00D7", 40, 40)
def _multiply(m):
    m.stroke(0, 470, start=0.5, end=0.5).c(110, 360, 200, 250, 300, 140)
    m.stroke(0, 140, start=0.5, end=0.5).c(110, 250, 200, 360, 300, 470)


@glyph("\u00F7", 40, 40)
def _divide(m):
    m.stroke(0, 300, start=0.6, end=0.5).c(110, 320, 230, 284, 340, 304)
    m.dot(170, 470, 42)
    m.dot(170, 136, 42)


@glyph("^", 40, 40)
def _asciicircum(m):
    m.stroke(0, 360, start=0.5, end=0.5, soft=14).c(60, 460, 120, 560, 160, T).c(200, 560, 260, 460, 320, 360)


@glyph("~", 40, 40)
def _asciitilde(m):
    m.stroke(0, 270, start=0.5, end=0.5).c(50, 380, 120, 370, 170, 320).c(220, 270, 290, 260, 340, 360)


@glyph("|", 70, 70)
def _bar(m):
    m.stroke(0, -150, start=0.6, end=0.6).c(10, 150, -10, 450, 0, T + 110)


@glyph("_", 10, 10)
def _underscore(m):
    m.stroke(0, -90, start=0.6, end=0.6).c(150, -70, 300, -110, 450, -86)


@glyph("\\", 20, 20)
def _backslash(m):
    m.stroke(0, T + 70, start=0.5, end=0.5).c(110, 450, 220, 200, 330, -90)


@glyph("#", 30, 30)
def _numbersign(m):
    m.stroke(130, B - 20, start=0.5, end=0.5).c(150, 250, 180, 450, 200, T)
    m.stroke(320, B - 20, start=0.5, end=0.5).c(340, 250, 370, 450, 390, T)
    m.stroke(20, 430, start=0.5, end=0.5).c(170, 450, 330, 414, 480, 434)
    m.stroke(0, 250, start=0.5, end=0.5).c(150, 270, 310, 234, 460, 254)


@glyph("*", 30, 30)
def _asterisk(m):
    cx, cy, r = 200, 500, 200
    for a in (90, 210, 330):
        x, y = cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))
        m.stroke(cx, cy, start=0.9, end=0.4).to(x, y)
    m.dot(cx, cy, 44)


@glyph("[", 70, 20)
def _bracketleft(m):
    m.stroke(180, T + 90, start=0.6, end=0.6, soft=12).to(10, T + 90).c(0, 400, 0, 100, 10, -110).to(180, -110)


@glyph("]", 20, 70)
def _bracketright(m):
    m.stroke(0, T + 90, start=0.6, end=0.6, soft=12).to(170, T + 90).c(180, 400, 180, 100, 170, -110).to(0, -110)


@glyph("{", 50, 30)
def _braceleft(m):
    m.stroke(240, T + 90, start=0.5, end=0.9, soft=20).c(130, T + 80, 120, 560, 120, 430).c(120, 340, 90, 280, 0, 270)
    m.stroke(0, 270, start=0.9, end=0.5, soft=20).c(90, 260, 120, 200, 120, 110).c(120, -20, 130, -100, 240, -110)


@glyph("}", 30, 50)
def _braceright(m):
    m.stroke(0, T + 90, start=0.5, end=0.9, soft=20).c(110, T + 80, 120, 560, 120, 430).c(120, 340, 150, 280, 240, 270)
    m.stroke(240, 270, start=0.9, end=0.5, soft=20).c(150, 260, 120, 200, 120, 110).c(120, -20, 110, -100, 0, -110)


@glyph("\u00A1", 50, 50)
def _exclamdown(m):
    _exclam(m)
    m.post = (-1, 0, 0, -1, 92, XT + 46)


@glyph("\u00BF", 40, 30)
def _questiondown(m):
    _question(m)
    m.post = (-1, 0, 0, -1, 340, XT + 46)


@glyph("\u00B7", 40, 40)
def _periodcentered(m):
    m.dot(0, 300, 46)


@glyph("periodcentered.loclCAT", 20, 20)
def _periodcentered_cat(m):
    m.dot(0, 300, 46)


@glyph("periodcentered.loclCAT.case", 20, 20)
def _periodcentered_cat_case(m):
    m.dot(0, 370, 46)


@glyph("\u2022", 50, 50)
def _bullet(m):
    m.dot(0, 300, 80)


@glyph("\u2026", 40, 40)
def _ellipsis(m):
    for x in (0, 180, 360):
        m.dot(x, 46, 46)


@glyph("\u2013", 30, 30)
def _endash(m):
    m.stroke(0, 270, start=0.6, end=0.5).c(140, 292, 300, 250, 440, 274)


@glyph("\u2014", 30, 30)
def _emdash(m):
    m.stroke(0, 270, start=0.6, end=0.5).c(300, 296, 600, 246, 900, 274)


def quote(m, x, y):
    m.dot(x + 46, y, 46)
    m.stroke(x + 76, y, start=0.9, end=0.35).c(x + 80, y - 60, x + 50, y - 120, x - 10, y - 170)


@glyph("\u2018", 40, 40)
def _quoteleft(m):
    quote(m, 0, T - 10)
    m.post = (-1, 0, 0, -1, 92, 2 * T - 180)


@glyph("\u201A", 40, 40)
def _quotesinglbase(m):
    quote(m, 0, 50)


@glyph("\u201C", 40, 40)
def _quotedblleft(m):
    quote(m, 0, T - 10)
    quote(m, 150, T - 10)
    m.post = (-1, 0, 0, -1, 242, 2 * T - 180)


@glyph("\u201D", 40, 40)
def _quotedblright(m):
    quote(m, 0, T - 10)
    quote(m, 150, T - 10)


@glyph("\u201E", 40, 40)
def _quotedblbase(m):
    quote(m, 0, 50)
    quote(m, 150, 50)


def chevron(m, x, flip):
    a, b = (x + 150, x) if not flip else (x, x + 150)
    m.stroke(a, 440, start=0.5, end=0.6, soft=12).c((a + b) / 2, 380, b + (20 if not flip else -20), 330, b, 290).c((a + b) / 2, 240, a, 190, a, 140)


@glyph("\u2039", 40, 40)
def _guilsinglleft(m):
    chevron(m, 0, False)


@glyph("\u203A", 40, 40)
def _guilsinglright(m):
    chevron(m, 0, True)


@glyph("\u00AB", 40, 40)
def _guillemetleft(m):
    chevron(m, 0, False)
    chevron(m, 170, False)


@glyph("\u00BB", 40, 40)
def _guillemetright(m):
    chevron(m, 0, True)
    chevron(m, 170, True)


@glyph("\u00A2", 40, 30)
def _cent(m):
    _c(m)
    m.stroke(200, -40, start=0.4, end=0.4).c(194, 200, 206, 400, 200, XT + 110)


@glyph("\u00A3", 40, 30)
def _sterling(m):
    m.stroke(400, 520, start=0.5, end=0.6, soft=20).c(400, T + 30, 140, T + 30, 150, 500).c(160, 380, 220, 250, 160, 140).c(110, 70, 40, 60, 10, B).c(150, B - 16, 300, B + 20, 430, B).curl(52, 420, 1)
    m.stroke(20, 330, start=0.5, end=0.5).c(110, 346, 230, 316, 320, 334)


@glyph("\u00A5", 30, 30)
def _yen(m):
    _Y(m)
    hbar(m, 100, 440, 260)
    hbar(m, 100, 440, 150)


@glyph("\u20AC", 30, 30)
def _euro(m):
    _C(m)
    hbar(m, -40, 300, 400)
    hbar(m, -40, 280, 270)


@glyph("\u00A7", 40, 40)
def _section(m):
    m.stroke(320, 600, start=0.5, end=0.5).arc(180, 520, 150, 110, 15, 270).arc(190, 300, 160, 110, 90, -90).arc(190, 80, 160, 110, 90, -170).curl(44, 400, -1)
    m.stroke(60, 410, start=0.5, end=0.5).arc(190, 300, 160, 110, 150, 270)


@glyph("\u00B6", 40, 50)
def _paragraph(m):
    m.arc(170, 480, 160, 160, 90, 270, start=0.6, end=0.9)
    m.stroke(170, 640, start=0.6, end=0.6).to(400, 640)
    m.stroke(250, 640, start=0.8, end=0.6).c(244, 400, 256, 150, 250, -60)
    m.stroke(400, 640, start=0.8, end=0.6).c(394, 400, 406, 150, 400, -60)


@glyph("\u00A9", 40, 40)
def _copyright(m):
    m.arc(330, M, 320, 320, 100, 492, start=0.5, end=0.3, scale=0.6)
    m.arc(340, M, 140, 160, -40, -320, start=0.5, end=0.6, scale=0.75)


@glyph("\u00AE", 40, 40)
def _registered(m):
    m.arc(330, M, 320, 320, 100, 492, start=0.5, end=0.3, scale=0.6)
    m.stroke(240, 180, start=0.7, end=0.7, scale=0.75).to(240, 520).to(340, 520).arc(340, 445, 90, 75, 90, -90).to(250, 370)
    m.stroke(330, 370, start=0.7, end=0.5, scale=0.75).c(370, 320, 400, 240, 440, 180)


@glyph("\u00B0", 40, 40)
def _degree(m):
    m.arc(110, 560, 100, 100, 100, 492, start=0.5, end=0.3, scale=0.7)


@glyph(".notdef", 50, 50)
def _notdef(m):
    m.stroke(0, 0, start=1, end=1, soft=0, scale=0.5).to(0, T).to(400, T).to(400, 0).to(0, 0).to(0, 40)


@glyph("\u2122", 30, 30)
def _trademark(m):
    m.stroke(0, T, start=0.6, end=0.6).c(80, T + 8, 160, T - 8, 240, T)
    m.stroke(120, T, start=0.7, end=0.6).c(116, 560, 124, 480, 120, 400)
    m.stroke(300, 400, start=0.6, end=0.6, soft=14).c(298, 500, 300, 580, 304, T).c(340, 560, 380, 500, 410, 470).c(440, 500, 480, 560, 520, T).c(524, 580, 526, 500, 524, 400)
    m.post = (0.85, 0, 0, 0.85, 0, 100)


@glyph("\u014A", 70, 60)
def _Eng(m):
    m.stroke(0, B, start=0.75, end=0.6, soft=26).c(-8, 260, -8, 480, 0, T).c(120, 420, 330, 280, 450, B)
    m.stroke(450, T, start=0.7, end=0.4).c(458, 450, 446, 100, 450, -60).arc(344, -60, 106, 100, 0, -170).curl(52, 420, -1)


@glyph("\u014B", 60, 20)
def _eng(m):
    m.stroke(0, XT, start=0.7, end=0.75).c(-6, 330, -6, 180, 0, B)
    m.stroke(0, 320, start=0.9, end=0.4).c(50, XT + 25, 320, XT + 45, 336, 300).c(342, 200, 334, 20, 340, -80).arc(234, -80, 106, 100, 0, -170).curl(52, 420, -1)


@glyph("\u01B7", 40, 40)
def _Ezh(m):
    m.stroke(10, T - 10, start=0.5, end=0.8, soft=30).c(150, T + 20, 320, T - 20, 460, T).c(390, 540, 310, 420, 230, 352).arc(230, 202, 215, 150, 90, -150).curl(52, 420, -1)


@glyph("\u0292", 40, 30)
def _ezh(m):
    m.stroke(10, XT - 6, start=0.5, end=0.8, soft=26).c(100, XT + 14, 230, XT - 16, 340, XT).c(290, 340, 230, 260, 180, 200).arc(180, 30, 180, 170, 90, -150).curl(52, 420, -1)


@glyph("\u017F", 30, 0)
def _longs(m):
    m.stroke(110, B, start=0.7, end=0.4).c(100, 300, 98, 520, 130, 610).c(160, 690, 260, 720, 330, 670).curl(52, 420, -1)


@glyph("\u02BB", 40, 40)
def _commaturned(m):
    _quoteleft(m)


@glyph("\u0166", 30, 30)
def _Tbar(m):
    _T(m)
    hbar(m, 130, 390, 340)


@glyph("\u0167", 20, 20)
def _tbar(m):
    _t(m)
    hbar(m, 0, 220, 270)


@glyph("\u01E4", 45, 30)
def _Gstroke(m):
    _G(m)
    hbar(m, 400, 640, 200)


@glyph("\u01E5", 40, 0)
def _gstroke(m):
    _g(m)
    hbar(m, 240, 480, 10)


@glyph("\u20B9", 40, 40)
def _rupee(m):
    hbar(m, 0, 420, T)
    hbar(m, 0, 420, 500)
    m.stroke(80, T, start=0.9, end=0.7).arc(80, 500, 210, 148, 90, -90).to(20, 352)
    m.stroke(60, 352, start=0.7, end=0.5, soft=20).c(160, 300, 280, 170, 360, B + 10).curl(52, 420, 1)


@glyph("\u25CC", 60, 60)
def _dottedcircle(m):
    for i in range(12):
        a = math.radians(90 + i * 30)
        m.dot(220 + 210 * math.cos(a), 250 + 210 * math.sin(a), 22)


@glyph("\u0329", None, None)
def _verticallinebelowcomb(m):
    m.stroke(0, -70, start=0.9, end=0.5, scale=0.8).c(-4, -120, 4, -170, 0, -220)


@glyph("\u02BC", 40, 40)
def _apostrophemod(m):
    _quoteright(m)


@glyph("\u0186", 30, 45)
def _Oopen(m):
    _C(m)
    m.post = (-1, 0, 0, 1, 0, 0)


@glyph("\u0254", 30, 40)
def _oopen(m):
    _c(m)
    m.post = (-1, 0, 0, 1, 0, 0)


@glyph("\u0190", 40, 40)
def _Eopen(m):
    _3(m)
    m.post = (-1, 0, 0, 1, 0, 0)


@glyph("\u025B", 40, 40)
def _eopen(m):
    m.arc(170, 352, 140, 100, 150, -90, start=0.5, end=0.8).arc(170, 152, 165, 103, 90, -150).curl(52, 420, -1)
    m.post = (-1, 0, 0, 1, 0, 0)


@glyph("\u019D", 40, 70)
def _Nhookleft(m):
    m.stroke(0, T, start=0.75, end=0.4).c(-8, 450, 8, 100, 0, -60).arc(-106, -60, 106, 100, 0, -170).curl(52, 420, -1)
    m.stroke(0, T, start=0.75, end=0.6, soft=26).c(120, 420, 330, 280, 450, B).c(458, 260, 458, 480, 450, T)


@glyph("\u0272", 30, 20)
def _nhookleft(m):
    m.stroke(0, XT, start=0.7, end=0.4).c(-6, 330, -6, 100, 0, -80).arc(-106, -80, 106, 100, 0, -170).curl(52, 420, -1)
    flick(m.stroke(0, 320, start=0.9, end=0.5).c(50, XT + 25, 320, XT + 45, 336, 300).c(342, 200, 334, 120, 340, B + 26), 340)


def hook_left(m, x, y0, y1):
    m.stroke(x, y0, start=0.8, end=0.7).c(x - 16, 250, x - 16, 450, x, y1 - 40).c(x + 8, y1 + 70, x - 80, y1 + 110, x - 150, y1 + 40).curl(46, 400, 1)


def hook_right(m, x, y0, y1):
    m.stroke(x, y0, start=0.8, end=0.7).c(x - 8, 250, x - 8, 450, x, y1 - 60).c(x - 6, y1 + 50, x + 90, y1 + 90, x + 150, y1 + 20).curl(46, 400, -1)


@glyph("\u0181", 40, 40)
def _Bhook(m):
    hook_left(m, 0, B, T)
    m.stroke(0, T, start=1, end=0.6).to(150, T).arc(150, 517, 150, 131, 90, -90).to(30, 386)
    m.stroke(30, 386, start=0.6, end=0.9).to(180, 386).arc(180, 219, 180, 167, 90, -90).to(0, B)


@glyph("\u0253", 60, 40)
def _bhook(m):
    hook_right(m, 0, B, ASC)
    m.arc(205, XM, 190, 205, 160, -165, start=0.6, end=0.6)


@glyph("\u018A", 40, 45)
def _Dhook(m):
    hook_left(m, 0, B, T)
    m.stroke(0, T, start=1, end=1).to(190, T).arc(190, M, 310, 298, 90, -90).to(0, B)


@glyph("\u0257", 40, 10)
def _dhook(m):
    bowl(m)
    flick(m.stroke(366, ASC - 40, start=0.6, end=0.5).c(357, 500, 357, 250, 366, B + 26), 366)
    m.stroke(362, ASC - 80, start=0.9, end=0.7).c(360, ASC + 20, 456, ASC + 60, 516, ASC - 10).curl(46, 400, -1)


@glyph("\u0198", 70, 20)
def _Khook(m):
    hook_right(m, 0, B, T)
    m.stroke(440, T, start=0.45, end=0.45, soft=26).c(300, 520, 90, 400, -50, 330).c(120, 300, 300, 200, 420, 60).curl(60, 420, 1)


@glyph("\u0199", 60, 20)
def _khook(m):
    hook_right(m, 0, B, ASC)
    m.stroke(330, XT, start=0.45, end=0.45, soft=24).c(230, 380, 90, 300, -40, 250).c(100, 220, 240, 140, 340, B + 10).curl(52, 420, 1)


@glyph("\u01B3", 30, 30)
def _Yhook(m):
    m.stroke(0, T, start=0.55, end=0.7, soft=24).c(20, 470, 160, 340, 270, 330)
    m.stroke(540, T, start=0.55, end=0.6, soft=24).c(520, 470, 380, 330, 270, 320).c(250, 220, 290, 140, 270, B)
    m.stroke(536, T - 40, start=0.9, end=0.7).c(540, T + 50, 620, T + 80, 690, T + 10).curl(46, 400, -1)


@glyph("\u01B4", 25, 25)
def _yhook(m):
    m.stroke(0, XT, start=0.55, end=0.7, soft=24).c(30, 300, 120, 160, 200, 130)
    m.stroke(395, XT, start=0.55, end=0.4, soft=24).c(360, 250, 240, -20, 120, -120).curl(52, 420, -1)
    m.stroke(392, XT - 40, start=0.9, end=0.7).c(396, XT + 50, 476, XT + 80, 546, XT + 10).curl(46, 400, -1)


@glyph("\u019F", 45, 45)
def _Obar(m):
    _O(m)
    hbar(m, -20, 620, M)


@glyph("\u0275", 40, 40)
def _obar(m):
    _o(m)
    hbar(m, -20, 420, XM)


@glyph("\u0309", None, None)
def _hookabovecomb(m):
    m.stroke(-60, MT + 100, start=0.6, end=0.4, scale=0.85).c(-30, MT + 160, 60, MT + 160, 56, MT + 100).c(52, MT + 60, 10, MT + 60, 4, MT + 10)


@glyph("\u031B", None, None)
def _horncomb(m):
    m.stroke(-50, -10, start=0.9, end=0.6).c(30, 0, 100, 40, 110, 150)
    m.dot(110, 150, 46)


@glyph("\u0331", None, None)
def _macronbelowcomb(m):
    m.stroke(-130, -100, start=0.5, end=0.5).c(-40, -76, 40, -116, 130, -94)


def outline(m):
    path = pathops.Path()
    for s in m.strokes:
        part = pathops.Path()
        sweep(part, s)
        part.simplify(fix_winding=True)
        path = pathops.op(path, part, pathops.PathOp.UNION)
    for x, y, r in m.dots:
        dot = pathops.Path()
        circle(dot, x, y, r)
        path = pathops.op(path, dot, pathops.PathOp.UNION)
    if m.post:
        a, b, c, d, e, f = m.post
        moved = pathops.Path()
        pen = moved.getPen()
        for verb, pts in path:
            q = [(a * x + c * y + e, b * x + d * y + f) for x, y in pts]
            if verb.name == "MOVE":
                pen.moveTo(q[0])
            elif verb.name == "LINE":
                pen.lineTo(q[0])
            elif verb.name == "CUBIC":
                pen.curveTo(*q)
            elif verb.name == "QUAD":
                pen.qCurveTo(*q)
            elif verb.name == "CLOSE":
                pen.closePath()
        moved.simplify(fix_winding=True)
        path = moved
    contours, cur = [], None
    clean = pathops.Path()
    for c in path.contours:
        if abs(c.area) > 40:
            c.draw(clean.getPen())
    for verb, pts in clean:
        name = verb.name
        if name == "MOVE":
            cur = [["M", list(pts[0])]]
            contours.append(cur)
        elif name == "LINE":
            cur.append(["L", list(pts[0])])
        elif name == "CUBIC":
            cur.append(["C", [list(q) for q in pts]])
        elif name == "QUAD":
            cur.append(["Q", [list(q) for q in pts]])
    return contours


def main():
    OUT.mkdir(exist_ok=True)
    data = {}
    for char, (lsb, rsb, fn) in GLYPHS.items():
        m = Mark()
        fn(m)
        contours = outline(m)
        data[char] = {"lsb": lsb, "rsb": rsb, "contours": contours}
    (OUT / "outlines.json").write_text(json.dumps(data))


if __name__ == "__main__":
    main()
