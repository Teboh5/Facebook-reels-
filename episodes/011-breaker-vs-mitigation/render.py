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
# Chart A (breaker): low, rally to the last green candle (bearish OB), drop that SWEEPS the old low,
# rip back up through the OB, pull back into it, launch.
A = [(38,38.5,35.5,36),(36,36.5,32.5,33),(33,34,31.5,33.5),(33.5,34,29,29.5),(29.5,30,25,26),
     (26,29.5,25.5,29),(29,32.5,28.5,32),(32,34.5,31.5,34),(34,37,33.8,36.5),
     (36.5,36.8,31.5,32),(32,33,29,29.5),(29.5,30.5,26,26.5),(26.5,28,21.5,27.5),
     (27.5,31.5,27,31),(31,35.5,30.5,35),(35,39.5,34.5,39),(39,40.5,38.5,40),(40,40.3,37,37.5),
     (37.5,38.8,35.5,38.5),(38.5,41.5,38,41),(41,43.5,40.5,43),(43,45.5,42.5,45)]
# Chart B (mitigation): same until the OB, then the drop stops at a HIGHER low (no sweep).
B = A[:9] + [(36.5,36.8,32.5,33),(33,33.5,30,30.5),(30.5,31,27.8,28.3),(28.3,30.5,27.6,30),
             (30,33,29.5,32.8),(32.8,36,32.5,35.6),(35.6,39.5,35.2,39)] + A[16:]
OBI, SWI, BRK, TAPI, LOWI = 8, 12, 15, 18, 4
OLD_LOW = 25.0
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
        for i in range(0, 5): T[i] = lerp(S(3), S(3, 0.45), i / 4)
        for i in range(5, 9): T[i] = lerp(S(3, 0.6), E(3) - 0.1, (i - 5) / 3)
        for i in range(9, 12): T[i] = lerp(S(5, 0.0), S(5, 0.4), (i - 9) / 2)
        T[SWI] = S(5, 0.5)
        for i in range(13, 15): T[i] = lerp(S(6, 0.55), E(6) - 0.15, (i - 13) / 1)
        T[BRK] = S(7, 0.0)
        T[16] = S(7, 0.5)
        T[17] = S(9, 0.0)
        T[TAPI] = S(9, 0.3)
        for i in range(19, 22): T[i] = lerp(S(9, 0.7), E(9) + 0.1, (i - 19) / 2)
    else:
        for i in range(0, 9): T[i] = lerp(S(11, 0.0), S(11, 0.55), i / 8)
        for i in range(9, 12): T[i] = lerp(S(12, 0.05), S(12, 0.5), (i - 9) / 2)
        T[12] = S(12, 0.75)
        for i in range(13, 17): T[i] = lerp(S(14, 0.0), S(14, 0.3), (i - 13) / 3)
        T[17] = S(14, 0.38)
        T[TAPI] = S(14, 0.5)
        for i in range(19, 22): T[i] = lerp(S(14, 0.8), E(14) + 0.1, (i - 19) / 2)
    return T

def wick_state(t, o, h, l, c, t0, dur):
    """bullish candle whose wick stabs down first, then closes strong"""
    p = clamp((t - t0) / dur)
    if p < 0.5: cur = lerp(o, l, ease(p / 0.5)); lo = cur
    else: cur = lerp(l, c, ease((p - 0.5) / 0.5)); lo = l
    hi = max(o, cur) if p < 0.75 else lerp(max(o, c), h, ease((p - 0.75) / 0.25))
    return o, max(hi, o, cur), lo, cur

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

def mixc(c1, c2, k): return tuple(int(lerp(a, b, clamp(k))) for a, b in zip(c1, c2))

def zone(d, x0, x1, y0, y1, a, col):
    """translucent block box with solid edges"""
    d.rectangle([x0, y0, x1, y1], fill=C(col, 0.14 * a))
    d.line([(x0, y0), (x1, y0)], fill=C(col, a), width=3)
    d.line([(x0, y1), (x1, y1)], fill=C(col, a), width=3)

def draw_chart(d, t, mode, alpha=1.0, full=False):
    data = A if mode == "A" else B
    T = candle_times(mode)
    if full: t = 1e9
    a = alpha
    o8, h8, l8, c8 = data[OBI]
    zt, zb = py(h8), py(l8)
    if mode == "A":
        t_low, t_ob, t_zone, t_old, t_sw, t_brk, t_flip, t_tap = S(3, 0.42), S(4, 0.3), S(4, 0.6), S(5, 0.35), S(5, 0.85), S(7, 0.55), S(8, 0.45), S(9, 0.5)
        flip_name = "BREAKER"
    else:
        t_low, t_ob, t_zone, t_old, t_sw, t_brk, t_flip, t_tap = 1e9, 1e9, S(11, 0.55), S(11, 0.75), 1e9, 1e9, S(14, 0.3), S(14, 0.72)
        flip_name = "MITIGATION"
    # zone (behind candles), orange while it's a bearish OB, teal once it flips
    q = pr(t, t_zone, 0.45)
    if q > 0:
        xe = lerp(cx(OBI) + BW, X1 - 10, ease(q))
        k = pr(t, t_flip, 0.4)
        zone(d, cx(OBI) - BW / 2 - 8, xe, zt, zb, a * min(1, q * 2), mixc(ORANGE, TEAL, k))
    # old-low dashed level
    q = pr(t, t_old, 0.45)
    if q > 0 and not full:
        qq = a * (1 - pr(t, t_flip, 0.4)) if mode == "A" else a * (1 - pr(t, E(15), 0.3))
        if qq > 0:
            yl = py(OLD_LOW)
            dashed(d, cx(LOWI) - 20, lerp(cx(LOWI), cx(14), ease(q)), yl, C(ORANGE, qq))
            label(d, cx(1) + 10, yl - 15, "OLD LOW", C(WHITE, qq * pr(t, t_old + 0.2, 0.3)), 28)
    # candles
    for i in range(NC):
        if i == TAPI or (mode == "A" and i == SWI): continue
        p = pr(t, T[i], 0.22)
        if p <= 0: continue
        o, h, l, c = data[i]; e = ease(p)
        c2 = lerp(o, c, e); h2 = lerp(o, h, e); l2 = lerp(o, l, e)
        draw_candle(d, i, o, max(h2, o, c2), min(l2, o, c2), c2, a)
    if mode == "A" and t >= T[SWI]:
        draw_candle(d, SWI, *wick_state(t, *data[SWI], T[SWI], E(5) - T[SWI]), a)
    tap_dur = (S(9, 0.62) - T[TAPI]) if mode == "A" else (S(14, 0.78) - T[TAPI])
    if t >= T[TAPI]:
        draw_candle(d, TAPI, *wick_state(t, *data[TAPI], T[TAPI], tap_dur), a)
    # zone label (above the block)
    q = pr(t, t_zone + 0.3, 0.3)
    if q > 0:
        k = pr(t, t_flip, 0.35)
        if k < 1 and not full:
            label(d, cx(11) + 6, zt - 48, "BEARISH OB", C(WHITE, a * q * (1 - k)), 30)
        if k > 0 or full:
            label(d, cx(11) + 6, zt - 48, flip_name, C(TEAL, a * (1 if full else k)), 30)
    if full: return
    # chart A: the first low, the OB candle, the sweep, the break
    q = pr(t, t_low, 0.3)
    if q > 0:
        qq = a * q * (1 - pr(t, t_old, 0.3))
        if qq > 0:
            circle(d, cx(LOWI), py(data[LOWI][2]), 26, C(ORANGE, qq))
            label(d, cx(LOWI), py(data[LOWI][2]) + 36, "LOW", C(WHITE, qq), 30)
    q = pr(t, t_ob, 0.3)
    if q > 0:
        qq = a * q * (1 - pr(t, S(5, 0.0), 0.3))
        if qq > 0:
            circle(d, cx(OBI), (py(h8) + py(l8)) / 2, 52, C(ORANGE, qq))
            callout(d, cx(4), 470, cx(OBI) - 30, py(h8) - 6, ["LAST GREEN CANDLE", "BEFORE THE DROP"], qq)
    q = pr(t, t_sw, 0.3)
    if q > 0:
        qq = a * q * (1 - pr(t, t_flip, 0.35))
        if qq > 0:
            yw = py(data[SWI][2])
            circle(d, cx(SWI), yw, 28, C(ORANGE, qq))
            label(d, cx(SWI), yw + 38, "SWEEP", C(WHITE, qq), 30)
    q = pr(t, t_brk, 0.3)
    if q > 0:
        qq = a * q * (1 - pr(t, t_flip + 0.3, 0.3))
        if qq > 0:
            callout(d, cx(19) + 10, 455, cx(BRK) + 4, py(data[BRK][1]) - 6, ["CLOSED ABOVE", "THE BLOCK"], qq)
    # chart B: higher low
    if mode == "B":
        q = pr(t, S(13, 0.05), 0.3)
        if q > 0:
            qq = a * q * (1 - pr(t, S(14, 0.3), 0.3))
            if qq > 0:
                yh = py(data[12][2])
                circle(d, cx(12), yh, 28, C(ORANGE, qq))
                callout(d, cx(17), 930, cx(12) + 24, yh + 18, ["HIGHER LOW", "NO SWEEP"], qq)
    # tap
    q = pr(t, t_tap, 0.3)
    if q > 0:
        qq = a * q * (1 - pr(t, (E(10) if mode == "A" else E(15)), 0.3))
        if qq > 0:
            yt = py(data[TAPI][2])
            circle(d, cx(TAPI), yt, 26, C(ORANGE, qq))
            label(d, cx(TAPI), yt + 34, "TAP", C(WHITE, qq), 30)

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
SEC = [("BREAKER VS MITIGATION", 0, S(3) - 0.2), ("THE ORDER BLOCK", S(3) - 0.2, S(6) - 0.15),
       ("BREAKER BLOCK", S(6) - 0.15, S(11) - 0.15), ("MITIGATION BLOCK", S(11) - 0.15, S(16) - 0.15),
       ("HOW TO TRADE IT", S(16) - 0.15, S(20) - 0.15), ("FOLLOW FOR MORE", S(20) - 0.15, TOTAL + 1)]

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
    if t < S(2) + 0.4:  # hook: finished breaker chart
        a = pr(t, 0, 0.3) * (1 - pr(t, S(2), 0.35))
        if a > 0: draw_chart(d, t, "A", a, full=True)
    elif t < S(11):
        a = 1 - pr(t, S(11) - 0.35, 0.3)
        draw_chart(d, t, "A", a)
    else:
        a = 1.0
        if t >= S(16) - 0.2: a = 1 - 0.85 * pr(t, S(16) - 0.2, 0.4)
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
    emph(d, t, S(10, 0.1), E(10) + 0.25, "SWEEP, THEN BREAK = BREAKER", "IT'S A BUY", TEAL)
    emph(d, t, S(15, 0.45), E(15) + 0.25, "NO SWEEP, HIGHER LOW =", "MITIGATION BLOCK", TEAL)
    # how-to list
    if S(16) - 0.2 <= t < S(20) - 0.2:
        aa = 1 - pr(t, S(20) - 0.45, 0.25)
        items = [("1", "MARK THE LAST CANDLE", "BEFORE THE DROP", S(17, 0.0)),
                 ("2", "WAIT FOR A STRONG", "BREAK BACK ABOVE", S(18, 0.0)),
                 ("3", "BUY THE RETEST", "STOP BELOW THE BLOCK", S(19, 0.0))]
        for k, (n, l1, l2, ts) in enumerate(items):
            a = pr(t, ts, 0.25) * aa
            if a <= 0: continue
            y = 500 + k * 230 + (1 - ease(a)) * 30
            d.ellipse([110, y, 200, y + 90], outline=C(TEAL, a), width=5)
            fw = d.textbbox((0, 0), n, font=BLACK(54))
            d.text((155 - (fw[2] - fw[0]) / 2 - fw[0], y + 45 - (fw[3] - fw[1]) / 2 - fw[1]), n, font=BLACK(54), fill=C(TEAL, a))
            d.text((240, y + (0 if l2 else 18)), l1, font=XB(56), fill=C(WHITE, a))
            if l2: d.text((240, y + 66), l2, font=XB(56), fill=C(TEAL if k == 2 else DGREY, a))
    if t >= S(20) - 0.2:
        b = pr(t, S(20), 0.35)
        f = BLACK(140); s1, s2 = "RICARDO ", "FX"
        w = d.textlength(s1 + s2, font=f); x = (W - w) / 2; y = 600 + (1 - ease(b)) * 30
        d.text((x, y), s1, font=f, fill=C(WHITE, b)); d.text((x + d.textlength(s1, font=f), y), s2, font=f, fill=C(ORANGE, b))
        c = pr(t, S(20, 0.45), 0.3)
        s = "COMMENT \"BREAKER\" FOR PART 2"; fp = XB(46)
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
