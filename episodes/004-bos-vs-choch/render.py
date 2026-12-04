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
# uptrend (H, HL, BOS, HH, HL) -> lower high -> CHoCH below the last higher low -> drop
A = [(21,22.6,20.6,22.3),(22.3,24.4,22,24),(24,26.3,23.6,26),(26,28.5,25.7,27.6),
     (27.6,27.9,25.8,26.1),(26.1,26.5,24.6,25.4),
     (25.4,27.4,25.1,27.1),(27.1,28.3,26.8,28.0),(28.0,30.6,27.8,30.3),
     (30.3,32.8,30.0,32.3),(32.3,32.5,30.6,31.0),(31.0,31.3,29.6,30.2),
     (30.2,31.6,30.0,31.3),(31.3,32.0,30.9,31.1),(31.1,31.4,30.3,30.5),(30.5,30.8,29.9,30.1),
     (30.1,30.3,27.4,27.8),
     (27.8,28.3,26.2,26.6),(26.6,27.2,25.0,25.4),(25.4,25.9,23.8,24.2),(24.2,24.6,22.6,23.0)]
H1, HL1, HH, HL2, LH = 28.5, 24.6, 32.8, 29.6, 32.0
BOSI, CHI = 8, 16
NC = len(A)
X0, X1 = 70, 1010
STEP = (X1 - X0) / NC; BW = STEP * 0.58
def cx(i): return X0 + STEP * (i + 0.5)
def py(p):
    lo, hi = 20, 34.5
    return 1060 - (p - lo) / (hi - lo) * (1060 - 420)

def candle_times():
    T = {}
    for i in range(0, 6): T[i] = lerp(S(3), E(3) - 0.2, i / 5)
    for i in range(6, 8): T[i] = lerp(S(4, 0.1), E(4) - 0.2, i - 6)
    T[8] = S(5, 0.45)
    for i in range(9, 12): T[i] = lerp(S(7, 0.05), E(7) - 0.2, (i - 9) / 2)
    for i in range(12, 14): T[i] = lerp(S(9), E(9) - 0.25, i - 12)
    T[14] = S(10, 0.0); T[15] = S(10, 0.25); T[16] = S(10, 0.55)
    for i in range(17, 21): T[i] = lerp(S(12, 0.05), E(12) - 0.1, (i - 17) / 3)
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

def draw_chart(d, t, alpha=1.0, full=False):
    T = candle_times()
    if full: t = 1e9
    a = alpha
    for i in range(NC):
        p = pr(t, T[i], 0.35 if i in (BOSI, CHI) else 0.22)
        if p <= 0: continue
        o, h, l, c = A[i]; e = ease(p)
        c2 = lerp(o, c, e); h2 = lerp(o, h, e) if h > o else o; l2 = lerp(o, l, e)
        draw_candle(d, i, o, max(h2, o, c2), min(l2, o, c2), c2, a)
    # swing labels
    for ci, txt, price, above in ((3, "H", H1, True), (5, "HL", HL1, False), (9, "HH", HH, True),
                                  (11, "HL", HL2, False), (13, "LH", LH, True)):
        q = a * pr(t, T[ci] + 0.25, 0.25)
        if q > 0:
            label(d, cx(ci), py(price) + (-48 if above else 34), txt, C(WHITE if txt != "LH" else ORANGE, q), 30)
    # BOS: dashed last high, then break
    t_lv, t_bos = S(5, 0.1), S(6, 0.05)
    q = pr(t, t_lv, 0.5)
    if q > 0:
        y = py(H1); x0 = cx(3); xe = lerp(x0, cx(BOSI) + 30, ease(q))
        dashed(d, x0, xe, y, C(ORANGE, a))
    q = pr(t, t_bos, 0.3)
    if q > 0:
        y = py(H1)
        label(d, (cx(3) + cx(BOSI)) / 2 + 10, y - 46, "BOS", C(WHITE, a * q), 34)
        circle(d, cx(BOSI), y, 28, C(ORANGE, a * q * (1 - pr(t, S(8), 0.3)) if not full else 0))
        if not full:
            ca = a * pr(t, t_bos + 0.2, 0.3) * (1 - pr(t, S(7, 0.6), 0.3))
            if ca > 0:
                callout(d, cx(13), py(24.2), cx(BOSI) + 16, py(29.4), ["CLOSED ABOVE", "THE LAST HIGH"], ca)
    # the last higher low
    t_hl = S(8, 0.25)
    q = pr(t, t_hl, 0.5)
    if q > 0:
        y = py(HL2); x0 = cx(11)
        xe = lerp(x0, (X1 - 10) if not full else cx(CHI) + 30, ease(q))
        if t >= S(11) and not full: xe = lerp(X1 - 10, cx(CHI) + 30, ease(pr(t, S(11), 0.3)))
        dashed(d, x0, xe, y, C(ORANGE, a))
        if not full:
            qc = a * q * (1 - pr(t, S(10, 0.5), 0.3))
            if qc > 0: circle(d, cx(11), py(HL2), 28, C(ORANGE, qc))
            ql = a * pr(t, t_hl + 0.3, 0.3) * (1 - pr(t, S(10, 0.4), 0.3))
            if ql > 0: label(d, cx(18) + 10, py(HL2) - 46, "LAST HIGHER LOW", C(WHITE, ql), 28)
    # CHoCH
    t_ch = S(11, 0.05)
    q = pr(t, t_ch, 0.3)
    if q > 0:
        y = py(HL2)
        label(d, cx(13.5), y + 14, "CHoCH", C(WHITE, a * q), 34)
        if not full:
            circle(d, cx(CHI), y, 28, C(ORANGE, a * q * (1 - pr(t, S(13), 0.3))))
            ca = a * pr(t, t_ch + 0.2, 0.3) * (1 - pr(t, S(12, 0.45), 0.3))
            if ca > 0:
                callout(d, cx(8), py(22.6), cx(CHI) - 8, py(27.9), ["CLOSED BELOW", "THE HIGHER LOW"], ca)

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
SEC = [("BOS VS CHoCH", 0, S(3) - 0.2), ("BREAK OF STRUCTURE", S(3) - 0.2, S(8) - 0.15),
       ("CHANGE OF CHARACTER", S(8) - 0.15, S(13) - 0.15), ("THE DIFFERENCE", S(13) - 0.15, S(15) - 0.15),
       ("HOW TO TRADE IT", S(15) - 0.15, S(18) - 0.15), ("FOLLOW FOR MORE", S(18) - 0.15, TOTAL + 1)]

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
    if t < S(2) + 0.4:  # hook: full chart preview
        a = pr(t, 0, 0.3) * (1 - pr(t, S(2), 0.35))
        if a > 0: draw_chart(d, t, a, full=True)
    else:
        a = pr(t, S(2) + 0.4, 0.3)
        if t >= S(15) - 0.2: a = 1 - 0.9 * pr(t, S(15) - 0.2, 0.4)
        if t >= S(18) - 0.2: a = 0.1 * (1 - pr(t, S(18) - 0.2, 0.3))
        if a > 0: draw_chart(d, t, a)
    # glow
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(arr + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    # overlays
    draw_title(d, t)
    emph(d, t, S(13, 0.05), E(13) + 0.2, "BOS = CONTINUATION", "CHoCH = REVERSAL", ORANGE)
    emph(d, t, S(14, 0.55), E(14) + 0.5, "BROKE THE HIGHER LOW?", "IT'S A SELL", RED)
    # how-to list
    if S(15) - 0.2 <= t < S(18) - 0.2:
        aa = 1 - pr(t, S(18) - 0.45, 0.25)
        items = [("1", "MARK THE LAST HIGH", "AND HIGHER LOW", S(15, 0.45)),
                 ("2", "CLOSE ABOVE = BOS", "STAY WITH TREND", S(16, 0.05)),
                 ("3", "CLOSE BELOW = CHoCH", "PULLBACK, THEN SELL", S(17, 0.05))]
        for k, (n, l1, l2, ts) in enumerate(items):
            a = pr(t, ts, 0.25) * aa
            if a <= 0: continue
            y = 500 + k * 230 + (1 - ease(a)) * 30
            d.ellipse([110, y, 200, y + 90], outline=C(TEAL, a), width=5)
            fw = d.textbbox((0, 0), n, font=BLACK(54))
            d.text((155 - (fw[2] - fw[0]) / 2 - fw[0], y + 45 - (fw[3] - fw[1]) / 2 - fw[1]), n, font=BLACK(54), fill=C(TEAL, a))
            d.text((240, y + (0 if l2 else 18)), l1, font=XB(56), fill=C(WHITE, a))
            if l2: d.text((240, y + 66), l2, font=XB(56), fill=C(RED if k == 2 else DGREY, a))
    if t >= S(18) - 0.2:
        b = pr(t, S(18), 0.35)
        f = BLACK(140); s1, s2 = "RICARDO ", "FX"
        w = d.textlength(s1 + s2, font=f); x = (W - w) / 2; y = 600 + (1 - ease(b)) * 30
        d.text((x, y), s1, font=f, fill=C(WHITE, b)); d.text((x + d.textlength(s1, font=f), y), s2, font=f, fill=C(ORANGE, b))
        c = pr(t, S(18, 0.45), 0.3)
        s = "COMMENT \"STRUCTURE\" FOR PART 2"; fp = XB(46)
        tw = d.textlength(s, font=fp)
        d.rounded_rectangle([W / 2 - tw / 2 - 36, 830, W / 2 + tw / 2 + 36, 920], radius=45, outline=C(TEAL, c), width=4)
        d.text((W / 2 - tw / 2, 850), s, font=fp, fill=C(TEAL, c))
        label(d, W / 2, 980, "Educational content. Not financial advice.", C(GREY, c), 30, MED(30))
    draw_caption(d, t)
    # watermark
    if t < S(18) - 0.2:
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
