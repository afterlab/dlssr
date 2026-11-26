"""Runs one job.

Stages, per render target (each enabled view layer, plus Cycles scenes referenced by Render Layers
nodes in the compositor):
  dlss    N one-sample renders per frame accumulated by one persistent DLSS instance
  passes  the View Layer's own passes from an ordinary render (skipped when there are none)
  steady  optional temporal blend of neighbour DLSS frames
then
  output  a real Blender render with the DLSSR_RESULT engine: the compositor, Composite/Group
          Output, File Output nodes, sequencer, file format, colour management and movie
          encoding all run exactly as for F12. Stills skip this; the add-on shows them in
          Render Result and runs the compositor there.
"""

import hashlib
import json
import os
import re
import shutil
import time

import bpy

from . import cycles_dlss, exr, result_engine
from .dlss_sweep import DlssSweep
from .pass_denoise import PassDenoiser, denoise_names
from .passes_sweep import PassesSweep, classify, needed
from .progress import emit


class Eta:
    def __init__(self, count):
        self.count, self.done, self.t0 = count, 0, time.monotonic()

    def tick(self):
        self.done += 1
        el = time.monotonic() - self.t0
        return el / self.done * (self.count - self.done) if self.done else None


_WIN_RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)$", re.I)


def _safe(name):
    """A folder name that is valid and short on Windows and Unix (scene/view layer names)."""
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip(". ")[:48] or "_"
    if _WIN_RESERVED.match(s.split(".")[0]):
        s = "_" + s
    if s != name:
        s += "_" + hashlib.sha1(name.encode("utf-8")).hexdigest()[:6]  # keep distinct names distinct
    return s


def _rlayer_nodes(tree, seen=None):
    seen = seen or set()
    if tree is None or tree.name in seen:
        return
    seen.add(tree.name)
    for n in tree.nodes:
        if n.mute:
            continue
        if n.bl_idname == "CompositorNodeRLayers":
            yield n
        elif getattr(n, "node_tree", None) is not None:
            yield from _rlayer_nodes(n.node_tree, seen)


def compute_targets(scene, view_layer_name=None):
    r = scene.render
    if r.use_single_layer and view_layer_name:
        layers = [scene.view_layers[view_layer_name]]
    else:
        layers = [v for v in scene.view_layers if v.use]
    targets = [(scene, v) for v in layers]
    tree = getattr(scene, "compositing_node_group", None)
    if r.use_compositing and tree is not None:
        for n in _rlayer_nodes(tree):
            sc = n.scene or scene
            if sc == scene or sc.render.engine != "CYCLES":
                continue  # other engines render normally, as with F12
            v = sc.view_layers.get(n.layer)
            if v is not None and (sc, v) not in targets:
                targets.append((sc, v))
    return targets


class Target:
    def __init__(self, job, scene, view_layer):
        self.scene = scene
        self.view_layer = view_layer
        self.dir = os.path.join(job.work, _safe(scene.name), _safe(view_layer.name))
        self.steady = job.steady
        self.light_passes = classify(scene, view_layer)[1]
        self.denoise = denoise_names(scene, view_layer) if job.spec.get("denoise_passes", True) else []
        self.has_passes = needed(scene, view_layer, job.steady) or bool(self.denoise)

    def dlss_path(self, f):
        return os.path.join(self.dir, "dlss", f"{f:05d}.exr")

    def passes_path(self, f):
        return os.path.join(self.dir, "passes", f"{f:05d}.exr")

    def denoised_path(self, f):
        return os.path.join(self.dir, "passes_dn", f"{f:05d}.exr")

    def steady_path(self, f):
        return os.path.join(self.dir, "steady", f"{f:05d}.exr")

    def beauty_path(self, f):
        return self.steady_path(f) if self.steady else self.dlss_path(f)

    @property
    def key(self):
        return (self.scene.name, self.view_layer.name)

    def describe(self, f):
        return {"scene": self.scene.name, "view_layer": self.view_layer.name,
                "beauty": self.beauty_path(f),
                "passes": self.passes_path(f) if self.has_passes else None,
                "denoised": self.denoised_path(f) if self.denoise else None}


class Job:
    def __init__(self, spec):
        self.spec = spec
        self.scene = bpy.data.scenes[spec["scene"]]
        self.kind = spec["kind"]
        self.frames = list(spec["frames"])
        self.steady = bool(spec.get("steady")) and self.kind == "animation"
        key = {k: spec.get(k) for k in ("scene", "view_layer", "camera", "output", "kind")}
        if self.kind == "still":
            key["frames"] = self.frames
        self.work = os.path.join(spec["work_root"], "job_" + _hash(key)[:12])
        self.targets = [Target(self, sc, vl) for sc, vl in compute_targets(self.scene, spec.get("view_layer"))]
        if not self.targets:
            raise RuntimeError("No view layer is enabled for rendering")
        self.is_movie = self.scene.render.image_settings.media_type == "VIDEO"
        self.stages = ["dlss"]
        if any(t.has_passes for t in self.targets):
            self.stages.append("passes")
        if any(t.denoise for t in self.targets):
            self.stages.append("denoise")
        if self.steady:
            self.stages.append("steady")
        if self.kind == "animation":
            self.stages.append("output")

    def target(self, scene_name, vl_name):
        for t in self.targets:
            if t.key == (scene_name, vl_name):
                return t
        return None

    def final_path(self, f):
        return self.scene.render.frame_path(frame=f)

    def display(self, f):
        return {"frame": f, "kind": self.kind, "scene": self.scene.name,
                "targets": [t.describe(f) for t in self.targets]}

    def check_manifest(self):
        r = self.scene.render
        settings = {k: self.spec.get(k) for k in ("subframes", "guides", "pass_samples", "ao_samples",
                                                   "steady_strength", "denoise_passes")}
        settings.update(steady=self.steady, targets=[list(t.key) for t in self.targets],
                        res=[r.resolution_x, r.resolution_y, r.resolution_percentage],
                        film_transparent=r.film_transparent)
        mpath = os.path.join(self.work, "manifest.json")
        old = None
        if os.path.exists(mpath):
            with open(mpath) as fh:
                old = json.load(fh)
        # Intermediates are reused only by an explicit Resume (same snapshot of the scene); any
        # other render starts clean so edits to the scene are never mixed with old frames.
        if old != settings or self.kind == "still" or not self.spec.get("resume"):
            for entry in os.listdir(self.work) if os.path.isdir(self.work) else []:
                p = os.path.join(self.work, entry)
                if os.path.isdir(p):
                    shutil.rmtree(p, ignore_errors=True)
        os.makedirs(self.work, exist_ok=True)
        for root, _dirs, files in os.walk(self.work):  # leftovers of an interrupted write
            for name in files:
                if ".part" in name:
                    os.remove(os.path.join(root, name))
        with open(mpath, "w") as fh:
            json.dump(settings, fh, indent=1)


def _hash(obj):
    return hashlib.sha1(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def _resolve_relative_outputs(blend_dir):
    """The worker runs a snapshot saved elsewhere; make // in File Output folders mean the
    original .blend's folder, as in F12 (save_as_mainfile does not remap these)."""
    for tree in bpy.data.node_groups:
        if tree.bl_idname != "CompositorNodeTree":
            continue
        for n in tree.nodes:
            if n.bl_idname == "CompositorNodeOutputFile" and n.directory.startswith("//"):
                n.directory = os.path.join(blend_dir, n.directory[2:])


def run(spec):
    """Worker entry: the whole job, straight through."""
    for _ in steps(spec):
        pass
    return 0


def steps(spec, in_session=False):
    """The job as a generator. Each `yield` follows one short piece of work (a subframe, one passes
    frame, ...). The worker runs it straight through; in the open session the add-on runs one
    piece per timer tick, so the interface stays responsive. Closing the generator (Stop) restores
    every setting it changed."""
    scene = bpy.data.scenes[spec["scene"]]
    keep = cycles_dlss.Settings()
    frame0 = scene.frame_current
    try:
        if not in_session:
            if spec.get("blend_dir"):
                _resolve_relative_outputs(spec["blend_dir"])
            cycles_dlss.configure_devices(spec["device_type"], spec.get("device_ids"))
        if not cycles_dlss.dlss_supported():
            raise RuntimeError("No enabled GPU supports DLSS (RTX + NVIDIA driver 620 or newer needed)")
        if spec.get("output"):
            keep.set(scene.render, filepath=spec["output"])
        if spec.get("camera"):
            keep.set(scene, camera=bpy.data.objects[spec["camera"]])
            for m in scene.timeline_markers:  # a fixed camera must not follow camera markers
                if m.camera is not None:
                    keep.set(m, camera=None)
        job = Job(spec)
        job.fine = in_session
        job.check_manifest()

        todo = list(job.frames)
        if job.kind == "animation" and not job.is_movie and not spec.get("overwrite", True):
            todo = [f for f in job.frames if not os.path.exists(job.final_path(f))]
        emit("start", label=spec.get("label"), frames=len(job.frames), todo=len(todo),
             skipped=len(job.frames) - len(todo), stages=job.stages, work=job.work,
             targets=[list(t.key) for t in job.targets],
             light_passes={f"{t.scene.name}/{t.view_layer.name}": t.light_passes
                           for t in job.targets if t.light_passes})
        yield

        if todo:
            yield from _dlss_stage(job, todo)
            if "passes" in job.stages:
                yield from _passes_stage(job, todo)
            if "denoise" in job.stages:
                yield from _denoise_stage(job, todo)
            if job.steady:
                from . import steady
                yield from steady.steps(job, todo)
            if job.kind == "animation":
                from . import output
                yield from output.steps(job, todo)
        last = job.frames[-1]
        emit("done", final=None if job.kind == "still" else
             (bpy.path.abspath(scene.render.filepath) if job.is_movie else job.final_path(last)),
             display=job.display(last))
    finally:
        keep.restore()
        if in_session:
            if scene.frame_current != frame0:
                scene.frame_set(frame0)
            cycles_dlss.disable_dlss_denoiser_enum()


def _dlss_stage(job, frames):
    spec = job.spec
    work = [(t, f) for t in job.targets for f in frames if not os.path.exists(t.dlss_path(f))]
    emit("stage", name="dlss", msg=f"DLSS: {len(work)} frame(s), {spec['subframes']} subframes each")
    eta = Eta(len(work))
    step = spec.get("frame_step", 1)
    last_emit = [0.0]
    idx = 0
    for t in job.targets:
        need = [f for f in frames if not os.path.exists(t.dlss_path(f))]
        if not need:
            continue
        sweep = DlssSweep(t.scene, t.view_layer, spec["subframes"], spec.get("guides", "basic"))
        sweep.configure()
        prev = None
        try:
            for f in need:
                idx += 1
                if prev is None or f != prev + step:
                    sweep.request_reset()
                    warm = f - step
                    if job.kind != "still" and warm >= t.scene.frame_start:
                        # Prime DLSS history with the previous frame so the first saved frame is
                        # as clean as the rest.
                        yield from sweep.frame_steps(warm, None)

                def on_sub(n, of, f=f, i=idx):
                    now = time.monotonic()
                    if now - last_emit[0] > 0.25 or n == of:
                        last_emit[0] = now
                        emit("subframe", stage="dlss", stages=job.stages, frame=f, index=i,
                             count=len(work), n=n, of=of, sub=n / of)

                tm = yield from sweep.frame_steps(f, t.dlss_path(f), on_subframe=on_sub)
                emit("frame", stage="dlss", stages=job.stages, frame=f, index=idx, count=len(work),
                     eta=eta.tick(), layer=t.view_layer.name, **tm)
                prev = f
        finally:
            sweep.restore()


def _passes_stage(job, frames):
    spec = job.spec
    work = [(t, f) for t in job.targets if t.has_passes for f in frames
            if not os.path.exists(t.passes_path(f))]
    light = {t.view_layer.name: t.light_passes for t in job.targets if t.light_passes}
    msg = f"Passes: {len(work)} frame(s)"
    if light:
        msg += " (light passes at full quality: " + "; ".join(
            f"{k}: {', '.join(v)}" for k, v in light.items()) + ")"
    emit("stage", name="passes", msg=msg)
    eta = Eta(len(work))
    idx = 0
    for t in job.targets:
        need = [f for f in frames if t.has_passes and not os.path.exists(t.passes_path(f))]
        if not need:
            continue
        sweep = PassesSweep(t.scene, t.view_layer, spec["pass_samples"], spec["ao_samples"], job.steady,
                            denoise_guides=bool(t.denoise))
        sweep.configure()
        try:
            for f in need:
                idx += 1
                t0 = time.monotonic()
                sweep.render_frame(f, t.passes_path(f))
                emit("frame", stage="passes", stages=job.stages, frame=f, index=idx, count=len(work),
                     eta=eta.tick(), layer=t.view_layer.name, total_s=round(time.monotonic() - t0, 3))
                yield
        finally:
            sweep.restore()


def _denoise_stage(job, frames):
    work = [(t, f) for t in job.targets if t.denoise for f in frames
            if not os.path.exists(t.denoised_path(f))]
    names = sorted({n for t in job.targets for n in t.denoise})
    emit("stage", name="denoise", msg=f"Denoising {', '.join(names)}: {len(work)} frame(s)")
    eta = Eta(len(work))
    idx = 0
    for t in job.targets:
        need = [f for f in frames if t.denoise and not os.path.exists(t.denoised_path(f))]
        if not need:
            continue
        dn = PassDenoiser(t.scene, t.view_layer, t.denoise)
        try:
            for f in need:
                idx += 1
                dn.run(t.passes_path(f), t.denoised_path(f))
                emit("frame", stage="denoise", stages=job.stages, frame=f, index=idx,
                     count=len(work), eta=eta.tick(), layer=t.view_layer.name)
                yield
        finally:
            dn.close()


def make_provider(job_or_display):
    """provider(scene, view_layer, frame) for result_engine, from a Job or a display dict."""
    if isinstance(job_or_display, Job):
        job = job_or_display

        def provider(scene_name, vl_name, frame):
            t = job.target(scene_name, vl_name)
            if t is None:
                return None
            return result_engine.load_frame(
                t.beauty_path(frame), t.passes_path(frame) if t.has_passes else None,
                t.denoised_path(frame) if t.denoise else None, vl_name)
        return provider
    table = {(d["scene"], d["view_layer"]): d for d in job_or_display["targets"]}

    def provider(scene_name, vl_name, _frame):
        d = table.get((scene_name, vl_name))
        if not d:
            return None
        return result_engine.load_frame(d["beauty"], d.get("passes"), d.get("denoised"), vl_name)
    return provider
