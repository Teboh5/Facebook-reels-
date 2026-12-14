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
def ohlc(closes, o0, wick=0.35, over=None):
    """build candles from closes; over = {i: (h, l)} explicit extremes"""
    out, o = [], o0
    for k, c in enumerate(closes):
        h = max(o, c) + wick * (0.6 + 0.4 * ((k * 7) % 3) / 2); l = min(o, c) - wick * (0.6 + 0.4 * ((k * 5) % 3) / 2)
        if over and k in over: h, l = over[k]
        out.append((o, h, l, c)); o = c
    return out

# scene 1: the seesaw (DXY up -> gold down, DXY down -> gold up)
D1 = ohlc([100.3, 100.1, 100.9, 101.6, 101.3, 102.4, 103.1, 104.0, 103.5, 103.8, 102.7, 102.0, 102.3, 101.2, 100.5, 99.8], 100.0)
G1 = ohlc([103.8, 104.0, 103.1, 102.6, 102.9, 101.7, 101.0, 100.1, 100.6, 100.2, 101.3, 102.1, 101.8, 103.0, 103.6, 104.4], 104.0)
# scene 2: DXY sweeps equal highs + breaks structure, gold launches from buy zone
D2 = ohlc([100.8, 101.5, 101.2, 102.2, 103.0, 103.8, 103.2, 102.4, 103.1, 103.9, 103.6, 103.4, 102.8, 101.6, 101.0, 101.3, 100.4, 99.8], 100.0,
          over={5: (104.2, 102.9), 7: (103.3, 102.0), 9: (104.2, 102.9), 11: (104.9, 103.1)})
G2 = ohlc([103.2, 102.5, 102.8, 101.8, 101.0, 100.4, 100.9, 100.6, 100.2, 100.5, 100.3, 100.5, 101.4, 102.6, 103.4, 103.1, 104.2, 105.0], 104.0,
          over={8: (100.8, 99.9), 10: (100.7, 99.9)})
SWI = 11
# scene 3: fear day, both rally
D3 = ohlc([100.4, 100.2, 101.0, 101.6, 101.4, 102.3, 102.9, 102.6, 103.5, 104.1, 103.9, 104.8], 100.0)
G3 = ohlc([100.5, 100.3, 101.1, 101.8, 101.5, 102.5, 103.0, 102.8, 103.7, 104.3, 104.0, 105.0], 100.0)

X0, X1 = 70, 1010
PANEL = {"D": (470, 690), "G": (820, 1040)}   # y_top, y_bottom of each panel
def geom(n):
    step = (X1 - X0) / n
    return (lambda i: X0 + step * (i + 0.5)), step * 0.58
def mk_py(data, key):
    lo = min(c[2] for c in data); hi = max(c[1] for c in data)
    y0, y1 = PANEL[key]
    return lambda p: y1 - (p - lo) / (hi - lo) * (y1 - y0)

def ctimes(scene):
    """appear time per candle for (DXY, gold)"""
    TD, TG = {}, {}
    if scene == 1:
        for i in range(0, 2): TD[i] = lerp(S(4, 0.2), S(4, 0.8), i)
        for i in range(2, 8): TD[i] = lerp(S(5, 0.3), E(5) - 0.15, (i - 2) / 5)
        for i in range(8, 16): TD[i] = lerp(S(6, 0.1), E(6) - 0.15, (i - 8) / 7)
        TG = dict(TD)
    elif scene == 2:
        for i in range(0, 5): TD[i] = lerp(S(8, 0.05), E(8) - 0.2, i / 4)
        for i in range(5, 11): TD[i] = lerp(S(9, 0.0), E(9) - 0.3, (i - 5) / 5)
        TG = dict(TD)
        TD[SWI] = S(10, 0.25); TG[SWI] = S(10, 0.25)
        TD[12] = S(10, 0.62); TD[13] = S(10, 0.78)
        for i in range(14, 18): TD[i] = lerp(S(12, 0.0), S(12, 0.35), (i - 14) / 3)
        for i in range(12, 18): TG[i] = lerp(S(12, 0.05), S(12, 0.6), (i - 12) / 5)
    else:
        for i in range(0, 6): TD[i] = lerp(S(13, 0.1), E(13) - 0.1, i / 5)
        for i in range(6, 12): TD[i] = lerp(S(14, 0.0), S(14, 0.55), (i - 6) / 5)
        TG = dict(TD)
    return TD, TG

def draw_candle(d, x, bw, py, o, h, l, c, a):
    col = C(TEAL if c >= o else RED, a)
    d.line([(x, py(h)), (x, py(l))], fill=col, width=4)
    y1, y2 = sorted([py(o), py(c)])
    if y2 - y1 < 4: y2 = y1 + 4
    d.rectangle([x - bw / 2, y1, x + bw / 2, y2], fill=col)

def dashed(d, x0, x1, y, col, w=4, dash=16, gap=10):
    x = x0
    while x < x1:
        d.line([(x, y), (min(x + dash, x1), y)], fill=col, width=w); x += dash + gap

def vdashed(d, x, y0, y1, col, w=3, dash=12, gap=10):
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

def panel_labels(d, a, usd_hi):
    """DXY / XAUUSD tags at the top-left of each panel"""
    if a <= 0: return
    f = XB(34); fs = BOLD(24)
    d.text((X0, PANEL["D"][0] - 62), "DXY", font=f, fill=C(WHITE, a))
    d.text((X0 + d.textlength("DXY  ", font=f), PANEL["D"][0] - 54), "US DOLLAR", font=fs, fill=C(DGREY, a))
    y = PANEL["G"][0] - 62
    d.text((X0, y), "XAU", font=f, fill=C(WHITE, a))
    d.text((X0 + d.textlength("XAU", font=f), y), "USD", font=f, fill=C(lerp_col(WHITE, ORANGE, usd_hi), a))
    d.text((X0 + d.textlength("XAUUSD  ", font=f), y + 8), "GOLD", font=fs, fill=C(DGREY, a))
    if usd_hi > 0:
        x0 = X0 + d.textlength("XAU", font=f); x1 = X0 + d.textlength("XAUUSD", font=f)
        d.ellipse([x0 - 14, y - 10, x1 + 14, y + 52], outline=C(ORANGE, a * usd_hi), width=4)

def lerp_col(c1, c2, t): return tuple(int(lerp(p, q, clamp(t))) for p, q in zip(c1, c2))

def grow(o, h, l, c, p):
    e = ease(p); c2 = lerp(o, c, e); h2 = lerp(o, h, e); l2 = lerp(o, l, e)
    return o, max(h2, o, c2), min(l2, o, c2), c2

def sweep_state(t, t0, dur, cndl):
    o, h, l, c = cndl
    p = clamp((t - t0) / dur)
    if p < 0.5: cur = lerp(o, h, ease(p / 0.5)); hi = cur
    else: cur = lerp(h, c, ease((p - 0.5) / 0.5)); hi = h
    return o, max(hi, o), min(l if p > 0.6 else o, cur), cur

def draw_scene(d, t, scene, alpha=1.0, full=False):
    DD, GG = {1: (D1, G1), 2: (D2, G2), 3: (D3, G3)}[scene]
    n = len(DD); cx, bw = geom(n)
    pyD, pyG = mk_py(DD, "D"), mk_py(GG, "G")
    TD, TG = ctimes(scene)
    if full: t = 1e9
    a = alpha
    # translucent zone (scene 2, gold buy zone) drawn under candles
    if scene == 2:
        q = pr(t, S(11, 0.15), 0.4)
        if q > 0:
            y0, y1 = pyG(100.9), pyG(99.9)
            xe = lerp(cx(4), X1 - 10, ease(q))
            zone = C((14, 90, 74), a * q)
            d.rectangle([cx(4) - 10, y0, xe, y1], fill=zone)
            d.rectangle([cx(4) - 10, y0, xe, y1], outline=C(TEAL, a * q), width=3)
    for data, T, py in ((DD, TD, pyD), (GG, TG, pyG)):
        for i in range(n):
            p = pr(t, T[i], 0.22)
            if p <= 0: continue
            if scene == 2 and data is DD and i == SWI:
                o, h, l, c = sweep_state(t, T[i], 1.1, data[i])
            else:
                o, h, l, c = grow(*data[i], p)
            draw_candle(d, cx(i), bw, py, o, h, l, c, a)
    # --- annotations ---
    if scene == 1 and not full:
        for ci, ts, lD, lG in ((7, E(5) - 0.05, "DXY HIGH", "GOLD LOW"), (15, E(6) - 0.05, "DXY LOW", "GOLD HIGH")):
            q = pr(t, ts, 0.3) * (1 - pr(t, S(8) - 0.5, 0.3))
            if q <= 0: continue
            hiD = ci == 7
            yd = pyD(DD[ci][1] if hiD else DD[ci][2]); yg = pyG(GG[ci][2] if hiD else GG[ci][1])
            circle(d, cx(ci), yd, 26, C(ORANGE, a * q)); circle(d, cx(ci), yg, 26, C(ORANGE, a * q))
            vdashed(d, cx(ci), yd + 30, yg - 30, C(ORANGE, a * q * 0.8))
            lx = cx(ci) + (-140 if ci == 15 else 140)
            label(d, lx, yd - 16, lD, C(WHITE, a * q), 28)
            label(d, lx, yg - 16, lG, C(WHITE, a * q), 28)
    if scene == 2 and not full:
        lvl = 104.2; yl = pyD(lvl)
        # equal highs
        q = pr(t, S(10, 0.0), 0.5)
        if q > 0:
            xe = lerp(cx(5), X1 - 10, ease(q))
            dashed(d, cx(5), xe, yl, C(ORANGE, a))
            label(d, cx(7) + 10, yl - 44, "EQUAL HIGHS", C(WHITE, a * pr(t, S(10, 0.1), 0.3)), 28)
        # sweep circle
        q = pr(t, S(10, 0.4), 0.3)
        if q > 0:
            yw = pyD(104.9)
            circle(d, cx(SWI), yw, 26, C(ORANGE, a * q))
            label(d, cx(SWI) + 120, yw - 18, "SWEEP", C(WHITE, a * q), 30)
        # break of structure under the pullback low
        q = pr(t, S(10, 0.8), 0.4)
        if q > 0:
            yb = pyD(102.0)
            xe = lerp(cx(7), cx(13) + 30, ease(q))
            dashed(d, cx(7), xe, yb, C(ORANGE, a))
            label(d, (cx(7) + cx(10)) / 2, yb + 12, "BOS", C(WHITE, a * pr(t, S(10, 0.9), 0.3)), 30)
        # buy zone label
        q = pr(t, S(11, 0.3), 0.3)
        if q > 0:
            q *= 1 - pr(t, S(12, 0.4), 0.3)
            if q > 0: label(d, cx(7), pyG(99.9) + 10, "BUY ZONE", C(TEAL, a * q), 28)
        # gold launches callout
        q = pr(t, S(12, 0.55), 0.3) * (1 - pr(t, S(13) - 0.4, 0.3))
        if q > 0:
            callout(d, cx(9), PANEL["G"][0] - 4, cx(15) - 20, pyG(103.6), ["GOLD", "BREAKS UP"], a * q)
    if scene == 3 and not full and t < S(16) - 0.2:
        q = pr(t, S(14, 0.6), 0.3)
        if q > 0:
            ci = n - 1
            yd, yg = pyD(DD[ci][1]), pyG(GG[ci][1])
            circle(d, cx(ci), yd, 26, C(ORANGE, a * q)); circle(d, cx(ci), yg, 26, C(ORANGE, a * q))
            label(d, cx(ci) - 150, yd - 16, "DXY UP", C(WHITE, a * q), 28)
            label(d, cx(ci) - 150, yg - 16, "GOLD UP", C(WHITE, a * q), 28)
        q = pr(t, S(14, 0.0), 0.3)
        if q > 0:
            label(d, 560, PANEL["D"][0] - 58, "FEAR DAY", C(RED, a * q), 30)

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
SEC = [("GOLD VS THE DOLLAR", 0, S(3) - 0.2), ("THE SEESAW", S(3) - 0.2, S(8) - 0.15),
       ("THE SETUP", S(8) - 0.15, S(13) - 0.15), ("THE EXCEPTION", S(13) - 0.15, S(16) - 0.15),
       ("HOW TO TRADE IT", S(16) - 0.15, S(19) - 0.15), ("FOLLOW FOR MORE", S(19) - 0.15, TOTAL + 1)]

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
    if t < S(2) + 0.4:  # hook: full scene 1 preview
        a = pr(t, 0, 0.3) * (1 - pr(t, S(2), 0.35))
        if a > 0: draw_scene(d, t, 1, a, full=True); panel_labels(d, a, 0)
    elif t < S(8):
        a = pr(t, S(2) + 0.4, 0.3) * (1 - pr(t, S(8) - 0.35, 0.3))
        draw_scene(d, t, 1, a)
        uh = pr(t, S(3, 0.1), 0.3) * (1 - pr(t, S(5), 0.4))
        panel_labels(d, a, uh)
        if uh > 0:
            f = XB(34); ux = X0 + (d.textlength("XAU", font=f) + d.textlength("XAUUSD", font=f)) / 2
            callout(d, 540, 600, ux + 30, PANEL["G"][0] - 76, ["GOLD IS PRICED", "IN US DOLLARS"], a * uh)
    elif t < S(13):
        a = pr(t, S(8), 0.25) * (1 - pr(t, S(13) - 0.35, 0.3))
        draw_scene(d, t, 2, a); panel_labels(d, a, 0)
        q = pr(t, S(9, 0.6), 0.3) * (1 - pr(t, S(10, 0.1), 0.3))   # "open the DXY chart"
        if q > 0:
            w = d.textlength("DXY", font=XB(34))
            d.ellipse([X0 - 16, PANEL["D"][0] - 72, X0 + w + 16, PANEL["D"][0] - 8], outline=C(ORANGE, a * q), width=4)
    else:
        a = pr(t, S(13), 0.25)
        if t >= S(16) - 0.2: a = 1 - 0.85 * pr(t, S(16) - 0.2, 0.4)
        if t >= S(19) - 0.2: a = 0.15 * (1 - pr(t, S(19) - 0.2, 0.3))
        if a > 0:
            draw_scene(d, t, 3, a)
            if t < S(16): panel_labels(d, a * (1 - pr(t, S(16) - 0.2, 0.2)), 0)
    # glow
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(arr + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    # overlays
    draw_title(d, t)
    emph(d, t, S(7, 0.1), E(7) + 0.3, "MOST OF THE TIME", "THEY MOVE OPPOSITE", ORANGE)
    emph(d, t, S(12, 0.55), E(12) + 0.3, "DOLLAR BREAKS DOWN", "GOLD IS A BUY", TEAL)
    emph(d, t, S(15, 0.2), E(15) + 0.3, "MOVING TOGETHER?", "NO TRADE", RED)
    # how-to list
    if S(16) - 0.2 <= t < S(19) - 0.2:
        aa = 1 - pr(t, S(19) - 0.45, 0.25)
        items = [("1", "MARK YOUR", "GOLD SETUP", S(16, 0.1)),
                 ("2", "CHECK THE DXY", "FOR CONFIRMATION", S(17, 0.0)),
                 ("3", "NO CONFIRMATION?", "NO TRADE", S(18, 0.0))]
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
        s = "COMMENT \"GOLD\" FOR PART 2"; fp = XB(46)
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
