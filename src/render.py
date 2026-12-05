#!/usr/bin/env python3
"""Hermes x Qwen motion graphics renderer — Python/Pillow/numpy frame engine.
Usage:
  python3 render.py --smoke          # render sample frames for review
  python3 render.py                  # render all frames -> frames/f_%05d.jpg
  python3 render.py --range 100 200  # partial range
"""
import argparse, json, math, os, random, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1920, 1080
FPS = 30
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TL = json.load(open(os.path.join(HERE, "timeline.json")))
SCENES = TL["scenes"]
XF = TL["xfade"]

# ---------- palette ----------
CYAN = (0, 245, 255)
MAG = (255, 60, 172)
AMB = (255, 209, 102)
GRN = (57, 255, 20)
WHT = (242, 242, 247)
GRY = (150, 156, 170)
BG_TOP = (12, 12, 22)
BG_BOT = (4, 4, 9)

FONT_BLACK = "/usr/share/fonts/noto/NotoSans-Black.ttf"
FONT_BOLD = "/usr/share/fonts/noto/NotoSans-Bold.ttf"
FONT_REG = "/usr/share/fonts/noto/NotoSans-Regular.ttf"
_fcache = {}
def font(path, size):
    k = (path, size)
    if k not in _fcache:
        _fcache[k] = ImageFont.truetype(path, size)
    return _fcache[k]

# ---------- easing / timing ----------
def c01(x): return 0.0 if x < 0 else (1.0 if x > 1 else x)
def seg(t, a, b): return c01((t - a) / (b - a)) if b > a else (1.0 if t >= a else 0.0)
def eoc(x): x = c01(x); return 1 - (1 - x) ** 3          # easeOutCubic
def eio(x): x = c01(x); return x * x * (3 - 2 * x)        # smoothstep
def eob(x):                                          # easeOutBack
    x = c01(x); c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2
def lerp(a, b, x): return a + (b - a) * x

# ---------- sprite machinery ----------
_scale_cache = {}
def scaled(spr, sc):
    sc = round(sc, 2)
    if sc >= 0.995 and sc <= 1.005: return spr
    k = (id(spr), sc)
    if k not in _scale_cache:
        if len(_scale_cache) > 400: _scale_cache.clear()
        w, h = spr.size
        _scale_cache[k] = spr.resize((max(1, int(w * sc)), max(1, int(h * sc))), Image.LANCZOS)
    return _scale_cache[k]

def paste(img, spr, cx, cy, alpha=1.0, sc=1.0):
    if alpha <= 0.004: return
    s = scaled(spr, sc) if abs(sc - 1.0) > 0.005 else spr
    if alpha < 0.996:
        s = s.copy()
        a = s.getchannel("A").point(lambda v: int(v * alpha))
        s.putalpha(a)
    img.paste(s, (int(cx - s.size[0] / 2), int(cy - s.size[1] / 2)), s)

def make_text(text, fpath, size, color, glow=None, glow_r=None, tracking=0, alpha=255):
    """Render text sprite with optional outer glow. Returns RGBA."""
    f = font(fpath, size)
    gr = glow_r if glow_r is not None else max(6, int(size * 0.14))
    pad = gr * 3 + 12
    # measure with tracking
    widths = [f.getlength(ch) for ch in text]
    tw = int(sum(widths) + tracking * (len(text) - 1)) if text else 1
    asc, desc = f.getmetrics()
    th = asc + desc
    im = Image.new("RGBA", (tw + pad * 2, th + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    x = pad
    for ch, w in zip(text, widths):
        d.text((x, pad + asc), ch, font=f, fill=color + (alpha,), anchor="ls")
        x += w + tracking
    if glow:
        mask = im.getchannel("A")
        g1 = Image.new("RGBA", im.size, glow + (0,)); g1.putalpha(mask)
        g1 = g1.filter(ImageFilter.GaussianBlur(gr))
        g2 = Image.new("RGBA", im.size, glow + (0,)); g2.putalpha(mask)
        g2 = g2.filter(ImageFilter.GaussianBlur(gr * 2.2))
        out = Image.new("RGBA", im.size, (0, 0, 0, 0))
        out = Image.alpha_composite(out, g2)
        out = Image.alpha_composite(out, g1)
        out = Image.alpha_composite(out, im)
        return out
    return im

def make_radial(color, size, hardness=2.2, amax=255):
    """Soft radial dot sprite."""
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    r = np.sqrt((x - size / 2) ** 2 + (y - size / 2) ** 2) / (size / 2)
    a = np.clip(1 - r, 0, 1) ** hardness * amax
    im = np.zeros((size, size, 4), np.uint8)
    im[..., 0], im[..., 1], im[..., 2] = color
    im[..., 3] = a.astype(np.uint8)
    return Image.fromarray(im, "RGBA")

# ---------- precomputed layers ----------
def build_bg_base():
    g = np.zeros((H, W, 3), np.float32)
    for c in range(3):
        g[..., c] = np.linspace(BG_TOP[c], BG_BOT[c], H)[:, None]
    return Image.fromarray(g.astype(np.uint8), "RGB")

def build_vignette():
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.sqrt(((x - W / 2) / (W / 2)) ** 2 + ((y - H / 2) / (H / 2)) ** 2) / math.sqrt(2)
    a = np.clip(r, 0, 1) ** 2.4 * 200
    im = np.zeros((H, W, 4), np.uint8)
    im[..., 3] = a.astype(np.uint8)
    return Image.fromarray(im, "RGBA")

def build_dotgrid():
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for gx in range(36, W, 72):
        for gy in range(36, H, 72):
            d.ellipse([gx - 1, gy - 1, gx + 1, gy + 1], fill=(140, 160, 200, 14))
    return im

BG_BASE = build_bg_base()
VIGNETTE = build_vignette()
DOTGRID = build_dotgrid()
BLOB_CYAN = make_radial(CYAN, 420, hardness=2.6, amax=46)
BLOB_MAG = make_radial(MAG, 420, hardness=2.6, amax=40)
BLOB_AMB = make_radial(AMB, 420, hardness=2.6, amax=30)
DOT_CYAN = make_radial(CYAN, 46, 2.0, 235)
DOT_MAG = make_radial(MAG, 46, 2.0, 235)
DOT_AMB = make_radial(AMB, 46, 2.0, 235)
DOT_WHT = make_radial(WHT, 40, 2.0, 220)
DOT_GRN = make_radial(GRN, 40, 2.0, 220)
SCAN_BAR = make_radial(CYAN, 160, hardness=1.6, amax=150)

def build_grain():
    rng = np.random.default_rng(7)
    a = rng.integers(0, 10, (H, W), dtype=np.uint8)
    im = np.zeros((H, W, 4), np.uint8)
    im[..., 3] = a
    return Image.fromarray(im, "RGBA")
GRAIN = build_grain()

# particles (ambient field)
_rng = random.Random(42)
PARTICLES = []
for _ in range(150):
    PARTICLES.append({
        "x": _rng.uniform(0, W), "y": _rng.uniform(0, H),
        "vx": _rng.uniform(-14, 14), "vy": _rng.uniform(-9, 9),
        "r": _rng.choice([1, 1, 2, 2, 3]), "ph": _rng.uniform(0, 6.28),
        "c": _rng.choices([CYAN, WHT, MAG, AMB], [5, 4, 2, 1])[0],
        "a": _rng.uniform(0.12, 0.45)})

def render_bg(t, accent=CYAN):
    img = BG_BASE.copy()
    # nebula blobs (drifting, tinted toward scene accent)
    neb = Image.new("RGBA", (240, 135), (0, 0, 0, 0))
    blobs = [
        (BLOB_CYAN, 0.5 + 0.16 * math.sin(t * 0.11), 0.4 + 0.12 * math.sin(t * 0.07 + 2), 1.0),
        (BLOB_MAG, 0.16 + 0.13 * math.sin(t * 0.09 + 4), 0.62 + 0.1 * math.cos(t * 0.06), 0.8),
        (BLOB_AMB, 0.82 + 0.1 * math.sin(t * 0.08 + 1), 0.2 + 0.12 * math.sin(t * 0.12 + 3), 0.65),
    ]
    for spr, fx, fy, am in blobs:
        s = spr.resize((150, 150), Image.BILINEAR)
        if am < 0.99:
            s = s.copy(); s.putalpha(s.getchannel("A").point(lambda v: int(v * am)))
        neb.paste(s, (int(fx * 240 - 75), int(fy * 135 - 75)), s)
    neb = neb.resize((W, H), Image.BILINEAR)
    img = Image.alpha_composite(img.convert("RGBA"), neb).convert("RGB")
    # dot grid
    img = Image.alpha_composite(img.convert("RGBA"), DOTGRID).convert("RGB")
    # particles
    pl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    pd = ImageDraw.Draw(pl)
    for p in PARTICLES:
        x = (p["x"] + p["vx"] * t) % (W + 40) - 20
        y = (p["y"] + p["vy"] * t + 12 * math.sin(t * 0.3 + p["ph"])) % (H + 40) - 20
        tw = 0.65 + 0.35 * math.sin(t * 1.3 + p["ph"] * 3)
        a = int(255 * p["a"] * tw)
        if a < 6: continue
        r = p["r"]
        c = p["c"]
        pd.ellipse([x - r, y - r, x + r, y + r], fill=c + (a,))
    img = Image.alpha_composite(img.convert("RGBA"), pl).convert("RGB")
    return img

def finish_frame(img, t, gfade_in=1.0, gfade_out=1.0):
    img = Image.alpha_composite(img.convert("RGBA"), VIGNETTE)
    # grain (static, subtle)
    img = Image.alpha_composite(img, GRAIN)
    img = img.convert("RGB")
    dark = 1.0
    if gfade_in < 1.0: dark = min(dark, gfade_in)
    if gfade_out < 1.0: dark = min(dark, gfade_out)
    if dark < 0.999:
        black = Image.new("RGB", (W, H), (0, 0, 0))
        img = Image.blend(black, img, dark)
    return img

# ---------- vector helpers ----------
def glow_line(ov, p1, p2, color, width=2, ga=70, alpha=1.0):
    d = ImageDraw.Draw(ov)
    if alpha < 0.996:
        ga = int(ga * alpha); width = width
    d.line([p1, p2], fill=color + (int(ga * alpha),), width=width * 4)
    d.line([p1, p2], fill=color + (min(255, int(255 * alpha)),), width=width)

def glow_circle(ov, box, color, width=2, ga=80, alpha=1.0):
    d = ImageDraw.Draw(ov)
    d.ellipse(box, outline=color + (int(ga * alpha),), width=width * 4)
    d.ellipse(box, outline=color + (min(255, int(255 * alpha)),), width=width)

def card_sprite(w, h, border, title, sub=None, sub2=None, tf=FONT_BOLD, sf=FONT_REG,
                tsize=52, ssize=26, glow=None, fill=(16, 18, 30, 210)):
    pad = 34
    im = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([pad, pad, pad + w, pad + h], radius=18, fill=fill,
                        outline=border + (235,), width=2)
    # inner top accent line
    d.line([pad + 24, pad + 2, pad + w - 24, pad + 2], fill=border + (120,), width=2)
    cy = pad + h / 2
    cx = pad + w / 2
    t = make_text(title, tf, tsize, WHT, glow=glow or border, glow_r=8)
    s1 = make_text(sub, sf, ssize, border, glow=None) if sub else None
    s2 = make_text(sub2, sf, ssize - 4, (200, 205, 215), glow=None) if sub2 else None
    # lay out on visible-text rows (glow padding must not inflate block height)
    th = tsize * 1.18
    sh1 = ssize * 1.3 if s1 else 0
    sh2 = (ssize - 4) * 1.3 if s2 else 0
    gap = 16
    block = th + sh1 + sh2 + (gap if s1 else 0) + (gap if s2 else 0)
    y = cy - block / 2
    im.paste(t, (int(cx - t.size[0] / 2), int(y + th / 2 - t.size[1] / 2)), t)
    y += th + gap
    if s1:
        im.paste(s1, (int(cx - s1.size[0] / 2), int(y + sh1 / 2 - s1.size[1] / 2)), s1)
        y += sh1 + gap
    if s2:
        im.paste(s2, (int(cx - s2.size[0] / 2), int(y + sh2 / 2 - s2.size[1] / 2)), s2)
    return im

def check_sprite(size=34, color=GRN):
    im = Image.new("RGBA", (size * 2, size * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = size
    d.line([c - size * 0.42, c, c - size * 0.1, c + size * 0.34], fill=color + (255,), width=5, joint="curve")
    d.line([c - size * 0.1, c + size * 0.34, c + size * 0.5, c - size * 0.38], fill=color + (255,), width=5, joint="curve")
    g = im.filter(ImageFilter.GaussianBlur(6))
    out = Image.alpha_composite(g, im)
    return out

# prebuilt common sprites
SP_CHECK = check_sprite()
CARD_HERMES = card_sprite(560, 190, CYAN, "HERMES AGENT", "DIRECTOR", "plans · codes · runs · checks", tsize=54, ssize=27, glow=CYAN)
CARD_QWEN = card_sprite(560, 190, MAG, "QWEN 4 · 35B", "THE MIND", "thirty-five billion parameters", tsize=54, ssize=27, glow=MAG)
SPARK_BAR = card_sprite(760, 84, AMB, "DGX SPARK · LOCAL HARDWARE", tf=FONT_BOLD, tsize=34, glow=AMB, fill=(20, 18, 12, 200))

T_KICKER_S1 = make_text("A  H E R M E S  A G E N T  E X P L A I N E R", FONT_BOLD, 30, CYAN, glow=CYAN, glow_r=6)
T_MOTION = make_text("MOTION", FONT_BLACK, 168, WHT, glow=CYAN, glow_r=22)
T_GRAPHICS = make_text("GRAPHICS", FONT_BLACK, 168, WHT, glow=MAG, glow_r=22)
T_S1_SUB = make_text("made local  ·  powered by Qwen", FONT_BOLD, 46, AMB, glow=AMB, glow_r=10)
T_S1_CHIP = make_text("Qwen4 35B  ·  DGX Spark", FONT_REG, 30, (190, 196, 210), glow=None)

T_STACK_HDR = make_text("THE STACK", FONT_BLACK, 64, CYAN, glow=CYAN, glow_r=12)
T_LOOP_HDR = make_text("THE LOOP", FONT_BLACK, 72, AMB, glow=AMB, glow_r=14)

def station_sprite(label, color, lit):
    im = Image.new("RGBA", (300, 170), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx, cy = 150, 58
    col = color if lit else (120, 126, 140)
    # icon box
    bw, bh = 74, 60
    box = [cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2]
    if lit:
        g = Image.new("RGBA", im.size, (0, 0, 0, 0))
        gd = ImageDraw.Draw(g)
        gd.rounded_rectangle(box, radius=12, outline=color + (160,), width=10)
        g = g.filter(ImageFilter.GaussianBlur(7))
        im = Image.alpha_composite(im, g)
        d = ImageDraw.Draw(im)
    d.rounded_rectangle(box, radius=12, outline=col + ((255 if lit else 160),), width=2)
    # per-icon glyph
    if label == "STORYBOARD":
        for i in range(3):
            d.line([cx - 20, cy - 14 + i * 14, cx + 20 - i * 8, cy - 14 + i * 14], fill=col + (220,), width=3)
    elif label == "CODE":
        t = make_text("</>", FONT_BLACK, 34, col, glow=None)
        im.alpha_composite(t, (int(cx - t.size[0] / 2), int(cy - t.size[1] / 2)))
    elif label == "RENDER":
        d.rectangle([cx - 24, cy - 16, cx + 24, cy + 16], outline=col + (220,), width=3)
        d.rectangle([cx - 14, cy - 8, cx + 14, cy + 8], fill=col + (90,))
    else:  # ASSEMBLE — film strip
        d.rectangle([cx - 26, cy - 15, cx + 26, cy + 15], outline=col + (220,), width=3)
        for i in range(4):
            d.rectangle([cx - 22 + i * 13, cy - 12, cx - 15 + i * 13, cy - 7], fill=col + (200,))
            d.rectangle([cx - 22 + i * 13, cy + 7, cx - 15 + i * 13, cy + 12], fill=col + (200,))
    t = make_text(label, FONT_BOLD, 27, WHT if lit else (150, 156, 170), glow=color if lit else None, glow_r=8)
    im.alpha_composite(t, (int(150 - t.size[0] / 2), 104))
    return im

STATIONS = ["STORYBOARD", "CODE", "RENDER", "ASSEMBLE"]
ST_COLOR = [CYAN, MAG, AMB, GRN]
ST_DIM = [station_sprite(l, c, False) for l, c in zip(STATIONS, ST_COLOR)]
ST_LIT = [station_sprite(l, c, True) for l, c in zip(STATIONS, ST_COLOR)]

T_NOCLOUD = [make_text(t_, FONT_BLACK, 84, WHT, glow=MAG, glow_r=12) for t_ in
             ["RENDER FARMS", "PER-FRAME FEES", "CLOUD QUEUES"]]
T_S4_BOT = make_text("a director, a model & a machine that never sleeps", FONT_BOLD, 40, CYAN, glow=CYAN, glow_r=9)

def mini_frame_sprite(i):
    rng = random.Random(100 + i)
    im = Image.new("RGBA", (230, 150), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([2, 2, 228, 148], radius=10, fill=(18, 20, 32, 235), outline=(90, 100, 130, 200), width=2)
    hues = [(0, 245, 255), (255, 60, 172), (255, 209, 102), (57, 255, 20)]
    c = hues[i % 4]
    d.rounded_rectangle([16, 18, 16 + rng.randint(60, 150), 44], radius=6, fill=c + (140,))
    for k in range(3):
        d.ellipse([20 + k * 22, 118, 32 + k * 22, 130], fill=(c[0], c[1], c[2], 160) if k == i % 3 else (120, 130, 150, 140))
    d.line([16, 62, 214, 62], fill=(120, 130, 160, 90), width=2)
    return im
MINI_FRAMES = [mini_frame_sprite(i) for i in range(9)]

T_VERIFY_HDR = make_text("VERIFY", FONT_BLACK, 64, GRN, glow=GRN, glow_r=12)
T_S5_CHECK = make_text("nothing ships unchecked", FONT_BOLD, 40, (212, 218, 230), glow=None)
T_REVISE = make_text("REVISE  →  RE-RUN", FONT_BOLD, 38, MAG, glow=MAG, glow_r=9)

T_SHIELD_TITLE = make_text("YOUR HARDWARE. YOUR IDEAS.", FONT_BLACK, 62, WHT, glow=CYAN, glow_r=14)
CHIP_QWEN = card_sprite(400, 74, CYAN, "SPARK · QWEN 4", tf=FONT_BOLD, tsize=32, glow=CYAN)
CHIP_FISH = card_sprite(400, 74, MAG, "SPARK · FISH AUDIO", tf=FONT_BOLD, tsize=32, glow=MAG)
T_PFT = [make_text("PRIVATE", FONT_BLACK, 44, CYAN, glow=CYAN, glow_r=9),
         make_text("FAST", FONT_BLACK, 44, AMB, glow=AMB, glow_r=9),
         make_text("UNLIMITED", FONT_BLACK, 44, GRN, glow=GRN, glow_r=9)]

T_END_H = make_text("HERMES", FONT_BLACK, 130, CYAN, glow=CYAN, glow_r=20)
T_END_X = make_text("×", FONT_BLACK, 90, AMB, glow=AMB, glow_r=14)
T_END_Q = make_text("QWEN", FONT_BLACK, 130, MAG, glow=MAG, glow_r=20)
T_END_SUB = make_text("Motion graphics, made local.", FONT_BOLD, 52, WHT, glow=CYAN, glow_r=10)
T_END_FOOT = make_text("script · code · render · voice  —  on two DGX Sparks", FONT_REG, 34, (195, 200, 214), glow=None)
T_END_SMF = make_text("S M F   W O R K S", FONT_BOLD, 30, AMB, glow=AMB, glow_r=7)

# ---------- scenes ----------
def scene1(img, tl, D, sa):
    cx, cy = W / 2, H / 2
    # burst particles
    u = seg(tl, 0.7, 3.0)
    if 0 < u < 1 or tl < 4.2:
        e = eoc(u)
        fade = 1 - seg(tl, 2.6, 4.2)
        if fade > 0:
            ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            d = ImageDraw.Draw(ov)
            rng = random.Random(11)
            for i in range(90):
                ang = rng.uniform(0, 2 * math.pi)
                dist = (260 + rng.uniform(0, 560)) * e
                x, y = cx + math.cos(ang) * dist, cy + math.sin(ang) * dist * 0.62
                r = rng.uniform(1.5, 4)
                a = int(200 * fade * (1 - 0.5 * rng.random()))
                col = rng.choices([CYAN, WHT, MAG, AMB], [5, 3, 2, 2])[0]
                d.ellipse([x - r, y - r, x + r, y + r], fill=col + (a,))
            img.alpha_composite(ov)
    # glow ring behind title (breathing)
    ring_a = 0.35 + 0.2 * math.sin(tl * 1.4)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    glow_circle(ov, [cx - 430, cy - 240, cx + 430, cy + 240], CYAN, width=1, ga=int(15 * ring_a * sa), alpha=sa)
    img.alpha_composite(ov)
    # kicker
    a = seg(tl, 0.55, 1.15) * sa
    if a > 0:
        paste(img, T_KICKER_S1, cx, cy - 235, alpha=a * 0.92)
    # MOTION / GRAPHICS
    for txt, t0, y0, dy in [(T_MOTION, 0.95, cy - 90, -26), (T_GRAPHICS, 1.25, cy + 78, 26)]:
        u = seg(tl, t0, t0 + 0.85)
        if u <= 0: continue
        e = eob(u)
        sc = lerp(1.35, 1.0, e)
        yy = y0 + dy * (1 - eoc(u))
        paste(img, txt, cx, yy, alpha=min(1, u * 1.4) * sa, sc=sc)
    # underline + sub
    u = seg(tl, 2.15, 2.75)
    if u > 0:
        hw = 470 * eoc(u)
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        glow_line(ov, (cx - hw, cy + 168), (cx + hw, cy + 168), AMB, width=2, ga=90, alpha=sa)
        img.alpha_composite(ov)
    a = seg(tl, 2.45, 3.05) * sa
    if a > 0:
        paste(img, T_S1_SUB, cx, cy + 225, alpha=a)
    # chip bottom
    a = seg(tl, 3.4, 4.0) * sa
    if a > 0:
        paste(img, T_S1_CHIP, cx, H - 96, alpha=a * 0.85)

def scene2(img, tl, D, sa):
    # header
    a = seg(tl, 0.35, 0.9) * sa
    if a > 0:
        paste(img, T_STACK_HDR, 150 + T_STACK_HDR.size[0] / 2 - 30, 110, alpha=a)
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        hw = 190 * eoc(seg(tl, 0.6, 1.2))
        glow_line(ov, (120, 152), (120 + hw, 152), CYAN, width=2, ga=80, alpha=sa)
        img.alpha_composite(ov)
    # nodes
    top_y, bot_y = 330, 700
    u1 = seg(tl, 0.7, 1.5); u2 = seg(tl, 3.9, 4.7)
    if u1 > 0:
        e = eoc(u1)
        paste(img, CARD_HERMES, W / 2, lerp(top_y - 90, top_y, e), alpha=min(1, u1 * 1.5) * sa)
    if u2 > 0:
        e = eoc(u2)
        paste(img, CARD_QWEN, W / 2, lerp(bot_y + 90, bot_y, e), alpha=min(1, u2 * 1.5) * sa)
    # connector + traveling pulses
    uc = seg(tl, 2.1, 2.8)
    if uc > 0:
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        y1 = top_y + 100; y2 = lerp(top_y + 100, bot_y - 100, eoc(uc))
        glow_line(ov, (W / 2, y1), (W / 2, y2), CYAN, width=2, ga=60, alpha=sa)
        if uc >= 1:
            for k, (tt, col) in enumerate([(0.0, DOT_MAG), (0.5, DOT_CYAN)]):
                ph = ((tl * 0.45 + tt) % 1.0)
                py = lerp(y1, y2, ph)
                pa = math.sin(ph * math.pi)
                paste(img, col, W / 2, py, alpha=pa * 0.9 * sa, sc=0.7 + 0.3 * pa)
        img.alpha_composite(ov)
    # sublabels pop with narration
    a = seg(tl, 5.6, 6.2) * sa
    if a > 0:
        t = make_text("checks its own work", FONT_REG, 28, (200, 206, 218), glow=None)
        paste(img, t, W / 2 + 430, top_y, alpha=a * 0.9)
    # spark bar
    u = seg(tl, 9.6, 10.5)
    if u > 0:
        e = eoc(u)
        sc = lerp(0.86, 1.0, e)
        paste(img, SPARK_BAR, W / 2, 920, alpha=min(1, u * 1.6) * sa, sc=sc)
    # breathing glow around nodes
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    br = 0.5 + 0.5 * math.sin(tl * 1.1)
    if u1 >= 1:
        paste(img, DOT_CYAN, W / 2 - 330, top_y, alpha=(0.25 + 0.2 * br) * sa, sc=0.8)
    if u2 >= 1:
        paste(img, DOT_MAG, W / 2 + 330, bot_y, alpha=(0.25 + 0.2 * (1 - br)) * sa, sc=0.8)
    img.alpha_composite(ov)

def scene3(img, tl, D, sa):
    cx, cy = W / 2, H / 2 + 30
    R = 305
    # header
    a = seg(tl, 0.3, 0.85) * sa
    if a > 0:
        paste(img, T_LOOP_HDR, cx, 108, alpha=a)
    # ring (dashed, slow rotate)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    ring_a = 0.5 * sa * seg(tl, 0.4, 1.0)
    n_seg = 36
    rot = tl * 0.12
    for i in range(n_seg):
        a0 = math.degrees(rot + i * 2 * math.pi / n_seg)
        d.arc([cx - R, cy - R, cx + R, cy + R], start=a0, end=a0 + 5.4, fill=(160, 170, 200, int(70 * ring_a)), width=2)
    # station angles: top, right, bottom, left
    ang = [-math.pi / 2, 0, math.pi / 2, math.pi]
    pos = [(cx + math.cos(a_) * R, cy + math.sin(a_) * R) for a_ in ang]
    # highlight times synced to narration
    hi = [1.9, 4.1, 7.3, 9.9]
    for i in range(4):
        u = seg(tl, hi[i], hi[i] + 0.5)
        x, y = pos[i]
        if u > 0:
            pop = 1 + 0.18 * math.sin(min(1, u) * math.pi)
            paste(img, ST_LIT[i], x, y, alpha=min(1, u * 1.6) * sa, sc=pop)
        else:
            paste(img, ST_DIM[i], x, y, alpha=0.9 * sa)
    # traveling pulse between stations
    if tl > 1.2:
        bounds = [1.2] + hi + [12.6]
        for i in range(4):
            t0, t1 = bounds[i], bounds[i + 1]
            if t0 <= tl <= t1:
                u = seg(tl, t0, t1)
                e = eio(u)
                a_from = ang[i]
                a_to = ang[(i + 1) % 4]
                # handle wrap for last->first
                aa = lerp(a_from, a_to if i < 3 else a_to + 2 * math.pi, e)
                px, py = cx + math.cos(aa) * R, cy + math.sin(aa) * R
                paste(img, DOT_AMB, px, py, alpha=0.95 * sa, sc=0.85)
                break
    img.alpha_composite(ov)
    # center: checks accumulating
    done = sum(1 for h in hi if tl > h + 0.4)
    for i in range(done):
        u = seg(tl, hi[i] + 0.4, hi[i] + 0.8)
        x = cx - 66 + (i % 2) * 66 + (i // 2) * 0
        y = cy - 40 + (i // 2) * 56
        paste(img, SP_CHECK, cx - 40 + (i % 2) * 80, cy - 30 + (i // 2) * 62,
              alpha=min(1, u) * sa, sc=0.5 + 0.5 * eob(u))
    # center caption
    a = seg(tl, 1.0, 1.6) * sa
    if a > 0:
        t = make_text("one prompt in", FONT_REG, 30, (190, 196, 210), glow=None)
        paste(img, t, cx, cy + 96, alpha=a * 0.8)

def scene4(img, tl, D, sa):
    x0 = 170
    ys = [300, 450, 600]
    hits = [0.6, 2.0, 3.4]     # appear
    strikes = [1.5, 2.9, 4.7]  # slash
    for i in range(3):
        u = seg(tl, hits[i], hits[i] + 0.5)
        if u <= 0: continue
        e = eoc(u)
        spr = T_NOCLOUD[i]
        dim = 1 - 0.62 * seg(tl, strikes[i], strikes[i] + 0.4)
        paste(img, spr, x0 + spr.size[0] / 2 - 40, ys[i], alpha=min(1, u * 1.5) * dim * sa)
        us = seg(tl, strikes[i], strikes[i] + 0.45)
        if us > 0:
            ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            wdt = (spr.size[0] - 60) * eoc(us)
            glow_line(ov, (x0 - 20, ys[i] + 8), (x0 - 20 + wdt, ys[i] + 8), MAG, width=3, ga=110, alpha=sa)
            img.alpha_composite(ov)
    # machine glyph right
    mx, my = 1430, 430
    ma = seg(tl, 0.9, 1.6) * sa
    if ma > 0:
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        jit = int(1.2 * math.sin(tl * 22))
        d.rounded_rectangle([mx, my + jit, mx + 300, my + 220 + jit], radius=14,
                            outline=(170, 180, 205, int(200 * ma)), width=2, fill=(14, 16, 26, int(160 * ma)))
        for r in range(3):
            d.line([mx + 20, my + 55 + r * 55 + jit, mx + 280, my + 55 + r * 55 + jit],
                   fill=(110, 120, 145, int(120 * ma)), width=2)
            for k in range(2):
                on = (int(tl * 3.2) + r * 2 + k) % 3 != 0
                col = GRN if on else (70, 80, 90)
                d.ellipse([mx + 245 + k * 18, my + 48 + r * 55 + jit, mx + 255 + k * 18, my + 58 + r * 55 + jit],
                          fill=col + (int(230 * ma),))
        img.alpha_composite(ov)
        t = make_text("the machine that never sleeps", FONT_REG, 26, (185, 192, 208), glow=None)
        paste(img, t, mx + 150, my + 262, alpha=ma * 0.85)
    # bottom line
    a = seg(tl, 5.5, 6.2) * sa
    if a > 0:
        paste(img, T_S4_BOT, W / 2, 880, alpha=a)
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        hw = 380 * eoc(seg(tl, 5.8, 6.5))
        glow_line(ov, (W / 2 - hw, 916), (W / 2 + hw, 916), CYAN, width=2, ga=70, alpha=sa)
        img.alpha_composite(ov)

def scene5(img, tl, D, sa):
    a = seg(tl, 0.3, 0.85) * sa
    if a > 0:
        paste(img, T_VERIFY_HDR, 150 + T_VERIFY_HDR.size[0] / 2 - 30, 110, alpha=a)
    # early right-side line to balance composition
    a = seg(tl, 0.7, 1.3) * (1 - seg(tl, 5.8, 6.3)) * sa
    if a > 0:
        paste(img, T_S5_CHECK, 1420, 300, alpha=a * 0.95)
    # 3x3 mini frame grid (left)
    gx0, gy0, cw, ch, gap = 170, 230, 230, 150, 26
    for i in range(9):
        r_, c_ = divmod(i, 3)
        u = seg(tl, 0.55 + i * 0.09, 0.95 + i * 0.09)
        if u <= 0: continue
        x = gx0 + c_ * (cw + gap); y = gy0 + r_ * (ch + gap)
        paste(img, MINI_FRAMES[i], x + cw / 2, y + ch / 2, alpha=min(1, u * 1.5) * sa, sc=lerp(0.9, 1, eoc(u)))
        # check as scan passes
        scan_x = lerp(gx0 - 60, gx0 + 3 * cw + 2 * gap + 60, seg(tl, 2.2, 5.6))
        if scan_x > x + cw / 2 and tl > 2.2:
            cu = seg(tl, 2.2 + (x + cw / 2 - gx0) / (3 * cw + 2 * gap + 120) * 3.4, 0)
            cu = c01((scan_x - (x + cw / 2)) / 90)
            paste(img, SP_CHECK, x + cw - 26, y + 24, alpha=cu * sa, sc=0.55 + 0.45 * eob(cu))
    # scan bar
    if 2.0 < tl < 5.8:
        sx = lerp(gx0 - 60, gx0 + 3 * cw + 2 * gap + 60, seg(tl, 2.2, 5.6))
        sb = SCAN_BAR.resize((90, 560), Image.BILINEAR)
        paste(img, sb, sx, gy0 + (ch * 3 + gap * 2) / 2, alpha=0.8 * sa)
    # right: revise loop
    rx, ry = 1420, 430
    ra = seg(tl, 6.0, 6.7) * sa
    if ra > 0:
        paste(img, T_REVISE, rx + 130, ry - 150, alpha=ra)
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        R2 = 105
        spin = tl * 1.6
        prog = eio(seg(tl, 6.2, 7.4))
        n = max(2, int(26 * prog))
        for i in range(n):
            a0 = spin + i * (2 * math.pi / 30)
            d.arc([rx - R2, ry - R2, rx + R2, ry + R2], start=math.degrees(a0),
                  end=math.degrees(a0 + 0.16), fill=MAG + (int(210 * ra),), width=5)
        # arrowhead
        ah = spin + n * (2 * math.pi / 30)
        hx, hy = rx + math.cos(ah) * R2, ry + math.sin(ah) * R2
        d.polygon([(hx + 14, hy), (hx - 8, hy - 12), (hx - 4, hy + 13)], fill=MAG + (int(230 * ra),))
        img.alpha_composite(ov)
        t = make_text("QWEN", FONT_BLACK, 40, MAG, glow=MAG, glow_r=9)
        paste(img, t, rx, ry, alpha=ra)
    # bottom caption
    words = ["measured", "verified", "revised"]
    for i, wd in enumerate(words):
        a2 = seg(tl, 2.4 + i * 1.5, 2.9 + i * 1.5) * sa
        if a2 > 0:
            t = make_text(wd, FONT_BOLD, 34, GRN if i < 2 else MAG, glow=GRN if i < 2 else MAG, glow_r=7)
            paste(img, t, 400 + i * 260, 920, alpha=a2 * 0.95)

def scene6(img, tl, D, sa):
    a = seg(tl, 0.3, 0.9) * sa
    if a > 0:
        paste(img, T_SHIELD_TITLE, W / 2, 130, alpha=a)
    # shield draws
    cx, cy = W / 2, 460
    prog = eio(seg(tl, 0.6, 2.3))
    pts = [(cx + dx, cy + dy) for dx, dy in
           [(0, -120), (96, -74), (96, 26), (0, 128), (-96, 26), (-96, -74)]]
    per = [math.dist(pts[i], pts[(i + 1) % 6]) for i in range(6)]
    total = sum(per)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    if prog > 0:
        target = prog * total
        path = [pts[0]]
        drawn = 0.0
        for i in range(6):
            if drawn >= target:
                break
            p1, p2 = pts[i], pts[(i + 1) % 6]
            u = min(1.0, (target - drawn) / per[i])
            path.append((lerp(p1[0], p2[0], u), lerp(p1[1], p2[1], u)))
            drawn += per[i]
        if len(path) >= 2:
            d2 = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            dd = ImageDraw.Draw(d2)
            dd.line(path, fill=CYAN + (70,), width=10, joint="curve")
            d2 = d2.filter(ImageFilter.GaussianBlur(5))
            ov = Image.alpha_composite(d2, ov)
            d = ImageDraw.Draw(ov)
            d.line(path, fill=CYAN + (235,), width=3, joint="curve")
        if prog >= 1:
            # inner keyhole glow pulse
            br = 0.5 + 0.5 * math.sin(tl * 2.0)
            d.ellipse([cx - 26, cy - 34, cx + 26, cy + 18], outline=CYAN + (int((140 + 80 * br)),), width=3)
            d.ellipse([cx - 8, cy + 6, cx + 8, cy + 22], fill=CYAN + (int((140 + 80 * br)),))
        img.alpha_composite(ov)
    # chips
    u1 = seg(tl, 1.7, 2.4); u2 = seg(tl, 2.2, 2.9)
    if u1 > 0:
        e = eoc(u1)
        paste(img, CHIP_QWEN, lerp(-260, 430, e), cy + 10, alpha=min(1, u1 * 1.5) * sa)
    if u2 > 0:
        e = eoc(u2)
        paste(img, CHIP_FISH, lerp(W + 260, W - 430, e), cy + 10, alpha=min(1, u2 * 1.5) * sa)
    # links chips->shield with pulses
    if u1 >= 1 or u2 >= 1:
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        if u1 >= 1:
            glow_line(ov, (430 + 200, cy + 10), (cx - 100, cy + 10), CYAN, width=1, ga=50, alpha=sa)
            ph = (tl * 0.6) % 1
            paste(img, DOT_CYAN, lerp(630, cx - 100, ph), cy + 10, alpha=0.8 * sa, sc=0.5)
        if u2 >= 1:
            glow_line(ov, (W - 430 - 200, cy + 10), (cx + 100, cy + 10), MAG, width=1, ga=50, alpha=sa)
            ph = (tl * 0.6 + 0.5) % 1
            paste(img, DOT_MAG, lerp(W - 630, cx + 100, ph), cy + 10, alpha=0.8 * sa, sc=0.5)
        img.alpha_composite(ov)
    # PRIVATE FAST UNLIMITED
    xs = [560, 960, 1400]
    for i, (wd, x) in enumerate(zip(T_PFT, xs)):
        a2 = seg(tl, 5.4 + i * 0.9, 5.9 + i * 0.9)
        if a2 > 0:
            e = eob(a2)
            paste(img, wd, x, 790, alpha=min(1, a2 * 1.6) * sa, sc=lerp(0.7, 1, e))
            # small icon above
            ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            d = ImageDraw.Draw(ov)
            col = [CYAN, AMB, GRN][i]
            ia = min(1, a2 * 1.6) * sa
            if i == 0:  # lock
                d.rounded_rectangle([x - 16, 706, x + 16, 738], radius=5, outline=col + (int(230 * ia),), width=3)
                d.arc([x - 10, 692, x + 10, 716], start=180, end=360, fill=col + (int(230 * ia),), width=3)
            elif i == 1:  # bolt
                d.polygon([(x + 4, 690), (x - 12, 718), (x - 1, 718), (x - 5, 740), (x + 12, 710), (x + 1, 710)],
                          fill=col + (int(230 * ia),))
            else:  # infinity
                d.ellipse([x - 26, 704, x - 2, 728], outline=col + (int(230 * ia),), width=3)
                d.ellipse([x + 2, 704, x + 26, 728], outline=col + (int(230 * ia),), width=3)
            img.alpha_composite(ov)

def scene7(img, tl, D, sa):
    cx, cy = W / 2, 400
    # HERMES × QWEN (measured layout)
    trio = [(T_END_H, 0.5, T_END_H.size[0] - 144), (T_END_X, 0.9, T_END_X.size[0] - 108),
            (T_END_Q, 0.7, T_END_Q.size[0] - 144)]
    gap = 52
    total_w = sum(v for _, _, v in trio) + 2 * gap
    x = cx - total_w / 2
    for spr, t0, visw in trio:
        xc = x + visw / 2
        x += visw + gap
        u = seg(tl, t0, t0 + 0.8)
        if u <= 0: continue
        e = eob(u)
        paste(img, spr, xc, cy, alpha=min(1, u * 1.5) * sa, sc=lerp(1.3, 1.0, e))
    # underline + sub
    u = seg(tl, 2.6, 3.3)
    if u > 0:
        hw = 420 * eoc(u)
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        glow_line(ov, (cx - hw, cy + 110), (cx + hw, cy + 110), AMB, width=2, ga=80, alpha=sa)
        img.alpha_composite(ov)
    a = seg(tl, 2.9, 3.6) * sa
    if a > 0:
        paste(img, T_END_SUB, cx, cy + 190, alpha=a)
    # footer + smf
    a = seg(tl, 5.2, 6.0) * sa
    if a > 0:
        paste(img, T_END_FOOT, cx, cy + 290, alpha=a * 0.9)
    a = seg(tl, 7.4, 8.2) * sa
    if a > 0:
        br = 0.7 + 0.3 * math.sin(tl * 1.6)
        paste(img, T_END_SMF, cx, H - 110, alpha=a * br)
    # ambient sparkle ring
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for k in range(3):
        ph = (tl * 0.25 + k / 3) % 1
        rr = 240 + ph * 260
        aa = int(46 * (1 - ph) * sa)
        if aa > 4:
            d = ImageDraw.Draw(ov)
            d.ellipse([cx - rr, cy - rr * 0.5, cx + rr, cy + rr * 0.5], outline=CYAN + (aa,), width=1)
    img.alpha_composite(ov)

SCENE_FNS = [scene1, scene2, scene3, scene4, scene5, scene6, scene7]

# ---------- main ----------
def render_frame(fi):
    t = fi / FPS
    # find active scenes
    active = []
    for i, s in enumerate(SCENES):
        st, en = s["start"], s["start"] + s["dur"]
        if st - 1e-6 <= t < en - 1e-6:
            tl = t - st
            # scene alpha: fade in over XF (skip for first), fade out over XF (skip for last)
            a_in = 1.0 if i == 0 else c01(tl / XF)
            a_out = 1.0 if i == len(SCENES) - 1 else c01((s["dur"] - tl) / XF)
            sa = min(a_in, a_out) ** 1.2
            if sa > 0.004:
                active.append((i, tl, sa))
    img = render_bg(t)
    if not active:
        img = img.convert("RGBA")
    for i, tl, sa in active:
        img = img.convert("RGBA")
        SCENE_FNS[i](img, tl, SCENES[i]["dur"], sa)
        img = img.convert("RGB")
    # global fades
    g_in = c01(t / 0.55)
    g_out = c01((TL["total"] - t) / 1.3)
    img = finish_frame(img, t, g_in, g_out)
    return img

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--range", type=int, nargs=2)
    args = ap.parse_args()
    if args.smoke:
        outdir = os.path.join(ROOT, "render", "smoke")
        os.makedirs(outdir, exist_ok=True)
        picks = []
        for i, s in enumerate(SCENES):
            for frac in (0.32, 0.68):
                fi = int((s["start"] + s["dur"] * frac) * FPS)
                picks.append(min(fi, TL["frames"] - 1))
        picks += [int(TL["frames"] * 0.5) - 8, int(TL["frames"] * 0.5) + 8]
        picks = sorted(set(picks))
        for fi in picks:
            render_frame(fi).save(os.path.join(outdir, f"f_{fi:05d}.jpg"), quality=90)
            print("smoke", fi, flush=True)
        print("SMOKE DONE", len(picks))
    else:
        outdir = os.path.join(ROOT, "frames")
        os.makedirs(outdir, exist_ok=True)
        lo, hi = args.range or (0, TL["frames"])
        import time
        t0 = time.time()
        for fi in range(lo, hi):
            dest = os.path.join(outdir, f"f_{fi:05d}.jpg")
            if os.path.exists(dest):
                continue
            render_frame(fi).save(dest, quality=92)
            if fi % 150 == 0:
                el = time.time() - t0
                print(f"frame {fi}/{hi}  {el:.0f}s elapsed", flush=True)
        print("RENDER DONE", hi - lo, "frames in", round(time.time() - t0), "s")

if __name__ == "__main__":
    main()