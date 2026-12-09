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
# Range/chop -> 3 big displacement candles (break the last high, leave an FVG) -> pullback into FVG -> continuation
BASE = [(36,36.5,33,33.5),(33.5,34,30,30.5),(30.5,31.5,28,28.5),(28.5,30,27.5,29.5),
        (29.5,32.8,29,32),(32,32.3,30,30.5),
        (30.5,31,28.5,29),(29,30.5,28,30),(30,31,28.8,29.2),(29.2,30.2,27.8,28.4),(28.4,29.6,27.6,29.3)]
A = BASE + [(29.3,34,29,33.8),(33.8,38.5,33.5,38.2),(38.2,41.5,38,41.2),
            (41.2,41.5,39,39.5),(39.5,40,36.5,37),(37,37.5,35.2,36.8),
            (36.8,40,36.5,39.6),(39.6,43,39.2,42.6),(42.6,45,42.2,44.6),(44.6,46,43.8,45.5)]
# weak grind: overlapping wicky candles that never close above the high, then fail
B = BASE + [(29.3,30.8,28.6,30.2),(30.2,31.2,29.3,29.9),(29.9,31.6,29.4,31.0),(31.0,32.2,30.1,30.6),
            (30.6,32.6,30.2,31.8),(31.8,32.7,30.9,31.2),(31.2,32.4,29.8,30.0),(30.0,30.4,27.9,28.2),(28.2,28.8,26.5,27.0)]
SH = 32.8                      # last swing high (candle 4)
GAP_LO, GAP_HI = 34.0, 38.0    # FVG between candle 11 high and candle 13 low
NC = 21
X0, X1 = 70, 1010
STEP = (X1 - X0) / NC; BW = STEP * 0.58
def cx(i): return X0 + STEP * (i + 0.5)
def py(p):
    lo, hi = 25, 47
    return 1060 - (p - lo) / (hi - lo) * (1060 - 420)

def times_A():
    T = {}
    for i in range(0, 6): T[i] = lerp(S(3, 0.0), S(3, 0.6), i / 5)
    for i in range(6, 11): T[i] = lerp(S(3, 0.7), S(4, 0.5), (i - 6) / 4)
    T[11], T[12], T[13] = S(5, 0.18), S(5, 0.32), S(5, 0.46)
    for i in range(14, 17): T[i] = lerp(S(11, 0.15), S(11, 0.85), (i - 14) / 2)
    for i in range(17, 21): T[i] = lerp(S(13, 0.3), E(13), (i - 17) / 3)
    return T

def times_B():
    T = {i: lerp(S(15, 0.0), S(15, 0.3), i / 10) for i in range(0, 11)}
    for i in range(11, 17): T[i] = lerp(S(16, 0.0), S(16, 0.75), (i - 11) / 5)
    for i in range(17, 20): T[i] = lerp(S(17, 0.3), E(17), (i - 17) / 2)
    return T

def draw_candle(d, i, o, h, l, c, a, dur=0.22):
    col = C(TEAL if c >= o else RED, a)
    x = cx(i)
    d.line([(x, py(h)), (x, py(l))], fill=col, width=4)
    y1, y2 = sorted([py(o), py(c)])
    if y2 - y1 < 4: y2 = y1 + 4
    d.rectangle([x - BW / 2, y1, x + BW / 2, y2], fill=col)

def draw_candles(d, t, data, T, a):
    for i, (o, h, l, c) in enumerate(data):
        p = pr(t, T[i], 0.22)
        if p <= 0: continue
        e = ease(p)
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

def zone(d, x0, x1, p_lo, p_hi, col, a, fill=0.22):
    if a <= 0: return
    d.rectangle([x0, py(p_hi), x1, py(p_lo)], fill=C(col, a * fill), outline=C(col, a * 0.8), width=2)

def draw_A(d, t, a=1.0, full=False):
    T = times_A()
    if full: t = 1e9
    # zones first (behind candles)
    q = 0 if full else fade(t, S(4, 0.1), S(5, 0.3))
    zone(d, cx(6) - BW, cx(10) + BW, 27.4, 31.2, DGREY, a * q, 0.18)
    q = 1.0 if full else pr(t, S(8, 0.3), 0.4)
    if q > 0:
        x1 = lerp(cx(11), X1, ease(q))
        zone(d, cx(11), x1, GAP_LO, GAP_HI, ORANGE, a * q)
    draw_candles(d, t, A, T, a)
    badge(d, "EURUSD", a)
    q = 0 if full else fade(t, S(4, 0.1), S(5, 0.3))
    if q > 0: label(d, cx(8), py(31.2) - 44, "CHOP", C(DGREY, a * q), 28)
    # displacement box
    q = 0 if full else fade(t, S(6, 0.0), S(7, 0.0))
    if q > 0:
        d.rounded_rectangle([cx(11) - BW, py(42.2), cx(13) + BW, py(28.6)], radius=14, outline=C(ORANGE, a * q), width=4)
        label(d, cx(12), py(42.2) - 50, "DISPLACEMENT", C(WHITE, a * q), 32)
    # BOS
    q = 1.0 if full else pr(t, S(7, 0.25), 0.4)
    if q > 0:
        x1 = lerp(cx(4), cx(11) + 34, ease(q))
        dashed(d, cx(4), x1, py(SH), C(ORANGE, a))
        label(d, cx(7) + 10, py(SH) - 44, "BOS", C(WHITE, a * pr(t, S(7, 0.45), 0.3)), 30)
    q = 0 if full else fade(t, S(7, 0.6), S(8, 0.2))
    if q > 0: circle(d, cx(11), py(SH), 26, C(ORANGE, a * q))
    # FVG label
    q = 1.0 if full else pr(t, S(8, 0.55), 0.3)
    if q > 0:
        f = XB(32); s = "FVG"; w = d.textlength(s, font=f)
        d.text((cx(11) - BW / 2 - 18 - w, (py(GAP_LO) + py(GAP_HI)) / 2 - 20), s, font=f, fill=C(ORANGE, a * q))
    q = 0 if full else fade(t, S(9, 0.1), S(10, 0.0))
    if q > 0:
        callout(d, cx(5), 520, cx(12) - 14, (py(GAP_LO) + py(GAP_HI)) / 2 - 10, ["PRICE MOVED SO FAST,", "ONE SIDE NEVER", "GOT FILLED"], a * q)
    # don't chase
    q = 0 if full else fade(t, S(10, 0.4), S(11, 0.2))
    if q > 0:
        xmark(d, cx(13), py(41.5) - 34, C(RED, a * q), r=14, w=6)
        label(d, cx(13) - 10, py(41.5) - 100, "DON'T CHASE", C(RED, a * q), 32)
    # entry
    q = 1.0 if full else pr(t, S(12, 0.0), 0.3)
    if q > 0:
        circle(d, cx(16), py(35.2), 24, C(ORANGE, a * q))
        label(d, cx(16), py(35.2) + 34, "ENTRY", C(WHITE, a * q), 28)
    q = 0 if full else fade(t, S(12, 0.3), S(13, 0.3))
    if q > 0:
        callout(d, cx(5), 520, cx(15) - 10, py(36.5) - 6, ["PULLBACK", "INTO THE GAP"], a * q)
    q = 1.0 if full else pr(t, E(13) - 0.2, 0.4)
    if q > 0:
        d.line([(cx(16) + 20, py(37.5)), (cx(19), py(45.6) + 24)], fill=C(TEAL, a * q * 0.9), width=4)

def draw_B(d, t, a=1.0):
    T = times_B()
    draw_candles(d, t, B, T, a)
    a = a * (1 - pr(t, S(18) - 0.3, 0.3))  # labels leave before the how-to list
    if a <= 0: return
    badge(d, "EURUSD", a)
    q = pr(t, S(15, 0.4), 0.4)
    if q > 0:
        dashed(d, cx(4), lerp(cx(4), X1, ease(q)), py(SH), C(ORANGE, a * 0.9))
        label(d, cx(17), py(SH) - 46, "LAST HIGH", C(WHITE, a * q), 28)
    q = fade(t, S(16, 0.6), S(17, 0.25))
    if q > 0:
        callout(d, cx(9), 520, cx(15), py(32.7) - 8, ["SMALL BODIES,", "WICKS EVERYWHERE"], a * q)
    q = fade(t, S(16, 0.85), S(17, 0.25))
    if q > 0:
        label(d, cx(14), py(26.5) + 6, "A GRIND", C(DGREY, a * q), 30)
    items = [("NO GAP", S(17, 0.0)), ("NO BREAK OF STRUCTURE", S(17, 0.2))]
    for k, (s, ts) in enumerate(items):
        q = pr(t, ts, 0.25)
        if q <= 0: continue
        y = 486 + k * 62
        xmark(d, X0 + 22, y + 22, C(RED, a * q), r=14, w=6)
        d.text((X0 + 56, y), s, font=XB(36), fill=C(RED, a * q))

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
SEC = [("DISPLACEMENT", 0, S(3) - 0.2), ("THE FOOTPRINT", S(3) - 0.2, S(7) - 0.15),
       ("THE TWO SIGNS", S(7) - 0.15, S(10) - 0.15), ("THE ENTRY", S(10) - 0.15, S(15) - 0.15),
       ("FAKE DISPLACEMENT", S(15) - 0.15, S(18) - 0.15), ("HOW TO TRADE IT", S(18) - 0.15, S(22) - 0.15),
       ("FOLLOW FOR MORE", S(22) - 0.15, TOTAL + 1)]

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
        if a > 0: draw_A(d, t, a, full=True)
    elif t < S(15):
        a = 1 - pr(t, S(15) - 0.35, 0.3)
        draw_A(d, t, a)
    else:
        a = 1.0
        if t >= S(18) - 0.2: a = 1 - 0.85 * pr(t, S(18) - 0.2, 0.4)
        if t >= S(22) - 0.2: a = 0.15 * (1 - pr(t, S(22) - 0.2, 0.3))
        if a > 0: draw_B(d, t, a)
    # glow
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(arr + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    # overlays
    draw_title(d, t)
    emph(d, t, S(14, 0.3), E(14) + 0.5, "DISPLACEMENT + PULLBACK INTO THE GAP", "IT'S A BUY", TEAL)
    emph(d, t, S(17, 0.45), E(17) + 0.4, "SLOW GRIND, NO GAP", "NO TRADE", RED)
    # how-to list
    if S(18) - 0.2 <= t < S(22) - 0.2:
        aa = 1 - pr(t, S(22) - 0.45, 0.25)
        items = [("1", "BIG BODIES THAT", "BREAK STRUCTURE", S(19, 0.1)),
                 ("2", "MARK THE FVG", "WAIT FOR THE PULLBACK", S(20, 0.05)),
                 ("3", "STOP BELOW", "THE START OF THE MOVE", S(21, 0.1))]
        for k, (n, l1, l2, ts) in enumerate(items):
            a = pr(t, ts, 0.25) * aa
            if a <= 0: continue
            y = 500 + k * 230 + (1 - ease(a)) * 30
            d.ellipse([110, y, 200, y + 90], outline=C(TEAL, a), width=5)
            fw = d.textbbox((0, 0), n, font=BLACK(54))
            d.text((155 - (fw[2] - fw[0]) / 2 - fw[0], y + 45 - (fw[3] - fw[1]) / 2 - fw[1]), n, font=BLACK(54), fill=C(TEAL, a))
            d.text((240, y + (0 if l2 else 18)), l1, font=XB(56), fill=C(WHITE, a))
            if l2: d.text((240, y + 66), l2, font=XB(56 if d.textlength(l2, font=XB(56)) < 760 else 46), fill=C(TEAL if k == 1 else DGREY, a))
    if t >= S(22) - 0.2:
        b = pr(t, S(22), 0.35)
        f = BLACK(140); s1, s2 = "RICARDO ", "FX"
        w = d.textlength(s1 + s2, font=f); x = (W - w) / 2; y = 600 + (1 - ease(b)) * 30
        d.text((x, y), s1, font=f, fill=C(WHITE, b)); d.text((x + d.textlength(s1, font=f), y), s2, font=f, fill=C(ORANGE, b))
        c = pr(t, S(22, 0.45), 0.3)
        s = "COMMENT \"BOOM\" FOR PART 2"; fp = XB(46)
        tw = d.textlength(s, font=fp)
        d.rounded_rectangle([W / 2 - tw / 2 - 36, 830, W / 2 + tw / 2 + 36, 920], radius=45, outline=C(TEAL, c), width=4)
        d.text((W / 2 - tw / 2, 850), s, font=fp, fill=C(TEAL, c))
        label(d, W / 2, 980, "Educational content. Not financial advice.", C(GREY, c), 30, MED(30))
    draw_caption(d, t)
    # watermark
    if t < S(22) - 0.2:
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
