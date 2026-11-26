"""Benchmark renders for the README: Cycles at several settings vs DLSSR, same scene, same frame.

    blender -b docs/showcase/showcase.blend --python tests/showcase.py -- OUT MODE [ARG]

MODE
  cycles NAME SAMPLES   frames 10-12 as an animation; SAMPLES "default" keeps Blender's own
                        defaults (adaptive, noise threshold 0.01, up to 4096, OIDN). Writes
                        NAME_0012.png and NAME.json (seconds per frame, median of the 3 frames).
  dlssr SUBFRAMES       DLSSR over frames 1-24 (animation, history carried), PNG output.
                        Writes dlssr_####.png and dlssr.json (startup, per-frame seconds).
  passes                DLSSR frame 12 with Depth, Normal, AO and Cryptomatte Object, multilayer EXR.

GPU: every enabled OptiX device. Times are wall-clock in this process, excluding Blender start-up.
"""

import json
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bpy  # noqa: E402

args = sys.argv[sys.argv.index("--") + 1:]
out, mode = args[0], args[1]
os.makedirs(out, exist_ok=True)
sc = bpy.context.scene
r = sc.render
prefs = bpy.context.preferences.addons["cycles"].preferences
prefs.compute_device_type = "OPTIX"
prefs.get_devices()
for d in prefs.devices:
    d.use = d.type == "OPTIX"
sc.cycles.device = "GPU"
r.image_settings.file_format = "PNG"
r.image_settings.color_depth = "16"


def gpu_name():
    return ", ".join(d.name for d in prefs.devices if d.use)


if mode == "cycles":
    name, samples = args[2], args[3]
    if samples != "default":
        sc.cycles.samples = int(samples)
        sc.cycles.use_adaptive_sampling = False
    r.use_persistent_data = True  # what an animation render would use
    sc.frame_start, sc.frame_end = 10, 12
    r.filepath = os.path.join(out, name + "_####")
    marks = []
    bpy.app.handlers.render_pre.append(lambda *_: marks.append(["pre", time.monotonic()]))
    bpy.app.handlers.render_write.append(lambda *_: marks.append(["write", time.monotonic()]))
    bpy.ops.render.render(animation=True)
    pre = [t for k, t in marks if k == "pre"]
    wr = [t for k, t in marks if k == "write"]
    per = [w - p for p, w in zip(pre, wr)]
    with open(os.path.join(out, name + ".json"), "w") as fh:
        json.dump({"name": name, "samples": samples, "seconds": statistics.median(per[1:] or per),
                   "frames": per, "gpu": gpu_name(), "resolution": [r.resolution_x, r.resolution_y]}, fh, indent=1)

elif mode in ("dlssr", "passes"):
    from worker import pipeline
    from worker.progress import emit  # noqa: F401
    vl = sc.view_layers[0]
    spec = {"kind": "animation", "label": mode, "scene": sc.name, "view_layer": vl.name, "camera": None,
            "frames": list(range(1, 25)), "frame_step": 1, "subframes": int(args[2]) if len(args) > 2 else 48,
            "guides": "basic", "output": os.path.join(out, "dlssr_####"), "blend_dir": None,
            "pass_samples": 16, "ao_samples": 32, "denoise_passes": True, "steady": False,
            "steady_strength": 1.0, "overwrite": True, "work_root": os.path.join(out, ".dlssr_" + mode),
            "device_type": "OPTIX", "device_ids": None}
    if mode == "passes":
        spec["frames"] = [11, 12]
        spec["output"] = os.path.join(out, "passes_####")
        r.image_settings.media_type = "MULTI_LAYER_IMAGE"
        r.image_settings.file_format = "OPEN_EXR_MULTILAYER"
        r.image_settings.color_depth = "32"
        r.use_compositing = False
        vl.use_pass_z = vl.use_pass_normal = vl.use_pass_ambient_occlusion = True
        vl.use_pass_cryptomatte_object = True
    events = []
    import worker.progress as prog
    orig = prog.emit

    def spy(event, **fields):
        events.append(dict(fields, event=event, wall=time.monotonic()))
        orig(event, **fields)
    prog.emit = spy
    pipeline.emit = spy
    import worker.output as wout
    wout.emit = spy
    t0 = time.monotonic()
    pipeline.run(spec)
    total = time.monotonic() - t0
    dl = [e for e in events if e["event"] == "frame" and e.get("stage") == "dlss"]
    outf = [e for e in events if e["event"] == "frame" and e.get("stage") == "output"]
    stage_start = {e["name"]: e["wall"] for e in events if e["event"] == "stage"}
    dlss_frames = [e["total_s"] for e in dl]
    out_s = (outf[-1]["wall"] - stage_start["output"]) / len(outf) if outf else 0.0
    res = {"name": mode, "subframes": spec["subframes"], "total": total,
           "dlss_frame_seconds": statistics.median(dlss_frames) if dlss_frames else None,
           "output_frame_seconds": out_s,
           "seconds": (statistics.median(dlss_frames) if dlss_frames else 0) + out_s,
           "startup": stage_start.get("dlss", t0) - t0, "gpu": gpu_name(),
           "resolution": [r.resolution_x, r.resolution_y]}
    with open(os.path.join(out, mode + ".json"), "w") as fh:
        json.dump(res, fh, indent=1)
