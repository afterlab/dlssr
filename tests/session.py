"""In-session rendering through the add-on itself (the default "Render In: This Session").

    BLENDER_USER_RESOURCES=<dir with extensions/user_default/dlssr -> repo> \
    blender-5.3 -b scene.blend --python tests/session.py -- OUTDIR

Drives the add-on's own runner: build_job, Runner.start, then the same _step/_tick timers the UI
uses (pumped by hand, since timers do not run in a background script). Checks that a still and an
animation render, that Stop works, and that every setting the render touches is restored: render
and Cycles settings, view layers, frame, the denoiser list (no DLSS left in it), Auto Save and the
file handlers.
"""

import os
import sys
import time

import bpy

out = sys.argv[sys.argv.index("--") + 1]
os.makedirs(out, exist_ok=True)
bpy.ops.preferences.addon_enable(module="bl_ext.user_default.dlssr")
job = sys.modules["bl_ext.user_default.dlssr.job"]
cprefs = bpy.context.preferences.addons["cycles"].preferences
cprefs.compute_device_type = "OPTIX"
cprefs.refresh_devices()
for d in cprefs.devices:
    d.use = d.type == "OPTIX"

scene = bpy.context.scene
fails = []


def check(ok, what):
    print(("OK   " if ok else "FAIL ") + what, flush=True)
    if not ok:
        fails.append(what)


def state():
    def props(owner):
        return {p.identifier: getattr(owner, p.identifier) for p in owner.bl_rna.properties
                if not p.is_readonly and p.type in {"BOOLEAN", "INT", "FLOAT", "STRING", "ENUM"}
                and not getattr(p, "is_array", False)}
    s = {"render": props(scene.render), "cycles": props(scene.cycles),
         "ims": props(scene.render.image_settings), "frame": scene.frame_current,
         "camera": scene.camera.name if scene.camera else None,
         "scenes": sorted(sc.name for sc in bpy.data.scenes)}
    for vl in scene.view_layers:
        s["vl:" + vl.name] = props(vl)
        s["vlc:" + vl.name] = props(vl.cycles)
    return s


def diff(a, b, path=""):
    if isinstance(a, dict):
        return [d for k in set(a) | set(b) for d in diff(a.get(k), b.get(k), f"{path}.{k}")]
    return [] if a == b else [f"{path}: {a!r} -> {b!r}"]


def dlss_listed():
    return any(i.identifier == "DLSS" for i in scene.cycles.bl_rna.properties["denoiser"].enum_items)


def pump(stop_after=None, limit=600):
    t0, n = time.monotonic(), 0
    while job.RUNNER.running or not job.RUNNER.events.empty():
        if job.RUNNER.gen is not None:
            job._step()
            n += 1
            if stop_after is not None and n == stop_after:
                job.RUNNER.cancel()
        job._tick()
        if time.monotonic() - t0 > limit:
            raise RuntimeError("timed out")
    job._tick()
    return n


ctx = bpy.context
scene.dlssr.render_in = "SESSION"
scene.dlssr.quality = "CUSTOM"
scene.dlssr.subframes = 6
autosave0 = ctx.preferences.filepaths.use_auto_save_temporary_files
check(not dlss_listed(), "DLSS not in the F12 denoiser list before")
before = state()

# -- still --------------------------------------------------------------------------------------
job.RUNNER.start(ctx, [job.build_job(ctx, scene, kind="still")])
check(job.RUNNER.session and job.RUNNER.snapshot is None, "still runs in this session, no snapshot")
check(not ctx.preferences.filepaths.use_auto_save_temporary_files, "Auto Save paused while rendering")
check(any(f.__name__.startswith("dlssr_stop_on_undo") for f in bpy.app.handlers.undo_pre), "undo guard on")
steps = pump()
rt = ctx.window_manager.dlssr_runtime
check(not rt.error, f"still finished without error ({rt.error or rt.message})")
check(steps >= 6, f"still ran step by step ({steps} steps)")
img = bpy.data.images.get("Render Result")
check(img is not None, "Render Result exists")
if img is not None:
    path = os.path.join(out, "still.png")
    img.save_render(path, scene=scene)
    px = bpy.data.images.load(path).pixels[:]
    check(max(px[0::4]) > 0.05, "still image is not black")
check(diff(before, state()) == [], "settings restored after still: " + "; ".join(diff(before, state())[:5]))
check(not dlss_listed(), "DLSS gone from the F12 denoiser list after")
check(ctx.preferences.filepaths.use_auto_save_temporary_files == autosave0, "Auto Save restored")
check(not any(f.__name__.startswith("dlssr_stop_on") for f in bpy.app.handlers.undo_pre), "guards removed")

# -- animation -----------------------------------------------------------------------------------
scene.render.filepath = os.path.join(out, "anim", "shot_####")
scene.render.image_settings.file_format = "PNG"
scene.frame_start, scene.frame_end = 1, 3
before = state()
job.RUNNER.start(ctx, [job.build_job(ctx, scene, kind="animation")])
pump()
check(not rt.error, f"animation finished without error ({rt.error or rt.message})")
files = sorted(os.listdir(os.path.join(out, "anim"))) if os.path.isdir(os.path.join(out, "anim")) else []
check([f for f in files if f.endswith(".png")] == ["shot_0001.png", "shot_0002.png", "shot_0003.png"],
      f"animation wrote 3 frames: {files}")
check(diff(before, state()) == [], "settings restored after animation: " + "; ".join(diff(before, state())[:5]))
check(not hasattr(bpy.types, "DLSSR_RESULT") and "DLSSR_RESULT" not in {
    getattr(e, "bl_idname", "") for e in bpy.types.RenderEngine.__subclasses__()
    if getattr(e, "is_registered", False)}, "result engine unregistered")

# -- stop part-way --------------------------------------------------------------------------------
scene.render.filepath = os.path.join(out, "stop", "shot_####")
before = state()
job.RUNNER.start(ctx, [job.build_job(ctx, scene, kind="animation")])
pump(stop_after=4)
check(rt.message.startswith("Stopped"), f"stop reported ({rt.message})")
check(rt.can_resume, "resume offered after stop")
check(diff(before, state()) == [], "settings restored after stop: " + "; ".join(diff(before, state())[:5]))
check(not dlss_listed(), "DLSS gone from the denoiser list after stop")
job.RUNNER.start(ctx, None, resume=True)
pump()
files = sorted(f for f in os.listdir(os.path.join(out, "stop")) if f.endswith(".png"))
check(not rt.error and len(files) == 3, f"resume finished the job ({rt.error or files})")

print("SESSION_TEST", "PASS" if not fails else f"FAIL {len(fails)}", flush=True)
sys.exit(1 if fails else 0)
