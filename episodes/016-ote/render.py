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

# ---------------- chart data (bullish OTE) ----------------
A = [(30,31,27.5,28),(28,29,25,25.5),(25.5,27,24.5,26.5),(26.5,27.2,22,22.5),(22.5,23,20,21),
     (21,24.5,20.5,24),(24,28.5,23.5,28),(28,33,27.5,32.5),(32.5,37,32,36.5),(36.5,40,36,39.2),
     (39.2,39.5,36.5,37),(37,37.5,33.5,34),(34,34.5,29.5,30),(30,30.5,26,26.5),(26.5,27,24.6,26.8),
     (26.8,31,26.5,30.5),(30.5,35,30,34.5),(34.5,39,34,38.5),(38.5,43,38,42.5),(42.5,45,42,44.5)]
LOI, HII, TAPI = 4, 9, 14
LO, HI = 20.0, 40.0
BOSL = 27.2
SLP = 19.2
def fibp(r): return HI - r * (HI - LO)
NC = len(A)
X0, X1 = 60, 860
LX = 880                      # fib label column (left aligned)
STEP = (X1 - X0) / NC; BW = STEP * 0.6
def cx(i): return X0 + STEP * (i + 0.5)
def py(p):
    lo, hi = 17, 47
    return 1060 - (p - lo) / (hi - lo) * (1060 - 430)

def candle_times():
    T = {}
    for i in range(0, 9): T[i] = lerp(S(3, 0.0), S(3, 0.9), i / 8)
    T[9] = S(5, 0.15)
    for i in range(10, 13): T[i] = lerp(S(10, 0.25), S(10, 0.8), (i - 10) / 2)
    T[13] = S(11, 0.1); T[14] = S(11, 0.45)
    for i in range(15, 20): T[i] = lerp(S(12, 0.2), S(12, 0.9), (i - 15) / 4)
    return T

def draw_candle(d, i, o, h, l, c, a):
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

def dashed_seg(d, x0, y0, x1, y1, col, w=3, dash=14, gap=10):
    L = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5; s = 0.0
    while s < L:
        e = min(s + dash, L)
        d.line([(x0 + (x1 - x0) * s / L, y0 + (y1 - y0) * s / L), (x0 + (x1 - x0) * e / L, y0 + (y1 - y0) * e / L)], fill=col, width=w)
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

def fade(t, s, e=None, d=0.3, full=False, keep=True):
    """alpha that rises at s and (optionally) falls at e"""
    if full: return 1.0 if keep else 0.0
    a = pr(t, s, d)
    if e is not None: a *= 1 - pr(t, e, 0.3)
    return a

def draw_zone(d, t, a, full):
    """translucent OTE box, drawn under candles"""
    q = 1.0 if full else pr(t, S(8, 0.55), 0.4)
    if q <= 0: return
    y1, y2 = py(fibp(0.62)), py(fibp(0.79))
    d.rectangle([cx(LOI), y1, X1, y2], fill=C((5, 30, 25), a * q))

def draw_levels(d, t, a, full):
    # fib levels: (ratio, text, colour, appear time, disappear time)
    lv = [(0.0, "0%", DGREY, S(6, 0.85), None), (1.0, "100%", DGREY, S(6, 0.85), None),
          (0.382, "38%", GREY, S(7, 0.5), S(8, 0.3)), (0.5, "50%", GREY, S(7, 0.7), None),
          (0.62, "62%", ORANGE, S(8, 0.45), None), (0.79, "79%", ORANGE, S(8, 0.75), None)]
    for r, txt, col, ts, te in lv:
        q = fade(t, ts, te, 0.4, full, keep=(te is None))
        if q <= 0: continue
        y = py(fibp(r))
        xe = X1 if full else lerp(cx(LOI), X1, ease(pr(t, ts, 0.4)))
        dashed(d, cx(LOI), xe, y, C(col, a * q), w=3 if col != ORANGE else 4)
        f = XB(30)
        bb = d.textbbox((0, 0), txt, font=f)
        d.text((LX, y - (bb[3] + bb[1]) / 2), txt, font=f, fill=C(col if col != GREY else DGREY, a * q))

def draw_chart(d, t, alpha=1.0, full=False):
    T = candle_times()
    if full: t = 1e9
    a = alpha
    draw_zone(d, t, a, full)
    draw_levels(d, t, a, full)
    # fib drag line (swing low -> swing high)
    if not full:
        q = pr(t, S(6, 0.15), 0.9)
        if q > 0:
            qa = a * (1 - pr(t, S(7, 0.3), 0.4))
            if qa > 0:
                x0, y0, x1, y1 = cx(LOI), py(LO), cx(HII), py(HI)
                dashed_seg(d, x0, y0, lerp(x0, x1, ease(q)), lerp(y0, y1, ease(q)), C(WHITE, qa))
    for i in range(NC):
        p = pr(t, T[i], 0.22)
        if p <= 0: continue
        o, h, l, c = A[i]; e = ease(p)
        c2 = lerp(o, c, e); h2 = lerp(o, h, e) if h > o else o; l2 = lerp(o, l, e)
        draw_candle(d, i, o, max(h2, o, c2), min(l2, o, c2), c2, a)
    if full: return
    # BOS
    q = fade(t, S(3, 0.75), S(6, 0.0))
    if q > 0:
        y = py(BOSL)
        dashed(d, cx(2), lerp(cx(2), cx(7), ease(pr(t, S(3, 0.75), 0.4))), y, C(ORANGE, a * q))
        label(d, cx(4) + 10, y - 48, "BOS", C(WHITE, a * q), 30)
    # swing low / swing high
    q = fade(t, S(4, 0.3), S(10, 0.0))
    if q > 0:
        circle(d, cx(LOI), py(LO), 26, C(ORANGE, a * q))
        label(d, cx(LOI), py(LO) + 34, "SWING LOW", C(WHITE, a * q), 30)
    q = fade(t, S(5, 0.45), S(10, 0.0))
    if q > 0:
        circle(d, cx(HII), py(HI), 26, C(ORANGE, a * q))
        label(d, cx(HII), py(HI) - 78, "SWING HIGH", C(WHITE, a * q), 30)
    # early buyers at 38/50
    q = fade(t, S(7, 0.55), S(8, 0.2))
    if q > 0:
        callout(d, 300, 640, cx(HII) + 40, py(fibp(0.45)), ["EARLY BUYERS", "JUMP IN HERE"], a * q)
    # OTE label inside zone
    q = fade(t, S(9, 0.55), S(10, 0.0)) if t < S(13) else 0
    if q > 0:
        y = (py(fibp(0.62)) + py(fibp(0.79))) / 2
        label(d, (cx(LOI) + X1) / 2, y - 24, "OTE ZONE", C(WHITE, a * q), 40, BLACK(40))
    # early buyers trapped
    q = fade(t, S(10, 0.85), S(11, 0.6))
    if q > 0:
        callout(d, cx(16) + 20, 630, cx(12) + 10, py(30.5) - 6, ["EARLY BUYERS", "IN THE RED"], a * q)
    # tap / entry
    q = fade(t, S(11, 0.65))
    if q > 0:
        circle(d, cx(TAPI), py(24.6), 26, C(ORANGE, a * q))
        label(d, cx(TAPI), py(24.6) + 32, "ENTRY", C(WHITE, a * q), 30)
    # stop loss
    q = fade(t, S(13, 0.25))
    if q > 0:
        y = py(SLP) + 6
        dashed(d, cx(TAPI) - 20, lerp(cx(TAPI) - 20, X1, ease(pr(t, S(13, 0.25), 0.4))), y, C(RED, a * q))
        label(d, cx(16) + 20, y + 14, "STOP LOSS", C(RED, a * q), 30)
    # target
    q = fade(t, S(14, 0.35))
    if q > 0:
        label(d, cx(12), py(HI) - 50, "TARGET", C(TEAL, a * q), 32)
        circle(d, cx(18), py(43), 26, C(TEAL, a * q))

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
SEC = [("OPTIMAL TRADE ENTRY", 0, S(3) - 0.2), ("THE IMPULSE", S(3) - 0.2, S(6) - 0.15),
       ("THE OTE ZONE", S(6) - 0.15, S(10) - 0.15), ("THE ENTRY", S(10) - 0.15, S(16) - 0.15),
       ("HOW TO TRADE IT", S(16) - 0.15, S(20) - 0.15), ("FOLLOW FOR MORE", S(20) - 0.15, TOTAL + 1)]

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
    if t < S(2) + 0.4:  # hook: full chart preview
        a = pr(t, 0, 0.3) * (1 - pr(t, S(2), 0.35))
        if a > 0: draw_chart(d, t, a, full=True)
    elif t < S(16):
        a = 1.0 - 0.85 * pr(t, S(16) - 0.2, 0.4)
        draw_chart(d, t, a)
    elif t < S(20) - 0.2:
        draw_chart(d, t, 0.15)
    else:
        a = 0.15 * (1 - pr(t, S(20) - 0.2, 0.3))
        if a > 0: draw_chart(d, t, a)
    # glow
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(arr + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    draw_title(d, t)
    emph(d, t, S(15, 0.45), E(15) + 0.5, "BOS + PULLBACK INTO THE OTE", "IT'S A BUY", TEAL)
    # how-to list
    if S(16) - 0.2 <= t < S(20) - 0.2:
        aa = 1 - pr(t, S(20) - 0.45, 0.25)
        items = [("1", "WAIT FOR A", "BREAK OF STRUCTURE", S(17, 0.0)),
                 ("2", "FIB THE IMPULSE", "LOW TO HIGH", S(18, 0.0)),
                 ("3", "ENTER AT 62-79%", "STOP BELOW THE LOW", S(19, 0.0))]
        for k, (n, l1, l2, ts) in enumerate(items):
            a = pr(t, ts, 0.25) * aa
            if a <= 0: continue
            y = 500 + k * 230 + (1 - ease(a)) * 30
            d.ellipse([110, y, 200, y + 90], outline=C(TEAL, a), width=5)
            fw = d.textbbox((0, 0), n, font=BLACK(54))
            d.text((155 - (fw[2] - fw[0]) / 2 - fw[0], y + 45 - (fw[3] - fw[1]) / 2 - fw[1]), n, font=BLACK(54), fill=C(TEAL, a))
            d.text((240, y + (0 if l2 else 18)), l1, font=XB(56), fill=C(WHITE, a))
            if l2: d.text((240, y + 66), l2, font=XB(56), fill=C(TEAL if k == 2 else DGREY, a))
    if t >= S(20) - 0.2:
        b = pr(t, S(20), 0.35)
        f = BLACK(140); s1, s2 = "RICARDO ", "FX"
        w = d.textlength(s1 + s2, font=f); x = (W - w) / 2; y = 600 + (1 - ease(b)) * 30
        d.text((x, y), s1, font=f, fill=C(WHITE, b)); d.text((x + d.textlength(s1, font=f), y), s2, font=f, fill=C(ORANGE, b))
        c = pr(t, S(20, 0.45), 0.3)
        s = "COMMENT \"OTE\" FOR PART 2"; fp = XB(46)
        tw = d.textlength(s, font=fp)
        d.rounded_rectangle([W / 2 - tw / 2 - 36, 830, W / 2 + tw / 2 + 36, 920], radius=45, outline=C(TEAL, c), width=4)
        d.text((W / 2 - tw / 2, 850), s, font=fp, fill=C(TEAL, c))
        label(d, W / 2, 980, "Educational content. Not financial advice.", C(GREY, c), 30, MED(30))
    draw_caption(d, t)
    if t < S(20) - 0.2:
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
