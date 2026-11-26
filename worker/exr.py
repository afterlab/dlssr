"""OpenEXR helpers (OpenImageIO + numpy, both bundled with Blender)."""

import os

import numpy as np
import OpenImageIO as oiio

# Passes whose values must stay 32-bit float even in half-float files.
FLOAT_ONLY = ("Crypto", "Depth", "Position", "IndexOB", "IndexMA", "Object Index", "Material Index",
              "Vector", "UV")


def read_rgba(path):
    inp = oiio.ImageInput.open(path)
    if inp is None:
        raise IOError(oiio.geterror())
    spec = inp.spec()
    px = inp.read_image(0, 0, 0, spec.nchannels, "float")
    names = [n.split(".")[-1] for n in spec.channelnames]
    inp.close()
    out = np.zeros((spec.height, spec.width, 4), np.float32)
    out[:, :, 3] = 1.0
    for ci, c in enumerate("RGBA"):
        if c in names:
            out[:, :, ci] = px[:, :, names.index(c)]
    return out


def write_rgba(path, rgba, compression="zip"):
    spec = oiio.ImageSpec(rgba.shape[1], rgba.shape[0], 4, "float")
    spec.channelnames = ("R", "G", "B", "A")
    spec.attribute("compression", compression)
    _write(path, [spec], [rgba])


def _write(path, specs, pixels):
    tmp = path[:-4] + ".part.exr" if path.lower().endswith(".exr") else path + ".part.exr"
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    out = oiio.ImageOutput.create(tmp)
    if out is None or not out.open(tmp, specs):
        raise IOError(oiio.geterror())
    for i, (spec, px) in enumerate(zip(specs, pixels)):
        if i > 0 and not out.open(tmp, spec, "AppendSubimage"):
            raise IOError(out.geterror())
        if not out.write_image(np.ascontiguousarray(px)):
            raise IOError(out.geterror())
    out.close()
    os.replace(tmp, path)


def _codec_name(codec):
    return {"NONE": "none", "PXR24": "pxr24", "ZIP": "zip", "PIZ": "piz", "RLE": "rle",
            "ZIPS": "zips", "B44": "b44", "B44A": "b44a", "DWAA": "dwaa:45", "DWAB": "dwab:45",
            "HTJ2K": "htj2k"}.get(codec, "zip")
