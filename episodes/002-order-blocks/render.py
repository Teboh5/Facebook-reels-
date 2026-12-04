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
# Bullish order block: downtrend, last red candle (OBI), displacement up, pullback taps the block, rally.
A = [(40,41,37.5,38),(38,39,36,36.5),(36.5,37.5,35.5,37),(37,37.5,33.5,34),(34,35,32,32.5),
     (32.5,33.5,31.5,33),(33,33.5,29.5,30),(30,30.5,28,28.5),(28.5,29,25.5,26),
     (26,31,25.8,30.5),(30.5,35.5,30,35),(35,39,34.5,38.5),(38.5,41.5,38,41),
     (41,41.8,39.5,40),(40,40.5,37,37.5),(37.5,38,33,33.5),(33.5,34,29.5,30),
     (30,31,26.8,30.8),
     (30.8,34.5,30.5,34),(34,38,33.5,37.5),(37.5,42,37,41.5),(41.5,45,41,44.5)]
OBI, TAPI = 8, 17
MIRROR = 70  # bearish chart = price mirrored around 35 (colors follow the mirrored direction)
B = [(MIRROR - o, MIRROR - l, MIRROR - h, MIRROR - c) for o, h, l, c in A]
NC = len(A)
X0, X1 = 70, 1010
STEP = (X1 - X0) / NC; BW = STEP * 0.58
def cx(i): return X0 + STEP * (i + 0.5)
def py(p):
    lo, hi = 17, 47
    return 1060 - (p - lo) / (hi - lo) * (1060 - 420)

def candle_times(mode):
    T = {}
    if mode == "A":
        for i in range(0, 8): T[i] = lerp(S(3), E(3) - 0.2, i / 7)
        T[8] = S(4, 0.05)
        for i in range(9, 13): T[i] = lerp(S(4, 0.4), E(4) - 0.15, (i - 9) / 3)
        for i in range(13, 17): T[i] = lerp(S(8, 0.35), E(8) - 0.1, (i - 13) / 3)
        T[TAPI] = S(9, 0.1)
        for i in range(18, 22): T[i] = lerp(S(10, 0.15), E(10) - 0.1, (i - 18) / 3)
    else:
        for i in range(0, 9): T[i] = lerp(S(13, 0.0), E(13), i / 8)
        for i in range(9, 13): T[i] = lerp(S(14, 0.25), S(14, 0.5), (i - 9) / 3)
        for i in range(13, 17): T[i] = lerp(S(15, 0.0), S(15, 0.5), (i - 13) / 3)
        T[TAPI] = S(15, 0.5)
        for i in range(18, 22): T[i] = lerp(S(16, 0.0), S(16, 0.35), (i - 18) / 3)
    return T

def tap_state(t, o, h, l, c, t0, dur):
    """wick runs into the block first, then the candle closes strong"""
    p = clamp((t - t0) / dur)
    if p < 0.5: cur = lerp(o, l, ease(p / 0.5)); lo = cur
    else: cur = lerp(l, c, ease((p - 0.5) / 0.5)); lo = l
    if l > o:  # mirrored (wick goes up)
        if p < 0.5: return o, cur, min(o, cur), cur
        return o, l, min(o, cur), cur
    return o, max(o, cur), lo, cur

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

def zone(d, x0, x1, y0, y1, a):
    """translucent order-block box with a solid edge"""
    d.rectangle([x0, y0, x1, y1], fill=C(ORANGE, 0.13 * a))
    d.line([(x0, y0), (x1, y0)], fill=C(ORANGE, a), width=3)
    d.line([(x0, y1), (x1, y1)], fill=C(ORANGE, a), width=3)

def draw_chart(d, t, mode, alpha=1.0, full=False):
    data = A if mode == "A" else B
    T = candle_times(mode)
    if full: t = 1e9
    a = alpha
    o8, h8, l8, c8 = data[OBI]
    zt, zb = py(max(h8, l8)), py(min(h8, l8))  # top / bottom pixel of the block (wick to wick)
    # zone sits behind the candles
    t_zone = S(6, 0.05) if mode == "A" else S(14, 0.55)
    q = pr(t, t_zone, 0.4)
    if q > 0:
        xe = lerp(cx(OBI) + BW, X1 - 10, ease(q))
        zone(d, cx(OBI) - BW / 2 - 8, xe, zt, zb, a * min(1, q * 2))
    # candles
    for i in range(NC):
        if i == TAPI: continue
        p = pr(t, T[i], 0.22)
        if p <= 0: continue
        o, h, l, c = data[i]; e = ease(p)
        c2 = lerp(o, c, e); h2 = lerp(o, h, e); l2 = lerp(o, l, e)
        draw_candle(d, i, o, max(h2, o, c2), min(l2, o, c2), c2, a)
    tap_t0 = T[TAPI]; tap_dur = (E(9) - tap_t0) if mode == "A" else (E(15) - tap_t0)
    if t >= tap_t0:
        draw_candle(d, TAPI, *tap_state(t, *data[TAPI], tap_t0, tap_dur), a)
    bull = mode == "A"
    out = 1 if bull else -1  # +1: labels below the block, -1: above
    if mode == "A":
        t_big, t_last, t_ord, t_tap, t_fill, t_new = S(4, 0.45), S(5, 0.3), S(7, 0.3), S(9, 0.6), S(11, 0.05), S(10, 0.7)
    else:
        t_big, t_last, t_ord, t_tap, t_fill, t_new = 1e9, S(14, 0.0), 1e9, S(15, 0.75), 1e9, 1e9
    # "big bullish move" callout
    if not full:
        ca = a * pr(t, t_big, 0.3) * (1 - pr(t, t_last - 0.2, 0.3))
        if ca > 0: callout(d, cx(4), 470, cx(10) - 22, py(33), ["HUGE BULLISH", "MOVE"], ca)
    # circle the last opposite candle
    q = pr(t, t_last, 0.3)
    if q > 0 and not full:
        qq = a * q * (1 - pr(t, t_zone + 0.6, 0.3))
        if qq > 0:
            ym = (zt + zb) / 2
            circle(d, cx(OBI), ym, 56, C(ORANGE, qq))
            if bull: callout(d, cx(13), 960, cx(OBI) + 22, zb + 22, ["LAST RED CANDLE", "BEFORE THE MOVE"], qq)
            else: callout(d, cx(4), 920, cx(OBI) - 20, zb + 22, ["LAST GREEN CANDLE", "BEFORE THE DROP"], qq)
    # block label
    q = pr(t, t_zone + 0.3, 0.3)
    if q > 0 or full:
        q = 1 if full else q
        ly = zb + 16 if bull else zt - 50
        label(d, cx(4), ly, "ORDER BLOCK" if bull else "BEARISH OB", C(WHITE, a * q), 30)
    # unfilled orders inside the block
    q = pr(t, t_ord, 0.3)
    if q > 0 and not full:
        qq = a * q * (1 - pr(t, t_tap, 0.3))
        if qq > 0:
            yy = (zt + zb) / 2
            for k in range(6):
                xx = lerp(cx(10), cx(15), k / 5)
                d.line([(xx - 9, yy), (xx + 9, yy)], fill=C(ORANGE, qq), width=4)
                d.line([(xx, yy - 9), (xx, yy + 9)], fill=C(ORANGE, qq), width=4)
            label(d, cx(13), zb + 16, "BUY ORDERS", C(ORANGE, qq), 30)
    # tap
    q = pr(t, t_tap, 0.3)
    if q > 0 and not full:
        o, h, l, c = data[TAPI]
        yt = py(l)
        circle(d, cx(TAPI), yt, 28, C(ORANGE, a * q))
        label(d, cx(TAPI), yt + (40 if bull else -84), "TAP", C(WHITE, a * q), 30)
    # orders filled
    if not full:
        ca = a * pr(t, t_fill, 0.3) * (1 - pr(t, E(11) + 0.2, 0.3))
        if ca > 0: callout(d, cx(12), 960, cx(TAPI) - 8, py(data[TAPI][2]) + 34, ["REST OF THE", "ORDERS FILLED"], ca)
    q = pr(t, t_new, 0.3)
    if q > 0 and not full:
        label(d, cx(20) - 10, py(45) - 62, "NEW HIGHS", C(WHITE, a * q), 30)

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
SEC = [("ORDER BLOCKS", 0, S(3) - 0.2), ("THE BULLISH ORDER BLOCK", S(3) - 0.2, S(8) - 0.15),
       ("THE RETURN", S(8) - 0.15, S(13) - 0.15), ("THE BEARISH ORDER BLOCK", S(13) - 0.15, S(17) - 0.15),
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
    # chart layer
    if t < S(2) + 0.4:  # hook: full chart A preview
        a = pr(t, 0, 0.3) * (1 - pr(t, S(2), 0.35))
        if a > 0: draw_chart(d, t, "A", a, full=True)
    elif t < S(13):
        a = 1 - pr(t, S(13) - 0.35, 0.3)
        draw_chart(d, t, "A", a)
    else:
        a = 1.0
        if t >= S(17) - 0.2: a = 1 - 0.85 * pr(t, S(17) - 0.2, 0.4)
        if t >= S(20) - 0.2: a = 0.15 * (1 - pr(t, S(20) - 0.2, 0.3))
        if a > 0: draw_chart(d, t, "B", a)
    # glow
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(arr + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    # overlays
    draw_title(d, t)
    emph(d, t, S(12, 0.15), E(12) + 0.3, "PRICE RETURNS TO A BULLISH OB", "IT'S A BUY", TEAL)
    emph(d, t, S(16, 0.4), E(16) + 0.25, "PRICE TAPS A BEARISH OB", "IT'S A SELL", RED)
    # how-to list
    if S(17) - 0.2 <= t < S(20) - 0.2:
        aa = 1 - pr(t, S(20) - 0.45, 0.25)
        items = [("1", "FIND THE BIG MOVE", "", S(17, 0.6)),
                 ("2", "MARK THE LAST", "OPPOSITE CANDLE", S(18, 0.0)),
                 ("3", "WAIT FOR THE RETEST", "STOP BEYOND THE BLOCK", S(19, 0.0))]
        for k, (n, l1, l2, ts) in enumerate(items):
            a = pr(t, ts, 0.25) * aa
            if a <= 0: continue
            y = 500 + k * 230 + (1 - ease(a)) * 30
            d.ellipse([110, y, 200, y + 90], outline=C(TEAL, a), width=5)
            fw = d.textbbox((0, 0), n, font=BLACK(54))
            d.text((155 - (fw[2] - fw[0]) / 2 - fw[0], y + 45 - (fw[3] - fw[1]) / 2 - fw[1]), n, font=BLACK(54), fill=C(TEAL, a))
            d.text((240, y + (0 if l2 else 18)), l1, font=XB(56), fill=C(WHITE, a))
            if l2: d.text((240, y + 66), l2, font=XB(56 if len(l2) < 18 else 48), fill=C(TEAL if k == 2 else DGREY, a))
    if t >= S(20) - 0.2:
        b = pr(t, S(20), 0.35)
        f = BLACK(140); s1, s2 = "RICARDO ", "FX"
        w = d.textlength(s1 + s2, font=f); x = (W - w) / 2; y = 600 + (1 - ease(b)) * 30
        d.text((x, y), s1, font=f, fill=C(WHITE, b)); d.text((x + d.textlength(s1, font=f), y), s2, font=f, fill=C(ORANGE, b))
        c = pr(t, S(20, 0.45), 0.3)
        s = "COMMENT \"BLOCK\" FOR PART 2"; fp = XB(46)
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
