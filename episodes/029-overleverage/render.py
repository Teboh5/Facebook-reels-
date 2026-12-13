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
# EURUSD buy. 1 price unit = 10 pips. Entry 31, dip to 26 (-50 pips), rally to 46 (+150 pips).
A = [(20,22.5,19.5,22),(22,25,21.5,24.5),(24.5,25,23,23.5),(23.5,27.5,23,27),(27,30.5,26.5,30),
     (30,32.5,29.5,32),(32,32.5,29,29.5),(29.5,30,25.5,26.2),(26.2,29,25.8,28.6),(28.6,31.4,28.2,31),
     (31,31.4,29,29.3),(29.3,29.8,27.4,27.8),(27.8,28.4,26,26.6),(26.6,28.8,26.3,28.5),
     (28.5,32,28,31.6),(31.6,35,31,34.5),(34.5,35.5,33,33.6),(33.6,38.5,33.2,38),(38,41.5,37.5,41),
     (41,42,39.5,40.2),(40.2,44.5,40,44),(44,46.5,43.5,46)]
HLI, ENI, LOWI = 7, 9, 12     # higher low, entry candle, dip low candle
ENTRY, DIPLOW, TOP = 31, 26, 46
NC = len(A)
X0, X1 = 70, 1010
STEP = (X1 - X0) / NC; BW = STEP * 0.58
def cx(i): return X0 + STEP * (i + 0.5)
def py(p):
    lo, hi = 18, 47.5
    return 1060 - (p - lo) / (hi - lo) * (1060 - 560)

def candle_times(mode):
    T = {}
    if mode == "A":
        for i in range(0, 10): T[i] = lerp(S(7, 0.0), S(7, 0.7), i / 9)
        for i in range(10, 13): T[i] = lerp(S(8, 0.55), E(8) - 0.25, (i - 10) / 2)
        T[13] = S(12, 0.0)
        for i in range(14, NC): T[i] = lerp(S(12, 0.08), S(12, 0.5), (i - 14) / (NC - 15))
    else:
        for i in range(0, 10): T[i] = lerp(S(14, 0.0), S(14, 0.35), i / 9)
        for i in range(10, 13): T[i] = lerp(S(15, 0.0), S(15, 0.35), (i - 10) / 2)
        T[13] = S(16, 0.0)
        for i in range(14, NC): T[i] = lerp(S(16, 0.05), S(16, 0.6), (i - 14) / (NC - 15))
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

def vbracket(d, x, y0, y1, col, w=4, tick=12):
    d.line([(x, y0), (x, y1)], fill=col, width=w)
    d.line([(x - tick, y0), (x + tick, y0)], fill=col, width=w)
    d.line([(x - tick, y1), (x + tick, y1)], fill=col, width=w)

def price_at(t, T):
    """latest live close of the chart (for the P/L counter)"""
    p = ENTRY
    for i in range(ENI + 1, NC):
        q = pr(t, T[i], 0.22)
        if q <= 0: break
        o, h, l, c = A[i]
        p = lerp(o, l if i == LOWI else c, ease(q))
    return p

def draw_chart(d, t, mode, a=1.0):
    T = candle_times(mode)
    dead = mode == "A" and t >= S(11, 0.45)      # margin called: later candles drawn dim
    for i in range(NC):
        p = pr(t, T[i], 0.22)
        if p <= 0: continue
        o, h, l, c = A[i]; e = ease(p)
        c2 = lerp(o, c, e); h2 = lerp(o, h, e) if h > o else o; l2 = lerp(o, l, e)
        ca = a * (0.45 if (mode == "A" and i > LOWI) else 1.0)
        draw_candle(d, i, o, max(h2, o, c2), min(l2, o, c2), c2, ca)
    ye = py(ENTRY)
    # higher low
    t_hl = S(7, 0.75) if mode == "A" else S(14, 0.3)
    q = pr(t, t_hl, 0.3) * (1 - pr(t, S(8, 0.5) if mode == "A" else S(15, 0.0), 0.3))
    if q > 0:
        circle(d, cx(HLI), py(A[HLI][2]) + 4, 28, C(ORANGE, a * q))
        label(d, cx(HLI) - 30, py(A[HLI][2]) + 40, "HIGHER LOW", C(WHITE, a * q), 30)
    # entry line
    t_en = S(8, 0.0) if mode == "A" else S(14, 0.4)
    q = pr(t, t_en, 0.45)
    if q > 0:
        x0 = cx(ENI) - 30; xe = lerp(x0, X1, ease(q))
        dashed(d, x0, xe, ye, C(TEAL, a))
        label(d, X1 - 70, ye - 46, "ENTRY", C(TEAL, a * pr(t, t_en + 0.1, 0.3)), 32)
    # -50 pips bracket
    t_dp = S(9, 0.0) if mode == "A" else S(15, 0.4)
    t_dp_end = S(12, 0.0) if mode == "A" else S(16, 0.0)
    q = pr(t, t_dp, 0.3) * (1 - pr(t, t_dp_end - 0.2, 0.3))
    if q > 0:
        xb = cx(LOWI) + 70
        vbracket(d, xb, ye, py(DIPLOW), C(RED, a * q))
        d.text((xb + 22, (ye + py(DIPLOW)) / 2 - 22), "-50 PIPS", font=BLACK(40), fill=C(RED, a * q))
        if mode == "A":
            ca = a * pr(t, S(9, 0.3), 0.3) * (1 - pr(t, S(10, 0.1), 0.3))
            if ca > 0:
                callout(d, cx(16) + 20, py(DIPLOW) + 50, cx(LOWI) + 14, py(DIPLOW) + 8, ["A NORMAL", "PULLBACK"], ca)
    # +150 pips bracket (after the rally)
    t_up = S(12, 0.55) if mode == "A" else S(16, 0.65)
    t_up_end = S(14) - 0.4 if mode == "A" else S(18) - 0.3
    q = pr(t, t_up, 0.3) * (1 - pr(t, t_up_end, 0.3))
    if q > 0:
        xb = (cx(13) + cx(14)) / 2
        dashed(d, cx(ENI) - 30, cx(NC - 1), ye, C(TEAL, a * 0.6 * q))
        dashed(d, cx(16), cx(NC - 1) + 20, py(TOP), C(ORANGE, a * q))
        vbracket(d, xb, py(TOP), ye, C(ORANGE, a * q), tick=8)
        d.text((xb - 20 - d.textlength("+150", font=BLACK(44)), (ye + py(TOP)) / 2 - 50), "+150", font=BLACK(44), fill=C(ORANGE, a * q))
        d.text((xb - 20 - d.textlength("PIPS", font=BLACK(44)), (ye + py(TOP)) / 2 + 2), "PIPS", font=BLACK(44), fill=C(ORANGE, a * q))
        if mode == "A":
            ca = a * pr(t, S(12, 0.8), 0.3) * (1 - pr(t, S(13, 0.3), 0.3))
            if ca > 0:
                callout(d, cx(17) + 10, py(DIPLOW) + 40, cx(15), py(31) + 18, ["...BUT YOU'RE", "ALREADY OUT"], ca)

def pnl_panel(d, t, mode, a):
    """account / P&L panel under the title"""
    T = candle_times(mode)
    q = a * pr(t, S(8, 0.1) if mode == "A" else S(14, 0.4), 0.3)
    if q <= 0: return
    per = 100.0 if mode == "A" else 1.0           # $ per 10 pips (per price unit)
    pnl = (price_at(t, T) - ENTRY) * per
    if mode == "A" and t >= S(11, 0.45): pnl = -500
    if mode == "A" and pnl < -500: pnl = -500
    bal = 500 + pnl
    name, sub = ("1 LOT", "$10 / PIP") if mode == "A" else ("0.01 LOTS", "$0.10 / PIP")
    d.text((90, 392), name, font=BLACK(50), fill=C(ORANGE, q))
    d.text((90, 452), sub, font=XB(28), fill=C(DGREY, q))
    s = ("+$" if pnl > 0.05 else "-$" if pnl < -0.05 else "$") + f"{abs(pnl):.0f}"
    col = TEAL if pnl > 0.05 else RED if pnl < -0.05 else WHITE
    f = BLACK(64); d.text((990 - d.textlength(s, font=f), 384), s, font=f, fill=C(col, q))
    f2 = XB(26); s2 = f"ACCOUNT ${bal:.0f}"
    d.text((990 - d.textlength(s2, font=f2), 458), s2, font=f2, fill=C(DGREY, q))
    # balance bar
    bx0, bx1, by = 90, 990, 502
    d.rounded_rectangle([bx0, by, bx1, by + 22], radius=11, outline=C(GREY, q), width=2)
    if bal > 1:
        bc = TEAL if bal >= 490 else ORANGE if bal > 150 else RED
        d.rounded_rectangle([bx0 + 4, by + 4, max(bx0 + 24, lerp(bx0 + 4, bx1 - 4, min(1, bal / 520))), by + 18], radius=7, fill=C(bc, q))

# ---------------- scenes (non-chart) ----------------
def big(d, x, y, s, col, size):
    f = BLACK(size); w = d.textlength(s, font=f); d.text((x - w / 2, y), s, font=f, fill=col)

def scene_hook(d, t):
    a = pr(t, 0.1, 0.3) * (1 - pr(t, S(2, 0.3), 0.35))
    if a <= 0: return
    label(d, W / 2, 450, "ACCOUNT BALANCE", C(DGREY, a), 36)
    p = ease(pr(t, S(0, 0.2), E(0) - S(0, 0.2)))
    bal = int(round(lerp(500, 0, p)))
    col = tuple(int(lerp(w, r, p)) for w, r in zip(WHITE, RED))
    big(d, W / 2, 510, f"${bal}", C(col, a), 210)
    q = pr(t, 0.2, 0.4)
    d.rounded_rectangle([170, 790, 910, 840], radius=25, outline=C(GREY, a * q), width=3)
    xw = lerp(170, 910, bal / 500)
    if q > 0 and bal > 0: d.rounded_rectangle([176, 796, max(200, xw - 6), 834], radius=19, fill=C(col, a * q))
    q = pr(t, S(1, 0.05), 0.3)
    if q > 0:
        s = "NOT THE STRATEGY"; f = XB(44); w = d.textlength(s, font=f)
        d.text((W / 2 - w / 2, 900), s, font=f, fill=C(DGREY, a * q))
        k = ease(pr(t, S(1, 0.3), 0.25))
        if k > 0: d.line([(W / 2 - w / 2 - 10, 928), (lerp(W / 2 - w / 2 - 10, W / 2 + w / 2 + 10, k), 928)], fill=C(RED, a * q), width=6)
    q = pr(t, S(1, 0.6), 0.3)
    if q > 0: big(d, W / 2, 975 + (1 - ease(q)) * 20, "OVERLEVERAGE", C(ORANGE, a * q), 96)

def scene_lev(d, t):
    a = pr(t, S(3, 0.0), 0.3) * (1 - pr(t, E(4) + 0.02, 0.25))
    if a > 0:
        q = pr(t, S(3, 0.5), 0.3) * a
        label(d, W / 2, 450, "YOUR BROKER'S LEVERAGE", C(DGREY, a), 40)
        if q > 0: big(d, W / 2, 520 + (1 - ease(q)) * 20, "1:500", C(TEAL, q), 230)
        q = pr(t, S(4, 0.25), 0.3) * a
        if q > 0:
            f = BLACK(84); s1, s2, s3 = "$500", "  →  ", "1 FULL LOT"
            w = d.textlength(s1 + s2 + s3, font=f); x = (W - w) / 2; y = 860
            d.text((x, y), s1, font=f, fill=C(WHITE, q)); x += d.textlength(s1, font=f)
            d.text((x, y), s2, font=f, fill=C(DGREY, q)); x += d.textlength(s2, font=f)
            d.text((x, y), s3, font=f, fill=C(ORANGE, q * pr(t, S(4, 0.7), 0.3)))
    a = pr(t, S(5, 0.0), 0.3) * (1 - pr(t, E(6) + 0.0, 0.25))
    if a > 0:
        q = pr(t, S(5, 0.4), 0.3) * a * (1 - 0.6 * pr(t, S(6, 0.05), 0.3))
        if q > 0:
            big(d, W / 2, 470, "BIGGER SIZE =", C(WHITE, q), 92)
            big(d, W / 2, 580, "BIGGER PROFITS?", C(TEAL, q * pr(t, S(5, 0.65), 0.3)), 92)
        q = pr(t, S(6, 0.15), 0.3) * a
        if q > 0:
            label(d, W / 2, 740, "EURUSD", C(DGREY, q), 40)
            y = 810
            d.rounded_rectangle([140, y, 940, y + 150], radius=75, outline=C(ORANGE, q), width=5)
            big(d, W / 2, y + 30, "1 LOT = $10 / PIP", C(ORANGE, q * pr(t, S(6, 0.6), 0.3)), 78)

def stamp(d, t):
    """big MARGIN CALL stamp (overlay)"""
    a = pr(t, S(11, 0.4), 0.2) * (1 - pr(t, S(12, 0.0), 0.3))
    if a <= 0: return
    s = "MARGIN CALL"; f = BLACK(110)
    w = d.textlength(s, font=f); sc = 1 + 0.25 * (1 - ease(pr(t, S(11, 0.4), 0.25)))
    f = BLACK(int(110 * sc)); w = d.textlength(s, font=f)
    y = 560
    d.rounded_rectangle([W / 2 - w / 2 - 40, y - 20, W / 2 + w / 2 + 40, y + 150 * sc], radius=24, fill=(0, 0, 0), outline=C(RED, a), width=8)
    d.text((W / 2 - w / 2, y), s, font=f, fill=C(RED, a))
    label(d, W / 2, y + 160 * sc, "ACCOUNT: $0", C(WHITE, a), 44, BLACK(44))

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
SEC = [("OVERLEVERAGE", 0, S(3) - 0.2), ("THE LEVERAGE TRAP", S(3) - 0.2, S(7) - 0.15),
       ("1 FULL LOT", S(7) - 0.15, S(12) - 0.15), ("RIGHT... BUT BROKE", S(12) - 0.15, S(14) - 0.15),
       ("0.01 LOTS", S(14) - 0.15, S(18) - 0.15), ("HOW TO TRADE IT", S(18) - 0.15, S(21) - 0.15),
       ("FOLLOW FOR MORE", S(21) - 0.15, TOTAL + 1)]

def draw_title(d, t):
    for name, s, e in SEC:
        if s - 0.01 <= t < e:
            a = min(pr(t, s, 0.25), clamp((e - t) / 0.2))
            label(d, W / 2, 300, name, C(WHITE, a), 60, XB(60))

def emph(d, t, s, e, small, big_, col):
    a = min(pr(t, s, 0.25), clamp((e - t) / 0.25))
    if a <= 0: return
    label(d, W / 2, 1092, small, C(WHITE, a), 34, XB(34))
    label(d, W / 2, 1134, big_, C(col, a), 66, BLACK(66))

# ---------------- frame ----------------
def frame(t):
    chart = Image.new("RGB", (W, H), (0, 0, 0)); d = ImageDraw.Draw(chart)
    # glowing layer
    if t < S(3): scene_hook(d, t)
    elif t < S(7): scene_lev(d, t)
    elif t < S(14):
        a = pr(t, S(7) - 0.1, 0.3) * (1 - pr(t, S(14) - 0.35, 0.3))
        if a > 0: draw_chart(d, t, "A", a)
    elif t < S(18):
        a = pr(t, S(14) - 0.05, 0.3) * (1 - pr(t, S(18) - 0.35, 0.3))
        if a > 0: draw_chart(d, t, "B", a)
    # glow
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(arr + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    # overlays
    draw_title(d, t)
    if S(7) <= t < S(14):
        pnl_panel(d, t, "A", 1 - pr(t, S(14) - 0.35, 0.3))
        stamp(d, t)
    elif S(14) <= t < S(18):
        pnl_panel(d, t, "B", 1 - pr(t, S(18) - 0.35, 0.3))
    emph(d, t, S(13, 0.0), E(13) + 0.2, "YOU WERE RIGHT", "AND STILL LOST", RED)
    emph(d, t, S(15, 0.6), E(15) + 0.4, "SAME 50 PIP DIP", "-$5. JUST 1%.", TEAL)
    emph(d, t, S(17, 0.0), E(17) + 0.15, "LEVERAGE DOESN'T KILL ACCOUNTS", "YOUR LOT SIZE DOES", ORANGE)
    # how-to list
    if S(18) - 0.2 <= t < S(21) - 0.2:
        aa = 1 - pr(t, S(21) - 0.45, 0.25)
        items = [("1", "RISK 1% MAX", "PER TRADE", S(18, 0.6)),
                 ("2", "STOP FIRST,", "THEN SIZE THE LOT", S(19, 0.0)),
                 ("3", "NEVER SIZE BY", "WHAT MARGIN ALLOWS", S(20, 0.1))]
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
        s = "COMMENT \"SIZE\" FOR PART 2"; fp = XB(46)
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
