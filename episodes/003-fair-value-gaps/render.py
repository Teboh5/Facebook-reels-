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
# Bullish FVG: slow drift down, 3-candle displacement up (C1, C2, C3), gap between C1 high and C3 low,
# pullback fills the gap (FILLI) and price rallies to new highs.
A = [(40,40.8,38.5,39),(39,39.5,37.5,38),(38,38.8,36.8,38.3),(38.3,38.6,36.5,37),(37,37.4,35.2,35.6),
     (35.6,36.4,34.8,36),(36,36.2,34,34.4),(34.4,34.8,32.8,33.2),
     (33.2,33.8,32.2,33.4),(33.4,40.5,33,40),(40,42,37.5,41.5),
     (41.5,43,40.8,42.6),(42.6,43.2,41,41.4),(41.4,41.8,39,39.4),
     (39.4,40.3,35,40.1),
     (40.1,42.2,39.6,41.9),(41.9,44,41.4,43.6),(43.6,45.6,43.1,45.3),(45.3,47.2,44.9,46.9),(46.9,48.3,46.4,48)]
C1, C2, C3, FILLI = 8, 9, 10, 14
MIRROR = 79.5  # bearish chart = price mirrored (colors follow the mirrored direction)
B = [(MIRROR - o, MIRROR - l, MIRROR - h, MIRROR - c) for o, h, l, c in A]
NC = len(A)
X0, X1 = 70, 1010
STEP = (X1 - X0) / NC; BW = STEP * 0.58
def cx(i): return X0 + STEP * (i + 0.5)
def py(p):
    lo, hi = 30.5, 49.5
    return 1050 - (p - lo) / (hi - lo) * (1050 - 440)

def candle_times(mode):
    T = {}
    if mode == "A":
        for i in range(0, 8): T[i] = lerp(S(3), E(3) - 0.2, i / 7)
        T[C1] = S(4, 0.1); T[C2] = S(4, 0.4); T[C3] = S(4, 0.62)
        for i in range(11, 14): T[i] = lerp(S(8, 0.3), E(8) - 0.1, (i - 11) / 2)
        T[FILLI] = S(9, 0.05)
        for i in range(15, 20): T[i] = lerp(S(10, 0.15), E(10) - 0.1, (i - 15) / 4)
    else:
        for i in range(0, 8): T[i] = lerp(S(13, 0.0), E(13), i / 7)
        T[C1] = S(14, 0.0); T[C2] = S(14, 0.12); T[C3] = S(14, 0.24)
        for i in range(11, 14): T[i] = lerp(S(15, 0.0), S(15, 0.45), (i - 11) / 2)
        T[FILLI] = S(15, 0.5)
        for i in range(15, 20): T[i] = lerp(S(16, 0.0), S(16, 0.4), (i - 15) / 4)
    return T

def tap_state(t, o, h, l, c, t0, dur, bull=True):
    """wick runs into the gap first (down for bull, up for bear), then the candle closes strong"""
    p = clamp((t - t0) / dur)
    tgt = l if bull else h
    if p < 0.5: cur = lerp(o, tgt, ease(p / 0.5)); ext = cur
    else: cur = lerp(tgt, c, ease((p - 0.5) / 0.5)); ext = tgt
    if bull: return o, max(o, cur), min(ext, cur), cur
    return o, max(ext, cur), min(o, cur), cur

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

def zone_fill(d, x0, x1, y0, y1, a):
    """translucent gap box (edges are the dashed levels)"""
    d.rectangle([x0, y0, x1, y1], fill=C(ORANGE, 0.14 * a))

def draw_chart(d, t, mode, alpha=1.0, full=False):
    data = A if mode == "A" else B
    T = candle_times(mode)
    if full: t = 1e9
    a = alpha
    bull = mode == "A"
    # gap edges: C1 high and C3 low (bull) / C1 low and C3 high (bear)
    e1 = data[C1][1] if bull else data[C1][2]
    e3 = data[C3][2] if bull else data[C3][1]
    y1, y3 = py(e1), py(e3)
    zt, zb = min(y1, y3), max(y1, y3)
    gx0 = cx(C1) - BW / 2 - 6
    if bull:
        t_lv1, t_lv3, t_zone, t_lab, t_fill, t_new = S(5, 0.05), S(5, 0.55), S(6, 0.1), S(7, 0.0), S(9, 0.55), S(10, 0.7)
    else:
        t_lv1, t_lv3, t_zone, t_lab, t_fill, t_new = S(14, 0.45), S(14, 0.45), S(14, 0.45), S(14, 0.6), S(15, 0.8), 1e9
    # gap box + dashed edges, behind the candles
    q = pr(t, t_zone, 0.4)
    if q > 0:
        zone_fill(d, gx0, lerp(gx0 + 40, X1 - 10, ease(q)), zt, zb, a * min(1, q * 2))
    for tl, yy in ((t_lv1, y1), (t_lv3, y3)):
        q = pr(t, tl, 0.45)
        if q > 0: dashed(d, gx0, lerp(gx0 + 20, X1 - 10, ease(q)), yy, C(ORANGE, a))
    # candles
    for i in range(NC):
        if i == FILLI: continue
        p = pr(t, T[i], 0.22)
        if p <= 0: continue
        o, h, l, c = data[i]; e = ease(p)
        c2 = lerp(o, c, e); h2 = lerp(o, h, e); l2 = lerp(o, l, e)
        draw_candle(d, i, o, max(h2, o, c2), min(l2, o, c2), c2, a)
    f0 = T[FILLI]; fdur = (E(9) - f0) if bull else (E(15) - f0)
    if t >= f0:
        draw_candle(d, FILLI, *tap_state(t, *data[FILLI], f0, fdur, bull), a)
    if not full:
        # "huge move" callout
        if bull:
            ca = a * pr(t, S(4, 0.55), 0.3) * (1 - pr(t, S(5) - 0.1, 0.3))
            if ca > 0: callout(d, cx(4), 520, cx(C2) - 24, py(38), ["HUGE BULLISH", "MOVE"], ca)
        # candle numbers 1 2 3
        tn = S(4, 0.75) if bull else S(14, 0.35)
        qn = a * pr(t, tn, 0.3) * (1 - pr(t, (S(8) if bull else E(14)), 0.3))
        if qn > 0:
            ny = (py(31.6) if bull else py(MIRROR - 31.6) - 42)
            for k, ci in enumerate((C1, C2, C3)):
                label(d, cx(ci), ny, str(k + 1), C(WHITE, qn), 30)
        # circles on C1 high / C3 low (bull only, spelled out in the voice)
        if bull:
            for tl, ci, yy in ((t_lv1, C1, y1), (t_lv3, C3, y3)):
                qq = a * pr(t, tl, 0.3) * (1 - pr(t, S(7, 0.3), 0.3))
                if qq > 0: circle(d, cx(ci), yy, 26, C(ORANGE, qq))
            qq = a * pr(t, t_lv1, 0.3) * (1 - pr(t, S(6, 0.1), 0.3))
            if qq > 0: callout(d, cx(3), 975, cx(C1) - 22, y1 + 14, ["CANDLE 1", "HIGH"], qq)
            qq = a * pr(t, t_lv3, 0.3) * (1 - pr(t, S(6, 0.1), 0.3))
            if qq > 0: callout(d, cx(15), 560, cx(C3) + 22, y3 - 20, ["CANDLE 3", "LOW"], qq)
            # "price never traded here"
            qq = a * pr(t, S(6, 0.45), 0.3) * (1 - pr(t, S(8, 0.2), 0.3))
            if qq > 0: callout(d, cx(15), 560, cx(12), (zt + zb) / 2 - 6, ["PRICE NEVER", "TRADED HERE"], qq)
    # gap label inside the box
    q = 1 if full else pr(t, t_lab, 0.3)
    if q > 0:
        label(d, (cx(FILLI) + X1) / 2 + 14, (zt + zb) / 2 - 15, "FAIR VALUE GAP" if bull else "BEARISH FVG", C(WHITE, a * q), 24, XB(24))
    if not full:
        # fill
        q = pr(t, t_fill, 0.3)
        if q > 0:
            yt = py(data[FILLI][2] if bull else data[FILLI][1])
            qq = a * q * (1 - pr(t, (E(11) + 0.2) if bull else 1e9, 0.3))
            if qq > 0:
                circle(d, cx(FILLI), yt, 28, C(ORANGE, qq))
                label(d, cx(FILLI), (yt + 56) if bull else (yt - 96), "FILLED", C(WHITE, qq), 30)
        if bull:
            ca = a * pr(t, S(11, 0.05), 0.3) * (1 - pr(t, E(11) + 0.2, 0.3))
            if ca > 0: callout(d, cx(6), 560, cx(FILLI) - 24, py(37), ["MAGNET,", "THEN LAUNCHPAD"], ca)
        q = pr(t, t_new, 0.3)
        if q > 0:
            label(d, cx(17), py(48.3) - 66, "NEW HIGHS", C(WHITE, a * q), 30)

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
SEC = [("FAIR VALUE GAPS", 0, S(3) - 0.2), ("THE BULLISH FVG", S(3) - 0.2, S(8) - 0.15),
       ("THE FILL", S(8) - 0.15, S(13) - 0.15), ("THE BEARISH FVG", S(13) - 0.15, S(17) - 0.15),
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
    emph(d, t, S(12, 0.15), E(12) + 0.3, "PRICE FILLS A BULLISH FVG", "IT'S A BUY", TEAL)
    emph(d, t, S(16, 0.4), E(16) + 0.25, "PRICE FILLS A BEARISH FVG", "IT'S A SELL", RED)
    # how-to list
    if S(17) - 0.2 <= t < S(20) - 0.2:
        aa = 1 - pr(t, S(20) - 0.45, 0.25)
        items = [("1", "FIND THE FAST MOVE", "", S(17, 0.6)),
                 ("2", "MARK CANDLE 1 TO 3", "THE GAP", S(18, 0.0)),
                 ("3", "WAIT FOR THE FILL", "STOP BEYOND THE GAP", S(19, 0.0))]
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
        s = "COMMENT \"GAP\" FOR PART 2"; fp = XB(46)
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
