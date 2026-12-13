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
# Bullish 4H bias -> pullback to equal lows -> sweep -> displacement + CHoCH -> FVG -> entry in the gap -> target old high
A = [(19,22,18.5,21.5),(21.5,25,21,24.5),(24.5,28,24,27.5),(27.5,27.8,24.5,25),(25,25.4,23,23.6),
     (23.6,27.5,23.4,27),(27,32,26.8,31.5),(31.5,36,31,35.5),(35.5,41,35,40.5),(40.5,40.8,36.5,37),
     (37,37.4,33,33.5),(33.5,34,30,30.4),(30.4,33.5,30.2,33),(33,33.4,31.5,31.8),(31.8,32.2,30.05,30.3),
     (30.3,31.2,30.2,31),
     (31,31.4,28.4,31.2),
     (31.2,35.5,31.1,35.2),(35.2,36.6,34.2,36.2),(36.2,36.4,33.6,33.9),(33.9,34.1,32.2,32.6),
     (32.6,35.5,32.4,35.2),(35.2,38.5,35,38.2),(38.2,41.6,37.8,41.3),(41.3,43,40.6,42.6),(42.6,45,42.2,44.6)]
SWI, DISP, ENI = 16, 17, 20
EQL, LH, FVG_LO, FVG_HI, ENTRY, SL, TGT = 30, 33.5, 31.4, 34.2, 33, 28, 41
NC = len(A)
X0, X1 = 70, 1010
STEP = (X1 - X0) / NC; BW = STEP * 0.58
def cx(i): return X0 + STEP * (i + 0.5)
def py(p):
    lo, hi = 17, 46
    return 1060 - (p - lo) / (hi - lo) * (1060 - 560)

def candle_times():
    T = {}
    for i in range(0, 9): T[i] = lerp(S(3, 0.0), S(3, 0.8), i / 8)
    for i in range(9, 12): T[i] = lerp(S(5, 0.25), S(5, 0.5), (i - 9) / 2)
    for i in range(12, 16): T[i] = lerp(S(5, 0.55), E(5) - 0.1, (i - 12) / 3)
    T[SWI] = S(6, 0.25)
    T[DISP] = S(8, 0.55)
    T[18] = S(10, 0.0)
    T[19] = S(11, 0.4); T[20] = S(11, 0.65)
    for i in range(21, NC): T[i] = lerp(S(12, 0.75), S(13, 0.3), (i - 21) / (NC - 22))
    return T

def sweep_state(t, t0, dur):
    o, h, l, c = A[SWI]
    p = clamp((t - t0) / dur)
    if p < 0.5: cur = lerp(o, l, ease(p / 0.5)); lo = cur
    else: cur = lerp(l, c, ease((p - 0.5) / 0.5)); lo = l
    return o, max(o, cur, h if p > 0.6 else o), min(lo, o), cur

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

def box(d, x0, y0, x1, y1, col, a, fa=0.22):
    """translucent zone: filled dim + outline (drawn on black)"""
    d.rectangle([x0, y0, x1, y1], fill=C(col, a * fa), outline=C(col, a), width=3)

def tick(d, x, y, s, col, w=6):
    """check mark inside a box of size s at x,y"""
    d.line([(x + s * 0.2, y + s * 0.52), (x + s * 0.42, y + s * 0.74), (x + s * 0.8, y + s * 0.26)], fill=col, width=w, joint="curve")

def cross(d, x, y, s, col, w=6):
    m = s * 0.24
    d.line([(x + m, y + m), (x + s - m, y + s - m)], fill=col, width=w)
    d.line([(x + m, y + s - m), (x + s - m, y + m)], fill=col, width=w)

def draw_chart(d, t, a=1.0, full=False):
    T = candle_times()
    if full: t = 1e9
    for i in range(NC):
        if i == SWI: continue
        p = pr(t, T[i], 0.22)
        if p <= 0: continue
        o, h, l, c = A[i]; e = ease(p)
        c2 = lerp(o, c, e); h2 = lerp(o, h, e) if h > o else o; l2 = lerp(o, l, e)
        draw_candle(d, i, o, max(h2, o, c2), min(l2, o, c2), c2, a)
    if t >= T[SWI]:
        o, h, l, c = sweep_state(t, T[SWI], E(6) - T[SWI] - 0.1)
        draw_candle(d, SWI, o, h, l, c, a)
    if full: return
    # 1) bias: HH / HL labels + bullish bias tag
    q = pr(t, S(3, 0.7), 0.3) * (1 - pr(t, S(5, 0.0), 0.3))
    if q > 0:
        for i in (2, 8): label(d, cx(i), py(A[i][1]) - 46, "HH", C(WHITE, a * q), 30)
        label(d, cx(4), py(A[4][2]) + 14, "HL", C(WHITE, a * q), 30)
    q = pr(t, S(4, 0.1), 0.3) * (1 - pr(t, S(5, 0.0), 0.3))
    if q > 0:
        label(d, cx(16), 640, "BULLISH BIAS", C(TEAL, a * q), 40, BLACK(40))
        label(d, cx(16), 692, "ONLY BUYS", C(DGREY, a * pr(t, S(4, 0.35), 0.3) * q), 30)
    # 2) equal lows + sell stops + sweep
    ye = py(EQL)
    t_eq = S(5, 0.75)
    q = pr(t, t_eq, 0.5) * (1 - pr(t, S(9, 0.0), 0.3))
    if q > 0:
        for ci in (11, 14):
            qq = pr(t, t_eq, 0.25) * (1 - pr(t, S(6, 0.0), 0.3))
            if qq > 0: circle(d, cx(ci), ye + 4, 24, C(ORANGE, a * qq))
        xe = lerp(cx(10), cx(SWI) + 40, ease(pr(t, t_eq, 0.5)))
        dashed(d, cx(10), xe, ye, C(ORANGE, a * q))
        label(d, cx(12.5), ye + 34, "EQUAL LOWS", C(WHITE, a * q * pr(t, t_eq + 0.2, 0.3) * (1 - pr(t, S(5, 0.92), 0.3))), 28)
    q = pr(t, S(5, 0.92), 0.3) * (1 - pr(t, T[SWI] + 0.85, 0.2))
    if q > 0:
        label(d, cx(12.5), ye + 86, "SELL STOPS", C(ORANGE, a * q), 32)
        for k in range(5):
            xx = lerp(cx(11), cx(15), k / 4); yy = ye + 44
            d.line([(xx - 8, yy - 8), (xx + 8, yy + 8)], fill=C(ORANGE, a * q), width=4)
            d.line([(xx - 8, yy + 8), (xx + 8, yy - 8)], fill=C(ORANGE, a * q), width=4)
    q = pr(t, S(7, 0.0), 0.3) * (1 - pr(t, S(11, 0.0), 0.3))
    if q > 0:
        yw = py(A[SWI][2])
        circle(d, cx(SWI), yw, 28, C(ORANGE, a * q))
        label(d, cx(SWI), yw + 38, "SWEEP", C(WHITE, a * q), 30)
        ca = a * q * (1 - pr(t, S(8, 0.4), 0.3))
        if ca > 0:
            callout(d, cx(21) + 30, yw + 60, cx(SWI) + 30, yw + 10, ["STOPS GRABBED,", "CLOSED BACK ABOVE"], ca)
    # 3) CHoCH line + FVG zone
    t_ch = S(9, 0.15)
    q = pr(t, t_ch, 0.4) * (1 - pr(t, S(11, 0.0), 0.3))
    if q > 0:
        yh = py(LH)
        xe = lerp(cx(12), cx(DISP) + 30, ease(q))
        dashed(d, cx(12), xe, yh, C(ORANGE, a * q))
        label(d, (cx(12) + cx(DISP)) / 2 - 20, yh - 46, "CHoCH", C(WHITE, a * q * pr(t, S(9, 0.55), 0.3)), 30)
    q = pr(t, S(8, 0.75), 0.3) * (1 - pr(t, S(9, 0.4), 0.3))
    if q > 0:
        callout(d, cx(21) + 30, py(37) - 40, cx(DISP) + 14, py(34), ["DISPLACEMENT"], a * q)
    t_fvg = S(10, 0.45)
    q = pr(t, t_fvg, 0.35)
    if q > 0:
        fa = 1 - 0.55 * pr(t, S(12, 0.0), 0.4)
        x0 = cx(SWI) - BW / 2; x1 = lerp(x0 + 10, X1, ease(q))
        box(d, x0, py(FVG_HI), x1, py(FVG_LO), TEAL, a * q * fa)
        label(d, X1 - 50, py(FVG_HI) - 40, "FVG", C(WHITE, a * q * fa), 30)
    # 4) entry / stop / target
    q = pr(t, S(11, 0.8), 0.3)
    if q > 0:
        qq = q * (1 - pr(t, S(12, 0.3), 0.3))
        if qq > 0: circle(d, cx(ENI), py(A[ENI][2]) + 6, 26, C(ORANGE, a * qq))
        yen = py(ENTRY); xe = lerp(cx(11), X1, ease(q))
        dashed(d, cx(11), xe, yen, C(TEAL, a))
        d.text((X1 - 110, yen + 6), "ENTRY", font=XB(30), fill=C(TEAL, a * q))
    q = pr(t, S(12, 0.0), 0.35)
    if q > 0:
        ys = py(SL); xe = lerp(cx(11), X1, ease(q))
        dashed(d, cx(11), xe, ys, C(RED, a))
        d.text((cx(17) + 20, ys + 10), "STOP LOSS", font=XB(30), fill=C(RED, a * q))
    q = pr(t, S(12, 0.55), 0.35)
    if q > 0:
        yt = py(TGT); xe = lerp(cx(8), X1, ease(q))
        dashed(d, cx(8), xe, yt, C(ORANGE, a))
        d.text((cx(11) - 10, yt - 40), "TARGET: OLD HIGH", font=XB(30), fill=C(ORANGE, a * q))

# ---------------- checklist ----------------
ITEMS = ["BIAS", "SWEEP", "CHoCH", "FVG ENTRY"]
def tick_times(): return [S(4, 0.3), S(7, 0.35), S(9, 0.75), S(13, 0.05)]
def active_idx(t):
    for k, (s, e) in enumerate([(S(3), S(5)), (S(5), S(8)), (S(8), S(11)), (S(11), S(14))]):
        if s - 0.2 <= t < e - 0.2: return k
    return -1

def pills(d, t, a):
    """compact 4-step checklist row under the section title"""
    if a <= 0: return
    TT = tick_times(); act = active_idx(t)
    f = XB(30); gap = 14; bs = 34; pad = 18
    ws = [pad + bs + 12 + d.textlength(s, font=f) + pad for s in ITEMS]
    x = (W - (sum(ws) + gap * 3)) / 2; y = 392; h = 64
    for k, s in enumerate(ITEMS):
        done = pr(t, TT[k], 0.2)
        col = TEAL if done > 0 else (ORANGE if k == act else GREY)
        d.rounded_rectangle([x, y, x + ws[k], y + h], radius=32, outline=C(col, a), width=4)
        bx, by = x + pad, y + (h - bs) / 2
        d.rounded_rectangle([bx, by, bx + bs, by + bs], radius=6, outline=C(col, a), width=3)
        if done > 0: tick(d, bx, by, bs, C(TEAL, a * done), 5)
        d.text((bx + bs + 12, y + 14), s, font=f, fill=C(WHITE if (done > 0 or k == act) else DGREY, a))
        x += ws[k] + gap

def rows(d, t, a, y0, marks):
    """big vertical checklist: marks = list of (state, t_on) per item; state in tick/cross/None"""
    f = BLACK(66); bs = 84
    for k, s in enumerate(ITEMS):
        st, ton = marks[k]
        ra = a * pr(t, ton[0], 0.25) if isinstance(ton, tuple) else a
        if ra <= 0: continue
        y = y0 + k * 130
        m = pr(t, ton[1], 0.2) if isinstance(ton, tuple) else pr(t, ton, 0.2)
        col = (TEAL if st == "tick" else RED) if (st and m > 0) else WHITE
        x = 200
        d.rounded_rectangle([x, y, x + bs, y + bs], radius=12, outline=C(col if st and m > 0 else DGREY, ra), width=6)
        if st == "tick" and m > 0: tick(d, x, y, bs, C(TEAL, ra * m), 9)
        if st == "cross" and m > 0: cross(d, x, y, bs, C(RED, ra * m), 9)
        d.text((x + bs + 40, y + 4), s, font=f, fill=C(col, ra))

def scene_hook(d, t):
    a = pr(t, 0.05, 0.25) * (1 - pr(t, S(1, 0.0) - 0.1, 0.25))
    if a > 0:
        big = BLACK(120)
        s = "\"LOOKS GOOD\""; w = d.textlength(s, font=big)
        d.text((W / 2 - w / 2, 540), s, font=big, fill=C(WHITE, a))
        k = ease(pr(t, S(0, 0.4), 0.3))
        if k > 0: d.line([(W / 2 - w / 2 - 14, 615), (lerp(W / 2 - w / 2 - 14, W / 2 + w / 2 + 14, k), 615)], fill=C(RED, a), width=12)
        q = pr(t, S(0, 0.5), 0.3) * a
        if q > 0: label(d, W / 2, 720, "IS NOT A SETUP", C(RED, q), 70, BLACK(70))
    a = pr(t, S(1, 0.0), 0.25) * (1 - pr(t, E(2) - 0.05, 0.3))
    if a > 0:
        label(d, W / 2, 420, "THE PROS USE A", C(DGREY, a), 44, XB(44))
        label(d, W / 2, 470, "CHECKLIST", C(ORANGE, a * pr(t, S(1, 0.55), 0.25)), 110, BLACK(110))
        rows(d, t, a, 660, [(None, (S(1, 0.6) + k * 0.12, 1e9)) for k in range(4)])

def scene_no(d, t):
    a = pr(t, S(14) - 0.1, 0.3) * (1 - pr(t, S(16) - 0.4, 0.3))
    if a <= 0: return
    rows(d, t, a, 430, [("tick", (S(14, 0.0), S(14, 0.1))),
                        ("cross", (S(14, 0.0), S(15, 0.0))),
                        ("cross", (S(14, 0.0), S(15, 0.5))),
                        ("tick", (S(14, 0.0), S(14, 0.25)))])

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
SEC = [("SMC CHECKLIST", 0, S(3) - 0.2), ("STEP 1: THE BIAS", S(3) - 0.2, S(5) - 0.15),
       ("STEP 2: THE SWEEP", S(5) - 0.15, S(8) - 0.15), ("STEP 3: CONFIRMATION", S(8) - 0.15, S(11) - 0.15),
       ("STEP 4: THE ENTRY", S(11) - 0.15, S(14) - 0.15), ("ONE BOX EMPTY?", S(14) - 0.15, S(16) - 0.15),
       ("HOW TO USE IT", S(16) - 0.15, S(19) - 0.15), ("FOLLOW FOR MORE", S(19) - 0.15, TOTAL + 1)]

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
    if t < S(3): scene_hook(d, t)
    elif t < S(14):
        a = pr(t, S(3) - 0.15, 0.3) * (1 - pr(t, S(14) - 0.35, 0.3))
        if a > 0: draw_chart(d, t, a)
    elif t < S(16): scene_no(d, t)
    # glow
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(arr + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    # overlays
    draw_title(d, t)
    if S(3) - 0.2 <= t < S(14):
        pills(d, t, pr(t, S(3) - 0.15, 0.3) * (1 - pr(t, S(14) - 0.35, 0.3)))
    emph(d, t, S(13, 0.1), E(13) + 0.3, "4 TICKS OUT OF 4", "THAT'S A TRADE", TEAL)
    emph(d, t, S(15, 0.75), E(15) + 0.4, "ONE EMPTY BOX", "= NO TRADE", RED)
    # how-to list
    if S(16) - 0.2 <= t < S(19) - 0.2:
        aa = 1 - pr(t, S(19) - 0.45, 0.25)
        items = [("1", "WRITE THE 4 STEPS", "NEXT TO YOUR CHART", S(16, 0.1)),
                 ("2", "TICK EVERY BOX", "BEFORE YOU CLICK", S(17, 0.0)),
                 ("3", "NOT SURE?", "THE ANSWER IS NO", S(18, 0.1))]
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
        s = "COMMENT \"CHECKLIST\" FOR PART 2"; fp = XB(46)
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
