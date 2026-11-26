"""Final output through Blender's own render pipeline.

The scene (and any other scene a Render Layers node renders through DLSS) temporarily uses the
DLSSR_RESULT engine, which hands Blender the finished DLSS Combined plus the View Layer's passes.
Then a normal `render(animation=True)` runs: compositor tree, File Output nodes, sequencer,
output path and format, colour management, dithering, stamp, FFmpeg encoding and audio all behave
exactly as for an F12 animation.
"""

import os

import bpy

from . import pipeline, result_engine
from .progress import emit


def _runs(frames, step):
    runs = [[frames[0]]]
    for f in frames[1:]:
        if f == runs[-1][-1] + step:
            runs[-1].append(f)
        else:
            runs.append([f])
    return runs


def run(job, frames):
    for _ in steps(job, frames):
        pass


def steps(job, frames):
    scene = job.scene
    r = scene.render
    step = job.spec.get("frame_step", 1) or 1
    if job.is_movie:
        if frames != job.frames or frames != list(range(frames[0], frames[-1] + 1, step)):
            raise RuntimeError("Movie output needs the whole, evenly spaced frame range")
        runs = [frames]
    elif getattr(job, "fine", False):
        runs = [[f] for f in frames]  # open session: one frame per step keeps the interface live
    else:
        runs = _runs(frames, step)
    emit("stage", name="output", msg=f"Output: {len(frames)} frame(s)")

    result_engine.register()
    result_engine.PROVIDER["fn"] = pipeline.make_provider(job)
    result_engine.PROVIDER["warnings"] = set()
    scenes = {scene} | {t.scene for t in job.targets}
    saved_engines = [(sc.render, sc.render.engine) for sc in scenes]
    saved = (scene.frame_start, scene.frame_end, scene.frame_step, r.use_overwrite)
    state = {"i": 0}

    def on_write(sc, *_args):
        if sc != scene:
            return
        state["i"] += 1
        f = sc.frame_current
        emit("frame", stage="output", stages=job.stages, frame=f, index=state["i"], count=len(frames),
             final=bpy.path.abspath(r.filepath) if job.is_movie else job.final_path(f),
             display=job.display(f))

    bpy.app.handlers.render_write.append(on_write)
    try:
        for sc in scenes:
            sc.render.engine = "DLSSR_RESULT"
        r.use_overwrite = True  # frames to skip were already left out
        layer = job.spec.get("view_layer") if r.use_single_layer else ""
        for frames_run in runs:
            scene.frame_start, scene.frame_end, scene.frame_step = frames_run[0], frames_run[-1], step
            bpy.ops.render.render(animation=True, scene=scene.name, layer=layer or "")
            yield
    finally:
        bpy.app.handlers.render_write.remove(on_write)
        for rs, engine in saved_engines:
            rs.engine = engine
        scene.frame_start, scene.frame_end, scene.frame_step, r.use_overwrite = saved
        result_engine.PROVIDER["fn"] = None
        if getattr(job, "fine", False):
            result_engine.unregister()
    if result_engine.PROVIDER["warnings"]:
        emit("warning", msg="; ".join(sorted(result_engine.PROVIDER["warnings"])))
    if not job.is_movie:
        missing = [f for f in frames if not os.path.exists(job.final_path(f))]
        if missing:
            raise RuntimeError(f"Blender did not write {len(missing)} frame(s), first: "
                               f"{job.final_path(missing[0])}")
