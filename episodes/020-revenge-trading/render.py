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
# Gold: a clean downtrend, a sell, then price grinds up through three stacked revenge sells.
A = [(40,41,37,38),(38,39,35,35.5),(35.5,37,35,36.5),(36.5,37,33,33.5),(33.5,34,30,30.5),
     (30.5,32.5,30,32),(32,32.5,29.5,30),
     (30,31.5,29,31),(31,34.5,30.5,34),
     (34,35,33,34.8),(34.8,37.5,34.5,37),
     (37,38,36,36.5),(36.5,40.5,36.2,40),
     (40,42,39.5,41.5),(41.5,44,41,43.5)]
NC = len(A)
X0, X1 = 70, 1010
STEP = (X1 - X0) / NC; BW = STEP * 0.58
def cx(i): return X0 + STEP * (i + 0.5)
LO, HI = 27, 46
def py(p): return 880 - (p - LO) / (HI - LO) * (880 - 440)
# trades: (entry candle, entry price, stop price, hit candle, size, loss)
TR = [(6, 30, 33.5, 8, "1X", "-1%"), (8, 34, 36.5, 10, "2X", "-2%"), (10, 37, 39.5, 12, "3X", "-3%")]

def candle_times():
    T = {}
    for i in range(0, 7): T[i] = lerp(S(3, 0.0), S(3, 0.55), i / 6)
    T[7] = S(4, 0.1); T[8] = S(4, 0.35)
    T[9] = S(8, 0.0); T[10] = S(8, 0.3)
    T[11] = S(9, 0.75); T[12] = S(10, 0.0)
    T[13] = S(10, 0.5); T[14] = S(10, 0.7)
    return T
def trade_times():
    # (entry shown, size row shown, stop hit)
    return [(S(3, 0.62), S(3, 0.8), S(4, 0.55)), (S(6, 0.6), S(7, 0.75), S(8, 0.6)), (S(9, 0.3), S(9, 0.45), S(10, 0.2))]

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

def draw_chart(d, t, alpha=1.0, full=False):
    T = candle_times(); TT = trade_times()
    if full: t = 1e9
    a = alpha
    for i in range(NC):
        p = pr(t, T[i], 0.25 if i not in (8, 10, 12) else 0.5)
        if p <= 0: continue
        o, h, l, c = A[i]; e = ease(p)
        c2 = lerp(o, c, e); h2 = lerp(o, h, e); l2 = lerp(o, l, e)
        draw_candle(d, i, o, max(h2, o, c2), min(l2, o, c2), c2, a)
    for k, (ei, ep, sp, hc, size, loss) in enumerate(TR):
        te, ts, th = TT[k]
        q = pr(t, te, 0.3)
        if q <= 0: continue
        dim = 1 - 0.65 * pr(t, th + 0.6, 0.4)
        if full: dim = 0.35
        xa, xb = cx(ei) - BW / 2, cx(hc) + BW / 2 + 20
        xe = lerp(xa, xb, ease(q))
        dashed(d, xa, xe, py(ep), C(WHITE, a * dim), 3, 10, 8)
        dashed(d, xa, xe, py(sp), C(RED, a * dim), 3, 10, 8)
        f = BOLD(22)
        tq = a * q * (1 - pr(t, th + 0.3, 0.3))
        if not full and tq > 0:
            d.text((xb + 6, py(ep) - 13), "SELL", font=f, fill=C(WHITE, tq))
            d.text((xb + 6, py(sp) - 13), "SL", font=f, fill=C(RED, tq))
        # stop hit
        qh = pr(t, th, 0.3)
        if qh > 0:
            circle(d, cx(hc), py(sp), 26, C(ORANGE, a * qh))
            la = a * qh * ((1 - pr(t, TT[k + 1][0] - 0.3, 0.3)) if k < 2 else 1)
            if full: la = 0
            if la > 0: label(d, cx(hc) - 4, py(sp) - 86, loss, C(RED, la), 40, BLACK(40))
    # scoreboard, bottom right (empty area under the rising candles)
    f1, f2 = BOLD(30), XB(34)
    for k, (ei, ep, sp, hc, size, loss) in enumerate(TR):
        te, ts, th = TT[k]
        q = pr(t, ts, 0.3)
        if q <= 0: continue
        y = 920 + k * 48
        d.text((370, y + 3), f"TRADE {k+1}", font=f1, fill=C(DGREY, a * q))
        d.text((560, y), size, font=f2, fill=C(WHITE if k == 0 else ORANGE, a * q))
        qh = pr(t, th, 0.3)
        if qh > 0: d.text((650, y), loss, font=f2, fill=C(RED, a * qh))
    # "losses are normal" callout on the first stop
    if not full:
        ca = a * pr(t, S(5, 0.1), 0.3) * (1 - pr(t, S(6, 0.2), 0.3))
        if ca > 0:
            callout(d, 330, 520, cx(8) - 24, py(33.5) - 22, ["ONE LOSS.", "TOTALLY NORMAL."], ca)
        ca = a * pr(t, S(6, 0.0), 0.3) * (1 - pr(t, S(8, 0.0), 0.3))
        if ca > 0:
            callout(d, 300, 520, cx(8) - 10, py(34) - 30, ["NO SETUP.", "PURE EMOTION."], ca)

# ---------------- damage chart (loss bars) ----------------
BASE = 470; PX = 80
BARS = [(220, 1, "1X", RED), (420, 2, "2X", RED), (620, 3, "3X", RED)]
def draw_damage(d, t, a):
    tb = [S(11, 0.72), S(12, 0.0), S(12, 0.22)]; ttot = S(12, 0.55); tseg = S(13, 0.15)
    q0 = pr(t, S(11, 0.0), 0.4)
    d.line([(120, BASE), (lerp(120, 990, ease(q0)), BASE)], fill=C(DGREY, a * q0), width=3)
    for k, (x, pct, size, col) in enumerate(BARS):
        q = pr(t, tb[k], 0.45)
        if q <= 0: continue
        h = pct * PX * ease(q)
        d.rectangle([x - 55, BASE + 4, x + 55, BASE + 4 + h], fill=C(col, a * 0.35), outline=C(col, a), width=4)
        label(d, x, BASE + 16 + pct * PX, f"-{pct}%", C(WHITE, a * q), 40, BLACK(40))
        label(d, x, BASE - 48, size, C(WHITE, a * q), 34, XB(34))
    q = pr(t, ttot, 0.6)
    if q > 0:
        x = 860; h = 6 * PX * ease(q)
        d.rectangle([x - 70, BASE + 4, x + 70, BASE + 4 + h], fill=C(ORANGE, a * 0.3), outline=C(ORANGE, a), width=4)
        label(d, x, BASE - 48, "TOTAL", C(ORANGE, a * q), 34, XB(34))
        label(d, x, BASE + 16 + 6 * PX, "-6%", C(ORANGE, a * q), 52, BLACK(52))
        qs = pr(t, tseg, 0.4)
        if qs > 0:
            for k in range(1, 6):
                yy = BASE + 4 + k * PX
                d.line([(x - 66, yy), (x + 66, yy)], fill=C(ORANGE, a * qs), width=3)
            ca = a * qs
            callout(d, 560, 860, x - 78, BASE + 4 + 3.5 * PX, ["= 6 NORMAL LOSSES", "IN ONE HOUR"], ca)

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
SEC = [("REVENGE TRADING", 0, S(3) - 0.2), ("THE FIRST LOSS", S(3) - 0.2, S(6) - 0.15),
       ("THE REVENGE TRADE", S(6) - 0.15, S(11) - 0.15), ("THE DAMAGE", S(11) - 0.15, S(15) - 0.15),
       ("HOW TO STOP IT", S(15) - 0.15, S(18) - 0.15), ("FOLLOW FOR MORE", S(18) - 0.15, TOTAL + 1)]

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
    elif t < S(11):
        a = 1 - pr(t, S(11) - 0.35, 0.3)
        draw_chart(d, t, a)
    elif t < S(15):
        a = 1 - 0.85 * pr(t, S(15) - 0.35, 0.35)
        draw_damage(d, t, a)
    # glow
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(arr + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    # overlays
    draw_title(d, t)
    emph(d, t, S(10, 0.4), E(10) + 0.25, "ONE BAD TRADE", "BECAME THREE", RED)
    emph(d, t, S(14, 0.5), E(14) + 0.3, "THE MARKET DIDN'T BEAT YOU", "YOUR EMOTIONS DID", RED)
    # how-to list
    if S(15) - 0.2 <= t < S(18) - 0.2:
        aa = 1 - pr(t, S(18) - 0.45, 0.25)
        items = [("1", "MAX 2 LOSSES", "PER DAY", S(15, 0.45)),
                 ("2", "WALK AWAY", "30 MINUTES", S(16, 0.35)),
                 ("3", "NEVER SIZE UP", "TO WIN IT BACK", S(17, 0.2))]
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
        s = "COMMENT \"CALM\" FOR PART 2"; fp = XB(46)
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
