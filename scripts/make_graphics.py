#!/usr/bin/env python3
"""Build the README / docs graphics and benchmark tables from benchmark results (dev only).

    python scripts/make_graphics.py --bench BENCH_DIR --fonts FONT_DIR --out docs/images

Needs system Python 3.11+ with Pillow, numpy and fontTools (OpenEXR only for passes.jpg). It is
not part of the extension and is not shipped in the zip.

BENCH_DIR holds the output of tests/showcase.py for the showcase scene:
  cycles_default.json, cycles_<N>.json, dlssr.json   {"name", "seconds" (per frame), "gpu", ...}
  <name>_0012.png                                    the frame that is compared
  passes_0012.exr                                    optional: multilayer EXR -> passes.jpg
Every sub-folder of BENCH_DIR laid out the same way is an extra scene (for example a scene lit
mostly by bounced light). An optional scene.json there sets {"title", "blend", "frame", "crops"}.

Writes
  assets/banner.svg            title banner (text converted to paths, renders the same anywhere)
  OUT/compare.jpg              full frame, left Cycles at its defaults, right DLSSR
  OUT/crops.jpg                100% crops, Cycles defaults / equal time / most samples / DLSSR
  OUT/speed.svg                seconds per frame, speed-up and RMSE for every scene
  OUT/passes.jpg               if BENCH_DIR has passes_<frame>.exr
  OUT/compare_<scene>.jpg      for extra scenes
and replaces the blocks between <!-- bench:summary --> / <!-- /bench:summary --> in README.md
and <!-- bench:table --> / <!-- /bench:table --> in docs/performance.md, so every number in the
docs comes from the JSON files and the images. Use --no-docs to leave the Markdown alone.

Quality is RMSE against the Cycles-defaults frame, on 8-bit sRGB values scaled to 0..1, over the
whole frame and over each crop exactly as it is shown in crops.jpg.
"""

import argparse
import glob
import json
import math
import os
import re
import struct
import sys

import numpy as np
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# afterlab.id profile: near-black, greys, white. No colour anywhere.
BG, BG2, BG3 = "#060606", "#0a0a0b", "#121212"
G1, G2, G3, G4, WHITE = "#2d2d2d", "#6f6f6f", "#969696", "#e2e2e2", "#f2f2f2"

# Showcase crops (x0, y0, x1, y1 at 1920x1080). Each is shown as a CELL_W x CELL_H window centred
# on its box, and RMSE is measured over exactly that window.
SHOWCASE_CROPS = {
    "glass": (720, 230, 1320, 630),
    "fur": (1050, 480, 1450, 860),
    "beads": (180, 660, 680, 840),
    "chrome": (300, 340, 700, 700),
}
CROP_TITLES = {"glass": "Glass", "fur": "Fur", "beads": "Glass beads", "chrome": "Chrome"}
CELL_W, CELL_H = 480, 360
PRESETS = {16: "Draft", 48: "Balanced", 128: "High"}


# -- fonts ----------------------------------------------------------------------------------------

def find_font(dirs, names):
    for d in dirs:
        for n in names:
            p = os.path.join(os.path.expanduser(d), n)
            if os.path.exists(p):
                return p
    sys.exit(f"font not found: {names} in {dirs}")


class PathFont:
    """Text to SVG path data with fontTools (no live text in the SVGs)."""

    def __init__(self, path, **axes):
        f = TTFont(path)
        if "fvar" in f:
            pins = {a.axisTag: axes.get(a.axisTag, a.defaultValue) for a in f["fvar"].axes}
            f = instancer.instantiateVariableFont(f, pins)
        self.glyphs = f.getGlyphSet()
        self.cmap = f.getBestCmap()
        self.upm = f["head"].unitsPerEm
        self.hmtx = f["hmtx"]

    def _name(self, ch):
        return self.cmap.get(ord(ch)) or self.cmap.get(ord("?"))

    def advance(self, ch, size):
        return self.hmtx[self._name(ch)][0] * size / self.upm

    def width(self, text, size, tracking=0.0):
        return sum(self.advance(c, size) for c in text) + tracking * max(0, len(text) - 1)

    def _glyph(self, name, matrix):
        pen = SVGPathPen(self.glyphs, ntos=_num)
        self.glyphs[name].draw(TransformPen(pen, matrix))
        return pen.getCommands()

    def path(self, text, x, y, size, tracking=0.0, anchor="start"):
        w = self.width(text, size, tracking)
        x -= {"start": 0, "middle": w / 2, "end": w}[anchor]
        s = size / self.upm
        out = []
        for ch in text:
            name = self._name(ch)
            out.append(self._glyph(name, (s, 0, 0, -s, x, y)))
            x += self.hmtx[name][0] * s + tracking
        return "".join(out)

    def ring(self, text, cx, cy, r, size, start_deg=-90.0):
        """Text running clockwise around a circle, letters upright towards the outside."""
        s = size / self.upm
        total = self.width(text, size)
        track = (2 * math.pi * r - total) / len(text)  # fill the circle exactly
        theta = math.radians(start_deg)
        out = []
        for ch in text:
            name = self._name(ch)
            adv = self.hmtx[name][0] * s
            mid = theta + (adv / 2) / r
            tx, ty = -math.sin(mid), math.cos(mid)
            ux, uy = math.cos(mid), math.sin(mid)
            px, py = cx + r * ux, cy + r * uy
            m = (s * tx, s * ty, -s * ux, -s * uy, px - adv / 2 * tx, py - adv / 2 * ty)
            out.append(self._glyph(name, m))
            theta += (adv + track) / r
        return "".join(out)


def _num(v):
    s = f"{v:.1f}"
    return s[:-2] if s.endswith(".0") else s


def pil_font(path, size, **axes):
    f = ImageFont.truetype(path, size)
    try:
        names = [a["name"] if isinstance(a["name"], str) else a["name"].decode() for a in f.get_variation_axes()]
        vals = []
        for a, n in zip(f.get_variation_axes(), names):
            key = {"Weight": "wght", "Width": "wdth"}.get(n, n)
            vals.append(axes.get(key, a.get("default", a["minimum"])))
        f.set_variation_by_axes(vals)
    except (OSError, AttributeError):
        pass
    return f


# -- procedural texture ---------------------------------------------------------------------------

def value_noise(ny, nx, cell, rng):
    gy, gx = ny // cell + 3, nx // cell + 3
    g = rng.random((gy, gx))
    y = np.arange(ny) / cell
    x = np.arange(nx) / cell
    y0, x0 = y.astype(int), x.astype(int)
    fy, fx = y - y0, x - x0
    sy = (fy * fy * (3 - 2 * fy))[:, None]
    sx = (fx * fx * (3 - 2 * fx))[None, :]
    a = g[np.ix_(y0, x0)]
    b = g[np.ix_(y0, x0 + 1)]
    c = g[np.ix_(y0 + 1, x0)]
    d = g[np.ix_(y0 + 1, x0 + 1)]
    return (a * (1 - sx) + b * sx) * (1 - sy) + (c * (1 - sx) + d * sx) * sy


def height_field(w, h, step, seed, peaks=()):
    """Smooth fBm terrain plus optional Gaussian hills, sampled every `step` px."""
    rng = np.random.default_rng(seed)
    ny, nx = h // step + 2, w // step + 2
    f = np.zeros((ny, nx))
    amp, cell = 1.0, max(4, 220 // step)
    for _ in range(5):
        f += amp * value_noise(ny, nx, max(2, cell), rng)
        amp *= 0.5
        cell //= 2
    yy, xx = np.mgrid[0:ny, 0:nx] * step
    for px, py, rad, height in peaks:
        f += height * np.exp(-((xx - px) ** 2 + (yy - py) ** 2) / (2 * rad * rad))
    return f


# marching squares: corners tl=8, tr=4, br=2, bl=1; edges T R B L
_CASES = {1: [("L", "B")], 2: [("B", "R")], 3: [("L", "R")], 4: [("T", "R")], 6: [("T", "B")],
          7: [("L", "T")], 8: [("L", "T")], 9: [("T", "B")], 11: [("T", "R")], 12: [("L", "R")],
          13: [("B", "R")], 14: [("L", "B")]}


def contour_lines(F, level, step):
    ny, nx = F.shape
    b = F > level
    idx = b[:-1, :-1] * 8 + b[:-1, 1:] * 4 + b[1:, 1:] * 2 + b[1:, :-1] * 1
    adj = {}
    pts = {}

    def key(i, j, e):
        return {"T": ("h", i, j), "B": ("h", i + 1, j), "L": ("v", i, j), "R": ("v", i, j + 1)}[e]

    def point(k):
        if k not in pts:
            kind, i, j = k
            if kind == "h":
                a, c = F[i, j], F[i, j + 1]
                t = (level - a) / (c - a)
                pts[k] = ((j + t) * step, i * step)
            else:
                a, c = F[i, j], F[i + 1, j]
                t = (level - a) / (c - a)
                pts[k] = (j * step, (i + t) * step)
        return pts[k]

    for i, j in np.argwhere((idx > 0) & (idx < 15)):
        case = int(idx[i, j])
        if case in (5, 10):
            centre = F[i:i + 2, j:j + 2].mean() > level
            if case == 5:
                segs = [("L", "T"), ("B", "R")] if centre else [("L", "B"), ("T", "R")]
            else:
                segs = [("T", "R"), ("L", "B")] if centre else [("L", "T"), ("B", "R")]
        else:
            segs = _CASES[case]
        for e1, e2 in segs:
            k1, k2 = key(i, j, e1), key(i, j, e2)
            adj.setdefault(k1, []).append(k2)
            adj.setdefault(k2, []).append(k1)
    lines, seen = [], set()
    starts = [k for k, v in adj.items() if len(v) == 1] + list(adj)
    for s in starts:
        if s in seen:
            continue
        line, cur, prev = [s], s, None
        seen.add(s)
        while True:
            nxt = [n for n in adj[cur] if n != prev and n not in seen]
            if not nxt:
                if len(line) > 2 and s in adj[cur]:
                    line.append(s)  # closed loop
                break
            prev, cur = cur, nxt[0]
            seen.add(cur)
            line.append(cur)
        if len(line) > 2:
            lines.append([point(k) for k in line])
    return lines


def simplify(pts, tol):
    if len(pts) < 3:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        ax, ay = pts[a]
        bx, by = pts[b]
        dx, dy = bx - ax, by - ay
        n = math.hypot(dx, dy) or 1e-9
        best, bi = 0.0, -1
        for i in range(a + 1, b):
            d = abs(dy * (pts[i][0] - ax) - dx * (pts[i][1] - ay)) / n
            if d > best:
                best, bi = d, i
        if best > tol:
            keep[bi] = True
            stack += [(a, bi), (bi, b)]
    return [p for p, k in zip(pts, keep) if k]


def smooth_path(pts):
    """Quadratic curve through the midpoints of a polyline."""
    if len(pts) < 3:
        return "M" + " L".join(f"{_num(x)} {_num(y)}" for x, y in pts)
    d = [f"M{_num(pts[0][0])} {_num(pts[0][1])}"]
    for k in range(1, len(pts) - 1):
        mx = (pts[k][0] + pts[k + 1][0]) / 2
        my = (pts[k][1] + pts[k + 1][1]) / 2
        d.append(f"Q{_num(pts[k][0])} {_num(pts[k][1])} {_num(mx)} {_num(my)}")
    d.append(f"L{_num(pts[-1][0])} {_num(pts[-1][1])}")
    return "".join(d)


def topo_svg(w, h, seed, levels=16, step=5, peaks=(), minor="#6f6f6f", major="#969696",
             minor_op=0.32, major_op=0.6, width=0.7):
    F = height_field(w, h, step, seed, peaks)
    lo, hi = np.percentile(F, 1), np.percentile(F, 99.5)
    groups = []
    for n, lv in enumerate(np.linspace(lo, hi, levels + 2)[1:-1]):
        lines = [simplify(l, 0.35) for l in contour_lines(F, lv, step)]
        d = "".join(smooth_path(l) for l in lines if len(l) > 1)
        if not d:
            continue
        is_major = n % 5 == 2
        groups.append(f'<path d="{d}" stroke="{major if is_major else minor}" '
                      f'stroke-opacity="{major_op if is_major else minor_op}" '
                      f'stroke-width="{width * (1.5 if is_major else 1)}"/>')
    return f'<g fill="none" stroke-linecap="round" stroke-linejoin="round">{"".join(groups)}</g>'


def halftone_sphere(cx, cy, r, spacing=7.0, angle=45.0, light=(-0.55, -0.65, 0.55)):
    lx, ly, lz = light
    n = math.sqrt(lx * lx + ly * ly + lz * lz)
    lx, ly, lz = lx / n, ly / n, lz / n
    ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    k = int(r / spacing) + 2
    dots = []
    for u in range(-k, k + 1):
        for v in range(-k, k + 1):
            dx = (u * ca - v * sa) * spacing
            dy = (u * sa + v * ca) * spacing
            q = (dx * dx + dy * dy) / (r * r)
            if q >= 1:
                continue
            nx_, ny_, nz_ = dx / r, dy / r, math.sqrt(1 - q)
            lam = max(0.0, nx_ * lx + ny_ * ly + nz_ * lz)
            rim = (1 - nz_) ** 3 * 0.35
            tone = min(1.0, 0.04 + 0.9 * lam ** 1.4 + rim)
            rad = 0.5 * spacing * math.sqrt(tone) * 1.08
            if rad < 0.45:
                continue
            dots.append(f'<circle cx="{_num(cx + dx)}" cy="{_num(cy + dy)}" r="{rad:.2f}"/>')
    return f'<g fill="{G4}">{"".join(dots)}</g>'


def halftone_defs(pid="dots", spacing=4, r=0.7, opacity=0.06):
    return (f'<pattern id="{pid}" width="{spacing}" height="{spacing}" patternUnits="userSpaceOnUse" '
            f'patternTransform="rotate(45)"><circle cx="{spacing / 2}" cy="{spacing / 2}" r="{r}" '
            f'fill="#ffffff" fill-opacity="{opacity}"/></pattern>')


# -- banner ---------------------------------------------------------------------------------------

def make_banner(path, fonts):
    W, H = 1440, 480
    bebas, asap, mono = fonts["bebas_p"], fonts["asap_p"], fonts["mono_p"]
    cx, cy, r = 1150, 240, 132
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
        "<defs>",
        f'<radialGradient id="glow" cx="0.78" cy="0.45" r="0.75"><stop offset="0" stop-color="{BG3}"/>'
        f'<stop offset="1" stop-color="{BG}"/></radialGradient>',
        '<linearGradient id="fade" x1="0" x2="1" y1="0" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0.25"/>'
        '<stop offset="0.45" stop-color="#fff" stop-opacity="0.55"/><stop offset="1" stop-color="#fff" stop-opacity="1"/></linearGradient>',
        f'<mask id="topo"><rect width="{W}" height="{H}" fill="url(#fade)"/>'
        f'<circle cx="{cx}" cy="{cy}" r="{r + 62}" fill="#000"/></mask>',
        halftone_defs("dots", 4, 0.7, 0.05),
        "</defs>",
        f'<rect width="{W}" height="{H}" fill="url(#glow)"/>',
        f'<g mask="url(#topo)">{topo_svg(W, H, 7, levels=18, step=5, peaks=((1150, 240, 260, 1.1), (180, 520, 220, -0.6)))}</g>',
        f'<rect width="{W}" height="{H}" fill="url(#dots)"/>',
    ]
    # sphere, its ring of text and two hairline orbits
    parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r + 30}" fill="none" stroke="{G1}" stroke-width="1"/>')
    parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r + 58}" fill="none" stroke="{G1}" stroke-width="1" stroke-dasharray="2 6"/>')
    parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r + 4}" fill="none" stroke="{G1}" stroke-width="1"/>')
    parts.append(halftone_sphere(cx, cy, r, spacing=6.5))
    ring = "DLSS_ RAY_ RECONSTRUCTION_ FOR_ CYCLES_ " * 2
    parts.append(f'<path fill="{G3}" d="{mono.ring(ring, cx, cy, r + 40, 12)}"/>')
    # xyz gizmo
    gx, gy, L = 1378, 78, 34
    axes = {"X": (L * 0.87, L * 0.5), "Y": (L * 0.87, -L * 0.5), "Z": (0, -L)}
    for name, (dx, dy) in axes.items():
        parts.append(f'<line x1="{gx}" y1="{gy}" x2="{_num(gx + dx)}" y2="{_num(gy + dy)}" stroke="{G4}" stroke-width="1.2"/>')
        parts.append(f'<path fill="{G4}" d="{mono.path(name, gx + dx * 1.32, gy + dy * 1.32 + 4, 11, anchor="middle")}"/>')
    parts.append(f'<circle cx="{gx}" cy="{gy}" r="2.2" fill="{WHITE}"/>')
    # type
    x0 = 84
    parts.append(f'<path fill="{G2}" d="{mono.path("AFTERLAB_  /  BLENDER EXTENSION", x0 + 4, 92, 13, tracking=1.5)}"/>')
    parts.append(f'<path fill="{WHITE}" d="{bebas.path("DLSSR_", x0, 292, 228, tracking=2)}"/>')
    tagline = "Final Cycles renders through NVIDIA DLSS Ray Reconstruction"
    parts.append(f'<path fill="{G4}" d="{asap.path(tagline, x0 + 4, 346, 27)}"/>')
    rule = x0 + 4 + asap.width(tagline, 27)
    parts.append(f'<line x1="{x0 + 4}" y1="384" x2="{_num(rule)}" y2="384" stroke="{G1}" stroke-width="1"/>')
    meta = "BLENDER 5.3_   NVIDIA RTX_   LINUX / WINDOWS_   GPL-3.0_"
    parts.append(f'<path fill="{G2}" d="{mono.path(meta, x0 + 4, 414, 13, tracking=1.2)}"/>')
    # crop marks
    for (mx, my, sx, sy) in ((24, 24, 1, 1), (W - 24, 24, -1, 1), (24, H - 24, 1, -1), (W - 24, H - 24, -1, -1)):
        parts.append(f'<path d="M{mx} {my + 14 * sy}V{my}H{mx + 14 * sx}" fill="none" stroke="{G2}" stroke-width="1"/>')
    parts.append("</svg>")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(parts) + "\n")
    print(f"wrote {path} ({os.path.getsize(path) // 1024} KB)")


# -- benchmark data -------------------------------------------------------------------------------

def label_of(run):
    name = run["name"]
    if name == "dlssr":
        sub = run.get("subframes")
        preset = PRESETS.get(sub, "Custom")
        return f"DLSSR {preset}", f"{sub} subframes"
    samples = run.get("samples", name.split("_", 1)[-1])
    if samples == "default":
        return "Cycles defaults", "adaptive, up to 4096 spp, OIDN"
    return f"Cycles {samples} spp", "fixed samples, OIDN"


def load_rgb(path):
    a = np.asarray(Image.open(path).convert("RGB"), dtype=np.float64) / 255.0
    return a


def rmse(a, b, box=None):
    if box:
        x0, y0, x1, y1 = box
        a, b = a[y0:y1, x0:x1], b[y0:y1, x0:x1]
    return float(np.sqrt(((a - b) ** 2).mean()))


def cell_box(box, w, h):
    cx, cy = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
    x0 = min(max(0, cx - CELL_W // 2), w - CELL_W)
    y0 = min(max(0, cy - CELL_H // 2), h - CELL_H)
    return (x0, y0, x0 + CELL_W, y0 + CELL_H)


def load_scene(d, key, default_crops):
    meta = {}
    if os.path.exists(os.path.join(d, "scene.json")):
        with open(os.path.join(d, "scene.json")) as fh:
            meta = json.load(fh)
    runs = {}
    for p in sorted(glob.glob(os.path.join(d, "*.json"))):
        if os.path.basename(p) == "scene.json":
            continue
        with open(p) as fh:
            j = json.load(fh)
        name = j.get("name") or os.path.splitext(os.path.basename(p))[0]
        if (name.startswith("cycles_") or name == "dlssr") and isinstance(j.get("seconds"), (int, float)):
            runs[name] = j
    if "cycles_default" not in runs or "dlssr" not in runs:
        return None
    frame = meta.get("frame", 12)
    images = {}
    for name in runs:
        p = os.path.join(d, f"{name}_{frame:04d}.png")
        if os.path.exists(p):
            images[name] = p
    sc = {"key": key, "dir": d, "title": meta.get("title", "Showcase scene" if key == "showcase" else key),
          "blend": meta.get("blend", "docs/showcase/showcase.blend" if key == "showcase" else None),
          "frame": frame, "runs": runs, "images": images,
          "crops": meta.get("crops", default_crops if key == "showcase" else {})}
    ref = runs["cycles_default"]
    sc["gpu"], sc["resolution"] = ref.get("gpu", "?"), ref.get("resolution", ["?", "?"])
    # equal time: the non-default Cycles run closest to DLSSR's seconds per frame
    others = [n for n in runs if n not in ("cycles_default", "dlssr")]
    t = runs["dlssr"]["seconds"]
    sc["equal"] = min(others, key=lambda n: abs(math.log(runs[n]["seconds"] / t))) if others else None
    sc["most"] = max(others, key=lambda n: runs[n]["seconds"]) if others else None
    # quality
    sc["rmse"], sc["crop_rmse"], sc["cells"] = {}, {}, {}
    if "cycles_default" in images:
        ref_img = load_rgb(images["cycles_default"])
        h, w = ref_img.shape[:2]
        sc["cells"] = {k: cell_box(tuple(b), w, h) for k, b in sc["crops"].items()}
        for name, p in images.items():
            img = load_rgb(p)
            if img.shape != ref_img.shape:
                continue
            sc["rmse"][name] = rmse(img, ref_img)
            sc["crop_rmse"][name] = {k: rmse(img, ref_img, c) for k, c in sc["cells"].items()}
    return sc


def fmt_s(v):
    return f"{v:.1f}" if v >= 10 else f"{v:.2f}"


def order(sc):
    """Column order: defaults, equal time, most samples (if different), DLSSR."""
    names = ["cycles_default"]
    for n in (sc["equal"], sc["most"]):
        if n and n not in names:
            names.append(n)
    names.append("dlssr")
    return names


# -- raster graphics ------------------------------------------------------------------------------

def tag(draw, xy, lines, anchor="left", pad=14, fill=(6, 6, 6, 215)):
    """A black label box with lines [(text, font, colour)], anchored at its top-left/right corner."""
    widths = [draw.textlength(t, font=f) for t, f, _c in lines]
    heights = [f.getbbox("Hg")[3] for _t, f, _c in lines]
    w = max(widths) + 2 * pad
    h = sum(heights) + pad * 2 + 6 * (len(lines) - 1)
    x, y = xy
    if anchor == "right":
        x -= w
    draw.rectangle([x, y, x + w, y + h], fill=fill)
    cy = y + pad
    for (t, f, c), hh in zip(lines, heights):
        draw.text((x + pad, cy), t, font=f, fill=c)
        cy += hh + 6
    return w, h


def make_compare(sc, path, fonts):
    a = Image.open(sc["images"]["cycles_default"]).convert("RGB")
    b = Image.open(sc["images"]["dlssr"]).convert("RGB")
    w, h = a.size
    out = a.copy()
    out.paste(b.crop((w // 2, 0, w, h)), (w // 2, 0))
    ov = Image.new("RGBA", out.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.rectangle([w // 2 - 1, 0, w // 2, h], fill=(255, 255, 255, 255))
    big, small = fonts["bebas"](40), fonts["mono"](19)
    la, sa = label_of(sc["runs"]["cycles_default"])
    lb, sb = label_of(sc["runs"]["dlssr"])
    ta = sc["runs"]["cycles_default"]["seconds"]
    tb = sc["runs"]["dlssr"]["seconds"]
    tag(d, (28, 28), [(la.upper() + "_", big, WHITE), (f"{fmt_s(ta)} s / frame   {sa}", small, G3)])
    tag(d, (w - 28, 28), [(lb.upper() + "_", big, WHITE), (f"{fmt_s(tb)} s / frame   {sb}", small, G3)], anchor="right")
    out = Image.alpha_composite(out.convert("RGBA"), ov).convert("RGB")
    out.save(path, quality=90, optimize=True, progressive=True)
    print(f"wrote {path} ({os.path.getsize(path) // 1024} KB)")


def make_crops(sc, path, fonts):
    cols = [n for n in order(sc) if n in sc["images"]]
    rows = list(sc["cells"])
    if not rows or len(cols) < 2:
        return False
    M, LW, HH, GAP, FOOT = 40, 236, 118, 10, 64
    W = M + LW + len(cols) * CELL_W + (len(cols) - 1) * GAP + M
    H = M + HH + len(rows) * CELL_H + (len(rows) - 1) * GAP + FOOT
    img = Image.new("RGB", (W, H), BG2)
    d = ImageDraw.Draw(img)
    big, mid, small = fonts["bebas"](40), fonts["mono"](18), fonts["mono"](15)
    rowf = fonts["bebas"](44)
    srcs = {n: Image.open(sc["images"][n]).convert("RGB") for n in cols}
    for ci, n in enumerate(cols):
        x = M + LW + ci * (CELL_W + GAP)
        label, sub = label_of(sc["runs"][n])
        extra = ""
        if n == sc["equal"]:
            extra = "equal time"
        elif n == "cycles_default":
            extra = "reference"
        d.text((x, M), label.upper() + "_", font=big, fill=WHITE)
        d.text((x, M + 50), f"{fmt_s(sc['runs'][n]['seconds'])} s / frame", font=mid, fill=G4)
        d.text((x, M + 76), sub + (f"  [{extra}]" if extra else ""), font=small, fill=G2)
    for ri, k in enumerate(rows):
        y = M + HH + ri * (CELL_H + GAP)
        d.text((M, y + 4), CROP_TITLES.get(k, k).upper() + "_", font=rowf, fill=WHITE)
        bx = sc["cells"][k]
        d.text((M, y + 56), f"x {bx[0]}-{bx[2]}", font=small, fill=G2)
        d.text((M, y + 78), f"y {bx[1]}-{bx[3]}", font=small, fill=G2)
        for ci, n in enumerate(cols):
            x = M + LW + ci * (CELL_W + GAP)
            img.paste(srcs[n].crop(bx), (x, y))
            if n == "cycles_default":
                text = "REFERENCE"
            else:
                text = f"RMSE {sc['crop_rmse'][n][k]:.4f}"
            tw = d.textlength(text, font=small)
            d.rectangle([x, y + CELL_H - 30, x + tw + 20, y + CELL_H], fill=BG)
            d.text((x + 10, y + CELL_H - 25), text, font=small, fill=G4 if n != "cycles_default" else G3)
    foot = (f"100% crops, frame {sc['frame']}, {sc['resolution'][0]}x{sc['resolution'][1]}, {sc['gpu']}.  "
            f"RMSE against Cycles defaults over the crop shown (8-bit sRGB, 0-1). Lower is closer to the reference.")
    d.text((M, H - FOOT + 22), foot, font=small, fill=G2)
    img.save(path, quality=88, optimize=True, progressive=True)
    print(f"wrote {path} ({os.path.getsize(path) // 1024} KB)")
    return True


# -- passes ---------------------------------------------------------------------------------------

def read_exr_channels(path):
    import OpenEXR
    chans = {}
    with OpenEXR.File(path, separate_channels=True) as f:
        for part in f.parts:
            for name, ch in part.channels.items():
                chans[name] = np.asarray(ch.pixels, dtype=np.float32)
    return chans


def find_pass(chans, names, comps):
    """Channels of the first pass in `names` that has all `comps` (case-insensitive)."""
    low = {k.lower(): k for k in chans}
    for name in names:
        for full in sorted(low):
            parts = full.split(".")
            if len(parts) >= 2 and parts[-2] == name.lower():
                prefix = full[: -len(parts[-1])]
                got = [low.get(prefix + c.lower()) for c in comps]
                if all(got):
                    return np.stack([chans[g] for g in got], -1)
    return None


def to_srgb(lin):
    lin = np.clip(lin, 0, None)
    lin = lin / (1 + lin * 0.15)  # a soft shoulder so highlights don't clip hard
    return np.where(lin <= 0.0031308, 12.92 * lin, 1.055 * np.power(lin, 1 / 2.4) - 0.055)


def grey(a):
    a = np.clip(a, 0, 1)
    return Image.fromarray((np.repeat(a[..., None], 3, -1) * 255 + 0.5).astype(np.uint8))


def make_passes(exr_path, path, fonts):
    try:
        chans = read_exr_channels(exr_path)
    except Exception as exc:  # noqa: BLE001 - optional graphic, report and go on
        print(f"skipped passes.jpg: cannot read {exr_path}: {exc}")
        return False
    tiles = []
    comb = find_pass(chans, ["Combined", "Image"], "RGB")
    if comb is not None:
        lum = to_srgb(comb) @ np.array([0.2126, 0.7152, 0.0722])
        tiles.append(("Combined", "DLSS image", grey(lum)))
    z = find_pass(chans, ["Depth", "Z"], "Z")
    if z is None:
        z = find_pass(chans, ["Depth"], "V")
    if z is not None:
        z = z[..., 0]
        finite = z[np.isfinite(z) & (z < 1e9)]
        lo, hi = (np.percentile(finite, 1), np.percentile(finite, 99)) if finite.size else (0, 1)
        tiles.append(("Depth", "data, exact", grey(1 - (np.clip(z, lo, hi) - lo) / max(hi - lo, 1e-6))))
    n = find_pass(chans, ["Normal"], "XYZ")
    if n is not None:
        L = np.array([-0.4, 0.5, 0.75])
        L = L / np.linalg.norm(L)
        tiles.append(("Normal", "data, shaded for display", grey(0.08 + 0.92 * np.clip(n @ L, 0, 1))))
    ao = find_pass(chans, ["AO", "Ambient Occlusion"], "RGB")
    if ao is not None:
        tiles.append(("Ambient Occlusion", "denoised (OIDN)", grey(to_srgb(ao[..., 0]))))
    cr = find_pass(chans, ["CryptoObject00"], "RGBA")
    if cr is not None:
        ids = cr[..., 0].astype(np.float32).view(np.uint32)
        h = (ids * np.uint32(2654435761)) >> np.uint32(24)
        tone = (0.18 + 0.78 * (h.astype(np.float32) / 255.0)) * np.clip(cr[..., 1], 0, 1)
        tiles.append(("Cryptomatte", "object IDs, in grey", grey(tone)))
    if len(tiles) < 2:
        print(f"skipped passes.jpg: too few known passes in {exr_path}: {sorted(chans)[:12]}")
        return False
    tw, th = 640, 360
    cols = 3
    rows = math.ceil((len(tiles) + 1) / cols)
    M, G, LH = 32, 10, 0
    W = M * 2 + cols * tw + (cols - 1) * G
    H = M * 2 + rows * th + (rows - 1) * G
    img = Image.new("RGB", (W, H), BG2)
    d = ImageDraw.Draw(img)
    title, small = fonts["bebas"](30), fonts["mono"](15)
    for i, (name, sub, im) in enumerate(tiles):
        x = M + (i % cols) * (tw + G)
        y = M + (i // cols) * (th + G)
        img.paste(im.resize((tw, th), Image.LANCZOS), (x, y))
        tag(d, (x + 10, y + 10), [(name.upper() + "_", title, WHITE), (sub, small, G3)], pad=10)
    i = len(tiles)
    x, y = M + (i % cols) * (tw + G), M + (i // cols) * (th + G)
    d.rectangle([x, y, x + tw, y + th], fill=BG)
    d.text((x + 28, y + 40), "ONE MULTILAYER EXR_", font=fonts["bebas"](44), fill=WHITE)
    body = ["Passes come from View Layer > Passes,", "exactly as you set them for F12.",
            "", "Data passes are exact.", "AO and light passes are denoised.", "Cryptomatte keeps its manifest."]
    for k, line in enumerate(body):
        d.text((x + 30, y + 110 + k * 30), line, font=fonts["asap"](21), fill=G4 if line else G4)
    img.save(path, quality=88, optimize=True, progressive=True)
    print(f"wrote {path} ({os.path.getsize(path) // 1024} KB)")
    return True


# -- speed chart ----------------------------------------------------------------------------------

def make_speed(scenes, path, fonts):
    bebas, asap, mono = fonts["bebas_p"], fonts["asap_p"], fonts["mono_p"]
    W = 1280
    LBL, BAR0, BAR1, SPD, ERR = 48, 360, 860, 1040, 1232
    ROW = 62
    blocks, y = [], 0
    y += 118
    for sc in scenes:
        names = sorted(sc["runs"], key=lambda n: -sc["runs"][n]["seconds"])
        blocks.append((sc, y, names))
        y += 64 + ROW * len(names) + 10
    H = y + 50
    tmax = max(r["seconds"] for sc in scenes for r in sc["runs"].values())
    p = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
         f"<defs>{halftone_defs('sdots', 4, 0.6, 0.04)}</defs>",
         f'<rect width="{W}" height="{H}" fill="{BG2}"/>',
         f'<g opacity="0.45">{topo_svg(W, H, 11, levels=12, step=8, minor_op=0.22, major_op=0.38, width=0.6)}</g>',
         f'<rect width="{W}" height="{H}" fill="url(#sdots)"/>',
         f'<path fill="{WHITE}" d="{bebas.path("SECONDS PER FRAME_", LBL, 74, 54, tracking=1)}"/>',
         f'<path fill="{G2}" d="{mono.path("LOWER IS FASTER", W - 48, 74, 13, tracking=1.2, anchor="end")}"/>']
    for sc, y0, names in blocks:
        ref = sc["runs"]["cycles_default"]["seconds"]
        head = f"{sc['title'].upper()}_  {sc['resolution'][0]}x{sc['resolution'][1]}  {sc['gpu'].replace('NVIDIA GeForce ', '').upper()}"
        p.append(f'<path fill="{G3}" d="{mono.path(head, LBL, y0 + 22, 14, tracking=1.2)}"/>')
        p.append(f'<path fill="{G2}" d="{mono.path("VS DEFAULTS", SPD, y0 + 22, 12, tracking=1, anchor="end")}"/>')
        p.append(f'<path fill="{G2}" d="{mono.path("RMSE", ERR, y0 + 22, 12, tracking=1, anchor="end")}"/>')
        p.append(f'<line x1="{LBL}" y1="{y0 + 36}" x2="{ERR}" y2="{y0 + 36}" stroke="{G1}"/>')
        for i, n in enumerate(names):
            run = sc["runs"][n]
            yy = y0 + 64 + i * ROW
            label, sub = label_of(run)
            if n == sc["equal"]:
                sub += ", equal time"
            dl = n == "dlssr"
            p.append(f'<path fill="{WHITE if dl else G4}" d="{asap.path(label, LBL, yy + 6, 21)}"/>')
            p.append(f'<path fill="{G2}" d="{mono.path(sub, LBL, yy + 28, 12)}"/>')
            bw = max(3.0, (BAR1 - BAR0) * run["seconds"] / tmax)
            p.append(f'<rect x="{BAR0}" y="{yy - 16}" width="{_num(bw)}" height="26" '
                     f'fill="{WHITE if dl else G1}" stroke="{WHITE if dl else G2}" stroke-width="1"/>')
            p.append(f'<path fill="{WHITE if dl else G3}" d="{mono.path(fmt_s(run["seconds"]) + " s", BAR0 + bw + 12, yy + 3, 16)}"/>')
            spd = ref / run["seconds"]
            p.append(f'<path fill="{WHITE if dl else G3}" d="{mono.path(f"{spd:.1f}x", SPD, yy + 3, 18, anchor="end")}"/>')
            e = "ref" if n == "cycles_default" else (f"{sc['rmse'][n]:.4f}" if n in sc["rmse"] else "-")
            p.append(f'<path fill="{WHITE if dl else G3}" d="{mono.path(e, ERR, yy + 3, 16, anchor="end")}"/>')
    note = "RMSE: WHOLE FRAME VS CYCLES DEFAULTS (8-BIT SRGB, 0-1). LOWER IS CLOSER. TIMES: MEDIAN PER FRAME."
    p.append(f'<path fill="{G2}" d="{mono.path(note, LBL, H - 28, 11, tracking=0.6)}"/>')
    p.append("</svg>")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(p) + "\n")
    print(f"wrote {path} ({os.path.getsize(path) // 1024} KB)")


# -- markdown -------------------------------------------------------------------------------------

def summary_md(scenes):
    out = []
    for sc in scenes:
        r = sc["runs"]
        ref, dl = r["cycles_default"]["seconds"], r["dlssr"]["seconds"]
        dlabel = label_of(r["dlssr"])[0]
        s = (f"**{sc['title']}** ({sc['resolution'][0]}x{sc['resolution'][1]}, {sc['gpu']}): "
             f"{dlabel} takes **{fmt_s(dl)} s** per frame, **{ref / dl:.1f}x faster** than Cycles at "
             f"its defaults ({fmt_s(ref)} s).")
        eq = sc["equal"]
        if eq and eq in sc["rmse"] and "dlssr" in sc["rmse"]:
            el = label_of(r[eq])[0]
            e_eq, e_dl = sc["rmse"][eq], sc["rmse"]["dlssr"]
            if e_eq < e_dl:
                s += (f" {el} with OpenImageDenoise takes about as long ({fmt_s(r[eq]['seconds'])} s) "
                      f"and lands **closer** to the defaults image (RMSE {e_eq:.4f} against DLSSR's {e_dl:.4f}).")
            else:
                s += (f" {el} with OpenImageDenoise takes about as long ({fmt_s(r[eq]['seconds'])} s) "
                      f"and lands **further** from the defaults image (RMSE {e_eq:.4f} against DLSSR's {e_dl:.4f}).")
        out.append(s)
    return "\n\n".join(out)


def table_md(scenes):
    out = []
    for sc in scenes:
        out.append(f"#### {sc['title']}\n")
        meta = [f"{sc['resolution'][0]}x{sc['resolution'][1]}", sc["gpu"], f"frame {sc['frame']}"]
        if sc.get("blend"):
            meta.append(f"`{sc['blend']}`")
        out.append(", ".join(meta) + "\n")
        crops = list(sc["cells"])
        head = ["Render", "Settings", "Seconds / frame", "vs. defaults", "RMSE (frame)"]
        head += [f"RMSE {CROP_TITLES.get(k, k).lower()}" for k in crops]
        out.append("| " + " | ".join(head) + " |")
        out.append("|" + "|".join(["---"] * 2 + ["--:"] * (len(head) - 2)) + "|")
        ref = sc["runs"]["cycles_default"]["seconds"]
        for n in sorted(sc["runs"], key=lambda n: -sc["runs"][n]["seconds"]):
            run = sc["runs"][n]
            label, sub = label_of(run)
            if n == sc["equal"]:
                sub += " (equal time)"
            row = [f"**{label}**" if n == "dlssr" else label, sub, fmt_s(run["seconds"]),
                   f"{ref / run['seconds']:.1f}x"]
            if n == "cycles_default":
                row += ["reference"] + ["reference"] * len(crops)
            else:
                row += [f"{sc['rmse'][n]:.4f}" if n in sc["rmse"] else "n/a"]
                row += [f"{sc['crop_rmse'][n][k]:.4f}" if n in sc["crop_rmse"] else "n/a" for k in crops]
            out.append("| " + " | ".join(row) + " |")
        dl = sc["runs"]["dlssr"]
        bits = []
        if isinstance(dl.get("dlss_frame_seconds"), (int, float)):
            bits.append(f"DLSS stage {dl['dlss_frame_seconds']:.2f} s")
        if isinstance(dl.get("output_frame_seconds"), (int, float)):
            bits.append(f"output stage {dl['output_frame_seconds']:.2f} s")
        if isinstance(dl.get("total"), (int, float)):
            bits.append(f"whole job {dl['total']:.1f} s")
        if bits:
            out.append(f"\nDLSSR per frame = {' + '.join(bits[:2])}" + (f"; {bits[2]}." if len(bits) > 2 else "."))
        cyc = sc["runs"]["cycles_default"].get("frames")
        if cyc:
            out.append("Cycles defaults, each frame as measured (the first is a warm-up): "
                       + ", ".join(f"{v:.1f} s" for v in cyc) + ".")
        out.append("")
    return "\n".join(out).strip()


def replace_block(path, tag, content):
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    start, end = f"<!-- {tag} -->", f"<!-- /{tag} -->"
    if start not in text or end not in text:
        print(f"no {start} block in {path}, left alone")
        return
    i, j = text.index(start) + len(start), text.index(end)
    text = text[:i] + "\n" + content.strip() + "\n" + text[j:]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    print(f"updated {tag} in {os.path.relpath(path, ROOT)}")


# -- main -----------------------------------------------------------------------------------------

def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--bench", required=True, help="benchmark folder (tests/showcase.py output)")
    p.add_argument("--fonts", required=True, help="folder with BebasNeue-Regular.ttf, Asap.ttf, GeistMono.ttf")
    p.add_argument("--out", default=os.path.join(ROOT, "docs", "images"))
    p.add_argument("--banner", default=os.path.join(ROOT, "assets", "banner.svg"))
    p.add_argument("--no-docs", action="store_true", help="do not update README.md / docs/performance.md")
    args = p.parse_args()

    dirs = [args.fonts, "~/.local/share/fonts", "/usr/share/fonts/TTF", "/usr/share/fonts"]
    fb = find_font(dirs, ["BebasNeue-Regular.ttf"])
    fa = find_font(dirs, ["Asap.ttf", "Asap[wdth,wght].ttf", "Asap-Regular.ttf"])
    fm = find_font(dirs, ["GeistMono.ttf", "GeistMono[wght].ttf", "GeistMono-Regular.ttf"])
    fonts = {
        "bebas_p": PathFont(fb), "asap_p": PathFont(fa, wght=420, wdth=100), "mono_p": PathFont(fm, wght=420),
        "bebas": lambda s: pil_font(fb, s), "asap": lambda s: pil_font(fa, s, wght=420, wdth=100),
        "mono": lambda s: pil_font(fm, s, wght=420),
    }
    os.makedirs(args.out, exist_ok=True)
    make_banner(args.banner, fonts)

    scenes = []
    main_scene = load_scene(args.bench, "showcase", SHOWCASE_CROPS)
    if main_scene is None:
        sys.exit(f"{args.bench}: needs cycles_default.json and dlssr.json")
    scenes.append(main_scene)
    for sub in sorted(glob.glob(os.path.join(args.bench, "*", ""))):
        sc = load_scene(sub.rstrip(os.sep), os.path.basename(sub.rstrip(os.sep)), {})
        if sc:
            scenes.append(sc)
    for sc in scenes:
        suffix = "" if sc["key"] == "showcase" else "_" + re.sub(r"[^A-Za-z0-9_-]", "_", sc["key"])
        if {"cycles_default", "dlssr"} <= set(sc["images"]):
            make_compare(sc, os.path.join(args.out, f"compare{suffix}.jpg"), fonts)
            make_crops(sc, os.path.join(args.out, f"crops{suffix}.jpg"), fonts)
        else:
            print(f"{sc['key']}: no frame {sc['frame']} PNGs, comparison images skipped")
    make_speed(scenes, os.path.join(args.out, "speed.svg"), fonts)
    exr = os.path.join(args.bench, f"passes_{main_scene['frame']:04d}.exr")
    if os.path.exists(exr):
        make_passes(exr, os.path.join(args.out, "passes.jpg"), fonts)
    else:
        print(f"no {os.path.basename(exr)}: passes.jpg skipped")

    if not args.no_docs:
        replace_block(os.path.join(ROOT, "README.md"), "bench:summary", summary_md(scenes))
        replace_block(os.path.join(ROOT, "docs", "performance.md"), "bench:table", table_md(scenes))
    for sc in scenes:
        print(sc["key"], {n: round(v, 4) for n, v in sc["rmse"].items()})


if __name__ == "__main__":
    main()
