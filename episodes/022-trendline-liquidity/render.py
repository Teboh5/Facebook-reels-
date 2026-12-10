import sys, json, os, subprocess, re
WORK = os.environ.get("WORK", os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H, FPS = 1080, 1920, 30
# Facebook Reels covers roughly the bottom third (caption, buttons) and the top ~14%.
# Keep all text and chart content between y=270 and y=1290.
CAP_Y = 1225
TL = json.load(open(os.path.join(WORK, "timeline.json")))
PH, TOTAL = TL["phrases"], TL["total"]
def S(i, f=0.0): return PH[i]["start"] + f * (PH[i]["end"] - PH[i]["start"])
def E(i): return PH[i]["end"]

FD = os.environ.get("FONTS", "/usr/share/fonts/opentype/inter/")
_fc = {}
def fnt(n, s):
    k = (n, s)
    if k not in _fc: _fc[k] = ImageFont.truetype(FD + n, s)
    return _fc[k]
BLACK = lambda s: fnt("InterDisplay-Black.otf", s)
XB = lambda s: fnt("InterDisplay-ExtraBold.otf", s)
BOLD = lambda s: fnt("InterDisplay-Bold.otf", s)
MED = lambda s: fnt("Inter-Medium.otf", s)

TEAL = (30, 226, 186); RED = (255, 62, 78); ORANGE = (255, 172, 28)
WHITE = (245, 245, 245); GREY = (105, 105, 105); DGREY = (150, 150, 150)

def clamp(x): return max(0.0, min(1.0, x))
def ease(x): x = clamp(x); return 1 - (1 - x) ** 3
def lerp(a, b, t): return a + (b - a) * t
def pr(t, s, d=0.3): return clamp((t - s) / d)
def C(col, a): a = clamp(a); return tuple(int(c * a) for c in col)  # fade on black

# ---------------- chart data ----------------
# Chart A: rising trendline touched 3 times (2, 6, 10), stops pile up below it,
# big red candle breaks it (14), sweep wick (15), reclaim (16) and rally to new highs.
# Chart B: exact mirror (falling trendline, stops above, spike through, dump).
A_DATA = [(26.4,26.8,24.2,24.5),(24.5,24.9,23.6,23.9),(23.9,25.2,23.5,24.9),(24.9,27,24.6,26.7),
          (26.7,28.6,26.4,28.3),(28.3,28.5,26.2,26.5),(26.5,27.6,25.9,27.3),(27.3,29.6,27,29.3),
          (29.3,31,29,30.7),(30.7,31,28.6,28.9),(28.9,30,28.3,29.8),(29.8,32,29.5,31.7),
          (31.7,32.8,31.2,31.6),(31.6,31.9,30.9,31.1),(31.1,31.3,27.6,27.9),(27.9,28.3,25.2,28.1),
          (28.1,32.6,27.9,32.3),(32.3,33.6,31.9,33.3),(33.3,35.2,33,34.9),(34.9,36.4,34.4,36.1),
          (36.1,36.6,35.2,35.6),(35.6,38,35.4,37.7)]
def _mir(c): o, h, l, cl = c; return (60 - o, 60 - l, 60 - h, 60 - cl)
DATA = {"A": A_DATA, "B": [_mir(c) for c in A_DATA]}
PATHS = {("A", 15): [27.9, 25.2, 28.3, 28.1], ("B", 15): [32.1, 34.8, 31.7, 31.9]}
def LINE(mode, i):
    v = 22.3 + 0.6 * i
    return v if mode == "A" else 60 - v
TOUCH = (2, 6, 10)
NC = 22
X0, X1 = 70, 1010
STEP = (X1 - X0) / NC; BW = STEP * 0.58
def cx(i): return X0 + STEP * (i + 0.5)
def mk_py(mode):
    lo, hi = (21, 40) if mode == "A" else (20, 39)
    def py(p):
        return 1040 - (p - lo) / (hi - lo) * (1040 - 430)
    return py

def candle_times(mode):
    """(appear time, duration) per candle index"""
    T = {}
    if mode == "A":
        for i in range(0, 13): T[i] = (lerp(S(3, 0.0), E(3) - 0.1, i / 12), 0.22)
        T[13] = (S(5, 0.2), 0.3)
        T[14] = (S(8, 0.35), 0.6)
        T[15] = (S(10, 0.0), S(10, 0.55) - S(10, 0.0))
        T[16] = (S(11, 0.05), 0.5)
        for i in range(17, 22): T[i] = (lerp(S(11, 0.4), S(11, 0.85), (i - 17) / 4), 0.22)
    else:
        for i in range(0, 14): T[i] = (lerp(S(13, 0.0), E(13) - 0.05, i / 13), 0.18)
        T[14] = (S(14, 0.35), 0.35)
        T[15] = (S(14, 0.6), E(14) - S(14, 0.6))
        T[16] = (S(15, 0.05), 0.4)
        for i in range(17, 22): T[i] = (lerp(S(15, 0.3), S(15, 0.6), (i - 17) / 4), 0.2)
    return T

def path_state(pts, p):
    """price walks through waypoints; returns o, h, l, c so far"""
    n = len(pts) - 1
    x = clamp(p) * n; k = min(int(x), n - 1); f = ease(x - k)
    cur = lerp(pts[k], pts[k + 1], f)
    seen = pts[:k + 1] + [cur]
    return pts[0], max(seen), min(seen), cur

def draw_candle(d, py, i, o, h, l, c, a):
    col = C(TEAL if c >= o else RED, a)
    x = cx(i)
    d.line([(x, py(h)), (x, py(l))], fill=col, width=4)
    y1, y2 = sorted([py(o), py(c)])
    if y2 - y1 < 4: y2 = y1 + 4
    d.rectangle([x - BW / 2, y1, x + BW / 2, y2], fill=col)

def dashed_seg(d, p0, p1, col, w=4, dash=16, gap=10):
    (x0, y0), (x1, y1) = p0, p1
    L = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
    s = 0
    while s < L:
        e = min(s + dash, L)
        d.line([(lerp(x0, x1, s / L), lerp(y0, y1, s / L)), (lerp(x0, x1, e / L), lerp(y0, y1, e / L))], fill=col, width=w)
        s += dash + gap

def label(d, x, y, s, col, size=32, f=None):
    f = f or XB(size)
    w = d.textlength(s, font=f)
    d.text((x - w / 2, y), s, font=f, fill=col)

def circle(d, x, y, r, col, w=5):
    d.ellipse([x - r, y - r, x + r, y + r], outline=col, width=w)

def callout(d, tx, ty, ax, ay, lines, a):
    """small caps grey text block centered at tx,ty with arrow pointing to ax,ay"""
    col = C(DGREY, a)
    f = BOLD(24)
    for k, ln in enumerate(lines):
        w = d.textlength(ln, font=f)
        d.text((tx - w / 2, ty + k * 30), ln, font=f, fill=col)
    sx, sy = tx, (ty - 12 if ay < ty else ty + len(lines) * 30 + 6)
    vx, vy = ax - sx, ay - sy; n = (vx * vx + vy * vy) ** 0.5
    ex, ey = sx + vx * 0.85, sy + vy * 0.85
    d.line([(sx + vx * 0.12, sy + vy * 0.12), (ex, ey)], fill=col, width=4)
    ux, uy = vx / n, vy / n
    d.polygon([(ex + ux * 18, ey + uy * 18), (ex - uy * 10, ey + ux * 10), (ex + uy * 10, ey - ux * 10)], fill=col)

def xmark(d, x, y, col, r=7):
    d.line([(x - r, y - r), (x + r, y + r)], fill=col, width=4)
    d.line([(x - r, y + r), (x + r, y - r)], fill=col, width=4)

# stop-loss X positions along the line (candle index); first three sit under the touches
XS = [2, 6, 10, 1.5, 5.5, 9.5, 2.5, 6.5, 10.5, 4, 8, 12, 3, 7, 11, 13]

def draw_chart(d, t, mode, alpha=1.0, full=False):
    py = mk_py(mode)
    T = candle_times(mode)
    D = DATA[mode]
    if full: t = 1e9
    a = alpha
    bull = mode == "A"
    side = 1 if bull else -1          # +1: stops below the line (A), -1: above (B)
    t_lv = S(3, 0.6) if bull else S(13, 0.45)
    t_brk = S(8, 0.5) if bull else S(14, 0.45)
    t_swp = S(10, 0.2) if bull else S(14, 0.75)
    t_rec = S(11, 0.15) if bull else S(15, 0.15)
    xa, xb = cx(0) - BW, X1 - 10
    ia, ib = (xa - X0) / STEP - 0.5, (xb - X0) / STEP - 0.5
    pa, pb = (xa, py(LINE(mode, ia))), (xb, py(LINE(mode, ib)))
    # trendline: orange, dims after the break
    q = pr(t, t_lv, 0.6)
    if q > 0:
        dim = 1 - 0.55 * pr(t, t_brk, 0.4)
        e = ease(q)
        dashed_seg(d, pa, (lerp(pa[0], pb[0], e), lerp(pa[1], pb[1], e)), C(ORANGE, a * dim))
    # stop losses beyond the line
    s0 = S(6, 0.45) if bull else S(14, 0.0)
    s1 = E(7) - 0.3 if bull else S(14, 0.4)
    n_x = len(XS) if full else 0
    if not full and t >= s0:
        n_x = 3 + int((len(XS) - 3) * clamp((t - S(7, 0.0)) / (s1 - S(7, 0.0)))) if (bull and t >= S(7)) else (3 if bull else int(len(XS) * pr(t, s0, s1 - s0)))
    xq = a * (1 if full else pr(t, s0, 0.3)) * (1 - (0 if full else pr(t, t_swp, 0.5)))
    if full: xq = 0
    if xq > 0:
        for k in range(n_x):
            i = XS[k]
            xmark(d, cx(i), py(LINE(mode, i)) + side * (30 + 22 * (k // 3 % 2)), C(RED if bull else TEAL, xq))
    for i in range(NC):
        t0, dur = T[i]
        p = pr(t, t0, dur)
        if p <= 0: continue
        if (mode, i) in PATHS:
            o, h, l, c = path_state(PATHS[(mode, i)], p)
        else:
            o, h, l, c = D[i]; e = ease(p)
            c2 = lerp(o, c, e); h2 = lerp(o, h, e); l2 = lerp(o, l, e)
            h, l, c = max(h2, o, c2), min(l2, o, c2), c2
        draw_candle(d, py, i, o, h, l, c, a)
    sw = D[15][2] if bull else D[15][1]
    if full:
        circle(d, cx(15), py(sw), 30, C(ORANGE, a))
        label(d, cx(15), py(sw) + 44, "LIQUIDITY TAKEN", C(WHITE, a), 30)
        label(d, cx(4.5), 470, "TRENDLINE", C(ORANGE, a), 32)
        return
    # "TRENDLINE" name in the empty corner
    q = a * pr(t, t_lv + 0.3, 0.3) * (1 - pr(t, (S(5) if bull else S(14)), 0.3))
    if q > 0:
        if bull: label(d, cx(4.5), 470, "TRENDLINE", C(ORANGE, q), 32)
        else: label(d, cx(4.5), 980, "TRENDLINE", C(ORANGE, q), 32)
    # sweep circle
    q = a * pr(t, t_swp + 0.2, 0.3)
    if q > 0 and a > 0.5:
        circle(d, cx(15), py(sw), 30, C(ORANGE, q))
        ly = py(sw) + 44 if bull else py(sw) - 82
        label(d, cx(15), ly, "LIQUIDITY TAKEN", C(WHITE, q), 30)
    if bull:
        # three touches
        for k, ci in enumerate(TOUCH):
            q = a * pr(t, S(4, 0.03 + 0.17 * k), 0.2) * (1 - pr(t, S(5, 0.0), 0.3))
            if q > 0:
                yl = py(LINE(mode, ci))
                circle(d, cx(ci), yl, 26, C(ORANGE, q))
                label(d, cx(ci), yl + 40, str(k + 1), C(WHITE, q), 34)
        TX, TY = cx(17.5), 900
        q = a * pr(t, S(5, 0.35), 0.3) * (1 - pr(t, S(6, 0.0), 0.3))
        if q > 0: callout(d, TX, TY, cx(10) + 12, py(LINE(mode, 10)) + 22, ["EVERYONE BUYS", "THE LINE"], q)
        q = a * pr(t, S(6, 0.5), 0.3) * (1 - pr(t, S(7, 0.0), 0.3))
        if q > 0: callout(d, TX, TY, cx(10) + 18, py(LINE(mode, 10)) + 40, ["STOP LOSSES", "JUST BELOW IT"], q)
        q = a * pr(t, S(7, 0.45), 0.3) * (1 - pr(t, S(8, 0.2), 0.3))
        if q > 0:
            callout(d, TX, TY, cx(12.5), py(LINE(mode, 12.5)) + 50, ["SELL-SIDE", "LIQUIDITY"], q)
        q = a * pr(t, S(8, 0.7), 0.3) * (1 - pr(t, S(9, 0.0), 0.3))
        if q > 0: callout(d, TX, TY, cx(14) + 18, py(29), ["TRENDLINE", "BROKEN"], q)
        q = a * pr(t, S(9, 0.1), 0.3) * (1 - pr(t, S(10, 0.0), 0.3))
        if q > 0: callout(d, TX, TY, cx(14) + 18, py(29), ["STOPS HIT +", "SELLERS JUMP IN"], q)
        q = a * pr(t, S(11, 0.3), 0.3) * (1 - pr(t, S(12, 0.0), 0.3))
        if q > 0: callout(d, cx(19.5), 990, cx(16) + 14, py(29.3), ["CLOSED BACK", "ABOVE THE LINE"], q)
    else:
        q = a * pr(t, S(14, 0.05), 0.3) * (1 - pr(t, S(14, 0.6), 0.3))
        if q > 0: callout(d, cx(17.5), 470, cx(12.5), py(LINE(mode, 12.5)) - 50, ["STOPS ABOVE", "THE LINE"], q)

# ---------------- captions ----------------
def chunks(text):
    ws = text.split(); out, cur = [], []
    for w in ws:
        if cur and (len(" ".join(cur + [w])) > 24 or len(cur) >= 4):
            out.append(cur); cur = []
        cur.append(w)
        if re.search(r"[,.?!]$", w) and len(cur) >= 2:
            out.append(cur); cur = []
    if cur: out.append(cur)
    return out

CAP = []  # list of (t_start, t_end, [(word, t_word)])
for i, p in enumerate(PH):
    ws = p["text"].split()
    wts = np.array([len(w) + 2.5 for w in ws], float)
    cum = np.concatenate([[0], np.cumsum(wts)])[:-1] / wts.sum()
    t0, t1 = p["start"] + 0.03, p["end"] - 0.12
    times = [t0 + c * (t1 - t0) for c in cum]
    k = 0
    for ch in chunks(p["text"]):
        n = len(ch)
        CAP.append([times[k], None, list(zip(ch, times[k:k + n]))]); k += n
for j in range(len(CAP)):
    CAP[j][1] = CAP[j + 1][0] if j + 1 < len(CAP) and CAP[j + 1][0] - CAP[j][0] < 2.5 else CAP[j][2][-1][1] + 0.6

def draw_caption(d, t):
    for s, e, ws in CAP:
        if s <= t < e:
            f = MED(50)
            line = " ".join(w for w, _ in ws)
            x = (W - d.textlength(line, font=f)) / 2; y = CAP_Y
            for w, tw in ws:
                col = WHITE if t >= tw else GREY
                d.text((x, y), w, font=f, fill=col)
                x += d.textlength(w + " ", font=f)
            return

# ---------------- sections ----------------
SEC = [("TRENDLINE LIQUIDITY", 0, S(3) - 0.2), ("THE PERFECT LINE", S(3) - 0.2, S(8) - 0.15),
       ("THE STOP HUNT", S(8) - 0.15, S(13) - 0.15), ("FALLING TRENDLINES", S(13) - 0.15, S(16) - 0.15),
       ("HOW TO TRADE IT", S(16) - 0.15, S(19) - 0.15), ("FOLLOW FOR MORE", S(19) - 0.15, TOTAL + 1)]

def draw_title(d, t):
    for name, s, e in SEC:
        if s - 0.01 <= t < e:
            a = min(pr(t, s, 0.25), clamp((e - t) / 0.2))
            label(d, W / 2, 300, name, C(WHITE, a), 60, XB(60))

def emph(d, t, s, e, small, big, col):
    a = min(pr(t, s, 0.25), clamp((e - t) / 0.25))
    if a <= 0: return
    label(d, W / 2, 1092, small, C(WHITE, a), 34, XB(34))
    label(d, W / 2, 1134, big, C(col, a), 66, BLACK(66))

# ---------------- frame ----------------
def frame(t):
    chart = Image.new("RGB", (W, H), (0, 0, 0)); d = ImageDraw.Draw(chart)
    if t < S(2) + 0.4:  # hook: full chart A preview
        a = pr(t, 0, 0.3) * (1 - pr(t, S(2), 0.35))
        if a > 0: draw_chart(d, t, "A", a, full=True)
    elif t < S(13):
        a = 1 - pr(t, S(13) - 0.35, 0.3)
        draw_chart(d, t, "A", a)
    else:
        a = 1.0
        if t >= S(16) - 0.2: a = 1 - 0.85 * pr(t, S(16) - 0.2, 0.4)
        if t >= S(19) - 0.2: a = 0.15 * (1 - pr(t, S(19) - 0.2, 0.3))
        if a > 0: draw_chart(d, t, "B", a)
    # glow
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(arr + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    draw_title(d, t)
    emph(d, t, S(12, 0.3), E(12) + 0.3, "IF IT SWEEPS THE LINE + RECLAIMS", "IT'S A BUY", TEAL)
    emph(d, t, S(15, 0.6), E(15) + 0.25, "IF IT SWEEPS THE LINE + REJECTS", "IT'S A SELL", RED)
    # how-to list
    if S(16) - 0.2 <= t < S(19) - 0.2:
        aa = 1 - pr(t, S(19) - 0.45, 0.25)
        items = [("1", "NO STOPS RIGHT", "UNDER THE LINE", S(16, 0.45)),
                 ("2", "WAIT FOR THE SWEEP", "THROUGH THE LINE", S(17, 0.05)),
                 ("3", "ENTER ON THE CLOSE", "BACK INSIDE", S(18, 0.05))]
        for k, (n, l1, l2, ts) in enumerate(items):
            a = pr(t, ts, 0.25) * aa
            if a <= 0: continue
            y = 500 + k * 230 + (1 - ease(a)) * 30
            d.ellipse([110, y, 200, y + 90], outline=C(TEAL, a), width=5)
            fw = d.textbbox((0, 0), n, font=BLACK(54))
            d.text((155 - (fw[2] - fw[0]) / 2 - fw[0], y + 45 - (fw[3] - fw[1]) / 2 - fw[1]), n, font=BLACK(54), fill=C(TEAL, a))
            d.text((240, y + (0 if l2 else 18)), l1, font=XB(56), fill=C(WHITE, a))
            if l2: d.text((240, y + 66), l2, font=XB(56), fill=C(TEAL if k == 1 else DGREY, a))
    if t >= S(19) - 0.2:
        b = pr(t, S(19), 0.35)
        f = BLACK(140); s1, s2 = "RICARDO ", "FX"
        w = d.textlength(s1 + s2, font=f); x = (W - w) / 2; y = 600 + (1 - ease(b)) * 30
        d.text((x, y), s1, font=f, fill=C(WHITE, b)); d.text((x + d.textlength(s1, font=f), y), s2, font=f, fill=C(ORANGE, b))
        c = pr(t, S(19, 0.45), 0.3)
        s = "COMMENT \"TRENDLINE\" FOR PART 2"; fp = XB(46)
        tw = d.textlength(s, font=fp)
        d.rounded_rectangle([W / 2 - tw / 2 - 36, 830, W / 2 + tw / 2 + 36, 920], radius=45, outline=C(TEAL, c), width=4)
        d.text((W / 2 - tw / 2, 850), s, font=fp, fill=C(TEAL, c))
        label(d, W / 2, 980, "Educational content. Not financial advice.", C(GREY, c), 30, MED(30))
    draw_caption(d, t)
    if t < S(19) - 0.2:
        label(d, W / 2, 1300, "RICARDO FX", (55, 55, 55), 28, XB(28))
    g = min(pr(t, 0, 0.15), clamp((TOTAL - t) / 0.3))
    if g < 1: im = Image.fromarray((np.asarray(im, np.float32) * g).astype(np.uint8))
    return im

if __name__ == "__main__":
    if sys.argv[1] == "preview":
        for t in map(float, sys.argv[2:]):
            frame(t).save(os.path.join(WORK, f"pv_{t:05.1f}.png"))
    else:
        a, b, path = int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
        tmp = path[:-4] + ".part.mp4"
        p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                              "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "18",
                              "-preset", "veryfast", "-pix_fmt", "yuv420p", tmp], stdin=subprocess.PIPE)
        for k in range(a, b):
            p.stdin.write(frame(k / FPS).tobytes())
        p.stdin.close()
        if p.wait() == 0: os.replace(tmp, path)
