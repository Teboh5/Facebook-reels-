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
# gold, 5-minute candles: tight pre-open range -> 9:30 spike through the range high (first 15 min)
# -> long wick, close back inside the range -> break of the 15-minute low -> drop through the range low
A = [(31,32.4,30.6,32),(32,34.2,31.7,33.6),(33.6,34,32.2,32.5),(32.5,32.9,29.6,30.2),
     (30.2,31.8,29.9,31.5),(31.5,34.1,31.2,33.8),(33.8,34.2,32.6,32.9),(32.9,33.3,31.9,32.1),
     (32.1,37.6,31.6,37.2),(37.2,39.8,36.6,38.4),(38.4,38.7,33.3,33.6),
     (33.6,33.9,32.1,32.4),(32.4,32.7,30.5,30.8),(30.8,31.1,27.5,27.8),(27.8,28.9,27.4,28.4),
     (28.4,28.6,25.1,25.4),(25.4,25.9,24.2,24.6)]
OPEN_I, SPK, BACK, BRK = 8, 9, 10, 12
R_HI, R_LO = 34.2, 29.6          # pre-open range
O_HI, O_LO = 39.8, 31.6          # first 15 minutes (candles 8-10)
NC = len(A)
X0, X1 = 70, 1010
STEP = (X1 - X0) / NC; BW = STEP * 0.58
def cx(i): return X0 + STEP * (i + 0.5)
def py(p):
    lo, hi = 22, 43
    return 1060 - (p - lo) / (hi - lo) * (1060 - 420)
XOPEN = (cx(7) + cx(8)) / 2

def candle_times():
    T = {}
    for i in range(0, 8): T[i] = lerp(S(3, 0.05), E(3) - 0.2, i / 7)
    T[8] = S(6, 0.1); T[9] = S(6, 0.5)
    T[10] = S(9, 0.15)
    T[11] = S(12, 0.05); T[12] = S(12, 0.45)
    for i in range(13, 17): T[i] = lerp(S(13, 0.05), S(13, 0.75), (i - 13) / 3)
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

def vdashed(d, x, y0, y1, col, w=3, dash=14, gap=10):
    y = y0
    while y < y1:
        d.line([(x, y), (x, min(y + dash, y1))], fill=col, width=w); y += dash + gap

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

def draw_box(d, t, a, full):
    """translucent first-15-minutes box (drawn before candles)"""
    q = 1 if full else pr(t, S(9, 0.05), 0.5)
    if q <= 0: return
    xa = cx(OPEN_I) - BW / 2 - 10; xb = cx(BACK) + BW / 2 + 10
    yt = lerp(py(O_LO), py(O_HI), ease(q))
    d.rectangle([xa, yt, xb, py(O_LO)], fill=C(ORANGE, 0.13 * a))
    d.rectangle([xa, yt, xb, py(O_LO)], outline=C(ORANGE, 0.6 * a * q), width=2)
    la = a * (1 if full else pr(t, S(9, 0.3), 0.3))
    if la > 0: label(d, cx(SPK), py(O_HI) - 46, "FIRST 15 MIN", C(ORANGE, la), 30)

def draw_chart(d, t, alpha=1.0, full=False):
    T = candle_times()
    if full: t = 1e9
    a = alpha
    # 9:30 open line
    q = 1 if full else pr(t, S(5, 0.05), 0.4)
    if q > 0:
        vdashed(d, XOPEN, 430, lerp(430, 990, ease(q)), C(DGREY, a * q * 0.7))
        label(d, XOPEN, 1000, "9:30 NY OPEN", C(WHITE, a * (1 if full else pr(t, S(5, 0.3), 0.3))), 30)
    draw_box(d, t, a, full)
    # pre-open range high
    q = 1 if full else pr(t, S(4, 0.05), 0.5)
    if q > 0:
        x0 = cx(0) - 20
        dashed(d, x0, lerp(x0, X1 - 6, ease(q)), py(R_HI), C(ORANGE, a * (0.55 if full else 1 - 0.45 * pr(t, S(9), 0.4))))
        la = a * (1 if full else pr(t, S(4, 0.25), 0.3) * (1 - pr(t, S(8, 0.7), 0.3)))
        if la > 0: label(d, cx(13.6), py(R_HI) - 46, "RANGE HIGH", C(ORANGE, la), 30)
    # pre-open range low
    q = 1 if full else pr(t, S(13, 0.35), 0.4)
    if q > 0:
        x0 = cx(0) - 20
        dashed(d, x0, lerp(x0, X1 - 6, ease(q)), py(R_LO), C(DGREY, a * q * 0.7), w=3)
        if not full:
            la = a * pr(t, S(13, 0.5), 0.3) * (1 - pr(t, S(14, 0.9), 0.3))
            if la > 0: label(d, cx(3.5), py(R_LO) + 12, "RANGE LOW", C(DGREY, la), 28)
    # 15-minute low extended
    q = 1 if full else pr(t, S(12, 0.0), 0.5)
    if q > 0:
        x0 = cx(BACK) + BW / 2 + 10
        dashed(d, x0, lerp(x0, X1 - 6, ease(q)), py(O_LO), C(ORANGE, a * 0.9), w=3)
        if not full:
            la = a * pr(t, S(12, 0.2), 0.3) * (1 - pr(t, S(15) - 0.3, 0.3))
            if la > 0: label(d, cx(15), py(O_LO) - 44, "15M LOW", C(ORANGE, la), 28)
    # candles
    for i in range(NC):
        p = pr(t, T[i], 0.25)
        if p <= 0: continue
        o, h, l, c = A[i]; e = ease(p)
        c2 = lerp(o, c, e); h2 = lerp(o, h, e) if h > o else o; l2 = lerp(o, l, e)
        draw_candle(d, i, o, max(h2, o, c2), min(l2, o, c2), c2, a)
    if full: return
    # range circle (chop)
    q = pr(t, S(3, 0.55), 0.3) * (1 - pr(t, S(4, 0.1), 0.3))
    if q > 0:
        label(d, cx(3.5), py(R_LO) + 14, "TIGHT RANGE", C(WHITE, a * q), 30)
    # buy stops above the range high
    q = pr(t, S(4, 0.6), 0.3)
    if q > 0:
        hit = pr(t, T[8] + 0.15, 0.2)
        qq = a * q * (1 - pr(t, S(8, 0.2), 0.4))
        if qq > 0:
            col = C(ORANGE if hit == 0 else RED, qq)
            yy = py(35.4)
            for k in range(5):
                xx = lerp(cx(1), cx(6), k / 4)
                d.line([(xx - 8, yy - 8), (xx + 8, yy + 8)], fill=col, width=4)
                d.line([(xx - 8, yy + 8), (xx + 8, yy - 8)], fill=col, width=4)
            label(d, cx(3.5), yy - 56, "BUY STOPS" if hit < 1 else "STOPS HIT", col, 30)
    # breakout buyers
    ca = a * pr(t, S(7, 0.15), 0.3) * (1 - pr(t, S(8, 0.6), 0.3))
    if ca > 0:
        callout(d, cx(3.5), 450, cx(SPK) - 22, py(39.2), ["BREAKOUT BUYERS", "BUY THE TOP"], ca)
    # stall: long wick
    q = pr(t, S(8, 0.45), 0.3) * (1 - pr(t, S(9, 0.1), 0.3))
    if q > 0:
        circle(d, cx(SPK), py(39.1), 34, C(ORANGE, a * q))
        label(d, cx(12.2), py(39.1) - 18, "LONG WICK", C(WHITE, a * q), 30)
    # closed back inside
    ca = a * pr(t, T[BACK] + 0.4, 0.3) * (1 - pr(t, S(10, 0.85), 0.3))
    if ca > 0:
        circle(d, cx(BACK), py(33.6), 28, C(ORANGE, ca))
        callout(d, cx(14), 560, cx(BACK) + 26, py(33.6) - 14, ["CLOSED BACK", "INSIDE THE RANGE"], ca)
    # smart money sells at the top
    ca = a * pr(t, S(11, 0.1), 0.3) * (1 - pr(t, S(12, 0.1), 0.3))
    if ca > 0:
        callout(d, cx(14), 470, cx(SPK) + 24, py(O_HI) + 4, ["SMART MONEY", "SELLS HERE"], ca)
    # 15-minute low broken
    q = pr(t, T[BRK] + 0.3, 0.3) * (1 - pr(t, S(14, 0.1), 0.4))
    if q > 0:
        circle(d, cx(BRK), py(O_LO), 30, C(ORANGE, a * q))
    # big drop arrow
    q = pr(t, S(13, 0.8), 0.3) * (1 - pr(t, S(15) - 0.3, 0.3))
    if q > 0:
        callout(d, cx(10.5), py(28.2), cx(15) - 22, py(25.6), ["THE REAL", "MOVE"], a * q)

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
SEC = [("GOLD AT THE NY OPEN", 0, S(3) - 0.2), ("BEFORE THE OPEN", S(3) - 0.2, S(5) - 0.15),
       ("9:30 NY OPEN", S(5) - 0.15, S(9) - 0.15), ("THE TRAP", S(9) - 0.15, S(12) - 0.15),
       ("THE REAL MOVE", S(12) - 0.15, S(15) - 0.15),
       ("HOW TO TRADE IT", S(15) - 0.15, S(18) - 0.15), ("FOLLOW FOR MORE", S(18) - 0.15, TOTAL + 1)]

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
        if a > 0: draw_chart(d, t, a, full=True)
    else:
        a = pr(t, S(2) + 0.4, 0.3)
        if t >= S(15) - 0.2: a = 1 - 0.9 * pr(t, S(15) - 0.2, 0.4)
        if t >= S(18) - 0.2: a = 0.1 * (1 - pr(t, S(18) - 0.2, 0.3))
        if a > 0: draw_chart(d, t, a)
    # glow
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(arr + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    # overlays
    draw_title(d, t)
    emph(d, t, S(1, 0.2), E(1) + 0.3, "GOLD AT THE NEW YORK OPEN", "THE 15-MINUTE TRAP", ORANGE)
    emph(d, t, S(10, 0.1), E(10) + 0.2, "NOT A BREAKOUT", "IT'S A STOP HUNT", ORANGE)
    emph(d, t, S(14, 0.05), E(14) + 0.3, "SPIKE ABOVE, CLOSE BACK INSIDE?", "IT'S A SELL", RED)
    # how-to list
    if S(15) - 0.2 <= t < S(18) - 0.2:
        aa = 1 - pr(t, S(18) - 0.45, 0.25)
        items = [("1", "SKIP THE FIRST", "15 MINUTES", S(15, 0.45)),
                 ("2", "MARK THE HIGH", "AND LOW OF THAT RANGE", S(16, 0.0)),
                 ("3", "SWEEP + CLOSE INSIDE", "THEN TRADE THE BREAK", S(17, 0.0))]
        for k, (n, l1, l2, ts) in enumerate(items):
            a = pr(t, ts, 0.25) * aa
            if a <= 0: continue
            y = 500 + k * 230 + (1 - ease(a)) * 30
            d.ellipse([110, y, 200, y + 90], outline=C(TEAL, a), width=5)
            fw = d.textbbox((0, 0), n, font=BLACK(54))
            d.text((155 - (fw[2] - fw[0]) / 2 - fw[0], y + 45 - (fw[3] - fw[1]) / 2 - fw[1]), n, font=BLACK(54), fill=C(TEAL, a))
            d.text((240, y + (0 if l2 else 18)), l1, font=XB(56), fill=C(WHITE, a))
            if l2: d.text((240, y + 66), l2, font=XB(56), fill=C(TEAL if k == 2 else DGREY, a))
    if t >= S(18) - 0.2:
        b = pr(t, S(18), 0.35)
        f = BLACK(140); s1, s2 = "RICARDO ", "FX"
        w = d.textlength(s1 + s2, font=f); x = (W - w) / 2; y = 600 + (1 - ease(b)) * 30
        d.text((x, y), s1, font=f, fill=C(WHITE, b)); d.text((x + d.textlength(s1, font=f), y), s2, font=f, fill=C(ORANGE, b))
        c = pr(t, S(18, 0.45), 0.3)
        s = "COMMENT \"GOLD\" FOR PART 2"; fp = XB(46)
        tw = d.textlength(s, font=fp)
        d.rounded_rectangle([W / 2 - tw / 2 - 36, 830, W / 2 + tw / 2 + 36, 920], radius=45, outline=C(TEAL, c), width=4)
        d.text((W / 2 - tw / 2, 850), s, font=fp, fill=C(TEAL, c))
        label(d, W / 2, 980, "Educational content. Not financial advice.", C(GREY, c), 30, MED(30))
    draw_caption(d, t)
    # watermark
    if t < S(18) - 0.2:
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
