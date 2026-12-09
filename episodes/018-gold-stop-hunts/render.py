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
# Gold uptrend -> pullback to a clean (double-tested) low -> stop hunt wick -> rally to target
A = [(20,22,19.5,21.5),(21.5,24.5,21,24),(24,27,23.5,26.5),(26.5,30,26,29.5),(29.5,33,29,32.5),
     (32.5,36,32,35.5),(35.5,36.5,33,33.5),(33.5,34,30.5,31),(31,31.5,28,28.6),(28.6,31.5,28.3,31),
     (31,32.5,30.5,32),(32,32.3,29.5,30),(30,30.5,28,28.8),(28.8,30.5,28.5,30.2),
     (30.2,30.6,24.5,30.5),
     (30.5,34,30.2,33.5),(33.5,37,33,36.5),(36.5,40,36,39.5),(39.5,43,39,42.5),(42.5,45,42,44.5)]
HI = 14                         # stop-hunt candle
LOW, SL, SLB, TGT = 28.0, 26.8, 23.3, 44.5
NC = len(A)
X0, X1 = 70, 1010
STEP = (X1 - X0) / NC; BW = STEP * 0.58
def cx(i): return X0 + STEP * (i + 0.5)
def py(p):
    lo, hi = 17, 47
    return 1060 - (p - lo) / (hi - lo) * (1060 - 420)

def times_A():
    T = {}
    for i in range(0, 7): T[i] = lerp(S(3, 0.0), S(3, 0.45), i / 6)
    for i in range(7, 9): T[i] = lerp(S(3, 0.55), S(3, 0.8), i - 7)
    for i in range(9, 14): T[i] = lerp(S(3, 0.95), S(4, 0.35), (i - 9) / 4)
    T[HI] = S(8, 0.45)
    for i in range(15, 20): T[i] = lerp(S(11, 0.0), S(11, 0.7), (i - 15) / 4)
    return T
HUNT_A = (S(8, 0.45), E(10) - 0.1)

def times_B():
    T = {i: S(16, 0.0) for i in range(0, 14)}
    T[HI] = S(17, 0.15)
    for i in range(15, 20): T[i] = lerp(S(18, 0.5), E(18) + 0.6, (i - 15) / 4)
    return T
HUNT_B = (S(17, 0.15), E(17) - 0.1)

def hunt_state(t, t0, t1):
    o, h, l, c = A[HI]
    p = clamp((t - t0) / (t1 - t0))
    if p < 0.5: cur = lerp(o, l, ease(p / 0.5)); lo = cur
    else: cur = lerp(l, c, ease((p - 0.5) / 0.5)); lo = l
    hi = h if p > 0.6 else max(o, cur)
    return o, hi, min(lo, o), cur

def draw_candle(d, i, o, h, l, c, a):
    col = C(TEAL if c >= o else RED, a)
    x = cx(i)
    d.line([(x, py(h)), (x, py(l))], fill=col, width=4)
    y1, y2 = sorted([py(o), py(c)])
    if y2 - y1 < 4: y2 = y1 + 4
    d.rectangle([x - BW / 2, y1, x + BW / 2, y2], fill=col)

def draw_candles(d, t, T, hunt, a):
    for i in range(NC):
        if i == HI:
            if t >= hunt[0]: draw_candle(d, i, *hunt_state(t, *hunt), a)
            continue
        p = pr(t, T[i], 0.22)
        if p <= 0: continue
        o, h, l, c = A[i]; e = ease(p)
        c2 = lerp(o, c, e); h2 = lerp(o, h, e) if h > o else o; l2 = lerp(o, l, e)
        draw_candle(d, i, o, max(h2, o, c2), min(l2, o, c2), c2, a)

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

def fade(t, s, e=None, d=0.3):
    a = pr(t, s, d)
    if e is not None: a *= 1 - pr(t, e, 0.3)
    return a

def badge(d, s, a):
    if a <= 0: return
    f = XB(30); w = d.textlength(s, font=f)
    d.rounded_rectangle([X0, 398, X0 + w + 44, 450], radius=26, outline=C(ORANGE, a), width=3)
    d.text((X0 + 22, 405), s, font=f, fill=C(ORANGE, a))

def xmark(d, x, y, col, r=9, w=4):
    d.line([(x - r, y - r), (x + r, y + r)], fill=col, width=w)
    d.line([(x - r, y + r), (x + r, y - r)], fill=col, width=w)

def tick(d, x, y, col, w=6):
    d.line([(x - 14, y), (x - 4, y + 12), (x + 16, y - 14)], fill=col, width=w)

def draw_A(d, t, a=1.0, full=False):
    T = times_A()
    if full: t = 1e9
    draw_candles(d, t, T, HUNT_A, a)
    if not full or a > 0.5: badge(d, "XAUUSD", a)
    # clean low
    for ci, ts in ((8, T[8] + 0.3), (12, T[12] + 0.3)):
        q = 0 if full else fade(t, ts, S(5, 0.0))
        if q > 0: circle(d, cx(ci), py(LOW), 24, C(ORANGE, a * q))
    q = pr(t, S(3, 0.85), 0.4)
    if q > 0:
        dashed(d, cx(8), lerp(cx(8), X1, ease(q)), py(LOW), C(ORANGE, a * 0.9))
        label(d, cx(17), py(LOW) - 46, "CLEAN LOW", C(WHITE, a * pr(t, S(3, 0.95), 0.3)), 28)
    # retail buys
    q = 0 if full else fade(t, S(4, 0.4), S(5, 0.3))
    if q > 0:
        label(d, cx(13), py(30.5) - 52, "BUY", C(TEAL, a * q), 30)
    # your stop
    q = pr(t, S(5, 0.3), 0.4)
    if q > 0:
        hit = pr(t, S(9, 0.35), 0.3)
        col = (RED[0], RED[1], RED[2]) if hit < 1 else RED
        dashed(d, cx(8), lerp(cx(8), X1, ease(q)), py(SL), C(RED, a * (1 - 0.45 * hit)))
        if hit < 1: label(d, cx(17), py(SL) + 10, "YOUR STOP", C(RED, a * q * (1 - hit)), 28)
        if hit > 0: label(d, cx(17), py(SL) + 10, "STOPPED OUT", C(RED, a * hit), 28)
    q = 0 if full else fade(t, S(5, 0.72), S(9, 0.3))
    if q > 0:
        label(d, cx(17) + 10, py(SL) + 48, "ROUND NUMBER", C(DGREY, a * q), 24, BOLD(24))
    # stacked stops
    q = 0 if full else fade(t, S(6, 0.05), S(9, 0.2))
    if q > 0:
        for k in range(7):
            xx = lerp(cx(7) + 10, cx(13) - 10, k / 6)
            xmark(d, xx, py(SL) + 32, C(ORANGE, a * pr(t, S(6, 0.05) + k * 0.08, 0.2) * (1 - pr(t, S(9, 0.2), 0.3))))
        lq = pr(t, S(7, 0.55), 0.3)
        label(d, cx(10), py(SL) + 60, "STOPS", C(ORANGE, a * q * (1 - lq)), 30)
        label(d, cx(10), py(SL) + 60, "LIQUIDITY", C(ORANGE, a * q * lq), 30)
    # stop hunt
    q = 1.0 if full else pr(t, S(9, 0.15), 0.3)
    if q > 0:
        circle(d, cx(HI), py(24.5), 28, C(ORANGE, a * q))
        label(d, cx(HI), py(24.5) + 38, "STOP HUNT", C(WHITE, a * q), 30)
    q = 0 if full else fade(t, S(10, 0.45), S(11, 0.25))
    if q > 0:
        callout(d, cx(17), 560, cx(HI) + 14, py(30.5) - 14, ["CLOSED BACK", "ABOVE THE LOW"], a * q)
    # target
    q = 1.0 if full else pr(t, S(11, 0.6), 0.4)
    if q > 0:
        x0 = cx(13) if full else cx(6)
        dashed(d, x0, lerp(x0, X1, ease(q)), py(TGT), C(TEAL, a * q))
        label(d, cx(16) if full else cx(11), py(TGT) - 46, "TARGET", C(TEAL, a * q), 28)
    q = 0 if full else fade(t, S(11, 0.7), S(12, 0.3))
    if q > 0:
        callout(d, cx(9) + 10, 560, cx(HI) - 4, py(SL) + 8, ["AND YOU'RE", "ALREADY OUT"], a * q)

def draw_NOT(d, t):
    draw_A(d, t, 0.35, full=True)
    items = [(False, "UNDER THE OBVIOUS LOW", S(13, 0.1)),
             (False, "ON A ROUND NUMBER", S(14, 0.15)),
             (True, "BEYOND THE LIQUIDITY", S(15, 0.45))]
    for k, (good, s, ts) in enumerate(items):
        q = pr(t, ts, 0.25)
        if q <= 0: continue
        y = 474 + k * 66 + (1 - ease(q)) * 16
        col = TEAL if good else RED
        if good: tick(d, 112, y + 20, C(col, q))
        else: xmark(d, 112, y + 20, C(col, q), r=14, w=6)
        d.text((150, y), s, font=XB(38), fill=C(WHITE if good else col, q))

def draw_B(d, t, a=1.0):
    T = times_B()
    draw_candles(d, t, T, HUNT_B, a)
    badge(d, "XAUUSD", a)
    dashed(d, cx(8), X1, py(LOW), C(ORANGE, a * 0.9))
    label(d, cx(17), py(LOW) - 46, "CLEAN LOW", C(WHITE, a * (1 - pr(t, S(18, 0.0), 0.2))), 28)
    q = fade(t, S(16, 0.2), S(18, 0.3))
    if q > 0:
        dashed(d, cx(8), X1, py(SL), C(DGREY, a * q * 0.7), w=3)
        label(d, cx(17) + 28, py(SL) + 10, "THE CROWD'S STOP", C(DGREY, a * q), 26)
    q = fade(t, S(16, 0.4), S(17, 0.1))
    if q > 0:
        callout(d, cx(17), 560, cx(13) + 10, py(30.5) - 20, ["DON'T BUY YET.", "LET IT HUNT."], a * q)
    q = pr(t, S(17, 0.5), 0.3)
    if q > 0:
        circle(d, cx(HI), py(24.5), 28, C(ORANGE, a * q))
        label(d, cx(HI) - 110, py(24.5) - 16, "SWEEP", C(WHITE, a * q), 30)
    q = fade(t, S(17, 0.85), S(18, 0.45))
    if q > 0:
        callout(d, cx(17), 560, cx(HI) + 14, py(30.5) - 14, ["CLOSED BACK", "ABOVE. NOW WE BUY."], a * q)
    q = pr(t, S(18, 0.05), 0.3)
    if q > 0:
        circle(d, cx(15), py(30.5), 24, C(ORANGE, a * q))
        label(d, cx(15) + 120, py(30.5) - 14, "ENTRY", C(WHITE, a * q), 30)
    q = pr(t, S(18, 0.35), 0.4)
    if q > 0:
        dashed(d, cx(8), lerp(cx(8), X1, ease(q)), py(SLB), C(RED, a * q))
        label(d, cx(10), py(SLB) + 12, "STOP: BELOW WICK + BUFFER", C(RED, a * q), 28)
    q = pr(t, E(18) + 0.2, 0.4)
    if q > 0:
        dashed(d, cx(6), lerp(cx(6), X1, ease(q)), py(TGT), C(TEAL, a * q))
        label(d, cx(11), py(TGT) - 46, "TARGET", C(TEAL, a * q), 28)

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
SEC = [("STOP HUNTS ON GOLD", 0, S(3) - 0.2), ("THE OBVIOUS STOP", S(3) - 0.2, S(8) - 0.15),
       ("THE STOP HUNT", S(8) - 0.15, S(13) - 0.15), ("WHERE NOT TO PUT IT", S(13) - 0.15, S(16) - 0.15),
       ("THE SMART STOP", S(16) - 0.15, S(19) - 0.15), ("HOW TO TRADE IT", S(19) - 0.15, S(23) - 0.15),
       ("FOLLOW FOR MORE", S(23) - 0.15, TOTAL + 1)]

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
    # chart layer
    if t < S(2) + 0.4:  # hook: full chart preview
        a = pr(t, 0, 0.3) * (1 - pr(t, S(2), 0.35))
        if a > 0: draw_A(d, t, a, full=True)
    elif t < S(13) - 0.15:
        a = 1 - pr(t, S(13) - 0.45, 0.3)
        draw_A(d, t, a)
    elif t < S(16) - 0.15:
        draw_NOT(d, t)
    else:
        a = pr(t, S(16) - 0.15, 0.3)
        if t >= S(19) - 0.2: a = 1 - 0.85 * pr(t, S(19) - 0.2, 0.4)
        if t >= S(23) - 0.2: a = 0.15 * (1 - pr(t, S(23) - 0.2, 0.3))
        if a > 0: draw_B(d, t, a)
    # glow
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(arr + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    # overlays
    draw_title(d, t)
    emph(d, t, S(12, 0.35), E(12) + 0.25, "IF YOUR STOP IS OBVIOUS", "IT'S A TARGET", RED)
    # how-to list
    if S(19) - 0.2 <= t < S(23) - 0.2:
        aa = 1 - pr(t, S(23) - 0.45, 0.25)
        items = [("1", "NEVER STACK YOUR SL", "UNDER AN OBVIOUS LOW", S(20, 0.05)),
                 ("2", "WAIT FOR THE SWEEP", "+ THE CLOSE ABOVE", S(21, 0.05)),
                 ("3", "SL BELOW THE WICK", "+ A BUFFER", S(22, 0.05))]
        for k, (n, l1, l2, ts) in enumerate(items):
            a = pr(t, ts, 0.25) * aa
            if a <= 0: continue
            y = 500 + k * 230 + (1 - ease(a)) * 30
            d.ellipse([110, y, 200, y + 90], outline=C(TEAL, a), width=5)
            fw = d.textbbox((0, 0), n, font=BLACK(54))
            d.text((155 - (fw[2] - fw[0]) / 2 - fw[0], y + 45 - (fw[3] - fw[1]) / 2 - fw[1]), n, font=BLACK(54), fill=C(TEAL, a))
            d.text((240, y + (0 if l2 else 18)), l1, font=XB(56), fill=C(WHITE, a))
            if l2: d.text((240, y + 66), l2, font=XB(56), fill=C(TEAL if k == 2 else DGREY, a))
    if t >= S(23) - 0.2:
        b = pr(t, S(23), 0.35)
        f = BLACK(140); s1, s2 = "RICARDO ", "FX"
        w = d.textlength(s1 + s2, font=f); x = (W - w) / 2; y = 600 + (1 - ease(b)) * 30
        d.text((x, y), s1, font=f, fill=C(WHITE, b)); d.text((x + d.textlength(s1, font=f), y), s2, font=f, fill=C(ORANGE, b))
        c = pr(t, S(23, 0.45), 0.3)
        s = "COMMENT \"STOP\" FOR PART 2"; fp = XB(46)
        tw = d.textlength(s, font=fp)
        d.rounded_rectangle([W / 2 - tw / 2 - 36, 830, W / 2 + tw / 2 + 36, 920], radius=45, outline=C(TEAL, c), width=4)
        d.text((W / 2 - tw / 2, 850), s, font=fp, fill=C(TEAL, c))
        label(d, W / 2, 980, "Educational content. Not financial advice.", C(GREY, c), 30, MED(30))
    draw_caption(d, t)
    # watermark
    if t < S(23) - 0.2:
        label(d, W / 2, 1300, "RICARDO FX", (55, 55, 55), 28, XB(28))
    # global fade in/out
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
