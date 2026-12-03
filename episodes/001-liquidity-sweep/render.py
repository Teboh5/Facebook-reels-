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
A = [(20,24,19,23),(23,27,22,26),(26,26.5,23,24),(24,29,23.5,28.5),(28.5,33,28,32),
     (32,36,31,35.5),(35.5,40,35,39),(39,39.5,35,36),(36,36.5,33,34),(34,35,32,34.5),
     (34.5,37,34,36.5),(36.5,40,36,39.2),(39.2,39.6,37,37.5),(37.5,38,35.5,36),(36,38.5,35.8,38),
     (38.2,44,37.5,37.6),
     (37.6,38,34.5,35),(35,35.5,31,31.5),(31.5,33,30.5,32.5),(32.5,33,28,28.5),(28.5,29,24,25),(25,26,21.5,22)]
SWI = 15
NC = len(A)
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
    """appear time per candle index for chart A (mode 'A') or chart B (mode 'B')"""
    T = {}
    if mode == "A":
        for i in range(0, 7): T[i] = lerp(S(3), E(3) - 0.2, i / 6)
        for i in range(7, 12): T[i] = lerp(S(4), E(4) - 0.2, (i - 7) / 4)
        for i in range(12, 15): T[i] = lerp(S(7), E(7) - 0.3, (i - 12) / 2)
        T[SWI] = S(8, 0.35)
        T[16] = S(12, 0.25)
        for i in range(17, 22): T[i] = lerp(S(13, 0.45), E(13), (i - 17) / 4)
    else:
        for i in range(0, 12): T[i] = lerp(S(15, 0.1), E(15) + 0.05, i / 11)
        for i in range(12, 15): T[i] = lerp(S(16), E(16) - 0.15, (i - 12) / 2)
        T[SWI] = S(17, 0.0)
        for i in range(16, 22): T[i] = lerp(S(18, 0.0), S(18, 0.45), (i - 16) / 5)
    return T

def sweep_state(t, t0, dur):
    o, h, l, c = A[SWI]
    p = clamp((t - t0) / dur)
    if p < 0.5: cur = lerp(o, h, ease(p / 0.5)); hi = cur
    else: cur = lerp(h, c, ease((p - 0.5) / 0.5)); hi = h
    return o, max(hi, o), min(l if p > 0.6 else o, cur), cur

def draw_candle(d, py, i, o, h, l, c, a):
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
    # arrow from block edge to target
    sx, sy = tx, (ty - 12 if ay < ty else ty + len(lines) * 30 + 6)
    vx, vy = ax - sx, ay - sy; n = (vx * vx + vy * vy) ** 0.5
    ex, ey = sx + vx * 0.85, sy + vy * 0.85
    d.line([(sx + vx * 0.12, sy + vy * 0.12), (ex, ey)], fill=col, width=4)
    ux, uy = vx / n, vy / n
    d.polygon([(ex + ux * 18, ey + uy * 18), (ex - uy * 10, ey + ux * 10), (ex + uy * 10, ey - ux * 10)], fill=col)

def draw_chart(d, t, mode, alpha=1.0, full=False):
    mirror = mode == "B"
    py = mk_py(mirror)
    T = candle_times(mode)
    if full: t = 1e9
    a = alpha
    for i in range(NC):
        if i == SWI: continue
        p = pr(t, T[i], 0.22)
        if p <= 0: continue
        o, h, l, c = A[i]; e = ease(p)
        c2 = lerp(o, c, e); h2 = lerp(o, h, e) if h > o else o; l2 = lerp(o, l, e)
        draw_candle(d, py, i, o, max(h2, o, c2), min(l2, o, c2), c2, a)
    sw_t0 = T[SWI]; sw_dur = (E(10) - S(8, 0.35)) if mode == "A" else (E(17) - S(17))
    if t >= sw_t0:
        o, h, l, c = sweep_state(t, sw_t0, sw_dur)
        draw_candle(d, py, SWI, o, h, l, c, a)
    # --- annotations ---
    lvl, hl = 40, 35.5
    word_hi = "HIGH" if not mirror else "LOW"
    if mode == "A":
        t_h1, t_h2, t_eq, t_stop, t_sw, t_ch = T[6] + 0.25, T[11] + 0.25, S(5), S(6), S(11), S(12, 0.55)
    else:
        t_h1, t_h2, t_eq, t_stop, t_sw, t_ch = T[6] + 0.2, T[11] + 0.2, S(16), S(16, 0.5), S(17, 0.8), S(18, 0.3)
    yl = py(lvl)
    up = -1 if not mirror else 1  # direction "beyond the level"
    for ti, ci in ((t_h1, 6), (t_h2, 11)):
        q = pr(t, ti, 0.25)
        if q > 0:
            if mode == "A" and t >= t_eq and not full: q2 = 1 - pr(t, t_eq, 0.3)
            else: q2 = 1
            if full: q2 = 0
            if q2 > 0:
                circle(d, cx(ci), yl, 26, C(ORANGE, a * q * q2))
                label(d, cx(ci), yl + up * 70 - (16 if up < 0 else -10), "H" if not mirror else "L", C(WHITE, a * q * q2), 30)
    q = pr(t, t_eq, 0.5)
    if q > 0:
        xe = lerp(cx(6), X1 - 10, ease(q))
        dashed(d, cx(6), xe, yl, C(ORANGE, a))
        label(d, cx(3), yl + (-50 if up < 0 else 16), "EQUAL " + word_hi + "S", C(WHITE, a * pr(t, t_eq + 0.2, 0.3)), 30)
    q = pr(t, t_stop, 0.3)
    if q > 0:
        qq = a * q * (1 - pr(t, t_sw - 0.2, 0.3) if not full else 0)
        if qq > 0:
            ys = yl + up * 120
            label(d, cx(13) + 40, ys - 18, ("BUY" if not mirror else "SELL") + " STOPS", C(ORANGE, qq), 34)
            for k in range(6):
                xx = lerp(cx(7), cx(12), k / 5); yy = yl + up * 45
                d.line([(xx - 8, yy - 8), (xx + 8, yy + 8)], fill=C(ORANGE, qq), width=4)
                d.line([(xx - 8, yy + 8), (xx + 8, yy - 8)], fill=C(ORANGE, qq), width=4)
    q = pr(t, t_sw, 0.3)
    if q > 0:
        yw = py(44)
        circle(d, cx(SWI), yw, 28, C(ORANGE, a * q))
        label(d, cx(SWI), yw + (-82 if up < 0 else 40), "SWEEP", C(WHITE, a * q), 30)
        if not full:
            ca = a * q * (1 - pr(t, t_ch - 0.1, 0.3))
            if ca > 0:
                ty = yl + (150 if up < 0 else -210)
                callout(d, cx(19), ty, cx(SWI) + 14, py(A[SWI][3]) + (10 if up < 0 else -10),
                        ["CLOSED BACK", "BELOW THE " + word_hi + "S" if not mirror else "ABOVE THE LOWS"], ca)
    q = pr(t, t_ch, 0.4)
    if q > 0:
        yh = py(hl)
        xe = lerp(cx(13), cx(16) + 30, ease(q))
        dashed(d, cx(13), xe, yh, C(ORANGE, a))
        label(d, (cx(13) + cx(16)) / 2 + 10, yh + (14 if up < 0 else -50), "CHoCH", C(WHITE, a * pr(t, t_ch + 0.2, 0.3)), 30)
        if not full and mode == "A":
            ca = a * pr(t, t_ch + 0.1, 0.3) * (1 - pr(t, S(13, 0.4), 0.3))
            if ca > 0:
                callout(d, cx(12) - 60, yh + 230, cx(16) - 10, yh + 20,
                        ["CLOSED BELOW", "THE MOST RECENT", "HIGHER LOW"], ca)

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
SEC = [("LIQUIDITY SWEEP", 0, S(3) - 0.2), ("BUY-SIDE LIQUIDITY", S(3) - 0.2, S(8) - 0.15),
       ("THE SWEEP", S(8) - 0.15, S(12) - 0.15), ("THE REAL MOVE", S(12) - 0.15, S(15) - 0.15),
       ("SELL-SIDE LIQUIDITY", S(15) - 0.15, S(19) - 0.15), ("HOW TO TRADE IT", S(19) - 0.15, S(21) - 0.15),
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
    if t < S(2) + 0.4:  # hook: full chart A preview
        a = pr(t, 0, 0.3) * (1 - pr(t, S(2), 0.35))
        if a > 0: draw_chart(d, t, "A", a, full=True)
    elif t < S(15):
        a = 1 - pr(t, S(15) - 0.35, 0.3)
        draw_chart(d, t, "A", a)
    else:
        a = 1.0
        if t >= S(19) - 0.2: a = 1 - 0.85 * pr(t, S(19) - 0.2, 0.4)
        if t >= S(21) - 0.2: a = 0.15 * (1 - pr(t, S(21) - 0.2, 0.3))
        if a > 0: draw_chart(d, t, "B", a)
    # glow
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(arr + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    # overlays
    draw_title(d, t)
    emph(d, t, S(14, 0.2), E(14) + 0.5, "IF PRICE SWEEPS THE HIGHS", "IT'S A SELL", RED)
    emph(d, t, S(18, 0.45), E(18) + 0.4, "IF PRICE SWEEPS THE LOWS", "IT'S A BUY", TEAL)
    # how-to list
    if S(19) - 0.2 <= t < S(21) - 0.2:
        aa = 1 - pr(t, S(21) - 0.45, 0.25)
        items = [("1", "DON'T STACK YOUR SL", "WITH THE CROWD", S(19, 0.1)),
                 ("2", "WAIT FOR THE SWEEP", "", S(20, 0.0)),
                 ("3", "WAIT FOR THE CLOSE", "THEN ENTER", S(20, 0.45))]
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
        s = "COMMENT \"SWEEP\" FOR PART 2"; fp = XB(46)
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
