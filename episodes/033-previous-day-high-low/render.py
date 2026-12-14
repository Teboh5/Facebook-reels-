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
# 1H candles: yesterday (0-8) sells off to the day's low then rallies to the day's high;
# today (9-20): London drifts lower, sweeps the PDL, closes back above, New York rallies into the PDH.
A = [(38,39,35,35.5),(35.5,36,31,31.5),(31.5,33,30,30.5),(30.5,31.5,28,31),(31,35,30.5,34.5),
     (34.5,39,34,38.5),(38.5,42,38,40),(40,40.5,36.5,37),(37,37.5,34.5,35),
     (35,36.5,34,36),(36,36.2,33,33.5),(33.5,34,31,31.5),(31.5,33,31,32.5),(32.5,32.8,28.7,29),
     (29,29.5,25,29.4),
     (29.4,32.5,29,32),(32,35,31.5,34.5),(34.5,35.5,33.5,34),(34,38,33.8,37.5),(37.5,40.5,37,40),(40,42.4,39.5,41)]
SWI = 14
NC = len(A)
X0, X1 = 70, 1010
STEP = (X1 - X0) / NC; BW = STEP * 0.58
def cx(i): return X0 + STEP * (i + 0.5)
def mk_py(mirror):
    lo, hi = 17, 47
    def py(p):
        if mirror: p = 64 - p
        return 1060 - (p - lo) / (hi - lo) * (1060 - 420)
    return py

PDH, PDL = 42.0, 28.0
XDIV = (cx(8) + cx(9)) / 2
XNY = (cx(14) + cx(15)) / 2

def candle_times():
    T = {}
    for i in range(0, 4): T[i] = lerp(S(3, 0.1), E(3) - 0.5, i / 3)
    for i in range(4, 7): T[i] = lerp(S(4, 0.1), E(4) - 0.3, (i - 4) / 2)
    for i in range(7, 9): T[i] = lerp(S(5, 0.0), S(5, 0.25), (i - 7))
    for i in range(9, 14): T[i] = lerp(S(10, 0.15), E(10) - 0.2, (i - 9) / 4)
    T[SWI] = S(11, 0.1)
    for i in range(15, 18): T[i] = lerp(S(14, 0.25), E(14) - 0.1, (i - 15) / 2)
    for i in range(18, 21): T[i] = lerp(S(15, 0.15), S(15, 0.75), (i - 18) / 2)
    return T

def sweep_state(t, t0, dur):
    o, h, l, c = A[SWI]
    p = clamp((t - t0) / dur)
    if p < 0.5: cur = lerp(o, l, ease(p / 0.5)); lo = cur
    else: cur = lerp(l, c, ease((p - 0.5) / 0.5)); lo = l
    return o, max(h if p > 0.6 else o, cur), min(lo, o), cur

def draw_candle(d, py, i, o, h, l, c, a):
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

def draw_chart(d, t, alpha=1.0, full=False):
    py = mk_py(False)
    T = candle_times()
    if full: t = 1e9
    a = alpha
    yh, yl = py(PDH), py(PDL)
    # yesterday's range box (behind the candles)
    q = pr(t, S(5, 0.05), 0.4)
    if q > 0:
        d.rectangle([X0 + 4, yh, XDIV - 6, yl], fill=C((40, 40, 40), a * q))
    # liquidity zones beyond each level
    q = pr(t, S(9, 0.25), 0.4)
    if q > 0:
        za = a * q * (1 if full else 1 - pr(t, S(18) - 0.3, 0.3))
        d.rectangle([cx(6), py(43.6), X1, yh], fill=C((48, 30, 4), za))
        d.rectangle([cx(3), yl, X1, py(26.4)], fill=C((48, 30, 4), za))
    # day divider + session labels
    q = pr(t, S(5, 0.05), 0.4)
    if q > 0:
        vdashed(d, XDIV, 440, 1035, C(GREY, a * q))
        label(d, (X0 + XDIV) / 2, 1000, "YESTERDAY", C(DGREY, a * q), 28)
    q = pr(t, S(10, 0.0), 0.4)
    if q > 0:
        label(d, (XDIV + XNY) / 2, 1000, "LONDON", C(DGREY, a * q), 28)
    q = pr(t, S(15, 0.0), 0.4)
    if q > 0:
        vdashed(d, XNY, 950, 1035, C(GREY, a * q))
        label(d, (XNY + X1) / 2, 1000, "NEW YORK", C(DGREY, a * q), 28)
    for i in range(NC):
        if i == SWI: continue
        p = pr(t, T[i], 0.22)
        if p <= 0: continue
        o, h, l, c = A[i]; e = ease(p)
        c2 = lerp(o, c, e); h2 = lerp(o, h, e) if h > o else o; l2 = lerp(o, l, e)
        draw_candle(d, py, i, o, max(h2, o, c2), min(l2, o, c2), c2, a)
    sw_t0 = T[SWI]; sw_dur = E(12) - sw_t0 - 0.3
    if t >= sw_t0:
        o, h, l, c = sweep_state(t, sw_t0, sw_dur)
        draw_candle(d, py, SWI, o, h, l, c, a)
    # previous day low / high markers
    q = pr(t, T[3] + 0.25, 0.25)
    if q > 0:
        circle(d, cx(3), yl, 26, C(ORANGE, a * q * (1 if full else 1 - pr(t, S(9), 0.3))))
        label(d, cx(3), yl + 40, "PREV DAY LOW (PDL)", C(WHITE, a * q), 30)
    q = pr(t, T[6] + 0.25, 0.25)
    if q > 0:
        circle(d, cx(6), yh, 26, C(ORANGE, a * q * (1 if full else 1 - pr(t, S(9), 0.3))))
        label(d, cx(6), yh - 86, "PREV DAY HIGH (PDH)", C(WHITE, a * q), 30)
    q = pr(t, S(5, 0.3), 0.5)
    if q > 0: dashed(d, cx(3), lerp(cx(3), X1, ease(q)), yl, C(ORANGE, a))
    q = pr(t, S(5, 0.5), 0.5)
    if q > 0: dashed(d, cx(6), lerp(cx(6), X1, ease(q)), yh, C(ORANGE, a))
    if not full:
        # buy stops above the PDH
        q = a * pr(t, S(7, 0.2), 0.3) * (1 - pr(t, S(15, 0.55), 0.3))
        if q > 0:
            label(d, cx(12.5), yh - 104, "BUY STOPS", C(ORANGE, q), 32)
            for ci in range(9, 17): xmark(d, cx(ci), yh - 32, C(ORANGE, q))
        # sell stops below the PDL
        q = a * pr(t, S(8, 0.2), 0.3) * (1 - pr(t, S(11, 0.45), 0.3))
        if q > 0:
            label(d, cx(10), yl + 62, "SELL STOPS", C(ORANGE, q), 32)
            for ci in range(7, 13): xmark(d, cx(ci), yl + 32, C(ORANGE, q))
        # liquidity tags
        q = a * pr(t, S(9, 0.35), 0.3) * (1 - pr(t, S(10, 0.1), 0.3))
        if q > 0:
            label(d, cx(17.5), yh - 104, "LIQUIDITY", C(WHITE, q), 32)
            label(d, cx(16), yl + 62, "LIQUIDITY", C(WHITE, q), 32)
    # the sweep
    q = pr(t, S(11, 0.5), 0.3)
    if q > 0:
        yw = py(25)
        circle(d, cx(SWI), yw, 28, C(ORANGE, a * q))
        label(d, cx(SWI), yw + 38, "SWEEP", C(WHITE, a * q), 30)
        if not full:
            ca = a * pr(t, S(12, 0.3), 0.3) * (1 - pr(t, S(13, 0.35), 0.25))
            if ca > 0:
                callout(d, cx(18), yl - 210, cx(SWI) + 14, py(A[SWI][3]) - 10,
                        ["CLOSED BACK", "ABOVE THE LOW"], ca)
    # where does it go? arrow to the PDH
    if not full:
        q = a * pr(t, S(13, 0.55), 0.3) * (1 - pr(t, S(15, 0.2), 0.3))
        if q > 0:
            col = C(DGREY, q)
            x0, y0, x1, y1 = cx(15.5), py(31), cx(19.5), yh + 18
            n = 12
            for k in range(n):
                if k % 2: continue
                d.line([(lerp(x0, x1, k / n), lerp(y0, y1, k / n)), (lerp(x0, x1, (k + 1) / n), lerp(y0, y1, (k + 1) / n))], fill=col, width=4)
            vx, vy = x1 - x0, y1 - y0; m = (vx * vx + vy * vy) ** 0.5; ux, uy = vx / m, vy / m
            d.polygon([(x1 + ux * 10, y1 + uy * 10), (x1 - ux * 12 - uy * 11, y1 - uy * 12 + ux * 11), (x1 - ux * 12 + uy * 11, y1 - uy * 12 - ux * 11)], fill=col)
            label(d, cx(14.2), py(36.5), "NEXT TARGET", C(WHITE, q), 28)
    # target hit
    q = pr(t, S(15, 0.85), 0.3)
    if q > 0:
        circle(d, cx(20), yh, 28, C(ORANGE, a * q))
        if not full:
            label(d, cx(18.6), yh - 86, "TARGET HIT", C(WHITE, a * q * (1 - pr(t, S(18) - 0.3, 0.3))), 30)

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
SEC = [("PREV DAY HIGH & LOW", 0, S(3) - 0.2), ("YESTERDAY'S RANGE", S(3) - 0.2, S(6) - 0.15),
       ("WHERE THE STOPS ARE", S(6) - 0.15, S(10) - 0.15), ("THE LONDON SWEEP", S(10) - 0.15, S(14) - 0.15),
       ("THE TARGET", S(14) - 0.15, S(18) - 0.15), ("HOW TO TRADE IT", S(18) - 0.15, S(21) - 0.15),
       ("FOLLOW FOR MORE", S(21) - 0.15, TOTAL + 1)]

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
        if t >= S(18) - 0.2: a = 1 - 0.85 * pr(t, S(18) - 0.2, 0.4)
        if t >= S(21) - 0.2: a = 0.15 * (1 - pr(t, S(21) - 0.2, 0.3))
        if a > 0: draw_chart(d, t, a)
    # glow
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(arr + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    # overlays
    draw_title(d, t)
    emph(d, t, S(16, 0.15), E(16) + 0.1, "SWEEP THE PDL + CLOSE BACK ABOVE", "IT'S A BUY", TEAL)
    emph(d, t, S(17, 0.05), E(17) + 0.3, "YOUR TARGET?", "YESTERDAY'S HIGH", ORANGE)
    # how-to list
    if S(18) - 0.2 <= t < S(21) - 0.2:
        aa = 1 - pr(t, S(21) - 0.45, 0.25)
        items = [("1", "MARK PDH + PDL", "BEFORE THE OPEN", S(18, 0.45)),
                 ("2", "WAIT FOR A SWEEP", "+ CLOSE BACK INSIDE", S(19, 0.0)),
                 ("3", "TARGET THE OTHER SIDE", "SL BEYOND THE WICK", S(20, 0.0))]
        for k, (n, l1, l2, ts) in enumerate(items):
            a = pr(t, ts, 0.25) * aa
            if a <= 0: continue
            y = 500 + k * 230 + (1 - ease(a)) * 30
            d.ellipse([110, y, 200, y + 90], outline=C(TEAL, a), width=5)
            fw = d.textbbox((0, 0), n, font=BLACK(54))
            d.text((155 - (fw[2] - fw[0]) / 2 - fw[0], y + 45 - (fw[3] - fw[1]) / 2 - fw[1]), n, font=BLACK(54), fill=C(TEAL, a))
            d.text((240, y + (0 if l2 else 18)), l1, font=XB(56), fill=C(WHITE, a))
            if l2: d.text((240, y + 66), l2, font=XB(56), fill=C(TEAL if k == 2 else DGREY, a))
    if t >= S(21) - 0.2:
        b = pr(t, S(21), 0.35)
        f = BLACK(140); s1, s2 = "RICARDO ", "FX"
        w = d.textlength(s1 + s2, font=f); x = (W - w) / 2; y = 600 + (1 - ease(b)) * 30
        d.text((x, y), s1, font=f, fill=C(WHITE, b)); d.text((x + d.textlength(s1, font=f), y), s2, font=f, fill=C(ORANGE, b))
        c = pr(t, S(21, 0.45), 0.3)
        s = "COMMENT \"LEVELS\" FOR PART 2"; fp = XB(46)
        tw = d.textlength(s, font=fp)
        d.rounded_rectangle([W / 2 - tw / 2 - 36, 830, W / 2 + tw / 2 + 36, 920], radius=45, outline=C(TEAL, c), width=4)
        d.text((W / 2 - tw / 2, 850), s, font=fp, fill=C(TEAL, c))
        label(d, W / 2, 980, "Educational content. Not financial advice.", C(GREY, c), 30, MED(30))
    draw_caption(d, t)
    # watermark
    if t < S(21) - 0.2:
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
