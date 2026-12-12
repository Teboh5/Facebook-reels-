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

# ---------------- chart data (gold buy: partial at 1R, stop to breakeven) ----------------
BASE = [(24,27,23.5,26.5),(26.5,30,26,29.5),(29.5,33,29,32.5),(32.5,33,30,30.5),(30.5,31,27.5,28),
        (28,28.5,26.8,27.6),(27.6,30.4,27.3,30),(30,32.2,29.6,31.8),(31.8,34.4,31.4,33.8)]
TAIL_A = [(33.8,34.3,32.4,32.9),(32.9,36.6,32.7,36.2),(36.2,39.2,35.8,38.8),(38.8,42.4,38.4,42),(42,42.3,40.6,41)]
TAIL_B = [(33.8,34,31.6,32),(32,32.4,29.6,29.9),(29.9,30.2,27.4,27.8),(27.8,28.2,25.4,25.8),(25.8,26.6,24.8,25.2)]
HLI, ENI, T1I = 5, 6, 8
SL, ENTRY, TP1, TP2 = 26, 30, 34, 42
NC = len(BASE) + len(TAIL_A)
X0, X1, XL = 60, 760, 780          # candles in X0..X1, level lines end at XL, tags to the right
STEP = (X1 - X0) / NC; BW = STEP * 0.58
TAGX = 915                          # centre of the right-hand level tags
def cx(i): return X0 + STEP * (i + 0.5)
def py(p):
    lo, hi = 22, 45
    return 1060 - (p - lo) / (hi - lo) * (1060 - 430)
BX0 = cx(ENI) + BW / 2 + 8

def candle_times(mode):
    T = {}
    if mode == "A":
        for i in range(0, ENI + 1): T[i] = lerp(S(3, 0.05), S(3, 0.8), i / ENI)
        T[7] = S(6, 0.05); T[8] = S(6, 0.25)
        for k, f in enumerate((0.05, 0.3, 0.55, 0.8)): T[9 + k] = S(11, f)
        T[13] = S(12, 0.6)
    else:
        for i in range(0, 9): T[i] = S(13) - 0.4
        T[9] = S(13, 0.45); T[10] = S(14, 0.1); T[11] = S(14, 0.55); T[12] = S(14, 0.8); T[13] = E(14) + 0.1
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

def tag(d, y, s, col):
    label(d, TAGX, y - 19, s, col, 30)

def draw_chart(d, t, mode, alpha=1.0, full=False):
    if full: t = 1e9
    a = alpha
    T = candle_times(mode)
    data = BASE + (TAIL_A if mode == "A" else TAIL_B)
    yE, yS0, y1, y2 = py(ENTRY), py(SL), py(TP1), py(TP2)
    label(d, 150, 405, "XAUUSD", C(GREY, a * (1 if mode == "B" else pr(t, S(3, 0.4), 0.3))), 28)
    # stop position: moves from SL to entry during phrase 9 (already there in chart B)
    if mode == "A": m = ease(pr(t, S(9, 0.2), E(9) - S(9, 0.2) - 0.6))
    else: m = 1.0
    ySL = lerp(yS0, yE, m)
    tA = (lambda ts: pr(t, ts, 0.35)) if mode == "A" else (lambda ts: 1.0)
    # boxes (behind candles)
    q = tA(S(4, 0.55))
    if q > 0 and m < 0.999:
        d.rectangle([BX0, yE, lerp(BX0, XL, ease(q)), ySL], fill=C((70, 12, 20), a * q))
        la = a * q * (1 - pr(m, 0.0, 0.4))
        if la > 0:
            f = XB(34); s1, s2 = "RISK ", "$100"
            w = d.textlength(s1 + s2, font=f); x = (BX0 + XL) / 2 + 40 - w / 2; y = (yE + yS0) / 2 - 20
            d.text((x, y), s1, font=f, fill=C(WHITE, la)); d.text((x + d.textlength(s1, font=f), y), s2, font=f, fill=C(ORANGE, la))
    q = tA(S(5, 0.55))
    if q > 0:
        d.rectangle([BX0, lerp(yE, y2, ease(q)), XL, yE - 2], fill=C((3, 22, 19), a))
    # ghost of the old stop in chart B
    if mode == "B":
        dashed(d, BX0, XL, yS0, C((80, 80, 80), a), w=3)
        tag(d, yS0, "OLD STOP", C((110, 110, 110), a))
    # targets
    q = tA(S(5, 0.05))
    if q > 0:
        dashed(d, BX0, lerp(BX0, XL, ease(q)), y1, C(TEAL, a))
        tag(d, y1, "TP1 · 1R", C(TEAL, a * q))
    q = tA(S(5, 0.55))
    if q > 0:
        dashed(d, BX0, lerp(BX0, XL, ease(q)), y2, C(TEAL, a))
        tag(d, y2, "TP2 · 3R", C(TEAL, a * q))
    # entry
    q = tA(S(3, 0.82))
    if q > 0:
        dashed(d, cx(ENI) - BW / 2, lerp(cx(ENI), XL, ease(q)), yE, C(WHITE, a * 0.8), w=3)
        ea = a * q * (1 - pr(m, 0.6, 0.3))
        if ea > 0: tag(d, yE, "ENTRY", C(WHITE, ea))
    ca = a * tA(S(3, 0.85)) * (1 - pr(t, S(4, 0.0), 0.3)) if mode == "A" and not full else 0
    if ca > 0:
        callout(d, 250, 960, cx(ENI) - 8, py(27.6) + 14, ["BUY ENTRY", "AFTER THE PULLBACK"], ca)
    # stop line (red, moving up), becomes the orange breakeven line
    q = tA(S(4, 0.1))
    if q > 0:
        col = tuple(int(lerp(r, o, pr(m, 0.85, 0.15))) for r, o in zip(RED, ORANGE))
        dashed(d, BX0 - 40 if m < 0.5 else BX0, lerp(BX0, XL, ease(q)), ySL, C(col, a))
        sa = a * q * (1 - pr(m, 0.85, 0.15))
        if sa > 0: tag(d, ySL, "STOP", C(RED, sa))
        ba = a * pr(m, 0.9, 0.1)
        if ba > 0: tag(d, yE, "BREAKEVEN", C(ORANGE, ba))
    # higher low circle
    q = tA(S(4, 0.35)) * (1 - pr(t, S(6), 0.3) if mode == "A" and not full else 0)
    if q > 0:
        circle(d, cx(HLI), py(BASE[HLI][2]) + 2, 26, C(ORANGE, a * q))
        label(d, cx(HLI) - 30, py(BASE[HLI][2]) + 34, "HIGHER LOW", C(WHITE, a * q), 28)
    # candles on top
    for i in range(NC):
        p = pr(t, T[i], 0.22)
        if p <= 0: continue
        o, h, l, c = data[i]; e = ease(p)
        c2 = lerp(o, c, e); h2 = lerp(o, h, e) if h > o else o; l2 = lerp(o, l, e)
        draw_candle(d, i, o, max(h2, o, c2), min(l2, o, c2), c2, a)
    # TP1 tag + partial
    q = tA(S(6, 0.4))
    if q > 0:
        circle(d, cx(T1I), y1, 28, C(ORANGE, a * q))
    q = tA(S(7, 0.45))
    if q > 0: label(d, 395, 590, "CLOSE 50%", C(ORANGE, a * q), 34)
    q = tA(S(8, 0.15))
    if q > 0: label(d, 395, 636, "+$50 LOCKED", C(TEAL, a * q), 34)
    if mode == "A":
        q = pr(t, S(11, 0.95), 0.3)
        if q > 0:
            circle(d, cx(12), y2, 28, C(ORANGE, a * q))
            label(d, cx(12), y2 - 88, "+$150", C(TEAL, a * pr(t, S(12, 0.1), 0.3)), 34)
    else:
        q = pr(t, S(14, 0.35), 0.3)
        if q > 0: circle(d, cx(10), yE, 28, C(ORANGE, a * q))
        ca = a * pr(t, S(15, 0.0), 0.3)
        if ca > 0 and not full:
            callout(d, 300, 990, cx(12) - 4, py(25.4) + 6, ["WITHOUT BREAKEVEN", "THIS WAS A FULL LOSS"], ca)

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
SEC = [("PARTIAL PROFITS", 0, S(3) - 0.2), ("THE SETUP", S(3) - 0.2, S(6) - 0.15),
       ("TAKE PARTIALS", S(6) - 0.15, S(9) - 0.15), ("MOVE TO BREAKEVEN", S(9) - 0.15, S(11) - 0.15),
       ("LET IT RUN", S(11) - 0.15, S(13) - 0.15), ("WHAT IF IT REVERSES?", S(13) - 0.15, S(16) - 0.15),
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
    if t < S(2) + 0.4:  # hook: full chart A preview
        a = pr(t, 0, 0.3) * (1 - pr(t, S(2), 0.35))
        if a > 0: draw_chart(d, t, "A", a, full=True)
    elif t < S(13):
        a = 1 - pr(t, S(13) - 0.35, 0.3)
        draw_chart(d, t, "A", a)
    else:
        a = pr(t, S(13) - 0.05, 0.3)
        if t >= S(16) - 0.2: a = 1 - 0.85 * pr(t, S(16) - 0.2, 0.4)
        if t >= S(19) - 0.2: a = 0.15 * (1 - pr(t, S(19) - 0.2, 0.3))
        if a > 0: draw_chart(d, t, "B", a)
    # glow
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(arr + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    # overlays
    draw_title(d, t)
    emph(d, t, S(10, 0.1), E(10) + 0.3, "WORST CASE: $0", "IT'S A FREE TRADE", TEAL)
    emph(d, t, S(12, 0.3), E(12) + 0.3, "HALF AT 1R + HALF AT 3R", "+$200 TOTAL", ORANGE)
    emph(d, t, S(15, 0.1), E(15) + 0.4, "HIT BREAKEVEN?", "STILL +$50", TEAL)
    # how-to list
    if S(16) - 0.2 <= t < S(19) - 0.2:
        aa = 1 - pr(t, S(19) - 0.45, 0.25)
        items = [("1", "TAKE 50% OFF", "AT 1R", S(16, 0.55)),
                 ("2", "THEN MOVE STOP", "TO BREAKEVEN", S(17, 0.1)),
                 ("3", "NEVER MOVE IT", "TOO EARLY", S(18, 0.1))]
        for k, (n, l1, l2, ts) in enumerate(items):
            a = pr(t, ts, 0.25) * aa
            if a <= 0: continue
            y = 500 + k * 230 + (1 - ease(a)) * 30
            d.ellipse([110, y, 200, y + 90], outline=C(TEAL, a), width=5)
            fw = d.textbbox((0, 0), n, font=BLACK(54))
            d.text((155 - (fw[2] - fw[0]) / 2 - fw[0], y + 45 - (fw[3] - fw[1]) / 2 - fw[1]), n, font=BLACK(54), fill=C(TEAL, a))
            d.text((240, y + (0 if l2 else 18)), l1, font=XB(56), fill=C(WHITE, a))
            if l2: d.text((240, y + 66), l2, font=XB(56), fill=C(RED if k == 2 else ORANGE if k == 1 else TEAL, a))
    if t >= S(19) - 0.2:
        b = pr(t, S(19), 0.35)
        f = BLACK(140); s1, s2 = "RICARDO ", "FX"
        w = d.textlength(s1 + s2, font=f); x = (W - w) / 2; y = 600 + (1 - ease(b)) * 30
        d.text((x, y), s1, font=f, fill=C(WHITE, b)); d.text((x + d.textlength(s1, font=f), y), s2, font=f, fill=C(ORANGE, b))
        c = pr(t, S(19, 0.45), 0.3)
        s = "COMMENT \"PROFIT\" FOR PART 2"; fp = XB(46)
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
