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
# Chart A: support at 30 bounced 3 times (3, 7, 11), big red candle breaks it (13),
# pullback (16-17) into the old support, rejection wick (18), drop (19-21).
# Chart B: exact mirror (resistance breaks, retest holds as support, rally).
A_DATA = [(37,37.5,34.5,35),(35,35.5,32,32.5),(32.5,33,30.8,31.2),(31.2,32,30,31.8),
          (31.8,34.5,31.5,34),(34,35.8,33.5,35.2),(35.2,35.5,32,32.4),(32.4,33.4,30,33),
          (33,35,32.6,34.6),(34.6,35,32.8,33.2),(33.2,33.5,31,31.4),(31.4,32.8,30,32.4),
          (32.4,33.2,31.2,31.6),(31.6,31.9,25.8,26.2),(26.2,27,24.8,25.3),(25.3,26,24.2,25.8),
          (25.8,27.8,25.4,27.4),(27.4,29.2,27,28.9),(28.9,30.5,27.6,27.6),(27.6,27.9,25,25.4),
          (25.4,25.8,22.6,23),(23,23.4,20,20.4)]
def _mir(c): o, h, l, cl = c; return (60 - o, 60 - l, 60 - h, 60 - cl)
DATA = {"A": A_DATA, "B": [_mir(c) for c in A_DATA]}
PATHS = {("A", 18): [28.9, 30.5, 27.6], ("B", 18): [31.1, 29.5, 32.4]}
LVL = 30
NC = 22
X0, X1 = 70, 1010
STEP = (X1 - X0) / NC; BW = STEP * 0.58
def cx(i): return X0 + STEP * (i + 0.5)
def mk_py(mode):
    lo, hi = (19, 39) if mode == "A" else (21, 41)
    def py(p):
        return 1040 - (p - lo) / (hi - lo) * (1040 - 430)
    return py

def candle_times(mode):
    """(appear time, duration) per candle index"""
    T = {}
    if mode == "A":
        for i in range(0, 13): T[i] = (lerp(S(3, 0.0), E(3) - 0.1, i / 12), 0.22)
        T[13] = (S(5, 0.15), 0.6)
        for i in (14, 15): T[i] = (lerp(S(6, 0.1), S(6, 0.45), i - 14), 0.22)
        for i in (16, 17): T[i] = (lerp(S(8, 0.15), S(8, 0.6), i - 16), 0.25)
        T[18] = (S(9, 0.05), E(9) - S(9, 0.05))
        for i in range(19, 22): T[i] = (lerp(S(10, 0.0), S(10, 0.4), (i - 19) / 2), 0.22)
    else:
        for i in range(0, 13): T[i] = (lerp(S(13, 0.0), E(13) - 0.05, i / 12), 0.18)
        T[13] = (S(14, 0.0), 0.4)
        for i in range(14, 18): T[i] = (lerp(S(14, 0.3), S(14, 0.7), (i - 14) / 3), 0.2)
        T[18] = (S(14, 0.78), S(15, 0.3) - S(14, 0.78))
        for i in range(19, 22): T[i] = (lerp(S(15, 0.45), S(15, 0.75), (i - 19) / 2), 0.22)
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

def dashed(d, x0, x1, y, col, w=4, dash=16, gap=10):
    x = x0
    while x < x1:
        d.line([(x, y), (min(x + dash, x1), y)], fill=col, width=w); x += dash + gap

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

def xmarks(d, x0, x1, y, col, n=6):
    for k in range(n):
        xx = lerp(x0, x1, k / (n - 1))
        d.line([(xx - 8, y - 8), (xx + 8, y + 8)], fill=col, width=4)
        d.line([(xx - 8, y + 8), (xx + 8, y - 8)], fill=col, width=4)

def draw_chart(d, t, mode, alpha=1.0, full=False):
    py = mk_py(mode)
    T = candle_times(mode)
    D = DATA[mode]
    if full: t = 1e9
    a = alpha
    yl = py(LVL)
    bear = mode == "A"
    side = 1 if bear else -1          # +1: empty space below the level (A), -1: above (B)
    # level line (behind candles): orange, then red (A) / teal (B) once it flips
    t_lv = S(3, 0.55) if bear else S(13, 0.5)
    t_flip = S(10, 0.05) if bear else S(15, 0.05)
    q = pr(t, t_lv, 0.5)
    if q > 0:
        fl = pr(t, t_flip, 0.3)
        fc = RED if bear else TEAL
        col = tuple(int(lerp(ORANGE[k], fc[k], fl)) for k in range(3))
        dashed(d, cx(0) - BW, lerp(cx(0) - BW, X1 - 10, ease(q)), yl, C(col, a))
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
    # level label, in the empty area on the left side of the level
    ly = yl + 16 if side > 0 else yl - 50
    lq = a * pr(t, t_lv + 0.3, 0.3)
    if full:
        label(d, cx(5.5), ly, "OLD SUPPORT = NEW RESISTANCE", C(WHITE, a), 30)
        circle(d, cx(18), yl, 30, C(ORANGE, a))
        label(d, cx(18), yl - 82, "REJECTED", C(WHITE, a), 30)
        return
    if lq > 0:
        if bear:
            names = [("SUPPORT", WHITE, -1), ("BROKEN SUPPORT", WHITE, S(5, 0.55)),
                     ("THEIR BREAKEVEN", ORANGE, S(7, 0.45)), ("NEW RESISTANCE", RED, t_flip)]
        else:
            names = [("RESISTANCE", WHITE, -1), ("BROKEN RESISTANCE", WHITE, S(14, 0.25)),
                     ("NEW SUPPORT", TEAL, t_flip)]
        cur = max(k for k, (_, _, ts) in enumerate(names) if ts <= t)
        s, col, ts = names[cur]
        v = lq * (pr(t, ts, 0.25) if ts > 0 else 1)
        lx = cx(17.5) if (bear and t < S(5, 0.1)) else cx(5.5)  # keep clear of the bounce circles
        if v > 0: label(d, lx, ly, s, C(col, v), 32)
    if bear:
        # three bounces
        for k, ci in enumerate((3, 7, 11)):
            q = a * pr(t, S(4, 0.02 + 0.09 * k), 0.2) * (1 - pr(t, S(5, 0.0), 0.3))
            if q > 0:
                circle(d, cx(ci), yl, 26, C(ORANGE, q))
                label(d, cx(ci), yl + 40, str(k + 1), C(WHITE, q), 34)
        q = a * pr(t, S(4, 0.45), 0.3) * (1 - pr(t, S(5, 0.0), 0.3))
        if q > 0:
            callout(d, cx(17), 470, cx(11) + 14, py(32.6), ["BUYERS DEFEND", "IT EVERY TIME"], q)
        # breakdown
        q = a * pr(t, S(5, 0.5), 0.3) * (1 - pr(t, S(6, 0.0), 0.3))
        if q > 0:
            callout(d, cx(17), 470, cx(13) + 16, py(27), ["CLOSED BELOW", "SUPPORT"], q)
        # trapped buyers (bought the bounces, now in a loss)
        q = a * pr(t, S(6, 0.3), 0.3) * (1 - pr(t, S(8, 0.0), 0.3))
        if q > 0:
            callout(d, cx(17), 470, cx(11) + 4, yl - 40, ["TRAPPED BUYERS", "STUCK IN A LOSS"], q)
        # trapped buyers sell at breakeven
        q = a * pr(t, S(9, 0.0), 0.3) * (1 - pr(t, S(10, 0.0), 0.3))
        if q > 0:
            xmarks(d, cx(16), cx(20.5), yl - 58, C(ORANGE, q), n=5)
            label(d, cx(18.25), yl - 122, "THEY SELL HERE", C(ORANGE, q), 30)
        # rejection
        q = a * pr(t, S(9, 0.62), 0.3)
        if q > 0:
            circle(d, cx(18), yl, 30, C(ORANGE, q))
            if t >= S(10, 0.0):
                label(d, cx(18), yl - 82, "REJECTED", C(WHITE, q * pr(t, S(10, 0.0), 0.3)), 30)
        # switched sides
        q = a * pr(t, S(11, 0.2), 0.3) * (1 - pr(t, S(12, 0.0), 0.3))
        if q > 0:
            callout(d, cx(9.5), yl + 170, cx(11.8), yl + 10, ["SAME LEVEL,", "IT JUST SWITCHED SIDES"], q)
    else:
        # breakout
        q = a * pr(t, S(14, 0.15), 0.3) * (1 - pr(t, S(14, 0.8), 0.3))
        if q > 0:
            callout(d, cx(17), 1000, cx(13) + 16, py(33), ["CLOSED ABOVE", "RESISTANCE"], q)
        # retest holds
        q = a * pr(t, S(14, 0.9), 0.3)
        if q > 0:
            circle(d, cx(18), yl, 30, C(ORANGE, q))
            label(d, cx(18), yl + 44, "RETEST", C(WHITE, q), 30)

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
SEC = [("S/R FLIP", 0, S(3) - 0.2), ("THE SUPPORT", S(3) - 0.2, S(5) - 0.15),
       ("THE BREAK", S(5) - 0.15, S(8) - 0.15), ("THE FLIP", S(8) - 0.15, S(13) - 0.15),
       ("RESISTANCE FLIPS TOO", S(13) - 0.15, S(16) - 0.15), ("HOW TO TRADE IT", S(16) - 0.15, S(19) - 0.15),
       ("FOLLOW FOR MORE", S(19) - 0.15, TOTAL + 1)]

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
    emph(d, t, S(12, 0.25), E(12) + 0.4, "IF BROKEN SUPPORT REJECTS", "IT'S A SELL", RED)
    emph(d, t, S(15, 0.6), E(15) + 0.25, "IF OLD RESISTANCE HOLDS", "IT'S A BUY", TEAL)
    # how-to list
    if S(16) - 0.2 <= t < S(19) - 0.2:
        aa = 1 - pr(t, S(19) - 0.45, 0.25)
        items = [("1", "DON'T TRADE THE", "FIRST BREAK", S(16, 0.1)),
                 ("2", "WAIT FOR THE RETEST", "+ REJECTION CANDLE", S(17, 0.05)),
                 ("3", "STOP LOSS ON THE", "OTHER SIDE", S(18, 0.05))]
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
        s = "COMMENT \"FLIP\" FOR PART 2"; fp = XB(46)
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
