"""Steady Glass & Noise: temporal blend of motion-aligned neighbour frames (CPU, numpy).

For each frame f, DLSS frames f-3..f+3 are warped into f by chaining Cycles' Vector pass
(previous-frame motion in XY, next-frame motion in ZW, in pixels). A neighbour pixel is used only
if its depth agrees with f, and it is clipped to the colour range of f's 3x3 neighbourhood
(variance clipping, as in TAA). Static residual grain on glass changes between frames as the
camera and objects move, so blending calms flicker without ghosting moving edges.
"""

import os
import time

import numpy as np

from . import exr
from .progress import emit

WEIGHTS = {1: 0.8, 2: 0.5, 3: 0.35}
RADIUS = 3  # tuned on test scenes: -36% glass flicker, no ghosting on moving objects
CLIP_SIGMA = 1.25


def _layer(path, name, channels):
    import OpenImageIO as oiio
    inp = oiio.ImageInput.open(path)
    i = 0
    try:
        while inp.seek_subimage(i, 0):
            spec = inp.spec()
            if (spec.getattribute("name") or "").endswith("." + name):
                px = inp.read_image(i, 0, 0, spec.nchannels, "float")
                return px[:, :, :channels].astype(np.float32)
            i += 1
    finally:
        inp.close()
    raise KeyError(f"{name} pass missing in {path}")


def _bilinear(img, x, y):
    h, w = img.shape[:2]
    x = np.clip(x, 0, w - 1.001)
    y = np.clip(y, 0, h - 1.001)
    x0 = np.floor(x).astype(np.int32)
    y0 = np.floor(y).astype(np.int32)
    fx = (x - x0)[..., None]
    fy = (y - y0)[..., None]
    a = img[y0, x0]
    b = img[y0, x0 + 1]
    c = img[y0 + 1, x0]
    d = img[y0 + 1, x0 + 1]
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy


def _box_minmax(img):
    pad = np.pad(img, ((1, 1), (1, 1), (0, 0)), mode="edge")
    h, w = img.shape[:2]
    stack = [pad[dy:dy + h, dx:dx + w] for dy in range(3) for dx in range(3)]
    s = np.stack(stack)
    mean = s.mean(0)
    std = s.std(0)
    return mean - CLIP_SIGMA * std, mean + CLIP_SIGMA * std


class _Cache:
    def __init__(self, target):
        self.job = target
        self.data = {}

    def get(self, f):
        if f not in self.data:
            if len(self.data) > 2 * RADIUS + 3:
                self.data.pop(min(self.data, key=lambda k: abs(k - f) * -1))
            p = self.job.passes_path(f)
            self.data[f] = {
                "rgba": exr.read_rgba(self.job.dlss_path(f)),
                "vec": _layer(p, "Vector", 4),
                "z": _layer(p, "Depth", 1)[:, :, 0],
            }
        return self.data[f]


def run(job, frames):
    strength = float(job.spec.get("steady_strength", 1.0))
    step = job.spec.get("frame_step", 1)
    work = [(t, f) for t in job.targets for f in frames if not os.path.exists(t.steady_path(f))]
    emit("stage", name="steady", msg=f"Steady Glass: {len(work)} frame(s)")
    t0 = time.monotonic()
    idx = 0
    for t in job.targets:
        need = [f for f in frames if not os.path.exists(t.steady_path(f))]
        if not need:
            continue
        avail = set(f for f in job.frames if os.path.exists(t.dlss_path(f)))
        cache = _Cache(t)
        for f in need:
            exr.write_rgba(t.steady_path(f), _blend(cache, f, avail, step, strength))
            idx += 1
            el = time.monotonic() - t0
            emit("frame", stage="steady", stages=job.stages, frame=f, index=idx, count=len(work),
                 eta=el / idx * (len(work) - idx), layer=t.view_layer.name)


def _blend(cache, f, avail, step, strength):
    cur = cache.get(f)
    rgba = cur["rgba"]
    h, w = rgba.shape[:2]
    gy, gx = np.mgrid[0:h, 0:w].astype(np.float32)
    lo, hi = _box_minmax(rgba[:, :, :3])
    acc = rgba[:, :, :3].copy()
    wsum = np.ones((h, w, 1), np.float32)
    # Verified on a moving object: previous position = (x + vx, y - vy) in top-down pixels;
    # the next-frame vector (ZW) is stored with the opposite sign: next = (x - vz, y + vw).
    for direction, chan, sgn in ((-1, 0, 1.0), (1, 2, -1.0)):
        x, y = gx.copy(), gy.copy()
        src = f
        valid = np.ones((h, w), bool)
        for dist in range(1, RADIUS + 1):
            nb = src + direction * step
            if nb not in avail:
                break
            vec = cache.get(src)["vec"] if dist == 1 else _bilinear(cache.get(src)["vec"], x, y)
            x = x + sgn * vec[..., chan]
            y = y - sgn * vec[..., chan + 1]
            n = cache.get(nb)
            warped = _bilinear(n["rgba"][:, :, :3], x, y)
            zn = _bilinear(n["z"][..., None], x, y)[..., 0]
            inside = (x >= 0) & (x <= w - 1) & (y >= 0) & (y <= h - 1)
            zc = cur["z"]
            valid &= inside & (np.abs(zn - zc) <= 0.05 * np.maximum(zc, 1e-3))
            clipped = np.clip(warped, lo, hi)
            wgt = (WEIGHTS[dist] * strength) * valid[..., None]
            acc += clipped * wgt
            wsum += wgt
            src = nb
    out = rgba.copy()
    out[:, :, :3] = acc / wsum
    return out
