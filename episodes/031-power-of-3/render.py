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
# 15M candles: accumulation range (0-6), manipulation below the range (7-9), distribution rally (10-17)
A = [(31,32.5,30.5,32),(32,33,31.2,31.5),(31.5,32.2,30.2,30.8),(30.8,32.6,30.4,32.3),
     (32.3,33,31.4,31.7),(31.7,32,30,30.6),(30.6,31.8,30.3,31.4),
     (31.4,31.6,28.6,29),(29,29.3,25.5,26.4),(26.4,31.8,26,31.5),
     (31.5,34,31.1,33.7),(33.7,36.5,33.3,36),(36,36.6,34.8,35.2),(35.2,39,35,38.6),
     (38.6,41.5,38,41),(41,41.8,39.8,40.3),(40.3,44,40,43.6),(43.6,45.5,42.8,45)]
NC = len(A)
X0, X1 = 70, 1010
STEP = (X1 - X0) / NC; BW = STEP * 0.58
def cx(i): return X0 + STEP * (i + 0.5)
LO, HI = 21, 47
def py(p): return 1060 - (p - LO) / (HI - LO) * (1060 - 420)
RH, RL = 33.0, 30.0
ZA = (X0 + 2, cx(6) + STEP / 2 - 3)
ZM = (cx(6) + STEP / 2 + 3, cx(9) + STEP / 2 - 3)
ZD = (cx(9) + STEP / 2 + 3, X1)
ZT, ZB = 440, 990

def candle_times():
    T = {}
    for i in range(0, 4): T[i] = lerp(S(3, 0.25), E(3) - 0.3, i / 3)
    for i in range(4, 7): T[i] = lerp(S(4, 0.1), S(4, 0.7), (i - 4) / 2)
    T[7] = S(6, 0.55); T[8] = S(6, 0.78)
    T[9] = S(9, 0.4)
    for i in range(10, 18): T[i] = lerp(S(11, 0.05), E(11) - 0.15, (i - 10) / 7)
    return T
DUR = {9: 0.7}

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

def label(d, x, y, s, col, size=32, f=None):
    f = f or XB(size)
    w = d.textlength(s, font=f)
    d.text((x - w / 2, y), s, font=f, fill=col)

def circle(d, x, y, r, col, w=5):
    d.ellipse([x - r, y - r, x + r, y + r], outline=col, width=w)

def xmark(d, x, y, col):
    d.line([(x - 8, y - 8), (x + 8, y + 8)], fill=col, width=4)
    d.line([(x - 8, y + 8), (x + 8, y - 8)], fill=col, width=4)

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

def zone(d, z, tint, letter, word, lcol, q, a, ly=452):
    d.rectangle([z[0], ZT, z[1], ZB], fill=C(tint, a * q))
    label(d, (z[0] + z[1]) / 2, ly, letter, C(lcol, a * q), 64, BLACK(64))
    label(d, (z[0] + z[1]) / 2, 1008, word, C(lcol, a * q), 26, XB(26))

def draw_chart(d, t, alpha=1.0, full=False):
    T = candle_times()
    if full: t = 1e9
    a = alpha
    # phase zones (behind candles)
    q = pr(t, S(3, 0.05), 0.4)
    if q > 0: zone(d, ZA, (15, 15, 15), "A", "ACCUMULATION", DGREY, q, a)
    q = pr(t, S(6, 0.05), 0.4)
    if q > 0: zone(d, ZM, (26, 6, 9), "M", "MANIPULATION", RED, q, a)
    q = pr(t, S(10, 0.05), 0.4)
    if q > 0: zone(d, ZD, (4, 22, 18), "D", "DISTRIBUTION", TEAL, q, a)
    # range levels
    q = pr(t, S(3, 0.7), 0.5)
    if q > 0:
        dashed(d, X0 + 10, lerp(X0 + 10, X1, ease(q)), py(RH), C(ORANGE, a))
        dashed(d, X0 + 10, lerp(X0 + 10, X1, ease(q)), py(RL), C(ORANGE, a))
    if not full:
        q = a * pr(t, S(4, 0.3), 0.3) * (1 - pr(t, S(5, 0.3), 0.3))
        if q > 0: label(d, cx(3), py(RH) - 62, "ASIAN RANGE", C(WHITE, q), 30)
        # stops below the range
        q = a * pr(t, S(5, 0.6), 0.3) * (1 - pr(t, S(7, 0.6), 0.3))
        if q > 0:
            for ci in range(0, 7): xmark(d, cx(ci), py(RL) + 30, C(ORANGE, q))
            label(d, cx(3), py(RL) + 54, "SELL STOPS", C(ORANGE, q), 30)
    for i in range(NC):
        p = pr(t, T[i], DUR.get(i, 0.22))
        if p <= 0: continue
        o, h, l, c = A[i]
        if i == 9 and p < 1:  # dips to its low first, then snaps back up
            if p < 0.25: c2 = lerp(o, l, ease(p / 0.25)); l2 = c2; h2 = o
            else: c2 = lerp(l, c, ease((p - 0.25) / 0.75)); l2 = l; h2 = max(o, c2)
            draw_candle(d, i, o, h2, l2, c2, a); continue
        e = ease(p)
        c2 = lerp(o, c, e); h2 = lerp(o, h, e) if h > o else o; l2 = lerp(o, l, e)
        draw_candle(d, i, o, max(h2, o, c2), min(l2, o, c2), c2, a)
    # stops hit at the manipulation low
    q = pr(t, S(7, 0.6), 0.3)
    if q > 0:
        circle(d, cx(8), py(25.5), 28, C(ORANGE, a * q))
        if not full:
            q2 = a * q * (1 - pr(t, S(9), 0.3))
            if q2 > 0: label(d, cx(11.2), py(25.5) - 16, "STOPS HIT", C(WHITE, q2), 28)
    if not full:
        q = a * pr(t, S(8, 0.75), 0.25) * (1 - pr(t, S(10), 0.3))
        if q > 0: label(d, cx(8), py(RH) - 62, "IT'S A TRAP", C(RED, q), 30)
        # closed back inside
        q = a * pr(t, S(9, 0.75), 0.3) * (1 - pr(t, S(11), 0.3))
        if q > 0:
            callout(d, cx(13.5), 880, cx(9) + 16, py(31.5) + 8, ["CLOSED BACK", "INSIDE THE RANGE"], q)
        # real move
        q = a * pr(t, E(11) - 0.1, 0.3) * (1 - pr(t, S(13), 0.3))
        if q > 0: label(d, cx(11.6), py(41.5), "REAL MOVE", C(WHITE, q), 30)
        # trapped sellers = fuel
        q = a * pr(t, S(12, 0.35), 0.3) * (1 - pr(t, S(13, 0.1), 0.3))
        if q > 0:
            callout(d, cx(3.2), 600, cx(8) - 8, py(26.6), ["TRAPPED SELLERS", "= FUEL"], q)

# big daily candle built by A, M, D
DCX = 400
def dpy(p): return 1000 - (p - 24) / (47 - 24) * (1000 - 470)
def draw_daily(d, t, a):
    o, h, l, c = 31.4, 45.5, 25.5, 45
    p = pr(t, S(14, 0.35), 2.2)
    if p <= 0: return
    if p < 0.35: c2 = lerp(o, l, ease(p / 0.35)); l2 = c2
    else: c2 = lerp(l, c, ease((p - 0.35) / 0.65)); l2 = l
    h2 = h if p >= 0.98 else max(o, c2)
    col = C(TEAL if c2 >= o else RED, a)
    d.line([(DCX, dpy(h2)), (DCX, dpy(l2))], fill=col, width=8)
    y1, y2 = sorted([dpy(o), dpy(c2)])
    if y2 - y1 < 6: y2 = y1 + 6
    d.rectangle([DCX - 70, y1, DCX + 70, y2], fill=col)
    q = pr(t, S(14, 0.1), 0.3)
    label(d, DCX, 1060, "1 DAILY CANDLE", C(WHITE, a * q), 34)
    LX = 640
    for s, y, txt, col2 in [(S(15, 0.05), dpy(o), "OPEN  (A)", DGREY), (S(15, 0.3), dpy(l), "FAKE MOVE  (M)", RED),
                            (S(15, 0.7), dpy(c), "REAL MOVE  (D)", TEAL)]:
        q = a * pr(t, s, 0.25)
        if q <= 0: continue
        dashed(d, DCX + 90, LX - 20, y, C(GREY, q), w=3)
        d.text((LX, y - 20), txt, font=XB(34), fill=C(col2, q))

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
SEC = [("POWER OF 3", 0, S(3) - 0.2), ("ACCUMULATION", S(3) - 0.2, S(6) - 0.15),
       ("MANIPULATION", S(6) - 0.15, S(10) - 0.15), ("DISTRIBUTION", S(10) - 0.15, S(14) - 0.15),
       ("THE DAILY CANDLE", S(14) - 0.15, S(16) - 0.15), ("HOW TO TRADE IT", S(16) - 0.15, S(19) - 0.15),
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
    # chart layer
    if t < S(2) + 0.4:  # hook: full chart preview
        a = pr(t, 0, 0.3) * (1 - pr(t, S(2), 0.35))
        if a > 0: draw_chart(d, t, a, full=True)
    elif t >= S(3) - 0.3:
        a = pr(t, S(3) - 0.3, 0.3)
        if t >= S(14) - 0.2: a = 1 - 0.88 * pr(t, S(14) - 0.2, 0.4)
        if t >= S(19) - 0.2: a = 0.12 * (1 - pr(t, S(19) - 0.2, 0.3))
        if a > 0: draw_chart(d, t, a)
    if S(14) <= t < S(16) + 0.3:
        draw_daily(d, t, 1 - pr(t, S(16) - 0.2, 0.4))
    # glow
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(arr + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    # overlays
    draw_title(d, t)
    emph(d, t, S(13, 0.1), E(13) + 0.25, "FAKE MOVE DOWN + CLOSE BACK INSIDE", "IT'S A BUY", TEAL)
    # how-to list
    if S(16) - 0.2 <= t < S(19) - 0.2:
        aa = 1 - pr(t, S(19) - 0.45, 0.25)
        items = [("1", "MARK THE", "ASIAN RANGE", S(16, 0.6)),
                 ("2", "WAIT FOR THE FAKE-OUT", "+ CLOSE BACK INSIDE", S(17, 0.0)),
                 ("3", "TARGET THE OTHER SIDE", "SL BEYOND THE WICK", S(18, 0.0))]
        for k, (n, l1, l2, ts) in enumerate(items):
            a = pr(t, ts, 0.25) * aa
            if a <= 0: continue
            y = 500 + k * 230 + (1 - ease(a)) * 30
            d.ellipse([110, y, 200, y + 90], outline=C(TEAL, a), width=5)
            fw = d.textbbox((0, 0), n, font=BLACK(54))
            d.text((155 - (fw[2] - fw[0]) / 2 - fw[0], y + 45 - (fw[3] - fw[1]) / 2 - fw[1]), n, font=BLACK(54), fill=C(TEAL, a))
            d.text((240, y + (0 if l2 else 18)), l1, font=XB(56), fill=C(WHITE, a))
            if l2: d.text((240, y + 66), l2, font=XB(56), fill=C(TEAL if k == 2 else DGREY, a))
    if t >= S(19) - 0.2:
        b = pr(t, S(19), 0.35)
        f = BLACK(140); s1, s2 = "RICARDO ", "FX"
        w = d.textlength(s1 + s2, font=f); x = (W - w) / 2; y = 600 + (1 - ease(b)) * 30
        d.text((x, y), s1, font=f, fill=C(WHITE, b)); d.text((x + d.textlength(s1, font=f), y), s2, font=f, fill=C(ORANGE, b))
        c = pr(t, S(19, 0.45), 0.3)
        s = "COMMENT \"AMD\" FOR PART 2"; fp = XB(46)
        tw = d.textlength(s, font=fp)
        d.rounded_rectangle([W / 2 - tw / 2 - 36, 830, W / 2 + tw / 2 + 36, 920], radius=45, outline=C(TEAL, c), width=4)
        d.text((W / 2 - tw / 2, 850), s, font=fp, fill=C(TEAL, c))
        label(d, W / 2, 980, "Educational content. Not financial advice.", C(GREY, c), 30, MED(30))
    draw_caption(d, t)
    # watermark
    if t < S(19) - 0.2:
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
