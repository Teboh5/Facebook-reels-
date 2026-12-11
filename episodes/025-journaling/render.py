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
# Equity curve that goes nowhere: three big drops are the same repeated mistake.
EQ = [50, 55, 52, 58, 61, 51, 56, 60, 57, 64, 53, 58, 62, 59, 63, 52, 55, 51]
BAD = [5, 10, 15]
EX0, EX1 = 110, 970
def ex(i): return EX0 + i * (EX1 - EX0) / (len(EQ) - 1)
def ey(v): return 1000 - (v - 45) / 25 * 520
# mini chart for the screenshot row
MINI = [(3, 4, 2.5, 3.8), (3.8, 4.2, 3, 3.2), (3.2, 3.5, 1.2, 1.5), (1.5, 3.8, 1.4, 3.6), (3.6, 5, 3.4, 4.8), (4.8, 6, 4.5, 5.8)]
TRADES = "WLWWLLWLWWLWLWWLLWWL"   # 20 trades, 9 losses
LATE = [i for i, ch in enumerate(TRADES) if ch == "L"][2:]   # the 7 losses after 11 AM

def draw_candle(d, x, bw, py, o, h, l, c, a):
    col = C(TEAL if c >= o else RED, a)
    d.line([(x, py(h)), (x, py(l))], fill=col, width=3)
    y1, y2 = sorted([py(o), py(c)])
    if y2 - y1 < 3: y2 = y1 + 3
    d.rectangle([x - bw / 2, y1, x + bw / 2, y2], fill=col)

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
    # arrow from block edge to target
    sx, sy = tx, (ty - 12 if ay < ty else ty + len(lines) * 30 + 6)
    vx, vy = ax - sx, ay - sy; n = (vx * vx + vy * vy) ** 0.5
    ex, ey = sx + vx * 0.85, sy + vy * 0.85
    d.line([(sx + vx * 0.12, sy + vy * 0.12), (ex, ey)], fill=col, width=4)
    ux, uy = vx / n, vy / n
    d.polygon([(ex + ux * 18, ey + uy * 18), (ex - uy * 10, ey + ux * 10), (ex + uy * 10, ey - ux * 10)], fill=col)

def draw_equity(d, t, a, full=False):
    t0, t1 = S(3, 0.05), E(5) - 0.4
    n = len(EQ) - 1
    p = n if full else clamp((t - t0) / (t1 - t0)) * n
    if not full:
        q = pr(t, S(5, 0.05), 0.5)
        if q > 0:
            yb = ey(50)
            dashed(d, EX0, lerp(EX0, EX1, ease(q)), yb, C(GREY, a), 3, 12, 10)
            label(d, 190, yb + 14, "START", C(DGREY, a * q), 26, BOLD(26))
    for k in range(int(np.ceil(p))):
        f = min(1.0, p - k)
        x0, y0, x1, y1 = ex(k), ey(EQ[k]), ex(k + 1), ey(EQ[k + 1])
        col = C(TEAL if EQ[k + 1] >= EQ[k] else RED, a)
        d.line([(x0, y0), (lerp(x0, x1, f), lerp(y0, y1, f))], fill=col, width=7)
    if not full and 0 < p < n:
        k = int(p); f = p - k
        hx = lerp(ex(k), ex(k + 1), f); hy = lerp(ey(EQ[k]), ey(EQ[min(k + 1, n)]), f)
        d.ellipse([hx - 9, hy - 9, hx + 9, hy + 9], fill=C(WHITE, a))
    if full: return
    for j, bi in enumerate(BAD):
        q = pr(t, S(6, 0.22 + 0.14 * j), 0.25)
        if q > 0: circle(d, ex(bi), ey(EQ[bi]), 30, C(ORANGE, a * q))
    ca = a * pr(t, S(6, 0.55), 0.3)
    if ca > 0:
        callout(d, ex(BAD[1]), 960, ex(BAD[1]), ey(EQ[BAD[1]]) + 34, ["SAME MISTAKE.", "EVERY TIME."], ca)

def draw_card(d, t, a):
    d.rounded_rectangle([90, 430, 990, 1062], radius=28, outline=C(DGREY, a * 0.8), width=3)
    d.text((130, 452), "TRADE #14", font=XB(36), fill=C(WHITE, a))
    tw = d.textlength("TUESDAY", font=BOLD(26))
    d.text((950 - tw, 460), "TUESDAY", font=BOLD(26), fill=C(DGREY, a))
    d.line([(110, 512), (970, 512)], fill=C(GREY, a), width=2)
    rows = [("PAIR / SETUP", S(8, 0.05)), ("TIME", S(9, 0.05)), ("ENTRY / SL / TP", S(10, 0.05)),
            ("FEELING", S(11, 0.05)), ("SCREENSHOT", S(12, 0.1))]
    fv = XB(40)
    for k, (name, ts) in enumerate(rows):
        q = pr(t, ts, 0.3)
        if q <= 0: continue
        y0 = 530 + k * 104; qa = a * q; dx = (1 - ease(q)) * 30
        d.text((130 + dx, y0), name, font=BOLD(24), fill=C(DGREY, qa))
        yv = y0 + 32
        if k == 0: d.text((130 + dx, yv), "EURUSD \u00b7 SWEEP + FVG", font=fv, fill=C(WHITE, qa))
        elif k == 1: d.text((130 + dx, yv), "11:42 AM NEW YORK", font=fv, fill=C(WHITE, qa))
        elif k == 2:
            x = 130 + dx
            for s, col in (("1.0850", WHITE), (" / ", GREY), ("1.0835", RED), (" / ", GREY), ("1.0895", TEAL)):
                d.text((x, yv), s, font=fv, fill=C(col, qa)); x += d.textlength(s, font=fv)
        elif k == 3:
            hb = pr(t, S(11, 0.42), 0.25)
            x = 130 + dx; fc = XB(36)
            for j, s in enumerate(("CALM", "BORED", "ANGRY")):
                w = d.textlength(s, font=fc)
                if j == 1 and hb > 0:
                    d.rounded_rectangle([x - 16, yv - 4, x + w + 16, yv + 50], radius=26, outline=C(ORANGE, qa * hb), width=4)
                col = ORANGE if (j == 1 and hb > 0) else GREY
                d.text((x, yv + 2), s, font=fc, fill=C(col, qa * (1 if j != 1 else 1))); x += w + 60
        else:
            d.text((130 + dx, yv), "BEFORE + AFTER", font=fv, fill=C(WHITE, qa))
            bx0, by0, bx1, by1 = 640, 936, 920, 1044
            d.rectangle([bx0, by0, bx1, by1], outline=C(GREY, qa), width=2)
            mpy = lambda p: by1 - 12 - (p - 1) / 5 * (by1 - by0 - 24)
            for m, (o, h, l, c) in enumerate(MINI):
                draw_candle(d, bx0 + 30 + m * 44, 22, mpy, o, h, l, c, qa)
        if k != 4:
            cq = pr(t, ts + 0.25, 0.25) * a
            if cq > 0:
                d.line([(918, y0 + 50), (932, y0 + 64), (958, y0 + 34)], fill=C(TEAL, cq), width=6)

BASE = 1018; PXB = 50
BARS = [(250, 1, "LONDON"), (540, 1, "NY OPEN"), (830, 7, "AFTER 11 AM")]
def draw_pattern(d, t, a):
    # 20 trades grid
    T0, T1 = S(13, 0.1), E(13) - 0.3
    dim = 1 - 0.55 * pr(t, S(14, 0.0), 0.4)
    hl = pr(t, S(14, 0.62), 0.3)
    for i, ch in enumerate(TRADES):
        q = pr(t, lerp(T0, T1, i / 19), 0.2)
        if q <= 0: continue
        r, cidx = divmod(i, 10)
        x = 540 + (cidx - 4.5) * 82; y = 455 + r * 76
        col = TEAL if ch == "W" else RED
        late = i in LATE
        aa = a * q * (1 if (late and hl > 0) else dim)
        d.rounded_rectangle([x - 26, y - 26, x + 26, y + 26], radius=8, fill=C(col, aa * 0.45), outline=C(col, aa), width=3)
        d.text((x - d.textlength(ch, font=XB(28)) / 2, y - 18), ch, font=XB(28), fill=C(WHITE, aa))
        if late and hl > 0:
            d.rounded_rectangle([x - 33, y - 33, x + 33, y + 33], radius=10, outline=C(ORANGE, a * hl), width=4)
    # losses by time of day
    q0 = pr(t, S(14, 0.0), 0.4)
    if q0 <= 0: return
    label(d, 360, 604, "LOSSES BY TIME OF DAY", C(DGREY, a * q0), 26, BOLD(26))
    d.line([(110, BASE), (lerp(110, 970, ease(q0)), BASE)], fill=C(DGREY, a * q0), width=3)
    tb = [S(14, 0.12), S(14, 0.22), S(14, 0.58)]
    for k, (x, n, name) in enumerate(BARS):
        q = pr(t, tb[k], 0.45)
        if q <= 0: continue
        col = ORANGE if k == 2 else RED
        h = n * PXB * ease(q)
        d.rectangle([x - 85, BASE - h, x + 85, BASE - 2], fill=C(col, a * 0.35), outline=C(col, a), width=4)
        label(d, x, BASE - h - (78 if k == 2 else 62), str(n), C(col, a * q), 50, BLACK(50))
        label(d, x, BASE + 12, name, C(WHITE, a * q), 28, XB(28))
    qc = pr(t, S(14, 0.8), 0.3)
    if qc > 0:
        bb = d.textbbox((0, 0), "7", font=BLACK(50)); yc = BASE - 7 * PXB - 78 + (bb[1] + bb[3]) / 2
        circle(d, 830, yc, 40, C(ORANGE, a * qc))
    ca = a * pr(t, S(15, 0.1), 0.3)
    if ca > 0:
        callout(d, 520, 720, 740, 800, ["7 OF 9 LOSSES:", "NEW YORK LUNCH CHOP"], ca)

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
SEC = [("TRADING JOURNAL", 0, S(3) - 0.2), ("THE PROBLEM", S(3) - 0.2, S(7) - 0.15),
       ("WHAT TO LOG", S(7) - 0.15, S(13) - 0.15), ("FIND THE PATTERN", S(13) - 0.15, S(18) - 0.15),
       ("HOW TO START", S(18) - 0.15, S(21) - 0.15), ("FOLLOW FOR MORE", S(21) - 0.15, TOTAL + 1)]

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
    if t < S(2) + 0.4:  # hook: full equity curve preview
        a = pr(t, 0, 0.3) * (1 - pr(t, S(2), 0.35))
        if a > 0: draw_equity(d, t, a, full=True)
    elif t < S(7):
        a = 1 - pr(t, S(7) - 0.35, 0.3)
        draw_equity(d, t, a)
    elif t < S(13):
        a = pr(t, S(7) - 0.1, 0.3) * (1 - pr(t, S(13) - 0.35, 0.3))
        if a > 0: draw_card(d, t, a)
    else:
        a = 1 - pr(t, S(18) - 0.4, 0.35)
        if a > 0: draw_pattern(d, t, a)
    # glow
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(arr + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    # overlays
    draw_title(d, t)
    emph(d, t, S(1, 0.5), E(1) + 0.3, "THE FIX ISN'T AN INDICATOR", "IT'S A JOURNAL", TEAL)
    emph(d, t, S(16, 0.4), E(17) + 0.1, "NOT A STRATEGY PROBLEM", "A HABIT PROBLEM", ORANGE)
    # how-to list
    if S(18) - 0.2 <= t < S(21) - 0.2:
        aa = 1 - pr(t, S(21) - 0.45, 0.25)
        items = [("1", "LOG EVERY TRADE", "WINS AND LOSSES", S(18, 0.4)),
                 ("2", "REVIEW EVERY WEEKEND", "", S(19, 0.05)),
                 ("3", "FIX ONE LEAK", "AT A TIME", S(20, 0.05))]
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
        s = "COMMENT \"JOURNAL\" FOR PART 2"; fp = XB(46)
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
