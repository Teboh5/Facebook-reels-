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
# Gold on 5-minute candles around NFP (8:30 AM New York): calm tight range (0-9), news spike up (10)
# and rip down (11) = the news range 21-41, three quiet candles while the spread normalises (12-14),
# then a close below the news low (15) and continuation (16-18).
A = [(29.5,30.4,29.2,30.1),(30.1,30.6,29.7,29.9),(29.9,30.2,29.3,29.5),(29.5,30.1,29.2,29.9),(29.9,30.7,29.7,30.5),
     (30.5,30.9,30.1,30.3),(30.3,30.5,29.6,29.8),(29.8,30.3,29.5,30.2),(30.2,30.8,30.0,30.6),(30.6,30.9,29.9,30.0),
     (30.0,41.0,29.5,37.0),(37.0,38.0,21.0,24.0),
     (24.0,27.0,22.5,26.5),(26.5,28.0,25.0,25.5),(25.5,26.0,23.0,23.5),
     (23.5,24.0,17.0,17.8),(17.8,18.5,14.0,14.5),(14.5,15.0,11.0,12.0),(12.0,13.0,9.0,9.5)]
NC = len(A)
NEWS_HI, NEWS_LO, SL = 41.0, 21.0, 33.5
X0, X1 = 70, 1010
STEP = (X1 - X0) / NC; BW = STEP * 0.58
def cx(i): return X0 + STEP * (i + 0.5)
def py(p):
    lo, hi = 7, 45
    return 1060 - (p - lo) / (hi - lo) * (1060 - 420)

def candle_times():
    """(appear time, duration) per candle index"""
    T = {}
    for i in range(0, 6): T[i] = (lerp(S(3), E(3) - 0.2, i / 5), 0.22)
    for i in range(6, 10): T[i] = (lerp(S(4), E(4) - 0.3, (i - 6) / 3), 0.22)
    T[10] = (S(11, 0.3), S(11, 0.62) - S(11, 0.3))
    T[11] = (S(11, 0.62), E(11) - S(11, 0.62) + 0.1)
    for i in range(12, 15): T[i] = (lerp(S(14, 0.1), E(14) - 0.2, (i - 12) / 2), 0.25)
    T[15] = (S(15, 0.2), 0.6)
    for i in range(16, 19): T[i] = (lerp(S(16, 0.1), S(16, 0.45), (i - 16) / 2), 0.25)
    return T

def candle_state(i, p):
    o, h, l, c = A[i]
    if i in (10, 11, 15):  # news candles: run to the extreme first, then settle at the close
        x = h if i == 10 else l
        if p < 0.6: cur = lerp(o, x, ease(p / 0.6)); ext = cur
        else: cur = lerp(x, c, ease((p - 0.6) / 0.4)); ext = x
        hi = max(o, cur, ext if i == 10 else o, h if i != 10 and p >= 0.6 else o)
        lo = min(o, cur, ext if i != 10 else o, l if i == 10 and p >= 0.6 else o)
        return o, hi, lo, cur
    e = ease(p)
    c2 = lerp(o, c, e); h2 = lerp(o, h, e); l2 = lerp(o, l, e)
    return o, max(h2, o, c2), min(l2, o, c2), c2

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

def spread_now(t):
    s = 0.35 + 2.65 * ease(pr(t, S(7, 0.4), E(8) - S(7, 0.4)))
    s += 1.8 * ease(pr(t, S(10, 0.1), 0.45))
    return s

def spread_band(d, xa, bid, s, a, labels=True):
    k = clamp((s - 0.35) / 2.6)
    ya, yb = py(bid + s), py(bid)
    fill = tuple(int(lerp(f0, f1, k)) for f0, f1 in zip((28, 28, 28), (70, 14, 22)))
    d.rectangle([xa, ya, X1 - 10, yb], fill=C(fill, a))
    askc = tuple(int(lerp(c0, c1, k)) for c0, c1 in zip(ORANGE, RED))
    d.line([(xa, ya), (X1 - 10, ya)], fill=C(askc, a), width=4)
    d.line([(xa, yb), (X1 - 10, yb)], fill=C(WHITE, a), width=3)
    if labels:
        label(d, X1 - 50, ya - 38, "ASK", C(askc, a), 26)
        label(d, X1 - 50, yb + 8, "BID", C(WHITE, a), 26)

def draw_chart(d, t, alpha=1.0, full=False):
    T = candle_times()
    if full: t = 1e9
    a = alpha
    for i in range(NC):
        t0, dur = T[i]
        p = pr(t, t0, dur)
        if p <= 0: continue
        draw_candle(d, i, *candle_state(i, p), a)
    if full:
        for lv in (NEWS_HI, NEWS_LO): dashed(d, cx(10) - 20, X1 - 10, py(lv), C(ORANGE, a))
        return
    # NFP time marker
    q = pr(t, S(3, 0.55), 0.3)
    if q > 0:
        vdashed(d, cx(10), 455, py(8), C(GREY, a * q * (1 - 0.5 * pr(t, S(11), 0.3))))
        la = a * q * (1 - pr(t, S(11, 0.2), 0.3))
        if la > 0: label(d, cx(10), 405, "NFP 8:30 AM", C(ORANGE, la), 30)
    # spread band before the news (right of candle 9)
    xa = cx(9) + BW / 2 + 16
    ba = a * pr(t, S(5), 0.3) * (1 - pr(t, S(11, 0.15), 0.3))
    if ba > 0:
        spread_band(d, xa, A[9][3], spread_now(t), ba)
    xm = (xa + X1 - 10) / 2
    ca = a * pr(t, S(5, 0.3), 0.3) * (1 - pr(t, S(7, 0.2), 0.3))
    if ca > 0: callout(d, xm, py(30) + 70, xm, py(30) + 6, ["THE SPREAD:", "BID TO ASK"], ca)
    ca = a * pr(t, S(8, 0.55), 0.3) * (1 - pr(t, S(10, 0.1), 0.3))
    if ca > 0: label(d, xm, py(30) + 50, "SPREAD BLOWS OUT", C(RED, ca), 36)
    # your stop loss (short position)
    q = pr(t, S(9, 0.45), 0.35) * (1 - pr(t, S(11, 0.15), 0.3))
    if q > 0:
        ys = py(SL)
        dashed(d, cx(6), lerp(cx(6), X1 - 10, ease(q)), ys, C(RED, a * q))
        label(d, cx(3), ys - 18, "YOUR SL", C(RED, a * q), 30)
    q = pr(t, S(10, 0.45), 0.25) * (1 - pr(t, S(11, 0.15), 0.3))
    if q > 0:
        circle(d, xm, py(SL), 30, C(ORANGE, a * q))
        callout(d, xm, 482, xm, py(SL) - 34, ["ASK HIT YOUR SL.", "THE CANDLE NEVER DID."], a * q)
    # stops on both sides
    fo = 1 - pr(t, S(13, 0.4), 0.3)
    for ts, ci, lv, txt, dy in ((S(12, 0.05), 10, NEWS_HI, "SHORTS STOPPED", -84), (S(12, 0.4), 11, NEWS_LO, "LONGS STOPPED", 40)):
        q = pr(t, ts, 0.3) * fo
        if q > 0:
            circle(d, cx(ci), py(lv), 28, C(ORANGE, a * q))
            label(d, cx(ci), py(lv) + dy, txt, C(WHITE, a * q), 30)
    # news range
    q = pr(t, S(13, 0.5), 0.5)
    if q > 0:
        for lv in (NEWS_HI, NEWS_LO):
            dashed(d, cx(10) - 20, lerp(cx(10) - 20, X1 - 10, ease(q)), py(lv), C(ORANGE, a))
        la = a * pr(t, S(13, 0.7), 0.3)
        label(d, cx(14) + 20, py(NEWS_HI) - 46, "NEWS HIGH", C(WHITE, la), 30)
        label(d, cx(10) - 120, py(NEWS_LO) - 18, "NEWS LOW", C(WHITE, la), 30)
    # spread back to normal (right of candle 14)
    ba = a * pr(t, S(14, 0.45), 0.3) * (1 - pr(t, S(15, 0.15), 0.3))
    if ba > 0:
        xa2 = cx(14) + BW / 2 + 16
        spread_band(d, xa2, A[14][3], 0.35, ba, labels=False)
        label(d, (xa2 + X1 - 10) / 2, py(A[14][3]) - 60, "SPREAD NORMAL", C(DGREY, ba), 26, BOLD(26))
    # close below the news low
    q = pr(t, S(15, 0.2) + 0.6, 0.3)
    if q > 0:
        circle(d, cx(15), py(A[15][3]), 28, C(ORANGE, a * q))
        ca = a * q * (1 - pr(t, S(16, 0.6), 0.3))
        if ca > 0: callout(d, cx(12) - 10, 925, cx(15) - 22, py(A[15][3]) + 20, ["CLOSED BELOW", "THE NEWS LOW"], ca)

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
SEC = [("NFP SPIKES", 0, S(3) - 0.2), ("BEFORE THE NEWS", S(3) - 0.2, S(7) - 0.15),
       ("THE SPREAD", S(7) - 0.15, S(11) - 0.15), ("THE SPIKE", S(11) - 0.15, S(14) - 0.15),
       ("THE REAL MOVE", S(14) - 0.15, S(17) - 0.15), ("HOW TO TRADE IT", S(17) - 0.15, S(21) - 0.15),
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
    else:
        a = 1.0
        if t >= S(17) - 0.2: a = 1 - 0.85 * pr(t, S(17) - 0.2, 0.4)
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
    emph(d, t, S(13, 0.35), E(13) + 0.3, "THAT'S NOT A TREND", "IT'S A WHIPSAW", ORANGE)
    emph(d, t, S(16, 0.4), E(16) + 0.4, "CLOSE BELOW THE NEWS RANGE", "IT'S A SELL", RED)
    # how-to list
    if S(17) - 0.2 <= t < S(21) - 0.2:
        aa = 1 - pr(t, S(21) - 0.45, 0.25)
        items = [("1", "NO TIGHT STOP", "INTO THE RELEASE", S(18, 0.1)),
                 ("2", "STAY FLAT FOR", "THE FIRST 15 MIN", S(19, 0.1)),
                 ("3", "TRADE THE CLOSE", "OUTSIDE THE RANGE", S(20, 0.1))]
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
        s = "COMMENT \"NEWS\" FOR PART 2"; fp = XB(46)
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
