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
A = [(20,22.5,19.5,22),(22,25,21.5,24.5),(24.5,25,22.8,23.5),(23.5,27.5,23,27),(27,30.5,26.5,30),
     (30,33.5,29.5,33),(33,35,32,34.5),(34.5,35,31.5,32),(32,32.5,29.5,30),(30,30.5,28,29.5),
     (29.5,31.5,29,31),(31,33.5,30.5,33)]
HLI = 9          # higher low candle
ENTRY, SL = 33, 26.5
NC = len(A)
X0, X1, XR = 60, 740, 1010
STEP = (X1 - X0) / NC; BW = STEP * 0.58
def cx(i): return X0 + STEP * (i + 0.5)
def py(p):
    lo, hi = 17, 40
    return 1060 - (p - lo) / (hi - lo) * (1060 - 470)

def candle_times():
    T = {}
    for i in range(0, 7): T[i] = lerp(S(6, 0.0), S(6, 0.4), i / 6)
    for i in range(7, NC): T[i] = lerp(S(6, 0.42), S(6, 0.62), (i - 7) / (NC - 8))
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
    for i in range(NC):
        p = pr(t, T[i], 0.22)
        if p <= 0: continue
        o, h, l, c = A[i]; e = ease(p)
        c2 = lerp(o, c, e); h2 = lerp(o, h, e) if h > o else o; l2 = lerp(o, l, e)
        draw_candle(d, i, o, max(h2, o, c2), min(l2, o, c2), c2, a)
    # risk box (drawn first so lines sit on top)
    ye, ys = py(ENTRY), py(SL)
    q = pr(t, S(8, 0.0), 0.4)
    if q > 0:
        xb0 = cx(NC - 1) + BW / 2 + 14
        d.rectangle([xb0, ye, lerp(xb0, XR, ease(q)), ys], fill=C((90, 18, 26), a * q))
        label(d, (xb0 + XR) / 2, (ye + ys) / 2 - 52, "RISK", C(WHITE, a * pr(t, S(8, 0.2), 0.3)), 38)
        label(d, (xb0 + XR) / 2, (ye + ys) / 2 + 4, "10 PIPS", C(ORANGE, a * pr(t, S(8, 0.7), 0.3)), 46, BLACK(46))
    # entry line
    q = pr(t, S(6, 0.68), 0.45)
    if q > 0:
        x0 = cx(NC - 1); xe = lerp(x0, XR, ease(q))
        dashed(d, x0, xe, ye, C(TEAL, a))
        label(d, (cx(NC - 1) + 40 + XR) / 2, ye - 50, "ENTRY", C(TEAL, a * pr(t, S(6, 0.8), 0.3)), 34)
    # higher low circle
    q = pr(t, S(7, 0.25), 0.3)
    if q > 0:
        circle(d, cx(HLI), py(A[HLI][2]) + 4, 28, C(ORANGE, a * q))
        label(d, cx(HLI) - 130, py(A[HLI][2]) - 14, "HIGHER LOW", C(WHITE, a * q), 30)
    # stop loss line
    q = pr(t, S(7, 0.5), 0.45)
    if q > 0:
        x0 = cx(HLI) - 40; xe = lerp(x0, XR, ease(q))
        dashed(d, x0, xe, ys, C(RED, a))
        label(d, (cx(NC - 1) + 40 + XR) / 2, ys + 14, "STOP LOSS", C(RED, a * pr(t, S(7, 0.6), 0.3)), 34)
    # callout: not where it feels comfortable
    ca = a * pr(t, S(7, 0.72), 0.3) * (1 - pr(t, S(8, 0.0), 0.3))
    if ca > 0:
        callout(d, 800, 960, 700, py(SL) + 8, ["BELOW STRUCTURE,", "NOT YOUR FEELINGS"], ca)

# ---------------- scenes (non-chart) ----------------
def big(d, x, y, s, col, size):
    f = BLACK(size); w = d.textlength(s, font=f); d.text((x - w / 2, y), s, font=f, fill=col)

def scene_hook(d, t):
    a = pr(t, 0.1, 0.3) * (1 - pr(t, S(2, 0.3), 0.35))
    if a <= 0: return
    label(d, W / 2, 470, "ACCOUNT BALANCE", C(DGREY, a), 36)
    p = ease(pr(t, S(0, 0.55), E(0) - S(0, 0.55)))
    bal = int(round(lerp(100, 50, p)))
    col = tuple(int(lerp(w, r, p)) for w, r in zip(WHITE, RED))
    big(d, W / 2, 530, f"${bal}", C(col, a), 230)
    # bar
    q = pr(t, 0.2, 0.4)
    d.rounded_rectangle([170, 830, 910, 880], radius=25, outline=C(GREY, a * q), width=3)
    xw = lerp(170, 910, bal / 100)
    if q > 0: d.rounded_rectangle([176, 836, max(200, xw - 6), 874], radius=19, fill=C(col, a * q))
    q = pr(t, S(1, 0.5), 0.3)
    if q > 0:
        label(d, W / 2, 940, "THE PROBLEM:", C(WHITE, a * q), 40)
        label(d, W / 2, 995, "YOUR LOT SIZE", C(ORANGE, a * q), 64, BLACK(64))

def scene_rule(d, t):
    q = pr(t, S(3, 0.05), 0.3) * (1 - pr(t, S(3, 0.5), 0.25))
    if q > 0:
        label(d, W / 2, 560, "PRO TRADERS LIVE BY", C(DGREY, q), 44)
        big(d, W / 2, 630, "ONE RULE", C(WHITE, q), 120)
    a = pr(t, S(3, 0.55), 0.3) * (1 - pr(t, E(5) - 0.05, 0.3))
    if a <= 0: return
    big(d, W / 2, 430, "1%", C(TEAL, a), 300)
    label(d, W / 2, 790, "RISK PER TRADE", C(WHITE, a), 48)
    q = pr(t, S(4, 0.1), 0.3) * a
    if q > 0:
        f = BLACK(84); s1, s2 = "$100 × 1% = ", "$1"
        w = d.textlength(s1 + s2, font=f); x = (W - w) / 2
        d.text((x, 900), s1, font=f, fill=C(WHITE, q)); d.text((x + d.textlength(s1, font=f), 900), s2, font=f, fill=C(ORANGE, q * pr(t, S(4, 0.45), 0.3)))
    q = pr(t, S(5, 0.45), 0.3) * a
    if q > 0: label(d, W / 2, 1035, "TINY ON PURPOSE", C(DGREY, q), 34)

def scene_lot(d, t):
    a = pr(t, S(9, 0.15), 0.3) * (1 - pr(t, E(11) + 0.05, 0.3))
    if a <= 0: return
    rows = [("$1 RISK", WHITE, S(9, 0.25)), ("÷ 10 PIPS", ORANGE, S(9, 0.5)), ("= $0.10 / PIP", TEAL, S(9, 0.8))]
    for k, (s, col, ts) in enumerate(rows):
        q = pr(t, ts, 0.3) * a
        if q > 0: big(d, W / 2, 440 + k * 125 + (1 - ease(q)) * 20, s, C(col, q), 96)
    q = pr(t, S(10, 0.25), 0.3) * a
    if q > 0:
        y = 860
        d.rounded_rectangle([150, y, 930, y + 100], radius=50, outline=C(DGREY, q), width=3)
        label(d, W / 2, y + 28, "MICRO LOT (0.01) = $0.10 / PIP", C(WHITE, q), 38)

LOSS10 = [100 * 0.9 ** k for k in range(6)]
LOSS1 = [100 * 0.99 ** k for k in range(6)]
def scene_surv(d, t):
    a = pr(t, S(12, 0.1), 0.3) * (1 - pr(t, S(16) - 0.45, 0.3))
    if a <= 0: return
    # five losses
    label(d, W / 2, 420, "5 LOSSES IN A ROW", C(WHITE, a * pr(t, S(12, 0.5), 0.3)), 40)
    for k in range(5):
        q = pr(t, lerp(S(12, 0.6), E(12) - 0.1, k / 4), 0.2) * a
        if q <= 0: continue
        x = W / 2 + (k - 2) * 110; y = 515
        d.line([(x - 26, y - 26), (x + 26, y + 26)], fill=C(RED, q), width=10)
        d.line([(x - 26, y + 26), (x + 26, y - 26)], fill=C(RED, q), width=10)
    for row, (name, vals, col, ts, te, loss) in enumerate([
            ("RISK 10%", LOSS10, RED, S(13, 0.1), E(13) - 0.3, "-41%"),
            ("RISK 1%", LOSS1, TEAL, S(14, 0.1), E(14) - 0.3, "-4.9%")]):
        q = pr(t, ts - 0.15, 0.3) * a
        if q <= 0: continue
        y = 640 + row * 220
        d.text((110, y), name, font=XB(46), fill=C(col, q))
        p = clamp((t - ts) / (te - ts)); k = p * 5
        i0 = int(min(4, k)); v = lerp(vals[i0], vals[i0 + 1], ease(k - i0)) if p < 1 else vals[5]
        bx0, bx1, by = 110, 790, y + 72
        d.rounded_rectangle([bx0, by, bx1, by + 56], radius=28, outline=C(GREY, q), width=3)
        d.rounded_rectangle([bx0 + 6, by + 6, max(bx0 + 40, lerp(bx0 + 6, bx1 - 6, v / 100)), by + 50], radius=22, fill=C(col, q))
        s = f"${v:.0f}"; f = BLACK(58)
        d.text((XR - d.textlength(s, font=f), by - 4), s, font=f, fill=C(WHITE, q))
        lq = pr(t, te, 0.3) * a
        if lq > 0:
            f = BLACK(46); d.text((XR - d.textlength(loss, font=f), y), loss, font=f, fill=C(col, lq))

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
SEC = [("RISK MANAGEMENT", 0, S(3) - 0.2), ("THE 1% RULE", S(3) - 0.2, S(6) - 0.15),
       ("YOUR STOP LOSS", S(6) - 0.15, S(9) - 0.15), ("LOT SIZE", S(9) - 0.15, S(12) - 0.15),
       ("WHY IT MATTERS", S(12) - 0.15, S(16) - 0.15), ("HOW TO TRADE IT", S(16) - 0.15, S(19) - 0.15),
       ("FOLLOW FOR MORE", S(19) - 0.15, TOTAL + 1)]

def draw_title(d, t):
    for name, s, e in SEC:
        if s - 0.01 <= t < e:
            a = min(pr(t, s, 0.25), clamp((e - t) / 0.2))
            label(d, W / 2, 300, name, C(WHITE, a), 60, XB(60))

def emph(d, t, s, e, small, big_, col):
    a = min(pr(t, s, 0.25), clamp((e - t) / 0.25))
    if a <= 0: return
    label(d, W / 2, 1092, small, C(WHITE, a), 34, XB(34))
    label(d, W / 2, 1134, big_, C(col, a), 66, BLACK(66))

# ---------------- frame ----------------
def frame(t):
    chart = Image.new("RGB", (W, H), (0, 0, 0)); d = ImageDraw.Draw(chart)
    # glowing layer
    if t < S(3): scene_hook(d, t)
    elif t < S(6) - 0.1: scene_rule(d, t)
    elif t < S(9) + 0.2:
        a = 1 - pr(t, E(8) + 0.05, 0.3)
        if a > 0: draw_chart(d, t, a)
    elif t < S(12): scene_lot(d, t)
    elif t < S(16): scene_surv(d, t)
    # glow
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(arr + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    # overlays
    draw_title(d, t)
    emph(d, t, S(11, 0.35), E(11) + 0.2, "$1 RISK ÷ 10 PIPS", "0.01 LOTS", ORANGE)
    emph(d, t, S(15, 0.45), E(15) + 0.2, "BIG RISK ENDS ACCOUNTS", "RISK 1%. SURVIVE.", TEAL)
    # how-to list
    if S(16) - 0.2 <= t < S(19) - 0.2:
        aa = 1 - pr(t, S(19) - 0.45, 0.25)
        items = [("1", "RISK 1% MAX", "PER TRADE", S(16, 0.6)),
                 ("2", "STOP FIRST,", "AT A REAL LEVEL", S(17, 0.0)),
                 ("3", "THEN LOT SIZE", "NEVER BACKWARDS", S(18, 0.1))]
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
        s = "COMMENT \"RISK\" FOR PART 2"; fp = XB(46)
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
