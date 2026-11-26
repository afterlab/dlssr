"""Timing/quality measurements for the DLSS sweep (run inside blender -b on a test scene).

blender-5.3 -b scene.blend --python tests/measure.py -- OUTDIR MODE [args]
MODE: overhead RES  | ladder | ref SPP | history N | long FRAMES N
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bpy  # noqa: E402

from worker import cycles_dlss  # noqa: E402
from worker.dlss_sweep import DlssSweep  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:]
out, mode, rest = argv[0], argv[1], argv[2:]
os.makedirs(out, exist_ok=True)
scene = bpy.context.scene
vl = scene.view_layers[0]
cycles_dlss.configure_devices("OPTIX", None)
results = {}


def timed(fn):
    t = time.monotonic()
    fn()
    return time.monotonic() - t


def plain_render(spp, path, denoise=None):
    """Ordinary Cycles F12 render for comparison."""
    s = cycles_dlss.Settings()
    s.set(scene.render, use_persistent_data=False, use_compositing=False, use_motion_blur=False)
    s.set(scene.cycles, samples=spp, use_adaptive_sampling=False, use_denoising=bool(denoise))
    if denoise:
        s.set(scene.cycles, denoiser=denoise, denoising_use_gpu=True)
    ims = scene.render.image_settings
    s.set(ims, media_type="IMAGE")
    s.set(ims, file_format="OPEN_EXR", color_depth="32", color_mode="RGBA")
    t = timed(lambda: bpy.ops.render.render())
    bpy.data.images["Render Result"].save_render(path, scene=scene)
    s.restore()
    return t


if mode == "overhead":
    pct = int(rest[0])
    scene.render.resolution_percentage = pct
    for guides in ("full", "basic"):
        sw = DlssSweep(scene, vl, 32, guides)
        sw.configure()
        sw.render_frame(1, f"{out}/warm_{guides}.exr")  # warm-up: kernels, BVH, DLSS feature
        r = sw.render_frame(1, f"{out}/ovh_{guides}_{pct}.exr")
        results[guides] = {"per_subframe_s": round(r["render_s"] / 32, 4), **r}
        sw.restore()
    # Pure path-tracing cost of 32 spp in one render (no DLSS) for comparison.
    results["plain_32spp_s"] = round(plain_render(32, f"{out}/plain32_{pct}.exr"), 3)
    results["plain_1spp_s"] = round(plain_render(1, f"{out}/plain1_{pct}.exr"), 3)

elif mode == "ladder":
    sw = DlssSweep(scene, vl, 1, "full")
    sw.configure()
    for n in (4, 8, 16, 32, 64, 128):
        sw.subframes = n
        r = sw.render_frame(1, f"{out}/ladder_{n:03d}.exr", reset=True)
        results[n] = r
    sw.restore()
    sw = DlssSweep(scene, vl, 64, "basic")
    sw.configure()
    results["basic64"] = sw.render_frame(1, f"{out}/ladder_basic_064.exr", reset=True)
    sw.restore()

elif mode == "ref":
    spp = int(rest[0])
    for f in ([int(x) for x in rest[1:]] or [scene.frame_current]):
        scene.frame_set(f)
        results[f] = plain_render(spp, f"{out}/ref_{spp}_{f:04d}.exr", denoise="OPENIMAGEDENOISE")
    results["oidn16"] = plain_render(16, f"{out}/oidn16.exr", denoise="OPENIMAGEDENOISE")

elif mode == "history":
    n = int(rest[0])
    guides = rest[1] if len(rest) > 1 else "full"
    for hist in ("carry", "reset"):
        sw = DlssSweep(scene, vl, n, guides)
        sw.configure()
        for f in range(scene.frame_start, scene.frame_end + 1):
            r = sw.render_frame(f, f"{out}/hist_{guides}_{hist}_{f:04d}.exr", reset=(hist == "reset"))
            results[f"{hist}_{f}"] = r
        sw.restore()

elif mode == "avg":
    import numpy as np
    import OpenImageIO as oiio
    n, guides = int(rest[0]), rest[1]
    sw = DlssSweep(scene, vl, 1, guides)
    sw.configure()
    scene.render.image_settings.exr_codec = "NONE"
    scene.frame_set(1)
    sw._reset_history()
    acc = {}
    t = time.monotonic()
    for i in range(n):
        bpy.ops.render.render()
        if i >= n - 32:
            p = f"/dev/shm/dlssr_avg_{i}.exr"
            bpy.data.images["Render Result"].save_render(p, scene=scene)
            inp = oiio.ImageInput.open(p)
            px = inp.read_image(0, 0, 0, 4, "float"); inp.close(); os.remove(p)
            acc[i] = px
    results["time_s"] = round(time.monotonic() - t, 3)
    keys = sorted(acc)
    for m in (1, 4, 8, 16, 32):
        mean = np.mean([acc[k] for k in keys[-m:]], axis=0).astype(np.float32)
        path = f"{out}/avg_{guides}_{n}_{m:02d}.exr"
        o = oiio.ImageOutput.create(path)
        o.open(path, oiio.ImageSpec(mean.shape[1], mean.shape[0], 4, "float"))
        o.write_image(np.ascontiguousarray(mean)); o.close()

elif mode == "glassfix":
    n = int(rest[0])
    variants = {
        "base": {},
        "fg1": {"blur_glossy": 1.0},
        "fg1_clamp10": {"blur_glossy": 1.0, "sample_clamp_indirect": 10.0},
        "nocaustics": {"blur_glossy": 1.0, "caustics_reflective": False, "caustics_refractive": False},
    }
    vl_variants = {
        "follow": {"denoising_pass_follow_reflections": True},
        "follow_rw": {"denoising_pass_follow_reflections": True,
                      "denoising_pass_use_albedo_roughness_weighting": True},
        "rw": {"denoising_pass_use_albedo_roughness_weighting": True},
    }
    for name, kv in vl_variants.items():
        sw = DlssSweep(scene, vl, n, rest[1] if len(rest) > 1 else "basic")
        sw.configure()
        sw.settings.set(vl.cycles, **kv)
        results[name] = sw.render_frame(1, f"{out}/gf_{name}_{n}.exr", reset=True)
        sw.restore()
    variants = {}
    for name, kv in variants.items():
        sw = DlssSweep(scene, vl, n, rest[1] if len(rest) > 1 else "basic")
        sw.configure()
        for k, v in kv.items():
            sw.settings.set(scene.cycles, **{k: v})
        results[name] = sw.render_frame(1, f"{out}/gf_{name}_{n}.exr", reset=True)
        sw.restore()

elif mode == "long":
    frames, n = int(rest[0]), int(rest[1])
    sw = DlssSweep(scene, vl, n, "full")
    sw.configure()
    for f in range(1, frames + 1):
        results[f] = sw.render_frame(f, f"{out}/long_{f:04d}.exr")
    sw.restore()

with open(f"{out}/{mode}_{'_'.join(rest)}.json", "w") as fh:
    json.dump(results, fh, indent=1)
print("MEASURE", json.dumps(results))
