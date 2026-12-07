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
# Uptrend (H 28, HL 24, HH 33, HL 29, HH 38), then the shift: close below the last HL (29),
# LL 27, LH 33 (fails below the old high 38), LL 23.
A = [(20.5,23.5,19.8,23),(23,26,22.5,25.6),(25.6,28,25.2,27.4),
     (27.4,27.8,25.5,25.8),(25.8,26.2,24,24.6),
     (24.6,28,24.3,27.6),(27.6,31,27.2,30.5),(30.5,33,30,32.4),
     (32.4,32.8,30.5,30.8),(30.8,31.2,29,29.6),
     (29.6,33,29.3,32.6),(32.6,36,32.2,35.4),(35.4,38,35,37.3),
     (37.3,37.6,34.5,34.8),(34.8,35.2,31.5,32),(32,32.3,28.2,28.5),(28.5,29,27,27.6),
     (27.6,30.6,27.3,30.2),(30.2,33,29.8,32.4),
     (32.4,32.7,29.8,30.1),(30.1,30.4,27,27.3),(27.3,27.6,24.6,24.9),(24.9,25.4,23,23.6)]
# swing points: (candle index, price, is_high, label)
SW = [(2, 28, True, "H"), (4, 24, False, "HL"), (7, 33, True, "HH"), (9, 29, False, "HL"),
      (12, 38, True, "HH"), (16, 27, False, "LL"), (18, 33, True, "LH"), (22, 23, False, "LL")]
FLIP = {"H": "L", "HL": "LH", "HH": "LL", "LL": "HH", "LH": "HL"}
BRK = 15  # candle that closes below the last higher low
NC = len(A)
X0, X1 = 70, 1010
STEP = (X1 - X0) / NC; BW = STEP * 0.58
def cx(i): return X0 + STEP * (i + 0.5)
def mk_py(mirror):
    lo, hi = 17, 41
    def py(p):
        if mirror: p = 58 - p
        return 1040 - (p - lo) / (hi - lo) * (1040 - 470)
    return py

def candle_times(mode):
    T = {}
    if mode == "A":
        for i in range(0, 3): T[i] = lerp(S(3, 0.1), E(3) - 0.25, i / 2)
        for i in range(3, 5): T[i] = lerp(S(4, 0.05), S(4, 0.55), (i - 3))
        for i in range(5, 8): T[i] = lerp(S(5, 0.3), S(5, 0.7), (i - 5) / 2)
        for i in range(8, 13): T[i] = lerp(S(6, 0.0), S(6, 0.7), (i - 8) / 4)
        for i in range(13, 16): T[i] = lerp(S(8, 0.3), S(8, 0.8), (i - 13) / 2)
        T[16] = S(9, 0.1)
        for i in range(17, 19): T[i] = lerp(S(10, 0.1), S(10, 0.5), i - 17)
        for i in range(19, 23): T[i] = lerp(S(11, 0.45), E(11) - 0.15, (i - 19) / 3)
    else:
        for i in range(0, 13): T[i] = lerp(S(14, 0.0), E(14) - 0.1, i / 12)
        for i in range(13, 23): T[i] = lerp(S(15, 0.0), S(15, 0.55), (i - 13) / 9)
    return T

def label_times(mode):
    if mode == "A":
        return {2: E(3) - 0.1, 4: S(5, 0.02), 7: S(5, 0.75), 9: S(6, 0.3), 12: S(6, 0.75),
                16: S(11, 0.75), 18: S(11, 0.05), 22: E(11) - 0.05}
    T = candle_times("B")
    return {i: T[i] + 0.2 for i, _, _, _ in SW}

def draw_candle(d, py, i, o, h, l, c, a):
    col = C(TEAL if py(c) <= py(o) else RED, a)  # colour by on-screen direction (mirror-safe)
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

def draw_chart(d, t, mode, alpha=1.0, full=False):
    mirror = mode == "B"
    py = mk_py(mirror)
    T = candle_times(mode); LT = label_times(mode)
    if full: t = 1e9
    a = alpha
    for i in range(NC):
        p = pr(t, T[i], 0.22)
        if p <= 0: continue
        o, h, l, c = A[i]; e = ease(p)
        c2 = lerp(o, c, e); h2 = lerp(o, h, e) if h > o else o; l2 = lerp(o, l, e)
        draw_candle(d, py, i, o, max(h2, o, c2), min(l2, o, c2), c2, a)
    # --- broken-structure level (last higher low, 29) ---
    if mode == "A": t_lv, t_co, t_cf = S(8, 0.35), S(8, 0.8), S(10, 0.0)
    else: t_lv, t_co, t_cf = S(15, 0.3), 1e9, 1e9
    q = pr(t, t_lv, 0.45)
    if q > 0:
        y = py(29); xe = lerp(cx(9), cx(BRK) + 30, ease(q))
        dashed(d, cx(9), xe, y, C(ORANGE, a))
        if not full:
            ca = a * pr(t, t_co, 0.3) * (1 - pr(t, t_cf - 0.2, 0.3))
            if ca > 0:
                callout(d, cx(19) + 20, py(29) + (125 if not mirror else -185), cx(BRK) + 16, py(A[BRK][3]) + (14 if not mirror else -14),
                        ["CLOSED BELOW THE", "LAST HIGHER LOW"] if not mirror else ["CLOSED ABOVE THE", "LAST LOWER HIGH"], ca)
    # --- old high (38): lower high fails below it (chart A only) ---
    if mode == "A" and not full:
        q = pr(t, S(10, 0.45), 0.45)
        fa = 1 - pr(t, S(12, 0.0), 0.4)
        if q > 0 and fa > 0:
            y = py(38); xe = lerp(cx(12), cx(19) + 20, ease(q))
            dashed(d, cx(12), xe, y, C(ORANGE, a * fa))
            ca = a * pr(t, S(10, 0.6), 0.3) * (1 - pr(t, S(11, 0.6), 0.3))
            if ca > 0:
                callout(d, cx(19) + 40, py(38) - 115, cx(18) + 38, py(35.4), ["FAILED BELOW", "THE OLD HIGH"], ca)
    # --- swing labels ---
    for i, p, is_hi, name in SW:
        q = pr(t, LT[i], 0.25)
        if q <= 0: continue
        nm = FLIP[name] if mirror else name
        up_side = is_hi != mirror  # drawn above the candle?
        y = py(p)
        col = TEAL if nm in ("HH", "HL") else RED if nm in ("LH", "LL") else WHITE
        circle(d, cx(i), y, 22, C(ORANGE, a * q))
        label(d, cx(i), y - 72 if up_side else y + 32, nm, C(col, a * q), 32)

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
SEC = [("MARKET STRUCTURE", 0, S(3) - 0.2), ("THE UPTREND", S(3) - 0.2, S(8) - 0.15),
       ("THE SHIFT", S(8) - 0.15, S(12) - 0.15), ("THE NEW DOWNTREND", S(12) - 0.15, S(14) - 0.15),
       ("FLIP IT", S(14) - 0.15, S(16) - 0.15), ("HOW TO TRADE IT", S(16) - 0.15, S(19) - 0.15),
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
        if a > 0: draw_chart(d, t, "A", a, full=True)
    elif t < S(14):
        a = 1 - pr(t, S(14) - 0.35, 0.3)
        draw_chart(d, t, "A", a)
    else:
        a = 1.0
        if t >= S(16) - 0.2: a = 1 - 0.92 * pr(t, S(16) - 0.2, 0.4)
        if t >= S(19) - 0.2: a = 0.08 * (1 - pr(t, S(19) - 0.2, 0.3))
        if a > 0: draw_chart(d, t, "B", a)
    # glow
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(arr + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    # overlays
    draw_title(d, t)
    emph(d, t, S(7, 0.3), E(7) + 0.3, "HIGHER HIGHS + HIGHER LOWS", "ONLY BUYS", TEAL)
    emph(d, t, S(13, 0.45), E(13) + 0.3, "HIGHER LOWS FLIP TO LOWER HIGHS", "IT'S A SELL", RED)
    emph(d, t, S(15, 0.6), E(15) + 0.3, "LOWER HIGHS FLIP TO HIGHER LOWS", "IT'S A BUY", TEAL)
    # how-to list
    if S(16) - 0.2 <= t < S(19) - 0.2:
        aa = 1 - pr(t, S(19) - 0.45, 0.25)
        items = [("1", "MARK THE SWINGS", "HH  HL  LH  LL", S(17, 0.0)),
                 ("2", "TRADE WITH", "THE TREND", S(18, 0.0)),
                 ("3", "WAIT FOR THE BREAK", "BEFORE YOU FLIP", S(18, 0.5))]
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
        s = "COMMENT \"TREND\" FOR PART 2"; fp = XB(46)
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
