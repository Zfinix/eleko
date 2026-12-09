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
