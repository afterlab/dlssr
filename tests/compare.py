import os
"""Image metrics vs a reference (run with Blender's Python for OpenImageIO + numpy).

blender-5.3 -b --factory-startup --python tests/compare.py -- REF.exr A.exr [B.exr ...] [--sheet OUT.png --crop y0:y1,x0:x1]
"""

import sys

import numpy as np
import OpenImageIO as oiio


def load(path, layer="Combined"):
    inp = oiio.ImageInput.open(path)
    if inp is None:
        raise IOError(oiio.geterror())
    i = 0
    while inp.seek_subimage(i, 0):
        spec = inp.spec()
        names = list(spec.channelnames)
        want = [n for n in names if n.split(".")[-1] in "RGB" and (layer in n or "." not in n)]
        if len(want) >= 3:
            px = inp.read_image(i, 0, 0, spec.nchannels, "float")
            inp.close()
            idx = [names.index(n) for n in want[:3]]
            return px[:, :, idx]
        i += 1
    inp.close()
    raise KeyError(f"{layer} not in {path}")


def tonemap(x):
    x = np.maximum(x, 0)
    x = x / (1 + x)  # Reinhard keeps highlights comparable
    return np.power(x, 1 / 2.2)


def metrics(ref, img):
    a, b = tonemap(ref), tonemap(img)
    d = a - b
    rmse = float(np.sqrt(np.mean(d * d)))
    # local noise: high-frequency energy not present in the reference
    def hf(x):
        return np.abs(x[1:-1, 1:-1] * 4 - x[:-2, 1:-1] - x[2:, 1:-1] - x[1:-1, :-2] - x[1:-1, 2:])
    noise = float(np.mean(np.maximum(hf(b) - hf(a), 0)))
    return rmse, noise


def main(argv):
    sheet = crop = None
    if "--sheet" in argv:
        i = argv.index("--sheet")
        sheet = argv[i + 1]
        del argv[i:i + 2]
    if "--crop" in argv:
        i = argv.index("--crop")
        ys, xs = argv[i + 1].split(",")
        crop = tuple(int(v) for v in ys.split(":")), tuple(int(v) for v in xs.split(":"))
        del argv[i:i + 2]
    ref_path, others = argv[0], argv[1:]
    ref = load(ref_path)
    tiles = [ref]
    for p in others:
        img = load(p)
        r, n = metrics(ref, img)
        print(f"CMP {os.path.basename(p)} rmse={r:.5f} noise={n:.5f}")
        tiles.append(img)
    if sheet:
        if crop:
            (y0, y1), (x0, x1) = crop
            tiles = [t[y0:y1, x0:x1] for t in tiles]
        cols = 2 if len(tiles) <= 4 else 3
        while len(tiles) % cols:
            tiles.append(np.zeros_like(tiles[0]))
        rows = [np.concatenate(tiles[i:i + cols], axis=1) for i in range(0, len(tiles), cols)]
        out = (np.clip(tonemap(np.concatenate(rows, axis=0)), 0, 1) * 255 + 0.5).astype(np.uint8)
        o = oiio.ImageOutput.create(sheet)
        o.open(sheet, oiio.ImageSpec(out.shape[1], out.shape[0], 3, "uint8"))
        o.write_image(np.ascontiguousarray(out))
        o.close()
        print("SHEET", sheet)


main(sys.argv[sys.argv.index("--") + 1:])
