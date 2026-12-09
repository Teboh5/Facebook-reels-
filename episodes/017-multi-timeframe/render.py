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
# Chart A: 4H uptrend (HH/HL, BOS) pulling back into a 4H demand zone
A = [(20,22,19,21.5),(21.5,25,21,24.5),(24.5,27.5,24,27),(27,27.3,24.5,25),(25,25.5,23,23.5),
     (23.5,27,23.2,26.5),(26.5,31,26,30.5),(30.5,33.5,30,33),(33,33.2,30,30.5),(30.5,31,28.5,29),
     (29,32.5,28.8,32),(32,36.5,31.5,36),(36,39.5,35.5,39),(39,39.3,36,36.5),(36.5,37,33.5,34),
     (34,34.5,31,31.5),(31.5,32,29.8,31.2)]
AZ = (28.5, 31.0)          # 4H demand zone (last down candle before the BOS leg)
# Chart B: 15M inside the zone: LH/LL, sweep, CHoCH, pullback entry, run to 4H high
B = [(40,40.5,37,37.5),(37.5,38,35,35.5),(35.5,38.5,35,38),(38,38.2,34,34.5),(34.5,35,32,32.5),
     (32.5,35.5,32.2,35),(35,35.2,31.5,32),(32,32.5,30,30.5),(30.5,32,28,31.8),(31.8,34.5,31.5,34),
     (34,37.5,33.8,37),(37,37.3,35,35.4),(35.2,36.2,34.2,36),(36,39,35.6,38.7),(38.7,42,38.3,41.6),
     (41.6,45,41,44.6)]
BZ = (27.5, 33.5)          # the 4H zone as seen on the 15M
SLB, TGB, CHB = 26.8, 45.0, 35.5
X0, X1 = 70, 1010
def geo(n):
    st = (X1 - X0) / n
    return st, st * 0.58
def cxn(n, i): return X0 + geo(n)[0] * (i + 0.5)
def py(p):
    lo, hi = 17, 47
    return 1060 - (p - lo) / (hi - lo) * (1060 - 420)

def times_A():
    T = {}
    for i in range(0, 7): T[i] = lerp(S(3, 0.05), E(3) - 0.2, i / 6)
    for i in range(7, 13): T[i] = lerp(S(4, 0.0), E(4) - 0.2, (i - 7) / 5)
    for i in range(13, 17): T[i] = lerp(S(7, 0.1), S(7, 0.75), (i - 13) / 3)
    return T

def times_B():
    T = {}
    for i in range(0, 8): T[i] = lerp(S(10, 0.0), S(10, 0.75), i / 7)
    T[8] = S(12, 0.12)
    for i in range(9, 11): T[i] = lerp(S(12, 0.5), S(12, 0.75), i - 9)
    for i in range(11, 13): T[i] = lerp(S(14, 0.0), S(14, 0.15), i - 11)
    for i in range(13, 16): T[i] = lerp(S(15, 0.0), S(15, 0.35), (i - 13) / 2)
    return T

def draw_candle(d, n, i, o, h, l, c, a):
    col = C(TEAL if c >= o else RED, a)
    x = cxn(n, i); bw = geo(n)[1]
    d.line([(x, py(h)), (x, py(l))], fill=col, width=4)
    y1, y2 = sorted([py(o), py(c)])
    if y2 - y1 < 4: y2 = y1 + 4
    d.rectangle([x - bw / 2, y1, x + bw / 2, y2], fill=col)

def draw_candles(d, t, data, T, a):
    n = len(data)
    for i in range(n):
        p = pr(t, T[i], 0.22)
        if p <= 0: continue
        o, h, l, c = data[i]; e = ease(p)
        c2 = lerp(o, c, e); h2 = lerp(o, h, e) if h > o else o; l2 = lerp(o, l, e)
        draw_candle(d, n, i, o, max(h2, o, c2), min(l2, o, c2), c2, a)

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
    """timeframe pill top-left of the chart"""
    if a <= 0: return
    f = XB(30); w = d.textlength(s, font=f)
    d.rounded_rectangle([X0, 398, X0 + w + 44, 450], radius=26, outline=C(TEAL, a), width=3)
    d.text((X0 + 22, 405), s, font=f, fill=C(TEAL, a))

def draw_A(d, t, a=1.0, full=False):
    n = len(A); cx = lambda i: cxn(n, i)
    T = times_A()
    if full: t = 1e9
    # zone box (under candles)
    q = 1.0 if full else pr(t, S(7, 0.55), 0.4)
    if q > 0:
        d.rectangle([cx(9) - 20, py(AZ[1]), X1, py(AZ[0])], fill=C((5, 32, 26), a * q))
        dashed(d, cx(9) - 20, X1, py(AZ[1]), C(TEAL, a * q * 0.6), w=2)
        dashed(d, cx(9) - 20, X1, py(AZ[0]), C(TEAL, a * q * 0.6), w=2)
    draw_candles(d, t, A, T, a)
    badge(d, "4H CHART", a)
    if full: return
    # HH / HL labels
    for ci, txt, up in ((4, "HL", False), (7, "HH", True), (9, "HL", False), (12, "HH", True)):
        q = fade(t, T[ci] + 0.25, S(5, 0.0))
        if q <= 0: continue
        o, h, l, c = A[ci]
        if up: label(d, cx(ci), py(h) - 52, txt, C(WHITE, a * q), 30)
        else: label(d, cx(ci), py(l) + 14, txt, C(WHITE, a * q), 30)
    # BOS
    q = fade(t, S(5, 0.05), S(7, 0.0))
    if q > 0:
        y = py(33.5)
        dashed(d, cx(7), lerp(cx(7), cx(11) + 30, ease(pr(t, S(5, 0.05), 0.4))), y, C(ORANGE, a * q))
        label(d, cx(9), y - 48, "BOS", C(WHITE, a * pr(t, S(5, 0.25), 0.3) * q), 30)
    # zone label
    q = fade(t, S(7, 0.7), S(9, 0.5))
    if q > 0:
        label(d, cx(11) + 20, py(AZ[0]) + 12, "4H DEMAND ZONE", C(TEAL, a * q), 30)
    # blind buyers
    q = fade(t, S(8, 0.15), S(9, 0.0))
    if q > 0:
        callout(d, cx(14) + 6, 900, cx(16) - 6, py(29.8) + 18, ["BLIND BUYERS", "GET STOPPED OUT"], a * q)
    # zoom box -> 15M
    q = pr(t, S(9, 0.35), 0.3)
    if q > 0:
        x0, x1 = cx(15) - 32, X1 + 8
        d.rounded_rectangle([x0, py(34.5) - 16, x1, py(29.8) + 18], radius=12, outline=C(ORANGE, a * q), width=5)
        label(d, x0 - 56, (py(34.5) + py(29.8)) / 2 - 20, "15M", C(ORANGE, a * q), 34, BLACK(34))

def draw_B(d, t, a=1.0):
    n = len(B); cx = lambda i: cxn(n, i)
    T = times_B()
    # 4H zone on 15M
    q = pr(t, S(10, 0.05), 0.4)
    if q > 0:
        d.rectangle([X0, py(BZ[1]), X1, py(BZ[0])], fill=C((5, 32, 26), a * q))
        dashed(d, X0, X1, py(BZ[1]), C(TEAL, a * q * 0.6), w=2)
        label(d, cx(1) + 6, (py(BZ[0]) + py(BZ[1])) / 2 - 18, "4H ZONE", C(TEAL, a * q), 30)
    draw_candles(d, t, B, T, a)
    badge(d, "15M CHART", a)
    # LH / LL labels
    for ci, txt, up in ((2, "LH", True), (4, "LL", False), (5, "LH", True), (7, "LL", False)):
        q = fade(t, T[ci] + 0.3, S(12, 0.65))
        if q <= 0: continue
        o, h, l, c = B[ci]
        if up: label(d, cx(ci), py(h) - 52, txt, C(WHITE, a * q), 30)
        else: label(d, cx(ci), py(l) + 14, txt, C(WHITE, a * q), 30)
    # no entry yet
    q = fade(t, S(11, 0.1), S(12, 0.1))
    if q > 0:
        callout(d, cx(11) + 20, 560, cx(7) + 18, py(32.5) - 8, ["NO SHIFT YET.", "NO ENTRY."], a * q)
    # sweep
    q = fade(t, S(12, 0.3), S(14, 0.3))
    if q > 0:
        circle(d, cx(8), py(28), 26, C(ORANGE, a * q))
        label(d, cx(8), py(28) + 34, "SWEEP", C(WHITE, a * q), 30)
    # CHoCH
    q = pr(t, S(12, 0.72), 0.4)
    if q > 0:
        y = py(CHB)
        dashed(d, cx(5), lerp(cx(5), cx(10) + 30, ease(q)), y, C(ORANGE, a))
        label(d, cx(8), y - 50, "CHoCH", C(WHITE, a * pr(t, S(13, 0.0), 0.3)), 30)
    q = fade(t, S(13, 0.55), S(14, 0.05))
    if q > 0:
        callout(d, cx(3) + 10, 478, cx(8) - 20, py(CHB) - 56, ["15M NOW AGREES", "WITH THE 4H"], a * q)
    # entry
    q = pr(t, S(14, 0.12), 0.3)
    if q > 0:
        circle(d, cx(12), py(34.2), 26, C(ORANGE, a * q))
        label(d, cx(12), py(34.2) + 32, "ENTRY", C(WHITE, a * q), 30)
    # stop loss
    q = pr(t, S(14, 0.32), 0.3)
    if q > 0:
        y = py(SLB)
        dashed(d, cx(7), lerp(cx(7), X1, ease(q)), y, C(RED, a * q))
        label(d, cx(13), y + 12, "STOP LOSS", C(RED, a * q), 30)
    # target 4H high
    q = pr(t, S(14, 0.7), 0.3)
    if q > 0:
        y = py(TGB)
        dashed(d, cx(6), lerp(cx(6), X1, ease(q)), y, C(TEAL, a * q))
        label(d, cx(9), y - 48, "TARGET: 4H HIGH", C(TEAL, a * q), 30)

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
SEC = [("MULTI-TIMEFRAME", 0, S(3) - 0.2), ("4H BIAS", S(3) - 0.2, S(7) - 0.15),
       ("4H DEMAND ZONE", S(7) - 0.15, S(10) - 0.15), ("15M ENTRY", S(10) - 0.15, S(16) - 0.15),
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
    if t < S(2) + 0.4:  # hook: full 4H chart preview
        a = pr(t, 0, 0.3) * (1 - pr(t, S(2), 0.35))
        if a > 0: draw_A(d, t, a, full=True)
    elif t < S(10):
        a = pr(t, S(3) - 0.1, 0.3) * (1 - pr(t, E(9) - 0.05, 0.3))
        if a > 0: draw_A(d, t, a)
    else:
        a = pr(t, S(10) - 0.1, 0.3)
        if t >= S(16) - 0.2: a = 1 - 0.85 * pr(t, S(16) - 0.2, 0.4)
        if t >= S(20) - 0.2: a = 0.15 * (1 - pr(t, S(20) - 0.2, 0.3))
        if a > 0: draw_B(d, t, a)
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(arr + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    draw_title(d, t)
    emph(d, t, S(5, 0.55), E(6) + 0.3, "4H BIAS", "BULLISH", TEAL)
    emph(d, t, S(15, 0.2), E(15) + 0.4, "4H BULLISH + 15M SHIFTS UP", "IT'S A BUY", TEAL)
    if S(16) - 0.2 <= t < S(20) - 0.2:
        aa = 1 - pr(t, S(20) - 0.45, 0.25)
        items = [("1", "GET YOUR BIAS", "FROM THE 4H", S(17, 0.1)),
                 ("2", "WAIT FOR PRICE", "TO HIT A 4H ZONE", S(18, 0.1)),
                 ("3", "DROP TO THE 15M", "WAIT FOR THE SHIFT", S(19, 0.1))]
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
        s = "COMMENT \"BIAS\" FOR PART 2"; fp = XB(46)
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
