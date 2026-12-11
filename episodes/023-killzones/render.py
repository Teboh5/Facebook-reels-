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
# One trading day in New York time: Asian chop (0-8), London killzone 2-5 AM (9-14: sweep of the
# Asian low, then the first big move), pause (15-17), New York killzone 7-10 AM (18-23: biggest
# move), lunch dead zone (24-29: flat chop).
A = [(25.5,26.5,24.8,26),(26,26.8,25.2,25.4),(25.4,25.9,24.3,24.6),(24.6,25.8,24.2,25.5),(25.5,26.9,25.1,26.4),
     (26.4,26.7,25.3,25.6),(25.6,26.1,24.4,24.9),(24.9,25.9,24.5,25.7),(25.7,26.4,25.0,25.3),
     (25.3,25.6,21.8,24.9),(24.9,27.8,24.6,27.5),(27.5,30.2,27.1,29.8),(29.8,30.4,28.6,29.0),(29.0,32.6,28.8,32.2),(32.2,33.6,31.6,33.2),
     (33.2,33.6,31.8,32.1),(32.1,33.0,31.5,32.7),(32.7,33.2,31.9,32.3),
     (32.3,32.6,30.4,31.0),(31.0,34.8,30.8,34.5),(34.5,38.2,34.1,37.8),(37.8,38.4,36.2,36.8),(36.8,41.5,36.5,41.0),(41.0,43.6,40.4,43.1),
     (43.1,43.5,41.8,42.2),(42.2,43.2,41.7,42.9),(42.9,43.4,42.0,42.3),(42.3,43.0,41.6,42.7),(42.7,43.3,41.9,42.1),(42.1,42.9,41.5,42.6)]
NC = len(A)
AH, AL = 26.9, 24.2  # Asian high / low
X0, X1 = 70, 1010
STEP = (X1 - X0) / NC; BW = STEP * 0.58
def cx(i): return X0 + STEP * (i + 0.5)
def xl(i): return X0 + STEP * i  # left edge of candle slot i
BOX_T, BOX_B = 400, 1045
def py(p):
    lo, hi = 20, 45
    return 1030 - (p - lo) / (hi - lo) * (1030 - 520)

def candle_times():
    T = {}
    for i in range(0, 9): T[i] = lerp(S(4, 0.05), E(4) - 0.3, i / 8)
    T[9] = S(7, 0.35)
    for i in range(10, 15): T[i] = lerp(S(8, 0.3), E(8) - 0.2, (i - 10) / 4)
    for i in range(15, 18): T[i] = lerp(S(9, 0.0), S(9, 0.35), (i - 15) / 2)
    for i in range(18, 21): T[i] = lerp(S(10, 0.1), E(10) - 0.1, (i - 18) / 2)
    for i in range(21, 24): T[i] = lerp(S(11, 0.1), S(11, 0.55), (i - 21) / 2)
    for i in range(24, 30): T[i] = lerp(S(12, 0.55), E(12) + 0.4, (i - 24) / 5)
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

def zone(d, i0, i1, q, a, fill, edge, name, sub, ncol, full):
    """vertical session box over candle slots i0..i1 (inclusive), grows downward"""
    xa, xb = xl(i0), xl(i1 + 1)
    yb = lerp(BOX_T, BOX_B, ease(q))
    d.rectangle([xa, BOX_T, xb, yb], fill=C(fill, a * q))
    d.line([(xa, BOX_T), (xa, yb)], fill=C(edge, a * q), width=3)
    d.line([(xb, BOX_T), (xb, yb)], fill=C(edge, a * q), width=3)
    la = a * clamp((q - 0.3) / 0.5)
    label(d, (xa + xb) / 2, BOX_T + 10, name, C(ncol, la), 28)
    if sub: label(d, (xa + xb) / 2, BOX_T + 46, sub, C(DGREY, la), 26, BOLD(26))

def draw_chart(d, t, alpha=1.0, full=False, bd=None):
    T = candle_times()
    if full: t = 1e9
    a = alpha
    # session boxes (behind candles, on the unglowed background layer)
    dd = d; d = bd or d
    zone(d, 9, 14, pr(t, S(6, 0.25), 0.5), a, (30, 21, 5), (130, 88, 16), "LONDON", "2-5 AM", ORANGE, full)
    zone(d, 18, 23, pr(t, S(9, 0.45), 0.5), a, (30, 21, 5), (130, 88, 16), "NEW YORK", "7-10 AM", ORANGE, full)
    zone(d, 24, 29, pr(t, S(12, 0.3), 0.5), a, (20, 20, 20), (70, 70, 70), "DEAD", "ZONE", DGREY, full)
    d = dd
    # time axis
    qa = a * pr(t, S(3, 0.4), 0.4)
    if qa > 0:
        for i, s in ((0, "8 PM"), (9, "2 AM"), (15, "5 AM"), (18, "7 AM"), (24, "10 AM")):
            label(d, xl(i), 1052, s, C(DGREY, qa), 22, BOLD(22))
            d.line([(xl(i), 1040), (xl(i), 1048)], fill=C(DGREY, qa), width=2)
        d.line([(X0, 1040), (X1, 1040)], fill=C((60, 60, 60), qa), width=2)
    for i in range(NC):
        p = pr(t, T[i], 0.22)
        if p <= 0: continue
        o, h, l, c = A[i]; e = ease(p)
        c2 = lerp(o, c, e); h2 = lerp(o, h, e) if h > o else o; l2 = lerp(o, l, e)
        draw_candle(d, i, o, max(h2, o, c2), min(l2, o, c2), c2, a)
    # --- annotations ---
    # Asian range levels
    q = pr(t, S(4, 0.55), 0.5)
    if q > 0:
        xe = lerp(xl(0), xl(9) + STEP * 0.9, ease(q))
        dashed(d, xl(0), xe, py(AH), C(ORANGE, a))
        dashed(d, xl(0), xe, py(AL), C(ORANGE, a))
        la = a * pr(t, S(4, 0.7), 0.3) * (1 if full else 1 - pr(t, S(6, 0.2), 0.3))
        label(d, cx(4), py(AH) - 48, "ASIAN RANGE", C(WHITE, la), 30)
    if not full:
        q = a * pr(t, S(5, 0.1), 0.3) * (1 - pr(t, S(6, 0.1), 0.3))
        if q > 0:
            callout(d, cx(4), 640, cx(4), py(AH) - 60, ["SMALL CANDLES,", "NO DIRECTION"], q)
    # London sweep of the Asian low
    q = pr(t, S(7, 0.6), 0.3)
    if q > 0:
        circle(d, cx(9), py(A[9][2]) + 4, 26, C(ORANGE, a * q))
        label(d, cx(9) - 92, py(A[9][2]) - 12, "SWEEP", C(WHITE, a * q), 28)
    if not full:
        q = a * pr(t, S(8, 0.55), 0.3) * (1 - pr(t, S(9, 0.3), 0.3))
        if q > 0:
            callout(d, cx(6), 560, cx(12) - 14, py(31), ["FIRST BIG", "MOVE"], q)
        q = a * pr(t, S(10, 0.5), 0.3) * (1 - pr(t, S(12, 0.1), 0.3))
        if q > 0:
            callout(d, cx(14), 560, cx(20) - 16, py(37), ["BIGGEST MOVE", "OF THE DAY"], q)
        q = a * pr(t, S(13, 0.1), 0.3) * (1 - pr(t, S(14, 0.1), 0.3))
        if q > 0:
            callout(d, cx(25.8), 880, cx(26.3), py(41.5) + 14, ["CHOP +", "FAKE BREAKOUTS"], q)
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
SEC = [("KILLZONES", 0, S(3) - 0.2), ("THE TRADING DAY", S(3) - 0.2, S(6) - 0.15),
       ("LONDON KILLZONE", S(6) - 0.15, S(9) - 0.15), ("NEW YORK KILLZONE", S(9) - 0.15, S(12) - 0.15),
       ("THE DEAD ZONE", S(12) - 0.15, S(15) - 0.15), ("HOW TO TRADE IT", S(15) - 0.15, S(18) - 0.15),
       ("FOLLOW FOR MORE", S(18) - 0.15, TOTAL + 1)]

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
    bg = Image.new("RGB", (W, H), (0, 0, 0)); bd = ImageDraw.Draw(bg)
    if t < S(2) + 0.4:  # hook: full day preview
        a = pr(t, 0, 0.3) * (1 - pr(t, S(2), 0.35))
        if a > 0: draw_chart(d, t, a, full=True, bd=bd)
    else:
        a = 1.0
        if t >= S(15) - 0.2: a = 1 - 0.92 * pr(t, S(15) - 0.2, 0.4)
        if t >= S(18) - 0.2: a = 0.08 * (1 - pr(t, S(18) - 0.2, 0.3))
        if a > 0: draw_chart(d, t, a, bd=bd)
    # glow
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(np.maximum(arr, np.asarray(bg, np.float32)) + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    # overlays
    draw_title(d, t)
    emph(d, t, S(14, 0.3), E(14) + 0.25, "OUTSIDE A KILLZONE?", "NO TRADE", RED)
    # how-to list
    if S(15) - 0.2 <= t < S(18) - 0.2:
        aa = 1 - pr(t, S(18) - 0.45, 0.25)
        items = [("1", "MARK BOTH", "KILLZONES (NY TIME)", S(15, 0.45)),
                 ("2", "ONLY TRADE", "INSIDE THEM", S(16, 0.1)),
                 ("3", "KILLZONE OVER?", "WALK AWAY", S(17, 0.35))]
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
        s = "COMMENT \"KILLZONE\" FOR PART 2"; fp = XB(46)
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
