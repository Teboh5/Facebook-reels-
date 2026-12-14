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
# bullish-bias day: Asian range, London open, Judas drop below the range, close back above the open, real move up
A = [(31,33,30.6,32.5),(32.5,34,32,33),(33,33.5,31,31.5),(31.5,33,30.7,32.8),(32.8,34,32,32.5),
     (32.5,33.2,30.4,31.2),(31.2,32.5,30.8,32),
     (32,32.3,29.5,30),(30,30.5,27,27.6),(27.6,28,24.5,26.5),
     (26.5,31,26,30.8),(30.8,34.5,30.5,34),
     (34,36,33.5,35.5),(35.5,36,34,34.5),(34.5,38.5,34.2,38),(38,41,37.5,40.5),(40.5,41,39,39.5),
     (39.5,43,39.2,42.6),(42.6,45,42,44.5),(44.5,46,43.8,45.5)]
JI = 9          # the Judas swing candle (wick through the Asian low)
NC = len(A)
OPEN, RHI, RLO = 32, 34, 30.4   # London opening price, Asian range high / low
X0, X1 = 70, 1010
STEP = (X1 - X0) / NC; BW = STEP * 0.58
def cx(i): return X0 + STEP * (i + 0.5)
def mk_py(mirror):
    lo, hi = 17, 47
    def py(p):
        if mirror: p = 64 - p
        return 1060 - (p - lo) / (hi - lo) * (1060 - 420)
    return py

def candle_times(mode):
    T = {}
    if mode == "A":
        for i in range(0, 7): T[i] = lerp(S(3, 0.3), E(4) - 0.3, i / 6)
        T[7] = S(7, 0.35); T[8] = S(7, 0.65); T[JI] = S(8, 0.0)
        T[10] = S(10, 0.15); T[11] = S(10, 0.5)
        for i in range(12, NC): T[i] = lerp(S(11, 0.3), E(11), (i - 12) / (NC - 13))
    else:
        for i in range(0, 7): T[i] = lerp(S(13, 0.05), E(13) - 0.1, i / 6)
        T[7] = S(14, 0.1); T[8] = S(14, 0.3); T[JI] = S(14, 0.5)
        T[10] = S(15, 0.0); T[11] = S(15, 0.15)
        for i in range(12, NC): T[i] = lerp(S(15, 0.25), S(15, 0.55), (i - 12) / (NC - 13))
    return T

def judas_state(t, t0, dur):
    o, h, l, c = A[JI]
    p = clamp((t - t0) / dur)
    if p < 0.55: cur = lerp(o, l, ease(p / 0.55)); lo = cur
    else: cur = lerp(l, c, ease((p - 0.55) / 0.45)); lo = l
    return o, max(h if p > 0.2 else o, o, cur), min(lo, o), cur

def draw_candle(d, py, i, o, h, l, c, a, mirror=False):
    up = (c >= o) != mirror
    col = C(TEAL if up else RED, a)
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

def box(im, x0, y0, x1, y1, col, a):
    """translucent zone box (drawn on the chart layer before glow)"""
    if a <= 0: return
    x0, y0, x1, y1 = int(x0), int(y0), int(x1), int(y1)
    ov = Image.new("RGB", (x1 - x0, y1 - y0), C(col, 0.16 * a))
    base = im.crop((x0, y0, x1, y1))
    im.paste(Image.fromarray(np.maximum(np.asarray(base), np.asarray(ov))), (int(x0), int(y0)))
    ImageDraw.Draw(im).rectangle([x0, y0, x1, y1], outline=C(col, 0.7 * a), width=3)

def draw_chart(im, t, mode, alpha=1.0, full=False):
    mirror = mode == "B"
    py = mk_py(mirror)
    T = candle_times(mode)
    if full: t = 1e9
    a = alpha
    dn = 1 if not mirror else -1          # screen direction of the stops / fake move
    my = lambda y, h=0: y if not mirror else 1480 - y - h   # mirror a screen y (h = block height)
    # timings
    if mode == "A":
        t_bias, t_box, t_stop, t_open, t_hit, t_jud, t_cb, t_cb_end = S(3, 0.25), S(4, 0.45), S(5, 0.35), S(6, 0.3), S(8, 0.45), S(9, 0.0), S(10, 0.55), S(11, 0.35)
        jdur = 0.9
    else:
        t_bias, t_box, t_stop, t_open, t_hit, t_jud, t_cb, t_cb_end = S(13, 0.1), S(13, 0.35), S(13, 0.6), S(13, 0.8), S(14, 0.75), E(14) - 0.15, 1e9, 1e9
        jdur = E(14) - S(14, 0.5)
    # Asian range box (under the candles)
    q = pr(t, t_box, 0.35)
    if q > 0:
        x0b, x1b = cx(0) - STEP / 2 - 6, cx(6) + STEP / 2 + 6
        yt, yb = sorted([py(RHI) - 0, py(RLO)])
        box(im, x0b, yt - 6, x1b, yb + 6, ORANGE, a * q)
    d = ImageDraw.Draw(im)
    # candles
    for i in range(NC):
        if i == JI: continue
        p = pr(t, T[i], 0.22)
        if p <= 0: continue
        o, h, l, c = A[i]; e = ease(p)
        c2 = lerp(o, c, e); h2 = lerp(o, h, e) if h > o else o; l2 = lerp(o, l, e)
        draw_candle(d, py, i, o, max(h2, o, c2), min(l2, o, c2), c2, a, mirror)
    if t >= T[JI]:
        o, h, l, c = judas_state(t, T[JI], jdur)
        draw_candle(d, py, JI, o, h, l, c, a, mirror)
    # labels
    if q > 0:
        yt, yb = sorted([py(RHI), py(RLO)])
        ly = (yt - 52) if not mirror else (yb + 18)
        label(d, (cx(0) + cx(6)) / 2, ly, "ASIAN RANGE", C(WHITE, a * pr(t, t_box + 0.2, 0.3)), 30)
    q = pr(t, t_open, 0.5)
    if q > 0:
        yo = py(OPEN)
        xe = lerp(cx(6) + STEP / 2, X1 - 10, ease(q))
        dashed(d, cx(6) + STEP / 2, xe, yo, C(ORANGE, a))
        label(d, cx(17), yo + (14 if not mirror else -50), "LONDON OPEN", C(WHITE, a * pr(t, t_open + 0.3, 0.3)), 30)
    q = pr(t, t_stop, 0.3)
    if q > 0:
        qq = a * q * (1 - pr(t, t_hit, 0.3) if not full else 0)
        if qq > 0:
            yl = py(RLO)
            yy = yl + dn * 42
            for k in range(6):
                xx = lerp(cx(0) + 4, cx(6) - 4, k / 5)
                d.line([(xx - 8, yy - 8), (xx + 8, yy + 8)], fill=C(ORANGE, qq), width=4)
                d.line([(xx - 8, yy + 8), (xx + 8, yy - 8)], fill=C(ORANGE, qq), width=4)
            label(d, (cx(0) + cx(6)) / 2, yy + (26 if not mirror else -68), ("SELL" if not mirror else "BUY") + " STOPS", C(ORANGE, qq), 34)
    if mode == "A" and not full:
        ca = a * pr(t, S(8, 0.15), 0.3) * (1 - pr(t, S(9, 0.1), 0.3))
        if ca > 0:
            callout(d, cx(14), 880, cx(8) + 16, py(28.8) + 6, ["BREAKOUT SELLERS", "JUMP IN HERE"], ca)
    q = pr(t, t_jud, 0.3)
    if q > 0:
        yw = py(A[JI][2])
        circle(d, cx(JI), yw, 28, C(ORANGE, a * q))
        label(d, cx(JI), yw + (40 if not mirror else -82), "JUDAS SWING", C(WHITE, a * q), 30)
    if mode == "A" and not full:
        ca = a * pr(t, t_cb, 0.3) * (1 - pr(t, t_cb_end, 0.3))
        if ca > 0:
            callout(d, cx(14), 860, cx(11) + 14, py(A[11][3]) + 10, ["CLOSED BACK", "ABOVE THE OPEN"], ca)
    # higher-timeframe bias pill
    q = pr(t, t_bias, 0.3) if not full else 0
    if q > 0:
        s = "4H BIAS: " + ("BULLISH" if not mirror else "BEARISH")
        col = TEAL if not mirror else RED
        f = XB(34); tw = d.textlength(s, font=f)
        d.rounded_rectangle([W / 2 - tw / 2 - 28, 392, W / 2 + tw / 2 + 28, 452], radius=30, outline=C(col, a * q), width=3)
        d.text((W / 2 - tw / 2, 401), s, font=f, fill=C(col, a * q))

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
SEC = [("JUDAS SWING", 0, S(3) - 0.2), ("THE SETUP", S(3) - 0.2, S(6) - 0.15),
       ("THE FAKE MOVE", S(6) - 0.15, S(10) - 0.15), ("THE REAL MOVE", S(10) - 0.15, S(13) - 0.15),
       ("ON A BEARISH DAY", S(13) - 0.15, S(16) - 0.15), ("HOW TO TRADE IT", S(16) - 0.15, S(19) - 0.15),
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
    if t < S(2) + 0.4:  # hook: full chart A preview
        a = pr(t, 0, 0.3) * (1 - pr(t, S(2), 0.35))
        if a > 0: draw_chart(chart, t, "A", a, full=True)
    elif t < S(13):
        a = 1 - pr(t, S(13) - 0.35, 0.3)
        draw_chart(chart, t, "A", a)
    else:
        a = 1.0
        if t >= S(16) - 0.2: a = 1 - 0.85 * pr(t, S(16) - 0.2, 0.4)
        if t >= S(19) - 0.2: a = 0.15 * (1 - pr(t, S(19) - 0.2, 0.3))
        if a > 0: draw_chart(chart, t, "B", a)
    # glow
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(arr + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    # overlays
    draw_title(d, t)
    emph(d, t, S(12, 0.2), E(12) + 0.4, "FAKE DROP AT THE OPEN", "IT'S A BUY", TEAL)
    emph(d, t, S(15, 0.5), E(15) + 0.25, "FAKE PUMP AT THE OPEN", "IT'S A SELL", RED)
    # how-to list
    if S(16) - 0.2 <= t < S(19) - 0.2:
        aa = 1 - pr(t, S(19) - 0.45, 0.25)
        items = [("1", "KNOW YOUR BIAS", "4H FIRST", S(16, 0.6)),
                 ("2", "MARK THE OPEN", "WAIT FOR THE FAKE", S(17, 0.0)),
                 ("3", "ENTER ON THE CLOSE", "BACK THROUGH IT", S(18, 0.0))]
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
        s = "COMMENT \"JUDAS\" FOR PART 2"; fp = XB(46)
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
