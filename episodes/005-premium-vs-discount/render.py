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
# swing low -> impulse to swing high -> retail buys the top -> pullback into discount -> reaction -> new high
A = [(25,25.6,23.5,24),(24,24.5,21.8,22.3),(22.3,22.8,20,21.2),
     (21.2,24,21,23.6),(23.6,27,23.3,26.6),(26.6,30,26.2,29.5),(29.5,30.2,28.2,28.8),
     (28.8,33.5,28.5,33),(33,37,32.6,36.5),(36.5,40,36,39.2),
     (39.2,39.8,37.8,38.2),(38.2,39.5,37.9,39),
     (39,39.2,35.5,36),(36,36.6,32.5,33),(33,33.6,29.5,30),(30,30.5,26.5,27),
     (27,28.5,24.8,28.2),
     (28.2,31.5,27.8,31.2),(31.2,35,30.8,34.6),(34.6,38.5,34.2,38),(38,42,37.6,41.5),(41.5,44.5,41,44)]
SL, SH = 20, 40
EQ = (SL + SH) / 2
STOP = 37.3
SLI, SHI, TRI, RXI = 2, 9, 11, 16
NC = len(A)
X0, X1 = 70, 1010
STEP = (X1 - X0) / NC; BW = STEP * 0.58
def cx(i): return X0 + STEP * (i + 0.5)
def py(p):
    lo, hi = 18, 46
    return 1060 - (p - lo) / (hi - lo) * (1060 - 420)

def candle_times():
    T = {}
    for i in range(0, 3): T[i] = lerp(S(3, 0.2), S(3, 0.75), i / 2)
    for i in range(3, 10): T[i] = lerp(S(4), E(4) - 0.15, (i - 3) / 6)
    T[10] = S(10, 0.15); T[11] = S(10, 0.4)
    T[12] = S(11, 0.5); T[13] = S(11, 0.75)
    T[14] = S(12, 0.3); T[15] = S(12, 0.6)
    T[16] = S(13, 0.1)
    for i in range(17, 22): T[i] = lerp(S(14, 0.25), E(14) - 0.1, (i - 17) / 4)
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

def dashed_seg(d, p0, p1, col, w=3, dash=14, gap=10):
    (x0, y0), (x1, y1) = p0, p1
    L = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
    s = 0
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

def draw_zones(d, t, a, full):
    """translucent premium / discount boxes (drawn before candles)"""
    xa, xb = cx(SLI) - 20, X1 - 6
    q = 1 if full else pr(t, S(7, 0.05), 0.4)
    if q > 0: d.rectangle([xa, py(SH), xb, py(EQ)], fill=C(RED, 0.13 * a * q))
    q = 1 if full else pr(t, S(8, 0.05), 0.4)
    if q > 0: d.rectangle([xa, py(EQ), xb, py(SL)], fill=C(TEAL, 0.11 * a * q))

def draw_chart(d, t, alpha=1.0, full=False):
    T = candle_times()
    if full: t = 1e9
    a = alpha
    draw_zones(d, t, a, full)
    # fib levels: swing high / 50% / swing low
    t_fib = S(5, 0.15)
    q = pr(t, t_fib, 0.6)
    if q > 0 and not full:
        p0, p1 = (cx(SLI), py(SL)), (cx(SHI), py(SH))
        e = ease(q); qa = a * (1 - pr(t, S(7), 0.4))
        if qa > 0: dashed_seg(d, p0, (lerp(p0[0], p1[0], e), lerp(p0[1], p1[1], e)), C(DGREY, qa))
    for lv, ts in ((SH, S(5, 0.45)), (SL, S(5, 0.45)), (EQ, S(5, 0.8))):
        q = 1 if full else pr(t, ts, 0.5)
        if q > 0:
            x0 = cx(SLI) - 20
            col = ORANGE if lv == EQ else (DGREY if lv == SL else DGREY)
            dashed(d, x0, lerp(x0, X1 - 6, ease(q)), py(lv), C(col, a * (1 if lv == EQ else 0.8)), w=4 if lv == EQ else 3)
    # swing points
    for ci, price, txt, above, ts in ((SLI, SL, "SWING LOW", False, S(3, 0.8)), (SHI, SH, "SWING HIGH", True, E(4) - 0.05)):
        q = pr(t, ts, 0.3)
        if q > 0 and not full:
            fade = 1 - pr(t, S(7), 0.35)
            if fade > 0:
                circle(d, cx(ci), py(price), 26, C(ORANGE, a * q * fade))
                label(d, cx(ci) + (0 if above else 40), py(price) + (-84 if above else 36), txt, C(WHITE, a * q * fade), 28)
    # equilibrium label
    q = 1 if full else pr(t, S(6, 0.1), 0.3)
    if q > 0:
        label(d, 215, py(EQ) - 44, "50% EQUILIBRIUM", C(ORANGE, a * q), 28)
    # zone labels
    q = 1 if full else pr(t, S(7, 0.15), 0.3)
    if q > 0:
        label(d, 215, py(36.3), "PREMIUM", C(RED, a * q), 38)
        if not full: label(d, 215, py(36.3) + 46, "EXPENSIVE", C(DGREY, a * q * pr(t, S(7, 0.7), 0.3)), 24, BOLD(24))
    q = 1 if full else pr(t, S(8, 0.15), 0.3)
    if q > 0:
        label(d, 912, py(23.2), "DISCOUNT", C(TEAL, a * q), 38)
        if not full: label(d, 912, py(23.2) + 46, "CHEAP", C(DGREY, a * q * pr(t, S(8, 0.7), 0.3)), 24, BOLD(24))
    # candles
    for i in range(NC):
        p = pr(t, T[i], 0.25)
        if p <= 0: continue
        o, h, l, c = A[i]; e = ease(p)
        c2 = lerp(o, c, e); h2 = lerp(o, h, e) if h > o else o; l2 = lerp(o, l, e)
        draw_candle(d, i, o, max(h2, o, c2), min(l2, o, c2), c2, a)
    if full: return
    # the trap: buying the top in premium
    t_tr = S(10, 0.65)
    q = pr(t, t_tr, 0.3) * (1 - pr(t, S(12, 0.1), 0.35))
    if q > 0:
        circle(d, cx(TRI), py(39), 28, C(ORANGE, a * q))
        label(d, cx(TRI) + 60, py(SH) - 100, "BUYING THE TOP", C(WHITE, a * q), 30)
    t_st = S(11, 0.2)
    q = pr(t, t_st, 0.4) * (1 - pr(t, S(12, 0.1), 0.35))
    if q > 0:
        x0 = cx(10) - 20
        dashed(d, x0, lerp(x0, cx(13) + 22, ease(q)), py(STOP), C(RED, a))
        hit = pr(t, T[12] + 0.15, 0.2)
        label(d, cx(16), py(STOP) - 18, "STOP", C(RED, a * q * (1 - hit)), 30)
        if hit > 0: label(d, cx(16) + 40, py(STOP) - 18, "STOPPED OUT", C(RED, a * q * hit), 30)
    # the reaction in discount
    t_rx = S(13, 0.3)
    q = pr(t, t_rx, 0.3)
    if q > 0:
        qq = a * q * (1 - pr(t, S(15), 0.35))
        if qq > 0:
            circle(d, cx(RXI), py(25.3), 30, C(ORANGE, qq))
            label(d, cx(RXI) - 140, py(25.3) - 16, "REACTION", C(WHITE, qq), 30)
        ca = a * pr(t, S(14, 0.6), 0.3) * (1 - pr(t, S(16, 0.05), 0.3))
        if ca > 0:
            callout(d, cx(13.5), 440, cx(19) - 24, py(38.6), ["BOUGHT IN DISCOUNT,", "RODE IT TO A NEW HIGH"], ca)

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
SEC = [("PREMIUM VS DISCOUNT", 0, S(3) - 0.2), ("FIND THE RANGE", S(3) - 0.2, S(7) - 0.15),
       ("PREMIUM VS DISCOUNT", S(7) - 0.15, S(10) - 0.15), ("THE RETAIL TRAP", S(10) - 0.15, S(12) - 0.15),
       ("THE SMART ENTRY", S(12) - 0.15, S(17) - 0.15),
       ("HOW TO TRADE IT", S(17) - 0.15, S(20) - 0.15), ("FOLLOW FOR MORE", S(20) - 0.15, TOTAL + 1)]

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
        if t >= S(17) - 0.2: a = 1 - 0.9 * pr(t, S(17) - 0.2, 0.4)
        if t >= S(20) - 0.2: a = 0.1 * (1 - pr(t, S(20) - 0.2, 0.3))
        if a > 0: draw_chart(d, t, a)
    # glow
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(arr + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    # overlays
    draw_title(d, t)
    emph(d, t, S(9, 0.4), E(9) + 0.2, "LIKE SHOPPING", "DON'T PAY FULL PRICE", ORANGE)
    emph(d, t, S(11, 0.6), E(11) + 0.2, "BOUGHT IN PREMIUM?", "YOU'RE THE LIQUIDITY", RED)
    emph(d, t, S(15, 0.1), E(15) + 0.1, "UPTREND + DISCOUNT", "IT'S A BUY", TEAL)
    emph(d, t, S(16, 0.1), E(16) + 0.4, "DOWNTREND + PREMIUM", "IT'S A SELL", RED)
    # how-to list
    if S(17) - 0.2 <= t < S(20) - 0.2:
        aa = 1 - pr(t, S(20) - 0.45, 0.25)
        items = [("1", "MARK SWING LOW", "AND SWING HIGH", S(17, 0.45)),
                 ("2", "FIND THE 50%", "EQUILIBRIUM", S(18, 0.0)),
                 ("3", "BUY IN DISCOUNT", "AFTER A REACTION", S(18, 0.55))]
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
        s = "COMMENT \"DISCOUNT\" FOR PART 2"; fp = XB(46)
        tw = d.textlength(s, font=fp)
        d.rounded_rectangle([W / 2 - tw / 2 - 36, 830, W / 2 + tw / 2 + 36, 920], radius=45, outline=C(TEAL, c), width=4)
        d.text((W / 2 - tw / 2, 850), s, font=fp, fill=C(TEAL, c))
        label(d, W / 2, 980, "Educational content. Not financial advice.", C(GREY, c), 30, MED(30))
    draw_caption(d, t)
    # watermark
    if t < S(20) - 0.2:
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
