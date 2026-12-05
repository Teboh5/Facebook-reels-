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
# order block -> impulse -> high -> pullback makes a small low (inducement) -> bounce (retail buys)
# -> inducement swept -> drop into the real order block -> reaction -> new high
A = [(24,24.6,22.4,23),(23,23.4,21.5,22),
     (22,26,21.8,25.6),(25.6,29.5,25.3,29),(29,33,28.7,32.5),(32.5,36.8,32.2,36.2),
     (36.2,37.5,35,35.6),(35.6,36,33,33.4),(33.4,33.8,31.4,32),
     (32,34.2,31.8,33.8),(33.8,34.6,33,34.2),
     (34.2,34.4,31.8,32.2),(32.2,32.5,29.3,29.8),(29.8,30.2,26.5,27),(27,27.4,23.6,24.2),
     (24.2,26.8,22.6,26.4),
     (26.4,30.5,26,30),(30,34,29.6,33.6),(33.6,37.8,33.2,37.4),(37.4,41,37,40.6),(40.6,43.5,40.2,43)]
OBI, HII, IDI, SWI, RXI = 1, 6, 8, 12, 15
OB_LO, OB_HI = 21.5, 23.4
IDM = 31.4
HIGH = 37.5
NC = len(A)
X0, X1 = 70, 1010
STEP = (X1 - X0) / NC; BW = STEP * 0.58
def cx(i): return X0 + STEP * (i + 0.5)
def py(p):
    lo, hi = 19, 46
    return 1060 - (p - lo) / (hi - lo) * (1060 - 420)

def candle_times():
    T = {}
    T[0] = S(3, 0.1); T[1] = S(3, 0.2)
    for i in range(2, 6): T[i] = lerp(S(3, 0.4), E(3) - 0.15, (i - 2) / 3)
    for i in range(6, 9): T[i] = lerp(S(5, 0.25), E(5) - 0.1, (i - 6) / 2)
    T[9] = S(7, 0.15); T[10] = S(7, 0.35)
    T[11] = S(11, 0.05); T[12] = S(11, 0.3)
    T[13] = S(12, 0.2); T[14] = S(12, 0.55)
    T[15] = S(13, 0.45)
    for i in range(16, 21): T[i] = lerp(S(14, 0.1), S(14, 0.6), (i - 16) / 4)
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

def draw_ob(d, t, a, full):
    """translucent order-block zone (drawn before candles)"""
    q = 1 if full else pr(t, S(4, 0.55), 0.5)
    if q <= 0: return
    xa = cx(OBI) - BW / 2 - 8
    xb = lerp(xa + 60, X1 - 6, ease(q))
    glow = 1 + 0.8 * pr(t, S(13, 0.0), 0.3) * (1 - pr(t, S(14, 0.6), 0.5)) if not full else 1
    d.rectangle([xa, py(OB_HI), xb, py(OB_LO)], fill=C(TEAL, 0.16 * a * glow))
    d.rectangle([xa, py(OB_HI), xb, py(OB_LO)], outline=C(TEAL, 0.55 * a * q), width=2)
    la = a * (1 if full else pr(t, S(4, 0.7), 0.3))
    if la > 0: label(d, cx(9), py(OB_LO) + 10, "ORDER BLOCK", C(TEAL, la), 30)

def draw_chart(d, t, alpha=1.0, full=False):
    T = candle_times()
    if full: t = 1e9
    a = alpha
    draw_ob(d, t, a, full)
    # inducement level
    t_idm = S(6, 0.45)
    q = 1 if full else pr(t, t_idm, 0.5)
    fade_idm = 1 if full else 1 - pr(t, S(13, 0.1), 0.4)
    if q > 0 and fade_idm > 0:
        x0 = cx(IDI) - 20
        dashed(d, x0, lerp(x0, X1 - 6, ease(q)), py(IDM), C(ORANGE, a * fade_idm))
        swept = 0 if full else pr(t, S(11, 0.55), 0.3)
        la = a * fade_idm * (1 if full else pr(t, t_idm + 0.3, 0.3))
        if full: label(d, cx(9.2), py(IDM) + 12, "INDUCEMENT", C(ORANGE, la), 26)
        else: label(d, cx(17), py(IDM) - 46, "INDUCEMENT", C(ORANGE, la), 32)
    # candles
    for i in range(NC):
        p = pr(t, T[i], 0.25)
        if p <= 0: continue
        o, h, l, c = A[i]; e = ease(p)
        c2 = lerp(o, c, e); h2 = lerp(o, h, e) if h > o else o; l2 = lerp(o, l, e)
        draw_candle(d, i, o, max(h2, o, c2), min(l2, o, c2), c2, a)
    if full: return
    # order block candle circle
    q = pr(t, S(4, 0.35), 0.3) * (1 - pr(t, S(6), 0.4))
    if q > 0: circle(d, cx(OBI), py(22.4), 34, C(ORANGE, a * q))
    # the high
    q = pr(t, T[HII] + 0.2, 0.3) * (1 - pr(t, S(9), 0.4))
    if q > 0:
        circle(d, cx(HII), py(HIGH), 26, C(ORANGE, a * q))
        label(d, cx(HII), py(HIGH) - 84, "HIGH", C(WHITE, a * q), 28)
    # the small low
    q = pr(t, S(6, 0.2), 0.3) * (1 - pr(t, S(11, 0.3), 0.3))
    if q > 0:
        circle(d, cx(IDI), py(IDM), 26, C(ORANGE, a * q))
    ca = a * pr(t, S(7, 0.55), 0.3) * (1 - pr(t, S(8, 0.9), 0.3))
    if ca > 0:
        callout(d, cx(14), py(27.6), cx(IDI) + 22, py(IDM) + 18, ["LOOKS LIKE", "PERFECT SUPPORT"], ca)
    # retail buys + their stops
    q = pr(t, S(9, 0.1), 0.3) * (1 - pr(t, S(11, 0.4), 0.25))
    if q > 0:
        label(d, cx(10), py(36.3), "RETAIL BUYS", C(WHITE, a * q), 30)
    q = pr(t, S(9, 0.6), 0.3)
    if q > 0:
        hit = pr(t, S(11, 0.5), 0.25)
        qq = a * q * (1 - pr(t, S(12, 0.3), 0.4))
        if qq > 0:
            col = C(ORANGE if hit == 0 else RED, qq)
            yy = py(30.5)
            for k in range(5):
                xx = lerp(cx(8) - 10, cx(10.6), k / 4)
                d.line([(xx - 8, yy - 8), (xx + 8, yy + 8)], fill=col, width=4)
                d.line([(xx - 8, yy + 8), (xx + 8, yy - 8)], fill=col, width=4)
            st = "STOPS" if hit < 1 else "STOPPED"; f30 = XB(30)
            label(d, cx(9.3), yy + 16, st, col, 28)
    # the sweep
    q = pr(t, S(11, 0.55), 0.3) * (1 - pr(t, S(13, 0.1), 0.4))
    if q > 0:
        circle(d, cx(SWI), py(IDM), 30, C(ORANGE, a * q))
        label(d, cx(SWI) + 10, py(IDM) - 100, "SWEPT", C(WHITE, a * q), 30)
    # the real entry
    q = pr(t, T[RXI] + 0.2, 0.3) * (1 - pr(t, S(16), 0.35))
    if q > 0:
        circle(d, cx(RXI), py(22.9), 32, C(ORANGE, a * q))
        label(d, cx(18.6), py(25.4), "REAL ENTRY", C(WHITE, a * q), 30)
    ca = a * pr(t, S(14, 0.65), 0.3) * (1 - pr(t, S(15, 0.55), 0.3))
    if ca > 0:
        callout(d, cx(12.5), 450, cx(20) - 26, py(43.2), ["SKIPPED THE BAIT,", "CAUGHT THE MOVE"], ca)
    # old high broken
    q = pr(t, S(14, 0.45), 0.4) * (1 - pr(t, S(16), 0.35))
    if q > 0:
        x0 = cx(HII) - 20
        dashed(d, x0, lerp(x0, cx(19) + 20, ease(q)), py(HIGH), C(DGREY, a * q * 0.8), w=3)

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
SEC = [("INDUCEMENT", 0, S(3) - 0.2), ("THE SETUP", S(3) - 0.2, S(6) - 0.15),
       ("THE FAKE LEVEL", S(6) - 0.15, S(9) - 0.15), ("THE TRAP", S(9) - 0.15, S(13) - 0.15),
       ("THE REAL ENTRY", S(13) - 0.15, S(16) - 0.15),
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
    # chart layer
    if t < S(2) + 0.4:  # hook: full chart preview
        a = pr(t, 0, 0.3) * (1 - pr(t, S(2), 0.35))
        if a > 0: draw_chart(d, t, a, full=True)
    else:
        a = pr(t, S(2) + 0.4, 0.3)
        if t >= S(16) - 0.2: a = 1 - 0.9 * pr(t, S(16) - 0.2, 0.4)
        if t >= S(19) - 0.2: a = 0.1 * (1 - pr(t, S(19) - 0.2, 0.3))
        if a > 0: draw_chart(d, t, a)
    # glow
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(arr + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    # overlays
    draw_title(d, t)
    emph(d, t, S(1, 0.55), E(1) + 0.3, "THAT LEVEL WAS A TRAP", "INDUCEMENT", ORANGE)
    emph(d, t, S(8, 0.1), E(8) + 0.2, "A FAKE LEVEL", "THAT'S INDUCEMENT", ORANGE)
    emph(d, t, S(10, 0.2), E(10) + 0.2, "YOUR STOP LOSS", "IS THEIR FUEL", RED)
    emph(d, t, S(15, 0.05), E(15) + 0.2, "FIRST OBVIOUS LEVEL?", "IT'S BAIT", RED)
    # how-to list
    if S(16) - 0.2 <= t < S(19) - 0.2:
        aa = 1 - pr(t, S(19) - 0.45, 0.25)
        items = [("1", "MARK THE ORDER BLOCK", "THAT STARTED THE MOVE", S(16, 0.45)),
                 ("2", "SPOT THE INDUCEMENT", "FIRST LOW ABOVE IT", S(17, 0.0)),
                 ("3", "WAIT FOR THE SWEEP", "THEN ENTER AT THE ZONE", S(18, 0.0))]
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
        s = "COMMENT \"TRAP\" FOR PART 2"; fp = XB(46)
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
