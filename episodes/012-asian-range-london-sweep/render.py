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
# Asian range (0-9) between 33 and 37, London open (10), sweep of the Asian high (11),
# then the real move down through the Asian low (12-21).
A = [(35,36,34.2,35.6),(35.6,36.6,35,35.2),(35.2,35.6,33.6,34),(34,35.4,33,35),(35,37,34.8,36.5),
     (36.5,36.8,35.2,35.5),(35.5,36,34.2,34.6),(34.6,35.8,33.4,35.4),(35.4,36.7,35,36.2),(36.2,36.5,35.3,35.8),
     (35.8,36.8,35.5,36.6)]
A = [tuple(35 + (p - 35) * 1.5 for p in c) for c in A] + [  # Asian range widened to 32-38
     (36.9,41.5,36,35.3),
     (35.3,35.6,33.8,34.2),(34.2,34.6,31,31.5),(31.5,32.5,30.8,32),(32,32.2,28.5,29),(29,29.5,26,26.5),
     (26.5,27.5,25.8,27),(27,27.2,23.5,24),(24,24.5,21,21.5),(21.5,22.5,20.5,22),(22,22.2,19,19.5)]
SWI = 11
NC = len(A)
AH, AL = 38, 32  # Asian high / low
X0, X1 = 70, 1010
STEP = (X1 - X0) / NC; BW = STEP * 0.58
def cx(i): return X0 + STEP * (i + 0.5)
def mk_py(mirror):
    lo, hi = 17, 43
    def py(p):
        if mirror: p = 61 - p
        return 1040 - (p - lo) / (hi - lo) * (1040 - 440)
    return py

def candle_times(mode):
    """appear time per candle index for chart A (mode 'A') or chart B (mode 'B')"""
    T = {}
    if mode == "A":
        for i in range(0, 10): T[i] = lerp(S(3, 0.1), E(4) - 0.3, i / 9)
        T[10] = S(7, 0.55)
        T[SWI] = S(8, 0.0)
        for i in range(12, 17): T[i] = lerp(S(11, 0.35), E(11), (i - 12) / 4)
        for i in range(17, 22): T[i] = lerp(S(12), E(12) - 0.2, (i - 17) / 4)
    else:
        for i in range(0, 11): T[i] = lerp(S(14, 0.05), E(14), i / 10)
        T[SWI] = S(15, 0.0)
        for i in range(12, 22): T[i] = lerp(S(16, 0.0), S(16, 0.6), (i - 12) / 9)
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

def vdashed(d, x, y0, y1, col, w=3, dash=14, gap=10):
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

def xmarks(d, x0, x1, y, col, n=6):
    for k in range(n):
        xx = lerp(x0, x1, k / (n - 1))
        d.line([(xx - 8, y - 8), (xx + 8, y + 8)], fill=col, width=4)
        d.line([(xx - 8, y + 8), (xx + 8, y - 8)], fill=col, width=4)

def draw_chart(d, t, mode, alpha=1.0, full=False):
    mirror = mode == "B"
    py = mk_py(mirror)
    T = candle_times(mode)
    if full: t = 1e9
    a = alpha
    up = -1 if not mirror else 1  # direction "beyond the swept level"
    y_sw, y_ot = py(AH), py(AL)   # swept side line, other side line
    # timings
    if mode == "A":
        t_box, t_lv, t_st, t_lo, t_sw, t_brk = S(4, 0.45), S(5, 0.0), S(6, 0.0), S(7, 0.0), S(10, 0.0), S(11, 0.75)
    else:
        t_box, t_lv, t_st, t_lo, t_sw, t_brk = S(14, 0.3), S(14, 0.5), 1e9, 1e9, S(15, 0.55), 1e9
    # Asian range box (behind candles)
    q = pr(t, t_box, 0.4)
    if q > 0:
        xa, xb = cx(0) - BW, cx(9) + BW
        y1, y2 = sorted([y_sw, y_ot])
        d.rectangle([xa, y1, lerp(xa, xb, ease(q)), y2], fill=C((38, 28, 10), a * q))
    for i in range(NC):
        if i == SWI: continue
        p = pr(t, T[i], 0.22)
        if p <= 0: continue
        o, h, l, c = A[i]; e = ease(p)
        c2 = lerp(o, c, e); h2 = lerp(o, h, e) if h > o else o; l2 = lerp(o, l, e)
        draw_candle(d, py, i, o, max(h2, o, c2), min(l2, o, c2), c2, a)
    sw_t0 = T[SWI]; sw_dur = (E(9) - S(8)) if mode == "A" else (E(15) - S(15) - 0.3)
    if t >= sw_t0:
        o, h, l, c = sweep_state(t, sw_t0, sw_dur)
        draw_candle(d, py, SWI, o, h, l, c, a)
    # --- annotations ---
    nm_sw, nm_ot = ("ASIAN HIGH", "ASIAN LOW") if not mirror else ("ASIAN LOW", "ASIAN HIGH")
    q = pr(t, t_lv, 0.5)
    if q > 0:
        xe = lerp(cx(0) - BW, X1 - 10, ease(q))
        dashed(d, cx(0) - BW, xe, y_sw, C(ORANGE, a))
        lq = a * pr(t, t_lv + 0.2, 0.3)
        label(d, cx(18), y_sw + (-46 if up < 0 else 12), nm_sw, C(WHITE, lq), 30)
    q = pr(t, t_lv + (0.6 if mode == "A" else 0.2), 0.5)
    if q > 0:
        xe = lerp(cx(0) - BW, X1 - 10, ease(q))
        dashed(d, cx(0) - BW, xe, y_ot, C(ORANGE, a))
        lq = a * pr(t, t_lv + 0.8, 0.3)
        label(d, cx(18), y_ot + (12 if up < 0 else -46), nm_ot, C(WHITE, lq), 30)
    if not full and mode == "A":
        # stops resting outside the range
        q = pr(t, t_st, 0.3) * (1 - pr(t, S(9, 0.35), 0.3))
        if q > 0:
            xmarks(d, cx(1), cx(8), y_sw - 40, C(ORANGE, a * q))
            label(d, cx(4.5), y_sw - 104, "BUY STOPS", C(ORANGE, a * q), 32)
        q = pr(t, S(6, 0.55), 0.3) * (1 - pr(t, S(11, 0.7), 0.3))
        if q > 0:
            xmarks(d, cx(1), cx(8), y_ot + 40, C(ORANGE, a * q))
            label(d, cx(4.5), y_ot + 70, "SELL STOPS", C(ORANGE, a * q), 32)
        # London open marker
        q = pr(t, t_lo, 0.4) * (1 - pr(t, S(13), 0.4))
        if q > 0:
            xl = X0 + STEP * 10
            vdashed(d, xl, 440, lerp(440, 1030, ease(q)), C(DGREY, a * q))
            label(d, xl, 1045, "LONDON OPEN", C(DGREY, a * q), 26, BOLD(26))
    # sweep circle
    q = pr(t, t_sw, 0.3)
    if q > 0:
        yw = py(A[SWI][1])
        circle(d, cx(SWI), yw, 28, C(ORANGE, a * q))
        label(d, cx(SWI), yw + (-82 if up < 0 else 40), "SWEEP", C(WHITE, a * q), 30)
        if not full and mode == "A":
            ca = a * q * (1 - pr(t, S(11, 0.1), 0.3))
            if ca > 0:
                callout(d, cx(16), 420, cx(SWI) + 16, py(A[SWI][3]) - 6,
                        ["CLOSED BACK", "INSIDE THE RANGE"], ca)
    # break of the other side
    q = pr(t, t_brk, 0.3)
    if q > 0 and not full:
        circle(d, cx(13), y_ot, 26, C(ORANGE, a * q))
        label(d, cx(7), y_ot + 36, "LOW BROKEN", C(WHITE, a * q), 30)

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
SEC = [("ASIAN RANGE SWEEP", 0, S(3) - 0.2), ("THE ASIAN RANGE", S(3) - 0.2, S(7) - 0.15),
       ("THE LONDON SWEEP", S(7) - 0.15, S(11) - 0.15), ("THE REAL MOVE", S(11) - 0.15, S(14) - 0.15),
       ("FLIP IT", S(14) - 0.15, S(17) - 0.15), ("HOW TO TRADE IT", S(17) - 0.15, S(20) - 0.15),
       ("FOLLOW FOR MORE", S(20) - 0.15, TOTAL + 1)]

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
        if t >= S(17) - 0.2: a = 1 - 0.92 * pr(t, S(17) - 0.2, 0.4)
        if t >= S(20) - 0.2: a = 0.08 * (1 - pr(t, S(20) - 0.2, 0.3))
        if a > 0: draw_chart(d, t, "B", a)
    # glow
    arr = np.asarray(chart, np.float32)
    small = chart.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5))
    glow = np.asarray(small.resize((W, H), Image.BILINEAR), np.float32)
    arr = np.clip(arr + glow * 1.6, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr); d = ImageDraw.Draw(im)
    # overlays
    draw_title(d, t)
    emph(d, t, S(13, 0.25), E(13) + 0.25, "LONDON SWEEPS THE ASIAN HIGH", "IT'S A SELL", RED)
    emph(d, t, S(16, 0.5), E(16) + 0.25, "LONDON SWEEPS THE ASIAN LOW", "IT'S A BUY", TEAL)
    # how-to list
    if S(17) - 0.2 <= t < S(20) - 0.2:
        aa = 1 - pr(t, S(20) - 0.45, 0.25)
        items = [("1", "DON'T CHASE THE", "LONDON OPEN", S(17, 0.1)),
                 ("2", "WAIT FOR THE SWEEP", "+ CLOSE INSIDE", S(18, 0.3)),
                 ("3", "TARGET THE", "OTHER SIDE", S(19, 0.0))]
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
        s = "COMMENT \"ASIA\" FOR PART 2"; fp = XB(46)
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
