"""Build job specs from the UI and run them, in the open session or in a background Blender.

This session (default): the worker pipeline runs here as a generator, one short piece of work
(one subframe, one passes frame, ...) per timer tick, on the data that is already loaded. Memory
use is that of an F12 render and there is no second load of the file.

Background: each job runs in `blender -b snapshot.blend --python worker/runner.py -- --job
job.json`. The scene is loaded a second time, so it needs memory for two copies. A reader thread
parses `DLSSR {json}` lines from the worker.

Either way the events end up in one queue; a bpy.app timer moves them into
WindowManager.dlssr_runtime on the main thread.
"""

import json
import os
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import time
import traceback

import bpy

from .worker.paths import native_abs

from . import props

WORKER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "worker", "runner.py")
STAGES = ["dlss", "passes", "steady", "output"]


class JobError(Exception):
    pass


# -- building jobs ------------------------------------------------------------------------------

def _devices(context):
    cprefs = context.preferences.addons["cycles"].preferences
    dtype = cprefs.compute_device_type
    if dtype not in {"OPTIX", "CUDA"}:
        raise JobError("Set Preferences > System > Cycles Render Devices to OptiX or CUDA "
                       "and enable your RTX GPU")
    cprefs.refresh_devices()
    ids = [d.id for d in cprefs.devices if d.use and d.type == dtype]
    if not ids:
        raise JobError(f"No {dtype} device is enabled in Preferences > System")
    if not cprefs.has_dlss_gpu_devices():
        raise JobError("No enabled GPU supports DLSS (RTX card and NVIDIA driver 620 or newer)")
    return dtype, ids


def _abs(path):
    return native_abs(path, os.path.dirname(bpy.data.filepath), bpy.app.binary_path)


def _work_root(scene, settings, kind, output):
    if settings.work_dir:
        return _abs(settings.work_dir)
    if kind == "animation" and output:
        return os.path.join(os.path.dirname(output) or ".", ".dlssr")
    return os.path.join(_abs(bpy.app.tempdir or tempfile.gettempdir()), "dlssr")


def build_job(context, scene, *, kind, view_layer=None, camera=None, frames=None, output=None,
              quality=None):
    s = scene.dlssr
    r = scene.render
    if r.engine != "CYCLES":
        raise JobError("DLSS Render needs the Cycles render engine")
    if r.use_multiview:
        raise JobError("Stereoscopy / multiview is not supported")
    if r.pixel_aspect_x != r.pixel_aspect_y:
        raise JobError("Non-square pixels are not supported (set Pixel Aspect X = Y)")
    w = r.resolution_x * r.resolution_percentage // 100
    h = r.resolution_y * r.resolution_percentage // 100
    if max(w, h) > 8192:
        raise JobError(f"Output {w}x{h} is larger than 8192 px per side")
    if min(w, h) < 32:
        raise JobError("Output must be at least 32 px per side")
    cam = camera or scene.camera
    if cam is None:
        raise JobError(f"Scene '{scene.name}' has no camera")

    vl = view_layer or context.view_layer if scene == context.scene else (view_layer or scene.view_layers[0])
    if kind == "still":
        frames = [scene.frame_current]
        output = None
    else:
        frames = frames or list(range(scene.frame_start, scene.frame_end + 1, scene.frame_step))
        output = output or r.filepath
        if not output:
            raise JobError("Set an output path (Output Properties > Output)")
        output = _abs(output).replace("{camera}", bpy.path.clean_name(cam.name))
        if r.image_settings.media_type == "VIDEO" and frames != list(
                range(frames[0], frames[-1] + 1, scene.frame_step)):
            raise JobError("Movie output needs an evenly spaced frame range")
    if not any(v.use for v in scene.view_layers):
        raise JobError("No view layer is enabled for rendering")

    dtype, ids = _devices(context)
    return {
        "version": 1,
        "kind": kind,
        "label": f"{scene.name} / {cam.name}",
        "scene": scene.name,
        "view_layer": vl.name,
        "camera": cam.name if camera else None,
        "frames": frames,
        "frame_step": scene.frame_step,
        "subframes": props.subframes_for(s, quality if quality not in (None, "SCENE") else None),
        "guides": s.guides.lower(),
        "output": output,
        "blend_dir": os.path.dirname(bpy.data.filepath) or None,
        "pass_samples": s.pass_samples,
        "ao_samples": s.ao_samples,
        "denoise_passes": s.denoise_passes,
        "steady": bool(s.steady and kind == "animation"),
        "steady_strength": s.steady_strength,
        "overwrite": r.use_overwrite,
        "work_root": _work_root(scene, s, kind, output),
        "device_type": dtype,
        "device_ids": ids,
    }


def queue_jobs(context, scene):
    jobs = []
    for item in scene.dlssr_queue:
        if not item.enabled:
            continue
        sc = item.scene or scene
        vl = sc.view_layers.get(item.view_layer) if item.view_layer else None
        frames = None if item.use_scene_range else list(range(item.frame_start, item.frame_end + 1, sc.frame_step))
        cams = [None]
        if item.camera_mode == "ONE":
            if item.camera is None:
                raise JobError(f"Queue job '{item.name}' has no camera chosen")
            cams = [item.camera]
        elif item.camera_mode == "ALL":
            cams = [o for o in sc.objects if o.type == "CAMERA"]
        for cam in cams:
            job = build_job(context, sc, kind="animation", view_layer=vl, camera=cam, frames=frames,
                            output=item.output or None, quality=item.quality)
            job["queue_item"] = item.name
            jobs.append(job)
    if not jobs:
        raise JobError("The queue has no enabled jobs")
    return jobs


# -- running ------------------------------------------------------------------------------------

def _remove_snapshot(path):
    folder = os.path.dirname(path)
    if os.path.basename(folder).startswith("snapshot_"):
        shutil.rmtree(folder, ignore_errors=True)
    elif os.path.exists(path):
        try:
            os.remove(path)
        except OSError:
            pass


def _snapshot(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    dirty = [img.name for img in bpy.data.images if img.is_dirty and img.source == "GENERATED"]
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True, relative_remap=True, compress=True,
                                check_existing=False)
    return dirty


class Runner:
    def __init__(self):
        self.proc = None
        self.jobs = []
        self.current = None
        self.events = queue.Queue()
        self.started = 0.0
        self.stage_t = {}
        self.cancelled = False
        self.snapshot = None
        self.warning = ""
        self.resumable = []  # jobs (with their snapshot) left unfinished by a stop or a crash
        self.gen = None  # the running in-session job (worker pipeline generator)
        self.session = False

    @property
    def running(self):
        return self.proc is not None or self.gen is not None or bool(self.jobs)

    def start(self, context, jobs, resume=False):
        if self.running:
            raise JobError("A DLSS render is already running")
        if resume:
            if not self.resumable:
                raise JobError("Nothing to resume")
            jobs = [dict(j, resume=True) for j in self.resumable]
            self.session = bool(jobs[0].get("session"))
            if not self.session and not os.path.exists(jobs[0]["snapshot"]):
                raise JobError("Nothing to resume")
            self.snapshot = None if self.session else jobs[0]["snapshot"]
            dirty = []
        elif context.scene.dlssr.render_in == "SESSION":
            self._drop_resumable()
            self.session = True
            self.snapshot = None
            dirty = []
            jobs = [dict(j, session=True, resume=False) for j in jobs]
        else:
            self._drop_resumable()
            self.session = False
            root = jobs[0]["work_root"]
            os.makedirs(root, exist_ok=True)
            # Keep the .blend's own file name so {blend_name} path variables resolve as in F12.
            name = os.path.basename(bpy.data.filepath) or "untitled.blend"
            self.snapshot = os.path.join(root, f"snapshot_{int(time.time())}", name)
            dirty = _snapshot(self.snapshot)
            jobs = [dict(j, snapshot=self.snapshot, session=False, resume=False) for j in jobs]
        self.resumable = []
        self.warning = ""
        self.jobs = list(jobs)
        self.cancelled = False
        self.stop_reason = ""
        rt = context.window_manager.dlssr_runtime
        rt.running, rt.error, rt.message, rt.progress, rt.can_resume = True, "", "", 0.0, False
        rt.message = ("Unsaved generated images are not included: " + ", ".join(dirty)) if dirty else ""
        self._next(context.window_manager)
        if not bpy.app.timers.is_registered(_tick):
            bpy.app.timers.register(_tick, first_interval=0.2)

    def _drop_resumable(self):
        for j in self.resumable:
            snap = j.get("snapshot") if not j.get("session") else None
            if snap and snap != self.snapshot:
                _remove_snapshot(snap)
        self.resumable = []

    def _finish(self, wm, unfinished):
        rt = wm.dlssr_runtime
        self.proc = None
        self.current = None
        rt.running = False
        self.resumable = unfinished
        rt.can_resume = bool(unfinished)
        if not unfinished and self.snapshot:
            _remove_snapshot(self.snapshot)

    def _next(self, wm, failed=False):
        rt = wm.dlssr_runtime
        if self.cancelled or failed:
            unfinished = ([self.current] if self.current else []) + self.jobs
            self.jobs = []
            self._finish(wm, unfinished)
            return
        if not self.jobs:
            self._finish(wm, [])
            return
        job = self.jobs.pop(0)
        self.current = job
        rt.label = job["label"]
        rt.output_dir = os.path.dirname(job["output"]) if job.get("output") else job["work_root"]
        self.started = time.monotonic()
        if job.get("session"):
            self._start_session(job)
            return
        rt.detail = "Loading the file in a background Blender"
        jpath = os.path.join(job["work_root"], f"job_{int(time.time() * 1000)}.json")
        os.makedirs(job["work_root"], exist_ok=True)
        with open(jpath, "w") as f:
            json.dump(job, f, indent=1)
        self.proc = subprocess.Popen(
            [bpy.app.binary_path, "-b", self.snapshot, "--python", WORKER, "--", "--job", jpath],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True,
            bufsize=1, encoding="utf-8", errors="replace",
            # Windows: no console window for the background Blender.
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0)
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()

    def _read(self, proc):
        tail = []
        log_path = os.path.join(self.current["work_root"], "worker.log") if self.current else None
        log = open(log_path, "w", encoding="utf-8") if log_path else None
        for line in proc.stdout:
            if log:
                log.write(line)
            i = line.find("DLSSR {")
            if i >= 0:
                try:
                    self.events.put(json.loads(line[i + 6:]))
                except ValueError:
                    pass
            else:
                tail = (tail + [line.rstrip()])[-40:]
        code = proc.wait()
        if log:
            log.close()
        self.events.put({"event": "exit", "code": code, "tail": tail})

    # -- in-session jobs ------------------------------------------------------------------------

    def _start_session(self, job):
        from .worker import pipeline, progress
        progress.SINK = self.events.put
        self.gen = pipeline.steps(job, in_session=True)
        _guard(True)
        if not bpy.app.timers.is_registered(_step):
            bpy.app.timers.register(_step, first_interval=0.05)

    def _end_session(self, code, tail=None):
        """Close the job's generator (restoring every setting it changed) and report its exit."""
        from .worker import progress
        gen, self.gen = self.gen, None
        if gen is not None:
            try:
                gen.close()
            except Exception as exc:  # restoring must never leave the runner stuck
                self.events.put({"event": "error", "msg": f"Could not restore settings: {exc}"})
        progress.SINK = None
        _guard(False)
        self.events.put({"event": "exit", "code": code, "tail": tail or []})

    def cancel(self, reason=""):
        self.cancelled = True
        self.stop_reason = reason
        self.jobs.clear()
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
        if self.gen is not None:
            self._end_session(None)


RUNNER = Runner()
RUNNER.stop_reason = ""


def _step():
    """Run one piece of the in-session job. Blender handles input and redraws between pieces."""
    r = RUNNER
    if r.gen is None:
        return None
    wm = bpy.context.window_manager
    win = wm.windows[0] if len(wm.windows) else None
    try:
        if win is not None:
            with bpy.context.temp_override(window=win, screen=win.screen):
                next(r.gen)
        else:
            next(r.gen)
    except StopIteration:
        r._end_session(0)
        return None
    except Exception as exc:
        r.events.put({"event": "error", "msg": str(exc), "trace": traceback.format_exc()})
        r._end_session(1, tail=[str(exc)])
        return None
    return 0.001


# -- keeping an in-session render safe ---------------------------------------------------------
# While DLSSR renders in this session the scene carries temporary render settings (1 sample, the
# DLSS denoiser, passes off, ...). Undo, loading or saving the file in that state would lose or
# store them, so any of these first stops the render, which puts every setting back.

def _stop_for(reason):
    def handler(*_args):
        if RUNNER.gen is not None:
            RUNNER.cancel(reason)
    handler.__name__ = f"dlssr_stop_on_{reason}"
    return handler


_HANDLERS = {name: _stop_for(name) for name in ("save_pre", "load_pre", "undo_pre", "redo_pre")}
_saved_autosave = [None]


def _guard(on):
    for name, fn in _HANDLERS.items():
        lst = getattr(bpy.app.handlers, name)
        if on and fn not in lst:
            lst.append(fn)
        elif not on and fn in lst:
            lst.remove(fn)
    # Auto Save would store the temporary settings: pause it for the render.
    fp = bpy.context.preferences.filepaths
    if on and _saved_autosave[0] is None:
        _saved_autosave[0] = fp.use_auto_save_temporary_files
        fp.use_auto_save_temporary_files = False
    elif not on and _saved_autosave[0] is not None:
        fp.use_auto_save_temporary_files = _saved_autosave[0]
        _saved_autosave[0] = None


def _fmt_eta(seconds):
    if seconds is None or seconds < 0:
        return ""
    m, s = divmod(int(seconds + 0.5), 60)
    h, m = divmod(m, 60)
    return f"{h}h {m:02d}m" if h else (f"{m}m {s:02d}s" if m else f"{s}s")


def _handle(wm, ev):
    rt = wm.dlssr_runtime
    kind = ev.get("event")
    if kind == "stage":
        rt.stage = ev.get("name", "")
        rt.detail = ev.get("msg", "")
    elif kind in {"frame", "subframe"}:
        stage = ev.get("stage", "")
        idx, count = ev.get("index", 0), max(1, ev.get("count", 1))
        stages = ev.get("stages") or STAGES
        si = stages.index(stage) if stage in stages else 0
        frac = (idx - (0 if kind == "frame" else 1) + ev.get("sub", 0)) / count
        rt.progress = min(1.0, (si + frac) / len(stages))
        rt.stage = stage
        rt.detail = f"{stage.upper()}  frame {ev.get('frame')}  ({idx}/{count})"
        if kind == "subframe":
            rt.detail += f"  subframe {ev.get('n')}/{ev.get('of')}"
        rt.eta = _fmt_eta(ev.get("eta"))
        if kind == "frame" and ev.get("final"):
            rt.last_path = ev["final"]
            if not RUNNER.session:  # in this session the output render already fills Render Result
                _show_result(ev.get("display"), throttle=True)
    elif kind == "log":
        rt.message = ev.get("msg", "")
    elif kind == "warning":
        RUNNER.warning = ev.get("msg", "")
    elif kind == "error":
        rt.error = ev.get("msg", "error")
    elif kind == "done":
        if ev.get("final"):
            rt.last_path = ev["final"]
        _show_result(ev.get("display"), throttle=False)
        rt.message = f"Finished in {_fmt_eta(time.monotonic() - RUNNER.started)}"
        if RUNNER.warning:
            rt.message += ". " + RUNNER.warning
        rt.progress = 1.0
    elif kind == "exit":
        RUNNER.proc = None
        if ev.get("code") not in (0, None) and not RUNNER.cancelled and not rt.error:
            rt.error = "Worker failed: " + " | ".join(ev.get("tail", [])[-3:])
        failed = ev.get("code") not in (0, None) and not RUNNER.cancelled
        if RUNNER.cancelled:
            why = {"save_pre": " for saving", "load_pre": " for loading a file",
                   "undo_pre": " for Undo", "redo_pre": " for Redo"}.get(RUNNER.stop_reason, "")
            rt.message = f"Stopped{why}. Finished frames are kept: press Resume to continue."
        RUNNER._next(wm, failed=failed)


_last_show = [0.0]


def _show_result(display, throttle):
    """Composite a finished frame into Render Result (slot "DLSS") and make sure it is visible."""
    if not display:
        return
    now = time.monotonic()
    if throttle and now - _last_show[0] < 2.0:
        return
    _last_show[0] = now
    from . import render_result
    ctx = bpy.context
    try:
        render_result.show(ctx, display)
    except Exception as exc:  # display problems must never stop a render
        ctx.window_manager.dlssr_runtime.message = f"Could not show result: {exc}"
        return
    if not len(ctx.window_manager.windows):
        return  # background Blender (tests): Render Result is filled, nothing to show it in
    win = ctx.window_manager.windows[0]
    area = next((a for a in win.screen.areas if a.type == "PROPERTIES"), win.screen.areas[0])
    with ctx.temp_override(window=win, screen=win.screen, area=area):
        bpy.ops.dlssr.show_window("INVOKE_DEFAULT")


def _tick():
    wm = bpy.context.window_manager
    changed = False
    while True:
        try:
            ev = RUNNER.events.get_nowait()
        except queue.Empty:
            break
        _handle(wm, ev)
        changed = True
    if changed:
        for win in wm.windows:
            for area in win.screen.areas:
                if area.type in {"PROPERTIES", "IMAGE_EDITOR", "STATUSBAR"}:
                    area.tag_redraw()
    return 0.2 if RUNNER.running or not RUNNER.events.empty() else None


def unregister():
    RUNNER.cancel()
    for fn in (_tick, _step):
        if bpy.app.timers.is_registered(fn):
            bpy.app.timers.unregister(fn)
    _guard(False)
