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

# ---------------- chart data (gold sell, 1:3) ----------------
A = [(44,45,42,42.5),(42.5,43,39.5,40),(40,40.5,37,37.5),(37.5,38,34.5,35),
     (35,36.5,34.5,36),(36,37.6,35.5,37.3),(37.3,38,36.5,36.8),(36.8,37,34.8,35),
     (35,36,33,33.5),(33.5,34,30,30.5),(30.5,32,29.5,31.5),(31.5,32,27,27.5),(27.5,28,24,24.5),(24.5,25,22.6,23.2)]
LHI, ENI = 6, 7
ENTRY, SL, TP = 35, 39, 23
NC = len(A)
X0, X1, XR = 60, 1010, 1010
STEP = (X1 - X0) / NC; BW = STEP * 0.58
def cx(i): return X0 + STEP * (i + 0.5)
def py(p):
    lo, hi = 20, 46
    return 1060 - (p - lo) / (hi - lo) * (1060 - 430)
BX0 = cx(ENI) + BW / 2 + 12   # risk/reward boxes start right of the entry candle
RX = XR - 16                  # right edge of the label column inside the boxes

def candle_times():
    T = {}
    for i in range(0, ENI + 1): T[i] = lerp(S(6, 0.0), S(6, 0.85), i / ENI)
    for i in range(ENI + 1, NC): T[i] = lerp(S(10, 0.0), S(10, 0.75), (i - ENI - 1) / (NC - ENI - 2))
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

def draw_chart(d, t, a=1.0):
    T = candle_times()
    ye, ys, yt = py(ENTRY), py(SL), py(TP)
    label(d, 150, 405, "XAUUSD", C(GREY, a * pr(t, S(6, 0.6), 0.3)), 28)
    # risk box
    q = pr(t, S(8, 0.0), 0.4)
    if q > 0:
        d.rectangle([BX0, ys, lerp(BX0, XR, ease(q)), ye], fill=C((90, 18, 26), a * q))
        f = XB(38); s1, s2 = "RISK ", "$10"
        w = d.textlength(s1 + s2, font=f); x = RX - w; y = (ys + ye) / 2 - 22
        d.text((x, y), s1, font=f, fill=C(WHITE, a * pr(t, S(8, 0.15), 0.3)))
        d.text((x + d.textlength(s1, font=f), y), s2, font=f, fill=C(ORANGE, a * pr(t, S(8, 0.65), 0.3)))
    # reward box grows down from entry
    q = pr(t, S(9, 0.0), 0.9)
    if q > 0:
        yb = lerp(ye, yt, ease(q))
        d.rectangle([BX0, ye + 2, XR, yb], fill=C((10, 70, 58), a))
        f = XB(38); s1, s2 = "REWARD ", "$30"
        w = d.textlength(s1 + s2, font=f); x = RX - w; y = ye + 22
        d.text((x, y), s1, font=f, fill=C(WHITE, a * pr(t, S(9, 0.45), 0.3)))
        d.text((x + d.textlength(s1, font=f), y), s2, font=f, fill=C(ORANGE, a * pr(t, S(9, 0.85), 0.3)))
    # take profit line
    q = pr(t, S(9, 0.55), 0.4)
    if q > 0:
        dashed(d, BX0, lerp(BX0, XR, ease(q)), yt, C(TEAL, a))
        label(d, BX0 - 140, yt - 20, "TAKE PROFIT", C(TEAL, a * pr(t, S(9, 0.65), 0.3)), 32)
    # entry line
    q = pr(t, S(6, 0.88), 0.4)
    if q > 0:
        dashed(d, cx(ENI) - BW / 2, lerp(cx(ENI), XR, ease(q)), ye, C(WHITE, a * 0.8), w=3)
    ca = a * pr(t, S(6, 0.92), 0.3) * (1 - pr(t, S(8, 0.0), 0.3))
    if ca > 0:
        callout(d, 300, 860, cx(ENI) - 10, ye + 14, ["SELL ENTRY", "ON THE REJECTION"], ca)
    # stop loss line + lower high
    q = pr(t, S(7, 0.15), 0.4)
    if q > 0:
        dashed(d, cx(LHI) - 40, lerp(cx(LHI) - 40, XR, ease(q)), ys, C(RED, a))
        label(d, XR - 110, ys - 50, "STOP LOSS", C(RED, a * pr(t, S(7, 0.25), 0.3)), 34)
    q = pr(t, S(7, 0.6), 0.3)
    if q > 0:
        yh = py(A[LHI][1])
        circle(d, cx(LHI), yh - 2, 26, C(ORANGE, a * q))
        label(d, cx(LHI) - 20, yh - 92, "LOWER HIGH", C(WHITE, a * q), 30)
    # candles on top of the boxes
    for i in range(NC):
        p = pr(t, T[i], 0.22)
        if p <= 0: continue
        o, h, l, c = A[i]; e = ease(p)
        c2 = lerp(o, c, e); h2 = lerp(o, h, e) if h > o else o; l2 = lerp(o, l, e)
        draw_candle(d, i, o, max(h2, o, c2), min(l2, o, c2), c2, a)
    q = pr(t, S(10, 0.8), 0.3)
    if q > 0:
        circle(d, cx(NC - 1), py(A[-1][2]) + 2, 30, C(ORANGE, a * q))

# ---------------- scenes (non-chart) ----------------
def big(d, x, y, s, col, size):
    f = BLACK(size); w = d.textlength(s, font=f); d.text((x - w / 2, y), s, font=f, fill=col)

SPK = [0, 6, 3, 9, 5, -8, -2, -14, -9, -24, -18, -34]
def scene_hook(d, t):
    a = pr(t, 0.1, 0.3) * (1 - pr(t, S(2, 0.3), 0.35))
    if a <= 0: return
    label(d, W / 2, 430, "WIN RATE", C(DGREY, a), 36)
    p = ease(pr(t, 0.3, S(0, 0.45) - 0.3))
    big(d, W / 2, 470, f"{int(round(lerp(0, 70, p)))}%", C(TEAL, a), 200)
    q = pr(t, S(0, 0.6), 0.3) * a
    if q > 0:
        label(d, W / 2, 720, "ACCOUNT", C(DGREY, q), 36)
        x0, x1, y0 = 200, 880, 840
        k = clamp((t - S(0, 0.6)) / (E(0) - S(0, 0.6))) * (len(SPK) - 1)
        pts = [(lerp(x0, x1, j / (len(SPK) - 1)), y0 - SPK[j] * 4.5) for j in range(len(SPK))]
        n = int(k); seg = pts[:n + 1]
        if n < len(SPK) - 1:
            f = k - n; seg.append((lerp(pts[n][0], pts[n + 1][0], f), lerp(pts[n][1], pts[n + 1][1], f)))
        if len(seg) > 1: d.line(seg, fill=C(RED, q), width=7, joint="curve")
        ex, ey = seg[-1]; d.ellipse([ex - 9, ey - 9, ex + 9, ey + 9], fill=C(RED, q))
    q = pr(t, S(1, 0.5), 0.3) * a
    if q > 0:
        label(d, W / 2, 1000, "THE PROBLEM:", C(WHITE, q), 40)
        big(d, W / 2, 1050, "YOUR RISK TO REWARD", C(ORANGE, q), 64)

def scene_wr(d, t):
    a = pr(t, S(3, 0.0), 0.3) * (1 - pr(t, S(6) - 0.4, 0.3))
    if a <= 0: return
    label(d, W / 2, 430, "THE HIGH WIN RATE TRADER", C(WHITE, a), 42)
    q = pr(t, S(4, 0.2), 0.3) * a
    if q > 0:
        f = BLACK(64); s1, s2, s3 = "RISK $30 ", "TO MAKE ", "$10"
        w = d.textlength(s1 + s2 + s3, font=f); x = (W - w) / 2; y = 500
        d.text((x, y), s1, font=f, fill=C(RED, q)); x += d.textlength(s1, font=f)
        d.text((x, y), s2, font=f, fill=C(WHITE, q)); x += d.textlength(s2, font=f)
        d.text((x, y), s3, font=f, fill=C(TEAL, a * pr(t, S(4, 0.75), 0.3)))
    base, unit = 780, 7.0
    q = pr(t, S(3, 0.3), 0.3) * a
    if q > 0: d.line([(170, base), (910, base)], fill=C(GREY, q), width=3)
    for k in range(3):
        q = pr(t, S(3, 0.35 + 0.18 * k), 0.3) * a
        if q <= 0: continue
        x = 280 + k * 160; hgt = 10 * unit * ease(q / max(a, 1e-6))
        d.rectangle([x - 50, base - hgt, x + 50, base - 2], fill=C(TEAL, q))
        label(d, x, base - 10 * unit - 52, "+$10", C(TEAL, q), 36)
    q = pr(t, S(5, 0.05), 0.4) * a
    if q > 0:
        x = 800; hgt = 30 * unit * ease(q / max(a, 1e-6))
        d.rectangle([x - 50, base + 2, x + 50, base + hgt], fill=C(RED, q))
        label(d, x, base + 30 * unit + 12, "-$30", C(RED, q), 36)
    q = pr(t, S(5, 0.45), 0.3) * a
    if q > 0:
        label(d, 440, 830, "TOTAL:", C(DGREY, q), 40)
        big(d, 440, 880, "$0", C(WHITE, q), 96)

def scene_math(d, t):
    a = pr(t, S(11, 0.0), 0.3) * (1 - pr(t, S(17) - 0.45, 0.3))
    if a <= 0: return
    label(d, W / 2, 420, "10 TRADES EACH", C(WHITE, a * pr(t, S(11, 0.5), 0.3)), 42)
    q = pr(t, S(12, 0.0), 0.3) * a
    if q > 0: d.line([(W / 2, 500), (W / 2, 980)], fill=C((60, 60, 60), q), width=3)
    cols = [(290, "TRADER 1", "RISK $30 / MAKE $10", 7, S(12, 0.0), S(12, 0.25), E(12) - 0.1,
             "-$20", RED, S(13, 0.25), "70% WIN RATE"),
            (790, "TRADER 2", "RISK $10 / MAKE $30", 4, S(14, 0.0), S(14, 0.25), E(14) - 0.1,
             "+$60", TEAL, S(15, 0.1), "40% WIN RATE")]
    for xc, name, sub, wins, ts, d0, d1, res, rc, tr, wr in cols:
        q = pr(t, ts, 0.3) * a
        if q <= 0: continue
        label(d, xc, 500, name, C(WHITE, q), 50)
        label(d, xc, 566, sub, C(DGREY, q), 28, BOLD(28))
        for k in range(10):
            qq = pr(t, lerp(d0, d1, k / 9), 0.15) * a
            if qq <= 0: continue
            x = xc + (k % 5 - 2) * 78; y = 650 + (k // 5) * 80
            if k < wins: d.ellipse([x - 24, y - 24, x + 24, y + 24], fill=C(TEAL, qq))
            else:
                d.line([(x - 20, y - 20), (x + 20, y + 20)], fill=C(RED, qq), width=8)
                d.line([(x - 20, y + 20), (x + 20, y - 20)], fill=C(RED, qq), width=8)
        q = pr(t, tr, 0.3) * a
        if q > 0:
            big(d, xc, 790, res, C(rc, q), 120)
            label(d, xc, 945, wr, C(DGREY, q), 32)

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
SEC = [("RISK TO REWARD", 0, S(3) - 0.2), ("THE WIN RATE TRAP", S(3) - 0.2, S(6) - 0.15),
       ("THE 1:3 SETUP", S(6) - 0.15, S(11) - 0.15), ("THE MATH", S(11) - 0.15, S(17) - 0.15),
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
    if t < S(3):
        scene_hook(d, t)
    elif t < S(6):
        scene_wr(d, t)
    elif t < S(11):
        a = pr(t, S(6) - 0.1, 0.3) * (1 - pr(t, S(11) - 0.4, 0.3))
        if a > 0: draw_chart(d, t, a)
    elif t < S(17):
        scene_math(d, t)
    # glow
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(arr + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    # overlays
    draw_title(d, t)
    emph(d, t, S(5, 0.6), E(5) + 0.3, "3 WINS, 1 LOSS", "BACK TO ZERO", RED)
    emph(d, t, S(9, 0.6), E(10) + 0.2, "RISK : REWARD", "1 : 3", ORANGE)
    emph(d, t, S(16, 0.1), E(16) + 0.4, "LOWER WIN RATE, MORE MONEY", "1:3 WINS", TEAL)
    # how-to list
    if S(17) - 0.2 <= t < S(20) - 0.2:
        aa = 1 - pr(t, S(20) - 0.45, 0.25)
        items = [("1", "STOP AT A", "REAL LEVEL", S(17, 0.45)),
                 ("2", "TARGET 3X", "YOUR RISK", S(18, 0.45)),
                 ("3", "NO CLEAN 1:3?", "SKIP IT", S(19, 0.1))]
        for k, (n, l1, l2, ts) in enumerate(items):
            a = pr(t, ts, 0.25) * aa
            if a <= 0: continue
            y = 500 + k * 230 + (1 - ease(a)) * 30
            d.ellipse([110, y, 200, y + 90], outline=C(TEAL, a), width=5)
            fw = d.textbbox((0, 0), n, font=BLACK(54))
            d.text((155 - (fw[2] - fw[0]) / 2 - fw[0], y + 45 - (fw[3] - fw[1]) / 2 - fw[1]), n, font=BLACK(54), fill=C(TEAL, a))
            d.text((240, y + (0 if l2 else 18)), l1, font=XB(56), fill=C(WHITE, a))
            if l2: d.text((240, y + 66), l2, font=XB(56), fill=C(RED if k == 2 else TEAL if k == 1 else DGREY, a))
    if t >= S(20) - 0.2:
        b = pr(t, S(20), 0.35)
        f = BLACK(140); s1, s2 = "RICARDO ", "FX"
        w = d.textlength(s1 + s2, font=f); x = (W - w) / 2; y = 600 + (1 - ease(b)) * 30
        d.text((x, y), s1, font=f, fill=C(WHITE, b)); d.text((x + d.textlength(s1, font=f), y), s2, font=f, fill=C(ORANGE, b))
        c = pr(t, S(20, 0.45), 0.3)
        s = "COMMENT \"REWARD\" FOR PART 2"; fp = XB(46)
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
